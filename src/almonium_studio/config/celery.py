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

    def __call__(self, *args, **kwargs):
        """Run the job; one PostgreSQL aborted to end a deadlock is run again.

        Two transactions that each wait for a row the other holds never end, so PostgreSQL
        aborts one of them. Nothing was wrong with the job: what it did in that transaction
        is undone, and a few seconds later the other has finished. Until 26 December 2026
        the job failed instead, and 31 did in three days. It is sent again after
        ``DEADLOCK_PAUSE``, counted against the task's ``max_retries`` like any other wait,
        and what it had paid for is found again by its content, as after a stopped worker.
        A job called as a plain function (a test, a command, another job) gets the error
        itself.

        In a worker the job's ``run`` is called as Celery calls it where a task has no
        ``__call__`` of its own. Celery's ``__call__`` is for the plain call: it puts an
        empty request over the worker's, and the job would no longer know its own tries.
        """

        from django.db import OperationalError

        if self.request.called_directly:
            return super().__call__(*args, **kwargs)
        try:
            return self.run(*args, **kwargs)
        except OperationalError as error:
            if not is_deadlock(error):
                raise
            logging.getLogger(__name__).warning(
                "%s was aborted to end a deadlock and is run again.", self.name
            )
            raise self.retry(exc=error, countdown=DEADLOCK_PAUSE) from error


# How long a job aborted to end a deadlock waits before it is run again, in seconds.
DEADLOCK_PAUSE = 5


def is_deadlock(error: BaseException) -> bool:
    """Whether PostgreSQL aborted the transaction to end a deadlock (SQLSTATE 40P01)."""

    return getattr(error.__cause__, "sqlstate", None) == "40P01"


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
