from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from almonium_studio.catalog.models import Edition
from almonium_studio.sources.reingest import CannotReingest, reset_for_another_text
from almonium_studio.sources.tasks import download_source_edition, replace_source_text


class Command(BaseCommand):
    help = (
        "Fetch a source ingest's book again when the file it stored is no book (a title page, "
        "pictures of the print): the stored file and what was built from it are dropped and "
        "the download runs again, refusing that file and taking the next text the request "
        "named. With no other text the edition fails with the reason. A published book is "
        "not taken down: another text is put in its place under the same address, where the "
        "source check found its file not to be the book. Spends nothing."
    )

    def add_arguments(self, parser):
        parser.add_argument("slugs", nargs="+", help="edition slugs of source ingests")

    def handle(self, *args, **options):
        for slug in options["slugs"]:
            try:
                edition = Edition.objects.select_related("work", "source_download").get(slug=slug)
            except Edition.DoesNotExist as error:
                raise CommandError(f"No edition is called {slug}.") from error
            if edition.status == Edition.Status.PUBLISHED:
                self.stdout.write(f"{slug}: {replace_source_text.run(str(edition.id))}")
                continue
            try:
                with transaction.atomic():
                    reset_for_another_text(edition)
                    transaction.on_commit(
                        lambda edition_id=str(edition.id): download_source_edition.delay(edition_id)
                    )
            except CannotReingest as error:
                raise CommandError(str(error)) from error
            self.stdout.write(f"{slug}: download queued")
