import json
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

import pytest
from django.urls import reverse
from django.utils import timezone

from almonium_studio.ai import gateway
from almonium_studio.ai.cli_calls import AllowanceUsedUp
from almonium_studio.catalog import book_summaries as books
from almonium_studio.catalog.chapter_analysis import current_chapter_hashes
from almonium_studio.catalog.models import (
    AIRun,
    Chapter,
    ContentBlock,
    Edition,
    EditionArtifact,
    PipelineRun,
    Work,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def edition(settings, monkeypatch):
    settings.BOOK_SUMMARIES_AUTO = True
    settings.AI_PLANS = "claude-code"
    monkeypatch.setattr(books, "available_accounts", lambda: {"subscription"})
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
        assert provider.call_args.kwargs == {"claude_plans": {"subscription"}}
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
    assert books.published() == []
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


@pytest.mark.parametrize("problem", ["wrong chapter", "withdrawal", "refused", "source change"])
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
        return answer({"approved": problem != "refused", "feedback": "Unsupported ending"})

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
        "almonium_studio.catalog.plan_pause.open_claude_accounts",
        return_value=[Path("key-a"), Path("other"), Path("subscription")],
    ):
        provider = gateway.provider(
            gateway.route(books.seat_name()), claude_plans={"key-a", "subscription"}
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


def test_plan_reserve_and_stale_readings(settings):
    from almonium_studio.catalog.plan_meters import PlanMeter

    settings.FACTORY_RESERVE_PERCENT = 15
    now = timezone.now()

    def meter(name, percent=10, when=now, **kwargs):
        return PlanMeter("claude-code", name, percent, when, None, None, **kwargs)

    with patch.object(
        books,
        "plan_meters",
        return_value=[
            meter("fresh"),
            meter("reserve", 85),
            meter("stale", when=now - timedelta(hours=2)),
            meter("paused", paused=True),
            meter("archived", archived=True),
            meter("key", budget_usd=1),
        ],
    ):
        assert books.available_accounts() == {"fresh"}


def test_uses_retained_matching_recap_instead_of_paying_again(edition):
    edition.artifacts.update(is_current=False)
    with patch.object(gateway, "provider") as provider:
        provider.return_value.respond.side_effect = [answer(guide()), approve()]
        books.generate(queue(edition).pk)
        assert books.published()
        assert provider.return_value.respond.call_count == 2
