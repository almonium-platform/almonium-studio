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

    try:
        analyze_chapters(run_id)
    except AnalysisBusy as error:
        # A redelivery after worker loss must outlive the ten-minute lease.
        raise self.retry(exc=error, countdown=30) from error


@shared_task(name="almonium_studio.catalog.tasks.project_chapter_analysis", acks_late=True)
def project_chapter_analysis(run_id: str) -> None:
    from almonium_studio.difficulty.chapter_projections import refresh_projections

    refresh_projections(run_id)
