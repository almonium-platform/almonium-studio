"""Taking a book in: the records for an upload or an ordered source, storing what ingest read."""

from __future__ import annotations

import hashlib
import uuid
from datetime import timedelta
from pathlib import Path
from typing import BinaryIO

from django.contrib.auth.models import AbstractBaseUser
from django.core.files import File
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.utils import timezone

from almonium_studio.catalog import book_lock
from almonium_studio.catalog.front_matter import chapter_roles, prose_words
from almonium_studio.catalog.models import (
    Chapter,
    ContentBlock,
    Edition,
    PipelineRun,
    QAWarning,
    ReviewDecision,
    SourceDownload,
    Work,
)
from almonium_studio.ingest.common import further_pieces
from almonium_studio.models import (
    BookArtifact,
    IngestionWarningSeverity,
    ingestion_warning_severity,
)
from almonium_studio.titles import calm_title


def hash_uploaded_file(upload: BinaryIO) -> str:
    digest = hashlib.sha256()
    for chunk in iter(lambda: upload.read(1024 * 1024), b""):
        digest.update(chunk)
    upload.seek(0)
    return digest.hexdigest()


@transaction.atomic
def create_source_edition(*, source_file: File, **fields) -> Edition:
    """Queue a catalogue source; every bibliographic field is an optional pin.

    See ``_create_catalogue_edition`` for the fields. The pipeline starts once
    the edition is committed.
    """

    edition = _create_catalogue_edition(source_file=source_file, **fields)

    from almonium_studio.sources.tasks import process_book_pipeline

    transaction.on_commit(lambda: process_book_pipeline.delay(str(edition.id)))
    return edition


def _create_catalogue_edition(
    *,
    source_file: File | None,
    edition_type: str = Edition.EditionType.ORIGINAL,
    work: Work | None = None,
    cefr_level: str | None = None,
    work_slug: str = "",
    work_title: str = "",
    author: str = "",
    description: str = "",
    original_language: str = "",
    publication_year: int | None = None,
    cover_url: str = "",
    edition_slug: str = "",
    edition_title: str = "",
    language: str = "",
) -> Edition:
    """Create a catalogue work and edition; every bibliographic field is an optional pin.

    Blank fields are read from the file header and completed by the metadata
    stage, which also replaces provisional slugs with ones derived from the
    detected title. Pinned values are recorded as the editor's and never
    overridden.

    An upload is always an independently imported text: it joins ``work`` (or
    the work ``work_slug`` names) and never claims a source edition, which is
    reserved for editions generated block for block.
    """

    from almonium_studio.catalog.metadata import (
        PROVENANCE_USER,
        initial_provenance,
        provisional_slug,
    )

    work_title, author, edition_title = (
        calm_title(work_title),
        calm_title(author),
        calm_title(edition_title),
    )
    pinned = initial_provenance(
        title=work_title,
        author=author,
        description=description,
        language=original_language or language,
        publication_year=publication_year,
        work_slug=work_slug,
        edition_slug=edition_slug,
        edition_title=edition_title,
        cover_url=cover_url,
    )
    if work is None and work_slug:
        work, _ = Work.objects.get_or_create(
            slug=work_slug,
            defaults={
                "title": work_title,
                "author": author,
                "description": description,
                "original_language": original_language,
                "publication_year": publication_year,
                "cover_url": cover_url,
            },
        )
    elif work is None:
        work = Work.objects.create(slug=provisional_slug(), original_language=original_language)

    # A pinned value wins over whatever the work already holds.
    for field, value in (
        ("title", work_title),
        ("author", author),
        ("description", description),
        ("original_language", original_language),
        ("publication_year", publication_year),
        ("cover_url", cover_url),
    ):
        if value not in (None, ""):
            setattr(work, field, value)
    provenance = dict(work.metadata_provenance)
    provenance.update({name: PROVENANCE_USER for name in pinned})
    work.metadata_provenance = provenance
    work.save()

    return Edition.objects.create(
        slug=edition_slug or provisional_slug(),
        work=work,
        title=edition_title or work_title,
        author=author or work.author,
        language=language,
        edition_type=edition_type,
        cefr_level=cefr_level or None,
        source_file=source_file or "",
        status=Edition.Status.QUEUED,
    )


def create_library_ingest(
    *,
    suggestion_id: uuid.UUID,
    import_id: uuid.UUID,
    owner_id: uuid.UUID,
    title: str,
    author: str,
    description: str = "",
    language: str = "",
    publication_year: int | None = None,
) -> tuple[Edition, bool]:
    """Seed a public catalogue edition from the file behind a private import.

    The private text is never promoted in place: the owner's copy stays theirs,
    and the library gets a fresh edition that runs the whole public pipeline and
    waits for an editor's level, cover, and publication like any upload. The
    product API's suggestion id keys the call, so a repeat returns the edition
    it already made.
    """

    existing = Edition.objects.select_related("work").filter(external_job_id=suggestion_id).first()
    if existing is not None:
        return existing, False

    source = (
        Edition.objects.select_related("work")
        .filter(id=import_id, work__visibility=Work.Visibility.PRIVATE, work__owner_id=owner_id)
        .first()
    )
    if source is None or not source.source_file:
        raise LookupError("Private import not found.")

    with source.source_file.open("rb") as stream:
        copied = File(stream, name=Path(source.source_file.name).name)
        with transaction.atomic():
            edition = create_source_edition(
                source_file=copied,
                work_title=title,
                author=author,
                description=description,
                original_language=language,
                publication_year=publication_year,
                language=language,
            )
            edition.external_job_id = suggestion_id
            edition.save(update_fields=["external_job_id", "updated_at"])
    return edition, True


class SourceIngestConflict(RuntimeError):
    """The request's id already names something other than a source ingest."""


# How long a live fetch that came to nothing is kept: Almonium reads why it failed within
# minutes, and a day leaves the failure on the dashboard for whoever looks the next morning.
ABANDONED_LIVE_INGEST_AGE = timedelta(days=1)


def clear_abandoned_live_ingests() -> int:
    """Remove what live fetches that never got a text left behind; return how many.

    Every try a reader makes is its own edition and work (the request's id keys it), so a
    library that is down for an evening leaves a row per try with no file and no text.
    Only those go: fetched live, the download failed, never published, not one paragraph
    stored, and old enough that nobody is still asking about it. Called when the next
    live text is asked for, so no timer is needed.
    """

    stale = Edition.objects.filter(
        source_download__live=True,
        source_download__status=SourceDownload.Status.FAILED,
        source_download__updated_at__lt=timezone.now() - ABANDONED_LIVE_INGEST_AGE,
        published_at__isnull=True,
        blocks__isnull=True,
    ).exclude(status=Edition.Status.PUBLISHED)
    removed = 0
    for edition in stale.select_related("work"):
        work = edition.work
        try:
            with transaction.atomic():
                edition.delete()
                if not work.editions.exists():
                    work.delete()
        except ProtectedError:
            # something was made from it after all; it is not abandoned
            continue
        removed += 1
    return removed


def create_source_ingest(
    *,
    external_id: uuid.UUID,
    download_url: str,
    source_kind: str,
    source_page_url: str,
    title: str,
    author: str,
    language: str,
    publication_year: int | None = None,
    levels: list[str] | None = None,
    languages: list[str] | None = None,
    live: bool = False,
    fallbacks: list[dict[str, str]] | None = None,
    shelf_only: bool = False,
) -> tuple[Edition, bool]:
    """Seed a public catalogue edition whose text a worker fetches from a free library.

    ``live`` says a reader is waiting for the text: it is fetched and made readable on
    the live queue (``tasks.queue_source_download``), a library that is down is not waited
    for, and the book goes to the shelf as it arrives (``tasks.publishes_as_arrived``).
    ``fallbacks`` are other free texts of the same book, tried in order when this one
    cannot be had.

    ``levels`` and ``languages`` name what to make of the text once it is on the shelf; the
    factory (``productions/factory.py``) starts that production when the shelf pipeline ends.

    ``shelf_only`` is a book brought in for the shelf alone (``book_queues.bring_in``): its
    original goes to the shelf as it arrives, without a judged level or a source check.

    The edition exists at once, without a file, so the product API can watch
    it; ``tasks.download_source_edition`` fetches the EPUB, attaches it and
    starts the same pipeline an upload starts. The request's id keys the call:
    a repeat returns the edition it already made, even while two race.
    The link must already have passed ``source_download.check_download_url``.
    """

    existing = _source_ingest_by_id(external_id)
    if existing is not None:
        return existing, False
    if Edition.objects.filter(external_job_id=external_id).exists():
        raise SourceIngestConflict("This id already names another kind of job.")

    from almonium_studio.sources.tasks import queue_source_download

    if live:
        clear_abandoned_live_ingests()
    try:
        with transaction.atomic():
            edition = _create_catalogue_edition(
                source_file=None,
                work_title=title,
                author=author,
                original_language=language,
                publication_year=publication_year,
                language=language,
            )
            edition.external_job_id = external_id
            edition.save(update_fields=["external_job_id", "updated_at"])
            SourceDownload.objects.create(
                edition=edition,
                external_id=external_id,
                source_kind=source_kind,
                source_page_url=source_page_url,
                download_url=download_url,
                production=(
                    {"levels": list(levels or []), "languages": list(languages or [])}
                    if levels or languages
                    else {}
                ),
                live=live,
                shelf_only=shelf_only,
                fallbacks=[dict(fallback) for fallback in fallbacks or []],
            )
            transaction.on_commit(lambda: queue_source_download(str(edition.id), live=live))
    except IntegrityError:
        existing = _source_ingest_by_id(external_id)
        if existing is None:
            raise
        return existing, False
    return edition, True


def _source_ingest_by_id(external_id: uuid.UUID) -> Edition | None:
    return (
        Edition.objects.select_related("work", "source_download")
        .filter(source_download__external_id=external_id)
        .first()
    )


@transaction.atomic
def create_private_import(
    *,
    import_id: uuid.UUID,
    owner_id: uuid.UUID,
    owner_label: str,
    source_file: File,
    title: str = "",
    author: str = "",
    description: str = "",
    language: str = "",
    publication_year: int | None = None,
) -> Edition:
    """Create an opaque, user-owned edition without exposing a catalog slug.

    Bibliographic fields are optional: whatever the owner leaves blank is read
    from the file header after ingestion and refined by the metadata stage.
    """
    existing = Edition.objects.filter(id=import_id, work__owner_id=owner_id).first()
    if existing:
        return existing

    from almonium_studio.catalog.metadata import initial_provenance

    title, author = calm_title(title), calm_title(author)
    private_slug = f"private-{import_id}"
    work = Work.objects.create(
        slug=private_slug,
        title=title,
        author=author,
        description=description,
        original_language=language,
        publication_year=publication_year,
        visibility=Work.Visibility.PRIVATE,
        owner_id=owner_id,
        owner_label=owner_label,
        metadata_provenance=initial_provenance(
            title=title,
            author=author,
            description=description,
            language=language,
            publication_year=publication_year,
        ),
    )
    edition = Edition.objects.create(
        id=import_id,
        slug=private_slug,
        work=work,
        title=title,
        author=author,
        language=language,
        edition_type=Edition.EditionType.ORIGINAL,
        source_file=source_file,
        status=Edition.Status.QUEUED,
    )

    from almonium_studio.sources.tasks import process_book_pipeline

    transaction.on_commit(lambda: process_book_pipeline.delay(str(edition.id)))
    return edition


@transaction.atomic
def persist_artifact(edition: Edition, artifact: BookArtifact, run: PipelineRun) -> None:
    book_lock.take(edition)
    # A canonical original roots the work's block tree: every generated
    # edition copies its block groups instead of inferring a correspondence.
    # The groups are minted here, at normalization, and survive a re-run for
    # every block id that survives, so the parallels built from the previous
    # normalization stay attached to the text they translate.
    canonical = edition.parallel_role == Edition.ParallelRole.CANONICAL
    previous_groups: dict[str, uuid.UUID] = {}
    if canonical:
        previous_groups = {
            block_id: group
            for block_id, group in edition.blocks.filter(align_group__isnull=False).values_list(
                "block_id", "align_group"
            )
        }

    edition.chapters.all().delete()
    edition.warnings.all().delete()

    chapter_numbers = sorted({block.chapter for block in artifact.blocks})
    chapters = {
        number: Chapter.objects.create(edition=edition, sequence=number)
        for number in chapter_numbers
    }
    block_rows: list[ContentBlock] = []
    for block in artifact.blocks:
        block_rows.append(
            ContentBlock(
                edition=edition,
                chapter=chapters[block.chapter],
                block_id=block.block_id,
                sequence=block.seq,
                block_type=block.type.value,
                text=block.text,
                sentences=[sentence.model_dump(mode="json") for sentence in block.sentences],
                source_ref=block.source_ref or "",
                attributes=block.attributes,
                align_group=(
                    (previous_groups.get(block.block_id) or uuid.uuid4()) if canonical else None
                ),
            )
        )
    ContentBlock.objects.bulk_create(block_rows, batch_size=1000)

    headings: dict[int, str] = {}
    for block in artifact.blocks:
        if (
            block.type.value == "heading"
            and block.chapter not in headings
            and not block.attributes.get("part")  # a part label joined from a heading-only chapter
        ):
            headings[block.chapter] = block.text[:500]
    for number, title in headings.items():
        chapters[number].title = title
    # the title page, a dedication, a preface: adapted as far as they go, never the level
    cut_by_size = {
        block.chapter for block in artifact.blocks if block.attributes.get("cut") == "size"
    }
    prose: dict[int, list[str]] = {number: [] for number in chapter_numbers}
    for block in artifact.blocks:
        if block.type.value != "heading":
            prose[block.chapter].append(block.text)
    roles = chapter_roles(
        [chapters[number].title for number in chapter_numbers],
        book_title=edition.title,
        author=edition.author,
        cut_by_size={chapter_numbers.index(n) for n in cut_by_size if n in chapter_numbers},
        prose=[prose_words(prose[number]) for number in chapter_numbers],
    )
    for number, role in zip(chapter_numbers, roles, strict=True):
        chapters[number].analysis_role = role
    for number in further_pieces(artifact.blocks):
        chapters[number].continues = True
    Chapter.objects.bulk_update(list(chapters.values()), ["title", "analysis_role", "continues"])

    QAWarning.objects.bulk_create(
        [
            QAWarning(
                edition=edition,
                pipeline_run=run,
                code=warning.code,
                severity=ingestion_warning_severity(warning.code),
                message=warning.message,
                source_ref=warning.source_ref or "",
            )
            for warning in artifact.warnings
        ]
    )

    edition.schema_version = artifact.schema_version
    edition.source_sha256 = artifact.edition.source.sha256
    edition.word_count = sum(len(block.text.split()) for block in artifact.blocks)
    has_actionable_warnings = any(
        ingestion_warning_severity(warning.code) != IngestionWarningSeverity.INFO
        for warning in artifact.warnings
    )
    edition.status = (
        Edition.Status.READY
        if edition.work.visibility == Work.Visibility.PRIVATE
        else Edition.Status.REVIEW
        if has_actionable_warnings
        else Edition.Status.READY
    )
    edition.save(
        update_fields=[
            "schema_version",
            "source_sha256",
            "word_count",
            "status",
            "updated_at",
        ]
    )


@transaction.atomic
def release_private_import(
    *, edition: Edition, reviewer: AbstractBaseUser, notes: str = ""
) -> ReviewDecision | None:
    """Release operator-corrected private content to its owner without publication."""

    if edition.work.visibility != Work.Visibility.PRIVATE:
        raise ValueError("Only private imports can use the owner release workflow.")
    if not edition.blocks.exists():
        raise ValueError("This import has no normalized content to release.")
    if edition.status not in {Edition.Status.FAILED, Edition.Status.REVIEW, Edition.Status.READY}:
        raise ValueError("Wait for processing to finish before releasing this import.")

    decision = None
    if edition.status != Edition.Status.READY:
        decision = ReviewDecision.objects.create(
            edition=edition,
            reviewer=reviewer,
            notes=notes,
            source_sha256=edition.source_sha256,
            actionable_warning_count=edition.warnings.exclude(
                severity=QAWarning.Severity.INFO
            ).count(),
        )
        edition.status = Edition.Status.READY
        edition.save(update_fields=["status", "updated_at"])

    from almonium_studio.publishing.tasks import report_private_import_available

    transaction.on_commit(lambda: report_private_import_available.delay(str(edition.id)))
    return decision
