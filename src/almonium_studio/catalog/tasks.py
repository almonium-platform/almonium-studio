from __future__ import annotations

import hashlib
import importlib.metadata
import json
import logging
import tempfile
import uuid
from pathlib import Path
from typing import NamedTuple

from celery import shared_task
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from almonium_studio import __version__, ingest_processor_version
from almonium_studio.catalog.metadata import (
    adopt_source_metadata,
    detect_metadata,
    has_provisional_slug,
)
from almonium_studio.catalog.models import (
    AIRun,
    AlignmentGroupReview,
    BlockAlignment,
    ChapterAlignment,
    ContentBlock,
    Edition,
    EditionArtifact,
    PipelineRun,
    QAWarning,
    SourceDownload,
    TextQualityFinding,
    Work,
)
from almonium_studio.catalog.services import persist_artifact
from almonium_studio.ingest.source import ingest_source, source_format
from almonium_studio.processing.lexical import (
    LEXICAL_PROCESSOR_VERSION,
    LEXICAL_SCHEMA_VERSION,
    LexicalBlock,
    LexicalModelUnavailable,
    analyze_lexicon,
    lexical_runtime_signature,
)
from almonium_studio.processing.nlp import (
    AlignmentCandidate,
    aggregate_embeddings,
    align_embeddings,
    embed_texts,
    split_sentences,
)
from almonium_studio.processing.punctuation import fold_punctuation
from almonium_studio.processing.source_qa import (
    SOURCE_QA_PROCESSOR_VERSION,
    SOURCE_QA_SCHEMA_VERSION,
    SourceQABlock,
    analyze_source_quality,
)
from almonium_studio.processing.word_counts import (
    WORD_COUNTS_SCHEMA_VERSION,
    WORD_COUNTS_VERSION,
    count_words,
)
from almonium_studio.publishing.promotion import (
    PromotionError,
    bundle_hash,
    compatibility_problem,
    export_bundle,
    promotion_chain,
    promotion_target,
)
from almonium_studio.publishing.promotion_client import PromotionClient
from almonium_studio.publishing.publication import (
    PublicationError,
    PublicationRefused,
    publish_to_almonium,
    vocabulary_profile,
    withdraw_from_almonium,
)
from almonium_studio.sources.import_events import send_private_import_event
from almonium_studio.sources.source_shape import record_shape
from almonium_studio.spellings.spelling import learn_variety, published_spelling, spelling_updated
from almonium_studio.spellings.spelling import measure as measure_spelling
from almonium_studio.storage.purge import purge_edition, removal_blocker
from almonium_studio.translations.translation_jobs import continue_after_translation

logger = logging.getLogger(__name__)


@shared_task(bind=True, acks_late=True)
def align_edition_sentences(self, run_id):
    from almonium_studio.alignment.offline_sentence_alignment import run_alignment

    # The broker gives the message out again when the worker holding it was stopped by a release.
    given_again = (self.request.delivery_info or {}).get("redelivered")
    return run_alignment(run_id, taken_over=bool(given_again))


@shared_task(acks_late=True)
def generate_book_summary(run_id):
    from almonium_studio.extras.book_summaries import generate

    generate(run_id)


@shared_task(acks_late=True)
def generate_character_cast(run_id):
    from almonium_studio.extras.character_cast import run_cast

    run_cast(run_id)


@shared_task(bind=True, acks_late=True)
def answer_outside_request(self, request_id):
    """One model request from outside the processor (a writer's word), on a plan worker."""

    from almonium_studio.spending import outside_calls

    outside_calls.answer_queued(request_id, (self.request.timelimit or (None, None))[0])


@shared_task(bind=True, acks_late=True, max_retries=96)
def adjudicate_sentence_alignment(self, run_id):
    """A model reads what the offline aligner left unconfirmed in one edition pair.

    A plan that refuses holds the pass; it is tried again every half hour for two days, and
    each try asks only what is not yet paid for.
    """

    from almonium_studio.alignment.sentence_adjudication import adjudicate_run

    tally = adjudicate_run(run_id)
    if tally is not None and tally.held:
        raise self.retry(countdown=1800)
    return None if tally is None else {"answered": tally.answered, "written": tally.written}


@shared_task(bind=True, acks_late=True, max_retries=96)
def adjudicate_joined_alignment(self, edition_id, other_id):
    """A model reads the unconfirmed stretches of two editions read through their original.

    Asked for from the alignment page; held and tried again like the pass above, and each
    try asks only what is not yet paid for.
    """

    from almonium_studio.alignment.sentence_adjudication import adjudicate_joined

    editions = {str(e.id): e for e in Edition.objects.filter(pk__in=[edition_id, other_id])}
    if len(editions) != 2:
        return None
    tally = adjudicate_joined(editions[str(edition_id)], editions[str(other_id)])
    if tally.held:
        raise self.retry(countdown=1800)
    return {"answered": tally.answered, "written": tally.written}


@shared_task(acks_late=True)
def generate_chapter_glosses(run_id):
    from almonium_studio.extras.glosses import run_chapter

    return run_chapter(run_id)


ALIGNMENT_CANDIDATE_MIN_CONFIDENCE = 0.45
CHAPTER_ALIGNMENT_MIN_CONFIDENCE = 0.32
ALIGNMENT_REVIEW_CONFIDENCE = 0.72
ALIGNMENT_MIN_COVERAGE = 0.90
ALIGNMENT_WARNING_CODES = {
    "alignment_ai_uncertain",
    "alignment_chapter_low_confidence",
    "alignment_incomplete",
    "alignment_low_confidence",
}
ALIGNMENT_PROCESSOR_VERSION = f"{__version__}:hierarchical-v1"


@shared_task(bind=True, acks_late=True, max_retries=25)
def analyze_edition_chapters(self, run_id: str) -> None:
    from almonium_studio.difficulty.chapter_analysis import AnalysisBusy, analyze_chapters

    try:
        analyze_chapters(run_id)
    except AnalysisBusy as error:
        # A redelivery after worker loss must outlive the ten-minute lease.
        raise self.retry(exc=error, countdown=30) from error


@shared_task(bind=True, acks_late=True, max_retries=None)
def assess_translation(self, run_id: str) -> None:
    from almonium_studio.translations.translation_cefr import advance

    if (delay := advance(run_id)) is not None:
        raise self.retry(countdown=delay)


@shared_task(bind=True, acks_late=True, max_retries=720)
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


@shared_task(acks_late=True)
def queue_approved_gloss(note_id: str) -> None:
    from almonium_studio.translations.reader_translation import queue_for_approval

    queue_for_approval(note_id)


@shared_task(acks_late=True)
def queue_published_cast(source_id: str, cast_hash: str) -> None:
    from almonium_studio.translations.reader_translation import queue_for_cast

    queue_for_cast(source_id, cast_hash)


@shared_task(acks_late=True)
def translate_reader_notes(run_id: str) -> None:
    from almonium_studio.translations.reader_translation import translate

    translate(run_id)


@shared_task(acks_late=True)
def translate_edition_metadata(run_id: str) -> None:
    from almonium_studio.translations.metadata_translation import run_metadata_translation

    run_metadata_translation(run_id)


@shared_task(acks_late=True)
def produce_edition(run_id: str) -> None:
    """Move a production one step and ask to be called again until it is finished.

    Each call is short unless it mends a chapter: the long jobs a production starts run as
    their own tasks, and this one only looks at where they are.
    """

    from almonium_studio.productions.production import TICK_SECONDS, advance

    if not advance(run_id):
        produce_edition.apply_async((run_id,), countdown=TICK_SECONDS)


@shared_task(acks_late=True)
def translate_edition_on_plan(edition_id: str, tier: str) -> None:
    """Write a parallel translation with direct calls, then queue what follows it."""

    from almonium_studio.translations.ai_translation import run_translation_inline
    from almonium_studio.translations.translation_jobs import continue_after_translation

    run_translation_inline(edition_id, tier=tier)
    continue_after_translation(edition_id)


@shared_task(acks_late=True)
def review_edition_translation(edition_id: str, chapters: list[int] | None = None) -> None:
    from django.conf import settings

    from almonium_studio.translations.translation_review import review_translation

    review_translation(edition_id, chapters=chapters, workers=settings.TRANSLATION_REVIEW_WORKERS)


@shared_task
def run_spend_guard() -> None:
    """Read the ledger for money paid twice and keep the report (spending/spend_guard.py)."""

    from almonium_studio.spending.spend_guard import record_report

    record_report()


@shared_task(acks_late=True)
def adapt_book(run_id: str) -> None:
    from almonium_studio.jobs.heartbeat import heartbeat
    from almonium_studio.levels.book_adaptation import run_book

    # a batch of windows on a plan can run for an hour between saves; the run says it lives
    with heartbeat(run_id):
        run_book(run_id)


@shared_task(acks_late=True)
def enrich_adapted_book(edition_id: str) -> None:
    from almonium_studio.difficulty.chapter_analysis import queue_analysis

    split_edition_sentences(edition_id)
    analyze_edition_lexicon(edition_id)
    queue_analysis(edition_id)


@shared_task(acks_late=True)
def adapt_chapter_pilot(run_id: str) -> None:
    from almonium_studio.levels.adaptation import run_pilot
    from almonium_studio.levels.adaptation_floor import judge_standalone_pilot

    run_pilot(run_id)
    # A staff pilot is evidence only once it is judged blind and audited.
    judge_standalone_pilot(run_id)


@shared_task(acks_late=True)
def modernisation_advice(run_id: str) -> None:
    from almonium_studio.levels.modernisation import run_advice

    run_advice(run_id)


@shared_task(acks_late=True)
def run_floor_probe(run_id: str) -> None:
    from almonium_studio.jobs.heartbeat import heartbeat
    from almonium_studio.levels.adaptation_floor import run_probe

    # a chapter written, judged and audited is several long calls; the probe says it lives,
    # so that silence means its worker stopped (production._left)
    with heartbeat(run_id):
        run_probe(run_id)


@shared_task(acks_late=True)
def audit_edition_fidelity(run_id: str) -> None:
    from almonium_studio.jobs.heartbeat import heartbeat
    from almonium_studio.levels.fidelity_audit import run_edition_audit

    # two auditors over one long chapter are silent for longer than production.STALL; a run
    # taken for dead was queued a second time beside the first and paid twice
    with heartbeat(run_id):
        run_edition_audit(run_id)


@shared_task(acks_late=True)
def reassess_applied_pilot(edition_id: str) -> None:
    from almonium_studio.difficulty.chapter_analysis import queue_analysis

    queue_analysis(edition_id)


@shared_task(acks_late=True)
def project_chapter_analysis(run_id: str) -> None:
    from almonium_studio.difficulty.chapter_projections import refresh_projections

    refresh_projections(run_id)


def _copy_source_to_temporary_file(edition: Edition) -> tuple[Path, str]:
    digest = hashlib.sha256()
    suffix = Path(edition.source_file.name).suffix.lower()
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as temporary:
        with edition.source_file.open("rb") as source:
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(chunk)
                temporary.write(chunk)
        return Path(temporary.name), digest.hexdigest()


@shared_task(bind=True, autoretry_for=(), acks_late=True)
def process_source_edition(self, edition_id: str) -> None:
    edition = Edition.objects.select_related("work", "source_edition").get(id=edition_id)
    temporary_path, source_hash = _copy_source_to_temporary_file(edition)
    cut = ingest_processor_version()
    idempotency_key = f"{edition.id}:{source_hash}:ingest:{cut}"
    run, _ = PipelineRun.objects.get_or_create(
        idempotency_key=idempotency_key,
        defaults={
            "edition": edition,
            "stage": PipelineRun.Stage.INGEST,
            "status": PipelineRun.Status.QUEUED,
            "processor_version": cut,
            "input_hash": source_hash,
        },
    )
    if run.status == PipelineRun.Status.SUCCEEDED:
        temporary_path.unlink(missing_ok=True)
        return

    edition.status = Edition.Status.PROCESSING
    edition.source_sha256 = source_hash
    edition.save(update_fields=["status", "source_sha256", "updated_at"])
    run.status = PipelineRun.Status.RUNNING
    run.started_at = timezone.now()
    run.progress = 5
    run.error = ""
    run.save(update_fields=["status", "started_at", "progress", "error", "updated_at"])
    if edition.work.visibility == edition.work.Visibility.PRIVATE:
        try:
            send_private_import_event(edition, progress=run.progress)
        except Exception:
            logger.exception("Could not report processing state for private import %s", edition.id)

    try:
        artifact = ingest_source(
            temporary_path,
            edition_slug=edition.slug,
            work_slug=edition.work.slug,
            title=edition.title or None,
            author=edition.author or None,
            language=edition.language or None,
            edition_type=edition.edition_type,
            source_edition_slug=edition.source_edition.slug if edition.source_edition else None,
            cefr_level=edition.cefr_level,
        )
        with transaction.atomic():
            adopt_source_metadata(edition, artifact.edition)
            persist_artifact(edition, artifact, run)
            try:
                record_shape(edition, artifact, source_hash, run)
            except Exception:  # a measurement must never fail an ingest
                logger.exception("Could not record the shape of edition %s", edition.id)
            run.status = PipelineRun.Status.SUCCEEDED
            run.progress = 100
            run.finished_at = timezone.now()
            run.summary = {
                "celery_task_id": self.request.id,
                "source_format": source_format(temporary_path),
                "blocks": len(artifact.blocks),
                "warnings": len(artifact.warnings),
            }
            run.save(
                update_fields=[
                    "status",
                    "progress",
                    "finished_at",
                    "summary",
                    "updated_at",
                ]
            )
    except Exception as error:
        edition.status = Edition.Status.FAILED
        edition.save(update_fields=["status", "updated_at"])
        run.status = PipelineRun.Status.FAILED
        run.finished_at = timezone.now()
        run.error = str(error)[:10000]
        run.save(update_fields=["status", "finished_at", "error", "updated_at"])
        if edition.work.visibility == edition.work.Visibility.PRIVATE:
            try:
                send_private_import_event(edition, progress=run.progress, error=run.error)
            except Exception:
                logger.exception("Could not report failure for private import %s", edition.id)
        raise
    finally:
        temporary_path.unlink(missing_ok=True)


def _text_hash(*values: object) -> str:
    digest = hashlib.sha256()
    for value in values:
        digest.update(str(value).encode())
        digest.update(b"\0")
    return digest.hexdigest()


def _edition_content_hash(edition: Edition) -> str:
    return _text_hash(
        *edition.blocks.order_by("chapter__sequence", "sequence").values_list("block_id", "text")
    )


def _alignment_input_hash(source_edition: Edition, target_edition: Edition) -> str:
    return _text_hash(
        source_edition.source_sha256,
        _edition_content_hash(source_edition),
        target_edition.source_sha256,
        _edition_content_hash(target_edition),
        settings.NLP_EMBEDDING_MODEL,
    )


def _finish_normalized_pipeline(edition: Edition) -> None:
    edition.refresh_from_db()
    has_review_items = (
        edition.warnings.exclude(severity=QAWarning.Severity.INFO).filter(resolved_at=None).exists()
    )
    edition.status = (
        Edition.Status.READY
        if edition.work.visibility == Work.Visibility.PRIVATE
        else Edition.Status.REVIEW
        if has_review_items
        else Edition.Status.READY
    )
    edition.save(update_fields=["status", "updated_at"])
    if edition.status != Edition.Status.FAILED:
        from almonium_studio.productions.factory import continue_production

        continue_production(edition)


@shared_task(bind=True, acks_late=True)
def process_book_pipeline(self, edition_id: str) -> None:
    """Ingest a source and continue through the credential-free NLP stages."""

    try:
        process_source_edition.run(edition_id)
        detect_edition_metadata.run(edition_id)
        process_normalized_edition.run(edition_id)
    except Exception:
        logger.exception("Book pipeline failed for edition %s", edition_id)
        raise


DOWNLOAD_RETRIES = 3
DOWNLOAD_RETRY_SECONDS = 120


@shared_task(bind=True, acks_late=True, max_retries=DOWNLOAD_RETRIES)
def download_source_edition(self, edition_id: str, live: bool = False) -> None:
    """Fetch a source ingest's EPUB, attach it, and start the upload pipeline.

    A library that is slow or down this minute is tried again a few times; a
    link that cannot become a book fails the edition at once with the reason.
    Where the request named other free texts of the book (``SourceDownload.fallbacks``),
    the next one is tried before the edition is failed, and the row is rewritten to
    name the text that was stored.

    ``live`` is a reader waiting for the book (``settings.LIVE_QUEUE``): a library gets
    seconds, one that is down is passed over for the next text instead of being waited
    for, and the steps up to readable text stay on the live queue.
    """

    from django.core.files import File

    from almonium_studio.sources.source_download import (
        DownloadRefused,
        DownloadUnavailable,
        download,
    )

    edition = Edition.objects.select_related("source_download").get(id=edition_id)
    record = edition.source_download
    if record.status != SourceDownload.Status.PENDING or edition.source_file:
        return
    live = live or record.live
    record.attempts += 1
    record.save(update_fields=["attempts", "updated_at"])
    candidates = [
        {
            "download_url": record.download_url,
            "source_kind": record.source_kind,
            "source_page_url": record.source_page_url,
        },
        *record.fallbacks,
    ]
    fetched = None
    used = candidates[0]
    said: list[str] = []
    waited_for: DownloadUnavailable | None = None
    for candidate in candidates:
        try:
            fetched = download(candidate["download_url"], candidate["source_kind"], live=live)
            if reason := _unreadable(fetched.path, edition, candidate["download_url"]):
                fetched.path.unlink(missing_ok=True)
                fetched = None
                raise DownloadRefused(reason)
            used = candidate
            break
        except DownloadUnavailable as error:
            # a retry minutes away is no use to a reader; nobody waiting, the library asked
            # for is given its tries before another text takes its place
            if not live:
                waited_for = error
                break
            said.append(str(error))
        except DownloadRefused as error:
            said.append(str(error))
        except Exception as error:
            _fail_download(edition, record, f"The download failed: {error}")
            raise
    if fetched is None and waited_for is not None:
        if self.request.retries < DOWNLOAD_RETRIES:
            record.error = f"{waited_for} Trying again."
            record.save(update_fields=["error", "updated_at"])
            raise self.retry(
                countdown=DOWNLOAD_RETRY_SECONDS * (self.request.retries + 1)
            ) from waited_for
        _fail_download(edition, record, f"{waited_for} Gave up after {record.attempts} tries.")
        return
    if fetched is None:
        _fail_download(edition, record, " ".join(said))
        return
    if used is not candidates[0]:
        logger.warning(
            "Edition %s is made from %s: %s", edition.id, used["download_url"], " ".join(said)
        )

    try:
        with fetched.path.open("rb") as stream, transaction.atomic():
            edition.source_file.save("source.epub", File(stream), save=False)
            edition.save(update_fields=["source_file", "updated_at"])
            record.status = SourceDownload.Status.DOWNLOADED
            record.error = ""
            # the text that was stored, which the shape verdict and the provenance name
            record.download_url = used["download_url"]
            record.source_kind = used["source_kind"]
            record.source_page_url = used["source_page_url"]
            record.final_url = fetched.final_url
            record.size_bytes = fetched.size
            record.downloaded_at = timezone.now()
            record.save(
                update_fields=[
                    "status",
                    "error",
                    "download_url",
                    "source_kind",
                    "source_page_url",
                    "final_url",
                    "size_bytes",
                    "downloaded_at",
                    "updated_at",
                ]
            )
            transaction.on_commit(lambda: _queue_book_pipeline(edition_id, live=live))
    finally:
        fetched.path.unlink(missing_ok=True)


def queue_source_download(edition_id: str, *, live: bool) -> None:
    """Queue a source ingest's fetch: beside the reader who waits for it, or with the rest."""

    if live:
        download_source_edition.apply_async(
            (edition_id,), {"live": True}, queue=settings.LIVE_QUEUE
        )
    else:
        download_source_edition.delay(edition_id)


def _queue_book_pipeline(edition_id: str, *, live: bool) -> None:
    # the pipeline queues the word lists and the text checks itself, on the ordinary
    # queue, so a second reader's book is not kept waiting for the first one's
    if live:
        process_book_pipeline.apply_async((edition_id,), queue=settings.LIVE_QUEUE)
    else:
        process_book_pipeline.delay(edition_id)


def _unreadable(path: Path, edition: Edition, download_url: str) -> str | None:
    """Why a fetched file cannot be a book, or None; the catalogue is told to rank it down."""

    from almonium_studio.sources.source_shape import report_shape, unreadable_file

    reason = unreadable_file(path, title=edition.title, language=edition.language)
    if reason:
        report_shape(download_url, "suspect")
    return reason


def _fail_download(edition: Edition, record: SourceDownload, reason: str) -> None:
    with transaction.atomic():
        record.status = SourceDownload.Status.FAILED
        record.error = reason[:10000]
        record.save(update_fields=["status", "error", "updated_at"])
        edition.status = Edition.Status.FAILED
        edition.save(update_fields=["status", "updated_at"])
    logger.warning("Download for edition %s failed: %s", edition.id, reason)


def retry_source_download(edition: Edition) -> bool:
    """Queue a failed download again; whether there was one to queue."""

    record = getattr(edition, "source_download", None)
    if record is None or edition.source_file or record.status != SourceDownload.Status.FAILED:
        return False
    with transaction.atomic():
        record.status = SourceDownload.Status.PENDING
        record.error = ""
        record.save(update_fields=["status", "error", "updated_at"])
        edition.status = Edition.Status.QUEUED
        edition.save(update_fields=["status", "updated_at"])
        transaction.on_commit(lambda: download_source_edition.delay(str(edition.id)))
    return True


@shared_task(bind=True, acks_late=True)
def detect_edition_metadata(self, edition_id: str, *, rerun: bool = False) -> None:
    """Propose bibliographic metadata for a fresh upload; tell a private owner.

    Best effort: a book with header-only metadata is still a readable book, so
    a failure here is logged and the pipeline continues. ``rerun`` is an
    editor asking for the stage again on an already-imported book.
    """

    try:
        detect_metadata(edition_id, rerun=rerun)
    except Exception:
        logger.exception("Metadata detection failed for edition %s", edition_id)
        return
    edition = Edition.objects.select_related("work").get(id=edition_id)
    # Its title and author are known now: ask what English the work was written in, so the
    # text's own spelling can be held against it before the import is called ready.
    try:
        learn_variety(edition)
    except Exception:
        logger.exception("Could not learn the variety of edition %s", edition.id)
    if edition.work.visibility != Work.Visibility.PRIVATE:
        return
    try:
        send_private_import_event(edition, progress=40)
    except Exception:
        logger.exception("Could not report detected metadata for private import %s", edition.id)


@shared_task(bind=True, acks_late=True)
def process_normalized_edition(self, edition_id: str) -> None:
    """Split sentences and apply cheap QA gates."""

    from almonium_studio.sources import source_check

    edition = Edition.objects.select_related("work", "source_edition").get(id=edition_id)
    edition.status = Edition.Status.PROCESSING
    edition.save(update_fields=["status", "updated_at"])
    try:
        split_edition_sentences.run(edition_id)
        # An original spelled the other way than it was written is a review item, and the
        # status below is decided by the review items there are; the lexical step that
        # counts spelling for everything else runs after it.
        if edition.edition_type == Edition.EditionType.ORIGINAL:
            try:
                measure_spelling(edition)
            except Exception:
                logger.exception("Could not measure the spelling of edition %s", edition.id)
        _finish_normalized_pipeline(edition)
        edition.refresh_from_db()
        if publishes_as_arrived(edition):
            # the reader is waiting: on the shelf first, the word lists and checks after
            try:
                publish_edition.run(edition_id)
            except Exception:
                # the publish run keeps the reason, and the ingest's status reports it
                logger.exception("Could not shelve live edition %s as it arrived", edition.id)
        for task, label in (
            (analyze_edition_lexicon, "lexical enrichment"),
            (analyze_edition_source_quality, "source-text QA"),
        ):
            try:
                task.delay(edition_id)
            except Exception:
                logger.exception("Could not queue %s for edition %s", label, edition.id)
        edition.refresh_from_db()
        if source_check.applies(edition):
            try:
                source_check.queue_check(edition)
            except Exception:
                logger.exception("Could not queue the source check of edition %s", edition.id)
        if edition.work.visibility == Work.Visibility.PRIVATE:
            try:
                send_private_import_event(edition, progress=100)
            except Exception:
                logger.exception("Could not report completion for private import %s", edition.id)
    except Exception as error:
        edition.status = Edition.Status.FAILED
        edition.save(update_fields=["status", "updated_at"])
        if edition.work.visibility == Work.Visibility.PRIVATE:
            try:
                send_private_import_event(edition, progress=0, error=str(error)[:10000])
            except Exception:
                logger.exception("Could not report NLP failure for private import %s", edition.id)
        raise


# What an unadapted original is filed under until its level is judged: of 110 originals the
# difficulty judges read by November 2026, 109 came out C1. Sent with ``levelProvisional``,
# so the product says "not rated yet" rather than showing it as a verdict.
PROVISIONAL_LEVEL = "C1"


def publishes_as_arrived(edition: Edition) -> bool:
    """Whether this edition goes to the shelf before its level is judged.

    A text a reader asked for and waited for (``SourceDownload.live``) does, for as long as
    it has no level: text warnings do not hold it and it carries a provisional level. Once
    a level is set it is published like any other edition.
    """

    if edition.reader_supplements is not None:
        return edition.reader_supplements["provisional_level"]
    download = getattr(edition, "source_download", None)
    return (
        download is not None
        and download.live
        and edition.cefr_level is None
        and edition.source_edition_id is None
    )


def publication_blocker(edition: Edition, *, allow_unpublished_source: bool = False) -> str:
    """Why this edition cannot go to Almonium right now, or an empty string.

    The web layer asks before queueing so the editor sees the reason instead of
    a "queued" notice that leads nowhere; the task asks again because the
    edition may have changed in the meantime.
    """

    if edition.work.visibility != edition.work.Visibility.PUBLIC:
        return "Private imports cannot be published to the public catalog"
    as_arrived = publishes_as_arrived(edition)
    publishable = {Edition.Status.READY, Edition.Status.PUBLISHED}
    if as_arrived:
        publishable.add(Edition.Status.REVIEW)
    if edition.status not in publishable:
        return "Only ready editions can be published."
    if edition.reader_supplements is None:
        from almonium_studio.levels.adaptation_quality import adaptation_blocker

        if blocker := adaptation_blocker(edition):
            return blocker
    from almonium_studio.translations.translation_gate import translation_blocker

    if blocker := translation_blocker(edition):
        return blocker
    if has_provisional_slug(edition) or not edition.title or not edition.author:
        return "Confirm the detected metadata before publication."
    if edition.cefr_level is None and not as_arrived:
        return "A CEFR level is required before publication."
    if edition.work.publication_year is None:
        return "A publication year is required before publication."
    if (
        not allow_unpublished_source
        and edition.source_edition_id
        and edition.source_edition.status != Edition.Status.PUBLISHED
    ):
        return "Publish the source edition first: " + edition.source_edition.slug + "."
    if edition.reader_supplements is not None:
        # The publishing environment reviewed this reader snapshot already.
        return "" if edition.blocks.exists() else "The edition has no text."
    spacy_model = settings.NLP_SPACY_MODELS.get(edition.language, "blank")
    sentence_input_hash = _text_hash(
        edition.source_sha256,
        edition.language,
        spacy_model,
        _edition_content_hash(edition),
    )
    valid_sentence_hashes = [sentence_input_hash]
    if not edition.block_revisions.exists():
        valid_sentence_hashes.append(
            _text_hash(edition.source_sha256, edition.language, spacy_model)
        )
    if not edition.pipeline_runs.filter(
        stage=PipelineRun.Stage.SENTENCES,
        status=PipelineRun.Status.SUCCEEDED,
        input_hash__in=valid_sentence_hashes,
    ).exists():
        return "Current sentence splitting must succeed before publication."
    if edition.is_parallel_translation:
        from almonium_studio.translations.metadata_translation import title_page_current

        if not title_page_current(edition):
            return "Translate the title, author and blurb from the source before publication."
    if edition.source_edition_id:
        from almonium_studio.alignment.parallel_content import inherited_pairs

        if not inherited_pairs(edition, edition.source_edition):
            return "Inherited source block groups must be complete before publication."
    # A standalone edition's inferred alignment is an editorial aid built on
    # demand; no reader surface depends on it, so it never gates publication.
    return ""


def publication_input_hash(edition: Edition) -> str:
    """Everything the product API is told about an edition, in one key."""

    described = publication_description_hash(edition)
    vocabulary = vocabulary_profile(edition)
    spelling = published_spelling(edition)
    # an edition whose words are not counted yet, or whose spelling is not measured or says
    # nothing, keeps the key it was published under
    parts = [described]
    if vocabulary:
        parts.append(json.dumps(vocabulary, sort_keys=True))
    if spelling:
        parts.append(f"spelling:{spelling}")
    if spelling_updated(edition):
        parts.append("spelling-updated")
    return described if len(parts) == 1 else _text_hash(*parts)


def publication_description_hash(edition: Edition) -> str:
    """The same without the word counts and the spelling, which nobody edits: what a person
    decided."""

    return _text_hash(
        edition.source_sha256,
        edition.slug,
        edition.work.slug,
        edition.title,
        edition.author,
        edition.public_description,
        edition.work.original_language,
        edition.language,
        edition.edition_type,
        edition.source_edition.slug if edition.source_edition else None,
        edition.translator,
        edition.work.publication_year,
        edition.work.cover_url,
        edition.work.adapts_to,
        edition.cefr_level,
        edition.word_count,
    )


def publication_stale(edition: Edition) -> bool:
    """Whether Almonium serves older metadata than this published edition holds.

    A title, author or level corrected after publication stays here until the
    edition is published again; the publish run is keyed by what was sent, so
    a publish history with no successful run for the current key is exactly
    that gap. An edition with no publish history at all was not published
    from here, and nothing here says what Almonium has for it.
    """

    if edition.status != Edition.Status.PUBLISHED:
        return False
    runs = edition.pipeline_runs.filter(
        stage=PipelineRun.Stage.PUBLISH, status=PipelineRun.Status.SUCCEEDED
    )
    return runs.exists() and not runs.filter(input_hash=publication_input_hash(edition)).exists()


def queue_cover_choice(edition: Edition) -> None:
    """A published public work gets its cover looked for, where the judge's plan is signed in.

    A reader's own upload has no place on the shelf and no Commons page; its cover comes from
    the file itself. Queuing must never fail the publication it follows.
    """

    from almonium_studio.extras import covers

    if edition.work.owner_id is not None:
        return
    try:
        if covers.judge_here():
            choose_work_cover.delay(edition.work.slug)
    except Exception:  # noqa: BLE001 - the book is published either way
        logger.exception("Could not queue the cover choice for %s", edition.work.slug)


@shared_task(acks_late=True)
def choose_work_cover(work_slug: str) -> None:
    """Choose a work's cover if Almonium has none decided for it yet.

    A work already decided is left alone: its other editions' publications must not look
    again. A held call leaves the work pending for the next publication or choose_covers.
    """

    from almonium_studio.extras import covers

    try:
        if work_slug not in covers.pending():
            return
        said = covers.choose_cover(work_slug)
    except covers.Held as held:
        logger.info("Cover choice for %s held: %s", work_slug, held)
        return
    logger.info("Cover for %s: %s %s", work_slug, said["status"], said["reason"][:200])


@shared_task(bind=True, acks_late=True, max_retries=None)
def resolve_passage(self, key):
    from django.db import OperationalError

    from almonium_studio.dictionary.passage_resolution import advance
    from almonium_studio.dictionary.sense_candidates import DictionaryAway

    try:
        delay = advance(key)
    except (OperationalError, DictionaryAway) as error:
        # the database or the dictionary is away for a moment; the passage is asked again
        raise self.retry(exc=error, countdown=10) from error
    if delay is not None:
        raise self.retry(countdown=delay)


@shared_task(acks_late=True)
def recheck_book_gaps():
    from almonium_studio.dictionary.book_gap_rechecks import run

    run()


@shared_task(bind=True, acks_late=True, max_retries=None)
def resolve_book_chapter(self, run_id):
    from django.db import OperationalError

    from almonium_studio.dictionary.book_senses import advance
    from almonium_studio.dictionary.sense_candidates import DictionaryAway

    try:
        delay = advance(run_id)
    except (OperationalError, DictionaryAway) as exc:
        # the database or the dictionary is away for a moment; the chapter is not failed for it
        raise self.retry(exc=exc, countdown=60) from exc
    except Exception as exc:
        PipelineRun.objects.filter(pk=run_id, status__in=["queued", "running"]).update(
            status=PipelineRun.Status.FAILED, error=str(exc)[:2000], finished_at=timezone.now()
        )
        raise
    if delay is not None:
        raise self.retry(countdown=delay)


@shared_task(acks_late=True)
def build_book_examples(edition_id: str) -> int:
    """Choose the edition's candidate example sentences: free rules, no model call."""

    from almonium_studio.dictionary import book_examples

    edition = Edition.objects.select_related("work").get(id=edition_id)
    return book_examples.build(edition)


def queue_book_examples(edition: Edition) -> None:
    """A published book's sentences become candidates for the dictionary's examples.

    Which meaning each one shows is asked later, by ``manage.py book_examples --tag``
    (``docs/BOOK_EXAMPLES.md``). Queuing must never fail the publication it follows.
    """

    try:
        build_book_examples.delay(str(edition.id))
    except Exception:  # noqa: BLE001 - the book is published either way
        logger.exception("Could not queue the example sentences of %s", edition.slug)


@shared_task(acks_late=True)
def publish_edition(edition_id: str) -> None:
    edition = Edition.objects.select_related("work", "source_edition").get(id=edition_id)
    blocked = publication_blocker(edition)
    if blocked:
        raise ValueError(blocked)
    as_arrived = publishes_as_arrived(edition)
    # an edition that arrived in a bundle was never through the lexical step here
    try:
        measure_spelling(edition)
    except Exception:
        logger.exception("Could not measure the spelling of edition %s", edition.id)
    input_hash = publication_input_hash(edition)
    run, _ = PipelineRun.objects.get_or_create(
        idempotency_key=f"{edition.id}:{input_hash}:publish:almonium-v2",
        defaults={
            "edition": edition,
            "stage": PipelineRun.Stage.PUBLISH,
            "processor_version": __version__,
            "input_hash": input_hash,
        },
    )
    if run.status == PipelineRun.Status.SUCCEEDED:
        return
    run.status = PipelineRun.Status.RUNNING
    run.started_at = timezone.now()
    run.error = ""
    run.save(update_fields=["status", "started_at", "error", "updated_at"])
    try:
        book_id = publish_to_almonium(edition)
        edition.published_book_id = book_id
        edition.status = Edition.Status.PUBLISHED
        edition.published_at = timezone.now()
        edition.keep_unpublished = False
        edition.save(
            update_fields=[
                "published_book_id",
                "status",
                "published_at",
                "keep_unpublished",
                "updated_at",
            ]
        )
        run.status = PipelineRun.Status.SUCCEEDED
        run.progress = 100
        run.finished_at = timezone.now()
        # sent with a stand-in level: once the level is judged this publication is redone by
        # itself (release_state.publish_ready_automatically)
        run.summary = {
            "almonium_book_id": book_id,
            "as_arrived": as_arrived,
            "description_hash": publication_description_hash(edition),
        }
        run.save(update_fields=["status", "progress", "finished_at", "summary", "updated_at"])
        queue_cover_choice(edition)
        queue_book_examples(edition)
    except Exception as error:
        run.status = PipelineRun.Status.FAILED
        run.finished_at = timezone.now()
        run.error = str(error)[:10000]
        # a refusal is Almonium's verdict on the work, not a transport failure, and the
        # editor reads its reason as Almonium wrote it
        run.summary = {"refused": error.reason} if isinstance(error, PublicationRefused) else {}
        run.save(update_fields=["status", "finished_at", "error", "summary", "updated_at"])
        raise


@shared_task
def promote_edition(run_id: str, *, publish: bool = False) -> None:
    """Carry an edition to another environment and record what happened.

    The run was created by the view so the page shows it as queued at once;
    the bundle is built here, off the request, and the target is asked what
    it runs before anything is sent, so a stale deployment refuses cleanly
    instead of half-reading a newer bundle.
    """

    run = PipelineRun.objects.select_related("edition__work", "edition__source_edition").get(
        id=run_id
    )
    edition = run.edition
    run.status = PipelineRun.Status.RUNNING
    run.started_at = timezone.now()
    run.error = ""
    run.save(update_fields=["status", "started_at", "error", "updated_at"])
    try:
        target = promotion_target(run.summary.get("target"))
        if target is None:
            raise PromotionError(
                f"No promotion target named {run.summary.get('target')!r} is configured here."
            )
        bundle = export_bundle(edition)
        digest = bundle_hash(bundle)
        run.input_hash = digest
        run.save(update_fields=["input_hash", "updated_at"])
        client = PromotionClient(target)
        remote = client.capabilities([item.slug for item in promotion_chain(edition)])
        problem = compatibility_problem(remote)
        if problem:
            raise PromotionError(problem)
        result = client.push(bundle, file_name=f"{edition.slug}.zip", publish=publish)
        run.summary = {
            **run.summary,
            "bundle_hash": digest,
            "bundle_bytes": len(bundle),
            "target_version": remote.get("processor_version"),
            "result": result,
        }
        run.status = PipelineRun.Status.SUCCEEDED
        run.progress = 100
        run.finished_at = timezone.now()
        run.save(update_fields=["status", "progress", "finished_at", "summary", "updated_at"])
    except Exception as error:
        run.status = PipelineRun.Status.FAILED
        run.finished_at = timezone.now()
        run.error = str(error)[:10000]
        run.save(update_fields=["status", "finished_at", "error", "updated_at"])
        raise


@shared_task
def sync_peers_now() -> list[str]:
    """One sync pass over every peer, as the dashboard's button asks (publishing/sync.py)."""

    from almonium_studio.publishing.sync import sync_all

    return [f"{run.peer}: {run.status}" for run in sync_all()]


@shared_task
def publish_ready_editions() -> dict:
    """Queue publication for every ready/stale public edition in the background."""

    from almonium_studio.publishing.release_state import (
        editions_to_publish,
        queue_bulk_publications,
    )

    queued = queue_bulk_publications(editions_to_publish())
    return {"queued": [edition.slug for edition in queued]}


@shared_task
def pull_from_target(target_name: str, slugs: list[str]) -> dict:
    """Pull edition bundles from a promotion target and import them here in the background."""

    from almonium_studio.publishing.promotion import (
        import_bundle,
        source_compatibility_problem,
    )

    target = promotion_target(target_name)
    if target is None:
        raise PromotionError(f"No promotion target named {target_name!r} is configured here.")
    client = PromotionClient(target)
    listing = client.exports()
    problem = source_compatibility_problem(listing)
    if problem:
        raise PromotionError(problem)
    imported: list[str] = []
    skipped: list[str] = []
    for slug in dict.fromkeys(slugs):
        bundle = client.pull(slug)
        result = import_bundle(bundle, origin=listing.get("origin"))
        imported.extend(result["imported"])
        skipped.extend(result["skipped"])
    return {"target": target_name, "imported": imported, "skipped": skipped}


@shared_task(
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_kwargs={"max_retries": 5},
)
def withdraw_edition(
    edition_id: str, *, reason: str, notes: str = "", actor_id: int | None = None
) -> None:
    """Take a published edition off Almonium, then purge what it left here.

    The product API goes first. It stops serving the book while keeping every
    reader's progress and favourites, so a withdrawal is reversible for the
    reader even though the text here is not. Only once it confirms does the
    content go, because the API reads our blocks live: purging first would
    leave a live catalogue entry whose text endpoint fails.
    """

    edition = Edition.objects.select_related("work").get(id=edition_id)
    blocked = removal_blocker(edition)
    if blocked:
        raise ValueError(blocked)
    withdraw_from_almonium(edition)
    actor = None
    if actor_id is not None:
        actor = get_user_model().objects.filter(pk=actor_id).first()
    purge_edition(edition, reason=reason, notes=notes, actor=actor, withdrawn=True)
    logger.info("Withdrew and purged edition %s (%s)", edition_id, reason)


def unpublish_blocker(edition: Edition) -> str:
    """Why this edition cannot be taken off Almonium while it stays here, or an empty string."""

    if edition.status != Edition.Status.PUBLISHED:
        return "Only a published edition can be unpublished."
    dependants = edition.derived_editions.filter(status=Edition.Status.PUBLISHED)
    if dependants.exists():
        slugs = ", ".join(dependants.order_by("slug").values_list("slug", flat=True))
        return f"Unpublish the editions generated from it first: {slugs}."
    return ""


@shared_task(
    autoretry_for=(PublicationError,),
    retry_backoff=True,
    retry_kwargs={"max_retries": 5},
)
def unpublish_edition(edition_id: str) -> None:
    """Take a published edition off Almonium and keep it here, ready to publish again.

    The product API stops serving the book and keeps every reader's progress,
    as for a removal; unlike a removal, the text, its review and its history
    stay, so a replacement edition can take its place without losing this one.
    """

    edition = Edition.objects.select_related("work").get(id=edition_id)
    if blocked := unpublish_blocker(edition):
        raise ValueError(blocked)
    withdraw_from_almonium(edition)
    # a person took it down: the automatic publication of ready editions leaves it alone
    Edition.objects.filter(id=edition.id).update(
        status=Edition.Status.READY, keep_unpublished=True, updated_at=timezone.now()
    )
    logger.info("Unpublished edition %s; it stays here as ready", edition_id)


@shared_task(
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_kwargs={"max_retries": 5},
)
def report_private_import_available(edition_id: str) -> None:
    edition = Edition.objects.select_related("work").get(id=edition_id)
    if edition.work.visibility != edition.work.Visibility.PRIVATE:
        raise ValueError("Only private imports have owner availability callbacks.")
    if edition.status != Edition.Status.READY or not edition.blocks.exists():
        raise ValueError("Only private imports with available content can be released.")
    send_private_import_event(edition, progress=100)


@shared_task(acks_late=True)
def split_edition_sentences(edition_id: str) -> None:
    edition = Edition.objects.get(id=edition_id)
    spacy_model = settings.NLP_SPACY_MODELS.get(edition.language, "blank")
    input_hash = _text_hash(
        edition.source_sha256,
        edition.language,
        spacy_model,
        _edition_content_hash(edition),
    )
    run, _ = PipelineRun.objects.get_or_create(
        idempotency_key=f"{edition.id}:{input_hash}:sentences:{__version__}",
        defaults={
            "edition": edition,
            "stage": PipelineRun.Stage.SENTENCES,
            "processor_version": __version__,
            "input_hash": input_hash,
        },
    )
    if run.status == PipelineRun.Status.SUCCEEDED:
        return

    run.status = PipelineRun.Status.RUNNING
    run.started_at = timezone.now()
    run.error = ""
    run.save(update_fields=["status", "started_at", "error", "updated_at"])
    try:
        blocks = list(edition.blocks.exclude(text=""))
        sentence_count = 0
        updated_at = timezone.now()
        for block in blocks:
            offset = 0
            found = []
            for sentence in split_sentences(block.text, edition.language):
                start = block.text.find(sentence, offset)
                if start < 0:
                    start = offset
                end = start + len(sentence)
                found.append({"start": start, "end": end})
                offset = end
            # spaCy gives a lone «, » or dialogue dash a sentence of its own (14% of French
            # sentences): each joins the sentence it belongs to (processing/punctuation.py).
            spans = [
                {"id": f"{block.block_id}.s{sequence}", **span}
                for sequence, span in enumerate(
                    fold_punctuation(block.text, found, edition.language), start=1
                )
            ]
            sentence_count += len(spans)
            block.sentences = spans
            block.updated_at = updated_at
        ContentBlock.objects.bulk_update(blocks, ["sentences", "updated_at"], batch_size=1000)
        run.status = PipelineRun.Status.SUCCEEDED
        run.progress = 100
        run.finished_at = timezone.now()
        run.summary = {
            "blocks": len(blocks),
            "sentences": sentence_count,
            "spacy_model": spacy_model,
        }
        run.save(update_fields=["status", "progress", "finished_at", "summary", "updated_at"])
    except Exception as error:
        run.status = PipelineRun.Status.FAILED
        run.finished_at = timezone.now()
        run.error = str(error)[:10000]
        run.save(update_fields=["status", "finished_at", "error", "updated_at"])
        raise
    # The sentences are final: align this edition with its original (or, for an original,
    # every edition made from it). Its own queue and worker; never a reason to fail here.
    try:
        from almonium_studio.alignment.sentence_alignment_queue import queue_for

        queue_for(edition)
    except Exception:
        logger.exception("Could not queue sentence alignment for edition %s", edition.id)


@shared_task(acks_late=True)
def analyze_edition_lexicon(edition_id: str) -> None:
    """Persist non-blocking lexical artifacts for any normalized edition."""

    edition = Edition.objects.get(id=edition_id)
    from almonium_studio.dictionary.public_vocabulary import lexical_input_hash

    # Its spelling is counted here because this step follows every change of text; it needs
    # no lemmatizer, and a fault in it must not cost the edition its word counts.
    try:
        measure_spelling(edition)
    except Exception:
        logger.exception("Could not measure the spelling of edition %s", edition.id)
    try:
        runtime_signature = lexical_runtime_signature(edition.language)
    except LexicalModelUnavailable as error:
        _record_unanalyzable_lexicon(edition, error)
        return
    input_hash = lexical_input_hash(edition, runtime_signature)
    idempotency_key = f"{edition.id}:{input_hash}:lexical:{LEXICAL_PROCESSOR_VERSION}"
    run, _ = PipelineRun.objects.get_or_create(
        idempotency_key=idempotency_key,
        defaults={
            "edition": edition,
            "stage": PipelineRun.Stage.LEXICAL,
            "processor_version": LEXICAL_PROCESSOR_VERSION,
            "input_hash": input_hash,
        },
    )
    # The word counts have a version of their own: counting them differently must not
    # retire the useful words a reader is being served.
    versions = {
        EditionArtifact.Kind.LEXICAL_PROFILE: (LEXICAL_PROCESSOR_VERSION, LEXICAL_SCHEMA_VERSION),
        EditionArtifact.Kind.USEFUL_WORDS: (LEXICAL_PROCESSOR_VERSION, LEXICAL_SCHEMA_VERSION),
        EditionArtifact.Kind.WORD_COUNTS: (WORD_COUNTS_VERSION, WORD_COUNTS_SCHEMA_VERSION),
    }
    results = edition.artifacts.filter(kind__in=versions)
    of_this_text = Q()
    for kind, (version, _) in versions.items():
        of_this_text |= Q(kind=kind, processor_version=version, input_hash=input_hash)
    if run.status == PipelineRun.Status.SUCCEEDED and set(
        results.filter(of_this_text).values_list("kind", flat=True)
    ) == set(versions):
        with transaction.atomic():
            results.filter(is_current=True).exclude(of_this_text).update(is_current=False)
            results.filter(of_this_text, is_current=False).update(is_current=True)
        _announce_word_counts(edition)
        return

    run.status = PipelineRun.Status.RUNNING
    run.started_at = timezone.now()
    run.progress = 10
    run.error = ""
    run.save(update_fields=["status", "started_at", "progress", "error", "updated_at"])
    try:
        blocks = [
            LexicalBlock(
                block_id=block.block_id,
                chapter=block.chapter.sequence,
                text=block.text,
            )
            for block in edition.blocks.exclude(text="")
            .select_related("chapter")
            .order_by("chapter__sequence", "sequence")
        ]
        profile, useful_words, tally = analyze_lexicon(blocks, edition.language)
        payloads = {
            EditionArtifact.Kind.LEXICAL_PROFILE: profile,
            EditionArtifact.Kind.USEFUL_WORDS: useful_words,
            EditionArtifact.Kind.WORD_COUNTS: count_words(tally),
        }
        with transaction.atomic():
            results.filter(is_current=True).update(is_current=False)
            for kind, payload in payloads.items():
                version, schema_version = versions[kind]
                EditionArtifact.objects.update_or_create(
                    edition=edition,
                    kind=kind,
                    input_hash=input_hash,
                    processor_version=version,
                    defaults={
                        "pipeline_run": run,
                        "schema_version": schema_version,
                        "payload": payload,
                        "is_current": True,
                    },
                )
            run.status = PipelineRun.Status.SUCCEEDED
            run.progress = 100
            run.finished_at = timezone.now()
            run.summary = {
                "total_tokens": profile["total_tokens"],
                "distinct_lemmas": profile["distinct_lemmas"],
                "useful_words": len(useful_words["words"]),
                "runtime": runtime_signature,
            }
            run.save(
                update_fields=[
                    "status",
                    "progress",
                    "finished_at",
                    "summary",
                    "updated_at",
                ]
            )
    except Exception as error:
        run.status = PipelineRun.Status.FAILED
        run.finished_at = timezone.now()
        run.error = str(error)[:10000]
        run.save(update_fields=["status", "finished_at", "error", "updated_at"])
        raise
    _announce_word_counts(edition)


def _announce_word_counts(edition: Edition) -> None:
    """Tell Almonium the word counts and the spelling of a book that is already on its shelf.

    A live book is published before its words are counted, and a backfill counts books
    published long ago. The edition is sent again only when what was measured is all
    Almonium lacks: where an editor's correction waits for "Update in Almonium", so does this.
    """

    if edition.status != Edition.Status.PUBLISHED or not publication_stale(edition):
        return
    sent = (
        edition.pipeline_runs.filter(
            stage=PipelineRun.Stage.PUBLISH, status=PipelineRun.Status.SUCCEEDED
        )
        .order_by("-finished_at")
        .first()
    )
    # a run from before the counts existed was keyed by the description alone
    if (sent.summary or {}).get("description_hash", sent.input_hash) != (
        publication_description_hash(edition)
    ) or publication_blocker(edition):
        return
    try:
        publish_edition.delay(str(edition.id))
    except Exception:
        logger.exception("Could not queue the word counts of edition %s", edition.id)


def _record_unanalyzable_lexicon(edition: Edition, error: Exception) -> None:
    """Record the missing lemmatizer instead of retrying or guessing at words."""

    run, _ = PipelineRun.objects.get_or_create(
        idempotency_key=f"{edition.id}:unavailable:lexical:{LEXICAL_PROCESSOR_VERSION}",
        defaults={
            "edition": edition,
            "stage": PipelineRun.Stage.LEXICAL,
            "processor_version": LEXICAL_PROCESSOR_VERSION,
            "input_hash": "",
        },
    )
    run.status = PipelineRun.Status.CANCELLED
    run.finished_at = timezone.now()
    run.error = str(error)[:10000]
    run.save(update_fields=["status", "finished_at", "error", "updated_at"])
    logger.warning("Skipped lexical analysis for edition %s: %s", edition.id, error)


CHECK_AGAIN_SECONDS = 60
PLAN_AGAIN_SECONDS = 900


@shared_task(bind=True, acks_late=True, max_retries=None)
def check_source_text(self, run_id: str) -> None:
    """Take what is not the author's out of a fresh book (source_check).

    The book's other jobs measure the text this one changes, so it waits for them; a plan
    that is used up or paused is asked again later.
    """

    from almonium_studio.sources import source_check
    from almonium_studio.sources.text_cleanup import busy

    run = PipelineRun.objects.select_related("edition__work").get(pk=run_id)
    if run.status == PipelineRun.Status.SUCCEEDED:
        return
    if busy(run.edition.work_id, but=run):
        raise self.retry(countdown=CHECK_AGAIN_SECONDS)
    run.status, run.started_at = PipelineRun.Status.RUNNING, timezone.now()
    run.save(update_fields=["status", "started_at", "updated_at"])
    try:
        answer = source_check.ask(run)
        if answer is not None:
            source_check.act(run, answer)
            return
    except Exception as error:
        run.status, run.error = PipelineRun.Status.FAILED, str(error)[:10000]
        run.save(update_fields=["status", "error", "updated_at"])
        raise
    run.status = PipelineRun.Status.QUEUED
    run.save(update_fields=["status", "updated_at"])
    raise self.retry(countdown=PLAN_AGAIN_SECONDS)


@shared_task(acks_late=True)
def analyze_edition_source_quality(edition_id: str) -> None:
    """Persist conservative source-text findings without editing content."""

    edition = Edition.objects.get(id=edition_id)
    content_hash = _edition_content_hash(edition)
    wordfreq_version = importlib.metadata.version("wordfreq")
    input_hash = _text_hash(
        content_hash,
        edition.language,
        wordfreq_version,
        SOURCE_QA_PROCESSOR_VERSION,
    )
    idempotency_key = f"{edition.id}:{input_hash}:source-qa:{SOURCE_QA_PROCESSOR_VERSION}"
    run, _ = PipelineRun.objects.get_or_create(
        idempotency_key=idempotency_key,
        defaults={
            "edition": edition,
            "stage": PipelineRun.Stage.SOURCE_QA,
            "processor_version": SOURCE_QA_PROCESSOR_VERSION,
            "input_hash": input_hash,
        },
    )
    existing_artifact = edition.artifacts.filter(
        kind=EditionArtifact.Kind.SOURCE_QA,
        input_hash=input_hash,
        processor_version=SOURCE_QA_PROCESSOR_VERSION,
    ).first()
    if run.status == PipelineRun.Status.SUCCEEDED and existing_artifact:
        with transaction.atomic():
            edition.artifacts.filter(
                kind=EditionArtifact.Kind.SOURCE_QA,
                is_current=True,
            ).update(is_current=False)
            existing_artifact.is_current = True
            existing_artifact.save(update_fields=["is_current", "updated_at"])
            # Only this scan's own findings: an audit's or a translation review's findings
            # belong to their own run and outlive a rescan of the text.
            edition.text_quality_findings.filter(status=TextQualityFinding.Status.OPEN).exclude(
                input_hash=input_hash
            ).exclude(code__startswith="fidelity_").update(
                status=TextQualityFinding.Status.SUPERSEDED
            )
        return

    run.status = PipelineRun.Status.RUNNING
    run.started_at = timezone.now()
    run.progress = 10
    run.error = ""
    run.save(update_fields=["status", "started_at", "progress", "error", "updated_at"])
    try:
        blocks = [
            SourceQABlock(
                id=str(block.id),
                block_id=block.block_id,
                chapter=block.chapter.sequence,
                text=block.text,
            )
            for block in edition.blocks.exclude(text="")
            .select_related("chapter")
            .order_by("chapter__sequence", "sequence")
        ]
        findings = analyze_source_quality(blocks, edition.language)
        payload = {
            "schema_version": SOURCE_QA_SCHEMA_VERSION,
            "language": edition.language,
            "processor_version": SOURCE_QA_PROCESSOR_VERSION,
            "wordfreq_version": wordfreq_version,
            "finding_count": len(findings),
            "findings": [finding.payload() for finding in findings],
        }
        with transaction.atomic():
            edition.artifacts.filter(
                kind=EditionArtifact.Kind.SOURCE_QA,
                is_current=True,
            ).update(is_current=False)
            artifact, _ = EditionArtifact.objects.update_or_create(
                edition=edition,
                kind=EditionArtifact.Kind.SOURCE_QA,
                input_hash=input_hash,
                processor_version=SOURCE_QA_PROCESSOR_VERSION,
                defaults={
                    "pipeline_run": run,
                    "schema_version": SOURCE_QA_SCHEMA_VERSION,
                    "payload": payload,
                    "is_current": True,
                },
            )
            # Only this scan's own findings: an audit's or a translation review's findings
            # belong to their own run and outlive a rescan of the text.
            edition.text_quality_findings.filter(status=TextQualityFinding.Status.OPEN).exclude(
                input_hash=input_hash
            ).exclude(code__startswith="fidelity_").update(
                status=TextQualityFinding.Status.SUPERSEDED
            )
            blocks_by_id = {block.id: block for block in edition.blocks.all()}
            for finding in findings:
                TextQualityFinding.objects.update_or_create(
                    edition=edition,
                    input_hash=input_hash,
                    fingerprint=finding.fingerprint(),
                    defaults={
                        "pipeline_run": run,
                        "artifact": artifact,
                        "block": blocks_by_id.get(uuid.UUID(finding.block_id))
                        if finding.block_id
                        else None,
                        "stable_block_id": finding.stable_block_id,
                        "code": finding.code,
                        "start_offset": finding.start_offset,
                        "end_offset": finding.end_offset,
                        "original_text": finding.original_text,
                        "suggested_text": finding.suggested_text,
                        "confidence": finding.confidence,
                        "message": finding.message,
                        "evidence": finding.evidence,
                    },
                )
            run.status = PipelineRun.Status.SUCCEEDED
            run.progress = 100
            run.finished_at = timezone.now()
            run.summary = {
                "blocks": len(blocks),
                "findings": len(findings),
                "wordfreq_version": wordfreq_version,
            }
            run.save(
                update_fields=[
                    "status",
                    "progress",
                    "finished_at",
                    "summary",
                    "updated_at",
                ]
            )
    except Exception as error:
        run.status = PipelineRun.Status.FAILED
        run.finished_at = timezone.now()
        run.error = str(error)[:10000]
        run.save(update_fields=["status", "finished_at", "error", "updated_at"])
        raise


@shared_task(acks_late=True)
def refresh_edition_after_revision(edition_id: str) -> None:
    """Rebuild text-dependent local artifacts after a human correction."""

    split_edition_sentences.run(edition_id)
    for task, label in (
        (analyze_edition_lexicon, "lexical analysis"),
        (analyze_edition_source_quality, "source-text QA"),
    ):
        try:
            task.run(edition_id)
        except Exception:
            logger.exception("Could not refresh %s for edition %s", label, edition_id)

    # Inferred alignment is not refreshed: it is built on demand against the
    # canonical text, blocks keep their ids through a revision, and rebuilding
    # would discard the groups an editor or a paid adjudication had settled.
    edition = Edition.objects.get(id=edition_id)

    # Inherited pairs keep their paragraph groups, but the offline sentence
    # highlights are keyed by text and were retired with the other artifacts.
    # Re-queue the pairs that had them; the job is local, so nothing is paid,
    # and unchanged blocks come back from cache.
    from almonium_studio.alignment.parallel_status import refresh_sentence_alignment

    try:
        refresh_sentence_alignment(edition)
    except Exception:
        logger.exception("Could not refresh sentence alignment after revision to %s", edition_id)


class SettledAlignment(NamedTuple):
    """Groups a reviewer or the adjudicator settled, restored on every rebuild.

    A review is keyed by the block ids it covers, which survive text edits
    and rebuilds; the group id is kept so the review row stays attached.
    """

    rows: list[BlockAlignment]
    source_indices: set[int]
    target_indices: set[int]
    dropped_reviews: int


def _settled_alignment(
    edition: Edition,
    source_edition: Edition,
    source_blocks: list[ContentBlock],
    target_blocks: list[ContentBlock],
) -> SettledAlignment:
    source_index = {str(block.id): index for index, block in enumerate(source_blocks)}
    target_index = {str(block.id): index for index, block in enumerate(target_blocks)}
    current = {}
    for row in BlockAlignment.objects.filter(target_edition=edition):
        current.setdefault(row.group_id, (row.confidence, row.strategy))
    rows: list[BlockAlignment] = []
    settled_source: set[int] = set()
    settled_target: set[int] = set()
    dropped = 0
    for review in AlignmentGroupReview.objects.filter(target_edition=edition):
        source_ids = [str(block_id) for block_id in review.source_block_ids]
        target_ids = [str(block_id) for block_id in review.target_block_ids]
        blocks_exist = (
            source_ids
            and target_ids
            and all(block_id in source_index for block_id in source_ids)
            and all(block_id in target_index for block_id in target_ids)
        )
        overlaps = blocks_exist and (
            any(source_index[i] in settled_source for i in source_ids)
            or any(target_index[i] in settled_target for i in target_ids)
        )
        if not blocks_exist or overlaps:
            # The text it judged is gone, or a later review superseded it.
            review.delete()
            dropped += 1
            continue
        confidence, strategy = current.get(review.group_id, (1.0, "review-restored-v1"))
        for source_id in source_ids:
            settled_source.add(source_index[source_id])
            for target_id in target_ids:
                settled_target.add(target_index[target_id])
                rows.append(
                    BlockAlignment(
                        source_edition=source_edition,
                        target_edition=edition,
                        source_block=source_blocks[source_index[source_id]],
                        target_block=target_blocks[target_index[target_id]],
                        group_id=review.group_id,
                        confidence=confidence,
                        strategy=strategy,
                    )
                )
    return SettledAlignment(rows, settled_source, settled_target, dropped)


@shared_task(acks_late=True)
def align_edition_to_source(edition_id: str) -> None:
    """Infer which blocks of a standalone edition correspond to the canonical text.

    Built on demand for an independently imported text, never on ingest or
    after a revision. A canonical or parallel edition is aligned by
    construction and is refused here, so every caller can funnel through.

    A rebuild recomputes only what nobody has settled: every group a
    reviewer or the adjudicator accepted is restored from the block ids on
    its review, and the embeddings decide the rest.
    """

    edition = Edition.objects.select_related("work").get(id=edition_id)
    source_edition = edition.inferred_alignment_source
    if source_edition is None:
        raise ValueError(
            "Inferred alignment needs a standalone edition and a canonical edition of "
            "the same work to measure it against"
        )
    if not source_edition.blocks.exists():
        raise ValueError("The canonical edition has no normalized blocks to align")
    split_edition_sentences.run(str(source_edition.id))
    split_edition_sentences.run(edition_id)

    input_hash = _alignment_input_hash(source_edition, edition)
    run, _ = PipelineRun.objects.get_or_create(
        idempotency_key=f"{edition.id}:{input_hash}:align:{ALIGNMENT_PROCESSOR_VERSION}",
        defaults={
            "edition": edition,
            "stage": PipelineRun.Stage.ALIGN,
            "processor_version": ALIGNMENT_PROCESSOR_VERSION,
            "input_hash": input_hash,
        },
    )
    if run.status == PipelineRun.Status.SUCCEEDED:
        return

    run.status = PipelineRun.Status.RUNNING
    run.started_at = timezone.now()
    run.progress = 5
    run.error = ""
    run.save(update_fields=["status", "started_at", "progress", "error", "updated_at"])
    try:
        source_blocks = list(source_edition.blocks.select_related("chapter").exclude(text=""))
        target_blocks = list(edition.blocks.select_related("chapter").exclude(text=""))
        source_vectors = (
            embed_texts([block.text for block in source_blocks]) if source_blocks else []
        )
        run.progress = 35
        run.save(update_fields=["progress", "updated_at"])
        target_vectors = (
            embed_texts([block.text for block in target_blocks]) if target_blocks else []
        )
        run.progress = 65
        run.save(update_fields=["progress", "updated_at"])
        source_by_chapter: dict[int, list[int]] = {}
        target_by_chapter: dict[int, list[int]] = {}
        for index, block in enumerate(source_blocks):
            source_by_chapter.setdefault(block.chapter.sequence, []).append(index)
        for index, block in enumerate(target_blocks):
            target_by_chapter.setdefault(block.chapter.sequence, []).append(index)
        source_chapter_numbers = sorted(source_by_chapter)
        target_chapter_numbers = sorted(target_by_chapter)
        source_chapter_groups = [source_by_chapter[number] for number in source_chapter_numbers]
        target_chapter_groups = [target_by_chapter[number] for number in target_chapter_numbers]
        chapter_alignment_candidates = align_embeddings(
            aggregate_embeddings(source_vectors, source_chapter_groups),
            aggregate_embeddings(target_vectors, target_chapter_groups),
            source_lengths=[
                sum(len(source_blocks[index].text) for index in indices)
                for indices in source_chapter_groups
            ],
            target_lengths=[
                sum(len(target_blocks[index].text) for index in indices)
                for indices in target_chapter_groups
            ],
            minimum_confidence=CHAPTER_ALIGNMENT_MIN_CONFIDENCE,
            skip_penalty=0.08,
        )
        run.progress = 75
        run.save(update_fields=["progress", "updated_at"])
        candidates: list[AlignmentCandidate] = []
        block_candidates_by_chapter_group: list[
            tuple[AlignmentCandidate, list[AlignmentCandidate]]
        ] = []
        for chapter_candidate in chapter_alignment_candidates:
            source_indices = [
                block_index
                for chapter_index in chapter_candidate.source_indices
                for block_index in source_chapter_groups[chapter_index]
            ]
            target_indices = [
                block_index
                for chapter_index in chapter_candidate.target_indices
                for block_index in target_chapter_groups[chapter_index]
            ]
            local_candidates = align_embeddings(
                [source_vectors[index] for index in source_indices],
                [target_vectors[index] for index in target_indices],
                source_lengths=[len(source_blocks[index].text) for index in source_indices],
                target_lengths=[len(target_blocks[index].text) for index in target_indices],
                minimum_confidence=ALIGNMENT_CANDIDATE_MIN_CONFIDENCE,
            )
            global_candidates = [
                AlignmentCandidate(
                    source_indices=tuple(
                        source_indices[index] for index in candidate.source_indices
                    ),
                    target_indices=tuple(
                        target_indices[index] for index in candidate.target_indices
                    ),
                    confidence=candidate.confidence,
                )
                for candidate in local_candidates
            ]
            candidates.extend(global_candidates)
            block_candidates_by_chapter_group.append((chapter_candidate, global_candidates))
        settled = _settled_alignment(edition, source_edition, source_blocks, target_blocks)
        candidates = [
            candidate
            for candidate in candidates
            if settled.source_indices.isdisjoint(candidate.source_indices)
            and settled.target_indices.isdisjoint(candidate.target_indices)
        ]
        matched_source_indices = settled.source_indices | {
            index for candidate in candidates for index in candidate.source_indices
        }
        matched_target_indices = settled.target_indices | {
            index for candidate in candidates for index in candidate.target_indices
        }
        source_coverage = len(matched_source_indices) / len(source_blocks) if source_blocks else 0.0
        target_coverage = len(matched_target_indices) / len(target_blocks) if target_blocks else 0.0
        low_confidence = [
            candidate
            for candidate in candidates
            if candidate.confidence < ALIGNMENT_REVIEW_CONFIDENCE
        ]
        with transaction.atomic():
            run.progress = 85
            run.save(update_fields=["progress", "updated_at"])
            BlockAlignment.objects.filter(target_edition=edition).delete()
            ChapterAlignment.objects.filter(target_edition=edition).delete()
            edition.warnings.filter(code__in=ALIGNMENT_WARNING_CODES).delete()
            chapter_alignment_rows = []
            chapter_mapping_summary = []
            for chapter_candidate, _ in block_candidates_by_chapter_group:
                group_id = uuid.uuid4()
                mapped_source_numbers = [
                    source_chapter_numbers[index] for index in chapter_candidate.source_indices
                ]
                mapped_target_numbers = [
                    target_chapter_numbers[index] for index in chapter_candidate.target_indices
                ]
                chapter_mapping_summary.append(
                    {
                        "source_chapters": mapped_source_numbers,
                        "target_chapters": mapped_target_numbers,
                        "confidence": chapter_candidate.confidence,
                    }
                )
                for source_number in mapped_source_numbers:
                    for target_number in mapped_target_numbers:
                        chapter_alignment_rows.append(
                            ChapterAlignment(
                                source_edition=source_edition,
                                target_edition=edition,
                                source_chapter=source_blocks[
                                    source_by_chapter[source_number][0]
                                ].chapter,
                                target_chapter=target_blocks[
                                    target_by_chapter[target_number][0]
                                ].chapter,
                                group_id=group_id,
                                confidence=chapter_candidate.confidence,
                                strategy="multilingual-embedding-monotonic-chapters-v1",
                            )
                        )
            ChapterAlignment.objects.bulk_create(chapter_alignment_rows, batch_size=500)
            alignment_rows = list(settled.rows)
            for candidate in candidates:
                group_id = uuid.uuid4()
                for source_index in candidate.source_indices:
                    for target_index in candidate.target_indices:
                        alignment_rows.append(
                            BlockAlignment(
                                source_edition=source_edition,
                                target_edition=edition,
                                source_block=source_blocks[source_index],
                                target_block=target_blocks[target_index],
                                group_id=group_id,
                                confidence=candidate.confidence,
                                strategy="multilingual-embedding-monotonic-v2",
                            )
                        )
            BlockAlignment.objects.bulk_create(alignment_rows, batch_size=1000)
            warnings = [
                QAWarning(
                    edition=edition,
                    pipeline_run=run,
                    block=target_blocks[candidate.target_index],
                    code="alignment_low_confidence",
                    severity=QAWarning.Severity.WARNING,
                    message=(
                        "Automatic alignment confidence is "
                        f"{candidate.confidence:.1%}; review this alignment group."
                    ),
                    source_ref=target_blocks[candidate.target_index].source_ref,
                )
                for candidate in low_confidence
            ]
            warnings.extend(
                QAWarning(
                    edition=edition,
                    pipeline_run=run,
                    code="alignment_chapter_low_confidence",
                    severity=QAWarning.Severity.WARNING,
                    message=(
                        "Chapter correspondence confidence is "
                        f"{chapter_candidate.confidence:.1%} for source chapters "
                        + ", ".join(
                            str(source_chapter_numbers[index])
                            for index in chapter_candidate.source_indices
                        )
                        + " "
                        "and target chapters "
                        + ", ".join(
                            str(target_chapter_numbers[index])
                            for index in chapter_candidate.target_indices
                        )
                        + "."
                    ),
                )
                for chapter_candidate in chapter_alignment_candidates
                if chapter_candidate.confidence < ALIGNMENT_REVIEW_CONFIDENCE
            )
            if source_coverage < ALIGNMENT_MIN_COVERAGE or target_coverage < ALIGNMENT_MIN_COVERAGE:
                warnings.append(
                    QAWarning(
                        edition=edition,
                        pipeline_run=run,
                        code="alignment_incomplete",
                        severity=QAWarning.Severity.WARNING,
                        message=(
                            f"Automatic alignment covered {source_coverage:.1%} of source blocks "
                            f"and {target_coverage:.1%} of target blocks."
                        ),
                    )
                )
            QAWarning.objects.bulk_create(warnings, batch_size=1000)
        run.status = PipelineRun.Status.SUCCEEDED
        run.progress = 100
        run.finished_at = timezone.now()
        run.confidence = (
            sum(candidate.confidence for candidate in candidates) / len(candidates)
            if candidates
            else 0.0
        )
        run.summary = {
            "source_blocks": len(source_blocks),
            "target_blocks": len(target_blocks),
            "settled_groups": len({row.group_id for row in settled.rows}),
            "dropped_reviews": settled.dropped_reviews,
            "chapter_groups": len(chapter_alignment_candidates),
            "chapter_mappings": chapter_mapping_summary,
            "alignment_groups": len(candidates),
            "alignment_rows": len(alignment_rows),
            "source_coverage": source_coverage,
            "target_coverage": target_coverage,
            "low_confidence_groups": len(low_confidence),
            "embedding_model": settings.NLP_EMBEDDING_MODEL,
        }
        run.save(
            update_fields=[
                "status",
                "progress",
                "finished_at",
                "confidence",
                "summary",
                "updated_at",
            ]
        )
    except Exception as error:
        run.status = PipelineRun.Status.FAILED
        run.finished_at = timezone.now()
        run.error = str(error)[:10000]
        run.save(update_fields=["status", "finished_at", "error", "updated_at"])
        raise


@shared_task(acks_late=True)
def prepare_ai_alignment(edition_id: str) -> str:
    """Refresh hierarchical candidates and submit autonomous AI review."""

    from almonium_studio.alignment.ai_alignment import submit_alignment_batch

    align_edition_to_source.run(edition_id)
    ai_run = submit_alignment_batch(edition_id, tier="primary")
    _follow_alignment(ai_run)
    return str(ai_run.id)


def _follow_alignment(ai_run) -> None:
    """What follows an adjudication run: its Batch polled, or its doubtful groups escalated.

    A run on a plan answered directly and is finished when it returns; one in the Batch
    service is polled until it is.
    """

    from almonium_studio.alignment.ai_alignment import submit_alignment_batch

    if ai_run.status == AIRun.Status.SUBMITTED:
        if (ai_run.request_payload or {}).get("execution", "batch") == "batch":
            poll_ai_alignment_batch.apply_async(
                args=[str(ai_run.id)], countdown=settings.OPENAI_BATCH_POLL_SECONDS
            )
        return
    uncertain = (ai_run.response_payload or {}).get("uncertain_chapter_group_ids") or []
    if (
        ai_run.status == AIRun.Status.SUCCEEDED
        and ai_run.request_payload.get("tier") == "primary"
        and uncertain
    ):
        _follow_alignment(
            submit_alignment_batch(str(ai_run.edition_id), tier="escalation", group_ids=uncertain)
        )


@shared_task(bind=True, acks_late=True, max_retries=1500)
def poll_ai_alignment_batch(self, ai_run_id: str) -> None:
    from almonium_studio.ai import gateway
    from almonium_studio.alignment.ai_alignment import complete_alignment_batch
    from almonium_studio.catalog.models import AIRun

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
            complete_alignment_batch(ai_run, provider.output_lines(batch.output_file_id))
            ai_run.refresh_from_db()
            _follow_alignment(ai_run)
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
        raise
    raise self.retry(countdown=settings.OPENAI_BATCH_POLL_SECONDS)


@shared_task(acks_late=True)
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


@shared_task(bind=True, acks_late=True, max_retries=1500)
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


@shared_task(acks_late=True)
def translate_edition_inline(edition_id: str, tier: str = "quality") -> str:
    """Translate with direct Responses calls instead of the Batch API."""

    from almonium_studio.translations.ai_translation import run_translation_inline

    try:
        ai_run = run_translation_inline(edition_id, tier=tier)
    except Exception:
        Edition.objects.filter(id=edition_id, status=Edition.Status.PROCESSING).update(
            status=Edition.Status.FAILED, updated_at=timezone.now()
        )
        raise
    continue_after_translation(edition_id)
    analyze_edition_lexicon.delay(edition_id)
    analyze_edition_source_quality.delay(edition_id)
    return str(ai_run.id)
