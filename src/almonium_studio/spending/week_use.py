"""Where each plan account's week went: the Studio's jobs and the owner's chats.

A plan's meter says how much of a week is used and not on what. The ledger says what every
call of the Studio's was for and which account answered; ``ChatUse`` says what the owner's
own sessions used. This module puts the two under each account's meter weeks, both at the
provider's list price, so that a week reads "entry writing 32%, chats 52%".

A week here is the meter's own: it starts where the readings show the meter starting again
(its reset time moved by more than a day, or the percent fell), because plans are reset at
irregular times and sometimes early. Calls and chats are counted by the hour, so a week's
edge is exact to the hour.

The dollars a meter point bought are shown for each week and nothing is guessed from them:
plans changed price during December 2026 and only today's price is kept
(``ai/pricing.py``). A week that bought far fewer dollars a point than the account's other
weeks holds use that is in neither the ledger nor the chats.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal

from django.db.models import Count, Sum
from django.db.models.functions import TruncHour
from django.utils import timezone

from almonium_studio.ai.pricing import KEY_ACCOUNT_PREFIX, PLAN_SHARE_OF_LIST
from almonium_studio.catalog.models import AIRun, ChatUse, PlanMeterReading
from almonium_studio.spending import chat_use
from almonium_studio.spending.plan_meters import PROVIDER_LABELS
from almonium_studio.spending.spend import purpose_label

# how far back the readings, the ledger and the chats are read, and how many weeks of an
# account the page shows
SPAN_DAYS = 35
WEEKS_SHOWN = 4
# A fall of the meter by more than this is a new week; a reading may wobble by a point.
FALL = 15
RESET_MOVED = timedelta(days=1)
# under this many points the dollars a point say nothing: the meter moves in whole points
POINTS_FOR_A_RATE = 5
ZERO = Decimal(0)

# The owner's machine holds the same sign-ins under other directory names than the server
# (``ai/pricing.py``, ``ACCOUNT_PLAN_MONTH_USD``). Its question worker and its chats name
# the account by its directory there; the meter is read on the server.
ON_THE_SERVER = {
    ("claude-code", ".claude"): "claude-family",
    ("claude-code", ".claude-2"): "claude-almo",
    ("codex", ".codex"): "codex-family",
    ("codex", ".codex-2"): "codex-home",
}


def server_name(provider: str, account: str) -> str:
    return ON_THE_SERVER.get((provider, account), account)


@dataclass
class Line:
    """One job's calls, or one model's chats, in a week."""

    label: str
    model: str
    calls: int = 0
    usd: Decimal | None = ZERO
    chat: bool = False
    share: int | None = None

    @property
    def calls_label(self) -> str:
        return f"{self.calls:,}"


@dataclass
class Week:
    provider: str
    account: str
    start: datetime
    end: datetime | None  # none while the week is still running
    percent: int
    fable_percent: int | None = None
    whole: bool = True
    lines: list[Line] = field(default_factory=list)

    @property
    def jobs_usd(self) -> Decimal:
        return sum((line.usd for line in self.lines if not line.chat), ZERO)

    @property
    def chats_usd(self) -> Decimal:
        return sum((line.usd or ZERO for line in self.lines if line.chat), ZERO)

    @property
    def usd(self) -> Decimal:
        return self.jobs_usd + self.chats_usd

    @property
    def jobs_share(self) -> int | None:
        return round(self.jobs_usd * 100 / self.usd) if self.usd else None

    @property
    def chats_share(self) -> int | None:
        return 100 - self.jobs_share if self.usd else None

    @property
    def usd_a_point(self) -> Decimal | None:
        if self.percent < POINTS_FOR_A_RATE or not self.usd:
            return None
        return self.usd / self.percent

    @property
    def unpriced(self) -> bool:
        return any(line.usd is None for line in self.lines)


def _hour(moment: datetime) -> datetime:
    return moment.replace(minute=0, second=0, microsecond=0)


def meter_weeks(readings) -> list[Week]:
    """One account's weeks from its readings, oldest first.

    ``readings`` are (taken at, week percent, Fable's percent, reset time), oldest first. A
    week whose start the readings do not show (the first, already under way) is left out.
    """

    weeks: list[Week] = []
    last_percent = None
    last_reset = None
    for taken, percent, fable, reset in readings:
        first = last_percent is None
        if (
            first
            or percent + FALL < last_percent
            or (reset and last_reset and abs(reset - last_reset) > RESET_MOVED)
        ):
            if weeks:
                weeks[-1].end = _hour(taken)
            # under way when the readings begin: where it started, and what it used, is unknown
            under_way = first and percent >= POINTS_FOR_A_RATE
            weeks.append(Week("", "", _hour(taken), None, percent, fable, whole=not under_way))
        week = weeks[-1]
        week.percent = max(week.percent, percent)
        if fable is not None:
            week.fable_percent = max(week.fable_percent or 0, fable)
        last_percent = percent
        if reset:
            last_reset = reset
    return [week for week in weeks if week.whole]


def _weeks(since: datetime) -> dict[tuple[str, str], list[Week]]:
    readings: dict[tuple[str, str], list] = {}
    rows = (
        PlanMeterReading.objects.filter(created_at__gte=since)
        .order_by("created_at")
        .values_list(
            "provider", "account", "created_at", "week_percent", "fable_week_percent", "resets_at"
        )
    )
    for provider, account, *reading in rows.iterator():
        if account.startswith(KEY_ACCOUNT_PREFIX):
            continue  # an API key's month, not a plan's week
        readings.setdefault((provider, account), []).append(reading)
    found = {}
    for (provider, account), its in readings.items():
        weeks = meter_weeks(its)
        for week in weeks:
            week.provider, week.account = provider, account
        if weeks:
            found[provider, account] = weeks
    return found


def _week_of(weeks: list[Week], hour: datetime) -> Week | None:
    for week in reversed(weeks):
        if week.start <= hour and (week.end is None or hour < week.end):
            return week
    return None


def _add(lines: dict, key: tuple, line: Line, calls: int, usd: Decimal | None) -> None:
    kept = lines.setdefault(key, line)
    kept.calls += calls
    if usd is None or kept.usd is None:
        kept.usd = None
    else:
        kept.usd += usd


def report(now: datetime | None = None) -> list[dict]:
    """Each plan account with its last weeks, newest first, and what each week went on."""

    now = now or timezone.now()
    since = now - timedelta(days=SPAN_DAYS)
    weeks = _weeks(since)
    lines: dict[int, dict[tuple, Line]] = {}

    runs = (
        AIRun.objects.filter(created_at__gte=since, imported_answer=False)
        .exclude(plan_account="")
        .annotate(hour=TruncHour("created_at"))
        .values(
            "hour",
            "plan_account",
            "model_configuration__provider",
            "model_configuration__purpose",
            "model_configuration__model",
        )
        .annotate(calls=Count("id"), usd=Sum("estimated_cost_usd"))
    )
    for row in runs.iterator():
        provider = row["model_configuration__provider"]
        account = server_name(provider, row["plan_account"])
        week = _week_of(weeks.get((provider, account), []), row["hour"])
        share = PLAN_SHARE_OF_LIST.get(provider)
        if week is None or not share:
            continue
        purpose, model = row["model_configuration__purpose"], row["model_configuration__model"]
        _add(
            lines.setdefault(id(week), {}),
            ("job", purpose, model),
            Line(purpose_label(purpose), model),
            row["calls"],
            # a plan call is stored at the plan's share of its list price
            (row["usd"] or ZERO) / share,
        )

    chats = (
        ChatUse.objects.filter(hour__gte=since)
        .values("hour", "provider", "account", "model", "machine")
        .annotate(
            calls=Sum("replies"),
            **{name: Sum(name) for name in chat_use.TOKEN_FIELDS},
        )
    )
    for row in chats.iterator():
        account = server_name(row["provider"], row["account"])
        week = _week_of(weeks.get((row["provider"], account), []), row["hour"])
        if week is None:
            continue
        _add(
            lines.setdefault(id(week), {}),
            ("chat", row["machine"], row["model"]),
            Line(f"Chats on {row['machine']}", row["model"], chat=True),
            row["calls"] or 0,
            chat_use.list_usd(
                row["model"], **{name: row[name] or 0 for name in chat_use.TOKEN_FIELDS}
            ),
        )

    accounts = []
    for (provider, account), its in sorted(weeks.items()):
        shown = []
        for week in reversed(its):
            week.lines = sorted(
                lines.get(id(week), {}).values(),
                key=lambda line: (line.usd is None, -(line.usd or ZERO)),
            )
            if not week.percent and not week.lines:
                continue  # a week nothing drew on
            for line in week.lines:
                if line.usd is not None and week.usd:
                    line.share = round(line.usd * 100 / week.usd)
            shown.append(week)
        if shown:
            accounts.append(
                {
                    "provider": PROVIDER_LABELS.get(provider, provider),
                    "account": account,
                    "weeks": shown[:WEEKS_SHOWN],
                }
            )
    return accounts
