"""Reconcile the catalogue with stored reviews without running a probe or a writer."""

from django.core.management.base import BaseCommand, CommandError

from almonium_studio.catalog.models import Work
from almonium_studio.levels.adaptation_floor import refresh_adaptation_floor


class Command(BaseCommand):
    help = "Check public works against their difficulty and fidelity reviews. Use --apply to save."

    def add_arguments(self, parser):
        parser.add_argument("slugs", nargs="*", help="Work slugs (default all public works)")
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, slugs, apply, **options):
        works = Work.objects.filter(visibility=Work.Visibility.PUBLIC).order_by("slug")
        if slugs:
            works = works.filter(slug__in=slugs)
            missing = set(slugs) - set(works.values_list("slug", flat=True))
            if missing:
                raise CommandError("Unknown public works: " + ", ".join(sorted(missing)))
        checked = changed = floors = 0
        for work in works.iterator(chunk_size=25):
            current = refresh_adaptation_floor(work, save=apply)
            if current is None:
                continue
            checked += 1
            if (
                work.adapts_to == current.adapts_to
                and work.adaptation_evidence == current.adaptation_evidence
            ):
                continue
            changed += 1
            floors += work.adapts_to != current.adapts_to
            self.stdout.write(f"{work.slug} {work.adapts_to or '-'} -> {current.adapts_to or '-'}")
        self.stdout.write(
            f"{'Saved' if apply else 'Preview'}: {checked} checked, {changed} changed, "
            f"floors changed {floors}."
        )
