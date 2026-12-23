from django.core.management.base import BaseCommand, CommandError

from almonium_studio.catalog.models import Edition
from almonium_studio.catalog.paragraph_mend import mend


class Command(BaseCommand):
    help = (
        "Read a book's stored file again with today's rules and recut the stored text to "
        "match, in the original and in every edition made from it: a paragraph an older "
        "import read as verse is a paragraph, the pieces of a paragraph it cut are one "
        "paragraph, the lines of a song are a stanza. No word changes and no model is asked. "
        "Reports what would change; --apply does it."
    )

    def add_arguments(self, parser):
        parser.add_argument("slugs", nargs="+", help="originals")
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        for slug in options["slugs"]:
            source = Edition.objects.filter(slug=slug).select_related("work").first()
            if source is None:
                raise CommandError(f"No edition {slug}.")
            try:
                found, counts = mend(source, apply=options["apply"])
            except ValueError as error:
                raise CommandError(f"{slug}: {error}") from error
            self.stdout.write(
                f"{slug}: {found.stored} blocks with words, {found.same} read as they are "
                f"stored; {len(found.kinds)} of another kind, {len(found.lines)} whose lines "
                f"are one paragraph, {len(found.joins)} paragraphs or stanzas in "
                f"{sum(1 + len(tails) for _, tails, _ in found.joins)} pieces"
            )
            for block_id, said in found.other[:20]:
                self.stdout.write(f"  left as it is: {block_id}, {said}")
            for block_id, text in found.missing[:20]:
                self.stdout.write(f"  stored and not in the file: {block_id} {text!r}")
            if found.new:
                self.stdout.write(
                    f"  {len(found.new)} blocks of the file are not in the stored book, "
                    f"the first: {found.new[0]!r}"
                )
            if found.nothing:
                self.stdout.write("  nothing to mend")
                continue
            for name, number in sorted(counts.items()):
                self.stdout.write(f"  {name}: {number}")
            self.stdout.write(
                self.style.SUCCESS("  mended")
                if options["apply"]
                else "  nothing was changed; --apply does it"
            )
