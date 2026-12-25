"""Remove stored results that nothing shows and nothing reuses (docs/STORAGE.md).

A text revision, a new processor version or a rebuilt projection adds an ``EditionArtifact``
and never removes the one it replaced, so by December 2026 most of the table was history that
no reader, staff page, pipeline step or paid-answer cache would ever read again. This works out,
kind by kind, which rows are such history and deletes them. The rules follow what reads them:

- **Sentence alignments** are served by the hash of a paragraph pair at the offline version
  of the configured models (``parallel_content.served_alignments``). Rows of older offline
  versions are never read, and neither are rows of the served version whose paragraph pair no
  longer exists (its text changed): they would be embedded again, on the CPU or Modal, only if
  the text came back. A model's reading of an alignment (``sentence-adjudication``) is kept
  for every model that made one, unless it was made over an older offline version, which is
  never served. The readings themselves are paid for and stay in ``AlignmentJudgment`` and
  the AI ledger regardless. ``sentence-pair-v2`` rows are kept: the row is the only copy of
  that paid answer.
- **The whole-book difficulty** is rebuilt for free from the judges' answers in the AI ledger
  (``chapter_projections``), so a replaced one is history.
- **Chapter difficulty and summaries**: readers fall back to the newest complete reading of a
  chapter from any run (``public_chapters.retained_projections``) and the staff notes read the
  newest one, so those stay with every current row; so do the rows a cleanup run's summary
  names (``chapter_projections._cleanup_projections``). Older replaced ones go.
- **Vocabulary, word counts, lexical profile, source QA and translated summaries** are
  recomputed locally or rebuilt from the ledger; a replaced one goes, except a source-QA row a
  text-quality finding points at (promotion carries those).

The AI ledger, pipeline runs, alignment judgments and block revisions are never touched here:
they are the paid answers and the caches that find them again.
"""

from __future__ import annotations

import itertools
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

from django.db import connection, transaction
from django.db.models import Q

from almonium_studio.catalog.models import Edition, EditionArtifact, PipelineRun

KIND = EditionArtifact.Kind
DELETE_BATCH = 5000
CLEANUP_KEYS = ("wrapper_cleanup", "page_cleanup", "image_cleanup")
OFFLINE_PREFIX = "offline-sentence-"
ADJUDICATION_PREFIX = "sentence-adjudication-"


@dataclass
class Plan:
    """What would go, by reason, as artifact ids."""

    reasons: dict[str, list] = field(default_factory=lambda: defaultdict(list))

    def add(self, reason: str, ids) -> None:
        self.reasons[reason].extend(ids)

    @property
    def ids(self) -> list:
        return list(itertools.chain.from_iterable(self.reasons.values()))


def served_offline_versions() -> set[str]:
    from almonium_studio.alignment.offline_sentence_alignment import (
        available_models,
        processor_version,
    )

    return {processor_version(model) for model in available_models()}


def live_pair_hashes() -> set[str]:
    """The hash of every paragraph pair that exists now, both ways round: two editions of one
    family whose blocks share an inherited group (``parallel_content.pair_hash``)."""

    from almonium_studio.alignment.parallel_content import canonical_root, pair_hash

    families: dict[Any, list[Edition]] = defaultdict(list)
    for edition in Edition.objects.all():
        try:
            families[canonical_root(edition)].append(edition)
        except ValueError:  # a cyclic lineage pairs with nothing
            continue
    live: set[str] = set()
    for members in families.values():
        if len(members) < 2:
            continue
        blocks = {
            member.id: {
                block.align_group: block
                for block in member.blocks.select_related("edition")
                if block.align_group
            }
            for member in members
        }
        for first, second in itertools.combinations(members, 2):
            theirs = blocks[second.id]
            for group, block in blocks[first.id].items():
                other = theirs.get(group)
                if other is not None:
                    live.add(pair_hash(block, other))
                    live.add(pair_hash(other, block))
    return live


def _sentence_alignments(plan: Plan) -> None:
    served = served_offline_versions()
    live = live_pair_hashes()
    rows = EditionArtifact.objects.filter(kind=KIND.SENTENCE_ALIGNMENT).values_list(
        "id", "input_hash", "processor_version"
    )
    for artifact_id, input_hash, version in rows.iterator(chunk_size=20000):
        if not version.startswith(OFFLINE_PREFIX):
            continue
        if version not in served:
            plan.add("sentence alignment of an older offline version", [artifact_id])
        elif input_hash not in live:
            plan.add("sentence alignment of a paragraph pair whose text changed", [artifact_id])
    adjudications = EditionArtifact.objects.filter(
        kind=KIND.SENTENCE_ALIGNMENT, processor_version__startswith=ADJUDICATION_PREFIX
    ).values_list("id", "payload__adjudication__base")
    for artifact_id, base in adjudications.iterator(chunk_size=20000):
        if isinstance(base, str) and base.startswith(OFFLINE_PREFIX) and base not in served:
            plan.add("model reading of an older offline alignment", [artifact_id])


def _named_by_cleanup_runs() -> set[str]:
    named: set[str] = set()
    runs = PipelineRun.objects.filter(
        Q(summary__has_key=CLEANUP_KEYS[0])
        | Q(summary__has_key=CLEANUP_KEYS[1])
        | Q(summary__has_key=CLEANUP_KEYS[2])
    ).values_list("summary", flat=True)
    for summary in runs.iterator():
        for key in CLEANUP_KEYS:
            for artifact_id in (summary.get(key) or {}).get("chapter_artifacts") or []:
                named.add(str(artifact_id))
    return named


def _chapter_projections(plan: Plan) -> None:
    """Replaced chapter readings, except the newest per chapter (complete, and any) and the
    summary readers would pair with it, mirroring ``public_chapters.retained_projections``."""

    from almonium_studio.difficulty.chapter_projections import (
        DIFFICULTY_VERSION,
        KINDS,
        SUMMARY_VERSION,
    )

    named = _named_by_cleanup_runs()
    keep: set[str] = set()
    newest: dict[str, str] = {}
    newest_complete: dict[str, tuple[str, Any, Any]] = {}
    difficulties = (
        EditionArtifact.objects.filter(
            kind=KINDS[0], chapter__isnull=False, processor_version=DIFFICULTY_VERSION
        )
        .order_by("-created_at")
        .values_list(
            "id",
            "chapter_id",
            "payload__complete",
            "payload__chapter_hash",
            "payload__analysis_spec_hash",
        )
    )
    for artifact_id, chapter_id, complete, chapter_hash, spec_hash in difficulties.iterator():
        chapter = str(chapter_id)
        if chapter not in newest:
            newest[chapter] = str(artifact_id)
        if complete is True and chapter not in newest_complete:
            newest_complete[chapter] = (str(artifact_id), chapter_hash, spec_hash)
    keep.update(newest.values())
    keep.update(row[0] for row in newest_complete.values())
    wanted = {(chapter, row[1], row[2]) for chapter, row in newest_complete.items()}
    seen: set[tuple] = set()
    newest_summary: dict[str, str] = {}
    summaries = (
        EditionArtifact.objects.filter(
            kind=KINDS[1], chapter__isnull=False, processor_version=SUMMARY_VERSION
        )
        .order_by("-created_at")
        .values_list(
            "id",
            "chapter_id",
            "payload__complete",
            "payload__chapter_hash",
            "payload__analysis_spec_hash",
        )
    )
    for artifact_id, chapter_id, complete, chapter_hash, spec_hash in summaries.iterator():
        chapter = str(chapter_id)
        newest_summary.setdefault(chapter, str(artifact_id))
        key = (chapter, chapter_hash, spec_hash)
        if complete is True and key in wanted and key not in seen:
            seen.add(key)
            keep.add(str(artifact_id))
    keep.update(newest_summary.values())
    retired = EditionArtifact.objects.filter(
        kind__in=KINDS, chapter__isnull=False, is_current=False
    ).values_list("id", flat=True)
    plan.add(
        "replaced chapter difficulty or summary",
        [
            artifact_id
            for artifact_id in retired.iterator(chunk_size=20000)
            if str(artifact_id) not in keep and str(artifact_id) not in named
        ],
    )


def _replaced(plan: Plan) -> None:
    from almonium_studio.difficulty.chapter_projections import BOOK_VERSION

    plan.add(
        "replaced whole-book difficulty",
        EditionArtifact.objects.filter(
            kind=KIND.DIFFICULTY,
            chapter__isnull=True,
            processor_version=BOOK_VERSION,
            is_current=False,
        ).values_list("id", flat=True),
    )
    for kind, reason in (
        (KIND.USEFUL_WORDS, "replaced chapter vocabulary"),
        (KIND.LEXICAL_PROFILE, "replaced lexical profile"),
        (KIND.WORD_COUNTS, "replaced word counts"),
        (KIND.CHAPTER_SUMMARY_TRANSLATION, "replaced summary translation"),
    ):
        plan.add(
            reason,
            EditionArtifact.objects.filter(kind=kind, is_current=False).values_list(
                "id", flat=True
            ),
        )
    plan.add(
        "replaced source QA",
        EditionArtifact.objects.filter(kind=KIND.SOURCE_QA, is_current=False)
        .filter(text_quality_findings__isnull=True)
        .values_list("id", flat=True)
        .distinct(),
    )


def plan() -> Plan:
    result = Plan()
    _sentence_alignments(result)
    _replaced(result)
    _chapter_projections(result)
    return result


def sizes(result: Plan) -> dict[str, tuple[int, int]]:
    """Per reason: how many rows and how many bytes of payload would go."""

    measured: dict[str, tuple[int, int]] = {}
    if connection.vendor != "postgresql":  # the tests' SQLite counts rows only
        return {reason: (len(ids), 0) for reason, ids in result.reasons.items()}
    with connection.cursor() as cursor:
        for reason, ids in result.reasons.items():
            total = 0
            for start in range(0, len(ids), DELETE_BATCH):
                cursor.execute(
                    "SELECT coalesce(sum(pg_column_size(payload)), 0) "
                    "FROM catalog_editionartifact WHERE id = ANY(%s)",
                    [list(ids[start : start + DELETE_BATCH])],
                )
                total += cursor.fetchone()[0]
            measured[reason] = (len(ids), total)
    return measured


def prune(result: Plan) -> int:
    """Delete what the plan names, in batches; returns the number of rows deleted."""

    deleted = 0
    ids = result.ids
    for start in range(0, len(ids), DELETE_BATCH):
        with transaction.atomic():
            count, _ = EditionArtifact.objects.filter(
                id__in=ids[start : start + DELETE_BATCH]
            ).delete()
        deleted += count
    return deleted
