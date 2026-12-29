"""Ask of books checked before 29 December 2026 which one chapter a reader is given first.

./manage.py only_chapter                      the books that were not asked, nothing is paid
./manage.py only_chapter <originals> --apply  these are asked
./manage.py only_chapter --all --apply        every one of them; run again, it goes on
./manage.py only_chapter <originals> --again --apply   asked anew, over the answer they have
"""

from concurrent.futures import ThreadPoolExecutor

from django.core.management.base import BaseCommand, CommandError
from django.db import connection

from almonium_studio.catalog.models import Edition
from almonium_studio.levels import samples
from almonium_studio.sources import only_chapter

AT_ONCE = 4


class Command(BaseCommand):
    help = "Ask which one chapter of a book a reader is given who gets only one."

    def add_arguments(self, parser):
        parser.add_argument("slugs", nargs="*", help="Originals; every one with --all.")
        parser.add_argument("--all", action="store_true")
        parser.add_argument("--apply", action="store_true", help="Ask; otherwise only listed.")

        parser.add_argument(
            "--again", action="store_true", help="Ask the books named also where they have one."
        )

    def handle(self, *args, slugs, all, apply, again, **options):
        originals = Edition.objects.filter(
            edition_type=Edition.EditionType.ORIGINAL, withdrawal_requested_at=None
        ).select_related("work")
        if slugs:
            originals = originals.filter(slug__in=slugs)
        elif apply and not all:
            raise CommandError("Name the originals, or say --all.")
        if again and not slugs:
            raise CommandError("Name the originals to ask again.")
        books = only_chapter.missing(originals.order_by("slug"), again=again)
        self.stdout.write(f"{len(books)} books to ask about.")
        if not apply:
            for book in books:
                self.stdout.write(f"  {book.slug}")
            return
        with ThreadPoolExecutor(AT_ONCE) as pool:
            for line in pool.map(self._ask, books):
                self.stdout.write(line)
                self.stdout.flush()

    def _ask(self, book) -> str:
        try:
            answer = only_chapter.ask(book)
            if answer is None:
                return f"{book.slug}: the plan cannot be asked now; run this again later"
            if not answer["collection"]:
                return f"{book.slug}: first chapter"
            opening = samples.opening(book)
            title = opening[0][0].title or "(no title)"
            chapters = f" ({len(opening)} chapters)" if len(opening) > 1 else ""
            return f"{book.slug}: COLLECTION, opens with {title!r}{chapters}: {answer['why']}"
        except Exception as error:  # one book's failure is that book's
            return f"{book.slug}: FAILED {error}"
        finally:
            connection.close()
