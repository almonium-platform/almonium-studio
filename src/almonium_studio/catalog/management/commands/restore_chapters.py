import json
import sys

from django.core.management.base import BaseCommand, CommandError

from almonium_studio.catalog.models import ContentBlock, Edition
from almonium_studio.sources.text_cleanup import Cleaning, Passage, clean, lineage


class Command(BaseCommand):
    help = (
        "Begin a chapter at a heading the import left inside the chapter before, and give a "
        "chapter its lost heading back, in an original and everything made from it. No paragraph "
        "is reworded and the other chapters keep all they have. Without --apply it is a "
        "rehearsal: all of it is done and taken back."
    )

    def add_arguments(self, parser):
        parser.add_argument("slug", help="The original's slug.")
        parser.add_argument(
            "--split", nargs="+", default=[], metavar="BLOCK", help="Headings: c3.h14 c17.h21"
        )
        parser.add_argument(
            "--headings",
            metavar="FILE",
            help="JSON (- for standard input): the block each chapter opens with, and by "
            "edition slug the headings to put before it, the first of which names the chapter",
        )
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, slug, split, headings, apply, **options):
        source = Edition.objects.select_related("work").filter(slug=slug).first()
        if source is None:
            raise CommandError(f"No edition {slug}.")
        if not split and not headings:
            raise CommandError("Name the headings to cut at, or the ones to put back.")
        try:
            cleaning = Cleaning(
                reason="chapter_headings",
                splits=split,
                heads=self._heads(source, headings) if headings else [],
            )
            for name, count in sorted(clean(source, cleaning, apply=apply).items()):
                self.stdout.write(f"{name}: {count}")
        except ValueError as error:
            raise CommandError(str(error)) from error
        if not apply:
            self.stdout.write("Nothing was changed; add --apply.")

    def _heads(self, source, path):
        if path == "-":
            given = json.load(sys.stdin)
        else:
            with open(path, encoding="utf-8") as file:
                given = json.load(file)
        editions = {edition.slug: edition.pk for edition in lineage(source)}
        heads = []
        for block, words in given.items():
            if set(words) != set(editions) or len({len(lines) for lines in words.values()}) != 1:
                raise ValueError(
                    f"{block} needs the same headings in each of: {', '.join(sorted(editions))}"
                )
            count = len(next(iter(words.values())))
            heads.append(
                (
                    block,
                    [
                        Passage(
                            {editions[name]: lines[place] for name, lines in words.items()},
                            ContentBlock.BlockType.HEADING,
                        )
                        for place in range(count)
                    ],
                )
            )
        return heads
