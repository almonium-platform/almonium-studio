"""Cut Wikisource's export pages and licence banners out of a ws-export EPUB.

Wikisource's official exporter (ws-export.wmcloud.org) wraps the text in pages
of its own: ``title.xhtml``, a title page that ends "Exported from Wikisource on
<date>", and ``about.xhtml``, "About this digital edition", which carries the
CC BY-SA/GFDL notice and the list of every volunteer who touched the
transcription, often several screens long. The index page also ends with the
wiki's licence banner ("This work is in the public domain in the United
States..."). None of it is the book. The exporter names both pages the same
way in every language, and the banner is one ``licenseContainer`` element, so
they are dropped by name and class rather than by wording.

A page title that names several works, or several editions of one, exports
the list of them instead of a text; that is refused outright, because nothing
downstream can make a book of it. Such a page carries the wiki's disambiguation
class or Commons' "Disambig" icon and little else.

The exporter writes one file for each page of the wiki, and a book kept as one page a chapter
comes out as one file a chapter. The chapter's name is then seldom a heading in the file: it
is the page's name, which the exporter writes into the book's list of contents and nowhere in
the text (*Senhora*: "Capítulo II"), or it is a centred line of ordinary type (*Through the
Looking-Glass*: "CHAPTER II." over "THE GARDEN OF LIVE FLOWERS."). :func:`name_chapters` gives
every such file a heading, the page's own line where it has one and the list's name where it
has none. Until 25 December 2026 these books came in with no chapter named.

A page also carries what the wiki shows around a text and what leads from one page to the
next: the box that says how far the text was proofread, the bar with the author and the
chapters before and after, and on the book's first page the list of its chapters, each a link
to that chapter's file. A reader has the contents already and the rest was never the book;
:func:`trim_wikisource_matter` drops them.
"""

from __future__ import annotations

import re
import warnings
from pathlib import PurePosixPath
from urllib.parse import unquote, urlsplit

from bs4 import BeautifulSoup, Tag, XMLParsedAsHTMLWarning
from ebooklib import ITEM_NAVIGATION, epub

from almonium_studio.ingest.common import HEADING_TAGS
from almonium_studio.models import IngestionWarning

EXPORT_PAGES = {"title.xhtml", "about.xhtml"}
LICENCE_BANNER_CLASS = "licenseContainer"
DISAMBIGUATION_CLASS = "ws-disambiguation"
DISAMBIGUATION_ICON = "disambig"
# A list of works or editions is a few lines; a text that merely opens with a
# "for other editions, see..." note runs far longer.
DISAMBIGUATION_MAX_CHARS = 3000
# What the wiki shows around a text: the bar naming the author and the pages before and after
# (Greek, English), the box saying how far the text was proofread, the search box and the
# links to sister projects (Italian).
FURNITURE_CLASSES = {"headertemplate", "header_notes", "quality-ns0", "ricerca-container"}
FURNITURE_IDS = {"textquality", "dati", "interProject", "headertemplate"}
# An element this much made of links to the book's other files is a line of its list of
# chapters ("Il piccolo patriotta padovano (racconto mensile)"), not a sentence that mentions
# one.
LINKED_SHARE = 0.5
# A chapter's name on its page is a line or two; anything longer is the text beginning.
NAME_MAX_CHARS = 160
NAME_LINES = 3
_LEAVES = ["p", "div", "center", "li", "dd", "dt", "td", "th", *sorted(HEADING_TAGS)]
_CHAPTER_WORD = re.compile(
    r"^(?:chapter|chapitre|cap[ií]tulo|capitolo|kapitel|κεφ[αά]λαιο[νς]?|rozdział|глава|розділ"
    r"|hoofdstuk|kapitlet?|bölüm)\b",
    re.IGNORECASE,
)
_NUMERAL_ONLY = re.compile(r"^[-–—(\[§\s]*(?:[ivxlcdm]+|\d{1,3})[-–—.)\]:\s]*$", re.IGNORECASE)

Document = tuple[str, Tag]


def is_wikisource_export(book: epub.EpubBook) -> bool:
    """True when the EPUB was made by Wikisource's exporter.

    The exporter names Wikisource as the book producer and the wiki page as
    the identifier and source; either is enough.
    """

    contributors = {
        str(value).strip().casefold() for value, _ in book.get_metadata("DC", "contributor")
    }
    if "wikisource" in contributors:
        return True
    for name in ("source", "identifier"):
        for value, _ in book.get_metadata("DC", name):
            host = (urlsplit(str(value).strip()).hostname or "").casefold()
            if host == "wikisource.org" or host.endswith(".wikisource.org"):
                return True
    return False


def trim_wikisource_matter(
    documents: list[Document],
) -> tuple[list[Document], list[IngestionWarning]]:
    """Drop the exporter's own pages and the licence banners from the rest."""

    warnings: list[IngestionWarning] = []
    kept: list[Document] = []
    for name, root in documents:
        if PurePosixPath(name).name in EXPORT_PAGES:
            warnings.append(
                IngestionWarning(
                    code="wikisource_matter_trimmed",
                    message="Dropped the Wikisource export page (title page or credits)",
                    source_ref=name,
                )
            )
            continue
        banners = root.find_all(class_=LICENCE_BANNER_CLASS)
        for banner in banners:
            banner.decompose()
        headed = _headings_over_text(root)
        for tag in root.find_all(_is_furniture):
            if not tag.decomposed:
                tag.decompose()
        _drop_headings_left_bare(root, headed)
        if banners:
            warnings.append(
                IngestionWarning(
                    code="wikisource_matter_trimmed",
                    message="Dropped the Wikisource licence banner",
                    source_ref=name,
                )
            )
        kept.append((name, root))
    if kept and all(_is_disambiguation(root) for _, root in kept):
        raise ValueError(
            "Wikisource exported a disambiguation page, not a text: the page title names "
            "several works or editions. Ask for the page of one edition instead."
        )
    return kept, warnings


def _is_disambiguation(root: Tag) -> bool:
    if root.find(class_=DISAMBIGUATION_CLASS) is not None:
        return True
    if len(root.get_text(" ", strip=True)) > DISAMBIGUATION_MAX_CHARS:
        return False
    return any(
        DISAMBIGUATION_ICON in f"{image.get('src', '')} {image.get('resource', '')}".casefold()
        for image in root.find_all("img")
    )


def _is_furniture(tag: Tag) -> bool:
    if FURNITURE_CLASSES & set(tag.get("class") or []):
        return True
    # the exporter numbers a repeated id: "textquality-n10"
    return re.sub(r"-n\d+$", "", str(tag.get("id") or "")) in FURNITURE_IDS


def _file(reference: str) -> str:
    return PurePosixPath(unquote(urlsplit(reference).path)).name


def contents_names(book: epub.EpubBook) -> dict[str, str]:
    """The name the book's list of contents gives each of its files, by file name.

    Read from the navigation page, or from the older ``toc.ncx`` when the book has none. A
    file the list names twice keeps the first name; an entry that points into the middle of a
    file names a section of it, not the file.
    """

    names: dict[str, str] = {}
    for item in book.get_items():
        is_page = isinstance(item, epub.EpubNav) or "nav" in (getattr(item, "properties", []) or [])
        if not is_page and item.get_type() != ITEM_NAVIGATION:
            continue
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", XMLParsedAsHTMLWarning)  # toc.ncx is XML
            soup = BeautifulSoup(item.get_content(), "html.parser")
        if is_page:
            entries = [(a.get("href", ""), a.get_text(" ", strip=True)) for a in soup.find_all("a")]
        else:
            entries = [
                (
                    (point.find("content") or {}).get("src", ""),
                    point.find("text").get_text(" ", strip=True) if point.find("text") else "",
                )
                for point in soup.find_all("navpoint")
            ]
        for reference, name in entries:
            name = " ".join(name.split())
            if reference and name and not urlsplit(reference).fragment:
                names.setdefault(_file(reference), name)
        if names and is_page:
            break
    return names


def drop_chapter_lists(documents: list[Document]) -> list[IngestionWarning]:
    """Take out the lines that are links to the book's other files: the wiki's list of chapters.

    ``documents`` is changed in place: a page left with nothing is taken off the list.

    The first page of a book kept as one page a chapter is that list, and a part's page lists
    its own chapters. Read as text, *Memórias Póstumas de Brás Cubas* began with 160 chapters
    of two words each. A sentence that mentions another chapter stays: only an element at
    least half made of such links goes. What held nothing but those lines goes with them: the
    page number beside each, the list itself, and the heading that stood over the list
    ("Indice"), which would otherwise be read as the name of the chapter after it.
    """

    files = {PurePosixPath(name).name for name, _ in documents}
    warnings: list[IngestionWarning] = []
    for name, root in documents:
        own = PurePosixPath(name).name
        headed = _headings_over_text(root)
        around: list[Tag] = []
        dropped = 0
        for tag in root.find_all(["li", "p", "dd", "dt", "tr", "div"]):
            if tag.decomposed or tag.find(["li", "p", "dd", "dt", "tr", "div", "table"]):
                continue
            text = len(tag.get_text("", strip=True))
            linked = sum(
                len(a.get_text("", strip=True))
                for a in tag.find_all("a", href=True)
                if _file(a["href"]) in files - {own}
            )
            if linked and linked >= LINKED_SHARE * text:
                around.extend(parent for parent in tag.parents if parent is not root)
                tag.decompose()
                dropped += 1
        if not dropped:
            continue
        for holder in around:
            if holder.decomposed or holder.find(["img", "image"]):
                continue
            left = _line(holder)
            # the page number beside the line, or its number in the list: "— II", "Capitulo I"
            if not any(c.isalpha() for c in left) or (len(left) <= 30 and _is_chapter_word(left)):
                holder.decompose()
        _drop_headings_left_bare(root, headed)
        warnings.append(
            IngestionWarning(
                code="wikisource_matter_trimmed",
                message=f"Dropped {dropped} lines of the wiki's list of chapters",
                source_ref=name,
            )
        )
    # a page that was nothing but the list, with at most the wiki's picture of the book over
    # it, is no longer a page of the book
    listed = {warning.source_ref for warning in warnings}
    documents[:] = [
        (name, root)
        for name, root in documents
        if name not in listed or root.get_text("", strip=True)
    ]
    return warnings


def _headings_over_text(root: Tag) -> set[int]:
    return {id(heading) for heading in root.find_all(sorted(HEADING_TAGS)) if _heads(heading)}


def _drop_headings_left_bare(root: Tag, headed: set[int]) -> None:
    """Drop the headings that stood over something which has just been taken out."""

    for heading in root.find_all(sorted(HEADING_TAGS)):
        if id(heading) in headed and not _heads(heading):
            heading.decompose()


def _heads(heading: Tag) -> bool:
    """Whether text that is not another heading follows this heading before the next one."""

    for string in heading.find_all_next(string=True):
        if not string.strip() or heading in string.parents:
            continue
        return not any(
            isinstance(parent, Tag) and parent.name in HEADING_TAGS for parent in string.parents
        )
    return False


def _fold(text: str) -> str:
    return "".join(character for character in text.casefold() if character.isalnum())


def _line(tag: Tag) -> str:
    return " ".join(tag.get_text(" ", strip=True).split())


def _opening(root: Tag) -> tuple[list[Tag], Tag | None]:
    """The page's first lines while they are short enough to be a chapter's name, and the
    first line of all, which a heading is set before."""

    lines: list[Tag] = []
    first = None
    for tag in root.find_all(_LEAVES):
        if tag.find(_LEAVES + ["table", "ul", "ol"]):
            continue
        text = _line(tag)
        if not text:
            continue
        first = first or tag
        if len(text) > NAME_MAX_CHARS or len(lines) == NAME_LINES:
            break
        lines.append(tag)
    return lines, first


def _joined(first: str, second: str) -> str:
    return f"{first} {second}" if first[-1:] in ".:;,-–—" else f"{first}. {second}"


def _is_chapter_word(text: str) -> bool:
    return bool(_CHAPTER_WORD.match(text) or _NUMERAL_ONLY.match(text))


def name_chapters(
    documents: list[Document], names: dict[str, str], *, book_title: str
) -> list[IngestionWarning]:
    """Give every file of a one-page-a-chapter book the heading its chapter is known by.

    A file that opens with a heading is left alone. Otherwise the page's own opening lines
    become the heading when they are the chapter's name: the lines that spell what the list
    of contents calls the file, or a chapter's number with that name under it, which are
    joined ("CHAPTER II. THE GARDEN OF LIVE FLOWERS."), or a chapter's number alone. A page
    that begins straight in the story is given the list's name as a heading. The book's first
    page, which the list calls by the book's title, is not a chapter and gets none.
    """

    if len(documents) < 2:
        return []
    named = 0
    for name, root in documents:
        known = names.get(PurePosixPath(name).name, "")
        if not known or _fold(known) == _fold(book_title):
            continue
        lines, first = _opening(root)
        if first is None:
            continue
        texts = [_line(tag) for tag in lines]
        if lines and lines[0].name in HEADING_TAGS:
            # the chapter's number is a heading and its name a plain line under it
            if (
                len(lines) > 1
                and lines[1].name not in HEADING_TAGS
                and _fold(texts[1]) == _fold(known)
                and _is_chapter_word(texts[0])
            ):
                lines[0].string = _joined(texts[0], texts[1])
                lines[1].decompose()
                named += 1
            continue
        heading = ""
        taken = 0
        for count in range(len(lines), 0, -1):
            if _fold("".join(texts[:count])) == _fold(known):
                # one line broken in two reads better as the list writes it
                broken = count == 1 and lines[0].find("br") is not None
                heading, taken = known if broken else " ".join(texts[:count]), count
                break
        if (
            not heading
            and len(lines) > 1
            and _is_chapter_word(texts[0])
            and _fold(known).endswith(_fold(texts[1]))
        ):
            heading, taken = _joined(texts[0], texts[1]), 2
        if not heading and lines and _is_chapter_word(texts[0]):
            heading, taken = texts[0], 1
        if not heading:
            heading = known
        title = Tag(name="h2")
        title.string = heading
        first.insert_before(title)
        for tag in lines[:taken]:
            tag.decompose()
        named += 1
    if not named:
        return []
    return [
        IngestionWarning(
            code="wikisource_chapters_named",
            message=(
                f"Named {named} chapters from the page's opening lines or, where a page has "
                "none, from the book's list of contents"
            ),
        )
    ]
