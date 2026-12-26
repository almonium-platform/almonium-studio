"""Why work stopped is a code; no decision reads the words of a sentence (``jobs/causes.py``)."""

from __future__ import annotations

import importlib
from datetime import timedelta

import pytest
from django.utils import timezone

from almonium_studio.ai.cli_calls import (
    AllowanceUsedUp,
    BudgetReached,
    NetworkDown,
    every_account_paused,
    recorded_error,
)
from almonium_studio.catalog.models import Edition, PipelineRun, Work
from almonium_studio.jobs import causes
from almonium_studio.jobs.causes import Cause, causes_of
from almonium_studio.productions import production
from almonium_studio.productions.production import STARTS, VERSION, Held, _started, held


@pytest.mark.parametrize(
    ("error", "named"),
    [
        (AllowanceUsedUp("You've hit your weekly limit"), {Cause.ALLOWANCE}),
        (BudgetReached("OpenAI API has cost $2.00 of its $2.00"), {Cause.BUDGET}),
        (NetworkDown("getaddrinfo EAI_AGAIN"), {Cause.NETWORK}),
        (
            AllowanceUsedUp(every_account_paused("Claude")),
            {Cause.ALLOWANCE, Cause.CLAUDE_CLOSED},
        ),
        (AllowanceUsedUp(every_account_paused("Codex")), {Cause.ALLOWANCE, Cause.CODEX_CLOSED}),
    ],
)
def test_a_job_that_records_a_refusal_names_its_cause(error, named):
    # what every job writes into its error, and what a production reads there
    assert causes_of(recorded_error(error)) == named
    # a job that kept only the type of its error names the same cause
    assert causes_of(type(error).__name__) == named & set(causes.REFUSALS)


def test_a_job_that_stopped_for_no_circumstance_names_none():
    assert causes_of("ValueError") == frozenset()
    assert causes_of("") == frozenset() and causes_of(None) == frozenset()


def test_the_janitors_words_and_a_busy_jobs_words_name_their_causes():
    assert causes_of(causes.left_behind("2 hours")) == {Cause.LEFT_BEHIND}
    assert causes.left_behind("30 minutes").startswith("Left behind: nothing worked on this job")
    assert causes_of(f"Assessment {causes.ALREADY_RUNNING}; inspect its ledger.") == {Cause.BUSY}


def test_every_job_that_says_it_is_busy_says_it_in_the_words_a_production_knows():
    """The jobs a production takes up again when a dead worker's work still counted."""

    from pathlib import Path

    import almonium_studio

    root = Path(almonium_studio.__file__).parent
    for module in ("difficulty/chapter_analysis.py", "alignment/sentence_alignment.py"):
        text = (root / module).read_text()
        assert "{ALREADY_RUNNING}" in text, module
        assert "already running" not in text, module
    # the pieces of a book say it with one error, which carries the words
    assert causes_of(str(causes.StillRunning("The audit of a chapter"))) == {Cause.BUSY}
    for module, error in (
        ("levels/pilot_difficulty.py", "ReadingBusy("),
        ("levels/adaptation.py", "StillRunning("),
        ("levels/book_adaptation.py", "StillRunning("),
        ("levels/fidelity_audit.py", "StillRunning("),
    ):
        text = (root / module).read_text()
        assert f"raise {error}" in text, module
        assert "already running" not in text, module


def test_a_refusals_words_are_looked_for_messages_first():
    assert causes.words(*causes.REFUSALS) == (
        "Allowance used up",
        "Budget reached",
        "Network unreachable",
        "AllowanceUsedUp",
        "BudgetReached",
        "NetworkDown",
    )


def test_a_code_from_another_version_is_left_out_and_not_an_error():
    assert causes.known(["allowance", "something-new", "restarted"]) == {
        Cause.ALLOWANCE,
        Cause.RESTARTED,
    }
    assert causes.known(None) == frozenset()


def _held(slug, *, error, held_for=None, hours_ago=2.0):
    work = Work.objects.create(slug=f"cause-{slug}", title=slug, author="Author")
    source = Edition.objects.create(work=work, slug=f"cause-{slug}-en", language="en")
    state = {"levels": ["B2"], "languages": []}
    if held_for is not None:
        state["held_for"] = held_for
    return PipelineRun.objects.create(
        edition=source,
        stage=PipelineRun.Stage.ADAPT,
        processor_version=VERSION,
        status=PipelineRun.Status.FAILED,
        input_hash="",
        idempotency_key=f"{slug}:production",
        error=error,
        finished_at=timezone.now() - timedelta(hours=hours_ago),
        summary=state,
    )


@pytest.mark.django_db
def test_jobs_are_found_by_the_cause_their_error_names():
    refused = _held("refused", error=recorded_error(AllowanceUsedUp("limit reached")))
    typed = _held("typed", error="NetworkDown")
    _held("own", error="ValueError")

    found = PipelineRun.objects.filter(causes.failed_for(*causes.REFUSALS))
    assert set(found) == {refused, typed}
    assert list(PipelineRun.objects.filter(causes.failed_for(Cause.NETWORK))) == [typed]


@pytest.mark.django_db
def test_what_starts_a_held_book_again_reads_the_cause_and_not_the_sentence():
    # the sentence was reworded and names nothing; the cause still says the plan was used up
    reworded = _held("reworded", error="B2 held: the plan said no.", held_for=["allowance"])
    # a verdict on the book whose sentence happens to quote every word a hold was known by
    _held(
        "quoting",
        error="B1 held: the reviewer wrote 'Allowance used up', 'Left behind', 'was started'.",
        held_for=[],
    )

    assert held() == [reworded]
    assert held(allowance_only=True) == [reworded]
    assert held(interrupted_only=True) == []


@pytest.mark.django_db
def test_a_production_the_janitor_closed_is_known_by_the_jobs_own_error():
    closed = _held("closed", error=causes.left_behind("2 hours"))

    assert production.held_for(closed) == {Cause.LEFT_BEHIND}
    assert held(interrupted_only=True) == [closed]
    assert held(allowance_only=True) == []


@pytest.mark.django_db
def test_a_book_held_while_no_account_of_a_plan_is_open_waits_for_one():
    waiting = _held("closed", error="B2 held.", held_for=["allowance", "claude_closed"])

    assert held(allowance_only=True, not_held_for=[Cause.CLAUDE_CLOSED]) == []
    assert held(allowance_only=True, not_held_for=[Cause.CODEX_CLOSED]) == [waiting]
    assert held(allowance_only=True) == [waiting]


def test_a_step_started_too_often_after_a_refused_job_is_held_for_the_refusal_too():
    """A book whose last start a plan refused is started again with the others the plan held."""

    state = {"starts": {"assess fr": STARTS}, "log": []}
    said = recorded_error(AllowanceUsedUp("limit reached"))
    with pytest.raises(Held) as plan:
        _started(state, "assess fr", last=said, last_causes=causes_of(said))
    assert plan.value.causes == {Cause.RESTARTED, Cause.ALLOWANCE}

    with pytest.raises(Held) as own:
        _started(state, "assess fr", last="The CLI broke.", last_causes=causes_of("The CLI broke."))
    assert own.value.causes == {Cause.RESTARTED}


def test_a_hold_that_is_a_verdict_names_no_cause():
    assert Held("Chapter(s) 2 still read above B1 after the rewrites.").causes == frozenset()


def test_finished_productions_get_their_causes_from_the_words_they_were_held_with():
    """The release's one pass over what was held before holds recorded causes (0096)."""

    migration = importlib.import_module("almonium_studio.catalog.migrations.0096_hold_causes")
    state = {
        "outcomes": {
            "B2": {
                "outcome": "held",
                "reasons": ["'book B2' was started 2 times and did not finish."],
            },
            "B1": {"outcome": "not attempted", "reasons": ["B2, the level above, was held."]},
            "uk": {
                "outcome": "held",
                "reasons": ["Allowance used up: every Claude account is paused"],
            },
            "de": {"outcome": "held", "reasons": ["3 serious finding(s) could not be corrected."]},
            "fr": {"outcome": "ready", "note": "Both gates passed."},
        }
    }
    error = (
        "B2 held: 'book B2' was started 2 times and did not finish.; uk held: Allowance used "
        "up: every Claude account is paused; de held: 3 serious finding(s)"
    )

    assert migration.fill(state, error, failed=True)

    assert state["outcomes"]["B2"]["causes"] == ["restarted"]
    assert state["outcomes"]["uk"]["causes"] == ["allowance", "claude_closed"]
    assert state["outcomes"]["de"]["causes"] == []
    assert "causes" not in state["outcomes"]["B1"] and "causes" not in state["outcomes"]["fr"]
    assert state["held_for"] == ["allowance", "claude_closed", "restarted"]
    # every code the pass writes is one this version knows, and a production under way that
    # day names its earlier holds by the same words (``_name_earlier_holds``)
    assert set(migration.WORDS) <= {cause.value for cause in Cause}
    earlier = {str(cause): words for cause, words in production._EARLIER_WORDS.items()}
    assert earlier == migration.WORDS
    # a second pass finds nothing to add
    assert not migration.fill(state, error, failed=True)

    closed = {"outcomes": {}}
    assert migration.fill(closed, "Left behind: nothing worked on this job.", failed=True)
    assert closed["held_for"] == ["left_behind"]
    finished = {"outcomes": {"B2": {"outcome": "ready", "note": "Both gates passed."}}}
    assert not migration.fill(finished, "", failed=False)


def test_a_production_under_way_at_the_release_names_the_holds_it_made_before():
    """Four productions on production held a target before holds recorded causes."""

    state = {
        "outcomes": {
            "de": {
                "outcome": "held",
                "reasons": [
                    "'review de after 2 rewritten' was started 2 times and did not finish."
                ],
            },
            "fr": {
                "outcome": "held",
                "reasons": ["Nothing finished 'corrections' in 3:00:00: Assessing the level."],
            },
            "es": {"outcome": "held", "reasons": ["1 serious finding(s) could not be corrected."]},
            "pt": {"outcome": "held", "reasons": ["the plan said no."], "causes": ["allowance"]},
            "it": {"outcome": "ready", "note": "Both gates passed."},
        }
    }

    production._name_earlier_holds(state)

    assert state["outcomes"]["de"]["causes"] == ["restarted"]
    assert state["outcomes"]["fr"]["causes"] == ["timed_out"]
    assert state["outcomes"]["es"]["causes"] == []
    # one that recorded its causes is not read by its words
    assert state["outcomes"]["pt"]["causes"] == ["allowance"]
    assert "causes" not in state["outcomes"]["it"]
