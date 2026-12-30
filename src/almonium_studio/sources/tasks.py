"""Background jobs that fetch a book, cut it into chapters and start its pipeline."""

from __future__ import annotations

import hashlib
import logging
import tempfile
from pathlib import Path

from celery import shared_task
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from almonium_studio import ingest_processor_version
from almonium_studio.catalog import book_lock
from almonium_studio.catalog.metadata import adopt_source_metadata, detect_metadata
from almonium_studio.catalog.models import Edition, PipelineRun, QAWarning, SourceDownload, Work
from almonium_studio.catalog.tasks import (
    analyze_edition_lexicon,
    analyze_edition_source_quality,
    split_edition_sentences,
)
from almonium_studio.ingest.source import ingest_source, source_format
from almonium_studio.jobs import outbox
from almonium_studio.jobs.causes import StillRunning
from almonium_studio.publishing.gate import publishes_as_arrived, shelf_check_blocker
from almonium_studio.publishing.tasks import publish_edition
from almonium_studio.sources import import_faults
from almonium_studio.sources.import_events import send_private_import_event
from almonium_studio.sources.intake import persist_artifact
from almonium_studio.sources.source_shape import UNREADABLE_WARNING, record_shape
from almonium_studio.spellings.spelling import learn_variety
from almonium_studio.spellings.spelling import measure as measure_spelling

logger = logging.getLogger(__name__)


def _copy_source_to_temporary_file(edition: Edition) -> tuple[Path, str]:
    digest = hashlib.sha256()
    suffix = Path(edition.source_file.name).suffix.lower()
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as temporary:
        with edition.source_file.open("rb") as source:
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(chunk)
                temporary.write(chunk)
        return Path(temporary.name), digest.hexdigest()


@shared_task(
    name="almonium_studio.catalog.tasks.process_source_edition",
    bind=True,
    autoretry_for=(),
    acks_late=True,
)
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
            book_lock.take(edition)
            adopt_source_metadata(edition, artifact.edition)
            persist_artifact(edition, artifact, run)
            try:
                # A savepoint of its own: a statement of the measurement that the database
                # refused would otherwise leave the ingest's transaction unusable, and the
                # next line would fail the ingest with it.
                with transaction.atomic():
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
        if edition.work.visibility == Work.Visibility.PUBLIC:
            import_faults.look_for_patterns()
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
        else:
            import_faults.look_for_patterns()
        raise
    finally:
        temporary_path.unlink(missing_ok=True)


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


@shared_task(name="almonium_studio.catalog.tasks.process_book_pipeline", bind=True, acks_late=True)
def process_book_pipeline(self, edition_id: str) -> None:
    """Ingest a source and continue through the credential-free NLP stages."""

    try:
        process_source_edition.run(edition_id)
        here = "" if self.request.called_directly else _queue_of(self)
        there = _metadata_queue()
        if there and here == settings.LIVE_QUEUE:
            # Only the reader's first pass. Scheduled imports, rechecks and editor
            # reruns keep the normal disk-local route.
            there = settings.LIVE_ASK_QUEUE
        if there and here and there != here:
            # The metadata step asks a model on a plan, and the plan's program is only in the
            # workers of that step's queue. Run in place it found no program in the ordinary
            # workers and failed on every import (186 books, 25 to 27 December 2026).
            # For shelf imports the paragraphs are now in the database. Let the text
            # workers split them while the disk worker fetches the next books.
            then_on = here
            if (
                settings.TEXT_QUEUE
                and here != settings.LIVE_QUEUE
                and SourceDownload.objects.filter(
                    edition_id=edition_id, shelf_only=True, live=False
                ).exists()
            ):
                then_on = settings.TEXT_QUEUE
            detect_edition_metadata.apply_async((edition_id,), {"then_on": then_on}, queue=there)
            return
        detect_edition_metadata.run(edition_id)
        process_normalized_edition.run(edition_id)
    except Exception:
        logger.exception("Book pipeline failed for edition %s", edition_id)
        raise


def _queue_of(task) -> str:
    """The queue a running task was delivered on."""

    return str((task.request.delivery_info or {}).get("routing_key") or "")


def _metadata_queue() -> str:
    """The queue the metadata step is routed to; "" where it runs with the ordinary work."""

    route = settings.CELERY_TASK_ROUTES.get("almonium_studio.catalog.tasks.detect_edition_metadata")
    return str((route or {}).get("queue") or "")


@shared_task(
    name="almonium_studio.catalog.tasks.download_source_edition",
    bind=True,
    acks_late=True,
)
def download_source_edition(self, edition_id: str, live: bool = False) -> None:
    """Fetch a source ingest's EPUB, attach it, and start the upload pipeline.

    A library that is slow or down is tried again by the clock; a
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
        record.error = f"{waited_for} Trying again."
        record.save(update_fields=["error", "updated_at"])
        raise waited_for
    if fetched is None:
        _fail_download(edition, record, " ".join(said))
        return
    if used is not candidates[0]:
        # the best library for English gave no book, 15 times in December 2026, and nobody knew
        first = candidates[0]["source_kind"] == SourceDownload.Kind.STANDARD_EBOOKS
        logger.log(
            logging.ERROR if first else logging.WARNING,
            "Edition %s is made from %s: %s",
            edition.id,
            used["download_url"],
            " ".join(said),
        )

    try:
        with fetched.path.open("rb") as stream, transaction.atomic():
            edition.source_file.save(f"source{fetched.path.suffix}", File(stream), save=False)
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
            _queue_book_pipeline(edition_id, live=live)
    finally:
        fetched.path.unlink(missing_ok=True)


MAX_OTHER_TEXTS = 6


def other_texts(edition: Edition) -> list[dict]:
    """Other free texts of the edition's book that were not yet found to be no book.

    The ones the request named come first, then those the catalogue knows.
    """

    from almonium_studio.sources import cross_check

    record = edition.source_download
    found = [dict(text) for text in record.fallbacks]
    try:
        found += [
            {
                "download_url": copy["url"],
                "source_kind": copy["kind"],
                "source_page_url": copy["page"],
            }
            for copy in cross_check.copies_known(edition)
        ]
    except Exception:  # the catalogue is not there to ask: the texts the request named remain
        logger.exception("Could not ask the catalogue for other texts of %s", edition.slug)
    seen = {record.download_url, *(text["download_url"] for text in record.refused)}
    pages = {record.source_page_url}
    texts = []
    for text in found:
        if text["download_url"] in seen or text["source_page_url"] in pages:
            continue
        seen.add(text["download_url"])
        pages.add(text["source_page_url"])
        texts.append(text)
    return texts


@shared_task(name="almonium_studio.catalog.tasks.replace_source_text", bind=True, acks_late=True)
def replace_source_text(self, edition_id: str) -> str:
    """Put another text of the book in place of a file that is not the book.

    The edition, its address and its place on the shelf stay: the new file is stored, read by
    the same pipeline a download starts, and published as it arrives, and until then readers
    have the old text. Only a book nothing was made from is replaced; one with levels or
    translations is said in the log and left for a person. A text that was replaced, or could
    not become a book, is kept in ``SourceDownload.refused`` and never fetched for it again.
    Returns what was done.
    """

    from almonium_studio.sources.source_check import NOT_WHOLE_WARNING
    from almonium_studio.sources.source_download import (
        DownloadRefused,
        DownloadUnavailable,
        download,
    )

    edition = Edition.objects.select_related("work", "source_download").get(id=edition_id)
    record = getattr(edition, "source_download", None)
    if record is None or record.status != SourceDownload.Status.DOWNLOADED:
        return "not a downloaded book"
    reason = " ".join(
        edition.warnings.filter(
            code__in=(NOT_WHOLE_WARNING, UNREADABLE_WARNING), resolved_at=None
        ).values_list("message", flat=True)
    )
    if not reason:
        return "nothing is wrong with its file"
    if edition.working_copy or edition.derived_editions.exists():
        logger.error(
            "%s: its file is not the book, and levels or translations were made from it: %s",
            edition.slug,
            reason,
        )
        return "levels or translations were made from it"
    refused = [*record.refused, {"download_url": record.download_url, "reason": reason[:500]}]
    fetched, used = None, None
    waiting_for = None
    for text in other_texts(edition)[: max(0, MAX_OTHER_TEXTS - len(record.refused))]:
        try:
            fetched = download(text["download_url"], text["source_kind"])
        except DownloadUnavailable as error:
            waiting_for = error
            continue
        except DownloadRefused as error:
            refused.append({"download_url": text["download_url"], "reason": str(error)[:500]})
            continue
        if said := _unreadable(fetched.path, edition, text["download_url"]):
            fetched.path.unlink(missing_ok=True)
            fetched = None
            refused.append({"download_url": text["download_url"], "reason": said[:500]})
            continue
        used = text
        break
    if fetched is None and waiting_for:
        raise waiting_for
    if fetched is None:
        record.refused = refused[1:]  # the stored text stays the book's until another is found
        record.save(update_fields=["refused", "updated_at"])
        logger.error(
            "%s: its file is not the book and there is no other text: %s", edition.slug, reason
        )
        return "no other text"
    _put_in_place(edition, fetched, used, refused)
    logger.warning("%s is now made from %s: %s", edition.slug, used["download_url"], reason)
    return used["download_url"]


def _put_in_place(edition: Edition, fetched, used: dict, refused: list[dict]) -> None:
    """Store a fetched file as the edition's text and have the pipeline read it.

    The level a reading of the old chapters gave the book goes with them: the new text is
    on the shelf as a text nobody has judged, which is what lets it be published once its
    source check has answered (``gate.publishes_as_arrived``). Before 26 December 2026 the
    level stayed, and a replaced book that had been read was never published again.
    """

    from django.core.files import File

    from almonium_studio.sources.source_check import NOT_WHOLE_WARNING, STORY_WARNING

    record = edition.source_download
    try:
        with fetched.path.open("rb") as stream, transaction.atomic():
            edition.source_file.save(f"source{fetched.path.suffix}", File(stream), save=False)
            changed = ["source_file", "updated_at"]
            if edition.cefr_level_source == Edition.LevelSource.ANALYSIS:
                edition.cefr_level = None
                edition.cefr_level_source = ""
                changed += ["cefr_level", "cefr_level_source"]
            edition.save(update_fields=changed)
            record.refused = refused
            record.fallbacks = [
                text for text in record.fallbacks if text["download_url"] != used["download_url"]
            ]
            record.download_url = used["download_url"]
            record.source_kind = used["source_kind"]
            record.source_page_url = used["source_page_url"]
            record.final_url = fetched.final_url
            record.size_bytes = fetched.size
            record.downloaded_at = timezone.now()
            record.error = ""
            record.save()
            # said of the file that went
            edition.warnings.filter(
                code__in=(NOT_WHOLE_WARNING, STORY_WARNING, UNREADABLE_WARNING), resolved_at=None
            ).delete()
            edition_id = str(edition.id)
            _queue_book_pipeline(edition_id, live=False)
    finally:
        fetched.path.unlink(missing_ok=True)


def take_text_from(edition_id: str, library: str, *, again: bool = False) -> str:
    """Put a named library's text of the book in place of the one stored, on a person's word.

    ``replace_source_text`` acts when the source check found the stored file not to be the
    book. This is for a file that is the book where another library has it better: Russian
    classics from Wikisource (pages that hold several printings, pre-reform spelling,
    chapters cut at every heading) and the same works at ilibrary.ru. The catalogue has to
    know the text, the edition and its address stay, readers have the old text until the new
    one has passed its source check, and a book with levels or translations made from it is
    refused. The stored text is not written down as refused: nothing was found wrong with
    it. ``again`` fetches the library's text anew for a book that has it already, after the
    download learned to read that library better. Returns what was done.
    """

    from almonium_studio.sources.source_download import (
        DownloadRefused,
        DownloadUnavailable,
        download,
    )

    edition = Edition.objects.select_related("work", "source_download").get(id=edition_id)
    record = getattr(edition, "source_download", None)
    if record is None or record.status != SourceDownload.Status.DOWNLOADED:
        return "not a downloaded book"
    if record.source_kind == library and not again:
        return "its text is from there already"
    if edition.working_copy or edition.derived_editions.exists():
        return "levels or translations were made from it"
    if edition.cefr_level and edition.cefr_level_source != Edition.LevelSource.ANALYSIS:
        # a level a person chose stays, and a text with a level is not published by itself
        return "its level was set by hand: clear it first"
    if record.source_kind == library:
        text = {
            "download_url": record.download_url,
            "source_kind": record.source_kind,
            "source_page_url": record.source_page_url,
        }
    else:
        text = next((text for text in other_texts(edition) if text["source_kind"] == library), None)
    if text is None:
        return "the catalogue knows no text of it there"
    try:
        fetched = download(text["download_url"], text["source_kind"])
    except (DownloadRefused, DownloadUnavailable) as error:
        return f"not fetched: {error}"
    if said := _unreadable(fetched.path, edition, text["download_url"]):
        fetched.path.unlink(missing_ok=True)
        record.refused = [
            *record.refused,
            {"download_url": text["download_url"], "reason": said[:500]},
        ]
        record.save(update_fields=["refused", "updated_at"])
        return f"not a book: {said}"
    _put_in_place(edition, fetched, text, list(record.refused))
    logger.warning("%s is now made from %s: asked for by hand", edition.slug, text["download_url"])
    return text["download_url"]


def queue_source_download(edition_id: str, *, live: bool) -> None:
    """Queue a source ingest's fetch: beside the reader who waits for it, or with the rest."""

    if live:
        outbox.enqueue(download_source_edition, edition_id, live=True, queue=settings.LIVE_QUEUE)
    else:
        outbox.enqueue(download_source_edition, edition_id)


def _queue_book_pipeline(edition_id: str, *, live: bool) -> None:
    # the pipeline queues the word lists and the text checks itself, on the ordinary
    # queue, so a second reader's book is not kept waiting for the first one's
    if live:
        outbox.enqueue(process_book_pipeline, edition_id, queue=settings.LIVE_QUEUE)
    else:
        outbox.enqueue(process_book_pipeline, edition_id)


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
    import_faults.look_for_patterns()


@shared_task(name="almonium_studio.catalog.tasks.tell_import_patterns", acks_late=True)
def tell_import_patterns() -> int:
    """Say each fault that several imports of one library share, once (import_faults.py)."""

    return len(import_faults.tell_patterns())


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
        outbox.enqueue(download_source_edition, str(edition.id))
    return True


@shared_task(
    name="almonium_studio.catalog.tasks.detect_edition_metadata", bind=True, acks_late=True
)
def detect_edition_metadata(
    self, edition_id: str, *, rerun: bool = False, then_on: str = ""
) -> None:
    """Propose bibliographic metadata for a fresh upload; tell a private owner.

    Best effort: a book with header-only metadata is still a readable book, so
    a failure here is logged and the pipeline continues. ``rerun`` is an
    editor asking for the stage again on an already-imported book. ``then_on``
    is an import that handed this step over (``process_book_pipeline``): the
    rest of the import is sent to that queue when the step is over, whatever it
    learnt.
    """

    try:
        _describe_edition(edition_id, rerun=rerun)
    except Exception:
        logger.exception("Metadata step failed for edition %s", edition_id)
    if then_on:
        process_normalized_edition.apply_async((edition_id,), queue=then_on)


def _describe_edition(edition_id: str, *, rerun: bool) -> None:
    try:
        detect_metadata(edition_id, rerun=rerun)
    except Exception as error:
        from almonium_studio.jobs import retry, waiting

        if retry.cause(error):
            # A missing title page never delays the reader's import.
            waiting.once(detect_edition_metadata.name, [edition_id], seconds=300)
            return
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


@shared_task(
    name="almonium_studio.catalog.tasks.process_normalized_edition", bind=True, acks_late=True
)
def process_normalized_edition(self, edition_id: str) -> None:
    """Split sentences and apply cheap QA gates."""

    from almonium_studio.sources import repeats, source_check

    edition = Edition.objects.select_related("work", "source_edition").get(id=edition_id)
    edition.status = Edition.Status.PROCESSING
    edition.save(update_fields=["status", "updated_at"])
    try:
        split_edition_sentences.run(edition_id)
        # a file that holds the book two or three times: the copies go before anybody reads,
        # publishes or summarises them; where another job is in the way the check does it
        try:
            repeats.strip(edition)
        except ValueError:
            logger.exception("Could not take the copies out of edition %s yet", edition.id)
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
        # every public book is read for where its story starts and ends, one brought in for
        # the shelf alone too: until 26 December 2026 those waited for a production, and 64
        # stood on the shelf with their chapters marked by a guess from the titles
        if source_check.applies(edition):
            try:
                source_check.queue_check(edition)
            except Exception:
                logger.exception("Could not queue the source check of edition %s", edition.id)
        # a reader is waiting: on the shelf first, the word lists and checks after. A text
        # brought in for the shelf alone waits for the check queued above (shelve_checked).
        if publishes_as_arrived(edition) and not shelf_check_blocker(edition):
            try:
                if settings.TEXT_QUEUE and _queue_of(self) == settings.TEXT_QUEUE:
                    # A shelf import with a current check (or checks off). Only the
                    # ordinary worker has the files needed for publication.
                    outbox.enqueue(publish_edition, edition_id)
                else:
                    publish_edition.run(edition_id)
            except Exception as error:
                from almonium_studio.jobs import retry

                if retry.cause(error):
                    publish_edition.delay(edition_id)
                else:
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
        if edition.work.visibility == Work.Visibility.PRIVATE:
            try:
                send_private_import_event(edition, progress=100)
            except Exception as error:
                from almonium_studio.jobs import retry
                from almonium_studio.publishing.tasks import report_private_import_available

                if retry.cause(error):
                    report_private_import_available.delay(edition_id)
                else:
                    logger.exception(
                        "Could not report completion for private import %s", edition.id
                    )
    except Exception as error:
        edition.status = Edition.Status.FAILED
        edition.save(update_fields=["status", "updated_at"])
        if edition.work.visibility == Work.Visibility.PRIVATE:
            try:
                send_private_import_event(edition, progress=0, error=str(error)[:10000])
            except Exception:
                logger.exception("Could not report NLP failure for private import %s", edition.id)
        raise


def shelve_checked(edition_id) -> bool:
    """Send a text brought in for the shelf alone there, now that its check has answered.

    It was held back at the import (``gate.shelf_check_blocker``). One the check found fault
    with stays off the shelf, with the reason on the edition and in the log.
    """

    from almonium_studio.publishing.gate import publication_blocker

    edition = Edition.objects.select_related("work", "source_download").get(id=edition_id)
    download = getattr(edition, "source_download", None)
    if (
        download is None
        or not download.shelf_only
        or edition.status == Edition.Status.PUBLISHED
        or not publishes_as_arrived(edition)
    ):
        return False
    if blocked := publication_blocker(edition):
        logger.error("%s is kept off the shelf: %s", edition.slug, blocked)
        return False
    outbox.enqueue(publish_edition, str(edition.id))
    return True


CHECK_AGAIN_SECONDS = 60


PLAN_AGAIN_SECONDS = 900


@shared_task(
    name="almonium_studio.catalog.tasks.check_source_text",
    bind=True,
    acks_late=True,
    max_retries=None,
)
def check_source_text(self, run_id: str) -> None:
    """Take what is not the author's out of a fresh book (source_check).

    The book's other jobs measure the text this one changes, so it waits for them; a plan
    that is used up or paused is asked again later. Both waits are rows the clock sends
    (``jobs/waiting.py``), not delayed messages a worker holds.
    """

    from almonium_studio.jobs import waiting
    from almonium_studio.jobs.watch import watched
    from almonium_studio.sources import cross_check, source_check
    from almonium_studio.sources.text_cleanup import busy

    run = PipelineRun.objects.select_related("edition__work").get(pk=run_id)
    if run.status == PipelineRun.Status.SUCCEEDED:
        return
    if busy(run.edition.work_id, but=run):
        waiting.run_again(self, [run_id], seconds=CHECK_AGAIN_SECONDS)
        return
    # Started again if its worker stops under it, and sent again by the watch itself where
    # another job of the book is in the way (jobs/watch.py): only a closed plan is held here.
    closed = False
    with watched(self, [run_id], run_id) as ours:
        if not ours:
            return
        run.refresh_from_db()
        if run.status == PipelineRun.Status.SUCCEEDED:
            return
        run.status, run.started_at = PipelineRun.Status.RUNNING, timezone.now()
        run.save(update_fields=["status", "started_at", "updated_at"])
        try:
            source_check.strip_repeats(run)
            answer = source_check.ask(run)
            if answer is not None:
                source_check.act(run, answer)
                cross_check.queue_after(run)
                shelve_checked(run.edition_id)
                return
        except StillRunning:
            # another job of the book began meanwhile: this one waits, its answers are kept
            raise
        except Exception as error:
            run.status, run.error = PipelineRun.Status.FAILED, str(error)[:10000]
            run.save(update_fields=["status", "error", "updated_at"])
            raise
        run.status, closed = PipelineRun.Status.QUEUED, True
        run.save(update_fields=["status", "updated_at"])
    if closed:
        waiting.hold(self, [run_id], plan=source_check.waits_for(), seconds=PLAN_AGAIN_SECONDS)


@shared_task(
    name="almonium_studio.catalog.tasks.cross_check_text",
    bind=True,
    acks_late=True,
    max_retries=None,
)
def cross_check_text(self, run_id: str) -> None:
    """Lay a fresh book beside other copies of it (cross_check), once the source check is done.

    It waits as ``check_source_text`` does. A book is never lost over it: a check that fails
    leaves the book as it is, and its production goes on.
    """

    from almonium_studio.jobs import waiting
    from almonium_studio.jobs.watch import watched
    from almonium_studio.sources import cross_check
    from almonium_studio.sources.text_cleanup import busy

    run = PipelineRun.objects.select_related("edition__work").get(pk=run_id)
    if run.status == PipelineRun.Status.SUCCEEDED:
        return
    if busy(run.edition.work_id, but=run):
        waiting.run_again(self, [run_id], seconds=CHECK_AGAIN_SECONDS)
        return
    held = ""
    with watched(self, [run_id], run_id) as ours:
        if not ours:
            return
        run.refresh_from_db()
        if run.status == PipelineRun.Status.SUCCEEDED:
            return
        run.status, run.started_at = PipelineRun.Status.RUNNING, timezone.now()
        run.save(update_fields=["status", "started_at", "updated_at"])
        try:
            held = cross_check.check(run)
        except StillRunning:
            # another job of the book began meanwhile: this one waits, its answers are kept
            raise
        except Exception as error:
            run.status, run.error = PipelineRun.Status.FAILED, str(error)[:10000]
            run.save(update_fields=["status", "error", "updated_at"])
            raise
        if not held:
            return
        run.status = PipelineRun.Status.QUEUED
        run.save(update_fields=["status", "updated_at"])
    if held:
        waiting.hold(self, [run_id], plan=held, seconds=PLAN_AGAIN_SECONDS)


@shared_task(
    name="almonium_studio.catalog.tasks.settle_doubts",
    one_per_run=True,
    bind=True,
    acks_late=True,
    max_retries=None,
)
def settle_doubts(self, run_id: str) -> None:
    """Look at what the checks of meaning remarked about an original (sources/doubts.py).

    It waits for the book's other jobs and for a plan as the cross-check does.
    """

    from almonium_studio.jobs import waiting
    from almonium_studio.jobs.watch import watched
    from almonium_studio.sources import doubts
    from almonium_studio.sources.text_cleanup import busy

    run = PipelineRun.objects.select_related("edition__work").get(pk=run_id)
    if run.status == PipelineRun.Status.SUCCEEDED:
        return
    if busy(run.edition.work_id, own=run):
        waiting.run_again(self, [run_id], seconds=CHECK_AGAIN_SECONDS)
        return
    held = ""
    with watched(self, [run_id], run_id) as ours:
        if not ours:
            return
        run.refresh_from_db()
        if run.status == PipelineRun.Status.SUCCEEDED:
            return
        run.status, run.started_at = PipelineRun.Status.RUNNING, timezone.now()
        run.save(update_fields=["status", "started_at", "updated_at"])
        try:
            held = doubts.settle(run)
        except StillRunning:
            raise
        except Exception as error:
            run.status, run.error = PipelineRun.Status.FAILED, str(error)[:10000]
            run.save(update_fields=["status", "error", "updated_at"])
            raise
        if not held:
            return
        run.status = PipelineRun.Status.QUEUED
        run.save(update_fields=["status", "updated_at"])
    if held:
        waiting.hold(self, [run_id], plan=held, seconds=PLAN_AGAIN_SECONDS)
