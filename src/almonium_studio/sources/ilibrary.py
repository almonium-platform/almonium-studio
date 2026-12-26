"""A book of ilibrary.ru (Alexei Komarov's library of Russian classics) as an EPUB.

The library takes its texts from academic editions and checks them against the print; a work
is a contents page (``/text/<number>/index.html``) and one page for each chapter
(``/text/<number>/p.<n>/index.html``), in windows-1251. There is no file of the whole book, so
the pages are fetched one by one and packed here into the EPUB the import reads: a page is a
document, its headings the chapter's name, its footnotes kept with it.

The owner asked for a better source of Russian books on 26 December 2026: Wikisource's Братья
Карамазовы came in as 259 chapters, 105 of them a few lines; from here it is its 97 pages.
"""

from __future__ import annotations

import html
import re
from pathlib import Path

from bs4 import BeautifulSoup, NavigableString, Tag
from ebooklib import epub

HOST = "ilibrary.ru"
ENCODING = "windows-1251"
INDEX_PATH = re.compile(r"^/text/(\d{1,7})/index\.html$")
# War and Peace is 361 pages; a contents page that lists more than this is not one book.
MAX_PAGES = 600
MAX_PAGE_BYTES = 3 * 1024 * 1024
MIN_PAGE_BYTES = 1024
# Between two pages when nobody is waiting: the library is one person's site.
PAGE_PAUSE_SECONDS = 0.5
# The share of a page's letters that must reach the book. What the packer does not know how
# to take would otherwise be left out without a word.
PACKED_SHARE = 0.995

_HEADINGS = ("h1", "h2", "h3", "h4", "h5", "h6")
# z is a paragraph, v a line of verse, pm a poem
_TAKEN = (*_HEADINGS, "z", "v", "pm")


def text_number(url_path: str) -> str | None:
    """The library's number for the work a contents page is of."""

    match = INDEX_PATH.match(url_path)
    return match.group(1) if match else None


def page_count(index: bytes, number: str) -> int:
    """How many pages the contents page of work ``number`` lists."""

    listed = re.findall(rf"/text/{number}/p\.(\d+)/index\.html".encode(), index)
    return max((int(page) for page in listed), default=0)


def page_path(number: str, page: int) -> str:
    return f"/text/{number}/p.{page}/index.html"


def pack(index: bytes, pages: list[bytes], book: Path) -> None:
    """Write the work's pages as an EPUB, a document for each page."""

    contents = BeautifulSoup(index.decode(ENCODING, "replace"), "html.parser")
    title = _text(contents.find("h1")) or "Untitled"
    author = _text(contents.find(class_="author"))
    made = epub.EpubBook()
    made.set_identifier(f"ilibrary:{title}")
    made.set_title(title)
    made.set_language("ru")
    if author:
        made.add_author(author)
    documents = []
    for number, page in enumerate(pages, start=1):
        document = epub.EpubHtml(title=f"p{number}", file_name=f"p{number}.xhtml", lang="ru")
        document.content = f"<html><body>{_page(page, number)}</body></html>"
        made.add_item(document)
        documents.append(document)
    made.spine = documents
    made.add_item(epub.EpubNcx())
    epub.write_epub(str(book), made)


def _page(page: bytes, number: int) -> str:
    """One page's text as XHTML: headings, paragraphs, verse, then its footnotes."""

    raw = page.decode(ENCODING, "replace")
    start = raw.find('id="text"')
    if start < 0:
        raise ValueError(f"page {number} has no text")
    start = raw.find(">", start) + 1
    end = raw.find("<iframe", start)
    body = raw[start : end if end >= 0 else None]
    notes = ""
    foot = body.find('<div class="fns"')
    if foot >= 0:
        notes, body = body[foot:], body[:foot]
    soup = BeautifulSoup(body, "html.parser")
    # the line that says where in the book the page is, the book's own title over its first
    # page, and the link that opens an extract
    for furniture in soup.select("#thdr, script, .ex_sref, .author, .title"):
        furniture.decompose()
    for mark in soup.find_all("fn"):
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
    return "".join(parts)


def _element(node: Tag) -> str:
    if node.name in _HEADINGS:
        # "IV<br>Третий сын Алеша" is one name: "IV. Третий сын Алеша"
        lines = [line.strip() for line in node.get_text("\n").split("\n") if line.strip()]
        name = ". ".join(lines)
        return f"<h2>{html.escape(name)}</h2>" if name else ""
    if node.name == "z":
        inner = re.sub(r"</?o>|<div[^>]*></div>", "", node.decode_contents())
        return f"<p>{inner}</p>"
    lines = [line.strip() for line in node.get_text("\n").split("\n") if line.strip()]
    return (
        '<div class="poem">' + "".join(f"<p>{html.escape(line)}</p>" for line in lines) + "</div>"
    )


def _text(node) -> str:
    return re.sub(r"\s+", " ", node.get_text(" ", strip=True)).strip() if node else ""


def _letters(text: str) -> int:
    return len(re.sub(r"\s+", "", text))
