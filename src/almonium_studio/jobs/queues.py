"""What waits, for the dashboard.

The owner learned on 25 December 2026 that 149 books were waiting for a summary, from a
count made by hand: nothing in the studio showed it. Three things can wait, and each is shown
(``queues``):

- **A queue the workers take jobs from** (``plans``, ``asks``, ...): the jobs sent and not yet
  taken. The clock reads their number from the queue itself several times a minute
  (``look_at_queues``), so no page waits for the queue to answer.
- **A step of a book**: runs queued and running, by step, read from the runs as the page is
  made. A run marked running that nothing has touched for an hour is counted apart: its
  worker is gone or it is stuck.
- **Work that takes its own turn**, started a few at a time by a pass of its own, so that
  what waits is in no queue at all: the book summaries. Such a pass writes down what it left
  waiting and how many it runs at once (``record_backlog``).

One row each in ``QueueSeen``. It is not promoted.
"""

from __future__ import annotations

from datetime import timedelta

from almonium_studio.jobs.servers import KINDS, OLD_AFTER

# A run marked running that no job has touched for this long is shown as silent.
SILENT_AFTER = timedelta(hours=1)
QUEUE = "queue:"


def look_at_queues() -> int:
    """Read how many jobs wait in each queue and write it down; how many queues answered."""

    from django.utils import timezone

    from almonium_studio.catalog.models import QueueSeen
    from almonium_studio.config.celery import app

    read = 0
    with app.connection_for_read() as connection:
        channel = connection.default_channel
        for name in KINDS:
            try:
                declared = channel.queue_declare(queue=name, passive=True)
            except Exception:
                # a queue nobody has made yet closes the channel it was asked on
                channel = connection.channel()
                continue
            QueueSeen.objects.update_or_create(
                name=QUEUE + name,
                defaults={
                    "waiting": declared.message_count,
                    "under_way": 0,
                    "at_once": None,
                    "seen_at": timezone.now(),
                },
            )
            read += 1
    return read


def record_backlog(name: str, *, waiting: int, under_way: int, at_once: int) -> None:
    """Write down what a pass that starts its own work left waiting."""

    from django.utils import timezone

    from almonium_studio.catalog.models import QueueSeen

    QueueSeen.objects.update_or_create(
        name=name,
        defaults={
            "waiting": waiting,
            "under_way": under_way,
            "at_once": at_once,
            "seen_at": timezone.now(),
        },
    )


def queues(now=None) -> dict:
    """Everything that waits, as last seen: the queues, the books' steps and the backlogs."""

    from django.db.models import Count, Q
    from django.utils import timezone

    from almonium_studio.catalog.models import PipelineRun, QueueSeen

    now = now or timezone.now()
    seen = {row.name: row for row in QueueSeen.objects.all()}
    sent = [
        {
            "name": label,
            "waiting": row.waiting,
            "seen_at": row.seen_at,
            "old": now - row.seen_at > OLD_AFTER,
        }
        for name, label in KINDS.items()
        if (row := seen.get(QUEUE + name))
    ]
    backlogs = [
        {
            "name": name,
            "waiting": row.waiting,
            "under_way": row.under_way,
            "at_once": row.at_once,
            "seen_at": row.seen_at,
        }
        for name, row in sorted(seen.items())
        if not name.startswith(QUEUE)
    ]
    status = PipelineRun.Status
    lately = Q(updated_at__gt=now - SILENT_AFTER)
    labels = dict(PipelineRun.Stage.choices)
    steps = [
        {"name": labels.get(row["stage"], row["stage"]), **row}
        for row in PipelineRun.objects.filter(status__in=[status.QUEUED, status.RUNNING])
        .values("stage")
        .annotate(
            queued=Count("id", filter=Q(status=status.QUEUED)),
            running=Count("id", filter=Q(status=status.RUNNING) & lately),
            silent=Count("id", filter=Q(status=status.RUNNING) & ~lately),
        )
        .order_by("stage")
    ]
    return {
        "sent": sent,
        "steps": steps,
        "backlogs": backlogs,
        **_health(now),
        "waiting": sum(row["waiting"] for row in sent)
        + sum(row["queued"] for row in steps)
        + sum(row["waiting"] for row in backlogs),
    }


def _health(now):
    """Count receipts separately. Group by routing data only, never by a job's input."""
    from django.db.models import Count, Min, Q

    from almonium_studio.catalog.models import JobDispatch, ServiceOutage, WaitingJob

    receipts = WaitingJob.objects.filter(reason="active").aggregate(
        active=Count("pk", filter=Q(due_at__gt=now)),
        expired=Count("pk", filter=Q(due_at__lte=now)),
    )
    reasons = {
        "network": ("Retrying", "Connection failed"),
        "retry": ("Retrying", "Waiting for a result"),
        "busy": ("Retrying", "Work in progress"),
        "circuit": ("Blocked", "Service paused"),
        "paid_call": ("Blocked", "Request in progress"),
        "allowance": ("Blocked", "Allowance used up"),
        "plan": ("Blocked", "Plan paused"),
        "handover": ("Scheduled", "Worker handover"),
    }
    totals = {
        "Active": receipts["active"],
        "Scheduled": 0,
        "Retrying": 0,
        "Blocked": 0,
        "Unsent": JobDispatch.objects.count(),
        "Expired": receipts["expired"],
    }
    groups = (
        WaitingJob.objects.exclude(reason="active")
        .values("reason", "plan", "service", "task")
        .annotate(count=Count("pk"), next_at=Min("due_at"))
        .order_by("next_at", "task")
    )
    waits = []
    later = 0
    for row in groups:
        category, label = reasons.get(
            "plan" if row["plan"] else row["reason"], ("Scheduled", "Scheduled")
        )
        totals[category] += row["count"]
        later += row["count"]
        if len(waits) < 8:
            waits.append(
                dict(
                    name=row["task"].split(".")[-1].replace("_", " ").capitalize(),
                    why=label,
                    dependency=row["plan"] or row["service"],
                    count=row["count"],
                    next_at=row["next_at"],
                    due=row["next_at"] <= now,
                )
            )
    outages = ServiceOutage.objects.filter(retry_at__isnull=False).order_by("retry_at")
    return dict(
        later=later,
        health=totals,
        waits=waits,
        outages=[
            dict(
                service=row.service,
                failures=row.failures,
                checking=bool(row.probe and row.retry_at > now),
                retry_at=row.retry_at,
                ready=row.retry_at <= now,
            )
            for row in outages
        ],
    )
