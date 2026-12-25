"""The chapters a reader is given of a book whose import found none.

Effi Briest and Der Tod in Venedig came from a file that writes "Erstes Kapitel" as an ordinary
paragraph. The import of the day saw no chapter in them and cut the text by size: Effi Briest
into 29 pieces for its 36 chapters, each piece beginning in the middle of one. The import cuts
at such a line since 25 December 2026 (``ingest/chapter_split.SPELLED_LABEL``), but these books
have a level and translations, and everything paid for them is filed under the stored pieces:
the meaning check of the level, the review of the translations, each piece's level and
description, the guide, the sentence links. Moving the paragraphs into new chapters would have
all of it made again.

So the stored pieces stay as they are, and the book is cut as it is handed out. Where no stored
chapter of the original has a name and its text holds two or more such lines, a reader's
chapters are those lines: every edition of the book is cut at the same paragraphs, which a
level and a translation hold under the original's block ids. What is kept by stored piece is
given to the chapter that holds most of its paragraphs.

Nothing here writes, and no model is asked.
"""

from __future__ import annotations

import re
import uuid
from collections import defaultdict
from dataclasses import dataclass, field

from django.db.models.functions import Length
from django.http import Http404

from almonium_studio.catalog.front_matter import PROSE_WORDS, prose_words
from almonium_studio.catalog.models import Chapter, ContentBlock, Edition
from almonium_studio.ingest.chapter_split import MAX_LABEL_CHARS, SPELLED_LABEL

# fewer lines than this are a part label or a chance sentence, not a book's chapters
LABELS = 2


@dataclass(frozen=True)
class ServedChapter:
    id: str
    sequence: int
    title: str
    front: bool
    stored: int  # the stored chapter its first paragraph is in


@dataclass
class ServedChapters:
    edition: Edition
    chapters: list[ServedChapter]
    of_block: dict[str, int]  # block id -> the served chapter it is in
    # served chapter -> stored chapter -> paragraphs: counted, not measured in letters, so that
    # a translation, whose paragraphs are the original's, is cut and linked as the original is
    weight: dict[int, dict[int, int]] = field(default_factory=dict)

    def __post_init__(self):
        self.by_sequence = {chapter.sequence: chapter for chapter in self.chapters}

    @property
    def sequences(self) -> list[int]:
        return [chapter.sequence for chapter in self.chapters]

    def stored_at(self) -> dict[int, int]:
        """The stored chapter each served chapter begins in: what was read before it."""

        return {chapter.sequence: chapter.stored for chapter in self.chapters}

    def stored_through(self, sequence: int) -> int:
        """The last stored chapter a reader who finished this served chapter has finished."""

        later = [chapter for chapter in self.chapters if chapter.sequence > sequence]
        if later:
            return later[0].stored - 1
        return max(stored for weights in self.weight.values() for stored in weights)

    def most_of(self) -> dict[int, int]:
        """The served chapter that holds most of each stored chapter."""

        held: dict[int, tuple[int, int]] = {}
        for served in self.sequences:
            for stored, paragraphs in self.weight.get(served, {}).items():
                if stored not in held or paragraphs > held[stored][0]:
                    held[stored] = (paragraphs, served)
        return {stored: served for stored, (_, served) in held.items()}

    def rows(self, stored_rows: list[dict]) -> list[dict]:
        """The chapter list: the level of the piece a chapter mostly lies in, and the
        descriptions of the stretches that mostly lie in the chapter."""

        by_stored = {row["sequence"]: row for row in stored_rows}
        described = self._descriptions(by_stored)
        rows = []
        for chapter in self.chapters:
            weights = self.weight.get(chapter.sequence, {})
            piece = by_stored.get(max(weights, key=weights.get)) if weights else None
            rows.append(
                {
                    "id": chapter.id,
                    "sequence": chapter.sequence,
                    "title": chapter.title,
                    "analysisStatus": piece["analysisStatus"] if piece else "pending",
                    "cefrEstimate": None if chapter.front or not piece else piece["cefrEstimate"],
                    "descriptions": described.get(chapter.sequence, []),
                    "part": None,
                }
            )
        return rows

    def _descriptions(self, by_stored: dict[int, dict]) -> dict[int, list[str]]:
        result: dict[int, list[str]] = defaultdict(list)
        stretches = _stretches(self.edition)
        whole = self.most_of()
        for stored in sorted(by_stored):
            descriptions = by_stored[stored]["descriptions"]
            if not descriptions:
                continue
            windows = stretches.get(stored, [])
            if len(windows) != len(descriptions):
                # read under other window sizes than today's: the piece as one stretch
                if stored in whole:
                    result[whole[stored]].extend(descriptions)
                continue
            for window, description in zip(windows, descriptions, strict=True):
                letters: dict[int, int] = defaultdict(int)
                for block_id, size in window:
                    if block_id in self.of_block:
                        letters[self.of_block[block_id]] += size
                if letters:
                    result[max(letters, key=letters.get)].append(description)
        return result

    def blocks(self, rows: list[dict]) -> list[dict]:
        """A page's rows, each in the chapter it is read in. A row that is no stored paragraph
        (a scene break shown to a translation) stays with the row before it."""

        known = [self._of_row(row) for row in rows]
        current = next((sequence for sequence in known if sequence is not None), None)
        if current is None:
            return rows
        for row, sequence in zip(rows, known, strict=True):
            current = sequence if sequence is not None else current
            chapter = self.by_sequence[current]
            row["chapter"] = chapter.sequence
            row["chapter_title"] = chapter.title
            row.pop("front", None)
            if chapter.front:
                row["front"] = True
        return rows

    def _of_row(self, row: dict) -> int | None:
        return self.of_block.get(row.get("block_id") or row.get("primary_block_id"))

    def vocabulary(self, sequence: int) -> dict:
        """A chapter's words: those of the stored pieces it lies in that stand in it."""

        from almonium_studio.dictionary.public_vocabulary import public_vocabulary

        chapter = self.by_sequence.get(int(sequence))
        if chapter is None:
            raise Http404("Chapter not found.")
        pieces = sorted(self.weight.get(chapter.sequence, {}))
        result: dict | None = None
        words: list[tuple[int, int, dict]] = []
        for stored in self.edition.chapters.filter(sequence__in=pieces).order_by("sequence"):
            part = public_vocabulary(self.edition, stored)
            if result is None or part["status"] != "ready":
                result = {**part, "words": []}
            words.extend(
                (rank, stored.sequence, word)
                for rank, word in enumerate(part["words"])
                if self.of_block.get(word["blockId"]) == chapter.sequence
            )
        if result is None:
            raise Http404("Chapter not found.")
        result["chapterId"] = chapter.id
        result["chapterSequence"] = chapter.sequence
        if result["status"] == "ready":
            seen: set[str] = set()
            for _rank, _stored, word in sorted(words, key=lambda row: row[:2]):
                if word["lemma"] not in seen:
                    seen.add(word["lemma"])
                    result["words"].append(word)
        return result

    def guide_chapters(self, chapters: list[dict]) -> list[dict]:
        """A guide's recaps, each linked to the chapter that holds most of its piece. Recaps of
        one chapter are read as one: a reader's link names a chapter once."""

        whole = self.most_of()
        merged: dict[int, dict] = {}
        for recap in chapters:
            served = whole.get(recap["sequence"])
            if served is None:
                continue
            if served in merged:
                kept = merged[served]
                kept["heading"] = f"{kept['heading']} · {recap['heading']}"
                kept["recap"] = f"{kept['recap']} {recap['recap']}"
            else:
                merged[served] = {**recap, "sequence": served}
        return [merged[served] for served in sorted(merged)]


def _plain(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _labels(root_id) -> list[str]:
    """The block ids of the original's chapter lines, or nothing where the book has chapters."""

    if Chapter.objects.filter(edition_id=root_id).exclude(title="", found_title="").exists():
        return []
    rows = (
        ContentBlock.objects.filter(
            edition_id=root_id, block_type=ContentBlock.BlockType.PARAGRAPH.value
        )
        .annotate(letters=Length("text"))
        .filter(letters__lte=MAX_LABEL_CHARS)
        .order_by("chapter__sequence", "sequence")
        .values_list("block_id", "text")
    )
    labels = [block_id for block_id, text in rows if SPELLED_LABEL.match(_plain(text))]
    return labels if len(labels) >= LABELS else []


def _stretches(edition: Edition) -> dict[int, list[list[tuple[str, int]]]]:
    """The stretches each stored chapter was described in: block ids and their letters.

    A translation is shown its source's descriptions, so the stretches are the source's.
    """

    from almonium_studio.ai.chapter_analysis import MAX_WINDOW_BYTES
    from almonium_studio.difficulty.chapter_analysis import (
        _chapters_with_text,
        chapter_blocks,
        window_parts,
    )

    described = edition.source_edition if edition.is_parallel_translation else edition
    stretches = {}
    for chapter in _chapters_with_text(described):
        try:
            parts = window_parts(chapter_blocks(chapter), MAX_WINDOW_BYTES)
        except ValueError:
            parts = []
        stretches[chapter.sequence] = [
            [(block["block_id"], len(block["text"])) for block in part] for part in parts
        ]
    return stretches


def _cut(edition: Edition, labels: list[str]) -> ServedChapters | None:
    blocks = list(
        edition.blocks.order_by("chapter__sequence", "sequence").values_list(
            "block_id", "chapter__sequence", "text"
        )
    )
    starts = set(labels)
    if not blocks or not starts <= {block_id for block_id, _, _ in blocks}:
        # an edition that does not hold the original's paragraphs is read as it is stored
        return None
    sequence = blocks[0][1]
    book = edition.title or edition.work.title
    chapters: list[ServedChapter] = []
    of_block: dict[str, int] = {}
    weight: dict[int, dict[int, int]] = defaultdict(lambda: defaultdict(int))
    opening = []
    for block_id, stored, text in blocks:
        if block_id in starts:
            if chapters or opening:
                sequence += 1
            if opening and not chapters:
                chapters.append(_opening(edition, book, blocks[0][1], opening))
            chapters.append(
                ServedChapter(
                    id=str(uuid.uuid5(edition.id, block_id)),
                    sequence=sequence,
                    title=_plain(text),
                    front=False,
                    stored=stored,
                )
            )
        elif not chapters:
            opening.append((stored, text))
        of_block[block_id] = sequence
        weight[sequence][stored] += 1
    return ServedChapters(
        edition=edition,
        chapters=chapters,
        of_block=of_block,
        weight={served: dict(pieces) for served, pieces in weight.items()},
    )


def _opening(edition: Edition, book: str, sequence: int, opening: list) -> ServedChapter:
    """What stands before the first chapter line: the title page, named as the book is."""

    return ServedChapter(
        id=str(uuid.uuid5(edition.id, "before-the-first-chapter")),
        sequence=sequence,
        title=book,
        front=prose_words(text for _, text in opening) < PROSE_WORDS,
        stored=opening[0][0],
    )


def served_chapters(edition: Edition) -> ServedChapters | None:
    """The chapters this edition is handed out in, where they are not the stored ones."""

    from almonium_studio.alignment.parallel_content import canonical_root

    labels = _labels(canonical_root(edition))
    return _cut(edition, labels) if labels else None


def _chapter_lines(editions: list[Edition]) -> dict:
    """The original's chapter lines for each of these editions that is cut by them, by
    edition id: two queries where none is."""

    if not editions:
        return {}
    source = dict(
        Edition.objects.filter(work_id__in={edition.work_id for edition in editions}).values_list(
            "id", "source_edition_id"
        )
    )

    def root(edition_id):
        seen = set()
        while source.get(edition_id) and edition_id not in seen:
            seen.add(edition_id)
            edition_id = source[edition_id]
        return edition_id

    roots = {edition.id: root(edition.id) for edition in editions}
    named = set(
        Chapter.objects.filter(edition_id__in=set(roots.values()))
        .exclude(title="", found_title="")
        .order_by()
        .values_list("edition_id", flat=True)
        .distinct()
    )
    labels: dict = {}
    result = {}
    for edition in editions:
        root_id = roots[edition.id]
        if root_id in named:
            continue
        if root_id not in labels:
            labels[root_id] = _labels(root_id)
        if labels[root_id]:
            result[edition.id] = labels[root_id]
    return result


def served_for(editions) -> dict:
    """The same for many editions at once, by edition id."""

    editions = list(editions)
    lines = _chapter_lines(editions)
    cuts = (
        (edition.id, _cut(edition, lines[edition.id]))
        for edition in editions
        if edition.id in lines
    )
    return {edition_id: cut for edition_id, cut in cuts if cut}


def served_places(places: list[tuple]) -> dict[tuple, int]:
    """The served chapter of single paragraphs, given as (edition id, block id), where it is
    not the stored one. A sentence shown under a dictionary entry links to its chapter, and
    reading a whole book for one link would be too much: only the chapter lines are read."""

    wanted: dict = defaultdict(set)
    for edition_id, block_id in places:
        wanted[edition_id].add(block_id)
    lines = _chapter_lines(list(Edition.objects.filter(pk__in=wanted)))
    result = {}
    for edition_id, labels in lines.items():
        blocks = ContentBlock.objects.filter(edition_id=edition_id).order_by(
            "chapter__sequence", "sequence"
        )
        first = blocks.values_list("block_id", "chapter__sequence", "sequence").first()
        at = {
            block_id: (chapter, sequence)
            for block_id, chapter, sequence in blocks.filter(
                block_id__in={*labels, *wanted[edition_id]}
            ).values_list("block_id", "chapter__sequence", "sequence")
        }
        if first is None or not set(labels) <= set(at):
            continue
        starts = sorted(at[label] for label in labels)
        opening = 0 if first[0] in labels else 1
        for block_id in wanted[edition_id] & set(at):
            begun = sum(1 for start in starts if start <= at[block_id])
            result[(edition_id, block_id)] = first[1] + (begun - 1 + opening if begun else 0)
    return result


def chapter_count(edition: Edition) -> int:
    """How many chapters a reader is given: what every shelf says "chapter 3 of 24" against."""

    cut = served_chapters(edition)
    return len(cut.chapters) if cut else edition.chapters.count()
