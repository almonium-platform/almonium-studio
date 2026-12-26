from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from almonium_studio.catalog.models import Edition, SourceDownload
from almonium_studio.sources.reingest import CannotReingest, reset_for_another_text
from almonium_studio.sources.tasks import (
    download_source_edition,
    replace_source_text,
    take_text_from,
)


class Command(BaseCommand):
    help = (
        "Fetch a source ingest's book again when the file it stored is no book (a title page, "
        "pictures of the print): the stored file and what was built from it are dropped and "
        "the download runs again, refusing that file and taking the next text the request "
        "named. With no other text the edition fails with the reason. A published book is "
        "not taken down: another text is put in its place under the same address, where the "
        "source check found its file not to be the book. With --from, a book whose file is "
        "the book gets the named library's text instead, where the catalogue knows one: one "
        "book after another, so the library is asked gently. Asks no model itself; the new "
        "text has its source check, and a published book's summary is written again from it."
    )

    def add_arguments(self, parser):
        parser.add_argument("slugs", nargs="+", help="edition slugs of source ingests")
        parser.add_argument(
            "--from",
            dest="library",
            choices=[kind for kind, _ in SourceDownload.Kind.choices],
            help="take this library's text of the book though nothing is wrong with the file",
        )

        parser.add_argument(
            "--again",
            action="store_true",
            help="with --from: fetch the library's text anew for a book that has it already",
        )

    def handle(self, *args, **options):
        for slug in options["slugs"]:
            try:
                edition = Edition.objects.select_related("work", "source_download").get(slug=slug)
            except Edition.DoesNotExist as error:
                raise CommandError(f"No edition is called {slug}.") from error
            if options["library"]:
                said = take_text_from(str(edition.id), options["library"], again=options["again"])
                self.stdout.write(f"{slug}: {said}")
                self.stdout.flush()
                continue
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
