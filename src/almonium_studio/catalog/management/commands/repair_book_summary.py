from django.core.management.base import BaseCommand, CommandError

from almonium_studio.extras.book_summaries import dispatch_due


class Command(BaseCommand):
    help = (
        "Queue one refused summary on a named Claude subscription, including its reserve. "
        "Only repairs and their reviews can spend. All earlier answers must match the cache. "
        "--more-rounds gives a draft whose repairs are spent as many again."
    )

    def add_arguments(self, parser):
        parser.add_argument("edition_slug")
        parser.add_argument("--account", required=True)
        parser.add_argument("--more-rounds", action="store_true")

    def handle(self, *args, edition_slug, account, more_rounds=False, **options):
        if not edition_slug or not account:
            raise CommandError("Supply an edition and a Claude subscription.")
        queued = dispatch_due(
            edition_slug=edition_slug, repair_account=account, more_rounds=more_rounds
        )
        if not queued:
            raise CommandError(
                "Nothing queued. Check the account, outstanding summary jobs and refusal history."
            )
        self.stdout.write(f"Queued summary repair for {queued} on {account}")
