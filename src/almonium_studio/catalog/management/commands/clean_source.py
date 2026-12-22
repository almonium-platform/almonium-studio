from django.core.management.base import BaseCommand, CommandError

from almonium_studio.catalog import source_check
from almonium_studio.catalog.models import Edition
from almonium_studio.catalog.source_marks import marks
from almonium_studio.catalog.text_cleanup import Cleaning, clean


class Command(BaseCommand):
    help = (
        "Take text that is not the author's, or marks left in the words, out of an original and "
        "everything made from it, without paying for anything again. Reports what would change; "
        "--apply does it, counts the words again and publishes what is on Almonium's shelf."
    )

    def add_arguments(self, parser):
        parser.add_argument("slug", help="The original's slug.")
        parser.add_argument(
            "--remove",
            nargs="+",
            default=[],
            metavar="BLOCKS",
            help="A block, or the first and last of a stretch: c0.p3 c18.h1..c18.p40",
        )
        parser.add_argument(
            "--marks", action="store_true", help="_so_, #so#, broken hyphens, lost first letters"
        )
        parser.add_argument(
            "--check", action="store_true", help="Queue the question whose text it is."
        )
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, slug, remove, marks: bool, check, apply, **options):
        source = Edition.objects.select_related("work").filter(slug=slug).first()
        if source is None:
            raise CommandError(f"No edition {slug}.")
        if check:
            if not source_check.applies(source):
                raise CommandError("Only a public original is checked, where a plan can be asked.")
            run = source_check.queue_check(source)
            self.stdout.write(f"Queued: {run.pk}")
            return
        try:
            for cleaning in self._cleanings(source, remove, marks):
                for name, count in sorted(clean(source, cleaning, apply=apply).items()):
                    self.stdout.write(f"{name}: {count}")
        except ValueError as error:
            raise CommandError(str(error)) from error
        if not apply:
            self.stdout.write("Nothing was changed; add --apply.")

    def _cleanings(self, source, remove, with_marks):
        if remove:
            order = list(
                source.blocks.order_by("chapter__sequence", "sequence").values_list(
                    "block_id", flat=True
                )
            )
            blocks = set()
            for stretch in remove:
                first, _, last = stretch.partition("..")
                if first not in order or (last or first) not in order:
                    raise CommandError(f"{source.slug} has no {stretch}.")
                blocks.update(order[order.index(first) : order.index(last or first) + 1])
            if not blocks:
                raise CommandError("A stretch names its first block and then its last.")
            yield Cleaning(reason="not_the_authors", remove=blocks)
        if with_marks:
            yield marks(source)
