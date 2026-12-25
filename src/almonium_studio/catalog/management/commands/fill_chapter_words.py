from collections import Counter

from django.core.management.base import BaseCommand, CommandError

from almonium_studio.catalog.models import Edition
from almonium_studio.difficulty.chapter_projections import fill_words


class Command(BaseCommand):
    help = (
        "Say in each chapter's stored level which words it was made from, for the levels "
        "stored before that was kept. A chapter is then out of date only when its own words "
        "changed. Asks no model; running it again changes nothing."
    )

    def add_arguments(self, parser):
        parser.add_argument("--edition", help="One edition's slug; every edition without it.")

    def handle(self, *args, **options):
        editions = Edition.objects.order_by("slug")
        if options["edition"]:
            editions = editions.filter(slug=options["edition"])
            if not editions.exists():
                raise CommandError("No such edition.")
        total: Counter = Counter()
        for edition in editions.iterator():
            counts = fill_words(edition)
            total.update(counts)
            if counts["same words, marked out of date"]:
                self.stdout.write(
                    f"{edition.slug}: {counts['same words, marked out of date']} chapters "
                    "were marked out of date with their words unchanged"
                )
        for name, count in sorted(total.items()):
            self.stdout.write(f"{count} {name}")
