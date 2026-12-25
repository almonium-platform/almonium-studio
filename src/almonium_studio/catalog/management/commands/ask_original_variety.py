"""Ask which English or Portuguese each original was written in, and hold its text against that."""

from decimal import Decimal

from django.core.management.base import BaseCommand

from almonium_studio.catalog.models import AIRun, Edition, Work
from almonium_studio.spellings.spelling import (
    ASKED,
    SOURCE_CODE,
    check_source,
    learn_variety,
    recorded,
)


class Command(BaseCommand):
    help = (
        "For every public English or Portuguese original whose work does not say which "
        "English or Portuguese it was written in: one small paid question (the metadata "
        "tier, a fraction of a cent), kept on the work and never asked twice. Then every "
        "English original whose text is spelled the other way gets a review item. "
        "--dry-run asks nothing and lists what would be asked."
    )

    def add_arguments(self, parser):
        parser.add_argument("--only", default="", help="comma-separated edition slugs")
        parser.add_argument("--limit", type=int, default=0, help="ask at most this many")
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, only="", limit=0, dry_run=False, **options):
        editions = (
            Edition.objects.filter(
                edition_type=Edition.EditionType.ORIGINAL,
                language__in=sorted(ASKED),
                work__visibility=Work.Visibility.PUBLIC,
            )
            .select_related("work")
            .order_by("slug")
        )
        if slugs := [slug.strip() for slug in only.split(",") if slug.strip()]:
            editions = editions.filter(slug__in=slugs)
        asked = 0
        spent = Decimal("0")
        for edition in editions:
            work = edition.work
            note = ""
            if not work.original_variety:
                if dry_run or (limit and asked >= limit):
                    self.stdout.write(f"{edition.slug}: not asked yet ({work.author})")
                    continue
                try:
                    run = learn_variety(edition)
                except Exception as error:  # one book must not stop the others
                    self.stdout.write(f"{edition.slug}: could not be asked: {error}")
                    continue
                if run is None:
                    self.stdout.write(f"{edition.slug}: nobody to ask here")
                    continue
                asked += 1
                spent += run.estimated_cost_usd or Decimal("0")
                if run.status != AIRun.Status.SUCCEEDED:
                    self.stdout.write(f"{edition.slug}: the question failed: {run.error[:200]}")
                    continue
                note = " | " + run.response_payload["answer"]["evidence"]
            elif not dry_run:
                check_source(edition)
            label = (recorded(edition) or {}).get("spelling") or "not counted"
            item = edition.warnings.filter(code=SOURCE_CODE).order_by("resolved_at").first()
            state = (
                "" if item is None else " REVIEW ITEM" + (" (resolved)" if item.resolved_at else "")
            )
            self.stdout.write(
                f"{edition.slug}: written {work.original_variety or 'unknown'}, "
                f"spelled {label}{state}{note}"
            )
        self.stdout.write(f"asked {asked}, ${spent:.4f}")
