"""Everything a file says is in the book: what no rule had a place for is kept where it stands.

Books lost passages at import and nobody was told. Text a rule did not know, a song set in a
table, an inscription in bare ``<div>`` lines, was passed over without a word, and the holes
were found by a reader (24 December 2026: fourteen books, and *Le Rouge et le Noir* spoke of a
play whose quotation was gone). The rules are better now, but a rule only covers what somebody
has seen. So the file's own words are compared with the blocks made from them, letter for
letter, and what is in the file and in no block becomes a paragraph at its place, with a line
in the log so that the markup gets a rule of its own.

Letters are compared and nothing else: a number left out on purpose (a printed page, a line of a
poem) is not a loss, and no two ways of setting spaces differ.
"""

from __future__ import annotations

import logging
import re
from xml.etree.ElementTree import Element

from bs4 import CData, NavigableString, Tag

from almonium_studio.ingest.common import (
    INLINE_TAGS,
    SKIP_TAGS,
    BlockBuilder,
    is_printed_mark,
)
from almonium_studio.models import IngestionWarning

logger = logging.getLogger(__name__)

# Shorter than this and with no line of its own, it is a label or a mark and not a passage.
MIN_LETTERS = 3
# A block this short is looked for together with the ones after it: "Oui." is on every page.
_PROBE_LETTERS = 40
# What a TEI file says about the page or the picture, not in the book's words.
_TEI_ASIDE = {"pb", "lb", "cb", "fw", "figDesc", "titlePage"}
# The number of a printed page in the text, which the rules drop from a line of its own.
_PAGE = re.compile(
    r"\[\s*(?:pg\.?|p\.|page)?\s*[0-9ivxlc]+\s*\]|^\s*(?:pg\.?|page)\s*\d+\s*$", re.I | re.M
)
_BREAK = "\n"


def html_text(root: Tag) -> str:
    """The words of a document as its reader sees them, a line for every block of its markup."""

    parts: list[str] = []

    def walk(tag: Tag) -> None:
        if tag.get("hidden") is not None or tag.name in SKIP_TAGS or is_printed_mark(tag):
            return
        block = tag.name not in INLINE_TAGS
        if block:
            parts.append(_BREAK)
        for child in tag.children:
            if isinstance(child, Tag):
                walk(child)
            elif type(child) in (NavigableString, CData):
                parts.append(re.sub(r"\s+", " ", child))
        if block:
            parts.append(_BREAK)

    walk(root)
    return "".join(parts)


def tei_text(root: Element) -> str:
    """The words of a TEI text, a line for every element of it that is not inside a line."""

    parts: list[str] = []

    def walk(element: Element) -> None:
        name = element.tag.rsplit("}", 1)[-1] if isinstance(element.tag, str) else "pb"
        if name not in _TEI_ASIDE:
            inside = name in {"hi", "emph", "foreign", "seg", "q", "ref", "name", "title", "gap"}
            parts.append("" if inside else _BREAK)
            parts.append(re.sub(r"\s+", " ", element.text or ""))
            for child in element:
                walk(child)
            parts.append("" if inside else _BREAK)
        parts.append(re.sub(r"\s+", " ", element.tail or "") if element is not root else "")

    walk(root)
    return "".join(parts)


def _letters(text: str) -> str:
    return "".join(character for character in _PAGE.sub(" ", text) if character.isalpha())


def _places(said: str, blocks: list[str]) -> list[tuple[int, int, int]]:
    """Where each block's letters stand in the file's: start, end, and the block's number."""

    places: list[tuple[int, int, int]] = []
    cursor = 0
    for number, letters in enumerate(blocks):
        if not letters:
            continue
        at = cursor if said.startswith(letters, cursor) else -1
        if at < 0:
            probe = letters
            for following in blocks[number + 1 :]:
                if len(probe) >= _PROBE_LETTERS:
                    break
                probe += following
            at = said.find(probe, cursor)
        if at < 0:
            at = said.find(letters, cursor)
        if at >= 0:
            cursor = at + len(letters)
            places.append((at, cursor, number))
            continue
        # a TEI division gives its own words before those of the divisions inside it
        while (at := said.find(letters, at + 1)) >= 0:
            if all(at + len(letters) <= start or end <= at for start, end, _ in places):
                places.append((at, at + len(letters), number))
                break
    return sorted(places)


def keep_what_is_left_out(
    builder: BlockBuilder, text: str, *, since: int, source_ref: str, chapter: int
) -> None:
    """Give a paragraph to every passage of ``text`` that no block since ``since`` holds."""

    text = _PAGE.sub(" ", text)
    positions = [index for index, character in enumerate(text) if character.isalpha()]
    said = "".join(text[index] for index in positions)
    made = [_letters(block.text) for block in builder.blocks[since:]]
    places = _places(said, made)
    if lost := sum(map(bool, made)) - len(places):
        # a block the file does not say word for word: what is missing around it is unknown
        _tell(
            builder,
            "text_not_compared",
            f"{lost} block(s) are not in the file as they stand, so what the import left out "
            "of it is not known",
            source_ref,
            chapter,
        )
        return
    gaps, cursor, before = [], 0, None
    for start, end, number in [*places, (len(said), len(said), None)]:
        if start - cursor >= MIN_LETTERS:
            gaps.append((cursor, start, before))
        cursor, before = end, number
    opens = builder.blocks[since].chapter if len(builder.blocks) > since else chapter
    for start, end, before in sorted(gaps, key=lambda gap: -1 if gap[2] is None else gap[2])[::-1]:
        # from the last to the first, so that the places before them stand
        index = since if before is None else since + before + 1
        into = opens if before is None else builder.blocks[index - 1].chapter
        passage = _passage(text, positions[start], positions[end - 1] + 1)
        builder.put_in(index, chapter=into, texts=passage, source_ref=source_ref)
        _tell(
            builder,
            "text_without_a_rule",
            f"Kept text no import rule had a place for: {' / '.join(passage)[:300]}",
            source_ref,
            into,
        )


def _passage(text: str, opening: int, closing: int) -> list[str]:
    """The lines of a stretch of the text, with the punctuation around it."""

    while opening and not text[opening - 1].isspace():
        opening -= 1
    while closing < len(text) and not text[closing].isspace():
        closing += 1
    lines = (re.sub(r"\s+", " ", line).strip() for line in text[opening:closing].split(_BREAK))
    return [line for line in lines if line]


def _tell(builder: BlockBuilder, code: str, message: str, source_ref: str, chapter: int) -> None:
    logger.error("%s, %s: %s", builder.edition_slug, source_ref, message)
    builder.warnings.append(
        IngestionWarning(code=code, message=message, source_ref=source_ref, chapter=chapter)
    )
