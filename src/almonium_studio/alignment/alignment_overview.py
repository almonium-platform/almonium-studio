"""Dashboard statistics from the latest offline run for each edition pair."""

from collections import Counter

from almonium_studio.alignment.sentence_alignment_queue import latest_runs
from almonium_studio.catalog.models import PipelineRun
from almonium_studio.processing.sentence_correspondence import VERSION


def alignment_overview() -> dict:
    statuses = Counter()
    confirmed = uncertain = 0
    for run in latest_runs().values():
        statuses[run.status] += 1
        if run.status == PipelineRun.Status.SUCCEEDED:
            confirmed += run.summary.get("highlighted_groups", 0)
            uncertain += run.summary.get("uncertain_groups", 0)

    groups = confirmed + uncertain
    return {
        "version": VERSION.removeprefix("offline-sentence-"),
        "done": statuses[PipelineRun.Status.SUCCEEDED],
        "running": statuses[PipelineRun.Status.RUNNING],
        # one whose text changed under it waits for the job of the new text
        "queued": statuses[PipelineRun.Status.QUEUED] + statuses[PipelineRun.Status.CANCELLED],
        "failed": statuses[PipelineRun.Status.FAILED],
        "confirmed": confirmed,
        "uncertain": uncertain,
        "confirmed_percent": 100 * confirmed / groups if groups else None,
    }
