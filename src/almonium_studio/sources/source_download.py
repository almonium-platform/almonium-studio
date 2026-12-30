"""Fetching a public-domain book from an approved free library.

The product API names a text it wants in the catalogue by its download link on
Project Gutenberg or on Wikisource's official EPUB exporter. Only those hosts
are fetched, over HTTPS, and a redirect is followed only while it stays on
them: the processor is never a proxy for an arbitrary URL. Gutenberg links
must name an EPUB, and an exporter link must ask for an EPUB of one page.

A fetch that fails for a reason that may pass (a timeout, a refused connection,
a 5xx or 429 answer) raises ``DownloadUnavailable`` and the worker tries again;
anything else (a 4xx, a file over the size cap, something that is not an EPUB,
a redirect off the list) raises ``DownloadRefused`` and the edition fails with
that sentence.

A Standard Ebooks book is named by its address on their site and fetched from their GitHub
(``standard_ebooks``).

An ELTeC novel (the European Literary Text Collection, github.com/COST-ELTeC) is not an EPUB
but one TEI file, fetched as it lies in its collection's repository and read by the TEI import.
"""

from __future__ import annotations

import re
import tempfile
import time
import zipfile
import zlib
from dataclasses import dataclass
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from almonium_studio.catalog.models import SourceDownload
from almonium_studio.jobs.retry import Unavailable
from almonium_studio.sources import ilibrary, standard_ebooks

USER_AGENT = "AlmoniumBookProcessor/1.0 (tech@almonium.com)"
MAX_BYTES = 60 * 1024 * 1024
# Gutenberg's audiobook records (LibriVox readings) ship a 10 KB EPUB holding the track
# list; Der Schimmelreiter's and Pinocchio's came through the ingest and were adapted and
# translated as books. The shortest text EPUB in the library is many times this.
MIN_BYTES = 24 * 1024
# One page of a copy that its library keeps on several: a story of a collection, which may be
# a page long. It is only ever compared with a book we hold.
PIECE_MIN_BYTES = 2 * 1024
# The exporter builds the EPUB before it sends a byte; a long book takes a
# minute or more, so the first byte may be slow. Every later read is held to
# the same limit, and the whole transfer to the deadline.
READ_TIMEOUT_SECONDS = 300
DEADLINE_SECONDS = 15 * 60
# A reader waiting for the book: a library that has not begun to answer by now is taken
# as down, and the whole file must be here within the minute. Gutenberg's largest
# illustrated EPUBs arrive in seconds; the exporter's long books do not make this.
LIVE_READ_TIMEOUT_SECONDS = 20
LIVE_DEADLINE_SECONDS = 60
# Wikisource's exporter builds the EPUB before it sends a byte, so it alone is waited for
# longer while a reader watches; it is offered live only when no library has the file ready.
LIVE_EXPORT_READ_TIMEOUT_SECONDS = 90
LIVE_EXPORT_DEADLINE_SECONDS = 150
MAX_REDIRECTS = 5
CHUNK = 64 * 1024
GZIP_MAGIC = b"\x1f\x8b"
EPUB_MAGIC = b"PK\x03\x04"
# How much of a file's beginning must show the TEI's root element: an ELTeC file opens with
# an XML declaration and two or three processing instructions, a few hundred bytes.
TEI_HEAD_BYTES = 4096

GUTENBERG_HOSTS = frozenset({"www.gutenberg.org", "gutenberg.org"})
WIKISOURCE_EXPORT_HOSTS = frozenset({"ws-export.wmcloud.org"})
STANDARD_EBOOKS_HOSTS = frozenset({"standardebooks.org"})
WOLNE_LEKTURY_HOSTS = frozenset({"wolnelektury.pl"})
# The collections are GitHub repositories; a file is fetched as it lies there, and its page
# is the same file on github.com.
ELTEC_HOSTS = frozenset({"raw.githubusercontent.com"})
ELTEC_PAGE_HOST = "github.com"
# UkrLib (ukrlib.com.ua) makes an EPUB of a text when asked: /books/getfile.php?tid=<the
# site's number>&type=2. The file has no pictures and no fonts, so a story is far smaller than
# any other library's book: Камінний хрест, 3,000 words, is 15 KB.
UKRLIB_HOSTS = frozenset({"www.ukrlib.com.ua"})
UKRLIB_EPUB_PATH = "/books/getfile.php"
UKRLIB_EPUB_TYPE = "2"
UKRLIB_MIN_BYTES = 4 * 1024
# ilibrary.ru has a book as a contents page and a page for each chapter (sources/ilibrary.py).
ILIBRARY_HOSTS = frozenset({ilibrary.HOST})
HOSTS = {
    SourceDownload.Kind.GUTENBERG: GUTENBERG_HOSTS,
    SourceDownload.Kind.WIKISOURCE: WIKISOURCE_EXPORT_HOSTS,
    SourceDownload.Kind.STANDARD_EBOOKS: STANDARD_EBOOKS_HOSTS,
    SourceDownload.Kind.WOLNE_LEKTURY: WOLNE_LEKTURY_HOSTS,
    SourceDownload.Kind.ELTEC: ELTEC_HOSTS,
    SourceDownload.Kind.UKRLIB: UKRLIB_HOSTS,
    SourceDownload.Kind.ILIBRARY: ILIBRARY_HOSTS,
}
# Where an EPUB may be fetched from, redirects included. ELTeC's host is not among them: it
# serves any GitHub repository, and is followed only for an ELTeC file. Nor is UkrLib's,
# which is followed only for an UkrLib text.
ALLOWED_HOSTS = (
    GUTENBERG_HOSTS | WIKISOURCE_EXPORT_HOSTS | STANDARD_EBOOKS_HOSTS | WOLNE_LEKTURY_HOSTS
)
# raw.githubusercontent.com/COST-ELTeC/ELTeC-<collection>/master/level1/<file>.xml: the plain
# text with its chapters. Level 2 marks every word and is not a text to read.
ELTEC_TEI_PATH = re.compile(r"^/COST-ELTeC/ELTeC-[a-z]{3}/master/level1/[A-Za-z0-9_-]+\.xml$")
ELTEC_PAGE_PATH = re.compile(r"^/COST-ELTeC/ELTeC-[a-z]{3}/blob/master/level1/[A-Za-z0-9_-]+\.xml$")
# wolnelektury.pl/media/book/epub/<slug>.epub, as the open API's "epub" field names it
WOLNE_LEKTURY_EPUB_PATH = re.compile(r"^/media/book/epub/[a-z0-9-]+\.epub$")
# standardebooks.org/ebooks/<author>/<title>/downloads/<author>_<title>.epub; without
# ?source=download the site answers a page that says the download has started
STANDARD_EBOOKS_EPUB_PATH = re.compile(
    r"^/ebooks/[a-z0-9-]+/[a-z0-9-]+(?:/[a-z0-9-]+)*/downloads/[a-z0-9_.-]+\.epub$"
)

GUTENBERG_EPUB_PATHS = (
    re.compile(r"^/ebooks/\d+\.epub3?\.(?:images|noimages)$"),
    re.compile(r"^/cache/epub/(\d+)/pg\1(?:-images)?(?:-3)?\.epub$"),
)
EXPORT_FORMATS = re.compile(r"^epub(?:-[23])?$")


class DownloadRefused(ValueError):
    """The link or what it served cannot become a book; trying again will not help."""


class DownloadUnavailable(Unavailable):
    """The library did not answer usefully this time; a later try may succeed."""


class DownloadStalled(DownloadUnavailable):
    """The connection was not made, or stopped carrying the file part of the way."""


@dataclass(frozen=True)
class Downloaded:
    path: Path
    final_url: str
    size: int


def check_download_url(url: str, source_kind: str) -> None:
    """Refuse a download link that is not an EPUB on the named library's hosts."""

    parts = urlsplit(url)
    if parts.scheme != "https":
        raise DownloadRefused("The download link must use https.")
    host = (parts.hostname or "").lower()
    try:
        port = parts.port
    except ValueError as error:
        raise DownloadRefused("The download link has an invalid port.") from error
    if parts.username or parts.password or port not in (None, 443):
        raise DownloadRefused("The download link must not carry credentials or a port.")
    if host not in HOSTS.get(source_kind, frozenset()):
        allowed = ", ".join(sorted(HOSTS.get(source_kind, ALLOWED_HOSTS)))
        raise DownloadRefused(f"A {source_kind} text is downloaded only from {allowed}.")
    if source_kind == SourceDownload.Kind.GUTENBERG:
        if not any(pattern.match(parts.path) for pattern in GUTENBERG_EPUB_PATHS):
            raise DownloadRefused(
                "A Gutenberg link must name an EPUB: /ebooks/<id>.epub3.images, "
                "/ebooks/<id>.epub.noimages or /cache/epub/<id>/pg<id>-images-3.epub."
            )
        return
    query = parse_qs(parts.query)
    if source_kind == SourceDownload.Kind.ELTEC:
        if not ELTEC_TEI_PATH.match(parts.path) or parts.query:
            raise DownloadRefused(
                "An ELTeC link is /COST-ELTeC/ELTeC-<collection>/master/level1/<file>.xml."
            )
        return
    if source_kind == SourceDownload.Kind.ILIBRARY:
        if not ilibrary.work(parts.path) or parts.query:
            raise DownloadRefused(
                "An ilibrary.ru link is /text/<number>/index.html, or "
                "/text/<number>/p.<page>/index.html for one part of a collection."
            )
        return
    if source_kind == SourceDownload.Kind.UKRLIB:
        number = query.get("tid") or [""]
        if (
            parts.path != UKRLIB_EPUB_PATH
            or set(query) != {"tid", "type"}
            or len(number) != 1
            or not re.fullmatch(r"\d{1,7}", number[0])
            or query.get("type") != [UKRLIB_EPUB_TYPE]
        ):
            raise DownloadRefused("An UkrLib link is /books/getfile.php?tid=<number>&type=2.")
        return
    if source_kind == SourceDownload.Kind.WOLNE_LEKTURY:
        if not WOLNE_LEKTURY_EPUB_PATH.match(parts.path):
            raise DownloadRefused("A Wolne Lektury link is /media/book/epub/<slug>.epub.")
        return
    if source_kind == SourceDownload.Kind.STANDARD_EBOOKS:
        if not STANDARD_EBOOKS_EPUB_PATH.match(parts.path) or query.get("source") != ["download"]:
            raise DownloadRefused(
                "A Standard Ebooks link is /ebooks/<author>/<title>/downloads/<file>.epub"
                "?source=download."
            )
        return
    if parts.path not in ("", "/"):
        raise DownloadRefused("A Wikisource export link is the exporter's root with a query.")
    if not query.get("lang") or not query.get("page"):
        raise DownloadRefused("A Wikisource export link names the wiki's lang and the page.")
    if not EXPORT_FORMATS.match((query.get("format") or [""])[0]):
        raise DownloadRefused("A Wikisource export link must ask for format=epub-3.")


def check_page_url(url: str, source_kind: str) -> None:
    """The human page is provenance only, but it must be the named library's."""

    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if parts.scheme != "https":
        raise DownloadRefused("The source page link must use https.")
    if source_kind == SourceDownload.Kind.WIKISOURCE:
        ok = host == "wikisource.org" or host.endswith(".wikisource.org")
    elif source_kind == SourceDownload.Kind.ELTEC:
        ok = host == ELTEC_PAGE_HOST and bool(ELTEC_PAGE_PATH.match(parts.path))
    else:
        # a library's page is on the hosts its file is fetched from
        ok = host in HOSTS.get(source_kind, frozenset())
    if not ok:
        raise DownloadRefused(f"The source page is not a {source_kind} page.")


class _NoRedirect(HTTPRedirectHandler):
    """Hand every redirect back, so each hop is checked against the list first."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_open = build_opener(_NoRedirect).open


def gutenberg_alternates(url: str) -> list[str]:
    """The other EPUB builds Gutenberg may have of the same book, best first.

    Not every book has every build: of a hundred popular books on 2026-10-24 one text had
    no ``.epub3.images`` at all. The plain ``.epub.noimages`` is the one most books have.
    """

    parts = urlsplit(url)
    match = re.match(r"^/ebooks/(\d+)\.(epub3\.images|epub\.images|epub\.noimages)$", parts.path)
    if not match:
        return []
    builds = ["epub3.images", "epub.images", "epub.noimages"]
    later = builds[builds.index(match.group(2)) + 1 :]
    return [parts._replace(path=f"/ebooks/{match.group(1)}.{build}").geturl() for build in later]


def download(
    url: str, source_kind: str, *, urlopen=None, live: bool = False, piece: bool = False
) -> Downloaded:
    """Fetch the book behind ``url`` into a temporary file the caller removes.

    The file is an EPUB, or for ELTeC a TEI file, and is named by what it is (``.epub``,
    ``.xml``), which is how the import knows how to read it. A Gutenberg address that answers
    404 is tried in its other builds before it is given up. ``live`` is a reader waiting: the
    library gets seconds to answer, not minutes. ``piece`` is one page of a copy kept on
    several, which may be far smaller than a book.
    """

    from almonium_studio.jobs import circuits

    try:
        with circuits.call(f"library.{source_kind}"):
            return _fetch_book(url, source_kind, urlopen=urlopen, live=live, piece=piece)
    except circuits.CircuitOpen as error:
        raise DownloadUnavailable(str(error)) from error


def _fetch_book(url, source_kind, *, urlopen, live, piece=False):
    if not live:
        patience = (READ_TIMEOUT_SECONDS, DEADLINE_SECONDS)
    elif source_kind == SourceDownload.Kind.WIKISOURCE:
        patience = (LIVE_EXPORT_READ_TIMEOUT_SECONDS, LIVE_EXPORT_DEADLINE_SECONDS)
    else:
        patience = (LIVE_READ_TIMEOUT_SECONDS, LIVE_DEADLINE_SECONDS)
    if source_kind == SourceDownload.Kind.STANDARD_EBOOKS:
        return _standard_ebook(url, urlopen=urlopen, patience=patience)
    if source_kind == SourceDownload.Kind.ELTEC:
        check_download_url(url, source_kind)
        return _follow(url, ELTEC_HOSTS, MAX_BYTES, urlopen=urlopen, patience=patience, tei=True)
    if source_kind == SourceDownload.Kind.ILIBRARY:
        if live:
            # as many requests as the book has pages: waited for like Wikisource's export
            patience = (LIVE_EXPORT_READ_TIMEOUT_SECONDS, LIVE_EXPORT_DEADLINE_SECONDS)
        return _ilibrary_book(url, urlopen=urlopen, patience=patience, pause=not live)
    if source_kind == SourceDownload.Kind.UKRLIB:
        check_download_url(url, source_kind)
        return _follow(
            url,
            UKRLIB_HOSTS,
            MAX_BYTES,
            urlopen=urlopen,
            patience=patience,
            smallest=UKRLIB_MIN_BYTES,
        )
    smallest = PIECE_MIN_BYTES if piece else MIN_BYTES
    try:
        return _download(url, source_kind, urlopen=urlopen, patience=patience, smallest=smallest)
    except DownloadRefused as refused:
        if not _another_build_may_do(refused) or source_kind != SourceDownload.Kind.GUTENBERG:
            raise
        for alternate in gutenberg_alternates(url):
            try:
                return _download(alternate, source_kind, urlopen=urlopen, patience=patience)
            except DownloadRefused as also_refused:
                if not _another_build_may_do(also_refused):
                    raise
        raise refused


def _standard_ebook(url: str, *, urlopen, patience: tuple[int, int]) -> Downloaded:
    """The book from its repository, packed as the EPUB the import reads."""

    check_download_url(url, SourceDownload.Kind.STANDARD_EBOOKS)
    archive = _follow(
        standard_ebooks.archive_url(url),
        frozenset({standard_ebooks.HOST}),
        standard_ebooks.MAX_BYTES,
        urlopen=urlopen,
        patience=patience,
    )
    with tempfile.NamedTemporaryFile(suffix=".epub", delete=False) as temporary:
        path = Path(temporary.name)
    try:
        standard_ebooks.pack(archive.path, path)
    except (ValueError, zipfile.BadZipFile) as error:
        path.unlink(missing_ok=True)
        raise DownloadRefused(f"The Standard Ebooks repository is not a book: {error}") from error
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    finally:
        archive.path.unlink(missing_ok=True)
    return Downloaded(path=path, final_url=archive.final_url, size=path.stat().st_size)


_pause = time.sleep


def _ilibrary_book(url: str, *, urlopen, patience: tuple[int, int], pause: bool) -> Downloaded:
    """The work's pages, fetched one by one and packed as the EPUB the import reads."""

    check_download_url(url, SourceDownload.Kind.ILIBRARY)
    read_timeout, deadline = patience
    started = time.monotonic()

    def fetch(address: str) -> bytes:
        # asked from the servers, about every second connection to the site stalls on a page
        # over 16 KB; one that carries the page does so in a third of a second, so a stalled
        # one is given up quickly and the page asked for again on a new connection
        for attempt in range(1, ilibrary.PAGE_TRIES + 1):
            left = deadline - (time.monotonic() - started)
            if left <= 0:
                raise DownloadUnavailable(f"{ilibrary.HOST} took over {_span(deadline)}.")
            try:
                page = _follow(
                    address,
                    ILIBRARY_HOSTS,
                    ilibrary.MAX_PAGE_BYTES,
                    urlopen=urlopen,
                    patience=(
                        min(read_timeout, ilibrary.PAGE_READ_TIMEOUT_SECONDS),
                        max(1, int(left)),
                    ),
                    page=True,
                    smallest=ilibrary.MIN_PAGE_BYTES,
                )
            except DownloadStalled:
                if attempt == ilibrary.PAGE_TRIES:
                    raise
                continue
            try:
                return page.path.read_bytes()
            finally:
                page.path.unlink(missing_ok=True)
        raise AssertionError("unreachable")

    number, part = ilibrary.work(urlsplit(url).path)
    index = fetch(f"https://{ilibrary.HOST}{ilibrary.index_path(number)}")
    count = ilibrary.page_count(index, number)
    if not count:
        raise DownloadRefused("The ilibrary.ru contents page lists no page of text.")
    if count > ilibrary.MAX_PAGES:
        raise DownloadRefused(
            f"The ilibrary.ru contents page lists {count} pages; one book has at most "
            f"{ilibrary.MAX_PAGES}."
        )
    try:
        first, last, name = ilibrary.span(index, number, part)
    except ValueError as error:
        raise DownloadRefused(f"The ilibrary.ru pages are not a book: {error}") from error
    pages = []
    for page in range(first, last + 1):
        if pause and page > first:
            _pause(ilibrary.PAGE_PAUSE_SECONDS)
        pages.append(fetch(f"https://{ilibrary.HOST}{ilibrary.page_path(number, page)}"))
    with tempfile.NamedTemporaryFile(suffix=".epub", delete=False) as temporary:
        path = Path(temporary.name)
    try:
        ilibrary.pack(index, pages, path, name)
    except ValueError as error:
        path.unlink(missing_ok=True)
        raise DownloadRefused(f"The ilibrary.ru pages are not a book: {error}") from error
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return Downloaded(path=path, final_url=url, size=path.stat().st_size)


def _another_build_may_do(refused: DownloadRefused) -> bool:
    """A missing build, or one too large for its pictures: the plain build may still do."""

    return "HTTP 404" in str(refused) or "MB" in str(refused)


def _download(
    url: str,
    source_kind: str,
    *,
    urlopen=None,
    patience: tuple[int, int] = (READ_TIMEOUT_SECONDS, DEADLINE_SECONDS),
    smallest: int = MIN_BYTES,
) -> Downloaded:
    check_download_url(url, source_kind)
    return _follow(
        url, ALLOWED_HOSTS, MAX_BYTES, urlopen=urlopen, patience=patience, smallest=smallest
    )


def _follow(
    url: str,
    hosts: frozenset[str],
    limit: int,
    *,
    urlopen,
    patience: tuple[int, int],
    tei: bool = False,
    page: bool = False,
    smallest: int = MIN_BYTES,
) -> Downloaded:
    """Fetch the file at ``url``, following redirects only among ``hosts``.

    A file under ``smallest`` bytes is not a book. ``page`` is a page of HTML, one of the
    many a book is packed from.
    """

    urlopen = urlopen or _open
    read_timeout, deadline = patience
    started = time.monotonic()
    current = url
    for _hop in range(MAX_REDIRECTS + 1):
        headers = {"User-Agent": USER_AGENT, "Accept": "*/*"}
        if page:
            # ilibrary.ru stalls a page it sends as it is after the first 16 KB when asked
            # from the servers (measured 26 December 2026); packed, the page comes at once
            headers["Accept-Encoding"] = "gzip"
        request = Request(current, headers=headers)
        try:
            response = urlopen(request, timeout=read_timeout)
        except HTTPError as error:
            if error.code in (301, 302, 303, 307, 308):
                location = error.headers.get("Location", "")
                error.close()
                if not location:
                    raise DownloadRefused(f"{_host(current)} redirected nowhere.") from error
                following = urljoin(current, location)
                if (urlsplit(following).hostname or "").lower() not in hosts or (
                    urlsplit(following).scheme != "https"
                ):
                    raise DownloadRefused(
                        f"{_host(current)} redirected off the approved hosts, to "
                        f"{_host(following) or following}."
                    ) from error
                current = following
                continue
            error.close()
            if error.code == 429 or error.code >= 500:
                raise DownloadUnavailable(
                    f"{_host(current)} answered HTTP {error.code}."
                ) from error
            raise DownloadRefused(
                f"{_host(current)} answered HTTP {error.code}"
                + (": the page may not exist." if error.code == 404 else ".")
            ) from error
        except (URLError, HTTPException, OSError) as error:
            reason = getattr(error, "reason", error)
            raise DownloadStalled(f"{_host(current)} could not be reached: {reason}") from error
        with response:
            return _store(
                response,
                current,
                started,
                deadline,
                limit,
                tei=tei,
                page=page,
                smallest=smallest,
            )
    raise DownloadRefused(f"{_host(url)} redirected more than {MAX_REDIRECTS} times.")


def _store(
    response,
    url: str,
    started: float,
    deadline: int = DEADLINE_SECONDS,
    limit: int = MAX_BYTES,
    *,
    tei: bool = False,
    page: bool = False,
    smallest: int = MIN_BYTES,
) -> Downloaded:
    declared = response.headers.get("Content-Length")
    if declared and declared.isdigit() and int(declared) > limit:
        raise DownloadRefused(
            f"The file is {int(declared) // (1024 * 1024)} MB; the limit is "
            f"{limit // (1024 * 1024)} MB."
        )
    size = 0
    suffix = ".xml" if tei else ".html" if page else ".epub"
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as temporary:
        path = Path(temporary.name)
        try:
            while True:
                if time.monotonic() - started > deadline:
                    raise DownloadUnavailable(f"{_host(url)} took over {_span(deadline)}.")
                try:
                    chunk = response.read(CHUNK)
                except (HTTPException, OSError) as error:
                    raise DownloadStalled(
                        f"{_host(url)} stopped sending the file: {error}"
                    ) from error
                if not chunk:
                    break
                size += len(chunk)
                if size > limit:
                    raise DownloadRefused(
                        f"The file is over the {limit // (1024 * 1024)} MB limit."
                    )
                temporary.write(chunk)
        except BaseException:
            temporary.close()
            path.unlink(missing_ok=True)
            raise
    if page:
        size = _unpacked(path, limit, url)
    with path.open("rb") as stored:
        head = stored.read(TEI_HEAD_BYTES if tei or page else len(EPUB_MAGIC))
    if tei:
        right = b"<TEI" in head
    elif page:
        right = b"<html" in head.lower()
    else:
        right = head == EPUB_MAGIC
    if not right:
        path.unlink(missing_ok=True)
        content_type = response.headers.get("Content-Type", "unknown type")
        wanted = "a TEI file" if tei else "a page of text" if page else "an EPUB"
        raise DownloadRefused(f"{_host(url)} sent {content_type}, not {wanted}.")
    if size < smallest:
        path.unlink(missing_ok=True)
        if page:
            raise DownloadRefused(
                f"{_host(url)} sent a page of {size} bytes, too small to be text."
            )
        raise DownloadRefused(
            f"The file is {size // 1024} KB, too small to be a book"
            + (
                "."
                if tei
                else "; a Gutenberg record this size is an audiobook's track list, not the text."
            )
        )
    return Downloaded(path=path, final_url=url, size=size)


def _unpacked(path: Path, limit: int, url: str) -> int:
    """Unpack a page that came gzipped, in place; its size as text."""

    packed = path.read_bytes()
    if not packed.startswith(GZIP_MAGIC):
        return len(packed)
    unpacker = zlib.decompressobj(16 + zlib.MAX_WBITS)
    try:
        text = unpacker.decompress(packed, limit + 1)
    except zlib.error as error:
        path.unlink(missing_ok=True)
        raise DownloadUnavailable(f"{_host(url)} sent a page that does not unpack.") from error
    if len(text) > limit:
        path.unlink(missing_ok=True)
        raise DownloadRefused(f"The file is over the {limit // (1024 * 1024)} MB limit.")
    path.write_bytes(text)
    return len(text)


def _span(seconds: int) -> str:
    return f"{seconds // 60} minutes" if seconds > 90 else f"{seconds} seconds"


def _host(url: str) -> str:
    return urlsplit(url).hostname or url
