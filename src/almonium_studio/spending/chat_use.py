"""The owner's own chats on the plan accounts, as the machine they ran on counted them.

A Claude Code or Codex session spends the same weekly allowance as the Studio's jobs, and
only its own log says what it used. ``chat-use-for-production`` on that machine adds the logs
up by hour, account and model and hands the sums to ``manage.py record_chat_use``; this
module keeps them (``ChatUse``) and prices them for the Spending page (``week_use.py``).

A machine sends every hour since a moment each time, so what it sends replaces what it sent
before for those hours: a second sending changes nothing and a corrected count is taken.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from django.db import transaction

from almonium_studio.ai.pricing import LIST_PRICES, MILLION
from almonium_studio.catalog.models import ChatUse

PROVIDERS = ("claude-code", "codex")
TOKEN_FIELDS = (
    "input_tokens",
    "cached_input_tokens",
    "cache_write_tokens",
    "cache_write_hour_tokens",
    "output_tokens",
)
# far more than a month of hours on every account and model one machine can have
MAX_ROWS = 50_000
# Anthropic prices input written to a cache above plain input: a quarter more when the cache
# is kept five minutes, twice when it is kept an hour.
CACHE_WRITE = Decimal("1.25")
CACHE_WRITE_HOUR = Decimal(2)
# Models the owner chats with and the Studio gives no work to, per million tokens: input,
# cached input, output. They are kept out of ``pricing.LIST_PRICES`` because a price there
# lets a model be given a seat (``ai/seats.py``). As price listings reported them on
# 26 December 2026, not read from the vendors' own pages: GPT-6.3 Astra is priced as 6.2
# was (a request over 272,000 input tokens costs twice that; not counted here), and Haiku
# 5.5 at its rate for prompts up to 100,000 tokens (five times that above).
CHAT_PRICES = {
    "gpt-6.3-astra": ("8", "0.4", "40"),
    "claude-haiku-5-5": ("0.1", "0.01", "0.5"),
}


class Refused(ValueError):
    """What was sent cannot be kept as written; nothing was changed."""


def _moment(value: Any, what: str) -> datetime:
    try:
        moment = datetime.fromisoformat(str(value))
    except ValueError as error:
        raise Refused(f"{what} is not a moment: {value!r}") from error
    if moment.tzinfo is None:
        raise Refused(f"{what} names no time zone: {value!r}")
    return moment.astimezone(UTC)


def _count(row: dict, name: str) -> int:
    value = row.get(name, 0)
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise Refused(f"{name} is not a count: {value!r}")
    return value


def record(payload: dict) -> int:
    """Keep one machine's hours since ``since`` in place of what it sent for them before."""

    if not isinstance(payload, dict) or not isinstance(payload.get("rows"), list):
        raise Refused("Send an object with machine, since and rows.")
    machine = str(payload.get("machine") or "").strip()
    if not machine or len(machine) > 80:
        raise Refused("Name the machine in at most 80 characters.")
    since = _moment(payload.get("since"), "since")
    if len(payload["rows"]) > MAX_ROWS:
        raise Refused(f"More than {MAX_ROWS} rows in one sending.")
    rows: dict[tuple, ChatUse] = {}
    for row in payload["rows"]:
        if not isinstance(row, dict):
            raise Refused("A row is an object.")
        provider = str(row.get("provider") or "")
        account = str(row.get("account") or "").strip()
        model = str(row.get("model") or "").strip()
        if provider not in PROVIDERS:
            raise Refused(f"No such provider: {provider!r}")
        if not account or len(account) > 80 or not model or len(model) > 100:
            raise Refused("A row names its account and its model.")
        hour = _moment(row.get("hour"), "hour")
        if hour.minute or hour.second or hour.microsecond:
            raise Refused(f"A row is a whole hour: {row.get('hour')!r}")
        if hour < since:
            raise Refused(f"A row is from before since: {row.get('hour')!r}")
        key = (provider, account, hour, model)
        if key in rows:
            raise Refused(f"The same hour, account and model twice: {key!r}")
        rows[key] = ChatUse(
            machine=machine,
            provider=provider,
            account=account,
            hour=hour,
            model=model,
            replies=_count(row, "replies"),
            **{name: _count(row, name) for name in TOKEN_FIELDS},
        )
    with transaction.atomic():
        ChatUse.objects.filter(machine=machine, hour__gte=since).delete()
        ChatUse.objects.bulk_create(rows.values(), batch_size=1000)
    return len(rows)


def priced_model(model: str) -> str | None:
    """The price table's name for a model as a session log writes it, or none."""

    prices = _prices()
    if model in prices:
        return model
    # a log may name the dated release: ``claude-opus-5-6-20261201``
    for name in sorted(prices, key=len, reverse=True):
        if model.startswith(f"{name}-"):
            return name
    return None


def _prices() -> dict[str, tuple[str, str, str]]:
    return {**CHAT_PRICES, **LIST_PRICES}


def list_usd(
    model: str,
    *,
    input_tokens: int,
    cached_input_tokens: int,
    cache_write_tokens: int,
    cache_write_hour_tokens: int,
    output_tokens: int,
) -> Decimal | None:
    """The tokens at the provider's list price; none for a model the price table lacks."""

    name = priced_model(model)
    if name is None:
        return None
    fresh, cached, output = (Decimal(price) for price in _prices()[name])
    return (
        Decimal(input_tokens) * fresh
        + Decimal(cached_input_tokens) * cached
        + (cache_write_tokens * CACHE_WRITE + cache_write_hour_tokens * CACHE_WRITE_HOUR) * fresh
        + Decimal(output_tokens) * output
    ) / MILLION
