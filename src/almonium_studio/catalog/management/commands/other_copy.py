import re
import sys
from urllib.parse import parse_qs, quote, unquote, urlsplit

from django.core.management.base import BaseCommand, CommandError

from almonium_studio.catalog.models import Edition, OtherCopy, SourceDownload
from almonium_studio.sources.source_download import (
    DownloadRefused,
    check_download_url,
    check_page_url,
)

Kind = SourceDownload.Kind
MIN_WORDS = 300


def copy_of(page: str) -> tuple[str, str]:
    """The library a page is of, and where its text is fetched from."""

    parts = urlsplit(page)
    host, path = (parts.hostname or "").lower(), parts.path
    wikisource = host == "wikisource.org" or host.endswith(".wikisource.org")
    if wikisource and path.startswith("/wiki/"):
        title = quote(unquote(path[len("/wiki/") :]), safe="")
        # wikisource.org itself is the Wikisource of no one language: the export calls it mul
        language = host.split(".")[0] if host.count(".") == 2 else "mul"
        return (
            Kind.WIKISOURCE,
            f"https://ws-export.wmcloud.org/?lang={language}&page={title}&format=epub-3",
        )
    if host in ("www.gutenberg.org", "gutenberg.org") and (
        found := re.fullmatch(r"/ebooks/(\d+)", path)
    ):
        return Kind.GUTENBERG, f"https://www.gutenberg.org/ebooks/{found[1]}.epub3.images"
    if host == "github.com" and "/blob/" in path:
        return Kind.ELTEC, f"https://raw.githubusercontent.com{path.replace('/blob/', '/', 1)}"
    if host == "ilibrary.ru":
        return Kind.ILIBRARY, page
    if host == "www.ukrlib.com.ua" and (number := parse_qs(parts.query).get("tid")):
        return Kind.UKRLIB, f"https://www.ukrlib.com.ua/books/getfile.php?tid={number[0]}&type=2"
    if host == "standardebooks.org" and (
        found := re.fullmatch(r"/ebooks/([a-z0-9-]+)/([a-z0-9-]+(?:/[a-z0-9-]+)*)/?", path)
    ):
        name = f"{found[1]}_{found[2].replace('/', '_')}"
        return (
            Kind.STANDARD_EBOOKS,
            f"https://standardebooks.org/ebooks/{found[1]}/{found[2]}/downloads/{name}.epub"
            "?source=download",
        )
    raise CommandError(
        f"{page} is not a page of a library the Studio reads: Wikisource (/wiki/<page>), "
        "Gutenberg (/ebooks/<id>), Standard Ebooks (/ebooks/<author>/<title>), ELTeC "
        "(github.com/COST-ELTeC/…/blob/master/level1/<file>.xml), ilibrary.ru, UkrLib "
        "(printit.php?tid=<n>)."
    )


class Command(BaseCommand):
    help = (
        "Another copy of a book's original, found by a search, for the comparison with other "
        "copies (cross_check). Give the original's slug and the copy's page; several pages, "
        "where the library keeps the book in parts, are read one after another as one copy. "
        "A copy of any other site is given as its words: --text <file> (or - for what is piped "
        "in), plain text, with the page it came from. Without a page the book's copies are "
        "listed. --remove takes one away. Then compare: cross_check <original> --queue --again."
    )

    def add_arguments(self, parser):
        parser.add_argument("slug", help="The original's slug.")
        parser.add_argument("pages", nargs="*", help="The copy's page(s) in its library.")
        parser.add_argument("--note", default="", help="Which edition it follows, what is odd.")
        parser.add_argument("--text", help="A file with the copy's words, or - for stdin.")
        parser.add_argument("--remove", action="store_true")

    def handle(self, *args, slug, pages, note, remove, **options):
        original = Edition.objects.select_related("work").filter(slug=slug).first()
        if original is None or original.source_edition_id:
            raise CommandError(f"{slug} is not an original.")
        copies = original.work.other_copies
        if not pages:
            for copy in copies.all():
                parts = f" (+{len(copy.further)} more pages)" if copy.further else ""
                self.stdout.write(f"{copy.kind}  {copy.page_url}{parts}  {copy.note}")
            return
        page = pages[0]
        if remove:
            gone, _ = copies.filter(page_url=page).delete()
            self.stdout.write(f"{slug}: {gone} copy removed")
            return
        if options["text"]:
            self._keep_words(original, slug, pages, options["text"], note)
            return
        found = [copy_of(each) for each in pages]
        kind, download = found[0]
        if {each for each, _ in found} != {kind}:
            raise CommandError("The pages of one copy are of one library.")
        try:
            for each, (_, url) in zip(pages, found, strict=True):
                check_page_url(each, kind)
                check_download_url(url, kind)
        except DownloadRefused as error:
            raise CommandError(str(error)) from error
        _, made = OtherCopy.objects.update_or_create(
            work=original.work,
            page_url=page,
            defaults={
                "kind": kind,
                "download_url": download,
                "further": [url for _, url in found[1:]],
                "note": note,
            },
        )
        self.stdout.write(f"{slug}: {kind} copy {'kept' if made else 'already known'}")

    def _keep_words(self, original, slug, pages, source, note):
        if len(pages) != 1 or not pages[0].startswith(("https://", "http://")):
            raise CommandError("Name the one page the words came from.")
        with sys.stdin if source == "-" else open(source, encoding="utf-8") as file:
            text = file.read()
        if len(text.split()) < MIN_WORDS:
            raise CommandError(f"That is under {MIN_WORDS} words: not a book.")
        OtherCopy.objects.update_or_create(
            work=original.work,
            page_url=pages[0],
            defaults={
                "kind": OtherCopy.TEXT,
                "download_url": "",
                "further": [],
                "text": text,
                "note": note,
            },
        )
        self.stdout.write(f"{slug}: a copy of {len(text.split())} words kept")
