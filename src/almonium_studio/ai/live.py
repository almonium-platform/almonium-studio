"""Route a learner's question on the worker that can actually answer it."""

from __future__ import annotations

from datetime import timedelta

from almonium_studio.ai import switch, tiers
from almonium_studio.ai.seats import EFFORTS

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
    return [line for group in _order(request) for line in tiers.lines(f"{group}:{effort}")]


def ranked(request: dict):
    groups = (tiers.lines(f"{group}:{request['effort']}") for group in _order(request))
    yield from tiers.ranked(groups, request["purpose"])


def prepare_live_session(**_):
    """Do the CLI handshake only. Admission, account selection and purchase still run per check."""
    import logging

    from almonium_studio.ai import gateway

    # Both tasks use the same model tier. Only an unused, account-matched session can be taken.
    for job in ("fluency_feedback", "almo_chat"):
        try:
            choice = next(ranked({"purpose": job, "tier": "fast", "effort": "low"}), None)
            if choice and choice[1].provider == "codex":
                seat = choice[1]
                adapter = gateway.provider(seat, job=job, respect_meters=True)
                if adapter.prepare_live_session(seat.model):
                    return
        except Exception:
            logging.getLogger(__name__).warning("Live session will start on demand", exc_info=True)
