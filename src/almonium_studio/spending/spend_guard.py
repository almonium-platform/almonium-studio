"""Where money went twice: the ledger read for waste, so nobody has to watch sixty books.

The pipeline runs where network calls fail, plan sessions hit their limits and workers are
restarted, and the owner cannot follow dozens of books through it. Every paid unit is meant
to be bought once; this reads the AI run ledger and the catalogue for the ways that has
gone wrong before (24 October 2026: identical requests paid again, a book written twice,
a window re-asked on every tick, a paid write purged) and reports them as numbers.

An identical request is the same payload to the same model under the same input hash. The
judges deliberately read a disputed chapter three times with the same payload; those
readings carry different input hashes and are not counted. A call made again after an
earlier one had already succeeded is money paid twice; one made again after a failed
answer is the price of the model's failure, reported apart and never counted as waste.

The payloads are compared where they are kept. The database hashes each one and hands back
only the calls whose request was made more than once; no payload is loaded here. Until
24 December 2026 every call was loaded with its payload and held to the end, which took
13 GB for 376,000 calls on the owner's laptop every morning.

A call killed with its worker is in none of those numbers: it has no cost and no answer.
Those are counted from the notes kept of calls in flight (``jobs/cut_off.py``).
"""

from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from django.db.models import Count, F, Sum, TextField, Window
from django.db.models.functions import MD5, Cast, Coalesce
from django.utils import timezone

from almonium_studio.catalog.models import (
    AIRun,
    Edition,
    EditionTombstone,
    PipelineRun,
    SpendGuardReport,
    UncertainRetry,
)
from almonium_studio.jobs.cut_off import cut_off_report, mark_cut_off

WINDOW = timedelta(hours=24)
# a window asked more often than this with the same failure is asked on every tick
REASKED_AFTER = 2
# Answers paid for and then refused. A few cents a day is what a model's slips cost; from a
# dollar a day something is being refused in bulk, as whole translations were in November 2026.
REFUSED_ALARM_USD = Decimal("1")


def _asked_again():
    """The calls whose request was made more than once, oldest first, without their payloads.

    The ledger's database keeps a payload in one form whatever order its keys were written
    in, so equal payloads have equal text and one hash.
    """

    return (
        AIRun.objects.exclude(request_payload={})
        .annotate(payload_hash=MD5(Cast("request_payload", TextField())))
        .annotate(
            asked=Window(
                Count("id"),
                partition_by=[F("payload_hash"), F("model_configuration_id"), F("input_hash")],
            )
        )
        .filter(asked__gt=1)
        .order_by("created_at")
        .values_list(
            "payload_hash",
            "model_configuration_id",
            "input_hash",
            "status",
            "estimated_cost_usd",
            "created_at",
            "model_configuration__name",
            "pipeline_run__stage",
            "pipeline_run__processor_version",
            named=True,
        )
    )


def _refused(since) -> dict:
    """What the window paid for answers that were not used, by kind of work, largest first.

    A call that failed after the model answered was billed all the same: an answer a check
    refused, one that could not be read. The guard's other numbers do not see these, since a
    failed answer asked again is counted as the price of the failure and not as waste. A
    run's cost is the sum of its attempts, so a run refused again in the window is counted
    whole.
    """

    rows = list(
        AIRun.objects.filter(status=AIRun.Status.FAILED, estimated_cost_usd__gt=0)
        .annotate(ended=Coalesce("finished_at", "updated_at"))
        .filter(ended__gte=since)
        .values("prompt_template__name", "model_configuration__name")
        .annotate(calls=Count("id"), usd=Sum("estimated_cost_usd"))
        .order_by("-usd")
    )
    usd = sum((row["usd"] for row in rows), Decimal("0"))
    return {
        "refused_calls": sum(row["calls"] for row in rows),
        "refused_usd": str(usd.quantize(Decimal("0.0001"))),
        "refused_alarm": usd >= REFUSED_ALARM_USD,
        "refused": [
            {
                "work": row["prompt_template__name"],
                "model": str(row["model_configuration__name"])[:60],
                "calls": row["calls"],
                "usd": str(row["usd"].quantize(Decimal("0.0001"))),
            }
            for row in rows[:10]
        ],
    }


def guard_report(*, window: timedelta = WINDOW) -> dict:
    """The numbers, and what is behind them, without any book text."""

    since = timezone.now() - window
    # the calls that never returned are dated first, so the day's count is the day's
    mark_cut_off()
    checked = AIRun.objects.exclude(request_payload={}).count()
    groups: dict[tuple, list] = defaultdict(list)
    for row in _asked_again().iterator(chunk_size=2000):
        groups[(row.payload_hash, row.model_configuration_id, row.input_hash)].append(row)

    duplicates = []
    new_calls, new_usd, total_calls, total_usd = 0, Decimal("0"), 0, Decimal("0")
    retry_calls, retry_usd = 0, Decimal("0")
    reasked = []
    for rows in groups.values():
        if len(rows) < 2:
            continue
        # everything asked again once an answer had succeeded was paid twice; what was asked
        # again before any success is a retry after the model's own failure
        answered = next((i for i, r in enumerate(rows) if r.status == AIRun.Status.SUCCEEDED), None)
        extras = rows[answered + 1 :] if answered is not None else []
        retries = rows[1 : answered + 1] if answered is not None else rows[1:]
        recent_retries = [r for r in retries if r.created_at >= since]
        retry_calls += len(recent_retries)
        retry_usd += sum(
            ((r.estimated_cost_usd or Decimal("0")) for r in recent_retries), Decimal("0")
        )
        cost = sum(((r.estimated_cost_usd or Decimal("0")) for r in extras), Decimal("0"))
        recent = [r for r in extras if r.created_at >= since]
        total_calls += len(extras)
        total_usd += cost
        new_calls += len(recent)
        new_usd += sum(((r.estimated_cost_usd or Decimal("0")) for r in recent), Decimal("0"))
        if not extras and len(rows) <= REASKED_AFTER:
            continue
        first = rows[0]
        entry = {
            "model": str(first.model_configuration__name)[:60],
            "stage": first.pipeline_run__stage or "",
            "version": first.pipeline_run__processor_version or "",
            "calls": len(rows),
            "extra_usd": str(cost.quantize(Decimal("0.0001"))),
            "statuses": sorted({r.status for r in rows}),
            "last_at": rows[-1].created_at.isoformat(),
        }
        duplicates.append(entry)
        # a window being asked now: one that failed for good weeks ago is no alarm, and counted
        # for ever (158 on the laptop by 24 December 2026) it kept the line red whatever happened
        if (
            len(rows) > REASKED_AFTER
            and all(r.status == AIRun.Status.FAILED for r in rows)
            and rows[-1].created_at >= since
        ):
            reasked.append(entry)
    duplicates.sort(key=lambda e: Decimal(e["extra_usd"]), reverse=True)

    from almonium_studio.levels.adaptation_quality import adaptation_target

    by_level: dict[tuple, list] = defaultdict(list)
    for edition in Edition.objects.filter(edition_type=Edition.EditionType.ADAPTATION).exclude(
        literary_register=Edition.LiteraryRegister.LIGHTLY_MODERNISED
    ):
        # a first chapter and the whole book at its level are not twins
        kind = (edition.source_edition_id, adaptation_target(edition), bool(edition.sample))
        by_level[kind].append(edition.slug)
    twins = [sorted(slugs) for slugs in by_level.values() if len(slugs) > 1]

    purged = []
    purged_usd = Decimal("0")
    for stone in EditionTombstone.objects.filter(created_at__gte=since).order_by("created_at"):
        cost = sum(
            (r.estimated_cost_usd or Decimal("0")) for r in AIRun.objects.filter(tombstone=stone)
        )
        if cost > 0:
            purged.append(
                {
                    "slug": stone.edition_slug,
                    "reason": stone.reason,
                    "usd": str(cost.quantize(Decimal("0.0001"))),
                }
            )
            purged_usd += cost

    return {
        "window_hours": int(window.total_seconds() // 3600),
        "checked_runs": checked,
        "uncertain_retries": UncertainRetry.objects.filter(retried_at__gte=since).count(),
        "new_duplicate_calls": new_calls,
        "new_duplicate_usd": str(new_usd.quantize(Decimal("0.0001"))),
        "total_duplicate_calls": total_calls,
        "total_duplicate_usd": str(total_usd.quantize(Decimal("0.0001"))),
        "retry_calls": retry_calls,
        "retry_usd": str(retry_usd.quantize(Decimal("0.0001"))),
        "duplicates": duplicates[:20],
        "reasked_windows": len(reasked),
        "reasked": reasked[:20],
        "twins": twins,
        "purged": purged,
        "purged_usd": str(purged_usd.quantize(Decimal("0.0001"))),
        **_refused(since),
        **cut_off_report(since),
        "modal_embeddings": _modal_embeddings(since),
    }


def _modal_embeddings(since) -> dict:
    """GPU time offline alignment bought on Modal, from the runs' own records.

    A pair's vectors are kept once its artifact is written, so a run that finishes pays for
    each text once. A run that fails has paid for the window it prefetched and had not yet
    written; its retry buys that window again, which is reported apart, as the price of the
    failure.
    """

    usd, failed_usd, seconds, runs = Decimal("0"), Decimal("0"), 0.0, 0
    for status, embedding in PipelineRun.objects.filter(
        stage=PipelineRun.Stage.ALIGN,
        updated_at__gte=since,
        summary__embedding__modal_calls__gt=0,
    ).values_list("status", "summary__embedding"):
        runs += 1
        cost = Decimal(embedding.get("usd") or "0")
        usd += cost
        seconds += float(embedding.get("gpu_seconds") or 0)
        if status in (PipelineRun.Status.FAILED, PipelineRun.Status.CANCELLED):
            failed_usd += cost
    return {
        "runs": runs,
        "gpu_seconds": round(seconds, 1),
        "usd": str(usd.quantize(Decimal("0.0001"))),
        "failed_usd": str(failed_usd.quantize(Decimal("0.0001"))),
    }


def record_report(report: dict | None = None) -> SpendGuardReport:
    report = report or guard_report()
    return SpendGuardReport.objects.create(
        window_hours=report["window_hours"],
        checked_runs=report["checked_runs"],
        new_duplicate_calls=report["new_duplicate_calls"],
        new_duplicate_usd=Decimal(report["new_duplicate_usd"]),
        total_duplicate_calls=report["total_duplicate_calls"],
        total_duplicate_usd=Decimal(report["total_duplicate_usd"]),
        twin_editions=len(report["twins"]),
        reasked_windows=report["reasked_windows"],
        purged_usd=Decimal(report["purged_usd"]),
        report=report,
    )


def record_if_due(*, every: timedelta = WINDOW) -> SpendGuardReport | None:
    """The day's report, where no timer of its own makes one.

    Production has no host timer for the guard: its planner passes here every quarter of an
    hour (``factory_tick``), and the ledger is read again once the newest report is a day old.
    """

    latest = latest_report()
    if latest is not None and latest.created_at > timezone.now() - every:
        return None
    return record_report()


def latest_report() -> SpendGuardReport | None:
    return SpendGuardReport.objects.order_by("-created_at").first()


def summary_line(report: SpendGuardReport) -> str:
    """One line for the dashboard: what was paid twice in the window, and what stands."""

    def many(count: int, noun: str) -> str:
        return f"{count} {noun}{'' if count == 1 else 's'}"

    parts = [
        f"{many(report.new_duplicate_calls, 'call')} paid twice (${report.new_duplicate_usd:.2f})"
        f" in {report.window_hours} h",
        many(report.twin_editions, "twin edition"),
        f"{many(report.reasked_windows, 'window')} re-asked",
    ]
    if uncertain := report.report.get("uncertain_retries"):
        parts.append(f"{many(uncertain, 'call')} retried with the earlier charge unknown")
    retries = report.report.get("retry_calls", 0)
    if retries:
        parts.append(f"{retries} retr{'y' if retries == 1 else 'ies'} after a failed answer")
    if report.purged_usd > 0:
        parts.append(f"${report.purged_usd:.2f} of paid text purged")
    refused = Decimal(report.report.get("refused_usd") or "0")
    if refused > 0:
        parts.append(f"${refused:.2f} paid for answers that were refused")
    lost = report.report.get("cut_off_calls", 0)
    if lost:
        sent = Decimal(report.report.get("cut_off_sent_usd") or "0")
        parts.append(
            f"{many(lost, 'call')} cut off with their worker (at least ${sent:.2f} already sent)"
        )
    modal = report.report.get("modal_embeddings") or {}
    if modal.get("runs"):
        part = f"Modal GPU ${Decimal(modal['usd']):.2f} over {many(modal['runs'], 'alignment run')}"
        if Decimal(modal["failed_usd"]) > 0:
            part += f", ${Decimal(modal['failed_usd']):.2f} in failed runs"
        parts.append(part)
    return " · ".join(parts)
