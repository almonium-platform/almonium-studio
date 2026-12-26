from django.core.management.base import BaseCommand, CommandError

from almonium_studio.extras import book_subjects


class Command(BaseCommand):
    help = (
        "Ask what each named work is about, in the subject list's codes, now, whether or not "
        "the quarter-hour pass does so here. A work that has its codes is left; a refused one "
        "is asked again and reads the answers it has. With --again, a named work that has its "
        "codes is asked about too (after a change of the rules; new answers are paid for). "
        "With --show, print what the named works (or every work, when none is named) were "
        "given, and ask nothing."
    )

    def add_arguments(self, parser):
        parser.add_argument("work_slug", nargs="*")
        parser.add_argument("--show", action="store_true")
        parser.add_argument("--again", action="store_true")

    def handle(self, *args, work_slug, show, again, **options):
        if show:
            return self.show(set(work_slug))
        if not work_slug:
            raise CommandError("Name the works to ask about.")
        queued, left = book_subjects.by_name(work_slug, again=again)
        if left:
            self.stderr.write(f"Not queued (described, being asked, or unknown): {', '.join(left)}")
        if not queued:
            raise CommandError("Nothing queued.")
        self.stdout.write(f"Queued: {', '.join(queued)}")

    def show(self, slugs):
        listed = {heading.code: heading.heading for heading in book_subjects.headings()}
        rows = sorted(book_subjects.approved().values(), key=lambda row: row.edition.work.slug)
        for row in rows:
            work = row.edition.work
            if slugs and work.slug not in slugs:
                continue
            self.stdout.write(
                f"\n{work.title} ({work.author}, {work.publication_year}) [{work.slug}]"
            )
            for field, codes in row.payload["fields"].items():
                for code in codes:
                    self.stdout.write(f"  {field:<9} {code:<14} {listed.get(code, '?')}")
            summary = row.pipeline_run.summary
            for struck in summary.get("struck", []):
                self.stdout.write(f"  struck    {struck['code']:<14} {struck['why']}")
            for phrase in summary.get("missing", []):
                self.stdout.write(f"  missing   {phrase}")
            if summary.get("thrown"):
                self.stdout.write(f"  not in the list: {', '.join(summary['thrown'])}")
