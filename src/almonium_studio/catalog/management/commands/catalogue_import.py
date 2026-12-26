from django.core.management.base import BaseCommand, CommandError

from almonium_studio.publishing.publication import PublicationError, _signed_post

PATH = "/internal/books/catalog/import"


class Command(BaseCommand):
    help = (
        "Start Almonium's catalogue import (what the /ops button does), or with --last say how "
        "the latest one went. The import reads Wikidata and Project Gutenberg and takes a few "
        "minutes; a second start while one runs answers the running one."
    )

    def add_arguments(self, parser):
        parser.add_argument("--last", action="store_true", help="Only read the latest import")

    def handle(self, *args, **options):
        try:
            run = _signed_post(
                PATH + ("/last" if options["last"] else ""),
                {},
                failure="Almonium's catalogue import could not be reached",
            )
        except PublicationError as error:
            raise CommandError(str(error)) from error
        self.stdout.write(
            f"{run['state']} · started {run['startedAt'] or 'never'} · "
            f"finished {run['finishedAt'] or 'not yet'} · {run['works']} works, "
            f"{run['titles']} titles, {run['linked']} on the shelf"
            + (f" · {run['error']}" if run.get("error") else "")
        )
