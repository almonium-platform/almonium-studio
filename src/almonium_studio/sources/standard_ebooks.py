"""A Standard Ebooks book from where its makers publish its source: their GitHub.

Every book of theirs is a repository of its own, given to the public domain (CC0), whose
``src`` folder is the EPUB unzipped. The site's own downloads are for people: since December 2026
they go through a page with a token, and the site's robots file asks AI services to leave them
alone. Studio asked the site first for 15 books and took Gutenberg's text without a word.

What is theirs and not the author's stays out: the title page, imprint, colophon, licence and
half title, and the invisible word joiners that hold their dashes to the words. A chapter's
number and name, which they set as two lines, are one heading: "XXXI: The Escape".
"""

from __future__ import annotations

import re
import zipfile
from pathlib import Path
from urllib.parse import urlsplit

HOST = "codeload.github.com"
# GitHub's own limit; the longest names, of books with several translators, are cut there
MAX_NAME = 100
# The repository holds the cover's painting as scanned beside the book: Ethan Frome is 39 MB.
MAX_BYTES = 150 * 1024 * 1024
# What one page of the book may unpack to; the longest chapters are under 2 MB.
MAX_PAGE_BYTES = 20 * 1024 * 1024
NOT_THE_BOOK = ("titlepage", "halftitlepage", "imprint", "colophon", "uncopyright")

_WORD_JOINER = re.compile("\u2060|&#8288;|&#x2060;", re.I)
_HEADING = re.compile(r"<hgroup\b[^>]*>(.*?)</hgroup>", re.S)
_LINE = re.compile(r"<(h[1-6]|p)\b([^>]*)>(.*?)</\1>", re.S)
_ITEM = re.compile(r'\s*<itemref\b[^>]*\bidref="(?:' + "|".join(NOT_THE_BOOK) + r')\.xhtml"[^>]*/>')


def archive_url(url: str) -> str:
    """The repository's archive for a book's download address on standardebooks.org."""

    path = urlsplit(url).path.partition("/ebooks/")[2].partition("/downloads/")[0]
    name = "_".join(part for part in path.split("/") if part)[:MAX_NAME]
    return f"https://{HOST}/standardebooks/{name}/zip/HEAD"


def _one_heading(group: re.Match) -> str:
    lines = _LINE.findall(group.group(1))
    if len(lines) < 2 or not lines[0][0].startswith("h"):
        return group.group(0)
    tag, attributes, _ = lines[0]
    return f"<{tag}{attributes}>{': '.join(text.strip() for _, _, text in lines)}</{tag}>"


def pack(archive: Path, book: Path) -> None:
    """Write the EPUB a repository's archive holds; ``ValueError`` where it holds none."""

    with zipfile.ZipFile(archive) as source, zipfile.ZipFile(book, "w") as target:
        target.writestr("mimetype", "application/epub+zip", zipfile.ZIP_STORED)
        pages = 0
        for entry in source.infolist():
            name = entry.filename.partition("/")[2]
            if entry.is_dir() or not name.startswith(("src/META-INF/", "src/epub/")):
                continue
            if entry.file_size > MAX_PAGE_BYTES:
                raise ValueError(f"{name} is too large for a page of a book.")
            content = source.read(entry)
            if name.endswith((".xhtml", ".opf")):
                text = _WORD_JOINER.sub("", content.decode("utf-8"))
                text = _ITEM.sub("", text) if name.endswith(".opf") else text
                content = _HEADING.sub(_one_heading, text).encode("utf-8")
                pages += name.startswith("src/epub/text/")
            target.writestr(name.removeprefix("src/"), content, zipfile.ZIP_DEFLATED)
    if not pages:
        raise ValueError("The repository holds no pages of a book.")
