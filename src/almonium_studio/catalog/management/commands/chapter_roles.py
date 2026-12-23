from django.core.management.base import BaseCommand

from almonium_studio.catalog.front_matter import remark, tally
from almonium_studio.catalog.models import Edition


class Command(BaseCommand):
    help = (
        "Correct which chapters are front matter, the story or back matter, in finished "
        "originals and everything made from them. A checked book is marked by where the source "
        "check found its story, any other by its chapter titles. No model is asked, no paid "
        "result is touched, and a book that would lose a status, a level or a chapter "
        "description is left as it was. Without --apply it is a preview."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--only", default="", help="Comma-separated slugs of originals; all otherwise."
        )
        parser.add_argument("--apply", action="store_true", help="Change the marks.")

    def handle(self, *args, only, apply, **options):
        slugs = [slug.strip() for slug in only.split(",") if slug.strip()]
        originals = Edition.objects.filter(
            edition_type=Edition.EditionType.ORIGINAL, withdrawal_requested_at=None
        ).select_related("work")
        if slugs:
            originals = originals.filter(slug__in=slugs)
        done = refused = 0
        for edition in originals.order_by("slug"):
            if not edition.blocks.exists():
                continue
            try:
                changed = remark(edition, apply=apply)
            except ValueError as error:
                refused += 1
                self.stdout.write(f"{edition.slug}: left as it was: {error}")
                continue
            if changed:
                done += 1
                said = ", ".join(f"{count} {way}" for way, count in sorted(tally(changed).items()))
                self.stdout.write(f"{edition.slug}: {said} ({', '.join(map(str, changed))})")
        verb = "marked anew" if apply else "would be marked anew"
        self.stdout.write(f"{done} books {verb}, {refused} left as they were")
