"""A worker's receipt doubles as the clock's recovery instruction.

Only the holder of this row's primary key may renew, defer or finish it. A second
delivery of the same message cannot delete the first one's note. The clock deletes
the receipt when it sends it, so the next worker always gets a new primary key.
"""

from __future__ import annotations

import hashlib
import logging
import time
from contextvars import copy_context
from datetime import timedelta

from celery.exceptions import Ignore, Reject, Retry
from django.db import InterfaceError, OperationalError, connection, transaction
from django.db.models.functions import Now
from django.utils import timezone

from almonium_studio.ai.cli_calls import AllowanceUsedUp
from almonium_studio.catalog.models import PipelineRun, WaitingJob
from almonium_studio.jobs import handover, retry
from almonium_studio.jobs.causes import Cause, StillRunning
from almonium_studio.jobs.context import current
from almonium_studio.jobs.heartbeat import pulse
from almonium_studio.jobs.watch import SILENT, TAKEN_BACK_AT_MOST

logger = logging.getLogger(__name__)


def worker_thread(fn):
    """Pass the receipt and heartbeat to each piece on its own connection."""
    context = copy_context()

    def invoke(*args):
        job = current.get()
        if job is None:
            return fn(*args)
        try:
            with connection.execute_wrapper(job.guard_writes):
                job.check_owner()
                return fn(*args)
        finally:
            connection.close()

    def run(*args):
        return context.copy().run(invoke, *args)

    return run


def _key(task_id):
    return hashlib.sha256(f"delivery:{task_id}".encode()).hexdigest()


class LeaseLost(BaseException):
    """A newer delivery owns the work. Unwind without failing its run."""


class Pause(BaseException):
    """Suspend the whole chain, including any dependent tasks."""

    def __init__(self, seconds, tries=None, plan="", reason="scheduled", service=""):
        self.reason, self.service = reason, service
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
        # Recovery and an old retry may arrive under different broker IDs.
        # Only standalone, run-scoped jobs can share the same lease and wait.
        identity = request.id
        if (
            getattr(task, "one_per_run", False)
            and len(args) == 1
            and not kwargs
            and not request.chain
        ):
            identity = f"run:{args[0]}"
        note, created = WaitingJob.objects.select_for_update(no_key=True).get_or_create(
            task=task.name,
            key=_key(identity),
            defaults=dict(
                arguments=list(args),
                tries=request.retries or 0,
                options=self.options,
                due_at=self.started + SILENT,
                reason="active",
            ),
        )
        if not created:
            raise Ignore()
        self.pk = note.pk
        self.deadline = note.due_at
        self.owned = WaitingJob.objects.filter(pk=note.pk, reason="active", due_at__gt=Now())

    def check_owner(self):
        """Check the receipt at boundaries where a second execution would cost money."""
        if timezone.now() >= self.deadline or not self.owned.exists():
            raise LeaseLost

    def guard_writes(self, execute, sql, params, many, context):
        # Stop a process that woke up after its lease expired, including a local
        # computation with no more network calls. Never prevent transaction cleanup.
        if timezone.now() >= self.deadline and sql.lstrip().upper().startswith(
            ("INSERT", "UPDATE", "DELETE", "WITH")
        ):
            raise LeaseLost
        return execute(sql, params, many, context)

    @transaction.atomic
    def watching(self, run_id):
        if run_id is not None:
            # Two different task IDs can name the same run. Serialize registration
            # before either worker makes a call or changes the run.
            PipelineRun.objects.select_for_update(no_key=True).filter(pk=run_id).first()
            if (
                WaitingJob.objects.filter(
                    reason="active", due_at__gt=Now(), options__headers__studio_run=str(run_id)
                )
                .exclude(pk=self.pk)
                .exists()
            ):
                raise StillRunning("Run")
            self.run_id = run_id
            self.options["headers"]["studio_run"] = str(run_id)
            if not self.owned.update(options=self.options):
                raise LeaseLost

    def checkpoint(self, **values):
        """Resume a completed phase using its result as a keyword argument."""
        self.options["kwargs"] = {**self.options["kwargs"], **values}
        if not self.owned.update(options=self.options):
            raise LeaseLost
        handover.leave_if_asked()

    def renew(self):
        until = timezone.now() + SILENT
        if not self.owned.update(due_at=until):
            self.deadline = timezone.now()
            return False
        self.deadline = until
        return True

    @transaction.atomic
    def defer(self, seconds, *, outage=False, plan="", tries=None, reason="scheduled", service=""):
        self.options["headers"].update(
            studio_outages=self.attempt + int(outage),
            studio_losses=self.losses,
        )
        changes = {} if tries is None else {"tries": tries}
        if not self.owned.update(
            **changes,
            plan=plan,
            reason="plan" if plan else reason,
            service=service,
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

    @transaction.atomic
    def finish(self):
        """Release adopted replies only when this delivery completed its work."""
        from almonium_studio.catalog.models import PurchaseReceipt

        if not self.owned.delete()[0]:
            raise Ignore()
        PurchaseReceipt.objects.filter(
            delivery_id=self.options["task_id"], answer__isnull=False
        ).delete()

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
                with pulse(None, owner=self.renew), connection.execute_wrapper(self.guard_writes):
                    result = task.run(*args, **kwargs)
                    self.check_owner()
            except LeaseLost:
                raise Ignore() from None
            except Pause as pause:
                self.defer(
                    pause.seconds,
                    plan=pause.plan,
                    tries=pause.tries,
                    reason=pause.reason,
                    service=pause.service,
                )
                raise Ignore() from None
            except handover.HandedOver:
                self.defer(0, reason="handover")
                raise Ignore() from None
            except AllowanceUsedUp as held:
                from almonium_studio.jobs.waiting import PLAN_REST
                from almonium_studio.spending import plan_health

                plans = getattr(held, "waiting_plans", (plan_health.plan_of_error(str(held)),))
                plan = "|".join(plans)
                if all(plans) and not any(plan_health.is_open(p) for p in plans):
                    self.defer(PLAN_REST, plan=plan)
                else:
                    self.defer(1800, reason="allowance")
                raise Ignore() from None
            except StillRunning:
                self.defer(int(SILENT.total_seconds()), reason="busy")
                raise Ignore() from None
            except (Ignore, Reject, Retry):
                self.owned.delete()
                raise
            except Exception as error:
                cause = retry.cause(error)
                if cause is None:
                    self.owned.delete()
                    raise
                service, hint, blocked = retry.details(error)
                delay = retry.delay(self.attempt, busy=cause == Cause.BUSY)
                self.defer(
                    retry.spread(delay, minimum=hint),
                    outage=True,
                    reason="circuit" if blocked else cause.value,
                    service=service,
                )
                raise Ignore() from error
            self.finish()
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
