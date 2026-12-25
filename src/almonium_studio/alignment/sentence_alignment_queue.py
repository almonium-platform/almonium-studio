"""Which offline sentence alignments the pipeline queues by itself.

Every translation or adaptation is aligned with the original it was made from, as soon
as its text and sentence boundaries are final; an original whose sentences change
queues every edition made from it. The work is local or inside the Modal free credits,
keyed by the pair's text, so queuing the same pair again finds the same run. A pair
already current, or queued or running for the text it has now, is left alone, in whichever
direction it was run; a job for an earlier text is cancelled and replaced.

A job that failed is started again by ``restart_failed``, every quarter of an hour.

Only public works are queued: a user's private upload is never aligned unasked.
"""

from __future__ import annotations

import logging
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from almonium_studio.alignment.parallel_content import canonical_root
from almonium_studio.catalog.models import Edition, PipelineRun, Work
from almonium_studio.jobs.causes import Cause, causes_of
from almonium_studio.processing.sentence_correspondence import VERSION

logger = logging.getLogger(__name__)

# How long a job rests after it failed, and how often it is started again for the same text.
REST = timedelta(minutes=10)
RESTARTS_AT_MOST = 3


def made_from(original: Edition) -> list[Edition]:
    """The editions whose canonical original is ``original``, in a stable order."""

    family = Edition.objects.filter(
        work_id=original.work_id, source_edition__isnull=False, withdrawal_requested_at=None
    ).order_by("language", "cefr_level", "slug")
    return [edition for edition in family if canonical_root(edition) == original.id]


def pairs_for(edition: Edition) -> list[tuple[Edition, Edition]]:
    """(original, other) pairs a change to ``edition`` calls for."""

    if edition.work.visibility != Work.Visibility.PUBLIC or edition.withdrawal_requested_at:
        return []
    root_id = canonical_root(edition)
    if root_id == edition.id:
        return [(edition, other) for other in made_from(edition)]
    original = Edition.objects.get(pk=root_id)
    return [] if original.withdrawal_requested_at else [(original, edition)]


def queue_pair(original: Edition, other: Edition):
    """Queue one pair unless it is current or already under way; the run, or None."""

    from almonium_studio.alignment.offline_sentence_alignment import queue_alignment
    from almonium_studio.alignment.parallel_status import pair_status

    status = pair_status(original, other)
    if not status["complete"] or status["unsplit"] or status["state"] in {"current", "running"}:
        return None
    try:
        return queue_alignment(original.id, other.id, model=settings.SENTENCE_ALIGNMENT_MODEL)
    except ValueError as error:
        logger.warning(
            "Sentence alignment of %s with %s not queued: %s", original.slug, other.slug, error
        )
        return None


def queue_for(edition: Edition) -> list:
    """Queue every alignment a change to ``edition`` calls for; the runs queued."""

    return [run for pair in pairs_for(edition) if (run := queue_pair(*pair))]


def latest_runs():
    """The job that speaks for each pair of public editions: its newest, by pair."""

    latest = {}
    for run in (
        PipelineRun.objects.filter(
            stage=PipelineRun.Stage.ALIGN,
            summary__method=VERSION,
            edition__work__visibility=Work.Visibility.PUBLIC,
            edition__withdrawal_requested_at=None,
        )
        .exclude(summary__has_key="replaced_by")
        .order_by("-created_at", "-pk")
    ):
        if secondary := run.summary.get("secondary_id"):
            latest.setdefault(frozenset((str(run.edition_id), secondary)), run)
    return latest


def restart_failed() -> list:
    """Queue again the pairs whose last job failed, or stopped and was not replaced.

    A pair whose text is another one now gets a job for that text. For the same text only a
    failure that may pass (a lost worker, the network, the database) is tried again,
    RESTARTS_AT_MOST times: a fault of the code or the data would be the same each time, so
    it stays failed for a person to see.
    """

    from almonium_studio.alignment.offline_sentence_alignment import (
        available_models,
        queue_alignment,
    )
    from almonium_studio.alignment.parallel_status import pair_status

    queued = []
    rested = timezone.now() - REST
    for run in latest_runs().values():
        if run.status not in (PipelineRun.Status.FAILED, PipelineRun.Status.CANCELLED) or (
            run.finished_at and run.finished_at > rested
        ):
            continue
        other = Edition.objects.filter(
            pk=run.summary["secondary_id"], withdrawal_requested_at=None
        ).first()
        if other is None:
            continue
        try:
            status = pair_status(run.edition, other)
            if not status["complete"] or status["unsplit"]:
                continue
            if status["same_text"] and run.status == PipelineRun.Status.FAILED:
                restarted = int(run.summary.get("restarted") or 0)
                may_pass = run.summary.get("may_pass") or Cause.LEFT_BEHIND in causes_of(run.error)
                if not may_pass or restarted > RESTARTS_AT_MOST:
                    continue
                run.summary = {**run.summary, "restarted": restarted + 1}
                run.save(update_fields=["summary", "updated_at"])
                if restarted == RESTARTS_AT_MOST:
                    logger.error(
                        "Sentence alignment of %s with %s failed again after %d restarts and is "
                        "left for a person: %s",
                        run.edition.slug,
                        other.slug,
                        restarted,
                        run.error,
                    )
                    continue
            model = run.summary.get("model")
            queued.append(
                queue_alignment(
                    run.edition_id,
                    other.id,
                    model=model
                    if model in available_models()
                    else settings.SENTENCE_ALIGNMENT_MODEL,
                )
            )
        except Exception:  # one pair that cannot be queued does not cost the others theirs
            logger.exception(
                "Could not start the alignment of %s with %s again", run.edition.slug, other.slug
            )
    return queued
