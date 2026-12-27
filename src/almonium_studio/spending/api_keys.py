"""API keys as accounts: added on the dashboard, called like a plan account, billed per call.

The owner's plans are signed in with a CLI on one machine and draw on a weekly allowance. An
API key is the other way to reach the same models: any environment can hold one, nothing has
to be signed in, and every call costs its list price. Each key the owner adds is one more
account of its provider (``ApiKeyAccount``), so the dashboard's switches, the order calls try
accounts in, and the hand-over to the next account when one is used up all apply to it
unchanged. The same CLI makes the call with the key in its environment: ``ANTHROPIC_API_KEY``
for Claude Code, ``CODEX_API_KEY`` for Codex. Which jobs are sent to the keys alone is the
switch's to say (``ai/switch.py``).

A key has no meter to read, so its month is counted here: every call adds what the CLI said
it cost at list price (``record_spend``), a key that has spent its monthly budget is closed
until the month turns (``open_accounts``), and the meter timer writes the share spent as the
account's reading so the dashboard shows it like any other account (``record_meters``).

The key is stored encrypted under a key derived from ``SECRET_KEY``: the database and its
backups hold no usable key without the environment's own secret.
"""

from __future__ import annotations

import base64
import hashlib
import re
import tempfile
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.db.models import F
from django.utils import timezone
from django.utils.text import slugify

from almonium_studio.ai.pricing import KEY_ACCOUNT_PREFIX
from almonium_studio.catalog.models import (
    ApiKeyAccount,
    PlanAccount,
    PlanAccountPause,
    PlanMeterReading,
)

# The providers a key can be added for: the ones whose CLI takes a key in its environment.
PROVIDERS = {"claude-code": "ANTHROPIC_API_KEY", "codex": "CODEX_API_KEY"}
PREFIX = KEY_ACCOUNT_PREFIX
PLAN_LABEL = "API key"
# What a provider answers when the key cannot pay or is not accepted: the call goes to the
# next account, like a plan whose week is used up.
REFUSED = re.compile(
    r"credit balance is too low|invalid x-api-key|invalid api key|authentication_error"
    r"|billing|quota exceeded|usage limit"
    # OpenAI's words for the same, as the Codex CLI passes them on
    r"|401 unauthorized|incorrect api key|invalid_api_key|insufficient_quota"
    r"|exceeded your current quota",
    re.IGNORECASE,
)


REFUSED_NOTE = "The provider refused this key: out of credit, or the key is not accepted."


def _fernet() -> Fernet:
    digest = hashlib.sha256(f"api-keys:{settings.SECRET_KEY}".encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def is_key_account(account: str) -> bool:
    return account.startswith(PREFIX)


def home(account: str) -> Path:
    """The directory the CLI keeps its own files in for this key; the key is not in it."""

    path = Path(tempfile.gettempdir()) / "almonium-api-keys" / account
    path.mkdir(parents=True, exist_ok=True)
    return path


def add(provider: str, name: str, key: str, monthly_budget_usd: str | Decimal) -> ApiKeyAccount:
    """Keep a new key as an account, with a first reading so the dashboard lists it at once."""

    if provider not in PROVIDERS:
        raise ValueError(f"A key can be added for {', '.join(PROVIDERS)}, not {provider!r}.")
    slug = slugify(name)[:60]
    if not slug:
        raise ValueError("Give the key a name: letters and digits.")
    key = key.strip()
    if len(key) < 20 or any(character.isspace() for character in key):
        raise ValueError("That does not look like an API key.")
    try:
        budget = Decimal(str(monthly_budget_usd))
    except InvalidOperation as error:
        raise ValueError("The monthly budget is a number of dollars.") from error
    if budget <= 0:
        raise ValueError("The monthly budget is more than zero dollars.")
    account = f"{PREFIX}{slug}"
    if ApiKeyAccount.objects.filter(provider=provider, account=account).exists():
        raise ValueError(f"A key named {slug} is kept already; remove it first.")
    row = ApiKeyAccount.objects.create(
        provider=provider,
        account=account,
        secret=_fernet().encrypt(key.encode()).decode(),
        last4=key[-4:],
        monthly_budget_usd=budget,
        month=_month(),
    )
    record_meters()
    return row


def remove(provider: str, account: str) -> None:
    """Forget a key and everything the dashboard kept about its account."""

    ApiKeyAccount.objects.filter(provider=provider, account=account).delete()
    for model in (PlanAccount, PlanAccountPause, PlanMeterReading):
        model.objects.filter(provider=provider, account=account).delete()


def environment(provider: str, account: str) -> dict[str, str]:
    """What a call on this account adds to the CLI's environment: its key, or nothing."""

    if not is_key_account(account):
        return {}
    row = ApiKeyAccount.objects.filter(provider=provider, account=account).first()
    if row is None:
        return {}
    try:
        return {PROVIDERS[provider]: _fernet().decrypt(row.secret.encode()).decode()}
    except InvalidToken as error:
        raise RuntimeError(
            f"The key {account} cannot be read: it was stored under another SECRET_KEY. "
            "Remove it and add it again."
        ) from error


def _month(now: datetime | None = None) -> date:
    return (now or timezone.now()).astimezone(UTC).date().replace(day=1)


def spent(row: ApiKeyAccount) -> Decimal:
    """What the key's calls cost this month; a row still on an earlier month has spent nothing."""

    return row.month_usd if row.month == _month() else Decimal("0")


def record_spend(provider: str, account: str, usd: float | str | Decimal | None) -> None:
    """Add a call's list price to the key's month."""

    if not is_key_account(account) or not usd:
        return
    month = _month()
    rows = ApiKeyAccount.objects.filter(provider=provider, account=account)
    rows.exclude(month=month).update(month=month, month_usd=Decimal("0"))
    rows.update(month_usd=F("month_usd") + Decimal(str(usd)))


def open_accounts(provider: str) -> list[Path]:
    """The provider's keys with budget left this month, oldest first."""

    return [
        home(row.account)
        for row in ApiKeyAccount.objects.filter(provider=provider).order_by("created_at")
        if spent(row) < row.monthly_budget_usd
    ]


def record_meters() -> int:
    """Write each key's share of its month spent as its account's reading."""

    now = timezone.now()
    month = _month(now)
    turns = datetime(month.year + month.month // 12, month.month % 12 + 1, 1, tzinfo=UTC)
    rows = list(ApiKeyAccount.objects.all())
    for row in rows:
        percent = min(100, int(spent(row) * 100 / row.monthly_budget_usd))
        PlanMeterReading.objects.create(
            provider=row.provider,
            account=row.account,
            week_percent=percent,
            resets_at=turns,
            plan_type=PLAN_LABEL,
        )
        PlanAccount.objects.update_or_create(
            provider=row.provider,
            account=row.account,
            defaults={"plan_label": f"{PLAN_LABEL} …{row.last4}"},
        )
    return len(rows)


def set_budget(provider: str, account: str, monthly_budget_usd: str) -> Decimal:
    try:
        budget = Decimal(str(monthly_budget_usd))
    except InvalidOperation as error:
        raise ValueError("The monthly budget is a number of dollars.") from error
    if budget <= 0:
        raise ValueError("The monthly budget is more than zero dollars.")
    ApiKeyAccount.objects.filter(provider=provider, account=account).update(
        monthly_budget_usd=budget
    )
    record_meters()
    return budget


def budgets() -> dict[tuple[str, str], tuple[Decimal, Decimal]]:
    """Each key's (spent this month, monthly budget), for the dashboard."""

    return {
        (row.provider, row.account): (spent(row), row.monthly_budget_usd)
        for row in ApiKeyAccount.objects.all()
    }
