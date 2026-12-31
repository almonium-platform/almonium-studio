import json
from datetime import timedelta
from unittest.mock import patch

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.utils import timezone

from almonium_studio.ai import book_pitch as copy
from almonium_studio.ai import gateway
from almonium_studio.ai.cli_calls import AllowanceUsedUp
from almonium_studio.catalog.models import AIRun, Edition, EditionArtifact, QueueSeen, Work
from almonium_studio.extras import book_pitches as pitches

pytestmark = pytest.mark.django_db

HOOK = "A clerk tells what Dutch coffee cost the people who grew it."
WHY = (
    "A colonial official in Java sides with the farmers he is sent to govern, and loses his "
    "post for it. The novel was published in 1860 and made Dutch readers look at where their "
    "wealth came from."
)


@pytest.fixture
def sent(settings, monkeypatch):
    """Almonium, as a list of what it was told; the plans are open."""

    settings.BOOK_PITCHES_AUTO = True
    settings.AI_PLANS = "claude-code,codex"
    open_plans(monkeypatch, lambda plan: True)
    told = []
    monkeypatch.setattr(pitches, "tell", lambda edition, pitch: told.append((edition.slug, pitch)))
    return told


def open_plans(monkeypatch, answers, looks=lambda plan: False):
    """Which plans answer, and which closed one a job may be sent to look at."""

    monkeypatch.setattr(pitches.plan_health, "is_open", answers)
    monkeypatch.setattr(pitches.plan_health, "take_trial", looks)
    monkeypatch.setattr(pitches.plan_health, "go_on", lambda plan: answers(plan) or looks(plan))


def book(slug="havelaar", **work):
    work = Work.objects.create(
        title="Max Havelaar",
        slug=slug,
        author="Multatuli",
        original_language="nl",
        publication_year=1860,
        description="Een roman over de koffiehandel.",
        **work,
    )
    return Edition.objects.create(
        work=work,
        status="published",
        language="nl",
        title="Max Havelaar",
        slug=f"{slug}-nl",
        source_sha256="a" * 64,
        published_at=timezone.now(),
    )


def answer(value):
    return {
        "output": [{"content": [{"text": json.dumps(value)}]}],
        "plan_account": "subscription",
        "usage": {"input_tokens": 100, "output_tokens": 25},
    }


def draft(hook=HOOK, why=WHY, claims=("The novel was published in 1860.",), enough=True):
    return answer({"enough": enough, "hook": hook, "why": why, "claims": list(claims)})


def verdict(approved=True, feedback=""):
    checked = [{"claim": "The novel was published in 1860.", "holds": True, "source": "nl.wiki"}]
    return answer({"approved": approved, "feedback": feedback, "checked": checked})


def run_of(edition):
    assert pitches.dispatch_all_due() == [edition.work.slug]
    return edition.pipeline_runs.get(stage=pitches.STAGE)


def later(run, minutes=11):
    type(run).objects.filter(pk=run.pk).update(
        updated_at=timezone.now() - timedelta(minutes=minutes)
    )


def test_a_pitch_is_written_on_one_plan_checked_on_another_and_sent(sent):
    edition = book()
    with patch.object(gateway, "provider") as provider:
        provider.return_value.respond.side_effect = [draft(), verdict()]
        run = run_of(edition)
        pitches.generate(run.id)
        seats = [call.args[0] for call in provider.call_args_list]
        asked = [call.args[0] for call in provider.return_value.respond.call_args_list]
    assert [seat.provider for seat in seats] == ["claude-code", "codex"]
    # the writer is given the catalogue's facts and no text of the book
    assert json.loads(asked[0]["input"]) == {
        "title": "Max Havelaar",
        "author": "Multatuli",
        "language": "nl",
        "year": 1860,
        "description": "Een roman over de koffiehandel.",
    }
    # the checker looks the claims up
    assert asked[1]["tools"] == [{"type": "web_search"}]
    assert json.loads(asked[1]["input"])["candidate"]["claims"]
    pitch = {"language": "en", "hook": HOOK, "whyRead": WHY}
    assert sent == [("havelaar-nl", pitch)]
    run.refresh_from_db()
    assert run.status == "succeeded" and run.summary["checked"][0]["source"] == "nl.wiki"
    assert pitches.approved()[edition.work_id].payload == pitch
    assert AIRun.objects.filter(pipeline_run=run).count() == 2
    # nothing is left to do, and nothing is asked twice
    assert pitches.dispatch_all_due() == []


def test_a_book_whose_file_is_not_the_book_gets_no_pitch(sent):
    from almonium_studio.catalog.models import QAWarning

    edition = book()
    found = QAWarning.objects.create(
        edition=edition,
        code="story_not_found",
        severity="warning",
        message="The chapters marked as the story hold 3% of the text.",
    )
    assert pitches.dispatch_all_due() == []
    found.delete()
    assert pitches.dispatch_all_due() == [edition.work.slug]


def test_what_the_checker_refuses_is_corrected_and_checked_again(sent):
    edition = book()
    better = "A Dutch official takes the side of the Javanese farmers he governs."
    with patch.object(gateway, "provider") as provider:
        provider.return_value.respond.side_effect = [
            draft(hook="The book that ended colonialism."),
            verdict(False, "It ended nothing; Pramoedya called it the book that killed it."),
            draft(hook=better),
            verdict(),
        ]
        run = run_of(edition)
        pitches.generate(run.id)
        rewrite = json.loads(provider.return_value.respond.call_args_list[2].args[0]["input"])
    assert rewrite["feedback"].startswith("It ended nothing")
    assert rewrite["candidate"]["hook"] == "The book that ended colonialism."
    assert sent[0][1]["hook"] == better
    run.refresh_from_db()
    assert (run.status, run.summary["repairs"]) == ("succeeded", 1)


def test_a_pitch_never_passed_is_refused_and_no_reader_sees_it(sent):
    edition = book()
    with patch.object(gateway, "provider") as provider:
        provider.return_value.respond.side_effect = [
            draft(),
            verdict(False, "Wrong year."),
            draft(hook="A second try."),
            verdict(False, "Still wrong."),
            draft(hook="A third try."),
            verdict(False, "And again."),
        ]
        run = run_of(edition)
        pitches.generate(run.id)
        assert provider.return_value.respond.call_count == 6
    run.refresh_from_db()
    assert run.status == "failed" and run.error == pitches.REFUSAL + "And again."
    assert sent == [] and not EditionArtifact.objects.filter(kind=pitches.KIND).exists()
    # it is refused until the catalogue says something else of the book
    assert pitches.dispatch_all_due() == []
    Work.objects.filter(pk=edition.work_id).update(publication_year=1861)
    assert pitches.dispatch_all_due() == ["havelaar"]


def test_a_refused_pitch_is_given_more_corrections_by_name_and_pays_only_for_those(sent):
    edition = book()
    with patch.object(gateway, "provider") as provider:
        provider.return_value.respond.side_effect = [
            draft(),
            verdict(False, "Wrong year."),
            draft(hook="A second try."),
            verdict(False, "Still wrong."),
            draft(hook="A third try."),
            verdict(False, "And again."),
        ]
        run = run_of(edition)
        pitches.generate(run.id)
    with pytest.raises(CommandError):
        call_command("repair_book_pitch", "no-such-book")
    with patch.object(gateway, "provider") as provider:
        provider.return_value.respond.side_effect = [draft(hook="A fourth try."), verdict()]
        call_command("repair_book_pitch", "havelaar")
        run.refresh_from_db()
        assert (run.status, run.error) == ("queued", "")
        pitches.generate(run.id)
        # the three drafts and three verdicts it had are read, not bought again
        assert provider.return_value.respond.call_count == 2
    run.refresh_from_db()
    assert (run.status, run.summary["repairs"]) == ("succeeded", 3)
    assert sent[0][1]["hook"] == "A fourth try."
    # an approved pitch is not taken up again
    with pytest.raises(CommandError):
        call_command("repair_book_pitch", "havelaar")


def test_a_line_too_long_for_a_card_goes_back_without_paying_the_checker(sent):
    edition = book()
    with patch.object(gateway, "provider") as provider:
        provider.return_value.respond.side_effect = [draft(hook="x" * 81), draft(), verdict()]
        pitches.generate(run_of(edition).id)
        asked = [call.args[0] for call in provider.return_value.respond.call_args_list]
    assert "81 characters" in json.loads(asked[1]["input"])["feedback"]
    assert sent[0][1]["hook"] == HOOK


@pytest.mark.parametrize(
    ("answers", "error"),
    [
        ([draft(enough=False, hook="", why="", claims=())], "does not know the book"),
        ([draft(), verdict(False, "Wrong."), draft()], "changed nothing"),
        ([draft(), verdict(False, "")], pitches.REFUSAL),
    ],
)
def test_a_book_the_writer_does_not_know_or_cannot_mend_gets_none(sent, answers, error):
    edition = book()
    with patch.object(gateway, "provider") as provider:
        provider.return_value.respond.side_effect = answers
        run = run_of(edition)
        pitches.generate(run.id)
    run.refresh_from_db()
    assert run.status == "failed" and error in run.error
    assert sent == []


def test_a_plan_with_no_room_holds_the_job_and_the_draft_is_not_bought_again(sent):
    edition = book()
    with patch.object(gateway, "provider") as provider:
        provider.return_value.respond.side_effect = [draft(), AllowanceUsedUp("codex is used up")]
        run = run_of(edition)
        pitches.generate(run.id)
        run.refresh_from_db()
        assert (run.status, run.summary["held"]) == ("cancelled", True)
        # not at once: the quarter-hour pass after its lease takes it up
        assert pitches.dispatch_all_due() == []
        later(run)
        provider.return_value.respond.side_effect = [verdict()]
        assert pitches.dispatch_all_due() == ["havelaar"]
        pitches.generate(run.id)
        assert provider.return_value.respond.call_count == 3
    run.refresh_from_db()
    assert run.status == "succeeded" and len(sent) == 1


def test_a_pitch_almonium_did_not_take_is_not_approved_and_is_sent_again(sent, monkeypatch):
    edition = book()

    def down(edition, pitch):
        raise pitches.Transient("Almonium did not take the pitch with HTTP 503.")

    monkeypatch.setattr(pitches, "tell", down)
    with patch.object(gateway, "provider") as provider:
        provider.return_value.respond.side_effect = [draft(), verdict()]
        run = run_of(edition)
        pitches.generate(run.id)
        run.refresh_from_db()
        assert run.status == "cancelled" and not pitches.approved()
        monkeypatch.setattr(pitches, "tell", lambda e, pitch: sent.append((e.slug, pitch)))
        later(run)
        assert pitches.dispatch_all_due() == ["havelaar"]
        pitches.generate(run.id)
        # from the answers already paid for
        assert provider.return_value.respond.call_count == 2
    assert len(sent) == 1 and pitches.approved()


def test_one_pitch_a_work_a_few_at_a_time(sent, monkeypatch):
    monkeypatch.setattr(pitches, "AT_ONCE", 2)
    first = book()
    Edition.objects.create(
        work=first.work,
        status="published",
        language="nl",
        title="Max Havelaar",
        slug="havelaar-nl-second",
        source_sha256="b" * 64,
        published_at=timezone.now() - timedelta(days=1),
    )
    for number in range(2):
        other = book(f"later-{number}")
        Edition.objects.filter(pk=other.pk).update(
            published_at=timezone.now() - timedelta(days=2 + number)
        )
    book("mine", owner_id="01956ce3-1111-7000-8000-000000000001")
    draft_only = book("unpublished")
    Edition.objects.filter(pk=draft_only.pk).update(status="ready")

    assert pitches.dispatch_all_due() == ["havelaar", "later-0"]
    assert pitches.dispatch_all_due() == []
    waits = QueueSeen.objects.get(name=pitches.BACKLOG)
    assert (waits.waiting, waits.under_way, waits.at_once) == (1, 2, 2)
    with patch.object(gateway, "provider") as provider:
        provider.return_value.respond.side_effect = [draft(), verdict()]
        pitches.generate(first.pipeline_runs.get().id)
    # the place it left is taken at once
    assert Edition.objects.get(slug="later-1-nl").pipeline_runs.get().status == "queued"
    waits.refresh_from_db()
    assert (waits.waiting, waits.under_way) == (0, 2)


def test_a_book_closed_to_paid_work_is_pitched_all_the_same(sent):
    book("closed", no_spending=True)
    assert pitches.dispatch_all_due() == ["closed"]


def test_the_pitch_kept_stays_until_a_new_one_is_approved(sent):
    edition = book()
    with patch.object(gateway, "provider") as provider:
        provider.return_value.respond.side_effect = [draft(), verdict()]
        pitches.generate(run_of(edition).id)
    # a description reworded is no reason to write again; a book told to be another one is
    Work.objects.filter(pk=edition.work_id).update(description="Een andere beschrijving.")
    assert pitches.dispatch_all_due() == []
    Work.objects.filter(pk=edition.work_id).update(author="Eduard Douwes Dekker")
    assert pitches.approved()[edition.work_id].payload["hook"] == HOOK
    newer = "An official is ruined for telling the truth about Java."
    with patch.object(gateway, "provider") as provider:
        provider.return_value.respond.side_effect = [draft(hook=newer), verdict()]
        assert pitches.dispatch_all_due() == ["havelaar"]
        pitches.generate(edition.pipeline_runs.latest("created_at").id)
    assert pitches.approved()[edition.work_id].payload["hook"] == newer
    assert [pitch["hook"] for _, pitch in sent] == [HOOK, newer]


def test_nothing_starts_where_pitches_are_not_made_or_no_plan_answers(sent, settings, monkeypatch):
    book()
    settings.BOOK_PITCHES_AUTO = False
    assert pitches.dispatch_all_due() == []
    settings.BOOK_PITCHES_AUTO = True
    settings.AI_PLANS = "codex"
    assert pitches.dispatch_all_due() == []
    settings.AI_PLANS = "claude-code,codex"
    open_plans(monkeypatch, lambda plan: plan != "claude-code")
    assert pitches.dispatch_all_due() == []
    settings.BOOK_PITCH_CHECKERS = ["codex:gpt-6.2-astra:medium:search"]
    open_plans(monkeypatch, lambda plan: plan != "codex")
    assert pitches.dispatch_all_due() == []
    # with every checker's plan refusing, one job is sent to look
    open_plans(monkeypatch, lambda plan: plan != "codex", looks=lambda plan: True)
    assert pitches.dispatch_all_due() == ["havelaar"]


def test_with_codex_used_up_another_claude_model_looks_the_claims_up(sent, monkeypatch):
    edition = book()
    # Codex would let one job look, and is not asked while Claude answers
    open_plans(monkeypatch, lambda plan: plan != "codex", looks=lambda plan: True)
    with patch.object(gateway, "provider") as provider:
        provider.return_value.respond.side_effect = [draft(), verdict()]
        run = run_of(edition)
        pitches.generate(run.id)
        seats = [call.args[0] for call in provider.call_args_list]
        asked = [call.args[0] for call in provider.return_value.respond.call_args_list]
    assert [(seat.provider, seat.model) for seat in seats] == [
        ("claude-code", "claude-opus-5-6"),
        ("claude-code", "claude-sonnet-5-6"),
    ]
    assert asked[1]["tools"] == [{"type": "web_search"}]
    run.refresh_from_db()
    assert run.status == "succeeded"
    assert run.summary["checker"] == "claude-code:claude-sonnet-5-6:medium:search"
    assert len(sent) == 1


def test_an_emptied_almonium_is_sent_every_pitch_again(sent, monkeypatch):
    edition = book()
    with patch.object(gateway, "provider") as provider:
        provider.return_value.respond.side_effect = [draft(), verdict()]
        pitches.generate(run_of(edition).id)
    posts = []
    monkeypatch.setattr(
        "almonium_studio.publishing.publication._signed_post",
        lambda path, payload, **how: posts.append((path, payload, how["method"])),
    )
    monkeypatch.setattr(
        "almonium_studio.publishing.publication.announce_to_mirrors", lambda *a, **k: {}
    )
    monkeypatch.setattr(
        "almonium_studio.catalog.management.commands.announce_library.publish_to_almonium",
        lambda edition: "id",
    )
    call_command("announce_library", "--main")
    assert posts == [
        (
            "/internal/books/pitches",
            {"workSlug": "havelaar", "language": "en", "hook": HOOK, "whyRead": WHY},
            "PUT",
        )
    ]


def test_the_rules_no_reader_is_needed_for():
    def wrong(**fields):
        said = {"enough": True, "hook": HOOK, "why": WHY, "claims": [], **fields}
        return copy.problems(copy.Draft(**said))

    assert wrong() == []
    assert "70 at most" in wrong(hook="x" * 71)[0]
    assert wrong(hook="Who killed the judge?") and wrong(hook="") and wrong(hook='A "trial".')
    assert "150 to 420" in wrong(why="Too short.")[0] and wrong(why="x" * 421)
    assert "masterpiece" in wrong(why=WHY + " A masterpiece.")[0]
    assert wrong(why=WHY + " See https://example.com") and wrong(why=WHY + "\nMore.")


def test_import_hold_only_delays_the_selected_works(sent):
    from almonium_studio.catalog.models import PreparedBookQueue
    from almonium_studio.productions.book_queues import defer_extras

    first = book()
    other = book("another")
    batch = PreparedBookQueue.objects.create(
        name="Pilot", goal="import", shelf_outcomes={"catalogue:1": {"edition": str(first.id)}}
    )
    defer_extras(batch.pk, [first.id])
    assert pitches.dispatch_all_due() == [other.work.slug]
    defer_extras(batch.pk, [first.id], deferred=False)
    assert pitches.dispatch_all_due() == [first.work.slug]
