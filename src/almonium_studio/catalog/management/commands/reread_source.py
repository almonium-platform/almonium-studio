from django.core.management.base import BaseCommand, CommandError

from almonium_studio.catalog.models import Edition
from almonium_studio.sources import reread
from almonium_studio.sources.tasks import process_book_pipeline


class Command(BaseCommand):
    help = (
        "Read stored books again with today's import rules and say what differs: chapter "
        "names, the cut, the text. --apply reads afresh the books nothing was made from and "
        "sets the chapter names of the others where only the names differ; a book whose cut "
        "or text differs and that has levels or translations is reported, never changed "
        "(recut_source moves its paragraphs, and its chapters are read again)."
    )

    def add_arguments(self, parser):
        parser.add_argument("slugs", nargs="*")
        parser.add_argument(
            "--all", action="store_true", help="Every original that has a stored EPUB."
        )
        parser.add_argument("--apply", action="store_true")
        parser.add_argument(
            "--inline",
            action="store_true",
            help="Read afresh in this process instead of queueing it to the worker.",
        )

    def handle(self, *args, slugs, apply, inline, **options):
        if options["all"]:
            editions = Edition.objects.filter(
                edition_type=Edition.EditionType.ORIGINAL, source_file__iendswith=".epub"
            ).order_by("slug")
        elif slugs:
            editions = Edition.objects.filter(slug__in=slugs).order_by("slug")
            missing = set(slugs) - set(editions.values_list("slug", flat=True))
            if missing:
                raise CommandError(f"No edition {', '.join(sorted(missing))}.")
        else:
            raise CommandError("Name the editions, or pass --all.")
        counts: dict[str, int] = {}
        for edition in editions.select_related("work", "source_download"):
            try:
                result = reread.reread(edition)
            except Exception as error:  # one unreadable file must not stop the round
                self.stdout.write(self.style.ERROR(f"{edition.slug}: not read again: {error}"))
                counts["failed"] = counts.get("failed", 0) + 1
                continue
            counts[result.kind] = counts.get(result.kind, 0) + 1
            if result.kind == reread.SAME:
                continue
            plan = result.plan
            self.stdout.write(
                f"{edition.slug}: {result.kind}; chapters {plan.old_chapters} -> "
                f"{plan.new_chapters}, without a name {result.untitled_before} -> "
                f"{result.untitled_after}; {plan.matched}/{plan.stored_text_blocks} stored "
                f"paragraphs found, {len(plan.unmatched_fresh)} new"
            )
            for sequence, old, new in result.names[:3]:
                self.stdout.write(f"    {sequence + 1}: {old!r} -> {new!r}")
            if not apply:
                continue
            if result.kind == reread.AFRESH:
                if inline:
                    process_book_pipeline.run(str(edition.id))
                else:
                    process_book_pipeline.delay(str(edition.id))
                self.stdout.write(self.style.SUCCESS("    being read afresh"))
            elif result.kind == reread.NAMES:
                changed = reread.name_chapters(result)
                self.stdout.write(self.style.SUCCESS(f"    {changed} chapter names set"))
        self.stdout.write(", ".join(f"{kind}: {count}" for kind, count in sorted(counts.items())))
        if not apply:
            self.stdout.write("Nothing was changed; add --apply.")
