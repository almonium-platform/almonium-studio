"""Tell the mirrors, or with --main Almonium too, every edition this library has published
and every work's pitch."""

from django.core.management.base import BaseCommand, CommandError

from almonium_studio.catalog.models import Edition
from almonium_studio.publishing.publication import (
    PublicationError,
    announce_publication_to_mirrors,
    mirror_urls,
    publish_to_almonium,
)


def lineage_depth(edition: Edition) -> int:
    depth, seen, current = 0, set(), edition
    while current.source_edition_id and current.id not in seen:
        seen.add(current.id)
        current = current.source_edition
        depth += 1
    return depth


class Command(BaseCommand):
    help = (
        "Announce every published edition to the mirrors in ALMONIUM_API_MIRROR_URLS, the "
        "edition each was made from before it, so an empty mirror's catalogue (staging's) "
        "holds the same library as the main API's. Publishing is idempotent on the API side, "
        "so running it again only refreshes what the mirror holds. --only limits it to these "
        "edition slugs. --main tells the main API as well, for when what a publication says has "
        "changed and no edition has: such a change never makes one stale by itself."
    )

    def add_arguments(self, parser):
        parser.add_argument("--only", default="", help="comma-separated edition slugs")
        parser.add_argument("--main", action="store_true", help="tell the main API as well")

    def handle(self, *args, only="", main=False, **options):
        if not main and not mirror_urls():
            raise CommandError("ALMONIUM_API_MIRROR_URLS names no mirror.")
        editions = Edition.objects.filter(status=Edition.Status.PUBLISHED).select_related(
            "work", "source_edition"
        )
        slugs = [slug.strip() for slug in only.split(",") if slug.strip()]
        if slugs:
            editions = editions.filter(slug__in=slugs)
        ordered = sorted(editions, key=lambda edition: (lineage_depth(edition), edition.slug))
        failed = 0
        for number, edition in enumerate(ordered, 1):
            if main:
                try:
                    publish_to_almonium(edition)  # the mirrors are told by it
                    failures = {}
                except PublicationError as error:
                    failures = {"main": str(error)}
            else:
                failures = announce_publication_to_mirrors(edition)
            if failures:
                failed += 1
                for url, error in failures.items():
                    self.stdout.write(f"[{number}/{len(ordered)}] {edition.slug}: {url}: {error}")
        self.stdout.write(f"Announced {len(ordered) - failed} of {len(ordered)} editions.")
        if not slugs:
            # a work's pitch is no edition's: it is sent after the books it belongs to
            from almonium_studio.extras import book_pitches

            sent, unsent = book_pitches.send_all(main=main)
            self.stdout.write(
                f"Sent {sent} book pitches"
                + (f"; not taken: {', '.join(unsent)}." if unsent else ".")
            )
            from almonium_studio.extras import book_subjects

            sent, unsent = book_subjects.send_all(main=main)
            self.stdout.write(
                f"Sent the subjects of {sent} books"
                + (f"; not taken: {', '.join(unsent)}." if unsent else ".")
            )
