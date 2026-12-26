"""Cut an ingested source again without rewriting a word of it or of its adaptations.

A better splitter does not change a book's words, only which chapter each paragraph belongs
to. Re-ingesting would purge the adaptations and write them again; the owner will not spend
that twice. A re-cut parses the stored file with the current rules, matches every stored
paragraph to the fresh cut by its text, moves the paragraphs into the new chapters, and moves
the adaptations' paragraphs the same way, since they mirror the source block for block. The
chapters' readings are the one thing lost: there are more chapters now, and each needs its
own level and recap, which the judges give again.
"""

from __future__ import annotations

import hashlib
import re
import tempfile
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from django.db import transaction
from django.utils import timezone

from almonium_studio import ingest_processor_version
from almonium_studio.catalog import book_lock
from almonium_studio.catalog.front_matter import chapter_roles, prose_words, story_of
from almonium_studio.catalog.models import Chapter, ContentBlock, Edition, PipelineRun, QAWarning
from almonium_studio.ingest import mark_rows
from almonium_studio.ingest.common import further_pieces
from almonium_studio.ingest.epub import ingest_epub
from almonium_studio.ingest.tei import ingest_tei
from almonium_studio.models import BlockType, BookArtifact
from almonium_studio.sources.source_shape import SHAPE_NOTE

NAMELESS_NOTE = "chapters_without_a_name"

# A fresh cut that fails to find this share of the stored paragraphs is not the same book cut
# differently: the file or the reader changed materially. New paragraphs the old reader skipped
# (a title page, a list of plates, captions) are allowed up to a larger share; they are
# matter around the story and the adaptations never had them.
MATERIAL_CHANGE_SHARE = 0.02
NEW_TEXT_SHARE = 0.05


@dataclass
class RecutPlan:
    source: Edition
    old_chapters: int
    new_chapters: int
    matched: int
    stored_text_blocks: int
    fresh_text_blocks: int
    unmatched_stored: list[str] = field(default_factory=list)  # block ids
    unmatched_fresh: list[str] = field(default_factory=list)  # first words
    chapter_of_block: dict[str, int] = field(default_factory=dict)  # block id -> new chapter
    chapters: list[tuple[int, str, str]] = field(default_factory=list)  # number, title, role
    continues: set[int] = field(default_factory=set)  # chapters that are only a further piece
    derived: list[Edition] = field(default_factory=list)
    file_sha256: str = ""
    nameless: str = ""  # what today's reading says of chapters without a name, if anything

    @property
    def material_change(self) -> bool:
        stored = max(self.stored_text_blocks, 1)
        return (
            len(self.unmatched_stored) / stored > MATERIAL_CHANGE_SHARE
            or len(self.unmatched_fresh) / max(self.fresh_text_blocks, 1) > NEW_TEXT_SHARE
        )

    @property
    def unchanged(self) -> bool:
        return self.old_chapters == self.new_chapters and not self.unmatched_stored


def _plain(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def read_again(source: Edition) -> tuple[BookArtifact, str]:
    """The stored file as today's rules read it, kept nowhere, and the file's hash.

    A TEI file (an ELTeC novel) is read by the TEI import: until 26 December 2026 every file
    was handed to the EPUB reader, and no book that came as TEI could be cut again.
    """

    suffix = Path(source.source_file.name).suffix.lower() or ".epub"
    digest = hashlib.sha256()
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as temporary:
        with source.source_file.open("rb") as stored:
            for chunk in iter(lambda: stored.read(1024 * 1024), b""):
                digest.update(chunk)
                temporary.write(chunk)
        path = Path(temporary.name)
    try:
        reader = ingest_tei if suffix == ".xml" else ingest_epub
        artifact = reader(
            path,
            edition_slug=source.slug,
            work_slug=source.work.slug,
            title=source.title or None,
            author=source.author or None,
            language=source.language or None,
            cefr_level=source.cefr_level,
        )
    finally:
        path.unlink(missing_ok=True)
    return artifact, digest.hexdigest()


def plan_recut(source: Edition) -> RecutPlan:
    """Parse the stored file with the current rules and match the stored blocks to the cut."""

    return _match(source, *read_again(source))


def _textless(block, textless: set[str]) -> bool:
    """A stored block the file's text is not looked up for: a picture, a break, and a row of
    marks a book imported before 25 December 2026 holds as a paragraph, which today's rules
    read as a break (``ingest/mark_rows.py``). It stays where it is, as a break does."""

    return (
        not _plain(block.text)
        or block.block_type in textless
        or mark_rows.kind_of(block.block_type, block.text) is not None
    )


def _match(source: Edition, artifact: BookArtifact, file_sha256: str) -> RecutPlan:
    textless = {BlockType.IMAGE.value, BlockType.SEPARATOR.value}
    stored = list(source.blocks.select_related("chapter").order_by("chapter__sequence", "sequence"))
    fresh = [(block.chapter, _plain(block.text), block.type.value) for block in artifact.blocks]
    # every fresh paragraph by its text, in order: a stored paragraph is looked up by text, the
    # first unused place at or after the previous match preferred, any unused place failing
    # that, so a long run of new text (an illustrated edition's list of plates) never leaves
    # the paragraphs after it unmatched
    places: dict[str, list[int]] = defaultdict(list)
    for position, (_chapter, text, kind) in enumerate(fresh):
        if text and kind not in textless:
            places[text].append(position)
    fresh_text_blocks = sum(len(positions) for positions in places.values())
    plan = RecutPlan(
        source=source,
        old_chapters=source.chapters.count(),
        new_chapters=len({chapter for chapter, _, _ in fresh}),
        matched=0,
        stored_text_blocks=sum(1 for b in stored if not _textless(b, textless)),
        fresh_text_blocks=fresh_text_blocks,
        file_sha256=file_sha256,
    )
    used: set[int] = set()
    cursor = 0
    current_chapter = fresh[0][0] if fresh else 0
    for block in stored:
        text = _plain(block.text)
        if _textless(block, textless):
            plan.chapter_of_block[block.block_id] = current_chapter
            continue
        candidates = [p for p in places.get(text, []) if p not in used]
        found = next((p for p in candidates if p >= cursor), candidates[0] if candidates else None)
        if found is None:
            plan.unmatched_stored.append(block.block_id)
            plan.chapter_of_block[block.block_id] = current_chapter
            continue
        used.add(found)
        plan.matched += 1
        current_chapter = fresh[found][0]
        plan.chapter_of_block[block.block_id] = current_chapter
        cursor = found + 1
    plan.unmatched_fresh = [
        fresh[position][1][:60]
        for position, (_chapter, text, kind) in enumerate(fresh)
        if text and kind not in textless and position not in used
    ]
    titles: dict[int, str] = {}
    cut_by_size: set[int] = set()
    numbers = sorted({chapter for chapter, _, _ in fresh})
    for block in artifact.blocks:
        if (
            block.type == BlockType.HEADING
            and block.chapter not in titles
            and not block.attributes.get("part")
        ):
            titles[block.chapter] = block.text[:500]
        if block.attributes.get("cut") == "size":
            cut_by_size.add(numbers.index(block.chapter))
    roles = chapter_roles(
        [titles.get(number, "") for number in numbers],
        book_title=source.title,
        author=source.author,
        cut_by_size=cut_by_size,
        prose=[
            prose_words(
                block.text
                for block in artifact.blocks
                if block.chapter == number and block.type != BlockType.HEADING
            )
            for number in numbers
        ],
    )
    # a checked book was read for where its story starts and ends; the titles only guess
    story = story_of(source)
    told = story.roles(plan.chapter_of_block, numbers) if story else None
    if told:
        roles = [told[number] for number in numbers]
    plan.chapters = [
        (number, titles.get(number, ""), role) for number, role in zip(numbers, roles, strict=True)
    ]
    plan.continues = further_pieces(artifact.blocks)
    plan.nameless = next(
        (warning.message for warning in artifact.warnings if warning.code == NAMELESS_NOTE), ""
    )
    plan.derived = list(Edition.objects.filter(source_edition=source).order_by("created_at"))
    return plan


@transaction.atomic
def apply_recut(plan: RecutPlan) -> PipelineRun:
    """Move the stored blocks, and the derived editions' blocks, into the new chapters."""

    book_lock.take(plan.source)

    for edition in [plan.source, *plan.derived]:
        old = list(edition.chapters.order_by("sequence"))
        for offset, chapter in enumerate(old):
            chapter.sequence = 1_000_000 + offset  # out of the way of the new numbering
            chapter.save(update_fields=["sequence"])
        new = {
            number: Chapter.objects.create(
                edition=edition,
                sequence=number,
                title=title,
                analysis_role=role,
                continues=number in plan.continues,
            )
            for number, title, role in plan.chapters
        }
        counters: dict[int, int] = defaultdict(int)
        last = plan.chapters[0][0]
        for block in edition.blocks.select_related("chapter").order_by(
            "chapter__sequence", "sequence"
        ):
            number = plan.chapter_of_block.get(block.block_id, last)
            last = number
            counters[number] += 1
            # a fresh row keeps the unique (chapter, sequence) pair from colliding mid-move
            ContentBlock.objects.filter(pk=block.pk).update(
                chapter=new[number], sequence=1_000_000 + counters[number]
            )
        for number in new:
            for position, block in enumerate(
                ContentBlock.objects.filter(chapter=new[number]).order_by("sequence"), 1
            ):
                ContentBlock.objects.filter(pk=block.pk).update(sequence=position)
        Chapter.objects.filter(pk__in=[chapter.pk for chapter in old]).delete()
    # What the import measured and the source check doubted was said of chapters that are
    # gone: those notes are settled, so the book leaves the page of imports to look at
    # (sources/import_faults.py). What today's reading says of nameless chapters is noted anew.
    from almonium_studio.sources.source_check import chapters_cut_again

    chapters_cut_again(plan.source)
    plan.source.warnings.filter(code__in=(SHAPE_NOTE, NAMELESS_NOTE), resolved_at=None).update(
        resolved_at=timezone.now(), updated_at=timezone.now()
    )
    if plan.nameless:
        QAWarning.objects.create(
            edition=plan.source,
            code=NAMELESS_NOTE,
            severity=QAWarning.Severity.INFO,
            message=plan.nameless[:2000],
        )
    return PipelineRun.objects.create(
        edition=plan.source,
        stage=PipelineRun.Stage.INGEST,
        processor_version=ingest_processor_version(),
        status=PipelineRun.Status.SUCCEEDED,
        input_hash=plan.file_sha256,
        idempotency_key=f"{plan.source.id}:{plan.file_sha256}:recut:{uuid.uuid4().hex}",
        progress=100,
        finished_at=timezone.now(),
        summary={
            "recut": True,
            "old_chapters": plan.old_chapters,
            "new_chapters": plan.new_chapters,
            "matched_blocks": plan.matched,
            "unmatched_stored": plan.unmatched_stored[:50],
            "unmatched_fresh": plan.unmatched_fresh[:50],
            "derived": [edition.slug for edition in plan.derived],
        },
    )
