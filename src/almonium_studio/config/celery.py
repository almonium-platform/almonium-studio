from __future__ import annotations

import logging
import os

from celery import Celery, Task
from celery.signals import celeryd_after_setup, worker_ready

from almonium_studio.ai.cli_calls import AllowanceUsedUp, NetworkDown

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "almonium_studio.config.settings")


class StudioTask(Task):
    """Every job here. A plan that refuses, or a provider that cannot be reached, is the
    plan's state and no fault of the job: the job has recorded it and is started again when
    the plan answers, and "AI plan used up" is the alert for it. Celery logs these as
    "raised expected" at INFO, without a traceback, so "Studio logging errors" is left for
    faults: on 25 December 2026 it fired on 220 jobs a used-up Codex week had refused.
    """

    throws = (AllowanceUsedUp, NetworkDown)

    acks_late = True

    def apply_async(self, args=None, kwargs=None, task_id=None, **options):
        """A dispatch that cannot reach the broker still has a way to the clock."""
        from celery.utils import uuid
        from django.db import connection
        from kombu.exceptions import OperationalError

        from almonium_studio.jobs import outbox

        sending = outbox.sending.get()
        if sending and sending[0] == self.name:
            # Consume once. A child sent eagerly must get its own ID.
            outbox.sending.set(None)
            return super().apply_async(args=args, kwargs=kwargs, task_id=sending[1], **options)
        task_id = task_id or uuid()
        if (
            connection.in_atomic_block
            and not self.app.conf.task_always_eager
            and not options.get("expires")
        ):
            return outbox.store(self, args or (), kwargs or {}, task_id, options)
        try:
            return super().apply_async(args=args, kwargs=kwargs, task_id=task_id, **options)
        except (OperationalError, ConnectionError, TimeoutError):
            # Expiring production ticks already have a durable schedule of their own.
            if options.get("expires") or self.app.conf.task_always_eager:
                raise
            return outbox.store(self, args or (), kwargs or {}, task_id, options, immediate=False)

    def __call__(self, *args, **kwargs):
        """Keep the worker request visible to run(). Plain calls stay synchronous."""
        if self.request.called_directly:
            return super().__call__(*args, **kwargs)
        from almonium_studio.jobs.delivery import execute

        return execute(self, args, kwargs)


app = Celery("almonium_studio", task_cls=StudioTask)
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
# The tasks live with what they do. Each keeps the name it had in catalog/tasks.py
# (``name=`` on its decorator): the routes in settings and the jobs waiting in a queue say it.
app.conf.imports = (
    "almonium_studio.alignment.sentence_alignment",
    "almonium_studio.alignment.tasks",
    "almonium_studio.dictionary.tasks",
    "almonium_studio.difficulty.tasks",
    "almonium_studio.extras.tasks",
    # no task: a worker told to finish says so to its jobs (jobs/handover.py)
    "almonium_studio.jobs.handover",
    # no task: the question every worker answers about its places (jobs/servers.py)
    "almonium_studio.jobs.servers",
    "almonium_studio.levels.tasks",
    "almonium_studio.productions.tasks",
    "almonium_studio.publishing.tasks",
    "almonium_studio.sources.tasks",
    "almonium_studio.spending.tasks",
    "almonium_studio.translations.tasks",
)


def prefer_this_worker(queues, priority: int) -> None:
    """Ask the broker to give this worker's queues their jobs before a worker without the
    number (RabbitMQ's ``x-priority`` on the consumer). Nothing changes with 0."""

    if not priority:
        return
    for queue in queues:
        queue.consumer_arguments = {**(queue.consumer_arguments or {}), "x-priority": priority}


@celeryd_after_setup.connect
def _take_jobs_first_where_asked(sender=None, instance=None, **_) -> None:
    """The reserve's workers are given a queue's jobs first (settings.QUEUE_CONSUMER_PRIORITY).

    Set on the queue objects the worker was started with, before it starts to consume. A queue
    a pause takes away and gives back is the same object, so it keeps the number.
    """

    try:
        from django.conf import settings

        prefer_this_worker(
            instance.app.amqp.queues.consume_from.values(), settings.QUEUE_CONSUMER_PRIORITY
        )
    except Exception:  # the worker must come up; without the number it shares evenly
        logging.getLogger(__name__).exception("Could not set the consumer priority.")


@worker_ready.connect
def _close_what_the_last_worker_left(sender=None, **_) -> None:
    """A plans worker that starts closes the jobs a stopped one left behind (jobs/janitor.py).

    Only a worker that takes from the plans queue sweeps: the jobs the sweep closes run
    there, and a container worker rebuilt after a code change knows nothing about them.
    """

    try:
        from django.conf import settings

        from almonium_studio.jobs.janitor import close_abandoned_runs

        taken = getattr(getattr(sender, "task_consumer", None), "queues", None) or []
        if not any(getattr(queue, "name", None) == settings.PLAN_QUEUE for queue in taken):
            return
        from almonium_studio.spending.plan_pause import stop_if_paused

        # the worker says which accounts it works on; a paused account keeps it standing still
        stop_if_paused(sender, getattr(sender, "hostname", "") or "")
        closed = close_abandoned_runs()
        if closed:
            logging.getLogger(__name__).warning("Closed %s abandoned job(s).", closed)
    except Exception:  # the worker must come up whatever the state of the ledger
        logging.getLogger(__name__).exception("Could not close abandoned jobs.")


@celeryd_after_setup.connect
def _prepare_live_workers(instance=None, **_):
    """Only the dedicated interactive pool keeps an empty session per prefork child."""
    from celery.signals import worker_process_init, worker_process_shutdown
    from django.conf import settings

    if set(instance.app.amqp.queues.consume_from) == {settings.LIVE_ASK_QUEUE}:
        from almonium_studio.ai import codex_stream, live

        worker_process_init.connect(live.prepare_live_session)
        worker_process_shutdown.connect(codex_stream.shutdown)
