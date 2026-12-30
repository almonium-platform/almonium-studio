from django.core.management.base import BaseCommand, CommandError

from almonium_studio.catalog.models import Edition, PipelineRun
from almonium_studio.sources import cross_check, text_compare


class Command(BaseCommand):
    help = (
        "Lay originals beside other copies of them. Without an option it prints what the last "
        "check found; --queue asks for a check; --apply corrects the words in the original and, "
        "where they stand in them, in its levels, and names the translations, which are to be "
        "read by hand, and the levels a lost stretch has to be said in by hand. A line marked ~ "
        "is a stretch other copies have that was not put in, with what each model called it "
        "(lost, apparatus, edition)."
    )

    def add_arguments(self, parser):
        parser.add_argument("slugs", nargs="+", help="The originals' slugs.")
        parser.add_argument("--queue", action="store_true")
        parser.add_argument(
            "--again",
            action="store_true",
            help="With --queue: compare a text that was compared before (a new copy was found).",
        )
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, slugs, queue, apply, **options):
        for slug in slugs:
            source = Edition.objects.select_related("work").filter(slug=slug).first()
            if source is None:
                raise CommandError(f"No edition {slug}.")
            if queue:
                if not cross_check.applies(source):
                    raise CommandError("Only a public original, where both plans can be asked.")
                run = cross_check.latest(source)
                if options["again"] or run is None or run.status != PipelineRun.Status.SUCCEEDED:
                    run = cross_check.queue_check(source, report=True)
                self.stdout.write(f"{slug}: {run.status} {run.pk}")
                continue
            run = cross_check.latest(source)
            if run is None or "findings" not in run.summary:
                self.stdout.write(f"{slug}: {run.status if run else 'not checked'}")
                continue
            self._show(slug, run.summary)
            if apply:
                try:
                    self.stdout.write(f"  corrected: {cross_check.apply(run)}")
                except ValueError as error:
                    raise CommandError(str(error)) from error
                run.refresh_from_db()
                self.stdout.write(f"  in its levels: {run.summary['corrected_in_levels']}")
                lost = sorted(
                    {
                        row["block"]
                        for row in run.summary["findings"]
                        if row["correct"]
                        and not row["ours"]
                        and len(row["read"].split()) > text_compare.MAX_WORDS
                    }
                )
                for made in cross_check.lineage(source)[1:]:
                    if made.language != source.language:
                        self.stdout.write(f"  read the same places in {made.slug}")
                    elif lost:
                        self.stdout.write(
                            f"  say the lost words of {', '.join(lost)} in {made.slug} by hand"
                        )

    def _show(self, slug: str, summary: dict) -> None:
        beside = [copy for copy in summary["copies"] if copy.get("edition")]
        self.stdout.write(
            f"{slug}: {len(beside)} other copies, {summary['places']} differences, "
            f"{summary['judged']} judged"
            if summary["checked"]
            else f"{slug}: not cross-checked, no other edition could be had"
        )
        for row in summary["findings"]:
            sign = "+" if row["correct"] else "?"
            self.stdout.write(
                f"  {sign} {row['block']} {row['before']}⟦{row['ours']}⟧{row['after']} "
                f"=> {row['read']} ({row['why']})".replace("\n", " ")
            )
        found = {(row["block"], row["ours"], row["before"]) for row in summary["findings"]}
        for row in summary.get("longer", []):
            if (row["block"], row["ours"], row["before"]) in found:
                continue
            self.stdout.write(
                f"  ~ {row['block']} {row['before']}⟦{row['ours']}⟧{row['after']} "
                f"<= {row['editions']} other edition(s), {'/'.join(row['verdicts'])}: "
                f"{row['theirs']}".replace("\n", " ")
            )
        for gap in summary["missing"]:
            self.stdout.write(f"  lacks after {gap['after']}: {gap['text'][:120]}…")
