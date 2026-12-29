"""Jobs a stopped worker left behind are closed, so that nothing shows as running for ever.

A worker that is restarted or dies takes its job with it. The run stays "running", or
"queued" if its message was lost, with nobody working on it: the page shows a job in
progress, buttons that start it again refuse, and nothing says anything is wrong. Runs of the
kinds below are worked on by one process from start to end and touch their row as they go, so
one that nobody has touched for hours is not slow, it is abandoned. It is marked failed with
that reason and can be started again the usual way.

Kinds that wait on someone else, a Batch at the provider or a promotion target, are left
alone: silence is what waiting looks like there. So is every job while the plans queue is
paused: the owner stops the workers taking from it when the plans' allowances are used up,
and the jobs waiting on it fall silent on purpose. On 24 October 2026 a sweep took that
silence for abandonment and failed thirty-nine books.
"""

from __future__ import annotations

import logging
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from almonium_studio.catalog.models import PipelineRun
from almonium_studio.jobs import outbox
from almonium_studio.jobs.causes import left_behind

logger = logging.getLogger(__name__)

# The longest a healthy job of these kinds is silent is one model call tried twice, an hour.
ABANDONED_AFTER = timedelta(hours=2)
WORKED_BY_ONE_PROCESS = (
    PipelineRun.Stage.TRANSLATE_METADATA,
    PipelineRun.Stage.TRANSLATE_READER,
    PipelineRun.Stage.CHAPTER_ANALYSIS,
    PipelineRun.Stage.ADAPT,
    PipelineRun.Stage.GLOSSES,
    PipelineRun.Stage.CHARACTER_CAST,
    PipelineRun.Stage.LEXICAL,
    PipelineRun.Stage.SENTENCES,
    PipelineRun.Stage.SOURCE_QA,
)


# The small jobs that follow every change of a text: its sentences, its word counts, the look
# for faults of the source. They touch their row every minute while they live (``heartbeat``).
FOLLOW_A_TEXT = (
    PipelineRun.Stage.SENTENCES,
    PipelineRun.Stage.LEXICAL,
    PipelineRun.Stage.SOURCE_QA,
)
# So one silent this long, four touches missed, has no worker.
TEXT_JOB_SILENT = timedelta(minutes=5)


def close_text_jobs_left_behind() -> int:
    """Close the small jobs of a text whose worker stopped, minutes after it did.

    A release stops the worker in the middle of one, and the queue gives its message to the
    next worker. That one works on the text as it is by then: where the text has moved on
    meanwhile it makes a run of its own, and the first stays "running" with nobody on it. A
    production waits for the jobs of its edition, so until 26 December 2026 each release left
    some books standing for half an hour (``production.STALL``), and the pages showed the job
    for two. A job that is only waiting for its new worker is taken up as usual: closing it
    does not stop that.

    The clock calls this every round. These jobs are never on the plans queue, so a pause of
    the plans says nothing about them.
    """

    now = timezone.now()
    closed = PipelineRun.objects.filter(
        stage__in=FOLLOW_A_TEXT,
        status=PipelineRun.Status.RUNNING,
        updated_at__lt=now - TEXT_JOB_SILENT,
    ).update(
        status=PipelineRun.Status.FAILED,
        error=left_behind(f"{int(TEXT_JOB_SILENT.total_seconds() // 60)} minutes"),
        finished_at=now,
        updated_at=now,
    )
    if closed:
        logger.warning("Closed %s job(s) of a text that a stopped worker left.", closed)
    return closed


# A reading of a book's chapters touches its row every minute while it lives, and its lease is
# ten minutes: one silent for longer than this was not taken up again by its own job.
READING_SILENT = timedelta(minutes=15)


def restart_readings_left_behind() -> int:
    """Send again every reading of a book's chapters that nobody works on; how many.

    The job's own note for the clock does this first (``jobs/watch.py``). This is for a note
    that was lost, and it asks nobody: until 26 December 2026 such a reading was closed as
    failed after two hours, and outside a production it then waited for a person to press a
    button. The chapters already read are kept. A run sent again ``TAKEN_BACK_AT_MOST`` times
    is left to the sweep, which closes it and says so.
    """

    from almonium_studio.difficulty.tasks import analyze_edition_chapters
    from almonium_studio.jobs.watch import TAKEN_BACK_AT_MOST

    sent = 0
    silent = PipelineRun.objects.filter(
        stage=PipelineRun.Stage.CHAPTER_ANALYSIS,
        status=PipelineRun.Status.RUNNING,
        updated_at__lt=timezone.now() - READING_SILENT,
    )
    for pk in list(silent.values_list("pk", flat=True)):
        with transaction.atomic():
            run = silent.select_for_update(skip_locked=True, no_key=True).filter(pk=pk).first()
            taken = int((run.summary or {}).get("taken_back") or 0) if run else 0
            if run is None or taken >= TAKEN_BACK_AT_MOST:
                continue
            run.status = PipelineRun.Status.QUEUED
            run.summary = {**(run.summary or {}), "taken_back": taken + 1}
            run.save(update_fields=["status", "summary", "updated_at"])
            outbox.enqueue(analyze_edition_chapters, str(pk))
            sent += 1
    if sent:
        logger.warning("Sent %s reading(s) of a book again that a stopped worker left.", sent)
    return sent


def abandoned_after(after: timedelta = ABANDONED_AFTER) -> timedelta:
    """How long a running job may be silent: ``after``, or longer when one plan CLI call may
    take longer than that (its timeout, tried twice, with a margin)."""

    one_call = max(
        int(getattr(settings, "CODEX_TIMEOUT_SECONDS", 0) or 0),
        int(getattr(settings, "CLAUDE_CODE_TIMEOUT_SECONDS", 0) or 0),
    )
    return max(after, timedelta(seconds=2 * one_call + 900))


def abandoned_runs(after: timedelta = ABANDONED_AFTER):
    """Runs a worker took and then went silent on. A queued run is not one of them: its
    message waits in the broker for a free worker, however long the queue is."""

    # Offline sentence alignment is local work by one process that touches its row
    # after every paragraph; other alignment runs may wait on a provider Batch.
    from almonium_studio.levels.fidelity_audit import TRANSLATION_REVIEW_VERSION

    return PipelineRun.objects.filter(
        Q(stage__in=WORKED_BY_ONE_PROCESS)
        # The stage of a translation may wait on a Batch; its review never does, and says it
        # lives. One left behind after the text had changed was never asked for again: three
        # stood "running" for two days until 26 December 2026.
        | Q(processor_version=TRANSLATION_REVIEW_VERSION)
        | Q(stage=PipelineRun.Stage.ALIGN, idempotency_key__startswith="offline-sentence-"),
        status=PipelineRun.Status.RUNNING,
        updated_at__lt=timezone.now() - abandoned_after(after),
    )


def plans_paused(inspect=None) -> bool:
    """Whether the plans queue is paused: workers answer, and none of them takes from it.

    When no worker answers at all nothing is known, and the sweep goes on as before.
    """

    try:
        if inspect is None:
            from almonium_studio.config.celery import app

            inspect = app.control.inspect(timeout=2.0)
        queues = inspect.active_queues() or {}
    except Exception:  # the broker may be away; that is not a pause
        return False
    if not queues:
        return False
    return not any(
        queue.get("name") == settings.PLAN_QUEUE for taken in queues.values() for queue in taken
    )


def close_abandoned_runs(after: timedelta = ABANDONED_AFTER, *, paused: bool | None = None) -> int:
    """Mark every abandoned run failed, saying why; the number closed.

    Nothing is closed while the plans queue is paused (``paused``, found out when not given).
    """

    if paused is None:
        paused = plans_paused()
    if paused:
        silent = abandoned_runs(after).count()
        if silent:
            logger.warning("The plans queue is paused; %s silent job(s) left alone.", silent)
        return 0
    hours = int(after.total_seconds() // 3600)
    return abandoned_runs(after).update(
        status=PipelineRun.Status.FAILED,
        error=left_behind(f"{hours} hours"),
        finished_at=timezone.now(),
        updated_at=timezone.now(),
    )
