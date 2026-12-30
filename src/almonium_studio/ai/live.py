"""Route a learner's question on the worker that can actually answer it."""

from __future__ import annotations

from datetime import timedelta

from django.utils import timezone

from almonium_studio.ai import gateway, switch
from almonium_studio.ai.seats import EFFORTS, Seat
from almonium_studio.catalog.models import PlanAccount, PlanMeterReading, PlanRefusal
from almonium_studio.spending import plan_health

# Only adapters that can turn off tools for learner text. A tier is a preference.
LINES = {
    "fast": ("codex:luna", "codex:terra"),
    "balanced": ("codex:sol", "claude-code:sonnet"),
    "frontier": ("codex:astra", "claude-code:opus", "claude-code:fable"),
}
ORDER = {
    "fast": ("fast", "balanced", "frontier"),
    "balanced": ("balanced", "fast", "frontier"),
    "frontier": ("frontier", "balanced", "fast"),
}
MAX_WAIT = timedelta(seconds=25)


def _order(request):
    # Smaller lines skipped ordinary words in passage trials. Keep that floor on fallback too.
    if request["purpose"] == "discover_resolution":
        return ("balanced", "frontier")
    return ORDER[request["tier"]]


def choices(request: dict) -> list[str]:
    tier = request.get("tier")
    effort = request.get("effort")
    if not isinstance(tier, str) or tier not in ORDER or effort not in EFFORTS:
        raise ValueError("Unknown live tier or effort")
    if not isinstance(request.get("purpose"), str) or switch.group_of(request["purpose"]) != "live":
        raise ValueError("Unknown learner job")
    if set(request) - {"tier", "effort", "purpose", "instructions", "input", "schema", "salt"}:
        raise ValueError("A live job accepts text and a schema only")
    if not isinstance(request.get("schema"), dict) or request["schema"].get("type") != "object":
        raise ValueError("A live job requires an object schema")
    for field in ("input", "instructions", "salt"):
        if not isinstance(request.get(field), str) or not request[field].strip():
            raise ValueError(f"Missing live {field}")
    return [f"{line}:{effort}" for group in _order(request) for line in LINES[group]]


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


def ranked(request: dict):
    """Keep the requested quality first, then prefer the provider with more room."""
    scores = {}
    for group in _order(request):
        candidates = []
        for line in LINES[group]:
            written = f"{line}:{request['effort']}"
            seat = gateway.route(written)
            if gateway.unavailable(seat):
                continue
            plan = plan_health.plan_of_seat(seat)
            if plan not in scores:
                scores[plan] = max(room(seat, request["purpose"]).values(), default=0)
            if scores[plan]:
                candidates.append((written, seat, scores[plan]))
        for written, seat, _ in sorted(candidates, key=lambda item: -item[2]):
            yield written, seat
