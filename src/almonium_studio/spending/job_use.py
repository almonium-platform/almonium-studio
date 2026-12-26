"""Another machine's ledger, by the hour: what its Studio's jobs drew from the plan accounts.

The owner's machine runs a Studio of its own on the same plan accounts, and its calls are in
its own ledger, not this one. ``chat-use-for-production`` there sends that ledger's sums by
hour, account, job and model; this module keeps them (``JobUse``) for the Spending page
(``week_use.py``), which shows them beside this ledger's jobs and says where each ran.

The sums arrive as that ledger stores a plan call: the plan's share of its list price. The
list price is worked out here once, on receipt, so a share measured again later does not
move an hour already kept. As with the chats, a machine sends every hour since a moment and
what it sends replaces what it sent before for those hours.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from django.db import transaction

from almonium_studio.ai.pricing import KEY_ACCOUNT_PREFIX, PLAN_SHARE_OF_LIST
from almonium_studio.catalog.models import JobUse
from almonium_studio.spending.chat_use import MAX_ROWS, Refused, _count, _moment

TOKEN_FIELDS = ("input_tokens", "cached_input_tokens", "output_tokens")


def _plan_usd(row: dict) -> Decimal:
    try:
        usd = Decimal(str(row.get("plan_usd", 0)))
    except InvalidOperation as error:
        raise Refused(f"plan_usd is not an amount: {row.get('plan_usd')!r}") from error
    if not usd.is_finite() or usd < 0:
        raise Refused(f"plan_usd is not an amount: {row.get('plan_usd')!r}")
    return usd


def record(payload: dict) -> int:
    """Keep one machine's ledger hours since ``since`` in place of what it sent before."""

    if not isinstance(payload, dict) or not isinstance(payload.get("rows"), list):
        raise Refused("Send an object with machine, since and rows.")
    machine = str(payload.get("machine") or "").strip()
    if not machine or len(machine) > 80:
        raise Refused("Name the machine in at most 80 characters.")
    since = _moment(payload.get("since"), "since")
    if len(payload["rows"]) > MAX_ROWS:
        raise Refused(f"More than {MAX_ROWS} rows in one sending.")
    rows: dict[tuple, JobUse] = {}
    for row in payload["rows"]:
        if not isinstance(row, dict):
            raise Refused("A row is an object.")
        provider = str(row.get("provider") or "")
        account = str(row.get("account") or "").strip()
        purpose = str(row.get("purpose") or "").strip()
        model = str(row.get("model") or "").strip()
        share = PLAN_SHARE_OF_LIST.get(provider)
        if not share:
            raise Refused(f"Not a plan's provider: {provider!r}")
        if not account or len(account) > 80 or account.startswith(KEY_ACCOUNT_PREFIX):
            raise Refused(f"Not a plan account: {account!r}")
        if not purpose or len(purpose) > 100 or not model or len(model) > 100:
            raise Refused("A row names its job and its model.")
        hour = _moment(row.get("hour"), "hour")
        if hour.minute or hour.second or hour.microsecond:
            raise Refused(f"A row is a whole hour: {row.get('hour')!r}")
        if hour < since:
            raise Refused(f"A row is from before since: {row.get('hour')!r}")
        key = (provider, account, hour, purpose, model)
        if key in rows:
            raise Refused(f"The same hour, account, job and model twice: {key!r}")
        rows[key] = JobUse(
            machine=machine,
            provider=provider,
            account=account,
            hour=hour,
            purpose=purpose,
            model=model,
            calls=_count(row, "calls"),
            list_usd=(_plan_usd(row) / share).quantize(Decimal("0.000001")),
            **{name: _count(row, name) for name in TOKEN_FIELDS},
        )
    with transaction.atomic():
        JobUse.objects.filter(machine=machine, hour__gte=since).delete()
        JobUse.objects.bulk_create(rows.values(), batch_size=1000)
    return len(rows)
