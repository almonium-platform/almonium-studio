from collections import defaultdict

from django.core.management.base import BaseCommand

from almonium_studio.catalog.spelling import NAMES
from almonium_studio.catalog.spelling_mend import mend, mixed, original_of


class Command(BaseCommand):
    help = (
        "Hold the levels and translations that spell both the British and the American way to "
        "one spelling, where they stand. No model is asked and nothing is paid for again; a "
        "book that would lose a status, a level or a chapter description is left as it was. "
        "Without --apply it is a preview."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--only",
            default="",
            help="Comma-separated edition slugs; all that are mixed otherwise.",
        )
        parser.add_argument("--apply", action="store_true", help="Change the text.")

    def handle(self, *args, only, apply, **options):
        slugs = [slug.strip() for slug in only.split(",") if slug.strip()]
        books = defaultdict(list)
        for edition in mixed(slugs or None):
            books[original_of(edition).slug].append(edition)
        done = refused = 0
        for original, editions in sorted(books.items()):
            try:
                mends, counts = mend(editions, apply=apply)
            except ValueError as error:
                refused += 1
                self.stdout.write(f"{original}: left as it was: {error}")
                continue
            for one in mends:
                self.stdout.write(
                    f"{one.edition.slug}: to {NAMES[one.spelling]}, "
                    f"{one.words} words in {len(one.edits)} paragraphs"
                )
            if not mends:
                self.stdout.write(f"{original}: nothing of ours to respell")
                continue
            done += len(mends)
            carried = ", ".join(
                f"{count} {name}"
                for name, count in sorted(counts.items())
                if count and name not in ("editions", "paragraphs edited")
            )
            self.stdout.write(f"  {original}: {carried or 'nothing else was filed under the text'}")
        verb = "respelled" if apply else "would be respelled"
        self.stdout.write(f"{done} editions {verb}, {refused} books left as they were")
