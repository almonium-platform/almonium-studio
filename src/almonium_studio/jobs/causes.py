"""Why work stopped, when the reason is a circumstance and says nothing about the book.

A plan whose allowance ran out, a provider that could not be reached, a worker that stopped
under its job: each is a ``Cause``, and what happens next (wait, start again, leave for a
person) is decided by the cause and never by the words of a sentence. Until 25 December 2026
every such decision looked for words inside an error ("was started", "Left behind"), in the
place that decided, so a sentence reworded for a reader could change what the timers did.

Two kinds of record carry a cause:

- A production that came to its own end keeps, with each target it held, the causes of the
  hold (``outcomes[target]["causes"]``) and their sum in ``held_for``. Nothing reads its
  sentences (``productions/production.py``).
- A job (a ``PipelineRun`` or an ``AIRun``) has only its error. More than a hundred places
  record one, so the cause stays in the text, where no writer can forget it, and this module
  is the one place that knows the words: the writers take them from here and the readers ask
  ``causes_of``.
"""

from __future__ import annotations

from enum import StrEnum

from django.db.models import Q

from almonium_studio.ai.cli_calls import (
    ALLOWANCE_USED_UP,
    BUDGET_REACHED,
    NETWORK_DOWN,
    every_account_paused,
    every_account_refused,
)


class Cause(StrEnum):
    # a plan's allowance is used up; the meter's timer starts the book again once it answers
    ALLOWANCE = "allowance"
    # which plan's allowance it was, where the error says; the hold is lifted when that plan
    # answers (spending/plan_health.py)
    CLAUDE_USED_UP = "claude_used_up"
    CODEX_USED_UP = "codex_used_up"
    # the owner's monthly cap on a provider is spent (spending/budgets.py)
    BUDGET = "budget"
    # the provider could not be reached
    NETWORK = "network"
    # no account of the plan may be asked: the book waits until one is open again
    CLAUDE_CLOSED = "claude_closed"
    CODEX_CLOSED = "codex_closed"
    # the job's worker stopped under it and the job was closed for that
    LEFT_BEHIND = "left_behind"
    # the job found the same work still counted as running, usually a dead worker's
    BUSY = "busy"
    # A production's own, never a job's:
    # a step went longer than a step may without finishing
    TIMED_OUT = "timed_out"
    # one thing was started as often as it may be and did not finish
    RESTARTED = "restarted"
    # a step raised an error of its own several times running
    BROKEN = "broken"


# What a plan, a cap or the network refused; a production waits on these without counting.
# In the order their words are looked for in an error that holds several.
REFUSALS = (Cause.ALLOWANCE, Cause.BUDGET, Cause.NETWORK)

# The first words of the error of a job closed because its worker stopped (``left_behind``).
LEFT_BEHIND = "Left behind"
# The words of a job that found its work still counted as running.
ALREADY_RUNNING = "already running"

# The words a job's error holds for each cause: a message, or the error's type where only that
# was kept (``cli_calls.recorded_error``). In the order a refusal's own words are looked for.
_WORDS: dict[Cause, tuple[str, ...]] = {
    Cause.ALLOWANCE: (ALLOWANCE_USED_UP, "AllowanceUsedUp"),
    Cause.CLAUDE_USED_UP: (
        f"{ALLOWANCE_USED_UP}: Claude",
        f"{ALLOWANCE_USED_UP}: {every_account_refused('Claude')}",
    ),
    Cause.CODEX_USED_UP: (
        f"{ALLOWANCE_USED_UP}: Codex",
        f"{ALLOWANCE_USED_UP}: {every_account_refused('Codex')}",
    ),
    Cause.BUDGET: (BUDGET_REACHED, "BudgetReached"),
    Cause.NETWORK: (NETWORK_DOWN, "NetworkDown"),
    Cause.CLAUDE_CLOSED: (every_account_paused("Claude"),),
    Cause.CODEX_CLOSED: (every_account_paused("Codex"),),
    Cause.LEFT_BEHIND: (LEFT_BEHIND,),
    Cause.BUSY: (ALREADY_RUNNING,),
}


class StillRunning(ValueError):
    """The piece this job needs counts as running: another worker makes it now, or one died
    making it a moment ago and it is free again within ``watch.SILENT``.

    Nothing went wrong with the work, so nobody counts it as a failure: a job that meets it is
    put back and sent again a little later (``watch.watched``) and a production's step waits.
    A job that closes its run as failed on any error lets this one through first. The message
    carries no book text.
    """

    def __init__(self, what: str):
        super().__init__(f"{what} is {ALREADY_RUNNING} elsewhere")


def words(*causes: Cause) -> tuple[str, ...]:
    """The words a job's error holds for these causes: the messages first, then the types."""

    found = [_WORDS[cause] for cause in causes]
    return tuple(texts[0] for texts in found) + tuple(text for texts in found for text in texts[1:])


def causes_of(error: str | None) -> frozenset[Cause]:
    """The circumstances a job's error names; empty when it names none."""

    if not error:
        return frozenset()
    return frozenset(
        cause for cause, texts in _WORDS.items() if any(text in error for text in texts)
    )


def failed_for(*causes: Cause) -> Q:
    """The jobs whose error names one of the causes, as a filter."""

    named = Q()
    for text in words(*causes):
        named |= Q(error__contains=text)
    return named


def left_behind(silent_for: str) -> str:
    """The error of a job closed because nothing worked on it for ``silent_for``."""

    return (
        f"{LEFT_BEHIND}: nothing worked on this job for over {silent_for}, most likely "
        "because its worker was restarted. Start it again."
    )


def known(codes) -> frozenset[Cause]:
    """The causes among stored codes; a code this version does not know is left out."""

    values = {cause.value for cause in Cause}
    return frozenset(Cause(code) for code in codes or () if code in values)
