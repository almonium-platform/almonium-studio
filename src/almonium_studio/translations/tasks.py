"""Background jobs that write, review and level a machine translation."""

from __future__ import annotations

from celery import shared_task
from django.conf import settings
from django.utils import timezone

from almonium_studio.catalog.models import AIRun, Edition
from almonium_studio.catalog.tasks import analyze_edition_lexicon, analyze_edition_source_quality
from almonium_studio.publishing.gate import publication_blocker, publication_stale
from almonium_studio.publishing.tasks import publish_edition
from almonium_studio.translations.translation_jobs import continue_after_translation


@shared_task(
    name="almonium_studio.catalog.tasks.assess_translation",
    bind=True,
    acks_late=True,
    max_retries=None,
)
def assess_translation(self, run_id: str) -> None:
    from almonium_studio.translations.translation_cefr import advance

    if (delay := advance(run_id)) is not None:
        raise self.retry(countdown=delay)


@shared_task(
    name="almonium_studio.catalog.tasks.publish_assessed_translation",
    bind=True,
    acks_late=True,
    max_retries=720,
)
def publish_assessed_translation(self, edition_id: str) -> None:
    """Publish a checked translation that was ordered to go out, or one readers have already.

    It waits for the jobs that finish on their own: the title page, the level, the sentences.
    """
    edition = Edition.objects.get(pk=edition_id)
    ordered = edition.auto_publish and edition.status == Edition.Status.READY
    if not ordered and not publication_stale(edition):
        return
    if publication_blocker(edition):
        raise self.retry(countdown=60)
    publish_edition.delay(edition_id)


@shared_task(name="almonium_studio.catalog.tasks.translate_reader_notes", bind=True, acks_late=True)
def translate_reader_notes(self, run_id: str) -> None:
    from almonium_studio.jobs.watch import watched
    from almonium_studio.translations.reader_translation import translate

    # started again if its worker stops under it (jobs/watch.py)
    with watched(self, [run_id], run_id) as ours:
        if ours:
            translate(run_id)


@shared_task(
    name="almonium_studio.catalog.tasks.translate_edition_metadata", bind=True, acks_late=True
)
def translate_edition_metadata(self, run_id: str) -> None:
    from almonium_studio.jobs.watch import watched
    from almonium_studio.translations.metadata_translation import run_metadata_translation

    with watched(self, [run_id], run_id) as ours:
        if ours:
            run_metadata_translation(run_id)


def _written_here(task, edition_id: str, tier: str) -> AIRun | None:
    """Write a translation call by call; its run when this job brought it to its end.

    The one way a translation is written by direct calls, on a plan or on the API. The job
    is sent again if its worker stops under it (jobs/watch.py). It leaves a worker that is
    told to finish after the chapters in flight, and another worker asks for the rest
    (jobs/handover.py). A translation another worker is writing, or was until it stopped a
    moment ago, is left alone and looked at again later: the run itself says when it was
    left (``DIRECT_RUN_STALL``). In those cases nothing is returned, so that what follows a
    written translation is started once, by the job that wrote its last chapter.
    """

    from almonium_studio.jobs.watch import look_again, watched
    from almonium_studio.translations.ai_translation import run_translation_inline

    with watched(task, [edition_id, tier]):
        ai_run = run_translation_inline(edition_id, tier=tier)
        if ai_run.status in (AIRun.Status.QUEUED, AIRun.Status.SUBMITTED):
            look_again(task, [edition_id, tier])
            return None
        return ai_run
    return None  # handed to another worker


@shared_task(
    name="almonium_studio.catalog.tasks.translate_edition_on_plan", bind=True, acks_late=True
)
def translate_edition_on_plan(self, edition_id: str, tier: str) -> None:
    """Write a parallel translation with direct calls, then queue what follows it."""

    from almonium_studio.translations.translation_jobs import continue_after_translation

    if _written_here(self, edition_id, tier) is not None:
        continue_after_translation(edition_id)


@shared_task(
    name="almonium_studio.catalog.tasks.review_edition_translation", bind=True, acks_late=True
)
def review_edition_translation(self, edition_id: str, chapters: list[int] | None = None) -> None:
    from django.conf import settings

    from almonium_studio.catalog.models import PipelineRun
    from almonium_studio.jobs.watch import look_again, watched
    from almonium_studio.translations.translation_review import review_translation

    # sent again if its worker stops under it (jobs/watch.py); the reading itself takes over
    # a run that fell silent (translation_review.TAKEN_OVER_AFTER)
    run = None
    with watched(self, [edition_id, chapters]):
        run = review_translation(
            edition_id, chapters=chapters, workers=settings.TRANSLATION_REVIEW_WORKERS
        )
    if run is None:
        # this worker was told to finish, and the reading went to another (jobs/handover.py)
        return
    if run.status == PipelineRun.Status.RUNNING:
        # another worker has it, or had it until a moment ago: look again once a reading
        # without a worker would have fallen silent
        look_again(self, [edition_id, chapters])


@shared_task(name="almonium_studio.catalog.tasks.prepare_translation", acks_late=True)
def prepare_translation(edition_id: str, *, tier: str = "quality") -> str:
    """Submit the Batch translation that fills a parallel edition."""

    from almonium_studio.ai import gateway
    from almonium_studio.translations.ai_translation import submit_translation_batch, tier_seat

    if not gateway.batches(tier_seat(tier)):
        # a plan has no Batch service: the same requests, made one by one
        return translate_edition_inline.run(edition_id, tier)
    ai_run = submit_translation_batch(edition_id, tier=tier)
    if ai_run.status == AIRun.Status.SUBMITTED:
        poll_translation_batch.apply_async(
            args=[str(ai_run.id)], countdown=settings.OPENAI_BATCH_POLL_SECONDS
        )
    return str(ai_run.id)


@shared_task(
    name="almonium_studio.catalog.tasks.poll_translation_batch",
    bind=True,
    acks_late=True,
    max_retries=1500,
)
def poll_translation_batch(self, ai_run_id: str) -> None:
    from almonium_studio.ai import gateway
    from almonium_studio.translations.ai_translation import complete_translation_batch

    ai_run = AIRun.objects.select_related("model_configuration").get(id=ai_run_id)
    if ai_run.status in {AIRun.Status.SUCCEEDED, AIRun.Status.FAILED}:
        return
    try:
        provider = gateway.batch()
        batch = provider.retrieve(ai_run.provider_request_id)
        ai_run.response_payload = {
            **ai_run.response_payload,
            "batch_status": batch.status,
            "request_counts": batch.request_counts.model_dump() if batch.request_counts else {},
        }
        ai_run.save(update_fields=["response_payload", "updated_at"])
        if batch.status == "completed":
            complete_translation_batch(ai_run, provider.output_lines(batch.output_file_id))
            # A parallel edition is aligned by construction, so it only needs the
            # same enrichment any normalized edition gets; an ordered one also
            # goes out on its own once the split is current.
            continue_after_translation(str(ai_run.edition_id))
            analyze_edition_lexicon.delay(str(ai_run.edition_id))
            analyze_edition_source_quality.delay(str(ai_run.edition_id))
            return
        if batch.status in {"failed", "expired", "cancelled"}:
            raise RuntimeError(f"OpenAI Batch ended with status {batch.status}")
    except Exception as error:
        if getattr(error, "status_code", None) in {429, 500, 502, 503, 504}:
            raise self.retry(countdown=settings.OPENAI_BATCH_POLL_SECONDS, exc=error) from error
        ai_run.status = AIRun.Status.FAILED
        ai_run.error = str(error)[:10000]
        ai_run.finished_at = timezone.now()
        ai_run.save(update_fields=["status", "error", "finished_at", "updated_at"])
        Edition.objects.filter(id=ai_run.edition_id).update(
            status=Edition.Status.FAILED, updated_at=timezone.now()
        )
        raise
    raise self.retry(countdown=settings.OPENAI_BATCH_POLL_SECONDS)


@shared_task(
    name="almonium_studio.catalog.tasks.translate_edition_inline", bind=True, acks_late=True
)
def translate_edition_inline(self, edition_id: str, tier: str = "quality") -> str:
    """Translate with direct Responses calls instead of the Batch API."""

    try:
        ai_run = _written_here(self, edition_id, tier)
    except Exception:
        Edition.objects.filter(id=edition_id, status=Edition.Status.PROCESSING).update(
            status=Edition.Status.FAILED, updated_at=timezone.now()
        )
        raise
    if ai_run is None:
        # another worker has it, or this one was told to finish and gave it on
        return ""
    continue_after_translation(edition_id)
    analyze_edition_lexicon.delay(edition_id)
    analyze_edition_source_quality.delay(edition_id)
    return str(ai_run.id)
