from django.core.management.base import BaseCommand

from almonium_studio.alignment.reader_alignment import refresh_published


class Command(BaseCommand):
    help = "Build published reader alignment chapters from existing evidence."

    def add_arguments(self, parser):
        parser.add_argument("--work", metavar="SLUG", help="Refresh editions of a single work.")
        parser.add_argument("--budget", type=int, default=0, help="Stop after this many seconds.")

    def handle(self, *args, **options):
        refreshed = refresh_published(budget_seconds=options["budget"], work_slug=options["work"])
        self.stdout.write(f"Refreshed reader alignments for {refreshed} edition pairs.")
