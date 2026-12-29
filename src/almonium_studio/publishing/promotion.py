"""Carrying a finished edition to another environment without reprocessing it.

Every environment runs its own processor, and its product API reads book text
from that processor alone. So a book that was ingested, aligned, analysed and
reviewed locally does not exist on staging until its data is carried there.
Running the pipeline again would pay every model call a second time; a bundle
carries the results instead.

A bundle is a zip holding ``manifest.json`` and the uploaded source files. The
manifest lists the edition, every edition it was generated from, and each
edition's rows: chapters, blocks, revisions, pipeline runs, artifacts, quality
findings, warnings, review decisions and alignments. Primary keys travel with
the rows, because artifact payloads and alignment groups refer to blocks and
chapters by id, so the same edition has the same ids in every environment.

Only current artifacts travel. Every text revision retires the edition's
artifacts and the refresh regenerates them, so an edited edition accumulates
retired lexical profiles and sentence alignments that nothing reads but that
would dominate the bundle. A retired artifact still travels while a quality
finding points at it, because the finding's row names it.

Two things stay behind on purpose. The AI run ledger records what this
environment paid, and each product API sums its own processor's ledger, so a
copied ledger would count the same money twice. And publication state belongs
to the environment: the target decides when its own product API learns about
the book.
"""

from __future__ import annotations

import hashlib
import io
import json
import logging
import os
import zipfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.serializers.json import DjangoJSONEncoder
from django.db import connection, transaction
from django.db.migrations.recorder import MigrationRecorder
from django.db.models import F, Q
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from almonium_studio import __version__
from almonium_studio.alignment.alignment_evidence import payloads_for
from almonium_studio.catalog import book_lock
from almonium_studio.catalog.models import (
    AlignmentGroupReview,
    BlockAlignment,
    Chapter,
    ChapterAlignment,
    ContentBlock,
    ContentBlockRevision,
    Edition,
    EditionArtifact,
    GlossNote,
    PipelineRun,
    QAWarning,
    ReviewDecision,
    SourceDownload,
    TextQualityFinding,
    Work,
)
from almonium_studio.levels.samples import make_room_for
from almonium_studio.publishing import edition_pieces, reader_copy

logger = logging.getLogger(__name__)

# Bump when the manifest's shape changes. A target running an older build
# refuses a newer bundle instead of silently dropping what it does not know.
BUNDLE_SCHEMA_VERSION = 10
PIECE_BUNDLE_SCHEMA_VERSION = 11
MANIFEST_NAME = "manifest.json"

# Runs that describe what an environment did with its own product API, or
# with other environments, and so never describe the edition itself.
LOCAL_RUN_STAGES = (PipelineRun.Stage.PUBLISH, PipelineRun.Stage.PROMOTE)


class PromotionError(RuntimeError):
    pass


class PieceConflict(PromotionError):
    """The receiver no longer has data it offered for reuse."""

    code = "edition_pieces_changed"


@dataclass(frozen=True)
class PromotionTarget:
    """Another deployment of this service that finished editions are copied to.

    Targets are deployment configuration, like the product API's publisher
    secret: ``ALMONIUM_STUDIO_PROMOTION_TARGETS`` names them as
    ``name=https://host`` pairs and ``ALMONIUM_STUDIO_PROMOTION_TOKEN_<NAME>``
    holds the token that target accepts. Which environments may write to which
    is therefore decided in the infrastructure vaults, never on a page.
    """

    name: str
    base_url: str
    token: str


def promotion_targets() -> list[PromotionTarget]:
    """The targets this environment is configured to push to, tokens present."""

    targets = []
    for entry in os.getenv("ALMONIUM_STUDIO_PROMOTION_TARGETS", "").split(","):
        name, _, base_url = entry.strip().partition("=")
        name, base_url = name.strip(), base_url.strip().rstrip("/")
        if not name or not base_url:
            continue
        token = os.getenv(f"ALMONIUM_STUDIO_PROMOTION_TOKEN_{name.upper()}", "")
        if token:
            targets.append(PromotionTarget(name=name, base_url=base_url, token=token))
    return targets


def promotion_target(name: str | None) -> PromotionTarget | None:
    return next((target for target in promotion_targets() if target.name == name), None)


def accepted_promotion_token() -> str:
    """The token this environment requires from a source that pushes here."""

    return os.getenv("ALMONIUM_STUDIO_PROMOTION_TOKEN", "")


# --------------------------------------------------------------------------
# Row shapes. Every list is the exact set of columns that travels; a column
# added to a model does not travel until it is named here. Bump the bundle
# schema if a change alters the serialized data or what the importer requires.

WORK_FIELDS = [
    "id",
    "slug",
    "title",
    "author",
    "description",
    "original_language",
    "publication_year",
    "cover_url",
    "visibility",
    "metadata_provenance",
    "metadata_detected_at",
    "metadata_confirmed_at",
    # The floor and its evidence are found where the judge and audit ran;
    # the receiving environment keeps them rather than recomputing from a
    # ledger it does not have.
    "adapts_to",
    "adaptation_evidence",
    "created_at",
    "updated_at",
]
EDITION_FIELDS = [
    "id",
    "slug",
    "work_id",
    "source_edition_id",
    "title",
    "author",
    "description",
    "language",
    "edition_type",
    "translator",
    "literary_register",
    "cefr_level",
    "cefr_level_source",
    "parallel_role",
    "schema_version",
    "status",
    "word_count",
    "source_sha256",
    "created_at",
    "updated_at",
]
CHAPTER_FIELDS = [
    "id",
    "edition_id",
    "sequence",
    "title",
    "analysis_role",
    "created_at",
    "updated_at",
]
BLOCK_FIELDS = [
    "id",
    "edition_id",
    "chapter_id",
    "block_id",
    "sequence",
    "block_type",
    "text",
    "sentences",
    "align_group",
    "source_ref",
    "attributes",
    "created_at",
    "updated_at",
]
REVISION_FIELDS = [
    "id",
    "edition_id",
    "block_id",
    "stable_block_id",
    "previous_text",
    "revised_text",
    "notes",
    "created_at",
    "updated_at",
]
RUN_FIELDS = [
    "id",
    "edition_id",
    "stage",
    "status",
    "idempotency_key",
    "processor_version",
    "input_hash",
    "progress",
    "confidence",
    "started_at",
    "finished_at",
    "summary",
    "error",
    "created_at",
    "updated_at",
]
ARTIFACT_FIELDS = [
    "id",
    "edition_id",
    "chapter_id",
    "pipeline_run_id",
    "kind",
    "schema_version",
    "input_hash",
    "processor_version",
    "payload",
    "is_current",
    "created_at",
    "updated_at",
]
GLOSS_FIELDS = [
    "scope",
    "id",
    "edition_id",
    "chapter_id",
    "block_id",
    "pipeline_run_id",
    "source_text_hash",
    "start_offset",
    "end_offset",
    "quote",
    "body",
    "status",
    "reviewed_at",
    "created_at",
    "updated_at",
]
FINDING_FIELDS = [
    "id",
    "edition_id",
    "pipeline_run_id",
    "artifact_id",
    "block_id",
    "stable_block_id",
    "input_hash",
    "fingerprint",
    "code",
    "status",
    "start_offset",
    "end_offset",
    "original_text",
    "suggested_text",
    "confidence",
    "message",
    "evidence",
    "reviewed_at",
    "created_at",
    "updated_at",
]
WARNING_FIELDS = [
    "id",
    "edition_id",
    "pipeline_run_id",
    "block_id",
    "code",
    "severity",
    "message",
    "source_ref",
    "resolved_at",
    "created_at",
    "updated_at",
]
DECISION_FIELDS = [
    "id",
    "edition_id",
    "decision",
    "notes",
    "source_sha256",
    "actionable_warning_count",
    "created_at",
    "updated_at",
]
GROUP_REVIEW_FIELDS = [
    "id",
    "target_edition_id",
    "group_id",
    "decision",
    "source_block_ids",
    "target_block_ids",
    "notes",
    "created_at",
    "updated_at",
]
BLOCK_ALIGNMENT_FIELDS = [
    "id",
    "source_edition_id",
    "target_edition_id",
    "source_block_id",
    "target_block_id",
    "group_id",
    "confidence",
    "strategy",
    "created_at",
    "updated_at",
]
CHAPTER_ALIGNMENT_FIELDS = [
    "id",
    "source_edition_id",
    "target_edition_id",
    "source_chapter_id",
    "target_chapter_id",
    "group_id",
    "confidence",
    "strategy",
    "created_at",
    "updated_at",
]

# Each table an edition owns: the manifest key, the model, the columns that
# travel, the user column that becomes a username, the field that scopes the
# rows to their edition, and the order rows are written in.
EDITION_TABLES = [
    ("chapters", Chapter, CHAPTER_FIELDS, None, "edition_id"),
    ("blocks", ContentBlock, BLOCK_FIELDS, None, "edition_id"),
    ("pipeline_runs", PipelineRun, RUN_FIELDS, None, "edition_id"),
    ("artifacts", EditionArtifact, ARTIFACT_FIELDS, None, "edition_id"),
    ("glosses", GlossNote, GLOSS_FIELDS, "reviewed_by", "edition_id"),
    ("block_revisions", ContentBlockRevision, REVISION_FIELDS, "editor", "edition_id"),
    ("text_quality_findings", TextQualityFinding, FINDING_FIELDS, "reviewed_by", "edition_id"),
    ("warnings", QAWarning, WARNING_FIELDS, "resolved_by", "edition_id"),
    ("review_decisions", ReviewDecision, DECISION_FIELDS, "reviewer", "edition_id"),
    (
        "alignment_group_reviews",
        AlignmentGroupReview,
        GROUP_REVIEW_FIELDS,
        "reviewer",
        "target_edition_id",
    ),
    ("chapter_alignments", ChapterAlignment, CHAPTER_ALIGNMENT_FIELDS, None, "target_edition_id"),
    ("block_alignments", BlockAlignment, BLOCK_ALIGNMENT_FIELDS, None, "target_edition_id"),
]
PIECE_TABLES = tuple(key for key, *_ in EDITION_TABLES)

DATETIME_COLUMNS = {
    "created_at",
    "updated_at",
    "started_at",
    "finished_at",
    "resolved_at",
    "reviewed_at",
    "metadata_detected_at",
    "metadata_confirmed_at",
}


# --------------------------------------------------------------------------
# What this environment is.


def origin_label() -> str:
    """The name other environments know this one by: its public host, or local."""

    local = {"localhost", "127.0.0.1", "0.0.0.0", "host.docker.internal", "testserver", "*"}
    for host in settings.ALLOWED_HOSTS:
        if host not in local:
            return host
    return "local"


def catalog_migration() -> str:
    """The newest catalog migration applied here, for diagnostics."""

    applied = MigrationRecorder(connection).applied_migrations()
    names = [name for app, name in applied if app == "catalog"]
    return max(names) if names else ""


def capabilities(slugs: list[str] | None = None) -> dict[str, Any]:
    """What a source has to know before pushing here, plus what we hold."""

    editions = Edition.objects.filter(slug__in=slugs or []).only(
        "slug", "id", "status", "source_sha256", "promotion_fingerprint"
    )
    return {
        "processor_version": __version__,
        "bundle_schema_version": BUNDLE_SCHEMA_VERSION,
        "catalog_migration": catalog_migration(),
        "origin": origin_label(),
        "preserve_sources": True,
        "source_references": True,
        "piece_bundle_schema_version": PIECE_BUNDLE_SCHEMA_VERSION,
        "reader_piece_schema_version": reader_copy.READER_PIECE_SCHEMA,
        "editions": {
            edition.slug: {
                "id": str(edition.id),
                "status": edition.status,
                "source_sha256": edition.source_sha256,
                "promotion_fingerprint": edition.promotion_fingerprint,
            }
            for edition in editions
        },
    }


def compatibility_problem(target: dict[str, Any]) -> str:
    """Why a bundle made here cannot be imported by that target, or empty."""

    schema = target.get("bundle_schema_version")
    if schema != BUNDLE_SCHEMA_VERSION:
        return (
            f"The target understands bundle schema {schema}, this build writes "
            f"{BUNDLE_SCHEMA_VERSION}. Use builds that support the same bundle schema."
        )
    return ""


def source_compatibility_problem(source: dict[str, Any]) -> str:
    """Why a bundle written by that environment cannot land here, or empty."""

    schema = source.get("bundle_schema_version")
    if schema != BUNDLE_SCHEMA_VERSION:
        return (
            f"{source.get('origin') or 'The source'} writes bundle schema {schema}, this "
            f"build reads {BUNDLE_SCHEMA_VERSION}. Use builds that support the same bundle schema."
        )
    return ""


# --------------------------------------------------------------------------
# Export.


def promotion_chain(edition: Edition) -> list[Edition]:
    """The edition and everything it was generated from, sources first."""

    chain: list[Edition] = []
    current: Edition | None = edition
    while current is not None:
        chain.append(current)
        current = current.source_edition
    chain.reverse()
    return chain


def promotion_blocker(edition: Edition) -> str:
    """Why this edition cannot leave this environment yet, or an empty string."""

    if edition.work.visibility != Work.Visibility.PUBLIC:
        return "Private imports belong to their owner and are never promoted."
    for item in promotion_chain(edition):
        if item.status not in {Edition.Status.READY, Edition.Status.PUBLISHED}:
            what = "This edition" if item.id == edition.id else f"Its source {item.slug}"
            return (
                f"{what} has not passed review yet ({item.get_status_display().lower()}); "
                "only reviewed editions travel."
            )
    return ""


def exportable_editions() -> list[Edition]:
    """Every edition that may leave this environment, in slug order."""

    candidates = (
        Edition.objects.filter(
            status__in=[Edition.Status.READY, Edition.Status.PUBLISHED],
            work__visibility=Work.Visibility.PUBLIC,
        )
        .select_related("work", "source_edition")
        .order_by("slug")
    )
    return [edition for edition in candidates if not promotion_blocker(edition)]


def awaiting_levels(edition_ids: list) -> set:
    """Which of these editions a reader opened as they arrived and nobody has rated yet.

    A text fetched while its reader waited (``SourceDownload.live``) is on the shelf with a
    stand-in level and no adaptations. The host that owns the plan accounts reads this mark,
    pulls the edition and makes the rest (``factory.start_live_levels``). An edition with a
    job still queued or running here is left out until it settles, so what is pulled is whole.
    """

    waiting = set(
        SourceDownload.objects.filter(
            live=True,
            edition_id__in=edition_ids,
            edition__status=Edition.Status.PUBLISHED,
            edition__cefr_level__isnull=True,
            edition__source_edition__isnull=True,
        ).values_list("edition_id", flat=True)
    )
    if not waiting:
        return waiting
    busy = PipelineRun.objects.filter(
        edition_id__in=waiting,
        status__in=[PipelineRun.Status.QUEUED, PipelineRun.Status.RUNNING],
    ).values_list("edition_id", flat=True)
    return waiting - set(busy)


def export_listing(*, reader: bool = False) -> dict[str, Any]:
    """What a puller has to know: what this build writes, and what may leave.

    Each entry names its source edition and its last change timestamp (``None``
    when this environment holds an unmodified imported copy), so a puller can
    tell whether this environment has editions or edits it does not hold yet.
    """

    from datetime import timedelta

    from django.db.models import Max

    editions = list(exportable_editions())
    ids = [edition.id for edition in editions]
    # For an imported edition, only changes strictly after promoted_at count as
    # edits made in this environment (import_bundle stamps updated_at on arrival).
    changed: dict[Any, datetime | None] = {}
    for edition in editions:
        edited_after_import = (
            edition.updated_at is not None
            and edition.promoted_at is not None
            and edition.updated_at > edition.promoted_at + timedelta(seconds=5)
        )
        changed[edition.id] = (
            edition.updated_at if edition.promoted_at is None or edited_after_import else None
        )
    promoted_at_by_id = {edition.id: edition.promoted_at for edition in editions}
    if ids:
        for model, extra in (
            (ContentBlockRevision, {}),
            (EditionArtifact, {"is_current": True}),
        ):
            for row in (
                model.objects.filter(edition_id__in=ids, **extra)
                .values("edition_id")
                .annotate(last=Max("created_at"))
            ):
                last = row["last"]
                if not last:
                    continue
                promoted_at = promoted_at_by_id.get(row["edition_id"])
                if promoted_at is not None and last <= promoted_at + timedelta(seconds=5):
                    continue
                prev = changed.get(row["edition_id"])
                if prev is None or last > prev:
                    changed[row["edition_id"]] = last
    unrated = awaiting_levels(ids)
    from almonium_studio.publishing.sync import listing_extras

    # the sync's view: each published edition's fingerprint as known now, and the removals
    # made here that spread (publishing/sync.py); a build without them is not synced with
    extras = listing_extras(
        [e for e in editions if e.status == Edition.Status.PUBLISHED], reader=reader
    )
    return {
        **extras,
        "processor_version": __version__,
        "bundle_schema_version": BUNDLE_SCHEMA_VERSION,
        "catalog_migration": catalog_migration(),
        "origin": origin_label(),
        "held_editions": [
            str(edition_id)
            for edition_id in Edition.objects.filter(
                keep_unpublished=True, work__visibility=Work.Visibility.PUBLIC
            ).values_list("id", flat=True)
        ],
        "editions": [
            {
                "slug": edition.slug,
                "id": str(edition.id),
                "status": edition.status,
                "language": edition.language,
                "source_edition": edition.source_edition.slug if edition.source_edition else None,
                "changed_at": changed[edition.id].isoformat() if changed.get(edition.id) else None,
                "awaiting_levels": edition.id in unrated,
                # the host that makes the levels leaves a long book where it is
                # (productions/long_books.py)
                "word_count": edition.word_count,
            }
            for edition in editions
        ],
    }


def _row(instance, fields: list[str], user_field: str | None) -> dict[str, Any]:
    row = {name: getattr(instance, name) for name in fields}
    if user_field:
        user = getattr(instance, user_field)
        row[f"{user_field}_username"] = user.get_username() if user else None
    return row


def _edition_section(
    edition: Edition, *, reader: bool = False, working: bool = False
) -> dict[str, Any]:
    section: dict[str, Any] = {"edition": _row(edition, EDITION_FIELDS, None)}
    # A generated or legacy-imported edition has no upload; its text is its blocks.
    if edition.sample:
        # said only of a sample, so a build that does not know the word reads every other bundle
        section["edition"]["sample"] = True
    section["edition"]["source_file"] = (
        Path(edition.source_file.name).name if edition.source_file else None
    )
    if reader:
        section["edition"]["source_file"] = None
        section["reader_supplements"] = reader_copy.supplements(edition)
    for key, model, fields, user_field, scope in EDITION_TABLES:
        if reader and key not in reader_copy.TABLES:
            section[key] = []
            continue
        queryset = model.objects.filter(**{scope: edition.id}).order_by("id")
        if model is PipelineRun:
            queryset = queryset.exclude(stage__in=LOCAL_RUN_STAGES).exclude(
                status__in=[PipelineRun.Status.QUEUED, PipelineRun.Status.RUNNING]
            )
        if model is EditionArtifact:
            if reader:
                queryset = reader_copy.export_artifacts(queryset, edition).select_related(
                    "pipeline_run"
                )
            elif not working:
                queryset = queryset.filter(
                    Q(is_current=True) | Q(text_quality_findings__edition_id=edition.id)
                ).distinct()
        if reader and model is GlossNote:
            queryset = reader_copy.glosses(queryset)
        if user_field:
            queryset = queryset.select_related(user_field)
        if model is EditionArtifact:
            artifacts = list(queryset)
            payloads = payloads_for(artifacts)
            section[key] = []
            for item in artifacts:
                if item.id not in payloads:
                    continue
                row = {**_row(item, fields, user_field), "payload": payloads[item.id]}
                section[key].append(reader_copy.artifact_row(row, item) if reader else row)
        else:
            section[key] = [_row(item, fields, user_field) for item in queryset]
            if reader and model is GlossNote:
                for row in section[key]:
                    row.update(pipeline_run_id=None, reviewed_by_username=None)
    return section


class _Encoder(DjangoJSONEncoder):
    """Django's encoder, but with the microseconds a row's ordering depends on."""

    def default(self, o):
        if isinstance(o, datetime):
            return o.isoformat()
        return super().default(o)


def _canonical(payload: Any) -> bytes:
    return json.dumps(payload, cls=_Encoder, sort_keys=True, separators=(",", ":")).encode()


def _fingerprint(section: dict[str, Any]) -> str:
    return hashlib.sha256(_canonical(section)).hexdigest()


def _without_usernames(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: _without_usernames(item)
            for key, item in value.items()
            if not key.endswith("_username")
        }
    if isinstance(value, list):
        return [_without_usernames(item) for item in value]
    return value


def edition_content_fingerprint(section: dict[str, Any]) -> str:
    """Compare the edition independently of publication, local storage, and reviewers."""
    content = {key: value for key, value in section.items() if key != "fingerprint"}
    content["edition"] = {
        key: value
        for key, value in section["edition"].items()
        if key not in ("status", "updated_at", "source_file")
    }
    return _fingerprint(_without_usernames(content))


def piece_inventory(slug: str, *, reader: bool = False) -> dict[str, Any]:
    """The pieces of one installed public edition that the sender may reuse."""

    edition = Edition.objects.filter(
        slug=slug,
        work__visibility=Work.Visibility.PUBLIC,
        status=Edition.Status.PUBLISHED,
        keep_unpublished=False,
    ).first()
    if edition is None:
        return {}
    pieces = edition_pieces.split(_edition_section(edition, reader=reader), PIECE_TABLES)
    return {
        "id": str(edition.id),
        "pieces": {key: _fingerprint(piece) for key, piece in pieces.items()},
        "source_sha256": (
            edition.source_sha256
            if edition.source_file and edition.source_file.storage.exists(edition.source_file.name)
            else ""
        ),
    }


def _transfer_manifest(manifest: dict, inventory: dict) -> dict:
    target = manifest["editions"][-1]
    row = target["edition"]
    if inventory.get("id") != str(row["id"]):
        return manifest
    installed = inventory.get("pieces", {})
    reused = {}
    pieces = edition_pieces.split(target, PIECE_TABLES)
    for key, digest in installed.items():
        if key in pieces and _fingerprint(pieces[key]) == digest:
            reused[key] = digest
            del pieces[key]
    source_reused = bool(
        row["source_file"]
        and row["source_sha256"]
        and row["source_sha256"] == inventory.get("source_sha256")
    )
    if not reused and not source_reused:
        return manifest
    return {
        **manifest,
        "bundle_schema_version": (
            reader_copy.READER_PIECE_SCHEMA
            if manifest["bundle_schema_version"] == reader_copy.READER_SCHEMA
            else PIECE_BUNDLE_SCHEMA_VERSION
        ),
        "editions": [
            *manifest["editions"][:-1],
            edition_pieces.join(target, PIECE_TABLES, pieces.values()),
        ],
        "reused_pieces": reused,
        "source_file_reused": source_reused,
    }


def _restore_pieces(section: dict, previous: dict | None, reused: dict) -> dict:
    if not previous:
        raise PieceConflict("The destination edition is no longer available for reuse.")
    installed = edition_pieces.split(previous, PIECE_TABLES)
    carried = {table: section[table] for table in PIECE_TABLES}
    shared = []
    for key, digest in reused.items():
        piece = installed.get(key)
        if piece is None or _fingerprint(piece) != digest:
            raise PieceConflict(f"The installed pieces of {section['edition']['slug']} changed.")
        shared.append(piece)
    restored = edition_pieces.join(section, PIECE_TABLES, [carried, *shared])
    content = {key: value for key, value in restored.items() if key != "fingerprint"}
    if _fingerprint(content) != section["fingerprint"]:
        raise PromotionError("Reassembled edition pieces do not match the sent fingerprint.")
    return restored


def work_fingerprint(row: dict[str, Any]) -> str:
    return _fingerprint({key: value for key, value in row.items() if key != "updated_at"})


def build_manifest(
    edition: Edition, *, reference_sources: set[str] | None = None, reader: bool = False
) -> dict[str, Any]:
    chain = promotion_chain(edition)
    works: dict[Any, Work] = {}
    editions = []
    references = []
    for item in chain:
        works[item.work_id] = item.work
        if item.id != edition.id and str(item.id) in (reference_sources or ()):
            references.append(_source_reference(item))
            continue
        section = _edition_section(item, reader=reader)
        section["fingerprint"] = _fingerprint(section)
        editions.append(section)
    works_rows = [_row(work, WORK_FIELDS, None) for work in works.values()]
    return {
        "bundle_schema_version": reader_copy.READER_SCHEMA if reader else BUNDLE_SCHEMA_VERSION,
        "processor_version": __version__,
        "catalog_migration": catalog_migration(),
        "origin": origin_label(),
        "exported_at": timezone.now(),
        "edition_slug": edition.slug,
        # The content's own digest: the same editions bundled again tomorrow
        # hash the same, whatever the export time or origin says.
        "bundle_hash": _fingerprint(
            [
                *references,
                *[section["fingerprint"] for section in editions],
            ]
        ),
        **({"source_references": references} if references else {}),
        "works": [reader_copy.work_row(row) for row in works_rows] if reader else works_rows,
        "editions": editions,
    }


def export_bundle(
    edition: Edition, *, preserve_sources: set[str] | None = None, reader: bool = False
) -> bytes:
    """Serialize the edition and its sources into a zip an import can replay."""
    data, _ = export_bundle_with_manifest(edition, preserve_sources=preserve_sources, reader=reader)
    return data


def export_bundle_with_manifest(
    edition: Edition,
    *,
    preserve_sources: set[str] | None = None,
    reference_sources: set[str] | None = None,
    inventory: dict | None = None,
    reader: bool = False,
) -> tuple[bytes, dict[str, Any]]:
    """Give the sender the exact snapshot it sent without unpacking its own ZIP."""
    blocked = promotion_blocker(edition)
    if blocked:
        raise PromotionError(blocked)
    if reader and edition.status != Edition.Status.PUBLISHED:
        raise PromotionError("Routine sync only exports published editions.")
    if not reader and edition.reader_supplements is not None:
        raise PromotionError("Import the working copy before exporting a full promotion.")
    manifest = build_manifest(edition, reference_sources=reference_sources, reader=reader)
    if preserve_sources:
        manifest["preserve_sources"] = sorted(preserve_sources)
    return serialize_bundle(edition, manifest, inventory=inventory), manifest


def serialize_bundle(edition: Edition, manifest: dict, *, inventory: dict | None = None) -> bytes:
    """Write a complete snapshot or a versioned transfer that reuses installed pieces."""

    transfer = _transfer_manifest(manifest, inventory) if inventory else manifest
    by_id = {str(item.id): item for item in promotion_chain(edition)}
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(MANIFEST_NAME, _canonical(transfer))
        for section in transfer["editions"]:
            row = section["edition"]
            if not row["source_file"]:
                continue
            if section is transfer["editions"][-1] and transfer.get("source_file_reused"):
                continue
            with by_id[str(row["id"])].source_file.open("rb") as handle:
                archive.writestr(f"sources/{row['id']}/{row['source_file']}", handle.read())
    return buffer.getvalue()


def bundle_hash(data: bytes) -> str:
    """The content's digest: the same editions bundled twice hash the same."""

    manifest, _archive = _read_manifest(data)
    return manifest["bundle_hash"]


# --------------------------------------------------------------------------
# Import.


def _parse(row: dict[str, Any]) -> dict[str, Any]:
    parsed = dict(row)
    for name in DATETIME_COLUMNS & parsed.keys():
        value = parsed[name]
        if isinstance(value, str):
            parsed[name] = parse_datetime(value)
    return parsed


def _read_manifest(data, *, working: bool = False) -> tuple[dict[str, Any], zipfile.ZipFile]:
    try:
        archive = zipfile.ZipFile(io.BytesIO(data) if isinstance(data, bytes) else data)
        if ("working-copy.json" in archive.namelist()) != working:
            raise PromotionError("Use the dedicated working-copy commands for a working archive.")
        manifest = json.loads(archive.read(MANIFEST_NAME))
    except (zipfile.BadZipFile, KeyError, json.JSONDecodeError) as error:
        raise PromotionError("This is not an edition bundle.") from error
    schema = manifest.get("bundle_schema_version")
    if schema in (PIECE_BUNDLE_SCHEMA_VERSION, reader_copy.READER_PIECE_SCHEMA):
        if not isinstance(manifest.get("reused_pieces"), dict) or not (
            manifest["reused_pieces"] or manifest.get("source_file_reused") is True
        ):
            raise PromotionError("A piece bundle must describe what it reuses.")
    elif schema not in (BUNDLE_SCHEMA_VERSION, reader_copy.READER_SCHEMA):
        raise PromotionError(
            f"Bundle schema {schema} is not the {BUNDLE_SCHEMA_VERSION} this build reads."
        )
    elif "reused_pieces" in manifest or "source_file_reused" in manifest:
        raise PromotionError("Edition piece references require a piece bundle.")
    return manifest, archive


def _usernames(manifest: dict[str, Any]) -> dict[str, Any]:
    wanted: set[str] = set()
    for section in manifest["editions"]:
        for key, _model, _fields, user_field, _scope in EDITION_TABLES:
            if user_field:
                wanted.update(
                    row[f"{user_field}_username"]
                    for row in section[key]
                    if row.get(f"{user_field}_username")
                )
    if not wanted:
        return {}
    users = get_user_model().objects.filter(username__in=wanted)
    return {user.get_username(): user for user in users}


def _upsert(model, rows: list[dict[str, Any]], fields: list[str]) -> None:
    """Insert or replace rows by primary key, keeping the timestamps they carry.

    An insert applies the models' automatic timestamps, which would date every
    promoted row at the import instead of when the work really happened, so
    the carried values are written back afterwards.
    """

    if not rows:
        return
    objects = [model(**row) for row in rows]
    stamps = {row["id"]: (row["created_at"], row["updated_at"]) for row in rows}
    model.objects.bulk_create(
        objects,
        update_conflicts=True,
        unique_fields=["id"],
        update_fields=[name for name in fields if name != "id"],
        batch_size=500,
    )
    for obj in objects:
        obj.created_at, obj.updated_at = stamps[obj.id]
    model.objects.bulk_update(objects, ["created_at", "updated_at"], batch_size=500)


def _slug_conflict(model, slug: str, row_id: str) -> None:
    if model.objects.filter(slug=slug).exclude(id=row_id).exists():
        raise PromotionError(
            f"A different {model.__name__.lower()} already uses the slug {slug} here; "
            "remove it before promoting this one."
        )


def _import_work(row: dict[str, Any], *, preserve: bool, reader: bool = False) -> tuple[str, bool]:
    if row["visibility"] != Work.Visibility.PUBLIC:
        raise PromotionError(f"Work {row['slug']} is a private import and cannot be promoted.")
    _slug_conflict(Work, row["slug"], row["id"])
    expected = work_fingerprint(row)
    current = (
        Work.objects.select_for_update(no_key=True)
        .filter(id=row["id"])
        .values(*WORK_FIELDS)
        .first()
    )
    current_view = reader_copy.work_row(current) if reader and current else current
    changed = current_view is None or work_fingerprint(current_view) != expected
    if changed:
        if preserve:
            raise PromotionError(f"Wait for the shared metadata of {row['slug']} to settle.")
        if reader and current:
            row = reader_copy.merge_work(row, current)
        _upsert(Work, [_parse(row)], WORK_FIELDS)
    return expected, changed


_SOURCE_CHAPTER_FIELDS = ("id", "sequence")
_SOURCE_BLOCK_FIELDS = (
    "id",
    "chapter_id",
    "block_id",
    "sequence",
    "block_type",
    "text",
    "sentences",
    "align_group",
)


_SOURCE_REFERENCE_FIELDS = ("id", "slug", "work_id", "source_edition_id", "language")


def _source_text(edition: Edition) -> tuple[list[dict], list[dict]]:
    return (
        list(edition.chapters.order_by("id").values(*_SOURCE_CHAPTER_FIELDS)),
        list(edition.blocks.order_by("id").values(*_SOURCE_BLOCK_FIELDS)),
    )


def _source_reference(edition: Edition) -> dict[str, Any]:
    return {
        **_row(edition, _SOURCE_REFERENCE_FIELDS, None),
        "text_hash": _fingerprint(_source_text(edition)),
    }


def _check_source_reference(reference: dict[str, Any]) -> None:
    source = (
        Edition.objects.select_for_update(no_key=True)
        .filter(id=reference["id"], status=Edition.Status.PUBLISHED, keep_unpublished=False)
        .first()
    )
    if source is None or _canonical(_source_reference(source)) != _canonical(reference):
        raise PromotionError(f"Wait for the source text of {reference['slug']} to settle.")


def _check_preserved_source(section: dict[str, Any]) -> None:
    row = section["edition"]
    current = (
        Edition.objects.select_for_update(no_key=True)
        .filter(id=row["id"], status=Edition.Status.PUBLISHED, keep_unpublished=False)
        .first()
    )
    if current is not None and current.language == row["language"]:
        actual = _source_text(current)
        expected = (
            [
                {key: chapter[key] for key in _SOURCE_CHAPTER_FIELDS}
                for chapter in section["chapters"]
            ],
            [{key: block[key] for key in _SOURCE_BLOCK_FIELDS} for block in section["blocks"]],
        )
        if _canonical(actual) == _canonical(expected):
            return
    raise PromotionError(f"Wait for the source text of {row['slug']} to settle.")


_ASIDE = 1_000_000  # past any real chapter or block number


def _import_edition(
    section: dict[str, Any],
    archive: zipfile.ZipFile,
    users: dict[str, Any],
    origin: str,
    existing: Edition | None,
    previous_section: dict[str, Any] | None,
    *,
    reader: bool = False,
    working: bool = False,
) -> Edition:
    row = _parse(section["edition"])
    source_name = row.pop("source_file")
    if not row.get("sample"):
        make_room_for(row["id"], row["slug"])
    _slug_conflict(Edition, row["slug"], row["id"])
    values = {name: row[name] for name in EDITION_FIELDS if name != "id"}
    values["sample"] = row.get("sample")
    # Publication is this environment's own state: the bundle's status says the
    # edition was reviewed, so it lands ready here unless it is already live.
    values["status"] = (
        Edition.Status.PUBLISHED
        if existing and existing.status == Edition.Status.PUBLISHED
        else Edition.Status.READY
    )
    if (
        working
        and row["status"] != Edition.Status.PUBLISHED
        and (not existing or existing.status != Edition.Status.PUBLISHED)
    ):
        values["status"] = row["status"]
    if working:
        values["working_copy"] = True
        if values["status"] == Edition.Status.READY:
            values["keep_unpublished"] = True
    values.update(
        promoted_from=origin,
        promoted_at=timezone.now(),
        promotion_fingerprint=section["fingerprint"],
        reader_supplements=section.get("reader_supplements") if reader else None,
    )
    reuse_source = (
        existing
        and existing.reader_supplements is None
        and existing.source_file
        and existing.source_sha256
        and existing.source_sha256 == row["source_sha256"]
    )
    if existing:
        edition = existing
        for name, value in values.items():
            setattr(edition, name, value)
    else:
        edition = Edition(id=row["id"], **values)
    previous_file = existing.source_file.name if existing else ""
    if source_name:
        if not reuse_source or not edition.source_file.storage.exists(previous_file):
            edition.source_file.save(
                source_name,
                ContentFile(archive.read(f"sources/{row['id']}/{source_name}")),
                save=False,
            )
    elif not reader:
        edition.source_file = None
    edition.save()
    # save() refreshed updated_at; keep the carried one so the fingerprint and
    # the page agree on when the edition last changed.
    Edition.objects.filter(id=edition.id).update(
        created_at=row["created_at"], updated_at=row["updated_at"]
    )
    if previous_file and previous_file != edition.source_file.name:
        storage = edition.source_file.storage
        transaction.on_commit(lambda: storage.delete(previous_file))

    for key, model, fields, user_field, scope in EDITION_TABLES:
        if reader and key not in reader_copy.TABLES:
            continue
        previous = (
            {str(item["id"]): item for item in previous_section[key]} if previous_section else {}
        )
        incoming = section[key]
        rows = []
        for raw in incoming:
            old = previous.get(raw["id"])
            if old is not None and _canonical(old) == _canonical(raw):
                continue
            parsed = _parse(raw)
            if user_field:
                parsed[user_field] = users.get(parsed.pop(f"{user_field}_username", None))
            rows.append(parsed)
        stale = model.objects.filter(**{scope: edition.id}).exclude(
            id__in=[item["id"] for item in incoming]
        )
        if reader and model is EditionArtifact:
            stale = reader_copy.artifacts(stale)
        if reader and model is GlossNote:
            stale = reader_copy.glosses(stale)
        if model is PipelineRun:
            stale = stale.exclude(stage__in=LOCAL_RUN_STAGES).exclude(
                status__in=[PipelineRun.Status.QUEUED, PipelineRun.Status.RUNNING]
            )
        stale.delete()
        if model in (Chapter, ContentBlock):
            # A place holds one row and rows land by id, so one that moved could meet the row
            # still in its new place: every row about to land steps aside first.
            model.objects.filter(id__in=[item["id"] for item in rows]).update(
                sequence=F("sequence") + _ASIDE
            )
        updates = fields + ([user_field] if user_field else [])
        if model is EditionArtifact:
            updates += ["evidence_pack"]
        _upsert(model, rows, updates)
    return edition


def import_bundle(
    data,
    *,
    origin: str | None = None,
    preserve_sources: set[str] | None = None,
    working: bool = False,
) -> dict[str, Any]:
    """Land a bundle here, replacing what an earlier promotion left.

    Returns which editions were written and which were already current. The
    whole bundle lands in one transaction, so a refused edition leaves nothing
    half-copied behind.
    """

    manifest, archive = _read_manifest(data, working=working)
    if not manifest["editions"]:
        raise PromotionError("An edition bundle must contain its target edition.")
    reader = manifest["bundle_schema_version"] in reader_copy.READER_SCHEMAS
    if working and manifest["bundle_schema_version"] != BUNDLE_SCHEMA_VERSION:
        raise PromotionError("A working copy must contain a complete edition snapshot.")
    if reader:
        reader_copy.check_manifest(manifest)
    origin = origin or manifest.get("origin") or "unknown"
    users = _usernames(manifest)
    preserve = set(manifest.get("preserve_sources", ())) | (preserve_sources or set())
    sources, target = manifest["editions"][:-1], manifest["editions"][-1]
    protected = [section for section in sources if section["edition"]["id"] in preserve]
    if target["edition"]["id"] in preserve:
        raise PromotionError("Only source editions can be preserved during promotion.")
    references = manifest.get("source_references", [])
    if references:
        by_id = {section["edition"]["id"]: section["edition"] for section in manifest["editions"]}
        reference_ids = {ref["id"] for ref in references}
        if len(reference_ids) != len(references) or reference_ids.intersection(by_id):
            raise PromotionError("Each source reference must identify one omitted source edition.")
        by_id.update({ref["id"]: ref for ref in references})
        seen = {target["edition"]["id"]}
        ancestor = target["edition"]["source_edition_id"]
        while ancestor and ancestor in by_id and ancestor not in seen:
            seen.add(ancestor)
            ancestor = by_id[ancestor]["source_edition_id"]
        if not reference_ids.issubset(seen) or ancestor is not None:
            raise PromotionError("Source references must form part of the target's source chain.")
    protected_works = {section["edition"]["work_id"] for section in protected}
    protected_works.update(ref["work_id"] for ref in references if ref["id"] in preserve)
    imported: list[str] = []
    skipped: list[str] = []
    fingerprints: dict[str, str] = {}
    work_fingerprints: dict[str, str] = {}
    changed_works: list[str] = []
    with transaction.atomic():
        book_lock.take_works(*{row["id"] for row in manifest["works"]})
        for row in manifest["works"]:
            work_id = row["id"]
            work_fingerprints[work_id], changed = _import_work(
                row, preserve=work_id in protected_works, reader=reader
            )
            if changed:
                changed_works.append(work_id)
        for section in protected:
            _check_preserved_source(section)
        for reference in references:
            _check_source_reference(reference)
        for section in manifest["editions"]:
            slug = section["edition"]["slug"]
            edition_id = section["edition"]["id"]
            if edition_id in preserve:
                continue
            current = Edition.objects.select_for_update(no_key=True).filter(id=edition_id).first()
            previous_section = (
                _edition_section(current, reader=reader, working=working) if current else None
            )
            if section is target and manifest.get("source_file_reused"):
                source = section["edition"]
                if not (
                    current
                    and current.source_file
                    and source["source_file"]
                    and source["source_sha256"]
                    and current.source_sha256 == source["source_sha256"]
                    and current.source_file.storage.exists(current.source_file.name)
                ):
                    raise PieceConflict(f"The installed source file of {slug} changed.")
            if section is target and manifest["bundle_schema_version"] in (
                PIECE_BUNDLE_SCHEMA_VERSION,
                reader_copy.READER_PIECE_SCHEMA,
            ):
                section = _restore_pieces(section, previous_section, manifest["reused_pieces"])
            expected = edition_content_fingerprint(section)
            if (
                current
                and (not reader or current.reader_supplements is not None)
                and (not working or (current.working_copy and current.reader_supplements is None))
                and current.promotion_fingerprint == section["fingerprint"]
                and edition_content_fingerprint(previous_section) == expected
                and (
                    not section["edition"]["source_file"]
                    or (
                        current.source_file
                        and current.source_file.storage.exists(current.source_file.name)
                    )
                )
            ):
                skipped.append(slug)
            else:
                current = _import_edition(
                    section,
                    archive,
                    users,
                    origin,
                    current,
                    previous_section,
                    reader=reader,
                    working=working,
                )
                del previous_section
                imported.append(slug)
                current.refresh_from_db()
                actual = edition_content_fingerprint(
                    _edition_section(current, reader=reader, working=working)
                )
                if actual != expected:
                    raise PromotionError(f"{slug} did not retain the content in its bundle.")
            fingerprints[edition_id] = expected
    logger.info("Promotion from %s landed: imported %s, skipped %s", origin, imported, skipped)
    return {
        "bundle_hash": manifest["bundle_hash"],
        "edition_slug": manifest["edition_slug"],
        "origin": origin,
        "imported": imported,
        "skipped": skipped,
        "fingerprints": fingerprints,
        "work_fingerprints": work_fingerprints,
        "changed_works": changed_works,
    }


def bundle_editions(data: bytes) -> list[str]:
    """The slugs a bundle carries, sources first."""

    manifest, _archive = _read_manifest(data)
    return [section["edition"]["slug"] for section in manifest["editions"]]


def queue_publications(slugs: list[str], *, changed_works: list[str] | None = None) -> list[str]:
    """Queue this environment's own publication of promoted editions, sources first.

    The product API is told about each edition in turn, because a derived
    edition cannot be published before the edition it was generated from is.
    Returns the slugs that were queued; an edition already live here is published
    again only when what landed changes what Almonium is told about it: the level of a
    book that went to the shelf as it arrived, for one.
    """

    from celery import chain

    from almonium_studio.publishing.gate import publication_stale
    from almonium_studio.publishing.tasks import publish_edition

    if changed_works:
        siblings = Edition.objects.filter(
            work_id__in=changed_works, status=Edition.Status.PUBLISHED
        ).values_list("slug", flat=True)
        slugs = list(dict.fromkeys([*slugs, *siblings]))
    editions = {
        edition.slug: edition
        for edition in Edition.objects.filter(slug__in=slugs).select_related(
            "work", "source_edition"
        )
    }
    pending = [
        editions[slug]
        for slug in slugs
        if slug in editions
        and not any(item.keep_unpublished for item in promotion_chain(editions[slug]))
        and (editions[slug].status != Edition.Status.PUBLISHED or publication_stale(editions[slug]))
    ]
    if pending:
        chain(*[publish_edition.si(str(edition.id)) for edition in pending]).apply_async()
    return [edition.slug for edition in pending]
