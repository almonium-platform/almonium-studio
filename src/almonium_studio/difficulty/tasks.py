"""Background jobs that read how hard each chapter is."""

from __future__ import annotations

from celery import shared_task
from django.db import OperationalError

from almonium_studio.config.celery import StudioTask
from almonium_studio.difficulty.chapter_analysis import ReadingBusy, StaleAnalysis

# What a reading may end with that is no fault: the text was corrected while the judges read
# (the reading is thrown away and the new text is read), or another worker is making the same
# reading now. Celery logs these in one line at INFO, as it does a plan that refuses
# (``StudioTask``). On 25 December 2026 they were 200 of the day's "errors" and
# "Studio logging errors" fired 35 times that week.
NO_FAULT = (*StudioTask.throws, StaleAnalysis, ReadingBusy)


@shared_task(
    name="almonium_studio.catalog.tasks.analyze_edition_chapters",
    bind=True,
    acks_late=True,
    max_retries=25,
    throws=NO_FAULT,
)
def analyze_edition_chapters(self, run_id: str) -> None:
    from almonium_studio.difficulty.chapter_analysis import AnalysisBusy, analyze_chapters
    from almonium_studio.jobs import waiting
    from almonium_studio.jobs.watch import look_again, watched

    # Sent again if its worker stops under it (jobs/watch.py), whether or not the queue gives
    # the message out again; the lease below decides when the run is taken over.
    with watched(self, [run_id]):
        try:
            analyze_chapters(run_id)
        except (AnalysisBusy, ReadingBusy):
            # Another worker has the run, or a judge's reading of one chapter, or had it until
            # it was stopped a moment ago. This waits for as long as it takes and is not
            # counted: until 26 December 2026 it gave up after 25 waits of thirty seconds,
            # spent while the other worker was well, and when a release then stopped that one
            # nobody was left to go on (twelve books in one night).
            look_again(self, [run_id])
        except OperationalError as error:
            # the database was away or refused for a moment; what was read is kept
            waiting.run_again(self, [run_id], seconds=300, cause=error)


@shared_task(
    name="almonium_studio.catalog.tasks.project_chapter_analysis",
    acks_late=True,
    throws=NO_FAULT,
)
def project_chapter_analysis(run_id: str) -> None:
    from almonium_studio.difficulty.chapter_projections import refresh_projections

    refresh_projections(run_id)
