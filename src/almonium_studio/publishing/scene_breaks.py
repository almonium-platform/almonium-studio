"""A scene break is the original's; the page of every edition made from it shows it.

A scene break is the place inside a chapter where the story moves on in time or place. The
import keeps it as a block of its own with no text (``ContentBlock.BlockType.SEPARATOR``), and
nothing that asks a model is ever given it. A level copies it with the rest of its source. A
translation holds only what was translated, so it has none: until 25 December 2026 no reader
of a translation saw one (2,912 breaks absent from 191 translations of 59 books), nor did a
reader of an original beside its translation, where only the paragraphs both hold are shown.

They are not written into the translations. Every fingerprint an edition's alignment, word
list and analyses are filed under takes in the edition's blocks, so a block added to a
finished translation would put that work out of date. The served page takes them from the
original instead: each break the edition does not hold is put after the paragraph it follows
in the original, found by the group the two paragraphs share (``align_group``), never by a
number, so a chapter cut otherwise still gets its breaks in the right place.

A book imported before 25 December 2026 also holds breaks typed as a paragraph: a row of
asterisks, dashes or dots (``ingest/mark_rows.py``), 341 of them in 17 originals, copied into
every level and translation. They are not rewritten either, for the same reason. The page
shows such a paragraph as the break it is (``with_marks``, ``pair_with_marks``). A row of
dots, and a break a new import wrote as one, is served with ``mark: "dots"``: the reader
draws a dotted line there, not the scene break's three marks.
"""

from __future__ import annotations

from collections import defaultdict

from almonium_studio.alignment.parallel_content import canonical_root
from almonium_studio.catalog.models import ContentBlock, Edition
from almonium_studio.ingest import mark_rows

SEPARATOR = ContentBlock.BlockType.SEPARATOR.value
# what a row of a page says about its chapter, which a break shares with its neighbour
_SINGLE = ("chapter", "chapter_title", "front")
_PAIR = ("chapter", "chapter_title", "front", "secondary_chapter")


def breaks_to_add(edition: Edition, held: set[str]) -> list[tuple[str, bool, ContentBlock]]:
    """The original's scene breaks a page lacks: (the group beside it, before it?, the break).

    ``held`` is the groups of the page's own rows. A break is placed after the nearest
    paragraph before it in its chapter that the page holds, or, where the chapter begins with
    it, before the first one that it does. A break in a chapter the page has nothing of is
    left out.
    """

    root = canonical_root(edition)
    chapters = set(
        ContentBlock.objects.filter(edition_id=root, block_type=SEPARATOR).values_list(
            "chapter_id", flat=True
        )
    )
    if not chapters:
        return []
    blocks = (
        ContentBlock.objects.filter(edition_id=root, chapter_id__in=chapters)
        .order_by("chapter__sequence", "sequence")
        .only(
            "chapter_id",
            "block_id",
            "block_type",
            "align_group",
            "sequence",
            "source_ref",
            "attributes",
        )
    )
    placed: list[tuple[str, bool, ContentBlock]] = []
    chapter, last, waiting = None, None, []
    for block in blocks:
        if block.chapter_id != chapter:
            chapter, last, waiting = block.chapter_id, None, []
        group = str(block.align_group)
        if group in held:
            placed.extend((group, True, early) for early in waiting)
            last, waiting = group, []
        elif block.block_type == SEPARATOR and block.align_group:
            if last is None:
                waiting.append(block)
            else:
                placed.append((last, False, block))
    return placed


def _with(rows: list[dict], placed, row_of) -> list[dict]:
    before, after = defaultdict(list), defaultdict(list)
    for group, early, block in placed:
        (before if early else after)[group].append(block)
    shown = []
    for row in rows:
        group = str(row["align_group"])
        shown.extend(row_of(block, row) for block in before.get(group, ()))
        shown.append(row)
        shown.extend(row_of(block, row) for block in after.get(group, ()))
    return shown


def with_breaks(edition: Edition, rows: list[dict]) -> list[dict]:
    """An edition's public rows with the original's scene breaks it does not hold itself."""

    if not edition.source_edition_id:
        return rows  # the original holds its own
    placed = breaks_to_add(edition, {str(row["align_group"]) for row in rows})
    if not placed:
        return rows

    def row_of(block: ContentBlock, beside: dict) -> dict:
        return {
            **{key: beside[key] for key in _SINGLE if key in beside},
            "id": str(block.id),
            "block_id": block.block_id,
            "sequence": block.sequence,
            "block_type": SEPARATOR,
            "text": "",
            "sentences": [],
            "align_group": str(block.align_group),
            "source_ref": block.source_ref,
            "attributes": {},
            "notes": [],
            **_mark(_dotted(block)),
        }

    return _with(rows, placed, row_of)


def pair_with_breaks(edition: Edition, rows: list[dict]) -> list[dict]:
    """The rows of two editions read side by side, with the scene breaks neither row shows.

    Only the paragraphs both editions hold are paired, so a break that one of them lacks is
    in no row, and one that both lack (two translations) is in neither edition.
    """

    placed = breaks_to_add(edition, {str(row["align_group"]) for row in rows})
    if not placed:
        return rows

    def row_of(block: ContentBlock, beside: dict) -> dict:
        return {
            **{key: beside[key] for key in _PAIR if key in beside},
            "sequence": block.sequence,
            "block_type": SEPARATOR,
            "align_group": str(block.align_group),
            "primary_block_id": block.block_id,
            "secondary_block_id": block.block_id,
            "primary_text": "",
            "secondary_text": "",
            "primary_sentences": [],
            "secondary_sentences": [],
            "primary_notes": [],
            "secondary_notes": [],
            "alignment_provenance": None,
            "revision": "",
            "sentence_alignment": [],
            **_mark(_dotted(block)),
        }

    return _with(rows, placed, row_of)


def _dotted(block: ContentBlock) -> bool:
    return (block.attributes or {}).get("mark") == mark_rows.DOTS


def _mark(dotted: bool) -> dict:
    return {"mark": mark_rows.DOTS} if dotted else {}


# what is said of a paragraph's words, which a mark has none of
_WORDS = ("sense_spans", "character_mentions")
_NO_TEXT = {"text": "", "sentences": [], "notes": []}
_NO_PAIR = {
    "primary_text": "",
    "secondary_text": "",
    "primary_sentences": [],
    "secondary_sentences": [],
    "primary_notes": [],
    "secondary_notes": [],
    "alignment_provenance": None,
    "sentence_alignment": [],
}


def _as_break(row: dict, blank: dict, words: tuple[str, ...], dotted: bool) -> dict:
    shown = {key: value for key, value in row.items() if key not in words}
    shown.update({key: value for key, value in blank.items() if key in row})
    return {**shown, "block_type": SEPARATOR, **_mark(dotted)}


def with_marks(rows: list[dict]) -> list[dict]:
    """An edition's public rows, each paragraph that is a row of marks shown as a break.

    Nothing stored is changed: the edition keeps its paragraph and every fingerprint made
    from it.
    """

    shown = []
    for row in rows:
        if mark := mark_rows.kind_of(row["block_type"], row["text"]):
            row = _as_break(row, _NO_TEXT, _WORDS, mark == mark_rows.DOTS)
        elif row["block_type"] == SEPARATOR and (row.get("attributes") or {}).get("mark"):
            row = {**row, **_mark(row["attributes"]["mark"] == mark_rows.DOTS)}
        shown.append(row)
    return shown


def pair_with_marks(edition: Edition, rows: list[dict]) -> list[dict]:
    """The rows of two editions side by side, a row of marks on both sides shown as a break.

    A pair is a break when the first edition's paragraph is a row of marks and the second's
    is one too: where a translator wrote words there, the pair stays text.
    """

    dotted = set(
        ContentBlock.objects.filter(
            edition=edition, block_type=SEPARATOR, attributes__mark=mark_rows.DOTS
        ).values_list("block_id", flat=True)
    )
    words = tuple(f"{side}_{key}" for side in ("primary", "secondary") for key in _WORDS)
    shown = []
    for row in rows:
        mark = mark_rows.kind_of(row["block_type"], row["primary_text"])
        if mark and mark_rows.kind(row["secondary_text"]):
            row = _as_break(row, _NO_PAIR, words, mark == mark_rows.DOTS)
        elif row["block_type"] == SEPARATOR and row["primary_block_id"] in dotted:
            row = {**row, **_mark(True)}
        shown.append(row)
    return shown
