"""Measure the spelling of every English and German edition and tell Almonium what was found."""

from collections import Counter

from django.core.management.base import BaseCommand
from django.db.models import Exists, OuterRef

from almonium_studio.catalog.models import ContentBlock, Edition
from almonium_studio.catalog.tasks import _announce_word_counts
from almonium_studio.processing import spelling
from almonium_studio.spellings.spelling import (
    count,
    counted_at_all,
    counts,
    follows,
    measure,
    published_spelling,
)


class Command(BaseCommand):
    help = (
        "Count the British and American spellings of every English edition with text, the "
        "words in today's spelling and in the one from before 1996 of every German one, and "
        "the Brazilian and European turns of phrase of every Portuguese text we wrote (in a "
        "level only the ones it wrote itself, not its author's): "
        "local work, no model call, and a text already counted is not counted again. Published "
        "editions are announced to Almonium again with their spelling. No text is changed. "
        "--dry-run counts and prints without keeping or announcing anything."
    )

    def add_arguments(self, parser):
        parser.add_argument("--only", default="", help="comma-separated edition slugs")
        parser.add_argument(
            "--language",
            default="",
            choices=["", *sorted(spelling.MEASURED)],
            help="only the editions in this language",
        )
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, only="", dry_run=False, language="", **options):
        editions = Edition.objects.filter(
            Exists(ContentBlock.objects.filter(edition=OuterRef("pk")).exclude(text="")),
            language__in=[language] if language else sorted(spelling.MEASURED),
        ).order_by("slug")
        if slugs := [slug.strip() for slug in only.split(",") if slug.strip()]:
            editions = editions.filter(slug__in=slugs)
        found: Counter[tuple[str, str]] = Counter()
        for edition in editions:
            if not counted_at_all(edition):
                # a Portuguese text we took in: it says what its author wrote
                if not dry_run:
                    _announce_word_counts(edition)
                told = published_spelling(edition) or "nothing"
                self.stdout.write(f"{edition.slug}: not counted -> Almonium: {told}")
                continue
            if dry_run:
                payload = count(edition).payload()
            else:
                payload = measure(edition)
                _announce_word_counts(edition)
            label = payload["spelling"] or "too little to say"
            if his := follows(edition, payload):
                # a level: what it wrote itself is too little, and none of it against him
                label = f"too little of its own to say, so its author's {his}"
            told = "" if dry_run else f" -> Almonium: {published_spelling(edition) or 'nothing'}"
            found[(edition.edition_type, label)] += 1
            self.stdout.write(f"{edition.slug}: {label} ({counts(payload)}){told}")
        for (kind, label), editions_so in sorted(found.items()):
            self.stdout.write(f"{editions_so:4} {kind}: {label}")
