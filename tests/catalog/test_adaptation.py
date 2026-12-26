import json
import uuid

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from almonium_studio.catalog.models import (
    AIRun,
    Chapter,
    ContentBlock,
    Edition,
    PromptTemplate,
    Work,
)
from almonium_studio.levels.adaptation import (
    PROMPT_NAME,
    change_diff,
    pilot_context,
    queue_pilot,
    run_pilot,
    word_diff,
)
from almonium_studio.storage.purge import purge_edition

pytestmark = pytest.mark.django_db


@pytest.fixture
def application(chapter, monkeypatch):
    from almonium_studio.catalog.models import PipelineRun
    from almonium_studio.levels.pilot_difficulty import judge_specs

    monkeypatch.setattr(
        "almonium_studio.catalog.tasks.refresh_edition_after_revision.delay", lambda _: None
    )
    monkeypatch.setattr("almonium_studio.levels.tasks.reassess_applied_pilot.delay", lambda _: None)
    for block in chapter.blocks.all():
        block.align_group = uuid.uuid4()
        block.save()
    run = queue_pilot(chapter.edition_id, chapter.id, dispatch=False)
    run_pilot(run.id, provider=Provider())
    PipelineRun.objects.create(
        edition=chapter.edition,
        stage="adapt",
        processor_version="pilot-difficulty-v1",
        input_hash="test",
        idempotency_key="test-pilot-assessment",
        status="succeeded",
        summary={
            "pilot_id": str(run.id),
            "spec": judge_specs("en")[0],
            "assessment": {"max_level": "B2"},
        },
    )
    target = Edition.objects.create(
        work=chapter.edition.work,
        source_edition=chapter.edition,
        slug="target",
        title="Draft",
        language="en",
        edition_type="adaptation",
        status="ready",
    )
    tc = Chapter.objects.create(edition=target, sequence=chapter.sequence)
    for block in chapter.blocks.all():
        ContentBlock.objects.create(
            edition=target,
            chapter=tc,
            block_id=block.block_id,
            sequence=block.sequence,
            block_type=block.block_type,
            text=block.text,
            align_group=block.align_group,
            attributes={"adaptation": {"target_level": "B2"}},
        )
    return run, target, tc


def test_apply_whole_pilot_preserves_identity_audit_and_review_gate(application):
    from almonium_studio.levels.pilot_application import apply_pilot, chapter_revision

    run, target, chapter = application
    ids = list(chapter.blocks.values_list("id", "align_group"))
    count = apply_pilot(
        pilot_id=run.id,
        target_id=target.id,
        expected_revision=chapter_revision(chapter),
        editor=None,
        notes="Reviewed for fidelity.",
    )
    assert count == 1
    assert chapter.blocks.get(block_id="b1").text == "Before dawn, he left."
    assert list(chapter.blocks.values_list("id", "align_group")) == ids
    assert run.edition.blocks.get(block_id="b1").text == "Ere dawn, he departed."
    revision = target.block_revisions.get()
    assert revision.previous_text == "Ere dawn, he departed."
    assert str(run.id) in revision.notes
    assert target.warnings.get().code == "adaptation_chapter_replaced"
    target.refresh_from_db()
    assert target.status == "review"
    assert (
        apply_pilot(
            pilot_id=run.id,
            target_id=target.id,
            expected_revision=chapter_revision(chapter),
            editor=None,
            notes="Retry",
        )
        == 0
    )


def test_a_pilot_the_judges_earlier_versions_assessed_can_be_applied(application, settings):
    """An assessment stands when the judge's model moves to its next version."""

    from almonium_studio.catalog.models import PipelineRun
    from almonium_studio.levels.pilot_application import apply_pilot, chapter_revision
    from almonium_studio.levels.pilot_difficulty import judge_specs

    run, target, chapter = application
    PipelineRun.objects.filter(processor_version="pilot-difficulty-v1").delete()
    settings.DIFFICULTY_JUDGES = "claude-code:claude-opus-5-5,codex:gpt-6.1-sol"
    for index, spec in enumerate(judge_specs("en")):
        PipelineRun.objects.create(
            edition=run.edition,
            stage="adapt",
            processor_version="pilot-difficulty-v1",
            input_hash=f"earlier-{index}",
            idempotency_key=f"earlier-pilot-assessment-{index}",
            status="succeeded",
            summary={"pilot_id": str(run.id), "spec": spec, "assessment": {"max_level": "B2"}},
        )

    settings.DIFFICULTY_JUDGES = "claude-code:claude-opus-5-6,codex:gpt-6.2-sol"

    assert (
        apply_pilot(
            pilot_id=run.id,
            target_id=target.id,
            expected_revision=chapter_revision(chapter),
            editor=None,
            notes="Reviewed for fidelity.",
        )
        == 1
    )


def test_applied_pilot_review_item_points_at_the_replaced_chapter(application, client):
    from almonium_studio.catalog.review_items import review_items
    from almonium_studio.levels.pilot_application import apply_pilot, chapter_revision

    run, target, chapter = application
    apply_pilot(
        pilot_id=run.id,
        target_id=target.id,
        expected_revision=chapter_revision(chapter),
        editor=None,
        notes="Reviewed for fidelity.",
    )
    warning = target.warnings.get(code="adaptation_chapter_replaced")
    assert warning.pipeline_run_id == run.id
    assert warning.source_ref == f"pilot:{run.id}"
    assert warning.message.startswith("Chapter I replaced from pilot")

    (item,) = review_items(target)
    assert "beside the source with word changes" in item["guidance"]
    labels = {link["label"]: link["url"] for link in item["links"]}
    reader = reverse("catalog:edition-reader", args=[target.id])
    # An adaptation with a source is parallel by construction: the link opens
    # the source beside it with the word changes shown.
    parallel = f"parallel={target.source_edition_id}&diff=1"
    assert labels["Read Chapter I beside the source"] == f"{reader}?chapter=1&{parallel}"
    assert labels["Text corrections"] == "#text-corrections"

    staff = get_user_model().objects.create_user("staff", is_staff=True)
    client.force_login(staff)
    content = client.get(reverse("catalog:edition-detail", args=[target.id])).content.decode()
    assert 'class="review-item review-item-warning"' in content
    # each correction prints as one diff: what went in red, what came in green
    panel = content[content.index('id="text-corrections"') :]
    assert '<p class="word-diff change-diff">' in panel
    assert "<del>" in panel and "<ins>" in panel
    assert 'title="adaptation_chapter_replaced"' in content
    link = f'<a href="{reader}?chapter=1&amp;{parallel.replace("&", "&amp;")}">'
    assert f"{link}Read Chapter I beside the source</a>" in content
    assert 'id="text-corrections"' in content


def test_legacy_review_item_recovers_the_pilot_from_its_message(application):
    from almonium_studio.catalog.models import QAWarning
    from almonium_studio.catalog.review_items import review_item

    run, target, chapter = application
    target.parallel_role = Edition.ParallelRole.PARALLEL
    target.save(update_fields=["parallel_role"])
    legacy = QAWarning.objects.create(
        edition=target,
        code="adaptation_chapter_replaced",
        severity="warning",
        message=f"Chapter IV replaced from reviewed pilot {run.id}. Check it.",
    )
    fidelity = QAWarning.objects.create(
        edition=target,
        code="adaptation_fidelity_review",
        severity="warning",
        message="AI B2 adaptation: review fidelity.",
    )
    reader = reverse("catalog:edition-reader", args=[target.id])
    parallel = f"parallel={target.source_edition_id}&diff=1"

    links = {link["label"]: link["url"] for link in review_item(target, legacy)["links"]}
    assert links["Read Chapter I beside the source"] == f"{reader}?chapter=1&{parallel}"

    item = review_item(target, fidelity)
    assert "Run the fidelity audit below" in item["guidance"]

    # once a production looks after the book, the card says what it is doing instead
    from almonium_studio.catalog.models import PipelineRun
    from almonium_studio.productions.production import VERSION

    production = PipelineRun.objects.create(
        edition=target.source_edition,
        stage=PipelineRun.Stage.ADAPT,
        processor_version=VERSION,
        status=PipelineRun.Status.RUNNING,
        input_hash="",
        idempotency_key="production-of-the-source",
        summary={},
    )
    assert review_item(target, fidelity)["guidance"].startswith(
        "The automatic production is under way and closes this item itself"
    )
    production.status = PipelineRun.Status.FAILED
    production.error = "B2 held: 'book B2' was started 2 times and did not finish."
    production.save()
    guidance = review_item(target, fidelity)["guidance"]
    assert guidance.startswith("The automatic production held this book: B2 held: 'book B2'")
    assert "requeue_held" in guidance
    links = {link["label"]: link["url"] for link in item["links"]}
    assert links["Read beside the source"] == f"{reader}?chapter=1&{parallel}"
    # The alignment workspace pairs texts that share no paragraphs; for a level it answers 404.
    assert "Paired review workspace" not in links


@pytest.mark.parametrize(
    "problem",
    [
        "stale_target",
        "stale_source",
        "published",
        "wrong_source",
        "missing_judge",
        "bad_group",
        "active_job",
        "partial",
    ],
)
def test_apply_pilot_rejects_unsafe_targets_atomically(application, problem):
    from almonium_studio.catalog.models import PipelineRun
    from almonium_studio.levels.pilot_application import apply_pilot, chapter_revision

    run, target, chapter = application
    expected = chapter_revision(chapter)
    if problem == "stale_target":
        chapter.blocks.filter(block_id="b1").update(text="Staff correction.")
    elif problem == "stale_source":
        run.edition.blocks.filter(block_id="b1").update(text="Revised original.")
    elif problem == "published":
        target.status = "published"
        target.save()
    elif problem == "wrong_source":
        target.source_edition = None
        target.save()
    elif problem == "missing_judge":
        run.edition.pipeline_runs.filter(processor_version="pilot-difficulty-v1").delete()
    elif problem == "bad_group":
        chapter.blocks.filter(block_id="b1").update(align_group=uuid.uuid4())
        expected = chapter_revision(chapter)
    elif problem == "active_job":
        PipelineRun.objects.create(
            edition=target,
            stage="sentences",
            input_hash="busy",
            idempotency_key="busy",
            status="running",
        )
    elif problem == "partial":
        run.summary = {**run.summary, "block_ids": ["b1"]}
        run.save()
    with pytest.raises(ValueError):
        apply_pilot(
            pilot_id=run.id,
            target_id=target.id,
            expected_revision=expected,
            editor=None,
            notes="Reviewed",
        )
    assert not target.block_revisions.exists()


def test_apply_pilot_staff_post(application, client):
    from almonium_studio.levels.pilot_application import chapter_revision

    run, target, chapter = application
    url = reverse("catalog:apply-adaptation-pilot", args=[run.edition_id, run.id])
    assert client.post(url).status_code == 302
    editor = get_user_model().objects.create_user("apply-staff", is_staff=True)
    client.force_login(editor)
    assert client.get(url).status_code == 405
    response = client.post(
        url, {"target_choice": f"{target.id}:{chapter_revision(chapter)}", "notes": "Reviewed"}
    )
    assert response.status_code == 302
    assert target.block_revisions.get().editor == editor


@pytest.mark.parametrize("target_level", ["B1", "B2"])
def test_pilot_blind_assessment_is_cached_and_displayed(chapter, target_level):
    from almonium_studio.levels.pilot_difficulty import assess_pilot

    run = queue_pilot(chapter.edition_id, chapter.id, dispatch=False, target_level=target_level)
    run_pilot(run.id, provider=Provider())

    class Judge:
        calls = 0

        def respond(self, body):
            self.calls += 1
            data = json.loads(body["input"])
            assert "target_level" not in data
            assert "author" not in data
            assert "Before dawn, he left." in str(data)
            result = {
                "cefr_estimate": "B1",
                "confidence": 0.7,
                "archaism_score": 0.0,
                "modernisation_would_help": False,
                "evidence": [
                    {
                        "block_id": "b1",
                        "quote": "Before dawn",
                        "dimension": "syntax",
                        "explanation": "Direct narration.",
                    }
                ],
                "spoiler_free_description": "A traveler sets out on a journey before sunrise.",
                "recap": "He leaves.",
                "hard_words": [],
                "themes": [],
                "characters": [],
                "setting": "",
                "content_flags": [],
            }
            return {
                "status": "completed",
                "usage": {"input_tokens": 100, "output_tokens": 100},
                "output": [
                    {
                        "type": "message",
                        "content": [{"type": "output_text", "text": json.dumps(result)}],
                    }
                ],
            }

    judge = Judge()
    result = assess_pilot(run.id, provider=judge)
    assert result["cefr_estimate"] == "B1"
    assert assess_pilot(run.id, provider=judge) == result
    assert judge.calls == 1
    run.refresh_from_db()
    assert run.summary["difficulty_check"] == result
    assert pilot_context(run)["rows"]
    chapter.blocks.filter(block_id="b1").update(text="Changed.")
    with pytest.raises(ValueError, match="source changed"):
        assess_pilot(run.id, provider=judge)


class PanelJudge:
    """Answers each reading with the next level in the list."""

    def __init__(self, levels):
        self.levels = list(levels)
        self.models = []

    def respond(self, body):
        self.models.append(body["model"])
        result = {
            "cefr_estimate": self.levels[len(self.models) - 1],
            "confidence": 0.7,
            "archaism_score": 0.0,
            "modernisation_would_help": False,
            "evidence": [
                {
                    "block_id": "b1",
                    "quote": "Before dawn",
                    "dimension": "syntax",
                    "explanation": "Direct narration.",
                }
            ],
            "spoiler_free_description": "A traveler sets out on a journey before sunrise.",
            "recap": "He leaves.",
            "hard_words": [],
            "themes": [],
            "characters": [],
            "setting": "",
            "content_flags": [],
        }
        return {
            "status": "completed",
            "usage": {"input_tokens": 1000, "output_tokens": 100},
            "output": [
                {
                    "type": "message",
                    "content": [{"type": "output_text", "text": json.dumps(result)}],
                }
            ],
        }


def test_judges_who_disagree_read_three_times_and_one_at_the_target_is_enough(chapter, settings):
    from almonium_studio.levels.adaptation_floor import probe_spec
    from almonium_studio.levels.pilot_difficulty import assess_pilot, holds, lowest_reading

    run = queue_pilot(chapter.edition_id, chapter.id, dispatch=False, target_level="B1")
    run_pilot(run.id, provider=Provider())
    settings.DIFFICULTY_JUDGES = "claude-code:claude-opus-5-5,codex:gpt-6.1-sol"
    settings.DIFFICULTY_READINGS = 3
    # Their first readings differ, B1 and B2, so each reads twice more: the first judge
    # wavers once and lands on B1, the second lands on B2.
    judge = PanelJudge(["B1", "B2", "B2", "B1", "B2", "B1"])

    result = assess_pilot(run.id, provider=judge)

    assert judge.models == [
        "claude-opus-5-5",
        "gpt-6.1-sol",
        "claude-opus-5-5",
        "claude-opus-5-5",
        "gpt-6.1-sol",
        "gpt-6.1-sol",
    ]
    assert result["judges"] == [
        {"model": "claude-opus-5-5", "level": "B1", "readings": ["B1", "B2", "B1"]},
        {"model": "gpt-6.1-sol", "level": "B2", "readings": ["B2", "B2", "B1"]},
    ]
    # the stricter judge's middle reading is the level kept with the text
    assert result["max_level"] == "B2"
    # the other judge's is what the text holds: B1, and no level below it
    assert lowest_reading(result) == "B1"
    assert holds(result, "B1") and not holds(result, "A2")
    assert result["model"] == "claude-opus-5-5 + gpt-6.1-sol"
    # a plan judge's reading costs the share of the plan it used, not nothing, and the sum
    # is exact: a float's long tail would be printed on the pilot's page
    assert float(result["cost_usd"]) > 0
    assert len(result["cost_usd"].partition(".")[2]) <= 6
    # nothing is read again for the same pilot under the same panel
    assert assess_pilot(run.id, provider=judge) == result
    assert len(judge.models) == 6
    # a probe judged by this panel says so, and so is a different probe
    spec = probe_spec("B1", "en")
    assert (spec["judge_model"], spec["judge_readings"]) == ("claude-opus-5-5 + gpt-6.1-sol", 3)


def test_judges_whose_first_readings_agree_read_once(chapter, settings):
    from almonium_studio.levels.pilot_difficulty import assess_pilot

    run = queue_pilot(chapter.edition_id, chapter.id, dispatch=False, target_level="B1")
    run_pilot(run.id, provider=Provider())
    settings.DIFFICULTY_JUDGES = "claude-code:claude-opus-5-5,codex:gpt-6.1-sol"
    settings.DIFFICULTY_READINGS = 3
    judge = PanelJudge(["B1", "B1"])

    result = assess_pilot(run.id, provider=judge)

    assert judge.models == ["claude-opus-5-5", "gpt-6.1-sol"]
    assert result["max_level"] == "B1"
    assert result["judges"] == [
        {"model": "claude-opus-5-5", "level": "B1", "readings": ["B1"]},
        {"model": "gpt-6.1-sol", "level": "B1", "readings": ["B1"]},
    ]
    assert assess_pilot(run.id, provider=judge) == result and len(judge.models) == 2


def test_a_judge_is_not_failed_for_prose_no_reader_sees_and_is_asked_again_when_rejected(
    chapter,
):
    from almonium_studio.levels.pilot_difficulty import assess_pilot

    run = queue_pilot(chapter.edition_id, chapter.id, dispatch=False)
    run_pilot(run.id, provider=Provider())

    class Judge(PanelJudge):
        def respond(self, body):
            response = super().respond(body)
            content = response["output"][0]["content"][0]
            result = json.loads(content["text"])
            if len(self.models) == 1:
                # the first answer cites words that are not in the text
                result["evidence"][0]["quote"] = "words the chapter never says"
            # a gloss the language detector takes for Spanish
            result["hard_words"] = [
                {
                    "block_id": "b1",
                    "surface": "dawn",
                    "explanation": "Financial protection against specified losses or damage.",
                }
            ]
            content["text"] = json.dumps(result)
            return response

    judge = Judge(["B2", "B2"])

    assert assess_pilot(run.id, provider=judge)["max_level"] == "B2"
    assert len(judge.models) == 2


def _chapter_written_from_a_pilot(chapter, settings, monkeypatch, judge):
    """A pilot of the chapter read by both judges, and the adaptation it was written into."""

    from almonium_studio.levels.pilot_application import apply_pilot, chapter_revision
    from almonium_studio.levels.pilot_difficulty import assess_pilot

    settings.DIFFICULTY_JUDGES = "claude-code:claude-opus-5-5,codex:gpt-6.1-sol"
    settings.DIFFICULTY_READINGS = 3
    for task in (
        "catalog.tasks.refresh_edition_after_revision",
        "levels.tasks.reassess_applied_pilot",
    ):
        monkeypatch.setattr(f"almonium_studio.{task}.delay", lambda _: None)
    for block in chapter.blocks.all():
        block.align_group = uuid.uuid4()
        block.save()
    pilot = queue_pilot(chapter.edition_id, chapter.id, dispatch=False, target_level="B1")
    run_pilot(pilot.id, provider=Provider())
    assert assess_pilot(pilot.id, provider=judge)["max_level"] == "B1"
    target = Edition.objects.create(
        work=chapter.edition.work,
        source_edition=chapter.edition,
        slug="target",
        title="Draft",
        language="en",
        edition_type="adaptation",
        status="ready",
    )
    written = Chapter.objects.create(edition=target, sequence=chapter.sequence)
    for block in chapter.blocks.all():
        ContentBlock.objects.create(
            edition=target,
            chapter=written,
            block_id=block.block_id,
            sequence=block.sequence,
            block_type=block.block_type,
            text=block.text,
            align_group=block.align_group,
            attributes={"adaptation": {"target_level": "B1"}},
        )
    apply_pilot(
        pilot_id=pilot.id,
        target_id=target.id,
        expected_revision=chapter_revision(written),
        editor=None,
        notes="Reviewed for fidelity.",
    )
    return target, written


def test_a_chapter_written_from_a_pilot_is_not_read_again_by_the_judges_who_read_the_pilot(
    chapter, settings, monkeypatch
):
    """The pilot is judged on the source edition and the chapter on the adaptation: one text."""

    from almonium_studio.levels.adaptation_wording import check_chapter

    judge = PanelJudge(["B1", "B1"])
    target, written = _chapter_written_from_a_pilot(chapter, settings, monkeypatch, judge)

    verdict = check_chapter(target, written, provider=judge)

    assert judge.models == ["claude-opus-5-5", "gpt-6.1-sol"]
    assert verdict["max_level"] == "B1"
    assert [found["level"] for found in verdict["judges"]] == ["B1", "B1"]


def test_a_pilots_reading_in_another_language_is_not_what_the_chapters_readers_are_shown(
    chapter, settings, monkeypatch
):
    """A pilot's judge is not held to the book's language; a chapter's is, for its readers."""

    from almonium_studio.levels.adaptation_wording import check_chapter

    spanish = (
        "Un viajero considera el camino antes del amanecer y piensa en todo lo que ha dejado "
        "atrás, en la casa de su padre y en los años que no volverán."
    )

    class Slips(PanelJudge):
        def respond(self, body):
            response = super().respond(body)
            if len(self.models) <= 2:
                content = response["output"][0]["content"][0]
                result = json.loads(content["text"])
                result["spoiler_free_description"] = result["recap"] = spanish
                content["text"] = json.dumps(result)
            return response

    judge = Slips(["B1", "B1", "B1", "B1"])
    target, written = _chapter_written_from_a_pilot(chapter, settings, monkeypatch, judge)
    assert len(judge.models) == 2

    verdict = check_chapter(target, written, provider=judge)

    assert len(judge.models) == 4
    assert verdict["windows"][0]["recap"] == "He leaves."


def test_a_pilots_judge_is_asked_about_the_wording_alone(chapter):
    from almonium_studio.ai.chapter_analysis import SYSTEM_PROMPT
    from almonium_studio.levels.pilot_difficulty import assess_pilot

    run = queue_pilot(chapter.edition_id, chapter.id, dispatch=False)
    run_pilot(run.id, provider=Provider())
    asked = []

    class Judge(PanelJudge):
        def respond(self, body):
            asked.append(body["instructions"])
            return super().respond(body)

    result = assess_pilot(run.id, provider=Judge(["B2"]))

    # the library's rubric, then the instruction that an adaptation's ideas do not raise it
    assert asked[0].startswith(SYSTEM_PROMPT)
    assert "WORDING ONLY" in asked[0] and "allusion" in asked[0]
    # another question is another prompt version, so no earlier assessment answers for it
    assert result["prompt_version"] == 5


def test_a_pilot_is_applied_only_when_every_judge_put_it_at_the_target(application, settings):
    from almonium_studio.levels.pilot_application import apply_pilot, chapter_revision

    run, target, chapter = application
    # the fixture's assessment is the chapter-analysis model's; this panel never judged the pilot
    settings.DIFFICULTY_JUDGES = "claude-code:claude-opus-5-5,codex:gpt-6.1-sol"

    with pytest.raises(ValueError, match="current, complete assessment"):
        apply_pilot(
            pilot_id=run.id,
            target_id=target.id,
            expected_revision=chapter_revision(chapter),
            editor=None,
            notes="Reviewed for fidelity.",
        )


def test_editorial_feedback_is_versioned_without_mutating_source(chapter):
    first = queue_pilot(chapter.edition_id, chapter.id, dispatch=False)
    revised = queue_pilot(
        chapter.edition_id, chapter.id, dispatch=False, editorial_feedback="Keep uncertainty."
    )
    assert first.id != revised.id
    assert (
        queue_pilot(
            chapter.edition_id, chapter.id, dispatch=False, editorial_feedback="Keep uncertainty."
        ).id
        == revised.id
    )
    assert (
        first.ai_runs.get().request_payload["source"]
        == revised.ai_runs.get().request_payload["source"]
    )
    assert "Keep uncertainty." in revised.ai_runs.get().request_payload["body"]["instructions"]
    run_pilot(revised.id, provider=Provider())
    assert pilot_context(revised)["stale"] is False
    with pytest.raises(ValueError, match="4,000"):
        queue_pilot(chapter.edition_id, chapter.id, dispatch=False, editorial_feedback="x" * 4001)


@pytest.fixture
def chapter(settings, monkeypatch):
    settings.OPENAI_API_KEY = "fake"
    settings.OPENAI_TRANSLATION_QUALITY_MODEL = "test-model"
    monkeypatch.setattr("almonium_studio.levels.tasks.adapt_chapter_pilot.delay", lambda _: None)
    work = Work.objects.create(slug="pilot", title="A book")
    edition = Edition.objects.create(
        work=work, slug="pilot-en", language="en", cefr_level="C1", status="ready"
    )
    chapter = Chapter.objects.create(edition=edition, sequence=1, title="Chapter I")
    for sequence, text in enumerate(["Chapter I", "Ere dawn, he departed.", "He was afraid."]):
        ContentBlock.objects.create(
            edition=edition,
            chapter=chapter,
            sequence=sequence,
            block_id=f"b{sequence}",
            block_type="heading" if sequence == 0 else "paragraph",
            text=text,
        )
    return chapter


class Provider:
    def __init__(self, hook=None):
        self.calls = 0
        self.hook = hook

    def respond(self, body):
        self.calls += 1
        source = json.loads(body["input"])
        blocks = [
            {"block_id": b["block_id"], "text": b["text"], "decision": "kept", "reason": ""}
            for b in source["blocks"]
        ]
        blocks[1].update(
            text="Before dawn, he left.", decision="adapted", reason="Simpler vocabulary."
        )
        response = {
            "id": "test-response",
            "status": "completed",
            "output": [
                {
                    "type": "message",
                    "content": [
                        {
                            "type": "output_text",
                            "text": json.dumps({"blocks": blocks, "review_notes": []}),
                        }
                    ],
                }
            ],
            "usage": {"input_tokens": 1000, "output_tokens": 100},
        }
        if self.hook:
            self.hook(response)
        return response


def test_pilot_preserves_original_and_reuses_success(chapter):
    original = list(chapter.blocks.values_list("text", flat=True))
    run = queue_pilot(chapter.edition_id, chapter.id)
    provider = Provider()
    run_pilot(run.id, provider=provider)
    run_pilot(run.id, provider=provider)
    assert queue_pilot(chapter.edition_id, chapter.id).id == run.id
    run.refresh_from_db()
    chapter.edition.refresh_from_db()
    assert provider.calls == 1
    assert run.status == "succeeded"
    assert run.summary["kept"] == 2
    assert list(chapter.blocks.values_list("text", flat=True)) == original
    assert chapter.edition.cefr_level == "C1"
    assert chapter.edition.status == "ready"
    assert Edition.objects.count() == 1
    assert len(pilot_context(run)["rows"]) == 3
    assert not pilot_context(run)["stale"]
    assert run.ai_runs.get().estimated_cost_usd > 0


def test_a_plan_seat_writes_the_pilot_without_an_api_key(chapter, settings):
    from almonium_studio.ai.pricing import list_cost
    from almonium_studio.levels.adaptation_floor import probe_spec
    from almonium_studio.levels.book_adaptation import generation_spec

    api_run = queue_pilot(chapter.edition_id, chapter.id, target_level="B1")
    settings.ADAPTATION_GENERATOR = "codex:gpt-6-astra"
    settings.OPENAI_API_KEY = ""

    run = queue_pilot(chapter.edition_id, chapter.id, target_level="B1")
    provider = Provider()
    run_pilot(run.id, provider=provider)

    run.refresh_from_db()
    ai = run.ai_runs.get()
    # another writer is another pilot, with its own configuration and its own ledger line
    assert run.id != api_run.id
    assert run.status == "succeeded"
    assert (ai.model_configuration.provider, ai.model_configuration.model) == (
        "codex",
        "gpt-6-astra",
    )
    assert ai.model_configuration.name != api_run.ai_runs.get().model_configuration.name
    assert ai.request_payload["body"]["model"] == "gpt-6-astra"
    # B1 keeps its own effort unless the seat names one
    assert ai.request_payload["body"]["reasoning"] == {"effort": "high"}
    # it cost the share of the plan it used: more than nothing, less than the list price
    at_list = list_cost("gpt-6-astra", input_tokens=1000, cached_input_tokens=0, output_tokens=100)
    assert 0 < ai.estimated_cost_usd < at_list
    # a probe or a book generated by this seat says so, and so is a different probe or book
    assert probe_spec("B1", "en")["generation_provider"] == "codex"
    assert generation_spec("B1", "en")["model"] == "gpt-6-astra"


def test_a_seat_can_name_the_effort(chapter, settings):
    settings.ADAPTATION_GENERATOR = "codex:gpt-6.1-sol:medium"

    run = queue_pilot(chapter.edition_id, chapter.id, target_level="B1")

    assert run.ai_runs.get().request_payload["body"]["reasoning"] == {"effort": "medium"}


def test_the_api_seat_keeps_the_specs_past_runs_were_saved_with(chapter):
    from almonium_studio.levels.adaptation_floor import probe_spec
    from almonium_studio.levels.book_adaptation import generation_spec

    assert "generation_provider" not in probe_spec("B1", "en")
    assert probe_spec("B1", "en")["generation_model"] == "test-model"
    assert "provider" not in generation_spec("B2", "en")


def test_a_heading_the_adapter_changed_is_put_back_and_the_answer_is_kept(chapter):
    """What a heading must say is known; the rest of the answer is not thrown away for it."""

    run = queue_pilot(chapter.edition_id, chapter.id)

    def retitle(response):
        content = response["output"][0]["content"][0]
        data = json.loads(content["text"])
        data["blocks"][0].update(text="Another title", decision="adapted", reason="Change")
        content["text"] = json.dumps(data)

    run_pilot(run.id, provider=Provider(retitle))

    ai = run.ai_runs.get()
    assert ai.status == "succeeded"
    heading = ai.response_payload["adaptation"]["blocks"][0]
    assert heading["text"] == ai.request_payload["source"]["blocks"][0]["text"]
    assert heading["decision"] == "kept" and heading["reason"] == ""
    assert any("put back" in warning for warning in ai.response_payload["warnings"])


@pytest.mark.parametrize("failure", ["missing", "incomplete"])
def test_invalid_outputs_keep_spend_and_retry_as_new_attempt(chapter, failure):
    run = queue_pilot(chapter.edition_id, chapter.id)

    def corrupt(response):
        content = response["output"][0]["content"][0]
        data = json.loads(content["text"])
        if failure == "missing":
            data["blocks"].pop()
        else:
            response["status"] = "incomplete"
        content["text"] = json.dumps(data)

    with pytest.raises(ValueError):
        run_pilot(run.id, provider=Provider(corrupt))
    failed = run.ai_runs.get()
    assert failed.status == "failed"
    assert failed.estimated_cost_usd > 0
    assert "adaptation" not in failed.response_payload
    assert queue_pilot(chapter.edition_id, chapter.id).id == run.id
    run_pilot(run.id, provider=Provider())
    assert run.ai_runs.count() == 2
    failed.refresh_from_db()
    assert failed.status == "failed"


def test_decision_metadata_is_corrected_without_discarding_text(chapter):
    run = queue_pilot(chapter.edition_id, chapter.id)

    def wrong_label(response):
        content = response["output"][0]["content"][0]
        data = json.loads(content["text"])
        data["blocks"][1].update(decision="kept", reason="")
        content["text"] = json.dumps(data)

    run_pilot(run.id, provider=Provider(wrong_label))
    ai = run.ai_runs.get()
    assert ai.response_payload["adaptation"]["blocks"][1]["decision"] == "adapted"
    assert len(ai.response_payload["warnings"]) == 2
    cost = ai.estimated_cost_usd
    # Simulate an older validator rejecting this same saved, paid response.
    ai.status = "failed"
    ai.response_payload.pop("adaptation")
    ai.save()
    run.status = "failed"
    run.save()
    assert queue_pilot(chapter.edition_id, chapter.id).id == run.id
    provider = Provider()
    run_pilot(run.id, provider=provider)
    ai.refresh_from_db()
    assert provider.calls == 0
    assert ai.status == "succeeded"
    assert ai.estimated_cost_usd == cost
    assert run.ai_runs.count() == 1


def test_edits_reject_stale_paid_result(chapter):
    run = queue_pilot(chapter.edition_id, chapter.id)

    def edit(_):
        chapter.blocks.filter(block_id="b2").update(text="He was terrified.")

    with pytest.raises(ValueError, match="Source changed"):
        run_pilot(run.id, provider=Provider(edit))
    assert run.ai_runs.get().estimated_cost_usd > 0
    assert pilot_context(run)["stale"]
    assert queue_pilot(chapter.edition_id, chapter.id).id != run.id


def test_purge_during_call_keeps_cost_but_never_restores_text(chapter):
    run = queue_pilot(chapter.edition_id, chapter.id)
    ai_id = run.ai_runs.get().id

    def remove(_):
        purge_edition(chapter.edition, reason="mistake")

    with pytest.raises(ValueError, match="removed"):
        run_pilot(run.id, provider=Provider(remove))
    ai = AIRun.objects.get(pk=ai_id)
    assert ai.tombstone_id
    assert ai.estimated_cost_usd > 0
    assert ai.request_payload == ai.response_payload == {}


def test_private_and_oversized_sources_rejected(chapter):
    chapter.edition.work.visibility = Work.Visibility.PRIVATE
    chapter.edition.work.save()
    with pytest.raises(ValueError, match="public"):
        queue_pilot(chapter.edition_id, chapter.id)
    chapter.edition.work.visibility = Work.Visibility.PUBLIC
    chapter.edition.work.save()
    chapter.blocks.filter(block_id="b1").update(text="x" * 40001)
    with pytest.raises(ValueError, match="limit"):
        queue_pilot(chapter.edition_id, chapter.id)
    assert AIRun.objects.count() == 0


def test_staff_can_queue_and_view_but_nonstaff_cannot(client, chapter):
    url = reverse("catalog:queue-adaptation-pilot", args=[chapter.edition_id])
    assert client.post(url, {"chapter_id": chapter.id}).status_code == 302
    assert AIRun.objects.count() == 0
    user = get_user_model().objects.create_user(username="editor", is_staff=True)
    client.force_login(user)
    assert client.get(url).status_code == 405
    response = client.post(url, {"chapter_id": chapter.id})
    assert response.status_code == 302
    run = chapter.edition.pipeline_runs.get(stage="adapt")
    run_pilot(run.id, provider=Provider())
    page = client.get(response.url)
    assert page.status_code == 200
    assert b"<ins>Before</ins> dawn, he <ins>left</ins>." in page.content
    assert b"<del>Ere</del> dawn, he <del>departed</del>." in page.content
    assert b'<div class="pilot-text">He was afraid.</div>' in page.content
    assert b"not an independently verified" in page.content
    other = Edition.objects.create(work=chapter.edition.work, slug="other")
    assert (
        client.get(reverse("catalog:adaptation-pilot", args=[other.id, run.id])).status_code == 404
    )


def test_review_rows_carry_word_level_diff(chapter):
    run = queue_pilot(chapter.edition_id, chapter.id)
    run_pilot(run.id, provider=Provider())
    rows = pilot_context(run)["rows"]
    assert [s["op"] for s in rows[0]["source_segments"]] == ["equal"]
    deleted = [s["text"] for s in rows[1]["source_segments"] if s["op"] == "delete"]
    inserted = [s["text"] for s in rows[1]["target_segments"] if s["op"] == "insert"]
    assert deleted == ["Ere", "departed"]
    assert inserted == ["Before", "left"]
    assert "".join(s["text"] for s in rows[1]["target_segments"]) == "Before dawn, he left."


def test_a_correction_reads_as_one_diff_with_the_untouched_text_cut_short():
    long = "word " * 80
    segments = change_diff(f"{long}He was glad. {long}", f"{long}He was happy. {long}")

    assert [(s["op"], s["text"]) for s in segments if s["op"] != "equal"] == [
        ("delete", "glad"),
        ("insert", "happy"),
    ]
    before, after = segments[0]["text"], segments[-1]["text"]
    assert before.startswith("… ") and before.endswith("He was ")
    assert after.startswith(". word") and after.endswith(" …")
    assert len(before) < 140 and len(after) < 140


def test_a_short_correction_keeps_every_word():
    segments = change_diff("He was glad.", "He was happy, and glad.")

    assert "".join(s["text"] for s in segments if s["op"] != "insert") == "He was glad."
    assert "".join(s["text"] for s in segments if s["op"] != "delete") == "He was happy, and glad."


def test_word_diff_round_trips_whitespace():
    source, target = word_diff("a  b\nc", "a  c\nd")
    assert "".join(s["text"] for s in source) == "a  b\nc"
    assert "".join(s["text"] for s in target) == "a  c\nd"


def test_word_diff_marks_only_the_changed_punctuation():
    source, target = word_diff("a mystery; don't stop", "a mystery don't stop.")
    assert source == [
        {"op": "equal", "text": "a mystery"},
        {"op": "delete", "text": ";"},
        {"op": "equal", "text": " don't stop"},
    ]
    assert target == [
        {"op": "equal", "text": "a mystery don't stop"},
        {"op": "insert", "text": "."},
    ]


def test_punctuation_only_edit_is_flagged(chapter):
    run = queue_pilot(chapter.edition_id, chapter.id)

    def repunctuate(response):
        content = response["output"][0]["content"][0]
        data = json.loads(content["text"])
        data["blocks"][2].update(text="He was afraid!", decision="adapted", reason="Emphasis.")
        content["text"] = json.dumps(data)

    run_pilot(run.id, provider=Provider(repunctuate))
    warnings = run.ai_runs.get().response_payload["warnings"]
    assert any(w.startswith("b2: only punctuation") for w in warnings)


def test_edited_prompt_text_must_bump_version(chapter):
    queue_pilot(chapter.edition_id, chapter.id)
    PromptTemplate.objects.filter(name=PROMPT_NAME).update(system_prompt="edited")
    with pytest.raises(ValueError, match="Bump PROMPT_VERSION"):
        queue_pilot(chapter.edition_id, chapter.id)


def test_b1_pilot_identity_prompt_and_preview(chapter, client):
    from almonium_studio.ai.adaptation import B1_SYSTEM_PROMPT, SYSTEM_PROMPT

    b2 = queue_pilot(chapter.edition_id, chapter.id, dispatch=False)
    b1 = queue_pilot(
        chapter.edition_id,
        chapter.id,
        target_level="B1",
        dispatch=False,
        editorial_feedback="Preserve uncertainty.",
    )
    assert b1.id != b2.id
    assert (
        queue_pilot(
            chapter.edition_id,
            chapter.id,
            target_level="B1",
            dispatch=False,
            editorial_feedback="Preserve uncertainty.",
        ).id
        == b1.id
    )
    ai = b1.ai_runs.get()
    assert ai.prompt_template.version == 5
    assert ai.request_payload["body"]["reasoning"]["effort"] == "high"
    assert ai.model_configuration.parameters["reasoning_effort"] == "high"
    assert ai.prompt_template.system_prompt == B1_SYSTEM_PROMPT
    assert "common everyday vocabulary" in B1_SYSTEM_PROMPT
    assert "CEFR B1\nreader" in B1_SYSTEM_PROMPT
    assert "B1" not in SYSTEM_PROMPT
    assert "B1 reading target" in ai.request_payload["body"]["instructions"]
    assert ai.request_payload["source"]["target_level"] == "B1"
    run_pilot(b1.id, provider=Provider())
    b1.refresh_from_db()
    assert b1.status == "succeeded"
    assert not pilot_context(b1)["stale"]
    client.force_login(get_user_model().objects.create_user("b1staff", is_staff=True))
    response = client.get(reverse("catalog:adaptation-pilot", args=[chapter.edition_id, b1.id]))
    assert response.status_code == 200
    assert "B1 adaptation pilot" in response.content.decode()
    assert not response.context["application_targets"]


@pytest.mark.parametrize("target_level", ["A2", "b1", ""])
def test_pilot_rejects_unsupported_targets(chapter, target_level):
    with pytest.raises(ValueError, match="Choose B1 or B2"):
        queue_pilot(chapter.edition_id, chapter.id, target_level=target_level, dispatch=False)
    assert not AIRun.objects.exists()


def test_b1_cannot_generate_into_an_unrelated_edition(chapter):
    with pytest.raises(Edition.DoesNotExist):
        queue_pilot(
            chapter.edition_id,
            chapter.id,
            target_level="B1",
            target_edition_id=chapter.edition_id,
            dispatch=False,
        )
    assert not AIRun.objects.exists()


def test_staff_can_queue_b1_from_pilot_form(chapter, client, monkeypatch):
    monkeypatch.setattr("almonium_studio.levels.tasks.adapt_chapter_pilot.delay", lambda _: None)
    client.force_login(get_user_model().objects.create_user("b1editor", is_staff=True))
    response = client.post(
        reverse("catalog:queue-adaptation-pilot", args=[chapter.edition_id]),
        {"chapter_id": str(chapter.id), "target_level": "B1"},
    )
    assert response.status_code == 302
    assert AIRun.objects.get().request_payload["source"]["target_level"] == "B1"


def test_b1_pilot_cannot_replace_b2_chapter(application):
    from almonium_studio.levels.pilot_application import apply_pilot, chapter_revision

    old, target, chapter = application
    b1 = queue_pilot(old.edition_id, old.summary["chapter_id"], target_level="B1", dispatch=False)
    run_pilot(b1.id, provider=Provider())
    with pytest.raises(ValueError, match="consistently request B1"):
        apply_pilot(
            pilot_id=b1.id,
            target_id=target.id,
            expected_revision=chapter_revision(chapter),
            editor=None,
            notes="Reviewed",
        )
    assert not target.block_revisions.exists()


def test_b1_application_requires_b1_assessment_and_preserves_provenance(application):
    from almonium_studio.catalog.models import PipelineRun
    from almonium_studio.levels.pilot_application import apply_pilot, chapter_revision

    old, target, chapter = application
    b1 = queue_pilot(old.edition_id, old.summary["chapter_id"], target_level="B1", dispatch=False)
    run_pilot(b1.id, provider=Provider())
    for block in target.blocks.all():
        block.attributes["adaptation"]["target_level"] = "B1"
        block.save()
    assessment = PipelineRun.objects.get(processor_version="pilot-difficulty-v1")
    assessment.summary["pilot_id"] = str(b1.id)
    assessment.save()
    with pytest.raises(ValueError, match="at or below B1"):
        apply_pilot(
            pilot_id=b1.id,
            target_id=target.id,
            expected_revision=chapter_revision(chapter),
            editor=None,
            notes="Reviewed",
        )
    assessment.summary["assessment"]["max_level"] = "B1"
    assessment.save()
    assert (
        apply_pilot(
            pilot_id=b1.id,
            target_id=target.id,
            expected_revision=chapter_revision(chapter),
            editor=None,
            notes="Reviewed against the original",
        )
        == 1
    )
    assert chapter.blocks.get(block_id="b1").attributes["adaptation"]["target_level"] == "B1"


UK_SOURCE = "Ще до світанку він вирушив у дорогу, і страх не полишав його ані на мить."
UK_ADAPTED = "Він вийшов у дорогу ще до світанку, і йому весь час було страшно."
EN_ADAPTED = "He set out on the road before dawn, and he was frightened the whole time."


def _ukrainian(chapter):
    chapter.edition.language = "uk"
    chapter.edition.save(update_fields=["language"])
    chapter.blocks.filter(block_id="b1").update(text=UK_SOURCE)
    return chapter


def _rewrite(text):
    def hook(response):
        payload = json.loads(response["output"][0]["content"][0]["text"])
        payload["blocks"][1].update(text=text, decision="adapted", reason="Простіше.")
        response["output"][0]["content"][0]["text"] = json.dumps(payload, ensure_ascii=False)

    return hook


def test_other_languages_get_the_localized_prompt_under_their_own_version(chapter):
    from almonium_studio.ai.adaptation import (
        B1_PROMPT_VERSION,
        LOCALIZED_B1_PROMPT_VERSION,
        LOCALIZED_PROMPT_VERSION,
        PROMPT_VERSION,
    )

    def prompt(**kwargs):
        run = queue_pilot(chapter.edition_id, chapter.id, dispatch=False, **kwargs)
        return run.ai_runs.get().prompt_template

    english = prompt()
    assert english.version == PROMPT_VERSION
    assert "Use natural English" in english.system_prompt
    assert "everyday English" in prompt(target_level="B1").system_prompt
    _ukrainian(chapter)
    localized = prompt()
    assert (localized.name, localized.version) == (english.name, LOCALIZED_PROMPT_VERSION)
    assert "input language code" in localized.system_prompt
    assert "natural English" not in localized.system_prompt
    b1 = prompt(target_level="B1")
    assert b1.version == LOCALIZED_B1_PROMPT_VERSION != B1_PROMPT_VERSION
    assert "everyday English" not in b1.system_prompt
    assert "input language code" in b1.system_prompt


def test_english_prose_for_a_ukrainian_edition_fails_the_pilot_and_is_not_reused(chapter):
    from almonium_studio.ai.output_language import OutputLanguageError

    _ukrainian(chapter)
    run = queue_pilot(chapter.edition_id, chapter.id, dispatch=False)
    wrong = Provider(_rewrite(EN_ADAPTED))
    with pytest.raises(OutputLanguageError):
        run_pilot(run.id, provider=wrong)
    run.refresh_from_db()
    assert run.status == "failed" and "did not validate as uk" in run.error
    assert run.ai_runs.get().status == "failed"
    assert UK_SOURCE not in run.error and EN_ADAPTED not in run.error
    # The retry gets a fresh call: the English answer is no more reusable than an invalid one.
    retry = queue_pilot(chapter.edition_id, chapter.id, dispatch=False)
    assert retry.id == run.id and retry.ai_runs.count() == 2
    right = Provider(_rewrite(UK_ADAPTED))
    run_pilot(retry.id, provider=right)
    retry.refresh_from_db()
    assert retry.status == "succeeded" and (wrong.calls, right.calls) == (1, 1)
    assert (
        retry.ai_runs.get(pk=retry.summary["ai_run_id"]).response_payload["adaptation"]["blocks"][
            1
        ]["text"]
        == UK_ADAPTED
    )
