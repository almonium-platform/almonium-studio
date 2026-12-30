"""Model lines and account headroom shared by interactive requests and background jobs."""

from __future__ import annotations

from datetime import timedelta

from django.utils import timezone

from almonium_studio.ai import gateway
from almonium_studio.ai.seats import EFFORTS, Seat
from almonium_studio.catalog.models import PlanAccount, PlanMeterReading, PlanRefusal
from almonium_studio.spending import plan_health

# All lines here support schema-constrained answers and disabling tools for learner text.
LINES = {
    "fast": ("codex:luna", "codex:terra"),
    "balanced": ("codex:sol", "claude-code:sonnet"),
    "frontier": ("codex:astra", "claude-code:opus", "claude-code:fable"),
}


def lines(setting: str) -> tuple[str, ...]:
    """Expand a tier at one effort, preserving explicit model pins and the off switch."""
    name, _, effort = setting.strip().partition(":")
    if name not in LINES:
        return (setting,) if name else ()
    if effort not in EFFORTS:
        raise ValueError(f"A model tier needs an effort: {setting!r}")
    return tuple(f"{line}:{effort}" for line in LINES[name])


def room(seat: Seat, job: str) -> dict[str, int]:
    """Remaining points to the first applicable stop. A missing meter permits a probe.

    A stale reading is no evidence of a full week. Manual pauses, exhausted key budgets
    and archived accounts are always removed by the gateway, regardless of meter age.
    """
    now = timezone.now()
    provider = seat.provider
    scope = plan_health.scope_of(seat.model)
    blocked = set(
        PlanRefusal.objects.filter(
            provider=provider, scope__in={"", scope}, ask_again_at__gt=now
        ).values_list("account", flat=True)
    )
    limits = {a.account: a for a in PlanAccount.objects.filter(provider=provider)}
    available = {}
    for path in gateway.accounts_for(job, provider)():
        name = path.name
        if name in blocked:
            continue
        meter = (
            PlanMeterReading.objects.filter(
                provider=provider, account=name, created_at__gte=now - timedelta(minutes=45)
            )
            .order_by("-created_at")
            .first()
        )
        if meter is None:
            available[name] = 1
            continue
        account = limits.get(name)
        week = (account.pause_at_percent if account else None) or 100
        session = (account.pause_at_session_percent if account else None) or 100
        points = [100]
        if not meter.resets_at or meter.resets_at > now:
            points.append(week - meter.week_percent)
            if scope == "fable":
                points.append(100 - (meter.fable_week_percent or 0))
        if not meter.session_resets_at or meter.session_resets_at > now:
            points.append(session - (meter.session_percent or 0))
        if min(points) > 0:
            available[name] = min(points)
    return available


def ranked(groups, job: str):
    """Keep quality groups in order, then prefer the provider with more room."""
    scores = {}
    for group in groups:
        candidates = []
        for written in group:
            seat = gateway.route(written)
            if gateway.unavailable(seat):
                continue
            plan = plan_health.plan_of_seat(seat)
            if plan not in scores:
                scores[plan] = max(room(seat, job).values(), default=0)
            if scores[plan]:
                candidates.append((written, seat, scores[plan]))
        for written, seat, _ in sorted(candidates, key=lambda item: -item[2]):
            yield written, seat
