from django.core.management.base import BaseCommand, CommandError

from almonium_studio.extras.book_pitches import MORE_ROUNDS, again


class Command(BaseCommand):
    help = (
        f"Give the refused pitch of each named work {MORE_ROUNDS} more corrections. "
        "Its earlier drafts and verdicts are read from the answers kept; only the further "
        "rounds are paid for."
    )

    def add_arguments(self, parser):
        parser.add_argument("work_slug", nargs="+")

    def handle(self, *args, work_slug, **options):
        queued = [slug for slug in work_slug if again(slug)]
        if left := sorted(set(work_slug) - set(queued)):
            self.stderr.write(f"No refused pitch to take up: {', '.join(left)}")
        if not queued:
            raise CommandError("Nothing queued.")
        self.stdout.write(f"Queued pitch repair for {', '.join(queued)}")
