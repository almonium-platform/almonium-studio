"""Calls a stopped worker took with it: noted while in flight, so the lost ones can be counted.

A call to a plan's CLI that is killed with its worker leaves nothing: the tokens it had sent
are charged to the plan, and the count of them comes back only with the answer. Its row in
the ledger stays "submitted" with no tokens and no cost, and is used again when the work is
asked again, so by the time anyone looks most of the lost calls show as succeeded. On
24 December 2026, after 101 releases in three days, 66 such rows were left and nobody could
say how many more there had been.

So every plan call is written down before its CLI starts (``in_flight``) and the note is
removed when the CLI returns, with an answer or an error. A note still there after the
longest a call can take belongs to a call that never returned: it is dated and kept
(``mark_cut_off``), and the spend guard counts those by day. What a lost call cost is not
known; what it sent is, and is priced as input at the model's rate, which is the least it
used. The ledger's own rows left "submitted" by a plan call are dated too
(``AIRun.cut_off_at``); their status is not changed, because the steps read it to decide
whether work is still being done.

The note is written outside the caller's work and never fails a call: a call that cannot be
noted is made all the same.
"""

from __future__ import annotations

import logging
import os
import socket
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Count, F, Sum
from django.db.models.functions import TruncDate
from django.utils import timezone

from almonium_studio.ai.seats import PLAN_PROVIDERS
from almonium_studio.catalog.models import AIRun, PlanCall

logger = logging.getLogger(__name__)

# A prompt's length in characters over this is about its tokens; the lost calls' own counts
# never came back, so the figure is an estimate and is called one wherever it is shown.
CHARS_A_TOKEN = 4
# The days the spend guard lists, newest first.
DAYS = 7
# Lost calls in the guard's window from which its line turns red. A killed worker or two a
# day loses a handful; more means releases are cutting workers off again.
CUT_OFF_ALARM_CALLS = 10


def longest_call() -> timedelta:
    """How long one plan call can take: its CLI's timeout, tried twice, with a margin."""

    from almonium_studio.catalog.janitor import abandoned_after

    return abandoned_after(timedelta(0))


@contextmanager
def in_flight(provider: str, body: dict) -> Iterator[None]:
    """Note a plan call for as long as it is being made."""

    noted = None
    try:
        size = len(str(body.get("instructions") or "")) + len(str(body.get("input") or ""))
        # its own short transaction: a failure here must not spoil one the caller has open
        with transaction.atomic():
            noted = PlanCall.objects.create(
                provider=provider,
                model=str(body.get("model") or "")[:100],
                input_chars=size,
                worker=f"{socket.gethostname()}:{os.getpid()}"[:120],
            ).pk
    except Exception as error:  # the call matters more than its note
        logger.warning("A plan call could not be noted as in flight: %s", error)
    try:
        yield
    finally:
        if noted is not None:
            try:
                PlanCall.objects.filter(pk=noted).delete()
            except Exception as error:
                logger.warning("A finished plan call's note could not be removed: %s", error)


def mark_cut_off(now=None) -> int:
    """Date the calls that never returned, and the ledger rows they left; how many calls."""

    from almonium_studio.catalog.janitor import abandoned_after

    now = now or timezone.now()
    calls = PlanCall.objects.filter(cut_off_at=None, started_at__lt=now - longest_call()).update(
        cut_off_at=now
    )
    # The ledger row is dated by when it was last touched, which is when its worker was last
    # alive on it. A row may cover several calls, a book's translation chapter by chapter, so
    # it waits as long as the janitor does before a job counts as left behind.
    AIRun.objects.filter(
        status=AIRun.Status.SUBMITTED,
        cut_off_at=None,
        model_configuration__provider__in=PLAN_PROVIDERS,
        updated_at__lt=now - abandoned_after(),
    ).update(cut_off_at=F("updated_at"))
    return calls


def _sent_usd(provider: str, model: str, chars: int) -> Decimal:
    """What the characters a lost call sent cost as input: the least the call used."""

    from almonium_studio.ai.pricing import call_cost

    try:
        return call_cost(
            provider,
            model,
            input_tokens=chars // CHARS_A_TOKEN,
            cached_input_tokens=0,
            output_tokens=0,
        )
    except KeyError:  # a model without a list price
        return Decimal("0")


def cut_off_report(since, *, days: int = DAYS) -> dict:
    """The calls lost with their workers: in the guard's window, and day by day."""

    lost = PlanCall.objects.exclude(cut_off_at=None)
    by_day: dict = {}
    first_day = timezone.localdate() - timedelta(days=days - 1)
    for row in (
        lost.annotate(day=TruncDate("started_at"))
        .filter(day__gte=first_day)
        .values("day", "provider", "model")
        .annotate(calls=Count("id"), chars=Sum("input_chars"))
    ):
        day = by_day.setdefault(row["day"], {"calls": 0, "tokens": 0, "usd": Decimal("0")})
        day["calls"] += row["calls"]
        day["tokens"] += row["chars"] // CHARS_A_TOKEN
        day["usd"] += _sent_usd(row["provider"], row["model"], row["chars"])

    calls, usd = 0, Decimal("0")
    for row in (
        lost.filter(started_at__gte=since)
        .values("provider", "model")
        .annotate(calls=Count("id"), chars=Sum("input_chars"))
    ):
        calls += row["calls"]
        usd += _sent_usd(row["provider"], row["model"], row["chars"])

    # what the ledger still shows as never finished: lost and not asked again since
    unfinished = list(
        AIRun.objects.filter(status=AIRun.Status.SUBMITTED, cut_off_at__gte=since)
        .values("prompt_template__name", "model_configuration__name")
        .annotate(calls=Count("id"))
        .order_by("-calls")
    )
    return {
        "cut_off_calls": calls,
        "cut_off_sent_usd": str(usd.quantize(Decimal("0.0001"))),
        "cut_off_alarm": calls >= CUT_OFF_ALARM_CALLS,
        "cut_off_days": [
            {
                "day": day.isoformat(),
                "calls": found["calls"],
                "sent_tokens": found["tokens"],
                "sent_usd": str(found["usd"].quantize(Decimal("0.0001"))),
            }
            for day, found in sorted(by_day.items(), reverse=True)
        ],
        "cut_off_unfinished": sum(row["calls"] for row in unfinished),
        "cut_off_work": [
            {
                "work": row["prompt_template__name"],
                "model": str(row["model_configuration__name"])[:60],
                "calls": row["calls"],
            }
            for row in unfinished[:10]
        ],
    }
