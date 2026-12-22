from django.core.management.base import BaseCommand, CommandError

from almonium_studio.catalog.chapter_cut import cut_chapters
from almonium_studio.catalog.models import Edition


def _numbers(value):
    first, _, last = value.partition("-")
    return range(int(first), int(last or first) + 1)


class Command(BaseCommand):
    help = (
        "Cut whole chapters, such as a school edition's introduction, notes and vocabulary, out "
        "of an original and every level made from it. Calls no model. Reports what would "
        "change; --apply does it."
    )

    def add_arguments(self, parser):
        parser.add_argument("slug", help="The original's slug.")
        parser.add_argument(
            "chapters", nargs="+", type=_numbers, help="Chapter numbers or ranges: 2-5 44-51"
        )
        parser.add_argument(
            "--keep",
            action="append",
            default=[],
            metavar="BLOCK",
            help="A block of a cut chapter that opens the next chapter that stays.",
        )
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, slug, chapters, keep, apply, **options):
        source = Edition.objects.filter(slug=slug).first()
        if source is None:
            raise CommandError(f"No edition {slug}.")
        try:
            counts = cut_chapters(
                source, {number for part in chapters for number in part}, keep=keep, apply=apply
            )
        except ValueError as error:
            raise CommandError(str(error)) from error
        for name, count in sorted(counts.items()):
            self.stdout.write(f"{name}: {count}")
        if not apply:
            self.stdout.write("Nothing was changed; add --apply.")
