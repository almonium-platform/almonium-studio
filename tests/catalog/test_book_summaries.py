import json
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

import pytest
from django.core.management import CommandError, call_command
from django.urls import reverse
from django.utils import timezone

from almonium_studio.ai import gateway
from almonium_studio.ai.cli_calls import AllowanceUsedUp
from almonium_studio.catalog.models import (
    AIRun,
    Chapter,
    ContentBlock,
    Edition,
    EditionArtifact,
    PipelineRun,
    Work,
)
from almonium_studio.difficulty.chapter_analysis import current_chapter_hashes
from almonium_studio.extras import book_summaries as books

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def two_repairs(monkeypatch):
    # These tests walk a draft to its last repair; two keep that walk short. Production allows four.
    monkeypatch.setattr(books, "MAX_REPAIRS", 2)


@pytest.fixture
def edition(settings, monkeypatch):
    settings.BOOK_SUMMARIES_AUTO = True
    settings.AI_PLANS = "claude-code"
    monkeypatch.setattr(
        books, "available_accounts", lambda account=None: {account or "subscription"}
    )
    work = Work.objects.create(title="Trial", slug="trial", author="Author")
    e = Edition.objects.create(
        work=work,
        status="published",
        language="en",
        title="Trial",
        slug="trial-en",
        source_sha256="a" * 64,
    )
    for seq in (0, 4):
        ch = Chapter.objects.create(edition=e, sequence=seq, title="one")
        ContentBlock.objects.create(
            edition=e, chapter=ch, sequence=0, block_id=str(seq), text="A stranger comes."
        )
    project(e)
    return e


def project(e):
    e.artifacts.filter(kind="chapter_summary").update(is_current=False)
    hashes = current_chapter_hashes(e)
    for chapter in e.chapters.all():
        key = hashes[str(chapter.id)]
        if e.artifacts.filter(input_hash=key).update(is_current=True):
            continue
        EditionArtifact.objects.create(
            edition=e,
            chapter=chapter,
            kind="chapter_summary",
            processor_version=books.SUMMARY_VERSION,
            input_hash=key,
            payload={
                "complete": True,
                "chapter_hash": key,
                "sections": [
                    {"recap": "A stranger comes.", "spoiler_free_description": "Do not use."}
                ],
            },
        )


def queue(e):
    assert books.dispatch_due() == e.slug
    assert books.dispatch_due() is None
    return e.pipeline_runs.filter(stage=books.STAGE).latest("updated_at")


def guide():
    note = {"label": "A visitor", "explanation": "A stranger arrives."}
    return dict(
        nutshell="A stranger comes. " * 5,
        quick="Short account. " * 20,
        detailed="Long story. " * 40,
        ending="A visitor decides to settle here.",
        characters=[note],
        themes=[note],
        chapters=[
            dict(position=i, omit=False, heading="Arrival", recap="A stranger comes.")
            for i in range(2)
        ],
    )


def answer(value):
    return {
        "output": [{"content": [{"text": json.dumps(value)}]}],
        "plan_account": "subscription",
        "usage": {"input_tokens": 100, "output_tokens": 25},
    }


def approve():
    return answer({"approved": True, "feedback": ""})


def test_persist_verified_page_and_reuse_paid_answers_after_renumbering(
    edition, client, monkeypatch
):
    monkeypatch.setenv("ALMONIUM_STUDIO_PUBLISHER_SECRET", "local")
    auth = {"HTTP_X_ALMONIUM_STUDIO_SECRET": "local"}
    index = reverse("internal-book-summaries")
    url = reverse("internal-book-summary", args=["trial"])
    assert client.get(index).status_code == 403
    with patch.object(gateway, "provider") as provider:
        provider.return_value.respond.side_effect = [answer(guide()), approve()]
        run = queue(edition)
        books.generate(run.id)
        books.generate(run.id)
        assert provider.call_args.kwargs == {
            "job": "book_summary",
            "claude_plans": {"subscription"},
        }
        assert provider.call_args.args[0].provider == "claude-code"
        assert "Do not use" not in provider.return_value.respond.call_args_list[0].args[0]["input"]
        assert books.dispatch_due() is None
        assert AIRun.objects.filter(pipeline_run=run).count() == 2
        assert "chapters" not in client.get(index, **auth).json()[0]
        assert [c["sequence"] for c in client.get(url, **auth).json()["chapters"]] == [0, 4]
        edition.chapters.filter(sequence=4).update(sequence=8)
        assert client.get(url, **auth).status_code == 404
        project(edition)
        books.generate(queue(edition).id)
        assert [c["sequence"] for c in books.published("trial")[0]["chapters"]] == [0, 8]
        assert provider.return_value.respond.call_count == 2
    edition.blocks.filter(chapter__sequence=8).update(text="Edited")
    # the approved guide stays up while its successor is written
    assert books.published("trial")[0]["chapters"][1]["sequence"] == 8
    with patch.object(gateway, "provider") as provider:
        provider.return_value.respond.side_effect = [
            answer({"readings": [{"position": 0, "recap": "Changed plot"}]}),
            answer(guide()),
            approve(),
        ]
        books.generate(queue(edition).id)
        passages = json.loads(provider.return_value.respond.call_args_list[0].args[0]["input"])
        assert passages["passages"] == [{"position": 0, "text": "Edited"}]
        assert books.published()


def test_same_words_keep_the_guide_whatever_else_changes(edition, settings):
    with patch.object(gateway, "provider") as provider:
        provider.return_value.respond.side_effect = [answer(guide()), approve()]
        books.generate(queue(edition).id)
    # a new copy of the same text: other ids, hash, titles and recaps, another model
    Edition.objects.filter(pk=edition.pk).update(source_sha256="c" * 64)
    for chapter in list(edition.chapters.all()):
        blocks = list(chapter.blocks.values("sequence", "block_id", "text"))
        sequence = chapter.sequence
        chapter.delete()
        again = Chapter.objects.create(edition=edition, sequence=sequence, title="another")
        for block in blocks:
            ContentBlock.objects.create(
                edition=edition, chapter=again, **block, attributes={"x": 1}
            )
    edition.refresh_from_db()
    project(edition)
    settings.CLAUDE_CODE_MODEL = "claude-next"
    assert books.dispatch_due() is None
    page = books.published("trial")[0]
    assert page["sourceHash"] == "c" * 64 and books.CHAPTERS not in page
    assert [c["sequence"] for c in page["chapters"]] == [0, 4]


def test_a_book_being_checked_for_what_is_not_its_authors_waits(edition):
    # the check takes text out, and a guide written before it would be paid for again
    check = PipelineRun.objects.create(
        edition=edition, stage="source_check", status="running", idempotency_key="check"
    )
    assert books.dispatch_due() is None
    check.status = "succeeded"
    check.save()
    assert books.dispatch_due() == edition.slug


def test_a_book_whose_file_is_not_the_book_gets_no_summary(edition):
    from almonium_studio.catalog.models import QAWarning

    # Бесы held its text twice and was summarised at the price of both (26 December 2026)
    found = QAWarning.objects.create(
        edition=edition,
        code="source_not_whole",
        severity="warning",
        message="The file holds the work more than once.",
    )
    assert books.dispatch_due() is None
    found.delete()
    assert books.dispatch_due() == edition.slug


def test_held_review_resumes_without_rebuying_draft(edition):
    with patch.object(gateway, "provider") as provider:
        provider.return_value.respond.side_effect = [
            answer(guide()),
            AllowanceUsedUp("paused"),
            approve(),
        ]
        run = queue(edition)
        books.generate(run.pk)
        run.refresh_from_db()
        assert run.summary["held"] and not run.started_at and not books.published()
        PipelineRun.objects.filter(pk=run.pk).update(updated_at=timezone.now() - timedelta(hours=3))
        books.generate(queue(edition).pk)
        assert provider.return_value.respond.call_count == 3
        assert books.published()


@pytest.mark.parametrize("problem", ["wrong chapter", "withdrawal", "source change"])
def test_no_partial_or_unverified_release(edition, problem):
    def respond(body):
        if "candidate" not in json.loads(body["input"]):
            page = guide()
            if problem == "wrong chapter":
                page["chapters"][0]["position"] = 1
            return answer(page)
        if problem == "withdrawal":
            Edition.objects.filter(pk=edition.pk).update(withdrawal_requested_at=timezone.now())
        if problem == "source change":
            edition.blocks.update(text="replacement")
        return approve()

    with patch.object(gateway, "provider") as provider:
        provider.return_value.respond.side_effect = respond
        books.generate(queue(edition).id)
    assert not books.published()
    assert not edition.artifacts.filter(kind=books.KIND).exists()


def test_splits_long_editions(edition, monkeypatch):
    monkeypatch.setattr(books, "BATCH", 1)
    summary = guide()
    chapters = summary.pop("chapters")
    with patch.object(gateway, "provider") as provider:
        provider.return_value.respond.side_effect = [
            answer({"chapters": [c]}) for c in chapters
        ] + [answer(summary), approve()]
        books.generate(queue(edition).id)
    assert len(books.published("trial")[0]["chapters"]) == 2


def test_only_authoritative_library_and_no_derivatives(edition, settings):
    settings.BOOK_SUMMARIES_AUTO = False
    assert not books.dispatch_due()
    settings.BOOK_SUMMARIES_AUTO = True
    edition.edition_type = "adaptation"
    edition.save()
    assert not books.dispatch_due()
    edition.edition_type = "original"
    edition.save()
    edition.work.visibility = "private"
    edition.work.save()
    assert not books.dispatch_due()


def test_plan_only_excludes_metered_keys_even_if_they_are_open():
    with patch(
        "almonium_studio.spending.plan_pause.open_claude_accounts",
        return_value=[Path("key-a"), Path("other"), Path("subscription")],
    ):
        provider = gateway.provider(
            gateway.route(books.seat_name()),
            job="book_summary",
            claude_plans={"key-a", "subscription"},
        )
        assert provider.accounts() == [Path("subscription")]
        assert provider.plan_only


def test_reader_copy_gets_evidence_without_mutating_supplements(edition):
    edition.artifacts.all().delete()
    edition.reader_supplements = {"chapters": []}
    edition.save()
    with patch.object(gateway, "provider") as provider:
        provider.return_value.respond.side_effect = [
            answer({"readings": [{"position": i, "recap": "Some fact."} for i in range(2)]}),
            answer(guide()),
            approve(),
        ]
        books.generate(queue(edition).id)
        assert books.published(), edition.pipeline_runs.get().error
        edition.refresh_from_db()
        assert edition.reader_supplements == {"chapters": []}
        assert provider.return_value.respond.call_count == 3


def test_an_account_is_used_to_the_end_of_its_week_and_stale_readings_are_not(settings):
    from almonium_studio.spending.plan_meters import PlanMeter

    # the factory's reserve is none of the summaries' business
    settings.FACTORY_RESERVE_PERCENT = 15
    now = timezone.now()

    def meter(name, percent=10, when=now, **kwargs):
        return PlanMeter("claude-code", name, percent, when, None, None, **kwargs)

    with patch.object(
        books,
        "plan_meters",
        return_value=[
            meter("fresh"),
            meter("nearly", 99),
            meter("session", session_percent=100),
            meter("spent", 100),
            meter("stale", when=now - timedelta(hours=2)),
            meter("paused", paused=True),
            meter("archived", archived=True),
            meter("key", budget_usd=1),
        ],
    ):
        assert books.available_accounts() == {"fresh", "nearly"}
        assert books.available_accounts("nearly") == {"nearly"}
        for account in ("spent", "session", "paused", "stale", "key", "archived", "missing"):
            assert not books.available_accounts(account)


def test_uses_retained_matching_recap_instead_of_paying_again(edition):
    edition.artifacts.update(is_current=False)
    with patch.object(gateway, "provider") as provider:
        provider.return_value.respond.side_effect = [answer(guide()), approve()]
        books.generate(queue(edition).pk)
        assert books.published()
        assert provider.return_value.respond.call_count == 2


def refuse(feedback):
    return answer({"approved": False, "feedback": feedback})


def repairs(**changes):
    return answer({"prose": [], "chapters": [], "characters": [], "themes": [], **changes})


def change(field="quick", paragraph=0, text="Corrected account. " * 10):
    return {"field": field, "paragraph": paragraph, "text": text}


def test_resume_refused_long_book_from_complete_cached_review(edition, monkeypatch):
    monkeypatch.setattr(books, "BATCH", 1)
    draft = guide()
    draft["quick"] = "The opening.\n\n" + draft["quick"]
    chapter = {**draft["chapters"][1], "recap": "The visitor arrives at sunset."}
    feedback = "Incorrect opening. " * 35 + "Fix the second chapter."
    with patch.object(gateway, "provider") as provider:
        respond = provider.return_value.respond
        # The original writer stopped after review. Only its run error was shortened.
        respond.side_effect = [
            *(answer({"chapters": [row]}) for row in draft["chapters"]),
            answer({k: v for k, v in draft.items() if k != "chapters"}),
            refuse(feedback),
        ]
        run = queue(edition)
        with patch.object(books, "MAX_REPAIRS", 0):
            books.generate(run.id)
        run.refresh_from_db()
        assert run.status == "failed" and run.error == books.REFUSAL + feedback
        run.error = run.error[:500]
        run.summary = {"readFromSource": 0}
        run.save()
        assert not books.published()
        respond.reset_mock()
        respond.side_effect = [
            repairs(prose=[change(text="A better opening.")], chapters=[chapter]),
            approve(),
        ]
        assert queue(edition).pk == run.pk
        books.generate(run.id)
        assert respond.call_count == 2
        repair, review = [json.loads(call.args[0]["input"]) for call in respond.call_args_list]
        assert repair["feedback"] == feedback
        assert repair["candidate"]["quick"][0] == "The opening."
        assert "feedback" not in review
        assert review["evidence"] == repair["evidence"]
        draft["chapters"][1] = chapter
        draft["quick"] = draft["quick"].replace("The opening.", "A better opening.")
        assert review["candidate"] == books.copy.Guide.model_validate(draft).model_dump()
        run.refresh_from_db()
        assert run.status == "succeeded" and not run.error
        assert run.summary["repairs"] == 1 and run.summary["feedback"] == [feedback]
        assert books.published("trial")[0]["chapters"][1] == {
            "sequence": 4,
            "heading": "Arrival",
            "recap": chapter["recap"],
        }
        assert not books.dispatch_due()


@pytest.mark.parametrize("accepted", [True, False])
def test_second_repair_needs_fresh_approval_and_no_third_attempt(edition, accepted):
    final = "Unsupported facts. " * 44 + "Still wrong."
    notes = [{"label": "The stranger", "explanation": "A traveller."}]
    with patch.object(gateway, "provider") as provider:
        respond = provider.return_value.respond
        respond.side_effect = [
            answer(guide()),
            refuse("Fix plot"),
            repairs(prose=[change()]),
            refuse("Fix notes"),
            repairs(characters=notes),
            approve() if accepted else refuse(final),
        ]
        run = queue(edition)
        books.generate(run.id)
        run.refresh_from_db()
        assert respond.call_count == 6
        assert run.summary["repairs"] == 2
        last = json.loads(respond.call_args.args[0]["input"])["candidate"]
        assert last["characters"] == notes and last["quick"].startswith("Corrected")
        if accepted:
            assert books.published("trial")[0]["characters"] == notes
            assert run.summary["feedback"] == ["Fix plot", "Fix notes"]
        else:
            assert run.status == "failed" and run.error.endswith(final)
            assert run.summary["feedback"] == ["Fix plot", "Fix notes", final]
            assert not books.published()
        PipelineRun.objects.filter(pk=run.pk).update(updated_at=timezone.now() - timedelta(days=1))
        assert not books.dispatch_due()


def test_interrupted_review_reuses_paid_repair(edition):
    with patch.object(gateway, "provider") as provider:
        respond = provider.return_value.respond
        respond.side_effect = [
            answer(guide()),
            refuse("Fix plot"),
            repairs(prose=[change()]),
            AllowanceUsedUp("paused"),
            approve(),
        ]
        run = queue(edition)
        books.generate(run.pk)
        assert not books.published()
        PipelineRun.objects.filter(pk=run.pk).update(updated_at=timezone.now() - timedelta(hours=3))
        books.generate(queue(edition).pk)
        assert respond.call_count == 5
        assert books.published("trial")[0]["quick"].startswith("Corrected")
        run.refresh_from_db()
        assert run.summary["repairs"] == 1 and run.summary["feedback"] == ["Fix plot"]


@pytest.mark.parametrize(
    "patch_data",
    [
        {},
        {"prose": [change(paragraph=5)]},
        {"prose": [change(), change()]},
        {"prose": [change(text="Too short")]},
        {"chapters": [{**guide()["chapters"][0], "position": -1}]},
        {"chapters": [guide()["chapters"][0]] * 2},
        {"chapters": [{**guide()["chapters"][0], "omit": True}]},
        {"chapters": [{**guide()["chapters"][0], "recap": "See https://example.com"}]},
    ],
)
def test_bad_repair_never_goes_to_review_or_release(edition, patch_data):
    with patch.object(gateway, "provider") as provider:
        respond = provider.return_value.respond
        respond.side_effect = [answer(guide()), refuse("Fix plot"), repairs(**patch_data)]
        run = queue(edition)
        books.generate(run.pk)
        run.refresh_from_db()
        assert run.status == "failed" and respond.call_count == 3
        assert not books.published() and not books.dispatch_due()


def test_edition_change_during_repair_stops_before_review(edition):
    def respond(body):
        data = json.loads(body["input"])
        if "feedback" in data:
            edition.blocks.update(text="New edition")
            return repairs(prose=[change()])
        return refuse("Fix plot") if "candidate" in data else answer(guide())

    with patch.object(gateway, "provider") as provider:
        provider.return_value.respond.side_effect = respond
        run = queue(edition)
        books.generate(run.pk)
        run.refresh_from_db()
        assert run.status == "cancelled" and not books.published()
        assert provider.return_value.respond.call_count == 3


def test_only_actionable_refusals_get_priority_over_newer_books(edition):
    run = queue(edition)
    other = Edition.objects.create(
        work=Work.objects.create(title="Another", slug="another", author="Author"),
        status="published",
        language="en",
        title="Another",
        slug="another-en",
        source_sha256="b" * 64,
    )
    Chapter.objects.create(edition=other, sequence=0, title="One")
    assert other.slug < edition.slug
    books.finish(run, books.STATUS.FAILED, "Summary refused: Fix the ending")
    assert books.dispatch_due() == edition.slug
    books.finish(run, books.STATUS.FAILED, "Missing, duplicated or reordered chapters")
    assert books.dispatch_due() == other.slug


def test_several_are_written_side_by_side_and_a_finished_one_starts_the_next(edition, monkeypatch):
    from almonium_studio.catalog.models import QueueSeen

    monkeypatch.setattr(books, "AT_ONCE", 3)
    others = []
    for number in range(3):
        other = Edition.objects.create(
            work=Work.objects.create(title="Later", slug=f"zz-{number}", author="Author"),
            status="published",
            language="en",
            title="Later",
            slug=f"zz-{number}-en",
            source_sha256="b" * 64,
        )
        Chapter.objects.create(edition=other, sequence=0, title="One")
        others.append(other)

    assert books.dispatch_all_due() == [edition.slug, "zz-0-en", "zz-1-en"]
    # three are under way: the fourth waits, on the quarter hour too, and the dashboard is told
    assert books.dispatch_all_due() == [] and not others[2].pipeline_runs.exists()
    waits = QueueSeen.objects.get(name=books.BACKLOG)
    assert (waits.waiting, waits.under_way, waits.at_once) == (1, 3, 3)

    with patch.object(gateway, "provider") as provider:
        provider.return_value.respond.side_effect = [answer(guide()), approve()]
        books.generate(edition.pipeline_runs.get().id)

    assert edition.pipeline_runs.get().status == "succeeded"
    # the place it left is taken at once
    assert others[2].pipeline_runs.get().status == "queued"
    waits.refresh_from_db()
    assert (waits.waiting, waits.under_way) == (0, 3)


def test_operator_repairs_on_one_account_and_reuses_review_across_link_changes(edition):
    with pytest.raises(CommandError):
        call_command("repair_book_summary", edition.slug, account="family")
    with patch.object(gateway, "provider") as provider:
        respond = provider.return_value.respond
        respond.side_effect = [answer(guide()), refuse("Fix plot")]
        with patch.object(books, "MAX_REPAIRS", 0):
            books.generate(queue(edition).pk)
        edition.chapters.filter(sequence=4).update(sequence=9)
        project(edition)
        provider.reset_mock()
        respond.side_effect = [repairs(prose=[change()]), approve()]
        call_command("repair_book_summary", edition.slug, account="family")
        with pytest.raises(CommandError):
            call_command("repair_book_summary", edition.slug, account="family")
        run = edition.pipeline_runs.get(status="queued")
        books.generate(run.pk)
        assert books.published("trial")[0]["chapters"][1]["sequence"] == 9
        assert all(
            call.kwargs == {"job": "book_summary", "claude_plans": {"family"}}
            for call in provider.call_args_list
        )
        assert respond.call_count == 2
        assert "feedback" in json.loads(respond.call_args_list[0].args[0]["input"])
        assert books.dispatch_due(edition_slug=edition.slug, repair_account="family") is None


def test_named_repair_never_buys_an_uncached_draft_or_first_review(edition):
    run = queue(edition)
    books.finish(run, books.STATUS.FAILED, "Summary refused: Old draft")
    with patch.object(gateway, "provider") as provider:
        call_command("repair_book_summary", edition.slug, account="family")
        books.generate(run.pk)
        run.refresh_from_db()
        assert run.summary["held"] and "No saved answer" in run.error
        assert not provider.return_value.respond.called
        PipelineRun.objects.filter(pk=run.pk).update(updated_at=timezone.now() - timedelta(hours=3))
        normal = queue(edition)
        assert "repairAccount" not in normal.summary
        provider.return_value.respond.side_effect = [answer(guide()), approve()]
        books.generate(normal.pk)
        assert provider.call_args.kwargs == {
            "job": "book_summary",
            "claude_plans": {"subscription"},
        }
        assert books.published()


@pytest.fixture
def french(edition):
    e = Edition.objects.create(
        work=edition.work,
        source_edition=edition,
        edition_type="machine_translation",
        status="published",
        language="fr",
        title="Essai",
        slug="trial-fr",
        source_sha256="b" * 64,
    )
    for seq in (0, 4):
        ch = Chapter.objects.create(edition=e, sequence=seq, title="un")
        ContentBlock.objects.create(
            edition=e, chapter=ch, sequence=0, block_id=str(seq), text="Un étranger arrive."
        )
    return e


def rendered(**changes):
    page = guide()
    rows = page.pop("chapters")
    return [answer({"chapters": rows}), answer({**page, **changes}), approve()]


def test_a_translation_gets_the_approved_guide_in_its_language(
    edition, french, client, monkeypatch
):
    monkeypatch.setenv("ALMONIUM_STUDIO_PUBLISHER_SECRET", "local")
    auth = {"HTTP_X_ALMONIUM_STUDIO_SECRET": "local"}
    url = reverse("internal-book-summary", args=["trial"])
    with patch.object(gateway, "provider") as provider:
        respond = provider.return_value.respond
        respond.side_effect = [answer(guide()), approve()]
        # nothing to translate before the original's guide is approved
        books.generate(queue(edition).id)
        respond.side_effect = rendered()
        # the approved guide starts its translation itself, not the next quarter-hour pass
        run = french.pipeline_runs.get()
        assert run.status == "queued" and books.dispatch_due() is None
        books.generate(run.id)
        run.refresh_from_db()
        assert run.status == "succeeded", run.error
        sent = [json.loads(call.args[0]["input"]) for call in respond.call_args_list[2:]]
        assert sent[0]["language"] == "fr" and sent[0]["from"] == "en"
        assert sent[0]["title"] == "Essai" and len(sent[0]["chapters"]) == 2
        assert set(sent[2]) == {"evidence", "candidate"}
        assert books.dispatch_due() is None
        [entry] = client.get(reverse("internal-book-summaries"), **auth).json()
        assert entry["editionSlug"] == "trial-en"
        assert [t["editionSlug"] for t in entry["translations"]] == ["trial-fr"]
        page = client.get(url, {"language": "fr"}, **auth).json()
        assert page["language"] == "fr" and page["sourceHash"] == "b" * 64
        assert [c["sequence"] for c in page["chapters"]] == [0, 4]
        assert client.get(url, **auth).json()["editionSlug"] == "trial-en"
        assert client.get(url, {"language": "de"}, **auth).status_code == 404

        # the book's words change and its guide comes out as it was: nothing is translated again
        edition.blocks.filter(chapter__sequence=4).update(text="A stranger came.")
        respond.side_effect = [
            answer({"readings": [{"position": 0, "recap": "A stranger comes."}]}),
            answer(guide()),
            approve(),
        ]
        assert books.dispatch_due() == edition.slug
        assert client.get(url, {"language": "fr"}, **auth).status_code == 200
        books.generate(edition.pipeline_runs.get(status="queued").id)
        assert edition.pipeline_runs.filter(status="succeeded").count() == 2
        assert books.dispatch_due() is None
        assert respond.call_count == 8

        # one changed paragraph of the guide pays for the overview and its check, not the chapters
        row = edition.artifacts.get(kind=books.KIND, is_current=True)
        row.payload["nutshell"] = "Another stranger comes. " * 5
        row.save()
        respond.side_effect = [rendered()[1], approve()]
        assert books.dispatch_due() == french.slug
        assert client.get(url, {"language": "fr"}, **auth).status_code == 200
        books.generate(french.pipeline_runs.get(status="queued").id)
        assert respond.call_count == 10
        assert french.artifacts.filter(kind=books.KIND, is_current=True).count() == 1

        # the translation goes with its original
        Edition.objects.filter(pk=edition.pk).update(withdrawal_requested_at=timezone.now())
        assert client.get(url, {"language": "fr"}, **auth).status_code == 404


def test_a_refused_translation_is_repaired_and_never_shown_unchecked(edition, french):
    with patch.object(gateway, "provider") as provider:
        respond = provider.return_value.respond
        respond.side_effect = [answer(guide()), approve()]
        books.generate(queue(edition).id)
        respond.side_effect = [
            *rendered()[:2],
            refuse("Wrong name"),
            repairs(prose=[change()]),
            refuse("Still wrong"),
            repairs(prose=[change(text="Autre récit. " * 10)]),
            refuse("No"),
        ]
        assert french.pipeline_runs.get().status == "queued"
        books.generate(french.pipeline_runs.get().id)
        run = french.pipeline_runs.get()
        assert run.status == "failed" and run.error.startswith(books.REFUSAL)
        assert not books.published("trial", "fr")
        assert books.dispatch_due() is None

        # its repairs are spent: a named repair does nothing until it is given more rounds
        with pytest.raises(CommandError):
            call_command("repair_book_summary", french.slug, account="family")
        respond.reset_mock()
        respond.side_effect = [repairs(prose=[change(text="Bon récit. " * 12)]), approve()]
        call_command("repair_book_summary", french.slug, account="family", more_rounds=True)
        books.generate(french.pipeline_runs.get(status="queued").id)
        run.refresh_from_db()
        assert run.status == "succeeded", run.error
        assert respond.call_count == 2 and run.summary["repairs"] == 3
        assert "Bon récit." in books.published("trial", "fr")[0]["quick"]


def test_a_translation_without_the_guides_chapters_waits(edition, french):
    french.chapters.filter(sequence=4).delete()
    with patch.object(gateway, "provider") as provider:
        provider.return_value.respond.side_effect = [answer(guide()), approve()]
        books.generate(queue(edition).id)
    assert books.dispatch_due() is None


def test_import_can_wait_for_analysis_before_automatic_extras(edition):
    from almonium_studio.catalog.models import PreparedBookQueue
    from almonium_studio.productions.book_queues import defer_extras

    original = {"catalogue:1": {"edition": str(edition.id)}, "catalogue:2": {"refused": "missing"}}
    batch = PreparedBookQueue.objects.create(name="Pilot", goal="import", shelf_outcomes=original)
    defer_extras(batch.pk, [edition.id])
    assert books.dispatch_all_due() == []
    assert books.originals().get() == edition
    with pytest.raises(ValueError, match="arrival"):
        defer_extras(batch.pk, [edition.id, "other"], deferred=False)
    assert books.dispatch_all_due() == []
    defer_extras(batch.pk, [edition.id], deferred=False)
    batch.refresh_from_db()
    assert batch.shelf_outcomes == original
    assert books.dispatch_all_due() == [edition.slug]
