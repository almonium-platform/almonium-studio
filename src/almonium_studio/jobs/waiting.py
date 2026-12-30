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


def later(
    name: str,
    args: list,
    *,
    seconds: int,
    tries: int = 0,
    plan: str = "",
    reason: str = "scheduled",
) -> WaitingJob:
    """Have the task of this name sent with ``args`` in ``seconds``; one wait for a job.

    With ``plan`` it is sent after that only once the plan is open.
    """

    arguments = json.loads(json.dumps(list(args)))
    key = hashlib.sha256(json.dumps(arguments, sort_keys=True).encode()).hexdigest()
    wait, _ = WaitingJob.objects.update_or_create(
        task=name,
        key=key,
        defaults={
            "arguments": arguments,
            "due_at": timezone.now() + timedelta(seconds=seconds),
            "tries": tries,
            "plan": plan,
            "reason": "plan" if plan else reason,
        },
    )
    return wait


def once(name: str, args: list, *, seconds: int) -> None:
    """Have the task of this name sent once with ``args``, ``seconds`` after the first asking.

    What asks again before then is covered by that one sending. The row goes when the job is
    sent, so what asks after that has another. For a job that reads the whole book each time
    and is asked for by every small change to it.
    """

    arguments = json.loads(json.dumps(list(args)))
    key = hashlib.sha256(json.dumps(arguments, sort_keys=True).encode()).hexdigest()
    WaitingJob.objects.get_or_create(
        task=name,
        key=key,
        defaults={
            "arguments": arguments,
            "due_at": timezone.now() + timedelta(seconds=seconds),
        },
    )


# How long a job refused by a plan rests before it is sent to one that is open again.
PLAN_REST = 60


def pause(task, args, *, seconds, tries=None, plan="", reason="scheduled"):
    """Keep the current delivery and chain together. Direct calls leave a normal wait."""
    from almonium_studio.jobs.delivery import Pause, current

    if tries is None:
        tries = task.request.retries or 0
    if current.get() is not None:
        raise Pause(seconds, tries, plan, reason=reason)
    later(task.name, args, seconds=seconds, tries=tries, plan=plan, reason=reason)


def hold(task, args: list, *, plan: str, seconds: int) -> None:
    """Neither a closed plan nor a spending hold uses up the job's tries."""
    from almonium_studio.spending import plan_health

    if plan and not any(plan_health.is_open(p) for p in plan.split("|")):
        pause(task, args, seconds=PLAN_REST, plan=plan)
    else:
        pause(task, args, seconds=seconds, reason="allowance")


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
    pause(task, args, seconds=seconds, tries=tries, reason="retry")


def send_due() -> int:
    """Send every job whose wait is over; how many were sent.

    One that waits for a plan stays while the plan is closed, but for one job in a while that
    is sent to see whether it answers (``plan_health.take_trial``).

    A wait is sent and removed in one transaction, so two senders (the clock, and the
    quarter-hour pass when the clock is down) do not send it twice. If the queue is away
    the rows stay and the next round sends them.
    """

    from almonium_studio.jobs import outbox
    from almonium_studio.spending import plan_health

    with transaction.atomic():
        ready = WaitingJob.objects.select_for_update(skip_locked=True, no_key=True).filter(
            due_at__lte=timezone.now()
        )
        closed = _closed_plans()
        due = list(ready.exclude(plan__in=closed).order_by("due_at")[:ROUND])
        for plan in closed:
            first = ready.filter(plan=plan).order_by("due_at").first()
            if first is not None and any(plan_health.take_trial(p) for p in plan.split("|")):
                due.append(first)
        _send(due)
    return len(due) + outbox.relay(ROUND)


@transaction.atomic
def send_if_due(name, args):
    """Let a reader's poll send just its due wait, using the clock's lock and delivery.

    Never wake a job held for a plan, a future retry or a worker's active receipt.
    """
    due = list(
        WaitingJob.objects.select_for_update(skip_locked=True, no_key=True).filter(
            task=name, arguments=args, plan="", due_at__lte=timezone.now()
        )
    )
    _send(due)


def _send(due):
    from celery import current_app

    for wait in due:
        current_app.send_task(wait.task, args=wait.arguments, retries=wait.tries, **wait.options)
    if due:
        WaitingJob.objects.filter(pk__in=[wait.pk for wait in due]).delete()


def _closed_plans() -> list[str]:
    """The plans some job waits for that do not answer now."""

    from almonium_studio.spending import plan_health

    waited_for = WaitingJob.objects.exclude(plan="").order_by().values_list("plan", flat=True)
    # Independent readers can be missing on several plans. One coming
    # back is enough to finish its share, then the job parks on the rest.
    return [
        plan
        for plan in waited_for.distinct()
        if not any(plan_health.is_open(p) for p in plan.split("|"))
    ]


def overdue(after: timedelta = OVERDUE) -> list[WaitingJob]:
    """The waits that were due ``after`` ago and are still here, but for a closed plan's."""

    return list(
        WaitingJob.objects.filter(due_at__lt=timezone.now() - after)
        .exclude(plan__in=_closed_plans())
        .order_by("due_at")
    )
