"""Save a task with the state that requested it. The clock is the backup sender."""

from __future__ import annotations

from contextvars import ContextVar
from datetime import timedelta

from celery.utils import uuid
from django.db import transaction
from django.utils import timezone
from kombu.exceptions import OperationalError as BrokerAway

from almonium_studio.catalog.models import JobDispatch

# The fast path uses the task's regular delay/apply_async interface. Both senders
# must publish the same ID even if RabbitMQ accepted a send whose reply was lost.
sending = ContextVar("outbox_dispatch", default=None)


def enqueue(task, *args, queue=None, **kwargs):
    options = {"queue": queue} if queue else {}
    return store(task, args, kwargs, uuid(), options)


def store(task, args, kwargs, task_id, options, *, immediate=True):
    row, created = JobDispatch.objects.get_or_create(
        task_id=task_id,
        defaults={
            "arguments": list(args),
            "options": dict(options, task_id=task_id, kwargs=kwargs),
            "task": task.name,
        },
    )
    if created and immediate:
        transaction.on_commit(lambda: _publish(row.pk, task))
    return task.AsyncResult(task_id)


@transaction.atomic
def _publish(pk, task):
    row = JobDispatch.objects.select_for_update(no_key=True, skip_locked=True).filter(pk=pk).first()
    if row is None:
        return  # the clock has this one
    options = dict(row.options)
    task_id = options.pop("task_id")
    kwargs = options.pop("kwargs")
    token = sending.set((task.name, task_id))
    try:
        if options:
            task.apply_async(args=row.arguments, kwargs=kwargs, **options)
        else:
            task.delay(*row.arguments, **kwargs)
    except (BrokerAway, ConnectionError, TimeoutError):
        return  # the clock will try again
    finally:
        sending.reset(token)
    row.delete()


def relay(limit):
    """Recover a missed commit callback. Give the fast path one clock round."""
    from celery import current_app

    pending = JobDispatch.objects.filter(created_at__lte=timezone.now() - timedelta(seconds=30))
    ids = list(pending.order_by("created_at").values_list("pk", flat=True)[:limit])
    sent = 0
    for pk in ids:
        # A later failure must not roll back all the earlier sends.
        with transaction.atomic():
            row = pending.select_for_update(no_key=True, skip_locked=True).filter(pk=pk).first()
            if row:
                current_app.send_task(row.task, args=row.arguments, **row.options)
                row.delete()
                sent += 1
    return sent
