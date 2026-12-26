"""A book of ilibrary.ru (Alexei Komarov's library of Russian classics) as an EPUB.

The library takes its texts from academic editions and checks them against the print; a work
is a contents page (``/text/<number>/index.html``) and one page for each chapter
(``/text/<number>/p.<n>/index.html``), in windows-1251. There is no file of the whole book, so
the pages are fetched one by one and packed here into the EPUB the import reads: a page is a
document, its headings the chapter's name, its footnotes kept with it.

The owner asked for a better source of Russian books on 26 December 2026: Wikisource's Братья
Карамазовы came in as 259 chapters, 105 of them a few lines; from here it is its 97 pages.

Some works are only there as a part of a collection: Тарас Бульба is pages 3 to 14 of Миргород.
A link to the page a part starts on (``/text/<number>/p.<n>/index.html``) is that part alone;
the contents page says where it ends.
"""

from __future__ import annotations

import html
import re
from pathlib import Path

from bs4 import BeautifulSoup, NavigableString, Tag
from ebooklib import epub

HOST = "ilibrary.ru"
ENCODING = "windows-1251"
WORK_PATH = re.compile(r"^/text/(\d{1,7})/(?:p\.(\d{1,4})/)?index\.html$")
# War and Peace is 361 pages; a contents page that lists more than this is not one book.
MAX_PAGES = 600
MAX_PAGE_BYTES = 3 * 1024 * 1024
MIN_PAGE_BYTES = 1024
# A page is a few dozen kilobytes and comes in a third of a second; one that sends nothing for
# this long is not coming on this connection.
PAGE_READ_TIMEOUT_SECONDS = 5
# How many connections a page is asked for on before the book is given up. Asked from the
# servers, about half the connections stall on a page over 16 KB (measured 26 December 2026:
# 15 of 32 tries of one page), so ten in a row fail once in a thousand pages.
PAGE_TRIES = 10
# Between two pages when nobody is waiting: the library is one person's site.
PAGE_PAUSE_SECONDS = 0.5
# The share of a page's letters that must reach the book. What the packer does not know how
# to take would otherwise be left out without a word.
PACKED_SHARE = 0.995

_HEADINGS = ("h1", "h2", "h3", "h4", "h5", "h6")
# z is a paragraph (a stanza when it holds lines), v a line of verse, pm a poem, st a stage
# direction
_TAKEN = (*_HEADINGS, "z", "v", "pm", "st")
_BLOCK = re.compile(r"<(/?)(z|st|h[1-6])\b[^>]*>", re.IGNORECASE)
# The printed editions the site follows set a dash tight after a full stop or a comma
# ("слышит вдруг Очумелов.— Ребята", 19 times in the 940 words of Хамелеон), a habit of
# metal type. On a screen it reads as a slip, and a sentence does not end where a full stop
# has no space after it: the dash gets the space it has after "?" and "!" in the same texts.
# (the ";" that ends "&nbsp;" is no semicolon)
_TIGHT_DASH = re.compile(r"([.,:!?…]|(?<!&nbsp)(?<!&#160);)(&#151;|&mdash;|—)")


def work(url_path: str) -> tuple[str, int | None] | None:
    """The library's number for the work a link is to, and the page a part of it starts on.

    A contents page is the whole work and has no such page; a page of text is the part of a
    collection that starts there.
    """

    match = WORK_PATH.match(url_path)
    if not match:
        return None
    return match.group(1), int(match.group(2)) if match.group(2) else None


def index_path(number: str) -> str:
    return f"/text/{number}/index.html"


def page_count(index: bytes, number: str) -> int:
    """How many pages the contents page of work ``number`` lists."""

    listed = re.findall(rf"/text/{number}/p\.(\d+)/index\.html".encode(), index)
    return max((int(page) for page in listed), default=0)


def page_path(number: str, page: int) -> str:
    return f"/text/{number}/p.{page}/index.html"


def span(index: bytes, number: str, first: int | None) -> tuple[int, int, str]:
    """The first and last page to fetch, and the part's name when it is one part.

    The contents page lists its lines by depth: a part runs from its line to the next line
    that is no deeper. Тарас Бульба, on page 3 of Миргород, ends before Вий on page 15.
    """

    count = page_count(index, number)
    if first is None:
        return 1, count, ""
    lines = _contents(index, number)
    at = next((place for place, line in enumerate(lines) if line[1] == first), None)
    if at is None:
        raise ValueError(f"the contents page has no part that starts on page {first}")
    depth, _, name = lines[at]
    later = [page for deep, page, _ in lines[at + 1 :] if deep <= depth and page > first]
    return first, (later[0] - 1 if later else count), name


def _contents(index: bytes, number: str) -> list[tuple[int, int, str]]:
    """The lines of the contents page: how deep, which page, what name."""

    soup = BeautifulSoup(index.decode(ENCODING, "replace"), "html.parser")
    lines = []
    for row in soup.select(".toc tr"):
        deep = row.find(class_=re.compile(r"^l\d$"))
        link = row.find("a", href=re.compile(rf"^/text/{number}/p\.\d+/index\.html$"))
        if deep is None or link is None:
            continue
        page = int(re.search(r"/p\.(\d+)/", link["href"]).group(1))
        lines.append((int(deep["class"][0][1:]), page, _text(link)))
    return lines


def pack(index: bytes, pages: list[bytes], book: Path, name: str = "") -> None:
    """Write the work's pages as an EPUB, a document for each page.

    ``name`` is the part's, when the pages are one part of a collection.
    """

    contents = BeautifulSoup(index.decode(ENCODING, "replace"), "html.parser")
    title = name or _text(contents.find("h1")) or "Untitled"
    author = _text(contents.find(class_="author"))
    made = epub.EpubBook()
    made.set_identifier(f"ilibrary:{title}")
    made.set_title(title)
    made.set_language("ru")
    # read by the import: a file of this book is a chapter (ingest/epub.py, is_chapter_a_file)
    made.add_metadata("DC", "contributor", HOST)
    if author:
        made.add_author(author)
    documents = []

    def add(name: str, body: str) -> None:
        document = epub.EpubHtml(title=name, file_name=f"{name}.xhtml", lang="ru")
        document.content = f"<html><body>{body}</body></html>"
        made.add_item(document)
        documents.append(document)

    for number, page in enumerate(pages, start=1):
        parts = _page(page, number, title)
        # "Часть первая", "Книга первая", then the chapter's own name: what stands over the
        # chapter's name goes in a file of its own, which the import reads as the labels of a
        # part and not as the chapter's title
        opening = next(
            (at for at, part in enumerate(parts) if not part.startswith("<h2>")), len(parts)
        )
        if 1 < opening < len(parts):
            add(f"p{number}-part", "".join(parts[: opening - 1]))
            parts = parts[opening - 1 :]
        add(f"p{number}", "".join(parts))
    made.spine = documents
    made.add_item(epub.EpubNcx())
    epub.write_epub(str(book), made)


def _page(page: bytes, number: int, title: str) -> list[str]:
    """One page's text as XHTML blocks: headings, paragraphs, verse, then its footnotes."""

    raw = page.decode(ENCODING, "replace")
    start = raw.find('id="text"')
    if start < 0:
        raise ValueError(f"page {number} has no text")
    start = raw.find(">", start) + 1
    end = raw.find("<iframe", start)
    body = _TIGHT_DASH.sub(r"\1 \2", raw[start : end if end >= 0 else None])
    notes = ""
    foot = body.find('<div class="fns"')
    if foot >= 0:
        notes, body = body[foot:], body[:foot]
    soup = BeautifulSoup(_closed(body), "html.parser")
    # the line that says where in the book the page is, the author's name, and the link that
    # opens an extract
    for furniture in soup.select("#thdr, script, .ex_sref, .author"):
        furniture.decompose()
    # the book's own title over its first page, with what is printed under it ("Роман в
    # четырех частях с эпилогом"), is not a chapter's name; a story's title over its first
    # page in a collection is
    for over in soup.select(".title"):
        if _text(over.find(_HEADINGS) or over).casefold() == title.casefold():
            over.decompose()
    for mark in soup.find_all("fn"):
        mark.replace_with(NavigableString(f"[{mark.get_text(strip=True)}]"))
    # the author's own notes, printed at the end of the book: "для меня 1." is "для меня [1]."
    for mark in soup.find_all("sup"):
        if mark.find("a") and mark.get_text(strip=True).isdigit():
            mark.replace_with(NavigableString(f"[{mark.get_text(strip=True)}]"))
    letters = _letters(soup.get_text())
    parts: list[str] = []
    loose: list[str] = []

    def close() -> None:
        # words outside any paragraph: a dedication, a letter's signature
        said = re.sub(r"\s+", " ", " ".join(loose)).strip()
        loose.clear()
        if said:
            parts.append(f"<p>{html.escape(said)}</p>")

    for node in soup.descendants:
        if isinstance(node, Tag):
            if node.name not in _TAKEN or node.find_parent(_TAKEN):
                continue
            close()
            parts.append(_element(node))
        elif isinstance(node, NavigableString) and node.strip() and not node.find_parent(_TAKEN):
            loose.append(str(node))
    close()
    written = "".join(parts)
    if letters and _letters(BeautifulSoup(written, "html.parser").get_text()) < letters * (
        PACKED_SHARE
    ):
        raise ValueError(f"page {number} holds text the import does not know how to take")
    for note in BeautifulSoup(notes, "html.parser").select("span[id^=fnt]"):
        mark = _text(note.find("fnn"))
        said = " ".join(_text(paragraph) for paragraph in note.find_all("z"))
        if said:
            parts.append(f'<aside class="footnote"><p>[{mark}] {html.escape(said)}</p></aside>')
    return [part for part in parts if part]


def _closed(body: str) -> str:
    """The page with every paragraph closed where the next block starts.

    The site leaves a paragraph open here and there (one in the second act of На дне), and a
    parser then takes the rest of the page for that paragraph's inside.
    """

    out: list[str] = []
    last, inside = 0, False
    for mark in _BLOCK.finditer(body):
        closing, name = bool(mark.group(1)), mark.group(2).lower()
        if name == "z" and closing:
            if not inside:  # a close with nothing open
                out.append(body[last : mark.start()])
                last = mark.end()
            inside = False
        elif not closing:
            if inside:
                out.append(body[last : mark.start()] + "</z>")
                last = mark.start()
            inside = name == "z"
    out.append(body[last:])
    return "".join(out)


def _element(node: Tag) -> str:
    if node.name in _HEADINGS:
        # "IV<br>Третий сын Алеша" is one name: "IV. Третий сын Алеша"
        lines = [line.strip() for line in node.get_text("\n").split("\n") if line.strip()]
        name = ". ".join(lines)
        return f"<h2>{html.escape(name)}</h2>" if name else ""
    if node.name == "st" or (node.name == "z" and not node.find("v")):
        if not node.get_text(strip=True):
            return ""  # the site spaces its text with empty paragraphs
        inner = re.sub(r"</?o>|<div[^>]*></div>", "", node.decode_contents())
        return f"<p>{inner}</p>"
    # a poem, a line, or a stanza: a paragraph that holds lines (Евгений Онегин is all stanzas)
    for line in node.find_all("v"):
        line.insert_after(NavigableString("\n"))
    lines = [line.strip() for line in node.get_text().split("\n") if line.strip()]
    return (
        '<div class="poem">' + "".join(f"<p>{html.escape(line)}</p>" for line in lines) + "</div>"
    )


def _text(node) -> str:
    return re.sub(r"\s+", " ", node.get_text(" ", strip=True)).strip() if node else ""


def _letters(text: str) -> int:
    return len(re.sub(r"\s+", "", text))
