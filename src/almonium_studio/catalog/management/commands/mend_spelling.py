from collections import defaultdict

from django.core.management.base import BaseCommand, CommandError

from almonium_studio.catalog.models import Edition
from almonium_studio.catalog.spelling import NAMES
from almonium_studio.catalog.spelling_mend import mend, original_of, ours


class Command(BaseCommand):
    help = (
        "Hold the English levels and translations to one English, where they stand: a text "
        "that spells both ways goes to one spelling, and each is held to that side's "
        "everyday words (toward, towards). With --original, a printing from the other side "
        "of the ocean is put back into the spelling its author wrote, and its levels follow. "
        "No model is asked and nothing is paid for again; a book that would lose a status, a "
        "level or a chapter description is left as it was. Without --apply it is a preview."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--only",
            default="",
            help="Comma-separated slugs of levels and translations; all of them otherwise.",
        )
        parser.add_argument(
            "--original",
            default="",
            help=(
                "Comma-separated slugs of originals that carry the import warning of a "
                "printing from the other side; without --only, nothing else is touched."
            ),
        )
        parser.add_argument("--apply", action="store_true", help="Change the text.")

    def handle(self, *args, only, original, apply, **options):
        slugs = [slug.strip() for slug in only.split(",") if slug.strip()]
        printings = [slug.strip() for slug in original.split(",") if slug.strip()]
        books = defaultdict(list)
        for slug in printings:
            found = Edition.objects.filter(
                slug=slug, edition_type=Edition.EditionType.ORIGINAL
            ).first()
            if found is None:
                raise CommandError(f"{slug} is not an original.")
            books[slug].append(found)
        if slugs or not printings:
            for edition in ours(slugs or None):
                books[original_of(edition).slug].append(edition)
        done = refused = 0
        for book, editions in sorted(books.items()):
            try:
                mends, counts = mend(editions, apply=apply, printing=book in printings)
            except ValueError as error:
                refused += 1
                self.stdout.write(f"{book}: left as it was: {error}")
                continue
            if not mends:
                continue
            for one in mends:
                self.stdout.write(
                    f"{one.edition.slug}: to {NAMES[one.spelling]}, "
                    f"{one.words} words in {len(one.edits)} paragraphs"
                )
            done += len(mends)
            carried = ", ".join(
                f"{count} {name}"
                for name, count in sorted(counts.items())
                if count and name not in ("editions", "paragraphs edited")
            )
            self.stdout.write(f"  {book}: {carried or 'nothing else was filed under the text'}")
        verb = "respelled" if apply else "would be respelled"
        self.stdout.write(f"{done} editions {verb}, {refused} books left as they were")
