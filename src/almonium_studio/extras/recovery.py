"""Reconcile catalogue work after a lost dispatch, independently of the AI plans."""

from __future__ import annotations

from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from almonium_studio.catalog.models import PipelineRun, WaitingJob
from almonium_studio.jobs import waiting
from almonium_studio.jobs.causes import Cause, causes_of
from almonium_studio.jobs.watch import TAKEN_BACK_AT_MOST

LEASE = timedelta(minutes=10)
STATUS = PipelineRun.Status


def refused(run):
    """An interrupted run can be resumed by the normal pass for its current input."""
    if run.status != STATUS.FAILED:
        return False
    if run.summary.get("taken_back", 0) >= TAKEN_BACK_AT_MOST:
        return True
    return not causes_of(run.error).intersection({Cause.NETWORK, Cause.LEFT_BEHIND})


def scheduled(run):
    """Respect an existing worker lease, backoff or plan hold even after LEASE."""
    return WaitingJob.objects.filter(arguments=[str(run.pk)]).exists()


def resume_publications():
    """A saved, approved answer only needs the API. Never start new generation here."""
    from almonium_studio.extras.tasks import describe_book_subjects, write_book_pitch

    tasks = {PipelineRun.Stage.BOOK_SUBJECTS: describe_book_subjects}
    if settings.BOOK_PITCHES_AUTO:
        tasks[PipelineRun.Stage.BOOK_PITCH] = write_book_pitch
    now = timezone.now()
    with transaction.atomic():
        runs = (
            PipelineRun.objects.select_for_update(no_key=True, skip_locked=True)
            .filter(
                stage__in=tasks,
                summary__has_key="pending_publication",
                updated_at__lt=now - LEASE,
                status__in=[STATUS.RUNNING, STATUS.QUEUED],
            )
            .order_by("updated_at")
        )
        count = 0
        for run in runs:
            if scheduled(run):
                continue
            run.status = STATUS.QUEUED
            run.save(update_fields=["status", "updated_at"])
            waiting.once(tasks[run.stage].name, [str(run.pk)], seconds=0)
            count += 1
    return count
