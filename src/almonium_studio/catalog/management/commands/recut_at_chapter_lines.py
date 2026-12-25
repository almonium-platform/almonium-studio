from django.core.management.base import BaseCommand, CommandError

from almonium_studio.catalog.models import Edition
from almonium_studio.sources.chapter_lines import recut_at_lines


class Command(BaseCommand):
    help = (
        "Cut an original stored in pieces, and every edition made from it, at the chapter lines "
        'of its own text ("Erstes Kapitel" written as a paragraph). No paragraph changes; what '
        "is filed by paragraph stands, and what is a chapter's own is made again by the usual "
        "jobs. Without --apply it is a rehearsal: all of it is done and taken back."
    )

    def add_arguments(self, parser):
        parser.add_argument("slugs", nargs="+")
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        for slug in options["slugs"]:
            source = Edition.objects.filter(slug=slug).select_related("work").first()
            if source is None:
                raise CommandError(f"No edition {slug}.")
            try:
                counts = recut_at_lines(source, apply=options["apply"])
            except ValueError as refused:
                self.stdout.write(self.style.WARNING(f"{slug}: not cut. {refused}"))
                continue
            self.stdout.write(f"{slug}: {'cut' if options['apply'] else 'would be cut'}")
            for name, count in counts.items():
                self.stdout.write(f"    {name}: {count}")
