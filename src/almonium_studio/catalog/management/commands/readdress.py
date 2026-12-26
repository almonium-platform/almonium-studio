from django.core.management.base import BaseCommand
from django.db import transaction

from almonium_studio.catalog.metadata import _unique_slug
from almonium_studio.catalog.models import Edition, Work
from almonium_studio.publishing.publication import withdraw_from_almonium
from almonium_studio.publishing.tasks import publish_edition
from almonium_studio.titles import address_of


class Command(BaseCommand):
    help = (
        "Give the books whose title left nothing for an address ('book', 'book-7') one written "
        "from the title in Latin letters. A published edition is taken off Almonium under its "
        "old address and published again under the new one."
    )

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="Without it, only list.")

    def handle(self, *args, **options):
        works = Work.objects.filter(
            visibility=Work.Visibility.PUBLIC, slug__regex=r"^book(-[0-9]+)?$"
        ).order_by("created_at")
        for work in works:
            written = address_of(work.title, work.original_language)
            if not written or written == work.slug:
                self.stdout.write(f"{work.slug}: nothing to write from {work.title!r}")
                continue
            new = _unique_slug(Work, written, exclude_id=work.id)
            self.stdout.write(f"{work.slug} -> {new}  ({work.title})")
            if options["apply"]:
                self._move(work, new)

    def _move(self, work: Work, new: str) -> None:
        old = work.slug
        # an original before what was made from it: Almonium takes them in that order
        editions = sorted(
            work.editions.select_related("work"), key=lambda e: e.source_edition_id is not None
        )
        live = [e for e in editions if e.status == Edition.Status.PUBLISHED]
        for edition in reversed(live):
            withdraw_from_almonium(edition)
        with transaction.atomic():
            work.slug = new
            work.save(update_fields=["slug", "updated_at"])
            for edition in editions:
                if not edition.slug.startswith(f"{old}-"):
                    continue
                edition.slug = _unique_slug(
                    Edition, new + edition.slug[len(old) :], exclude_id=edition.id
                )
                if edition in live:
                    # taken down: the publication below sends it again
                    edition.status = Edition.Status.READY
                edition.save(update_fields=["slug", "status", "updated_at"])
        for edition in live:
            try:
                publish_edition.run(str(edition.id))
            except Exception as error:
                self.stderr.write(f"  {edition.slug} was not published again: {error}")
