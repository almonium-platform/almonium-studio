"""Cut a spine document that holds several chapters at its chapter headings.

Project Gutenberg's EPUBs do not give every chapter its own document: a long
book is sawn into ``-h-0``, ``-h-1``, ... files of roughly 150,000 characters
each, and a short one is a single file. The chapters inside are plain ``<h2>``
siblings of the paragraphs (``-I- Perdido``, ``I.``, ``LE CRIME AU PÈRE
BONIFACE``), so reading one document as one chapter leaves the reader a
120,000-character page and the adaptation probe nothing under its limit.

A document is cut where a chapter heading stands: an ``h1``-``h3``, or a
paragraph that is nothing but a chapter label (``CAPÍTULO I``, ``II.``,
``Kapitel 3: Der Aufbruch``) or is marked as a heading by its class. A run of
headings with no prose between them (a part title over its first chapter, a
title page's author and title lines) is one chapter, named after its first
heading. Cuts are made at the heading level most of the document's chapters
use and at shallower ones, so a numbered section inside a story (``<p>II</p>``
under an ``<h2>`` story title) does not become a chapter of its own. Nothing is
cut inside a table, verse, a quotation or a footnote, and a document shorter
than a title page is never cut at all.

Gutenberg saws the files by size, not at chapter ends, so the next file opens in
the middle of a chapter. :func:`opens_without_heading` lets the adapter attach
that opening to the chapter the previous file ended in.
"""

from __future__ import annotations

import re
from collections import Counter

from bs4 import NavigableString, Tag

from almonium_studio.ingest.common import (
    FOOTNOTE_MARKERS,
    HEADING_TAGS,
    LETTER_MARKERS,
    SKIP_TAGS,
    VERSE_MARKERS,
    has_marker,
    marker_values,
    normalize_text,
)

# A document over this length is cut at every chapter heading it has; a shorter
# one only when it holds at least two chapters, and never under the floor,
# where several headings are a title page, not a book.
LONG_DOCUMENT_CHARS = 25_000
SHORT_DOCUMENT_CHARS = 3_000
# A document this long that stays one chapter is reported for a person to see.
UNSPLIT_DOCUMENT_CHARS = 60_000
# A document longer than UNSPLIT_DOCUMENT_CHARS with no heading to cut at is cut by size
# instead, at block boundaries, into parts of about this many characters: Damiano (766,000
# characters in two files) and Venus im Pelz (241,000 in one) have no chapters at all, and
# neither a judge nor an adapter nor a reader takes a book in one piece.
SIZE_SPLIT_TARGET_CHARS = 20_000

# Gutenberg's Portuguese books of 1899 and 1890 (Dom Casmurro, O Cortiço) mark every chapter with an
# h4 and its title with an h5; the level most chapters use is cut at, so a deeper heading only ever
# starts a chapter in a document that has no shallower ones.
CHAPTER_HEADING_TAGS = {"h1", "h2", "h3", "h4", "h5"}
UNSPLITTABLE_TAGS = {"table", "pre", "blockquote", "ul", "ol", "dl", "aside", "figure"} | SKIP_TAGS
UNSPLITTABLE_MARKERS = VERSE_MARKERS | FOOTNOTE_MARKERS | LETTER_MARKERS | {"epigraph", "toc"}
# A paragraph carrying one of these classes is the chapter's heading in styles
# that do not use heading elements.
HEADING_CLASSES = {
    "chapter",
    "chaptertitle",
    "chapter-title",
    "chapterhead",
    "chapter-head",
    "chaphead",
    "heading",
    "titre",
}
MAX_LABEL_CHARS = 120

LABEL_WORDS = (
    r"(?:chapter|chapitre|cap[ií]tulo|capitolo|kapitel|teil|part|partie|parte"
    r"|book|livre|libro|buch|tome|band)"
)
ROMAN = r"(?=[ivxlcdm])m{0,3}(?:cm|cd|d?c{0,3})(?:xc|xl|l?x{0,3})(?:ix|iv|v?i{0,3})"
# A Roman numeral typed on a Cyrillic keyboard: Ukrainian "І" and "Х", "С", "М" look the same
# in print. UkrLib's Місто numbers its first chapter with the Cyrillic letter and the others
# with Latin ones; ELTeC's Захар Беркут numbers every chapter so.
CYRILLIC_NUMERAL = str.maketrans("ІіХхСсМм", "IiXxCcMm")
_CYRILLIC_NUMERAL_ONLY = re.compile(r"^[-–—(\[\s]*[ІіХхСсМмIVXLCDMivxlcdm]+[-–—.)\]:\s]*$")
_BARE_NUMBER = re.compile(r"^[-–—(\[\s]*(?P<number>\d{1,3})[-–—.)\]:\s]*$")
_BARE_ROMAN = re.compile(rf"^[-–—(\[\s]*{ROMAN}[-–—.)\]:\s]*$", re.IGNORECASE)
# A document whose chapters are numbered in Roman numerals, at least this many of them, and
# which has fewer than half as many paragraphs that are a bare number: those are page numbers
# left in the text, not chapters. Кайдашева сім'я on UkrLib has "290" between V and VI.
ROMAN_CHAPTERS_FOR_PAGE_NUMBERS = 2
NUMERAL = rf"(?P<numeral>{ROMAN}|\d{{1,3}})"
# "I.", "-II-", "CAPÍTULO I", "Kapitel 3:" ... and, with a label word, the
# chapter's own title after a separator: "CAPÍTULO I. Perdido".
CHAPTER_LABEL = re.compile(
    rf"^[-–—(\[]*\s*(?:{LABEL_WORDS}\s+)?{NUMERAL}\s*[-–—.)\]:]*$"
    rf"|^{LABEL_WORDS}\s+(?P<labelled>{ROMAN}|\d{{1,3}})\s*[-–—.:]\s*\S.*$",
    re.IGNORECASE,
)

# A chapter numbered in words, the whole paragraph: "Erstes Kapitel", "Dreizehntes Kapitel",
# "Première Partie", "Chapitre premier", "Capítulo primero", "Parte seconda", "Book the
# First". Gutenberg's books made from plain text have no other mark of a chapter: Effi Briest
# (36 chapters) and Der Tod in Venedig (5) were cut by size into 29 and 9 untitled parts.
_ROMANCE_ORDINAL = (
    r"(?:primeir[oa]|primer[oa]?|prim[oa]|segund[oa]|second[oa]|terceir[oa]|tercer[oa]?|terz[oa]"
    r"|cuart[oa]|quart[oa]|quint[oa]|sext[oa]|sest[oa]|s[eé]ptim[oa]|s[eé]tim[oa]|settim[oa]"
    r"|octav[oa]|oitav[oa]|ottav[oa]|noven[oa]|non[oa]|d[eé]cim[oa]|[uú]ltim[oa])"
)
_ROMANCE_WORD = r"(?:cap[ií]tulo|capitolo|parte|libro|livro|tomo)"
_FRENCH_ORDINAL = r"(?:premi[eè]re?|seconde?|derni[eè]re?|\w+i[eè]me)"
_FRENCH_WORD = r"(?:chapitre|livre|partie|tome)"
_ENGLISH_NUMBER = (
    r"(?:first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|eleventh|twelfth|last"
    r"|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen"
    r"|sixteen|seventeen|eighteen|nineteen|twenty)"
)
SPELLED_LABEL = re.compile(
    r"^(?:"
    r"\w+te[rs]?\s+(?:kapitel|buch|teil|theil|band|abschnitt)"
    rf"|{_FRENCH_WORD}\s+{_FRENCH_ORDINAL}|{_FRENCH_ORDINAL}\s+{_FRENCH_WORD}"
    rf"|{_ROMANCE_WORD}\s+{_ROMANCE_ORDINAL}|{_ROMANCE_ORDINAL}\s+{_ROMANCE_WORD}"
    rf"|(?:chapter|book|part|volume)\s+(?:the\s+)?{_ENGLISH_NUMBER}"
    r")\s*[.:]?$",
    re.IGNORECASE,
)


def split_at_chapter_headings(root: Tag) -> list[Tag]:
    """Return the chapters a document holds, in order, or ``[root]`` unchanged.

    The root is edited in place when it is cut: it keeps whatever stands before
    the first chapter heading, and every later chapter is moved into a fresh
    container in document order. Chapter-label paragraphs become ``h2``
    elements then, so the chapter is titled by them instead of repeating them
    as its first paragraph.
    """

    length = document_length(root)
    if length < SHORT_DOCUMENT_CHARS:
        return [root]
    headings = chapter_headings(root)
    if not headings:
        return [root]
    starts, preamble = _chapter_starts(root, headings)
    starts = _at_chapter_level(starts)
    chapters = len(starts) + (1 if preamble else 0)
    if chapters < 2 or (length <= LONG_DOCUMENT_CHARS and len(starts) < 2):
        return [root]

    for heading in headings:
        if heading.name not in HEADING_TAGS:
            heading.name = "h2"
    segments: list[Tag] = []
    for heading in reversed(starts):
        segments.insert(0, _detach_from(heading, root))
    if preamble:
        segments.insert(0, root)
    else:
        # Whitespace or an empty wrapper ahead of the first heading: keep it
        # with the first chapter rather than losing an image that sits there.
        for child in reversed(list(root.children)):
            segments[0].insert(0, child.extract())
    return segments


def split_by_size(root: Tag, target: int = SIZE_SPLIT_TARGET_CHARS) -> list[Tag]:
    """Cut a document with no chapter headings into parts of about ``target`` characters.

    The cut falls between the document's blocks, never inside one, so a paragraph is never
    torn. The parts have no title; the chapter roles treat an untitled book as all story.
    ``[root]`` comes back unchanged when the document would not make two parts.
    """

    if document_length(root) < 2 * target:
        return [root]
    container = root
    total = document_length(root)
    # what stands beside the element that holds the text: a title page before it, a closing
    # line after it. It was dropped with the frame until December 2026.
    before: list = []
    after: list = []
    while True:
        # the element holding the text is the container, whatever it is called and whatever
        # stands beside it: a div, a section, or the table, body and rows a book was laid out
        # in (the Greek Iliad: a title page, then a table of 13,989 rows, one line each)
        children = [child for child in container.children if isinstance(child, Tag)]
        dominant = next(
            (
                child
                for child in children
                if child.name not in ("p", "pre")
                and document_length(child) >= LAYOUT_TABLE_SHARE * total
            ),
            None,
        )
        if dominant is None:
            break
        beside = list(container.children)
        place = next(index for index, child in enumerate(beside) if child is dominant)
        before += beside[:place]
        after = beside[place + 1 :] + after
        container = dominant
    parts: list[list] = [[]]
    size = 0
    previous = None  # the last child that was not whitespace
    for child in list(container.children):
        # loose text counts too (the Iliad is 630,000 characters of verse parted by <br>), and
        # a run of it is cut only where a paragraph ends: at a blank line or a double <br>; a
        # part twice the target with no such place is cut at the next line
        if isinstance(child, Tag):
            length = len(child.get_text(" ", strip=True))
            after_break = isinstance(previous, Tag) and previous.name == "br"
            boundary = child.name != "br" or after_break or size > 2 * target
        else:
            length = len(str(child).strip())
            boundary = bool(re.search(r"\n[ \t]*\n", str(child)))
        if parts[-1] and size + length > target and boundary:
            parts.append([])
            size = 0
        parts[-1].append(child)
        size += length
        if isinstance(child, Tag) or str(child).strip():
            previous = child
    if len(parts) < 2:
        return [root]
    parts[0] = before + parts[0]
    parts[-1] = parts[-1] + after
    segments: list[Tag] = []
    for group in parts:
        segment = Tag(name="div")
        for child in group:
            segment.append(child.extract())
        segments.append(segment)
    return segments


def document_length(root: Tag) -> int:
    return len(root.get_text(" ", strip=True))


def opens_without_heading(root: Tag) -> bool:
    """True when the document's first words are prose, not a chapter heading.

    A link back to the contents above the heading ("[Inhalt]" in the books tei2html makes) is
    neither. Taken for prose, it left chapters 4 and 10 of Der Prozess inside 3 and 9.
    """

    led = False
    for string in root.find_all(string=True):
        if type(string) is not NavigableString or not string.strip():
            continue
        if not _is_body_text(string, root):
            return False
        if string.find_parent("a", href=True) or not any(map(str.isalnum, string)):
            led = True
            continue
        return not any(
            isinstance(parent, Tag) and (parent.name in HEADING_TAGS or _is_label(parent))
            for parent in string.parents
        )
    return led


# A heading text that comes back this often in one document names a speaker in a play, not a
# chapter: Palvelusväkeä came in as 307 chapters called PEKKA and HANNA.
REPEATED_HEADING_TIMES = 3


def chapter_headings(root: Tag) -> list[Tag]:
    """The elements a chapter may start at, in document order."""

    found: list[Tag] = []
    spelled: set[int] = set()
    for tag in root.find_all(list(CHAPTER_HEADING_TAGS) + ["p", "div"]):
        if _inside_unsplittable(tag, root):
            continue
        if tag.name in CHAPTER_HEADING_TAGS:
            if normalize_text(tag):
                found.append(tag)
        elif _is_label(tag):
            found.append(tag)
            if SPELLED_LABEL.match(normalize_text(tag)):
                spelled.add(id(tag))
    if len(spelled) < len(found):
        # a document with any other mark of a chapter keeps to it: Germinal's "Deuxième
        # Partie" stands over an <h2> "I", and read as a chapter's start it took that
        # chapter's name and left the chapter to the one before
        found = [tag for tag in found if id(tag) not in spelled]
    found = _without_page_numbers(found)
    times = Counter(normalize_text(tag).casefold() for tag in found)
    return [tag for tag in found if times[normalize_text(tag).casefold()] < REPEATED_HEADING_TIMES]


def _without_page_numbers(found: list[Tag]) -> list[Tag]:
    """Drop the bare numbers among chapters numbered in Roman numerals: they count pages."""

    labels = [tag for tag in found if tag.name not in CHAPTER_HEADING_TAGS]
    numbers = [tag for tag in labels if _BARE_NUMBER.match(normalize_text(tag))]
    roman = [tag for tag in labels if _BARE_ROMAN.match(_latin_numeral(normalize_text(tag)))]
    if len(roman) < ROMAN_CHAPTERS_FOR_PAGE_NUMBERS or not 0 < len(numbers) * 2 < len(roman):
        return found
    dropped = {id(tag) for tag in numbers}
    return [tag for tag in found if id(tag) not in dropped]


def _latin_numeral(text: str) -> str:
    """A numeral typed in Cyrillic look-alikes, in Latin letters; any other text as it is."""

    return text.translate(CYRILLIC_NUMERAL) if _CYRILLIC_NUMERAL_ONLY.match(text) else text


# A table holding this share of a document's text is its layout, not a table of data: R.U.R.
# on Gutenberg is a whole play inside one centred table, chapter headings and all.
LAYOUT_TABLE_SHARE = 0.8


def _inside_unsplittable(tag: Tag, root: Tag) -> bool:
    for parent in tag.parents:
        if parent is root or not isinstance(parent, Tag):
            break
        if parent.name == "table" and _is_layout_table(parent, root):
            continue
        if parent.name in UNSPLITTABLE_TAGS or has_marker(parent, UNSPLITTABLE_MARKERS):
            return True
    return False


def _is_layout_table(table: Tag, root: Tag) -> bool:
    total = document_length(root)
    return total > 0 and document_length(table) / total >= LAYOUT_TABLE_SHARE


def _is_label(tag: Tag) -> bool:
    """A paragraph that is only a chapter label, or is marked as a heading."""

    if tag.find(["p", "div", "table", "ul", "ol", "blockquote", "pre", *HEADING_TAGS]):
        return False
    text = normalize_text(tag)
    if not text or len(text) > MAX_LABEL_CHARS:
        return False
    if marker_values(tag) & HEADING_CLASSES:
        return True
    if SPELLED_LABEL.match(text):
        return True
    match = CHAPTER_LABEL.match(_latin_numeral(text))
    if match is None:
        return False
    numeral = match.group("numeral") or match.group("labelled")
    # Roman numerals are set in one case; "Mix." is a word, not 1009.
    return numeral.isdigit() or numeral.isupper() or numeral.islower()


def _chapter_starts(root: Tag, headings: list[Tag]) -> tuple[list[Tag], bool]:
    """Which headings begin a chapter, and whether prose stands before the first.

    Walking the text in document order, a heading starts a chapter only when
    something other than headings has been written since the last start; a
    trailing heading with nothing after it stays with the chapter before.
    """

    heading_ids = {id(heading) for heading in headings}
    starts: list[Tag] = []
    body_since_start = False
    preamble = False
    seen_heading = False
    for string in root.find_all(string=True):
        if type(string) is not NavigableString or not string.strip():
            continue
        heading = _enclosing(string, heading_ids, root)
        if heading is not None:
            if not seen_heading or body_since_start:
                if heading is not (starts[-1] if starts else None):
                    starts.append(heading)
                body_since_start = False
            seen_heading = True
            continue
        if _is_body_text(string, root):
            if not seen_heading:
                preamble = True
            body_since_start = True
    if starts and not body_since_start:
        # Headings with nothing after them close the chapter before; when they
        # are all the document has, it is a title page, not chapters.
        starts.pop()
    return starts, preamble


def _at_chapter_level(starts: list[Tag]) -> list[Tag]:
    """Keep the starts at the level most chapters use, and any shallower ones.

    A label paragraph counts as deeper than every heading element: it names
    the chapters only in a document that has no other way of marking them.
    """

    if not starts:
        return starts
    levels = [_level(heading) for heading in starts]
    dominant = max(sorted(set(levels)), key=levels.count)
    return [heading for heading, level in zip(starts, levels, strict=True) if level <= dominant]


def _level(heading: Tag) -> int:
    return int(heading.name[1]) if heading.name in HEADING_TAGS else len(HEADING_TAGS) + 1


def _enclosing(string: NavigableString, heading_ids: set[int], root: Tag) -> Tag | None:
    for parent in string.parents:
        if parent is root or not isinstance(parent, Tag):
            return None
        if id(parent) in heading_ids:
            return parent
    return None


def _is_body_text(string: NavigableString, root: Tag) -> bool:
    for parent in string.parents:
        if parent is root or not isinstance(parent, Tag):
            return True
        if parent.name in HEADING_TAGS or parent.name in SKIP_TAGS:
            return False
    return True


def _detach_from(start: Tag, root: Tag) -> Tag:
    """Move ``start`` and everything after it, up to the root, into a new container."""

    container = Tag(name="div")
    trailing: list[list] = []
    current: Tag | None = start
    while current is not None and current is not root:
        trailing.append(list(current.next_siblings))
        current = current.parent
    container.append(start.extract())
    for siblings in trailing:
        for sibling in siblings:
            container.append(sibling.extract())
    return container
