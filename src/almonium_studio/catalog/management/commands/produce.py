"""Start a production: a source edition's adaptations made from probe to verdict by themselves.

./plan-manage produce shelley-frankenstein-en-orig --levels B2,B1 --follow
./plan-manage produce der-untertan-de-original --leave-out B1   the production under way
                                                                  finishes without its B1
"""

import time

from django.core.management.base import BaseCommand, CommandError

from almonium_studio.catalog.models import Edition, PipelineRun
from almonium_studio.productions.production import ProductionBusy, leave_out, queue_production


class Command(BaseCommand):
    help = "Produce a source edition's adaptations without a person: probe to verdict."

    def add_arguments(self, parser):
        parser.add_argument("slug", help="The source edition, an original.")
        parser.add_argument("--levels", default="", help="Levels to adapt to, e.g. B2,B1.")
        parser.add_argument(
            "--first-chapter",
            action="store_true",
            help="Make each level as the first chapter of the story alone (levels/samples.py); "
            "the rest is written when readers ask for it.",
        )
        parser.add_argument(
            "--languages", default="", help="Languages to translate into, e.g. uk,de."
        )
        parser.add_argument("--register", default="", help="The translations' literary register.")
        parser.add_argument(
            "--no-sign-off",
            action="store_true",
            help="Stop at the verdict and leave the review to a person.",
        )
        parser.add_argument(
            "--promote-to", default="", help="A configured promotion target; off unless named."
        )
        parser.add_argument(
            "--publish", action="store_true", help="With --promote-to: publish there as well."
        )
        parser.add_argument(
            "--follow", action="store_true", help="Print each step until it is finished."
        )
        parser.add_argument(
            "--leave-out",
            default="",
            help="Levels or languages the production under way is not to start, e.g. B1: "
            "it finishes the rest. One that has begun is refused.",
        )
        parser.add_argument(
            "--long-book",
            action="store_true",
            help="The owner's yes for a source over LONG_BOOK_WORDS words; never pass it "
            "without the owner having said yes for this book.",
        )

    def handle(self, *args, **options):
        edition = Edition.objects.filter(slug=options["slug"]).first()
        if edition is None:
            raise CommandError(f"No edition with the slug {options['slug']}.")
        if options["leave_out"]:
            self._leave_out(edition, [t for t in options["leave_out"].split(",") if t.strip()])
            return
        try:
            run = queue_production(
                edition.id,
                [level.strip().upper() for level in options["levels"].split(",") if level.strip()],
                languages=options["languages"].split(","),
                register=options["register"],
                sign_off=not options["no_sign_off"],
                promote_to=options["promote_to"],
                publish=options["publish"],
                long_book=options["long_book"],
                sample=options["first_chapter"],
            )
        except ValueError as error:
            raise CommandError(str(error)) from error
        made = [*run.summary["levels"], *run.summary.get("languages", [])]
        first = "the first chapter at " if run.summary.get("sample") else ""
        self.stdout.write(f"Production {run.id} of {first}{', '.join(made)}.")
        if not options["follow"]:
            return
        shown = 0
        while True:
            run.refresh_from_db()
            for entry in run.summary["log"][shown:]:
                self.stdout.write(
                    f"{entry['at'][11:19]} {entry['level']} {entry['step']:8} {entry['note']}"
                )
            shown = len(run.summary["log"])
            self.stdout.flush()
            if run.status not in (PipelineRun.Status.QUEUED, PipelineRun.Status.RUNNING):
                break
            time.sleep(15)
        for level, outcome in run.summary["outcomes"].items():
            self.stdout.write(f"{level}: {outcome['outcome']}")

    def _leave_out(self, edition, targets):
        for _ in range(20):
            try:
                run = leave_out(edition.id, targets)
            except ProductionBusy:
                # a tick has it; while it only waits, that is a moment
                time.sleep(3)
                continue
            except ValueError as error:
                raise CommandError(str(error)) from error
            left = ", ".join(run.summary["left_out"])
            self.stdout.write(f"Production {run.id} of {edition.slug} leaves out {left}.")
            return
        raise CommandError("The production was being moved for a minute; ask again later.")
