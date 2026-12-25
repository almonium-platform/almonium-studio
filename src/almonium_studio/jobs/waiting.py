"""A job that waits is a row in the database, and the clock sends it when it is due.

A job on the plans queue that has nothing to do yet must not ask Celery for a delayed retry
(``self.retry(countdown=...)``, ``apply_async(countdown=...)``). Celery keeps a delayed
message in the worker that received it until its time. A plans worker told to stop at a
release finishes the jobs it has, for up to six hours, and for all that time it neither runs
the delayed messages it holds nor gives them back: the job is not lost, it starts hours late.
Until 25 December 2026 five jobs waited that way, and the productions' ticks before them
(``productions/clock.py``).

``run_again`` writes the wait down (``WaitingJob``) and the job ends; the clock
(``manage.py production_clock``) sends what is due every thirty seconds. ``tests/
test_waiting_jobs.py`` refuses a delayed retry in any job that can be sent to the plans queue.
"""

from __future__ import annotations

import hashlib
import json
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from almonium_studio.catalog.models import WaitingJob

# How many waits one round sends; the rest go with the next, thirty seconds later.
ROUND = 500
# A wait still unsent this long after it was due means nothing is sending them.
OVERDUE = timedelta(minutes=10)


def later(name: str, args: list, *, seconds: int, tries: int = 0) -> WaitingJob:
    """Have the task of this name sent with ``args`` in ``seconds``; one wait for a job."""

    arguments = json.loads(json.dumps(list(args)))
    key = hashlib.sha256(json.dumps(arguments, sort_keys=True).encode()).hexdigest()
    wait, _ = WaitingJob.objects.update_or_create(
        task=name,
        key=key,
        defaults={
            "arguments": arguments,
            "due_at": timezone.now() + timedelta(seconds=seconds),
            "tries": tries,
        },
    )
    return wait


def run_again(task, args: list, *, seconds: int, cause: Exception | None = None) -> None:
    """Called by a job that has nothing to do yet: run me again in ``seconds``.

    The job returns after it. It counts against the task's ``max_retries`` as a retry did:
    past them the ``cause`` is raised, or Celery's own error where there is none.
    """

    tries = (task.request.retries or 0) + 1
    if task.max_retries is not None and tries > task.max_retries:
        if cause is not None:
            raise cause
        raise task.MaxRetriesExceededError(
            f"{task.name}{tuple(args)} waited {task.max_retries} times and is not run again."
        )
    later(task.name, args, seconds=seconds, tries=tries)


def send_due() -> int:
    """Send every job whose wait is over; how many were sent.

    A wait is sent and removed in one transaction, so two senders (the clock, and the
    quarter-hour pass when the clock is down) do not send it twice. If the queue is away
    the rows stay and the next round sends them.
    """

    from celery import current_app

    with transaction.atomic():
        due = list(
            WaitingJob.objects.select_for_update(skip_locked=True)
            .filter(due_at__lte=timezone.now())
            .order_by("due_at")[:ROUND]
        )
        for wait in due:
            current_app.send_task(wait.task, args=wait.arguments, retries=wait.tries)
        WaitingJob.objects.filter(pk__in=[wait.pk for wait in due]).delete()
    return len(due)


def overdue(after: timedelta = OVERDUE) -> list[WaitingJob]:
    """The waits that were due ``after`` ago and are still here."""

    return list(WaitingJob.objects.filter(due_at__lt=timezone.now() - after).order_by("due_at"))
