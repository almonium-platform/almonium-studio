from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from almonium_studio.publishing.promotion import PromotionError
from almonium_studio.publishing.working_copy import export_working_copy


class Command(BaseCommand):
    help = "Export a public book and its paid AI answers to a local working archive."

    def add_arguments(self, parser):
        parser.add_argument("work")
        parser.add_argument("file", type=Path)

    def handle(self, *args, **options):
        try:
            count = export_working_copy(options["work"], options["file"])
        except (PromotionError, OSError, ValueError) as error:
            raise CommandError(str(error)) from error
        self.stdout.write(f"Exported {options['work']} with {count} settled AI answers.")
