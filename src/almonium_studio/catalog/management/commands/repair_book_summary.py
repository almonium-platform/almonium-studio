from django.core.management.base import BaseCommand, CommandError

from almonium_studio.catalog.book_summaries import dispatch_due


class Command(BaseCommand):
    help = (
        "Queue one refused summary on a named Claude subscription, including its reserve. "
        "Only repairs and their reviews can spend. All earlier answers must match the cache."
    )

    def add_arguments(self, parser):
        parser.add_argument("edition_slug")
        parser.add_argument("--account", required=True)

    def handle(self, *args, edition_slug, account, **options):
        if not edition_slug or not account:
            raise CommandError("Supply an edition and a Claude subscription.")
        queued = dispatch_due(edition_slug=edition_slug, repair_account=account)
        if not queued:
            raise CommandError(
                "Nothing queued. Check the account, outstanding summary jobs and refusal history."
            )
        self.stdout.write(f"Queued summary repair for {queued} on {account}")
