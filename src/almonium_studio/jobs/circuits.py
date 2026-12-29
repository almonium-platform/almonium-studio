"""A shared circuit per external service, with one leased recovery probe."""

from __future__ import annotations

import math
import uuid
from contextlib import contextmanager
from datetime import timedelta
from functools import wraps

from django.db import InterfaceError, OperationalError, transaction
from django.utils import timezone

from almonium_studio.ai.cli_calls import NetworkDown
from almonium_studio.catalog.models import ServiceOutage
from almonium_studio.jobs import retry
from almonium_studio.jobs.causes import Cause

THRESHOLD = 3
WINDOW = timedelta(minutes=2)
PROBE_LEASE = timedelta(minutes=5)


class CircuitOpen(NetworkDown):
    circuit_open = True

    def __init__(self, service, until):
        self.studio_service = service
        self.retry_after = max(1, math.ceil((until - timezone.now()).total_seconds()))
        super().__init__(f"{service} is waiting for a recovery probe.")


def _admit(service):
    outage = ServiceOutage.objects.filter(pk=service).first()
    if not outage or not outage.retry_at:
        return None, outage
    now = timezone.now()
    if outage.retry_at > now:
        until = (
            min(outage.retry_at, now + timedelta(seconds=60)) if outage.probe else outage.retry_at
        )
        raise CircuitOpen(service, until)
    probe = uuid.uuid4()
    if not ServiceOutage.objects.filter(pk=service, retry_at__lte=now).update(
        probe=probe, retry_at=now + PROBE_LEASE
    ):
        raise CircuitOpen(service, now + timedelta(seconds=30))
    return probe, outage


@transaction.atomic
def _failed(service, probe, hint):
    now = timezone.now()
    rows = ServiceOutage.objects.select_for_update(no_key=True)
    if probe:
        row = rows.filter(pk=service, probe=probe).first()
        if row is None:
            return
    else:
        row, _ = rows.get_or_create(service=service, defaults={"failures": 0, "failed_at": now})
    if row.probe != probe or (not probe and row.retry_at):
        return
    if not probe and row.failed_at < now - WINDOW:
        row.failures = 0
    row.failures += 1
    row.failed_at = now
    row.probe = None
    if row.failures >= THRESHOLD:
        seconds = retry.delay(row.failures - THRESHOLD + 1)
        row.retry_at = now + timedelta(seconds=max(seconds, hint))
    row.save()


@contextmanager
def call(service):
    """Call on the worker's thread, outside all circuit transactions."""
    from almonium_studio.jobs.context import current

    job = current.get()
    if job is None:
        yield
        return
    job.check_owner()
    probe, previous = _admit(service)

    def recovered():
        if previous:
            ServiceOutage.objects.filter(
                pk=service, probe=probe, failed_at=previous.failed_at
            ).delete()

    try:
        yield
    except Exception as error:
        if (
            not isinstance(error, (InterfaceError, OperationalError))
            and retry.cause(error) == Cause.NETWORK
        ):
            error.studio_service = service
            _failed(service, probe, retry.details(error)[1])
        elif probe:
            # A permanent rejection is specific to this request. Let others through.
            recovered()
        raise
    else:
        job.check_owner()
        recovered()


def protect(service):
    def decorate(fn):
        @wraps(fn)
        def invoke(*args, **kwargs):
            with call(service):
                return fn(*args, **kwargs)

        return invoke

    return decorate
