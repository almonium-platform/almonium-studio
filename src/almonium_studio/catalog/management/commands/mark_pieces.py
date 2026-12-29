"""Mark the pieces of a chapter that were stored as chapters of their own.

./manage.py mark_pieces                               every original with nameless chapters
./manage.py mark_pieces der-untertan-de-original      this one
./manage.py mark_pieces shinel-ru-original --chapters 1-6    these, whatever the file says
"""

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError

from almonium_studio.catalog.models import Edition
from almonium_studio.sources import unmarked_pieces


def _numbers(value):
    first, _, last = value.partition("-")
    return range(int(first), int(last or first) + 1)


class Command(BaseCommand):
    help = (
        "Read stored originals again and mark the nameless chapters that are only further "
        "pieces of the chapter before. Calls no model and changes no text. Reports what it "
        "found; --apply marks them and tells Almonium the book's chapters again."
    )

    def add_arguments(self, parser):
        parser.add_argument("slugs", nargs="*", help="Originals; all of them if none is named.")
        parser.add_argument(
            "--chapters",
            nargs="+",
            type=_numbers,
            default=[],
            help="Chapter numbers or ranges of the one book named, where its file cannot tell "
            "(a site that prints a story on several pages).",
        )
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, slugs, chapters, apply, **options):
        if chapters and len(slugs) != 1:
            raise CommandError("--chapters is said of one book.")
        originals = Edition.objects.filter(
            edition_type=Edition.EditionType.ORIGINAL,
            source_edition=None,
            withdrawal_requested_at=None,
        ).select_related("work")
        if slugs:
            originals = originals.filter(slug__in=slugs)
            if missing := set(slugs) - set(originals.values_list("slug", flat=True)):
                raise CommandError(f"No original {', '.join(sorted(missing))}.")
        told: list[str] = []
        for book in originals.order_by("slug"):
            if not chapters and not (unmarked_pieces.candidates(book) and book.source_file):
                continue
            try:
                found = (
                    sorted({number for part in chapters for number in part})
                    if chapters
                    else unmarked_pieces.unmarked(book)
                )
                if not found:
                    continue
                if apply:
                    unmarked_pieces.mark(book, found)
            except Exception as error:  # one unreadable file must not stop the round
                self.stdout.write(self.style.ERROR(f"{book.slug}: {error}"))
                continue
            count = book.chapters.count()
            self.stdout.write(
                f"{book.slug}: {len(found)} of {count} go on with the chapter before: "
                + ", ".join(map(str, found))
            )
            told += [book.slug, *book.derived_editions.values_list("slug", flat=True)]
        if not apply:
            self.stdout.write("Nothing was changed; add --apply.")
        elif told:
            call_command("announce_library", only=",".join(told), main=True, stdout=self.stdout)
