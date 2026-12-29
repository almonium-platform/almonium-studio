"""Recover a paid reply across a worker crash, under the short-lived content claim.

A receipt outlives the claim. Only a saved reply or a confirmed submission can
replace a provider call. Count retries with unknown cost separately from bills.
"""

from __future__ import annotations

import subprocess
from types import SimpleNamespace

from django.db import DatabaseError, transaction
from django.utils import timezone

from almonium_studio.ai.cli_calls import NoAnswerInTime
from almonium_studio.catalog.models import CallClaim, PurchaseReceipt, UncertainRetry
from almonium_studio.jobs import circuits, retry
from almonium_studio.jobs.causes import Cause
from almonium_studio.jobs.context import current
from almonium_studio.jobs.delivery import LeaseLost


def check_claim(digest, attempt):
    """Lock only for the local write. Never hold a lock during the provider request."""
    if (
        not CallClaim.objects.select_for_update(no_key=True)
        .filter(pk=digest, owner=attempt, expires_at__gt=timezone.now())
        .exists()
    ):
        raise LeaseLost


@transaction.atomic(durable=True)
def _reserve(digest, attempt, provider, operation, delivery_id):
    # The marker must commit before the request leaves, even if the worker never returns.
    check_claim(digest, attempt)
    row, created = PurchaseReceipt.objects.select_for_update(no_key=True).get_or_create(
        digest=digest,
        defaults=dict(
            attempt=attempt, provider=provider, operation=operation, delivery_id=delivery_id
        ),
    )
    if not created and row.delivery_id != delivery_id:
        row.delivery_id = delivery_id
        row.save(update_fields=["delivery_id"])
    return row


@transaction.atomic(durable=True)
def _replace(row, attempt):
    """Take over only if the original answer still hasn't arrived."""
    check_claim(row.digest, attempt)
    current_row = PurchaseReceipt.objects.select_for_update(no_key=True).get(pk=row.pk)
    if current_row.attempt != row.attempt:
        raise LeaseLost
    if current_row.answer is None:
        current_row.attempt = attempt
        current_row.started_at = timezone.now()
        current_row.save(update_fields=["attempt", "started_at"])
        UncertainRetry.objects.create(
            attempt=attempt, provider=row.provider, operation=row.operation
        )
    return current_row


def _uncertain(error):
    """A timeout or lost reply differs from a provider reporting a failed attempt."""
    if isinstance(error, (NoAnswerInTime, subprocess.TimeoutExpired, DatabaseError)):
        return True
    if isinstance(error, ConnectionRefusedError) or getattr(error, "status_code", None) in (
        425,
        429,
    ):
        return False
    return retry.cause(error) == Cause.NETWORK


def buy(digest, attempt, provider, operation, send, *, recover=None):
    """Check for recoverable work before buying, then save before releasing the claim."""
    job = current.get()
    delivery_id = job.options["task_id"] if job and operation != "outside" else ""
    row = _reserve(digest, attempt, provider, operation, delivery_id)
    if row.answer is not None:
        return _replay(row)

    try:
        with circuits.call(provider):
            if row.attempt != attempt:
                # A read failure keeps the old attempt for the next lookup.
                if recover is not None:
                    result = recover(row.attempt)
                    if result is not None:
                        _save(row, result)
                        return result
                row = _replace(row, attempt)
                if row.answer is not None:
                    return _replay(row)
            try:
                result = send()
            except Exception as error:
                if not _uncertain(error):
                    _discard(row)
                raise
            # A failed write must leave the marker in place.
            _save(row, result)
            return result
    except circuits.CircuitOpen:
        if row.attempt == attempt:
            _discard(row)
        raise


def _discard(row):
    PurchaseReceipt.objects.filter(pk=row.pk, attempt=row.attempt, answer__isnull=True).delete()


def _replay(row):
    return SimpleNamespace(**row.answer) if row.operation == "submit" else row.answer


def _save(row, result):
    answer = (
        dict(id=result.id, status=result.status, input_file_id=result.input_file_id)
        if row.operation == "submit"
        else result
    )
    if not PurchaseReceipt.objects.filter(
        pk=row.pk, attempt=row.attempt, answer__isnull=True
    ).update(answer=answer):
        raise LeaseLost
