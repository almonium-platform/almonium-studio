from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from almonium_studio.publishing.promotion import PromotionError
from almonium_studio.publishing.working_copy import import_working_copy


class Command(BaseCommand):
    help = "Restore a local working archive without starting AI jobs or publishing editions."

    def add_arguments(self, parser):
        parser.add_argument("file", type=Path)
        parser.add_argument(
            "--replace-text",
            action="store_true",
            help="Take the archive's text where a reading copy here reads differently.",
        )

    def handle(self, *args, **options):
        try:
            result = import_working_copy(options["file"], replace_text=options["replace_text"])
        except (PromotionError, OSError, ValueError, KeyError) as error:
            raise CommandError(str(error)) from error
        self.stdout.write(
            f"Restored {len(result['imported'])} editions "
            f"and {result['answers_imported']} AI answers."
        )
