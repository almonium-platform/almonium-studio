from django.core.management.base import BaseCommand, CommandError

from almonium_studio.catalog.models import Edition, PipelineRun
from almonium_studio.sources import cross_check, doubts


class Command(BaseCommand):
    help = (
        "Words of an original that the check of a level or a translation doubts "
        "(sources/doubts.py). Without an option it prints what the last look found; --queue "
        "has all of the book's remarks looked at: a word another copy bears out is corrected "
        "(+), one no copy settles becomes a note on the original (?). With --report nothing "
        "is changed and the remarks stay to be looked at. --queue --again looks once more at "
        "the doubts that were only noted: do it after other_copy gave the book a new copy."
    )

    def add_arguments(self, parser):
        parser.add_argument("slugs", nargs="*", help="The originals' slugs.")
        parser.add_argument("--all", action="store_true", help="Every original with a remark.")
        parser.add_argument("--queue", action="store_true")
        parser.add_argument("--report", action="store_true")
        parser.add_argument(
            "--again",
            action="store_true",
            help="With --queue: also the doubts that were only noted (a new copy was found).",
        )

    def handle(self, *args, slugs, queue, report, **options):
        if options["all"]:
            made = Edition.objects.filter(source_edition__isnull=False)
            slugs = sorted(
                Edition.objects.filter(pk__in=made.values("source_edition_id")).values_list(
                    "slug", flat=True
                )
            )
        if not slugs:
            raise CommandError("Name an original, or --all.")
        for slug in slugs:
            original = Edition.objects.select_related("work").filter(slug=slug).first()
            if original is None:
                raise CommandError(f"No edition {slug}.")
            if queue:
                if not doubts.remarks(original, again=options["again"]):
                    continue
                if not cross_check.applies(original):
                    self.stdout.write(f"{slug}: not a public original both plans can be asked of")
                    continue
                run = doubts.queue(original, report=report, everything=True, again=options["again"])
                self.stdout.write(f"{slug}: {run.status} {run.pk}")
                continue
            run = original.pipeline_runs.filter(
                stage=PipelineRun.Stage.DOUBTS, status=PipelineRun.Status.SUCCEEDED
            ).first()
            if run is None:
                if not options["all"]:
                    self.stdout.write(f"{slug}: not looked at")
                continue
            self.stdout.write(
                f"{slug}: {run.summary['corrected']} corrected "
                f"({run.summary['corrected_in_levels']} in levels), {run.summary['noted']} noted"
                + (" (report only)" if run.summary.get("report") else "")
            )
            for row in run.summary["paragraphs"]:
                if row["outcome"] == "stands":
                    continue
                sign = "+" if row["outcome"] == "corrected" else "?"
                self.stdout.write(
                    f"  {sign} {row['block']} “{row['ours']}” => “{row['read']}” "
                    f"({row['models']} model(s): {row['why']})"
                )
