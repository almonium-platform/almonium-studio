"""Background jobs that read how hard each chapter is."""

from __future__ import annotations

from celery import shared_task


@shared_task(
    name="almonium_studio.catalog.tasks.analyze_edition_chapters",
    bind=True,
    acks_late=True,
    max_retries=25,
)
def analyze_edition_chapters(self, run_id: str) -> None:
    from almonium_studio.difficulty.chapter_analysis import AnalysisBusy, analyze_chapters
    from almonium_studio.jobs import waiting
    from almonium_studio.jobs.watch import watched

    # Sent again if its worker stops under it (jobs/watch.py), whether or not the queue gives
    # the message out again; the lease below decides when the run is taken over.
    with watched(self, [run_id]):
        try:
            analyze_chapters(run_id)
        except AnalysisBusy as error:
            # A redelivery after worker loss must outlive the ten-minute lease. The wait is a
            # row the clock sends (jobs/waiting.py): thirty seconds to a minute each time.
            waiting.run_again(self, [run_id], seconds=30, cause=error)


@shared_task(name="almonium_studio.catalog.tasks.project_chapter_analysis", acks_late=True)
def project_chapter_analysis(run_id: str) -> None:
    from almonium_studio.difficulty.chapter_projections import refresh_projections

    refresh_projections(run_id)
