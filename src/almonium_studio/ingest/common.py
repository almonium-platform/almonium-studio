"""Shared HTML-to-block extraction used by EPUB and the legacy adapter."""

from __future__ import annotations

import ast
import hashlib
import posixpath
import re
import statistics
from collections.abc import Callable, Iterable
from itertools import pairwise
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup, CData, NavigableString, Tag

from almonium_studio.ingest import mark_rows
from almonium_studio.models import BlockType, ContentBlock, IngestionWarning

BLOCK_PREFIX = {
    BlockType.PARAGRAPH: "p",
    BlockType.HEADING: "h",
    BlockType.VERSE_LINE: "vl",
    BlockType.VERSE_STANZA: "vs",
    BlockType.BLOCKQUOTE: "bq",
    BlockType.LETTER: "l",
    BlockType.EPIGRAPH: "e",
    BlockType.DIALOGUE: "d",
    BlockType.FOOTNOTE: "fn",
    BlockType.IMAGE: "i",
    BlockType.SEPARATOR: "sep",
}


def _rules_digest() -> str:
    """A digest of the code that cuts and reads a book: the ingest package and the chapter roles.

    Taken from the syntax tree with docstrings dropped, so comments and formatting do not
    count and nobody has to remember to bump anything: two different cuts on one day are two
    different versions, the same code on two machines is one.
    """

    here = Path(__file__).parent
    files = sorted(here.glob("*.py")) + [here.parent / "catalog" / "front_matter.py"]
    digest = hashlib.sha256()
    for file in files:
        tree = ast.parse(file.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            documented = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
            if isinstance(node, documented) and ast.get_docstring(node, clean=False) is not None:
                node.body = node.body[1:] or [ast.Pass()]
        digest.update(file.name.encode())
        digest.update(ast.dump(tree).encode())
    return digest.hexdigest()[:12]


# Which rules cut and read a book: an edition says which cut made it (its ingest run's
# processor_version), and the ones an older cut made can be found and re-cut. Until 2026-10-24
# every edition carried the package version alone, 0.2.0, which never changed.
INGEST_VERSION = f"cut-{_rules_digest()}"

SKIP_TAGS = {"script", "style", "nav", "noscript", "svg"}
HEADING_TAGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
TEXT_TAGS = {"p", "li", "pre", "figcaption", "dt", "dd"}
FOOTNOTE_MARKERS = {"footnote", "endnote", "rearnote"}
VERSE_MARKERS = {"poem", "poetry", "verse", "stanza"}
LETTER_MARKERS = {"letter", "telegram"}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def normalize_text(tag: Tag) -> str:
    """Keep inline boundaries natural while collapsing layout whitespace."""

    return re.sub(r"\s+", " ", tag.get_text("", strip=False)).strip()


def verse_lines(tag: Tag) -> list[str]:
    """Extract verse without turning inline emphasis into artificial line breaks."""

    parts: list[str] = []

    def collect(node: Tag) -> None:
        for child in node.children:
            if isinstance(child, NavigableString):
                parts.append(str(child))
            elif isinstance(child, Tag):
                if child.name == "br":
                    parts.append("\n")
                else:
                    collect(child)
                    if child.name in {"p", "div", "li"}:
                        parts.append("\n")

    collect(tag)
    lines = [re.sub(r"\s+", " ", line).strip() for line in "".join(parts).splitlines()]
    return [line for line in lines if line]


def marker_values(tag: Tag) -> set[str]:
    values = {value.lower() for value in tag.get("class", [])}
    for attribute in ("epub:type", "type", "role"):
        value = tag.get(attribute)
        if value:
            values.update(part.lower() for part in re.split(r"\s+", str(value)))
    return values


def has_marker(tag: Tag, markers: set[str]) -> bool:
    """Whether one of the tag's class or type names says ``markers``.

    A name says a marker when it is the marker, or holds it as a word of its own: "poem-body",
    "z3998:letter", "footnotes". A longer word that merely begins or ends with one does not:
    Italian Wikisource wraps every text in ``class="testi letteratura"``, and until 25
    December 2026 that read as a letter, so each chapter of fourteen books came in as one
    block of up to 48,000 characters.
    """

    values = marker_values(tag)
    if values & markers:
        return True
    return any(
        re.search(rf"(?<![a-z]){re.escape(marker)}s?(?![a-z])", value)
        for marker in markers
        for value in values
    )


def is_page_mark(tag: Tag, markers: set[str] | None = None) -> bool:
    """Whether the markup says this is a printed page or line number.

    The name itself, `pagenum`, or a maker's own name ending in it: Gutenberg's newer EPUBs
    write `x-ebookmaker-pageno` on an empty span (Os Maias, 990 of them).
    """

    markers = PAGE_MARKERS if markers is None else markers
    return tag.get("id", "").startswith("Page_") or any(
        value == marker or value.endswith(f"-{marker}")
        for value in marker_values(tag)
        for marker in markers
    )


def is_printed_mark(tag: Tag) -> bool:
    """Whether the element is a page number and no more: a paragraph named after the page it
    opens (``<p id="Page_12">``) is the author's."""

    return is_page_mark(tag) and len(normalize_text(tag)) <= PRINTED_MARK_CHARS


class BlockBuilder:
    """Assign deterministic IDs and chapter-local sequence numbers."""

    def __init__(self, edition_slug: str) -> None:
        self.edition_slug = edition_slug
        self.blocks: list[ContentBlock] = []
        self.warnings: list[IngestionWarning] = []
        self._sequence_by_chapter: dict[int, int] = {}

    def mark(self, chapter: int, *, since: int, **attributes: Any) -> None:
        """Give the blocks added since ``since`` to ``chapter`` these attributes."""

        for index in range(since, len(self.blocks)):
            block = self.blocks[index]
            if block.chapter == chapter:
                self.blocks[index] = block.model_copy(
                    update={"attributes": {**block.attributes, **attributes}}
                )

    def add(
        self,
        *,
        chapter: int,
        block_type: BlockType,
        text: str = "",
        source_ref: str | None = None,
        attributes: dict[str, Any] | None = None,
    ) -> None:
        text = text.strip()
        if mark := mark_rows.kind_of(block_type.value, text):
            # a row of asterisks, dashes or dots is a mark, not words: no model is given it
            block_type, text = BlockType.SEPARATOR, ""
            if mark == mark_rows.DOTS:
                attributes = {**(attributes or {}), "mark": mark_rows.DOTS}
        if not text and block_type not in {BlockType.IMAGE, BlockType.SEPARATOR}:
            self.warnings.append(
                IngestionWarning(
                    code="empty_block_skipped",
                    message=f"Skipped empty {block_type.value} element",
                    source_ref=source_ref,
                    chapter=chapter,
                )
            )
            return

        seq = self._sequence_by_chapter.get(chapter, 0) + 1
        self._sequence_by_chapter[chapter] = seq
        prefix = BLOCK_PREFIX[block_type]
        self.blocks.append(
            ContentBlock(
                edition_slug=self.edition_slug,
                block_id=f"c{chapter}.{prefix}{seq}",
                chapter=chapter,
                seq=seq,
                type=block_type,
                text=text,
                source_ref=source_ref,
                attributes=attributes or {},
            )
        )

    def put_in(self, index: int, *, chapter: int, texts: list[str], source_ref: str) -> None:
        """Set paragraphs before the block at ``index`` and number their chapter again."""

        self.blocks[index:index] = [
            ContentBlock(
                edition_slug=self.edition_slug,
                block_id=f"c{chapter}.p0",
                chapter=chapter,
                seq=1,
                type=BlockType.PARAGRAPH,
                text=text,
                source_ref=source_ref,
                attributes={"without_a_rule": True},
            )
            for text in texts
        ]
        seq = 0
        for place, block in enumerate(self.blocks):
            if block.chapter == chapter:
                seq += 1
                name = f"c{chapter}.{BLOCK_PREFIX[block.type]}{seq}"
                self.blocks[place] = block.model_copy(update={"seq": seq, "block_id": name})
        self._sequence_by_chapter[chapter] = seq

    def start_at_last_headings(self, chapter: int) -> bool:
        """Begin a new chapter at the headings ``chapter`` ends in, if it ends in any.

        Gutenberg saws a book into files by size, and the saw can fall between a chapter's
        heading and its first paragraph. The heading is no closing word of the chapter before
        then: the next file goes on under it.
        """

        first = len(self.blocks)
        while first and self.blocks[first - 1].chapter == chapter:
            if self.blocks[first - 1].type != BlockType.HEADING:
                break
            first -= 1
        if first == len(self.blocks) or not first or self.blocks[first - 1].chapter != chapter:
            return False
        for seq, place in enumerate(range(first, len(self.blocks)), 1):
            name = f"c{chapter + 1}.{BLOCK_PREFIX[BlockType.HEADING]}{seq}"
            self.blocks[place] = self.blocks[place].model_copy(
                update={"chapter": chapter + 1, "seq": seq, "block_id": name}
            )
        self._sequence_by_chapter[chapter] -= len(self.blocks) - first
        self._sequence_by_chapter[chapter + 1] = len(self.blocks) - first
        return True


def extract_blocks(
    root: Tag,
    *,
    chapter: int,
    source_name: str,
    builder: BlockBuilder,
    resolve_image: Callable[[str], str] | None = None,
) -> None:
    """Walk a content root once, emitting presentation-independent blocks."""

    counting: dict[int, set[int]] = {}

    def reference(tag: Tag) -> str:
        anchor = tag.get("id")
        return f"{source_name}#{anchor}" if anchor else source_name

    def emit_verse(tag: Tag) -> None:
        lines = verse_lines(tag)
        if not lines:
            builder.add(
                chapter=chapter,
                block_type=BlockType.VERSE_STANZA,
                source_ref=reference(tag),
            )
            return
        builder.add(
            chapter=chapter,
            block_type=BlockType.VERSE_STANZA,
            text="\n".join(lines),
            source_ref=reference(tag),
            attributes={"line_count": len(lines)},
        )

    def emit_svg_image(tag: Tag) -> None:
        """Emit the bitmap an <svg> wraps; ignore genuine vector decoration.

        Full-page images are routinely wrapped in an SVG viewport, so skipping
        every <svg> would silently drop illustration plates and leave the page
        looking empty.
        """

        image = tag.find("image")
        href = str(image.get("xlink:href") or image.get("href") or "").strip() if image else ""
        if not href:
            return
        builder.add(
            chapter=chapter,
            block_type=BlockType.IMAGE,
            source_ref=resolve_image(href) if resolve_image else href,
            attributes={
                key: str(image[key]) for key in ("width", "height") if image.get(key) is not None
            },
        )

    def visit(tag: Tag) -> None:
        if tag.get("hidden") is not None:
            return
        if tag.name == "svg":
            emit_svg_image(tag)
            return
        if tag.name in SKIP_TAGS:
            return

        markers = marker_values(tag)
        source_ref = reference(tag)

        if tag.name == "img":
            src = str(tag.get("src", "")).strip()
            if not src:
                builder.warnings.append(
                    IngestionWarning(
                        code="image_without_source",
                        message="Skipped image without a src attribute",
                        source_ref=source_ref,
                        chapter=chapter,
                    )
                )
                return
            image_ref = resolve_image(src) if resolve_image else src
            builder.add(
                chapter=chapter,
                block_type=BlockType.IMAGE,
                source_ref=image_ref,
                attributes={
                    key: str(tag[key])
                    for key in ("alt", "title", "width", "height")
                    if tag.get(key) is not None
                },
            )
            return

        if tag.name == "hr":
            builder.add(
                chapter=chapter,
                block_type=BlockType.SEPARATOR,
                source_ref=source_ref,
            )
            return
        if tag.name == "tr":
            # a row of a book laid out as a table: its cells are one line
            table = tag.find_parent("table") or root  # a table cut by size has lost its frame
            if id(table) not in counting:  # once for a table: the Iliad is one of 13,989 rows
                counting[id(table)] = _numbering(table)
            cells = [
                cell
                for cell in tag.find_all(["td", "th"], recursive=False)
                if normalize_text(cell) and id(cell) not in counting[id(table)]
            ]
            if len(cells) == 1 and cells[0].find("br"):
                lines = verse_lines(cells[0])
                if looks_like_verse(lines):  # a stanza set whole into one cell (Poe's palace)
                    emit_verse(cells[0])
                    return
            words = [normalize_text(cell) for cell in cells]
            if words:
                # a sum is set a digit to a cell (Humpty Dumpty's 365 - 1)
                line = ("" if all(len(word) == 1 for word in words) else " ").join(words)
                builder.add(
                    chapter=chapter,
                    block_type=BlockType.VERSE_LINE
                    if len(line) < VERSE_LINE_CHARS
                    else BlockType.PARAGRAPH,
                    text=line,
                    source_ref=source_ref,
                )
            else:
                for image in tag.find_all("img"):
                    visit(image)
            return

        if is_set_by_lines(tag):
            emit_verse(tag)
            return

        if tag.name in HEADING_TAGS:
            builder.add(
                chapter=chapter,
                block_type=BlockType.HEADING,
                text=normalize_text(tag),
                source_ref=source_ref,
                attributes={"level": int(tag.name[1])},
            )
            return

        if tag.name == "aside" or markers & FOOTNOTE_MARKERS or has_marker(tag, FOOTNOTE_MARKERS):
            builder.add(
                chapter=chapter,
                block_type=BlockType.FOOTNOTE,
                text=normalize_text(tag),
                source_ref=source_ref,
            )
            return

        if markers & {"stanza"} or has_marker(tag, {"stanza"}):
            emit_verse(tag)
            return

        if tag.name == "blockquote" or markers & {"blockquote"}:
            builder.add(
                chapter=chapter,
                block_type=BlockType.BLOCKQUOTE,
                text=normalize_text(tag),
                source_ref=source_ref,
            )
            return

        if has_marker(tag, LETTER_MARKERS):
            builder.add(
                chapter=chapter,
                block_type=BlockType.LETTER,
                text=normalize_text(tag),
                source_ref=source_ref,
            )
            return

        if has_marker(tag, {"epigraph"}):
            builder.add(
                chapter=chapter,
                block_type=BlockType.EPIGRAPH,
                text=normalize_text(tag),
                source_ref=source_ref,
            )
            return

        if tag.name in TEXT_TAGS:
            if is_printed_mark(tag) or PAGE_NUMBER_LINE.match(normalize_text(tag)):
                return  # a printed page number set as its own paragraph
            images = tag.find_all("img")
            if images:
                for image in images:
                    visit(image)
                if not normalize_text(tag):
                    return

            if has_marker(tag, VERSE_MARKERS) or any(
                has_marker(parent, VERSE_MARKERS)
                for parent in tag.parents
                if isinstance(parent, Tag)
            ):
                for line in verse_lines(tag):
                    builder.add(
                        chapter=chapter,
                        block_type=BlockType.VERSE_LINE,
                        text=line,
                        source_ref=source_ref,
                    )
                return

            block_type = (
                BlockType.DIALOGUE
                if has_marker(tag, {"dialogue", "speech"})
                else BlockType.PARAGRAPH
            )
            builder.add(
                chapter=chapter,
                block_type=block_type,
                text=normalize_text(tag),
                source_ref=source_ref,
            )
            return

        # a container's own text: Gutenberg's verse and its plain-text-born books put the
        # words straight into a <div>, lines parted by <br> and paragraphs by a blank line,
        # with no <p> anywhere (Os Lusíadas: 2,656 <br> and not one paragraph element)
        loose: list = []
        # where the container ends any line with a <br>, that is how it ends all of them, and
        # a newline in its text is only how the file was typed (Os Maias: every printed line
        # of 1888 on a line of the file, and <br><br> between the paragraphs)
        breaks_marked = any(
            isinstance(child, Tag)
            and (child.name == "br" or (child.name in INLINE_TAGS and child.find("br")))
            for child in tag.children
        )
        for child in tag.children:
            if isinstance(child, Tag) and is_printed_mark(child):
                loose.append(PAGE_MARK)  # a page number of the printed book, not its words
                continue
            if isinstance(child, NavigableString) or (
                isinstance(child, Tag) and (child.name == "br" or child.name in INLINE_TAGS)
            ):
                loose.append(child)
                continue
            emit_loose(loose, tag, breaks_marked)
            loose = []
            if isinstance(child, Tag):
                visit(child)
        emit_loose(loose, tag, breaks_marked)

    def emit_loose(nodes: list, parent: Tag, breaks_marked: bool) -> None:
        for lines in loose_paragraphs(nodes, breaks_marked=breaks_marked):
            if not lines:
                continue
            if looks_like_verse(lines):
                builder.add(
                    chapter=chapter,
                    block_type=BlockType.VERSE_STANZA,
                    text="\n".join(lines),
                    source_ref=reference(parent),
                    attributes={"line_count": len(lines)},
                )
            else:
                builder.add(
                    chapter=chapter,
                    block_type=BlockType.PARAGRAPH,
                    text=" ".join(lines),
                    source_ref=reference(parent),
                )

    visit(root)


INLINE_TAGS = {
    "a",
    "abbr",
    "b",
    "cite",
    "code",
    "em",
    "i",
    "q",
    "small",
    "span",
    "strong",
    "sub",
    "sup",
    "u",
}
# Lines this short, on the median, are verse; longer ones are prose wrapped at the line.
VERSE_LINE_CHARS = 60
# Gutenberg keeps the printed page numbers in the text as "[pg 5]" or "[5]" spans and anchors.
# A school edition also numbers every fifth line, "1-15", in the middle of its sentences.
PAGE_MARKERS = {"pagenum", "pageno", "pagenumber", "page-number", "folio", "linenum", "lineno"}
PRINTED_MARK_CHARS = 12  # "[Page 1024]"
# A bracketed number, or one that says it is a page; a bare "1" between stanzas is the stanza's.
PAGE_NUMBER_LINE = re.compile(
    r"^\[\s*(?:pg\.?|p\.|page)?\s*[0-9ivxlc]+\s*\]$|^(?:pg\.?|page)\s*\d+$", re.IGNORECASE
)


# What stands in a run of loose text for a page number taken out of it, and for a <br>.
PAGE_MARK = "\x00"
_LINE_BREAK = "\x01"
_GAP = r"[ \t\r\f\v]"


def _inline_text(tag: Tag) -> str:
    """The words of an inline tag, its own line breaks kept: a quoted song is often one <span>
    with a <br> after each line (Boule de Suif, the Marseillaise)."""

    parts: list[str] = []
    for node in tag.descendants:
        if isinstance(node, Tag):
            if node.name == "br":
                parts.append(_LINE_BREAK)
        elif type(node) in (NavigableString, CData):
            parts.append(str(node))
    return " ".join(parts)


def loose_paragraphs(nodes: list, *, breaks_marked: bool | None = None) -> list[list[str]]:
    """The paragraphs in a run of text nodes, <br> and inline tags: lists of lines.

    A paragraph ends at two line breaks in a row or at a blank line in the text itself. A
    line ends at a <br>; where the text marks no line with a <br> (`breaks_marked`, by
    default whether this run has one), a line ends at a newline instead, as in a book born
    as plain text. A page number between two lines ends neither a line nor a paragraph.
    Comments and whitespace-only runs give nothing.
    """

    pieces: list[str] = []
    for node in nodes:
        if node is PAGE_MARK:
            pieces.append(PAGE_MARK)
        elif isinstance(node, Tag):
            pieces.append(_LINE_BREAK if node.name == "br" else _inline_text(node))
        elif type(node) is NavigableString:
            pieces.append(str(node))
    text = "".join(pieces)
    if breaks_marked is None:
        breaks_marked = _LINE_BREAK in text
    ends = f"[\n{_LINE_BREAK}]"
    # a page number on a line of its own goes with one of the two line ends around it, so
    # that no blank line stands where it was: Os Maias came in with 567 paragraphs cut there
    text = "".join(
        PAGE_MARK if PAGE_NUMBER_LINE.match(re.sub(r"\s+", " ", part).strip()) else part
        for part in re.split(f"({ends})", text)
    )
    text = re.sub(f"(?<={ends}){_GAP}+(?={PAGE_MARK})", "", text)
    text = re.sub(f"(?<={ends}){PAGE_MARK}{_GAP}*{ends}", "", text).replace(PAGE_MARK, "")
    if breaks_marked:
        text = re.sub(rf"\n{_GAP}*\n", _LINE_BREAK * 2, text).replace("\n", " ")
    text = text.replace(_LINE_BREAK, "\n")
    paragraphs: list[list[str]] = []
    for chunk in re.split(rf"\n{_GAP}*\n", text):
        lines = [re.sub(r"\s+", " ", line).strip() for line in chunk.split("\n")]
        lines = [line for line in lines if line and not PAGE_NUMBER_LINE.match(line)]
        if lines:
            paragraphs.append(lines)
    return paragraphs


_NUMBER = re.compile(r"[\d.,;:()\[\]\s-]+")
_WHOLE_NUMBER = re.compile(r"[(\[]?\s*(\d+)\s*[.)\]]?")


def _numbering(table: Tag) -> set[int]:
    """The cells at the ends of a table's rows that only count its lines: 5, 10, 15.

    A number is a line's number when the ones in its column go up, row after row. Any other
    is what the table says: the hours of young Gatsby's day were taken for line numbers.
    """

    counting: set[int] = set()
    rows = [
        [cell for cell in row.find_all(["td", "th"], recursive=False)]
        for row in table.find_all("tr")
    ]
    for end in (0, -1):
        cells = [row[end] for row in rows if len(row) > 1 and _NUMBER.fullmatch(row[end].text)]
        cells = [cell for cell in cells if cell.text.strip()]
        numbers = [_WHOLE_NUMBER.fullmatch(cell.text.strip()) for cell in cells]
        if len(cells) < 2 or not all(numbers):
            continue
        values = [int(number[1]) for number in numbers if number]
        if all(first < second for first, second in pairwise(values)):
            counting |= {id(cell) for cell in cells}
    return counting


def is_set_by_lines(tag: Tag) -> bool:
    """Whether this is one stanza with an element to every line of it.

    `<div class="poetry"><div class="verse">` (Le Grand Meaulnes), `<div class="vers">` in a
    poem (Jules Verne) and `tei-l` in `tei-lg` (Der Untertan) came in as a paragraph a line.
    """

    if tag.name not in {"div", "section"}:
        return False
    values = marker_values(tag)
    if not (values & VERSE_MARKERS or "tei-lg" in values):
        return False
    lines = [child for child in tag.children if isinstance(child, Tag) and child.name != "br"]
    if not lines or any(
        isinstance(child, NavigableString) and child.strip() for child in tag.children
    ):
        return False
    return all(
        line.name in {"div", "span"}
        and not (marker_values(line) & {"stanza", "tei-lg"})
        and all(inner.name in INLINE_TAGS for inner in line.find_all(True))
        and len(normalize_text(line)) < 2 * VERSE_LINE_CHARS
        for line in lines
    )


def looks_like_verse(lines: list[str]) -> bool:
    if len(lines) < 2:
        return False
    return statistics.median(len(line) for line in lines) < VERSE_LINE_CHARS


def epub_image_resolver(document_name: str) -> Callable[[str], str]:
    base = posixpath.dirname(document_name)

    def resolve(src: str) -> str:
        return posixpath.normpath(posixpath.join(base, src))

    return resolve


def parse_html(content: bytes | str) -> BeautifulSoup:
    return BeautifulSoup(content, "html.parser")


def further_pieces(blocks: Iterable[ContentBlock]) -> set[int]:
    """The chapters that only go on with the one before them, a cut of ours and not the author's.

    A piece that opens under a heading of its own is a chapter, wherever the cut fell.
    """

    going_on: set[int] = set()
    titled: set[int] = set()
    for block in blocks:
        if block.attributes.get("continues"):
            going_on.add(block.chapter)
        if block.type == BlockType.HEADING and not block.attributes.get("part"):
            titled.add(block.chapter)
    return going_on - titled


def fold_heading_only_chapters(
    blocks: list[ContentBlock],
) -> tuple[list[ContentBlock], list[IngestionWarning]]:
    """Join every heading-only chapter to the chapter after it, as that chapter's part label.

    The splitter opens a chapter at every heading, so a heading followed at once by another
    heading becomes a chapter of its own title: Zarathustra's "Erster Theil", a poem's title
    ahead of its numbered sections. Such a chapter has headings and at most images, no text.
    Its blocks move to the front of the next chapter; its headings are marked ``part`` so the
    next chapter keeps its own title. The chapters are numbered again from 0 and the block
    ids follow. A heading-only chapter at the very end, a closing word such as "FINE.", joins
    the chapter before it: it is the end of that chapter, not a chapter.
    """

    by_chapter: dict[int, list[ContentBlock]] = {}
    for block in blocks:
        by_chapter.setdefault(block.chapter, []).append(block)
    numbers = sorted(by_chapter)
    groups: list[list[ContentBlock]] = []
    carry: list[ContentBlock] = []
    folded = 0
    for number in numbers:
        group = by_chapter[number]
        heading_only = any(block.type == BlockType.HEADING for block in group) and all(
            block.type in (BlockType.HEADING, BlockType.IMAGE, BlockType.SEPARATOR)
            for block in group
        )
        if heading_only:
            carry.extend(
                block.model_copy(update={"attributes": {**block.attributes, "part": True}})
                if block.type == BlockType.HEADING
                else block
                for block in group
            )
            folded += 1
            continue
        groups.append(carry + group)
        carry = []
    if carry and groups:
        groups[-1].extend(carry)  # the closing word ends the last chapter
    elif carry:
        groups.append(carry)
    if not folded:
        return blocks, []
    renumbered = []
    for chapter, group in enumerate(groups):
        for seq, block in enumerate(group, 1):
            renumbered.append(
                block.model_copy(
                    update={
                        "chapter": chapter,
                        "seq": seq,
                        "block_id": f"c{chapter}.{BLOCK_PREFIX[block.type]}{seq}",
                    }
                )
            )
    return renumbered, [
        IngestionWarning(
            code="heading_only_chapters_folded",
            message=(
                f"{folded} heading-only chapter(s) joined the chapter after them as part labels"
            ),
        )
    ]
