import json
from types import SimpleNamespace

import pytest
from django.utils import timezone

from almonium_studio.ai import gateway
from almonium_studio.catalog.models import AIRun, Chapter, ContentBlock, Edition, PipelineRun, Work
from almonium_studio.publishing.public_chapters import public_chapters
from almonium_studio.spending import outside_calls
from almonium_studio.translations import translation_cefr as cefr

pytestmark = pytest.mark.django_db


@pytest.fixture
def target(settings):
    settings.DIFFICULTY_JUDGES = "claude-code:claude-opus-5-6,codex:gpt-6.2-sol"
    work = Work.objects.create(slug="story", title="Story", author="A", original_language="en")
    source = Edition.objects.create(
        slug="story-en", work=work, language="en", cefr_level="C1", status="published"
    )
    result = Edition.objects.create(
        slug="story-fr",
        work=work,
        language="fr",
        status="review",
        source_edition=source,
        parallel_role="parallel",
        edition_type="machine_translation",
    )
    for i in range(5):
        chapter = Chapter.objects.create(
            edition=result, sequence=i, analysis_role="body" if i else "front"
        )
        ContentBlock.objects.create(
            chapter=chapter,
            edition=result,
            sequence=1,
            block_id=f"p{i}",
            text=f"Texte {i}.",
            block_type="paragraph",
        )
    return result


def answer(request, levels):
    ratings = [
        {"id": str(i), "cefr": level, "evidence": "Texte"} for i, level in enumerate(levels, 1)
    ]
    return outside_calls._record(
        request,
        gateway.route(request["seat"]),
        outside_calls.identity(request),
        {},
        text=json.dumps({"ratings": ratings[::-1]}),
        started=timezone.now(),
    )


def rated(request, rows):
    """Store a judge's answer to one question, with exactly these ratings."""
    return outside_calls._record(
        request,
        gateway.route(request["seat"]),
        outside_calls.identity(request),
        {},
        text=json.dumps({"ratings": rows}),
        started=timezone.now(),
    )


def read(target):
    requests = cefr.plan(cefr.chapters(target), cefr.panel())
    assert len(requests) == 2
    for (request, _), levels in zip(
        requests.values(), [["A2", "B1", "B2", "C1"], ["B1", "B2", "B1", "C1"]], strict=True
    ):
        assert "Texte 0" not in request["input"] and "story" not in request["input"]
        assert request["seat"].endswith(":low")
        answer(request, levels)


def start(target):
    run = cefr.queue(target.pk, dispatch=False)
    PipelineRun.objects.filter(pk=run.pk).update(status="running")
    return run


def test_full_translation_uses_both_judges_and_keeps_reader_copy(target):
    target.reader_supplements = {"chapters": [], "character_cast": [{"name": "Jean"}]}
    target.save()
    read(target)
    run = start(target)
    assert cefr.advance(run.pk) is None
    run.refresh_from_db()
    assert run.status == "succeeded" and run.progress == 100, run.error
    target.refresh_from_db()
    assert (target.cefr_level, target.cefr_level_source) == ("B2", "analysis")
    assert target.reader_supplements["character_cast"] == [{"name": "Jean"}]
    assert [row["cefrEstimate"] for row in public_chapters(target)] == [
        None,
        "B1",
        "B2",
        "B2",
        "C1",
    ]
    assert cefr.queue(target.pk).pk == run.pk
    assert cefr.advance(run.pk) is None
    assert AIRun.objects.count() == 2
    assert run.ai_runs.count() == 2


def test_revision_while_waiting_and_editor_override(target):
    run = start(target)
    target.blocks.filter(block_id="p1").update(text="Changé.")
    cefr.advance(run.pk)
    run.refresh_from_db()
    assert run.status == "cancelled"
    target.cefr_level = "C2"
    target.cefr_level_source = "editor"
    target.save()
    read(target)
    new = start(target)
    cefr.advance(new.pk)
    target.refresh_from_db()
    assert target.cefr_level == "C2"
    assert cefr.current(target).payload["cefr_estimate"] == "B2"


def test_partial_panel_cannot_label_a_book(target, monkeypatch):
    requests = cefr.plan(cefr.chapters(target), cefr.panel())
    one, two = requests.values()
    answer(one[0], ["A2"] * 4)
    run = start(target)
    sent = []

    def send(r):
        sent.append(r)
        return SimpleNamespace(pk="2")

    monkeypatch.setattr(outside_calls, "queue", send)
    monkeypatch.setattr(outside_calls, "answer_of", lambda _: {"status": "queued"})
    assert cefr.advance(run.pk) == 20
    assert cefr.advance(run.pk) == 20
    assert sent == [two[0]]
    assert not cefr.current(target)
    monkeypatch.setattr(outside_calls, "answer_of", lambda _: {"status": "held"})
    assert cefr.advance(run.pk) == 300
    answer(two[0], ["C1"] * 4)
    assert cefr.advance(run.pk) is None
    assert cefr.current(target).payload["cefr_estimate"] == "C1"


def test_split_preserves_all_words_and_keys_by_text(target, monkeypatch):
    monkeypatch.setattr(cefr, "MAX_BYTES", 35)
    phrase = "Bonjour à tout le monde. " * 11
    words = phrase.split()
    assert " ".join(cefr.pieces(phrase.strip())).split() == words
    assert all(len(p.encode()) <= 35 for p in cefr.pieces(phrase.strip()))
    assert set(cefr.plan([(3, phrase)], cefr.panel())) == set(
        cefr.plan([(7, phrase)], cefr.panel())
    )


def test_one_bad_rating_costs_its_passage_and_not_the_others():
    rows = [
        dict(id="1", cefr="C1", evidence="a"),
        dict(id="2", cefr="B1", evidence=" "),
        dict(id="3", cefr="B2", evidence="a"),
        dict(id="3", cefr="B1", evidence="a"),
        dict(id="4", cefr="Z9", evidence="a"),
        dict(id="6", cefr="A2", evidence="a"),
        dict(id="7", cefr="A2", evidence="a"),
    ]
    wanted = {"1", "2", "3", "4", "5", "6"}
    assert cefr.usable(json.dumps({"ratings": rows}), wanted) == {"1": "C1", "6": "A2"}
    assert cefr.usable('{"ratings":[]}', wanted) == {}
    assert cefr.usable("not an answer", wanted) == {}


def test_production_waits_for_fidelity_and_uses_the_corrected_text(target, monkeypatch):
    from almonium_studio.productions import production

    production_run = PipelineRun.objects.create(
        edition=target.source_edition,
        processor_version=production.VERSION,
        idempotency_key="production",
        stage="translate",
        status="running",
        summary={
            "editions": {"fr": str(target.pk)},
            "levels": [],
            "languages": ["fr"],
            "index": 0,
            "since": timezone.now().isoformat(),
            "step": "corrections",
            "settled": {},
            "sign_off": False,
            "promote_to": "",
        },
    )
    assert cefr.queue(target.pk) is None
    target.blocks.filter(block_id="p1").update(text="Après correction.")
    monkeypatch.setattr("almonium_studio.levels.fidelity_audit.open_findings", lambda _: [])
    assert production._corrections(production_run, production_run.summary, "fr")[0] == "wait"
    run = target.pipeline_runs.get(processor_version=cefr.VERSION)
    read(target)
    PipelineRun.objects.filter(pk=run.pk).update(status="running")
    cefr.advance(run.pk)
    assert production._corrections(production_run, production_run.summary, "fr")[0] == "ready"
    assert target.pipeline_runs.count() == 1


def test_bulk_resume_and_republish_only_changed_published_editions(
    target, monkeypatch, django_capture_on_commit_callbacks
):
    from almonium_studio.catalog import tasks
    from almonium_studio.publishing import gate
    from almonium_studio.publishing import tasks as publishing_tasks
    from almonium_studio.translations import tasks as translations_tasks

    sent = []
    monkeypatch.setattr(translations_tasks.assess_translation, "delay", lambda pk: sent.append(pk))
    monkeypatch.setattr(publishing_tasks.publish_edition, "delay", lambda pk: sent.append(pk))
    monkeypatch.setattr(gate, "publication_blocker", lambda e: "")
    monkeypatch.setattr(tasks, "publication_blocker", lambda e: "")
    monkeypatch.setattr(publishing_tasks, "publication_blocker", lambda e: "")
    monkeypatch.setattr(translations_tasks, "publication_blocker", lambda e: "")
    target.status = "published"
    target.cefr_level = "C1"
    target.save()
    read(target)
    run = cefr.queue(target.pk, dispatch=False)
    cefr.dispatch_due()
    cefr.dispatch_due()
    assert sent == [str(run.pk)]
    with django_capture_on_commit_callbacks(execute=True):
        assert cefr.advance(run.pk) is None
    assert sent == [str(run.pk), str(target.pk)]
    assert cefr.queue(target.pk).pk == run.pk


def test_automatic_dispatch_and_refusal_to_grade_private_or_withdrawn(
    target, monkeypatch, django_capture_on_commit_callbacks
):
    from almonium_studio.translations import tasks as translations_tasks

    sent = []
    monkeypatch.setattr(translations_tasks.assess_translation, "delay", lambda pk: sent.append(pk))
    with django_capture_on_commit_callbacks(execute=True):
        job = cefr.queue(target.pk)
        assert cefr.queue(target.pk).pk == job.pk
    assert sent == [str(job.pk)]
    target.withdrawal_requested_at = timezone.now()
    target.save()
    assert cefr.queue(target.pk) is None
    assert cefr.advance(job.pk) is None
    job.refresh_from_db()
    assert job.status == "cancelled"
    target.work.visibility = "private"
    target.work.save()
    target.withdrawal_requested_at = None
    target.save()
    assert cefr.queue(target.pk) is None
    assert not AIRun.objects.exists()


def test_translation_quote_includes_both_readings(target):
    assert cefr.estimate(target) > 0


def half_read(target, monkeypatch):
    """One judge rated all four passages; the other left the fourth out. What is sent next."""
    requests = cefr.plan(cefr.chapters(target), cefr.panel())
    one, two = requests.values()
    answer(one[0], ["A2"] * 4)
    answer(two[0], ["B2"] * 3)
    sent = []

    def send(request):
        sent.append(request)
        return SimpleNamespace(pk="2")

    monkeypatch.setattr(outside_calls, "queue", send)
    monkeypatch.setattr(outside_calls, "answer_of", lambda _: {"status": "queued"})
    return requests, two[0], sent


def test_a_passage_left_out_is_asked_about_alone_and_the_other_ratings_are_kept(
    target, monkeypatch
):
    requests, incomplete, sent = half_read(target, monkeypatch)
    run = start(target)
    assert cefr.advance(run.pk) == 20
    assert len(sent) == 1 and sent[0]["seat"] == incomplete["seat"]
    assert outside_calls.identity(sent[0]) not in requests
    assert json.loads(sent[0]["input"]) == [{"id": "4", "text": "Texte 4."}]
    rated(sent[0], [dict(id="4", cefr="C2", evidence="Texte")])
    assert cefr.advance(run.pk) is None
    chapters = cefr.current(target).payload["chapters"]
    assert [chapters[str(i)]["cefr_estimate"] for i in range(1, 5)] == ["B2", "B2", "B2", "C2"]
    assert len(sent) == 1


def test_a_run_that_failed_on_one_passage_is_started_again_with_a_new_question(target, monkeypatch):
    _, _, sent = half_read(target, monkeypatch)
    run = start(target)
    assert cefr.advance(run.pk) == 20
    # each follow-up that comes back no good is followed by another question, never by
    # the stored answer to the one before
    for asked in range(1, cefr.FOLLOW_UPS):
        rated(sent[-1], [dict(id="4", cefr="C2", evidence="")])
        assert cefr.advance(run.pk) == 20
        assert len(sent) == asked + 1
    rated(sent[-1], [dict(id="4", cefr="C2", evidence="")])
    assert cefr.advance(run.pk) is None
    run.refresh_from_db()
    assert run.status == "failed" and "without a usable rating" in run.error
    assert not cefr.current(target)

    assert cefr.queue(target.pk, reviewed=True).status == "failed"
    again = cefr.queue(target.pk, reviewed=True, restart=True, dispatch=False)
    assert (again.pk, again.status) == (run.pk, "queued")
    PipelineRun.objects.filter(pk=run.pk).update(status="running")
    assert cefr.advance(run.pk) == 20
    # only the one passage is asked about, and in a question nobody has answered
    assert len(sent) == cefr.FOLLOW_UPS + 1
    assert len({outside_calls.identity(request) for request in sent}) == len(sent)
    assert all(json.loads(r["input"]) == [{"id": "4", "text": "Texte 4."}] for r in sent)
    rated(sent[-1], [dict(id="4", cefr="C1", evidence="Texte")])
    assert cefr.advance(run.pk) is None
    run.refresh_from_db()
    assert run.status == "succeeded", run.error
    assert cefr.current(target).payload["chapters"]["4"]["cefr_estimate"] == "C1"


def test_an_answer_to_the_earlier_whole_batch_question_is_still_used(target, monkeypatch):
    _, incomplete, sent = half_read(target, monkeypatch)
    answer(cefr.whole_batch_again(incomplete, 4), ["C1"] * 4)
    run = start(target)
    assert cefr.advance(run.pk) is None
    assert sent == []
    # the first answer's three ratings stand; only the passage it left out is taken from
    # the second
    chapters = cefr.current(target).payload["chapters"]
    assert [chapters[str(i)]["cefr_estimate"] for i in range(1, 5)] == ["B2", "B2", "B2", "C1"]


def test_a_broken_call_is_asked_again_after_a_wait_and_three_fail_the_run(target, monkeypatch):
    requests = cefr.plan(cefr.chapters(target), cefr.panel())
    answer(next(iter(requests.values()))[0], ["A2"] * 4)
    run = start(target)
    monkeypatch.setattr(outside_calls, "queue", lambda request: SimpleNamespace(pk="2"))
    monkeypatch.setattr(
        outside_calls, "answer_of", lambda _: {"status": "failed", "error": "The CLI broke."}
    )
    waits = [cefr.advance(run.pk) for _ in range(6)]
    assert waits == [20, cefr.FAILED_CALL_WAIT, 20, cefr.FAILED_CALL_WAIT, 20, None]
    run.refresh_from_db()
    assert (run.status, run.error) == ("failed", "The CLI broke.")


def test_production_starts_a_failed_assessment_again_and_holds_it_by_circumstance(
    target, monkeypatch
):
    from almonium_studio.productions import production

    state = {
        "editions": {"fr": str(target.pk)},
        "levels": [],
        "languages": ["fr"],
        "index": 0,
        "since": timezone.now().isoformat(),
        "step": "corrections",
        "settled": {},
        "starts": {},
        "log": [],
        "sign_off": False,
        "promote_to": "",
    }
    production_run = PipelineRun.objects.create(
        edition=target.source_edition,
        processor_version=production.VERSION,
        idempotency_key="production",
        stage="translate",
        status="running",
        summary=state,
    )
    monkeypatch.setattr("almonium_studio.levels.fidelity_audit.open_findings", lambda _: [])
    assert production._corrections(production_run, state, "fr")[0] == "wait"
    run = target.pipeline_runs.get(processor_version=cefr.VERSION)

    def fail():
        PipelineRun.objects.filter(pk=run.pk).update(status="failed", error="The CLI broke.")

    for started in range(1, production.STARTS + 1):
        fail()
        assert production._corrections(production_run, state, "fr")[0] == "wait"
        run.refresh_from_db()
        assert (run.status, run.error) == ("queued", "")
        assert state["starts"] == {"assess fr": started}
    fail()
    with pytest.raises(production.Held) as held:
        production._corrections(production_run, state, "fr")
    assert "The CLI broke." in str(held.value)
    # a hold the timer lifts: the translation is asked about again, not left for a person
    assert held.value.causes & production.CIRCUMSTANTIAL_HOLDS
    assert target.pipeline_runs.count() == 1


def test_ordered_publication_waits_for_both_jobs(target, monkeypatch):

    from almonium_studio.catalog import tasks
    from almonium_studio.publishing import gate
    from almonium_studio.publishing import tasks as publishing_tasks
    from almonium_studio.translations import tasks as translations_tasks

    target.auto_publish = True
    target.status = "ready"
    target.save()
    sent = []
    monkeypatch.setattr(publishing_tasks.publish_edition, "delay", lambda pk: sent.append(pk))
    monkeypatch.setattr(
        gate, "publication_blocker", lambda e: "" if e.cefr_level else "A level is required."
    )
    monkeypatch.setattr(
        tasks, "publication_blocker", lambda e: "" if e.cefr_level else "A level is required."
    )
    monkeypatch.setattr(
        publishing_tasks,
        "publication_blocker",
        lambda e: "" if e.cefr_level else "A level is required.",
    )
    monkeypatch.setattr(
        translations_tasks,
        "publication_blocker",
        lambda e: "" if e.cefr_level else "A level is required.",
    )
    from almonium_studio.catalog.models import WaitingJob

    translations_tasks.publish_assessed_translation.run(str(target.pk))
    assert (
        WaitingJob.objects.get(task=translations_tasks.publish_assessed_translation.name).tries == 1
    )
    assert sent == []
    target.cefr_level = "B2"
    target.save()
    translations_tasks.publish_assessed_translation.run(str(target.pk))
    assert sent == [str(target.pk)]


def test_a_held_judge_leaves_slots_for_the_remaining_batches(target, monkeypatch):
    monkeypatch.setattr(cefr, "MAX_SECTIONS", 1)
    run = start(target)
    sent = []

    def send(request):
        sent.append(request)
        return SimpleNamespace(pk=str(len(sent)))

    monkeypatch.setattr(outside_calls, "queue", send)
    monkeypatch.setattr(outside_calls, "answer_of", lambda _: {"status": "held"})
    assert cefr.advance(run.pk) == 20
    assert len(sent) == 4
    for request in sent:
        if request["seat"].startswith("codex:"):
            answer(request, ["B1"])
    assert cefr.advance(run.pk) == 20
    assert len(sent) == 6
    assert all(r["seat"].startswith("codex:") for r in sent[4:])
    for request in sent[4:]:
        answer(request, ["B1"])
    assert 0 < cefr.advance(run.pk) <= 300
    assert not cefr.current(target)
    assert cefr.advance(run.pk) == 20
    assert len(sent) == 10
    for request in sent[6:]:
        assert request["seat"].startswith("claude-code:")
        answer(request, ["B2"])
    assert cefr.advance(run.pk) is None
    assert cefr.current(target)
