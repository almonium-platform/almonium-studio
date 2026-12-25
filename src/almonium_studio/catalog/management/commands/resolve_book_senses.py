from django.core.management.base import BaseCommand, CommandError

from almonium_studio.catalog.models import Edition
from almonium_studio.dictionary.book_senses import eligible, queue_edition


class Command(BaseCommand):
    help = "Queue sense resolution for an existing published original or adaptation."

    def add_arguments(self, parser):
        parser.add_argument("slug")
        parser.add_argument("--chapter", type=int)

    def handle(self, slug, chapter, **options):
        edition = Edition.objects.select_related("work").filter(slug=slug).first()
        if not edition or not eligible(edition):
            raise CommandError("Choose a published public original or adaptation.")
        if chapter is not None and not edition.chapters.filter(sequence=chapter).exists():
            raise CommandError("Chapter not found.")
        self.stdout.write(f"Queued {queue_edition(edition, chapter)} chapters.")
