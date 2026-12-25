from collections import defaultdict

from django.core.management.base import BaseCommand, CommandError

from almonium_studio.catalog.models import Edition
from almonium_studio.processing import spelling
from almonium_studio.spellings.spelling import NAMES
from almonium_studio.spellings.spelling_mend import mend, original_of, ours


class Command(BaseCommand):
    help = (
        "Hold the English and German levels and translations to one spelling, where they "
        "stand: an English text that spells both ways goes to one spelling, and each is held "
        "to that side's everyday words (toward, towards). A level of an original that spells "
        "both ways goes to the English its author wrote. A German text goes to today's "
        "spelling (dass, not daß). With --original, a printing from the other side of the "
        "ocean is put back into the spelling its author wrote, or a German original in the "
        "spelling from before 1996 into today's, and its levels follow. "
        "With --undo, the editions named get back the words they had before they were mended. "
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
                "printing from the other side, or of a German text in the spelling from "
                "before 1996; without --only, nothing else is touched."
            ),
        )
        parser.add_argument(
            "--language",
            default="",
            choices=["", *sorted(spelling.LANGUAGES)],
            help="Only the levels and translations in this language; every one otherwise.",
        )
        parser.add_argument(
            "--undo",
            default="",
            help=(
                "Comma-separated slugs of editions to give back the words they had before "
                "their spelling was mended; nothing else is done in the same run. Name the "
                "original to take back a printing that was respelled, with its levels."
            ),
        )
        parser.add_argument("--apply", action="store_true", help="Change the text.")

    def handle(self, *args, only, original, undo, apply, language="", **options):
        slugs = [slug.strip() for slug in only.split(",") if slug.strip()]
        printings = [slug.strip() for slug in original.split(",") if slug.strip()]
        back = [slug.strip() for slug in undo.split(",") if slug.strip()]
        if back and (slugs or printings):
            raise CommandError("--undo runs alone: mend the editions again in a second run.")
        books = defaultdict(list)
        for slug in back:
            found = (
                Edition.objects.filter(slug=slug).select_related("work", "source_edition").first()
            )
            if found is None:
                raise CommandError(f"There is no edition {slug}.")
            books[original_of(found).slug].append(found)
        for slug in printings:
            found = Edition.objects.filter(
                slug=slug, edition_type=Edition.EditionType.ORIGINAL
            ).first()
            if found is None:
                raise CommandError(f"{slug} is not an original.")
            books[slug].append(found)
        if not back and (slugs or not printings):
            for edition in ours(slugs or None, language or None):
                books[original_of(edition).slug].append(edition)
        done = refused = 0
        for book, editions in sorted(books.items()):
            try:
                mends, counts = mend(
                    editions, apply=apply, printing=book in printings, undo=bool(back)
                )
            except ValueError as error:
                refused += 1
                self.stdout.write(f"{book}: left as it was: {error}")
                continue
            if not mends:
                continue
            for one in mends:
                where = "as it was" if back else f"to {NAMES[one.spelling]}"
                self.stdout.write(
                    f"{one.edition.slug}: {where}, {one.words} words in {len(one.edits)} paragraphs"
                )
            done += len(mends)
            carried = ", ".join(
                f"{count} {name}"
                for name, count in sorted(counts.items())
                if count and name not in ("editions", "paragraphs edited")
            )
            self.stdout.write(f"  {book}: {carried or 'nothing else was filed under the text'}")
        verb = "put back" if back else "respelled"
        verb = verb if apply else f"would be {verb}"
        self.stdout.write(f"{done} editions {verb}, {refused} books left as they were")
