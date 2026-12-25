"""Whether a plan's accounts answer now: one record that every server and every job consults.

Nobody can know when a used-up plan answers again. A CLI names a time, but resets are granted
early, moved and banked, so nothing here waits for a date. An account is closed by the first
call it refuses, and opened by the first sign that it answers:

- **A refusal closes it for everybody** (``PlanRefusal``). Until 25 December 2026 each worker
  process remembered its own refusals, so every one of them found out for itself.
- **One call in ASK_AGAIN is let through** to a closed account (``may_ask``), whoever makes it;
  the others go to the next account or are held without starting a CLI. A refused call is free.
- **An answer opens it**, and so does a meter with room, read every quarter of an hour whether
  or not anything is asked (``meter_read``). A full meter closes nothing: only a refusal does.

``ai/cli_calls.on_open_account`` stands before every call to a plan and is where refusals and
answers are recorded, so no step has to report anything. A job that waits for a plan is a row
that names it (``jobs/waiting.hold``) and is sent when the plan is open, however long that is.

A plan is written ``codex``, ``claude-code``, ``antigravity``, or with a scope after a colon
where some of its models have a limit of their own: ``claude-code:fable``.
"""

from __future__ import annotations

import logging
from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

from almonium_studio.jobs.causes import Cause, causes_of

logger = logging.getLogger(__name__)

# How often a closed account is asked again, by one call for all workers together.
ASK_AGAIN = timedelta(minutes=5)
# A meter read this soon after a refusal may be from before it.
METER_LAG = timedelta(minutes=2)

_PLAN_OF_CAUSE = {
    Cause.CODEX_USED_UP: "codex",
    Cause.CODEX_CLOSED: "codex",
    Cause.CLAUDE_USED_UP: "claude-code",
    Cause.CLAUDE_CLOSED: "claude-code",
}


def scope_of(model: str) -> str:
    """The limit of its own a model has within its plan, or "" for the plan's common one."""

    return "fable" if "fable" in (model or "") else ""


def plan_of_seat(seat) -> str:
    """The plan a seat's calls wait for; "" for one that is on no plan."""

    if not seat.on_plan:
        return ""
    scope = scope_of(seat.model)
    return f"{seat.provider}:{scope}" if scope else seat.provider


def plan_of_error(error: str | None) -> str:
    """The plan whose refusal a job's error names, or "" when it names none."""

    named = causes_of(error)
    return next((plan for cause, plan in _PLAN_OF_CAUSE.items() if cause in named), "")


def _refusals(provider: str, scope: str):
    from almonium_studio.catalog.models import PlanRefusal

    return PlanRefusal.objects.filter(provider=provider, scope__in={"", scope})


# What a call does (ai/cli_calls.on_open_account).


def may_ask(provider: str, account: str, scope: str = "") -> bool:
    """Whether this call may go to the account: it is open, or this is the call that looks."""

    now = timezone.now()
    rows = _refusals(provider, scope).filter(account=account)
    due = [row.ask_again_at <= now for row in rows]
    if not due:
        return True
    if not all(due):
        return False
    # several calls may see it due; the one whose update lands is the one that looks
    return rows.filter(ask_again_at__lte=now).update(ask_again_at=now + ASK_AGAIN) == len(due)


def refused(provider: str, account: str, reason: str, scope: str = "") -> None:
    from almonium_studio.catalog.models import PlanRefusal

    now = timezone.now()
    _, first = PlanRefusal.objects.update_or_create(
        provider=provider,
        account=account,
        scope=scope,
        defaults={"reason": reason[:300], "last_refused_at": now, "ask_again_at": now + ASK_AGAIN},
        create_defaults={
            "reason": reason[:300],
            "refused_at": now,
            "last_refused_at": now,
            "ask_again_at": now + ASK_AGAIN,
        },
    )
    if first:
        logger.warning("%s %s %s is closed: %s", provider, account, scope, reason[:200])


def answered(provider: str, account: str, asked_at, scope: str = "") -> None:
    """The account answered a call made at ``asked_at``: it is open, unless it has refused
    another since."""

    _open(
        _refusals(provider, scope).filter(account=account, last_refused_at__lte=asked_at),
        "it answered",
    )


def meter_read(
    provider: str,
    account: str,
    *,
    week_percent: int,
    session_percent: int | None = None,
    fable_week_percent: int | None = None,
) -> None:
    """A meter with room opens an account that had refused."""

    if week_percent >= 100 or (session_percent or 0) >= 100:
        return
    rows = _refusals(provider, "fable").filter(
        account=account, last_refused_at__lte=timezone.now() - METER_LAG
    )
    if (fable_week_percent or 0) >= 100:
        rows = rows.filter(scope="")
    _open(rows, f"its meter shows {week_percent}% of the week used")


def _open(rows, why: str) -> None:
    for row in rows:
        row.delete()
        logger.warning(
            "%s %s %s is open again: %s. It had refused since %s.",
            row.provider,
            row.account,
            row.scope,
            why,
            f"{row.refused_at:%Y-%m-%d %H:%M}",
        )


# What a job that waits asks.


def _open_accounts(provider: str) -> list[str]:
    """The accounts the owner has not paused or archived, and keys with budget left."""

    from almonium_studio.spending import plan_pause

    listed = {
        "codex": plan_pause.open_codex_accounts,
        "claude-code": plan_pause.open_claude_accounts,
        "antigravity": plan_pause.open_antigravity_accounts,
    }.get(provider)
    return [path.name for path in listed()] if listed else []


def is_open(plan: str) -> bool:
    """Whether some account of the plan answers, as far as anyone knows."""

    provider, _, scope = plan.partition(":")
    accounts = set(_open_accounts(provider))
    closed = set(_refusals(provider, scope).values_list("account", flat=True))
    return bool(accounts - closed)


def take_trial(plan: str) -> bool:
    """Whether the caller may send one job to see if a closed plan answers.

    The jobs that wait are held back while a plan is closed, so somebody has to be sent to
    look; one in ASK_AGAIN, whoever asks first.
    """

    provider, _, scope = plan.partition(":")
    now = timezone.now()
    due = _refusals(provider, scope).filter(
        Q(trial_at__isnull=True) | Q(trial_at__lte=now - ASK_AGAIN),
        account__in=_open_accounts(provider),
        ask_again_at__lte=now,
    )
    return bool(due.update(trial_at=now))


def go_on(plan: str) -> bool:
    """Whether one waiting piece of work may go on now: its plan is open, or it looks."""

    return is_open(plan) or take_trial(plan)


def closed_accounts() -> dict[tuple[str, str], object]:
    """The accounts that refuse every call, with the time of their first refusal."""

    from almonium_studio.catalog.models import PlanRefusal

    return {
        (row.provider, row.account): row.refused_at for row in PlanRefusal.objects.filter(scope="")
    }
