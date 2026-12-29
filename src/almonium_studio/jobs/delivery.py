"""A worker's receipt doubles as the clock's recovery instruction.

Only the holder of this row's primary key may renew, defer or finish it. A second
delivery of the same message cannot delete the first one's note. The clock deletes
the receipt when it sends it, so the next worker always gets a new primary key.
"""

from __future__ import annotations

import hashlib
import logging
import time
from contextvars import ContextVar
from datetime import timedelta

from celery.exceptions import Ignore, Reject, Retry
from django.db import InterfaceError, OperationalError, transaction
from django.utils import timezone

from almonium_studio.ai.cli_calls import AllowanceUsedUp
from almonium_studio.catalog.models import PipelineRun, WaitingJob
from almonium_studio.jobs import handover, retry
from almonium_studio.jobs.causes import Cause, StillRunning
from almonium_studio.jobs.heartbeat import pulse
from almonium_studio.jobs.watch import SILENT, TAKEN_BACK_AT_MOST

logger = logging.getLogger(__name__)
current = ContextVar("delivery", default=None)


def unsent(name, task_id, args, kwargs, options):
    """Preserve a failed initial send. A simultaneous broker delivery sees this receipt."""
    saved = {
        key: options[key]
        for key in ("queue", "chain", "time_limit", "soft_time_limit")
        if options.get(key) is not None
    }
    WaitingJob.objects.get_or_create(
        task=name,
        key=_key(task_id),
        defaults={
            "arguments": list(args),
            "options": dict(saved, task_id=task_id, kwargs=kwargs),
            "due_at": timezone.now() + timedelta(seconds=options.get("countdown") or 0),
        },
    )
    logger.warning("The broker was away. The clock will send %s.", name)


def _key(task_id):
    return hashlib.sha256(f"delivery:{task_id}".encode()).hexdigest()


class Pause(BaseException):
    """Suspend the whole chain, including any dependent tasks."""

    def __init__(self, seconds, tries, plan):
        self.seconds, self.tries, self.plan = seconds, tries, plan


class Delivery:
    @transaction.atomic
    def __init__(self, task, args, kwargs):
        request = task.request
        self.task = task.name
        self.started = timezone.now()
        self.run_id = None
        headers = request.headers or {}
        self.attempt = int(headers.get("studio_outages", 0))
        self.losses = int(headers.get("studio_losses", 0))
        self.lost_run = headers.get("studio_run")
        self.options = {"task_id": request.id, "kwargs": kwargs}
        hard, soft = request.timelimit or (None, None)
        if hard or soft:
            self.options.update(time_limit=hard, soft_time_limit=soft)
        if request.chain:
            self.options["chain"] = request.chain
        route = (request.delivery_info or {}).get("routing_key")
        if route:
            self.options["queue"] = route
        self.options["headers"] = {
            "studio_outages": self.attempt,
            "studio_losses": self.losses + 1,
        }
        note, created = WaitingJob.objects.select_for_update(no_key=True).get_or_create(
            task=task.name,
            key=_key(request.id),
            defaults=dict(
                arguments=list(args),
                tries=request.retries or 0,
                options=self.options,
                due_at=self.started + SILENT,
            ),
        )
        if not created:
            raise Ignore()
        self.owned = WaitingJob.objects.filter(pk=note.pk)

    def watching(self, run_id):
        self.run_id = run_id
        if run_id is not None:
            self.options["headers"]["studio_run"] = str(run_id)
            if not self.owned.update(options=self.options):
                raise Ignore()

    def checkpoint(self, **values):
        """Resume a completed phase using its result as a keyword argument."""
        self.options["kwargs"] = {**self.options["kwargs"], **values}
        if not self.owned.update(options=self.options):
            raise Ignore()
        handover.leave_if_asked()

    def renew(self):
        self.owned.update(due_at=timezone.now() + SILENT)

    @transaction.atomic
    def defer(self, seconds, *, outage=False, plan="", tries=None):
        self.options["headers"].update(
            studio_outages=self.attempt + int(outage),
            studio_losses=self.losses,
        )
        changes = {} if tries is None else {"tries": tries}
        if not self.owned.update(
            **changes,
            plan=plan,
            due_at=timezone.now() + timedelta(seconds=seconds),
            options=self.options,
        ):
            return
        if self.run_id is not None:
            # A stage may have recorded the exception before passing it up. Never
            # reopen a rejection from an earlier attempt, a cancellation or a success.
            runs = PipelineRun.objects.filter(pk=self.run_id, started_at__gte=self.started)
            runs.filter(status__in=["running", "failed"]).update(
                status=PipelineRun.Status.QUEUED,
                finished_at=None,
                error="",
                updated_at=timezone.now(),
            )
        logger.info("%s deferred for %s seconds", self.task, seconds)

    def execute(self, task, args, kwargs):
        token = current.set(self)
        try:
            try:
                if self.losses > TAKEN_BACK_AT_MOST:
                    if self.lost_run:
                        from almonium_studio.jobs.watch import take_back

                        take_back(self.lost_run, losses=self.losses - 1)
                    raise RuntimeError(f"{self.task} repeatedly lost its worker")
                handover.leave_if_asked()
                with pulse(self.renew):
                    result = task.run(*args, **kwargs)
            except Pause as pause:
                self.defer(pause.seconds, plan=pause.plan, tries=pause.tries)
                raise Ignore() from None
            except handover.HandedOver:
                self.defer(0)
                raise Ignore() from None
            except AllowanceUsedUp as held:
                from almonium_studio.jobs.waiting import PLAN_REST
                from almonium_studio.spending import plan_health

                plan = plan_health.plan_of_error(str(held))
                if plan and not plan_health.is_open(plan):
                    self.defer(PLAN_REST, plan=plan)
                else:
                    self.defer(1800)
                raise Ignore() from None
            except StillRunning:
                self.defer(int(SILENT.total_seconds()))
                raise Ignore() from None
            except (Ignore, Reject, Retry):
                self.owned.delete()
                raise
            except Exception as error:
                cause = retry.cause(error)
                if cause is None:
                    self.owned.delete()
                    raise
                delay = retry.delay(self.attempt, busy=cause == Cause.BUSY)
                hint = getattr(error, "retry_after", None)
                if isinstance(hint, int):
                    delay = max(delay, hint)
                self.defer(delay, outage=True)
                raise Ignore() from error
            self.owned.delete()
            return result
        finally:
            current.reset(token)


def execute(task, args, kwargs):
    """Until a wait commits, RabbitMQ still owns the unacknowledged delivery."""
    try:
        return Delivery(task, args, kwargs).execute(task, args, kwargs)
    except (OperationalError, InterfaceError) as error:
        if not retry.cause(error):
            raise
        # Even the receipt could not be written. Avoid a tight broker redelivery
        # loop. A surviving receipt will be picked up by the clock.
        time.sleep(5)
        raise Reject("Studio database unavailable", requeue=True) from error
