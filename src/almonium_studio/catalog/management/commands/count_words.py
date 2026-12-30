"""Count the words of every edition whose text has no current count."""

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db.models import Exists, OuterRef, Q

from almonium_studio.catalog.models import ContentBlock, Edition, EditionArtifact, PipelineRun
from almonium_studio.catalog.tasks import analyze_edition_lexicon
from almonium_studio.processing.lexical import LEXICAL_PROCESSOR_VERSION
from almonium_studio.processing.word_counts import WORD_COUNTS_VERSION


def uncounted():
    """Editions with text and no current count, the ones a peer made and counts left out.

    A language without a lemmatizer is recorded as such once and retried once a model is configured.
    """

    return (
        Edition.objects.filter(
            Exists(ContentBlock.objects.filter(edition=OuterRef("pk")).exclude(text="")),
            reader_supplements__isnull=True,
        )
        .exclude(
            Exists(
                EditionArtifact.objects.filter(
                    edition=OuterRef("pk"),
                    kind=EditionArtifact.Kind.WORD_COUNTS,
                    processor_version=WORD_COUNTS_VERSION,
                    is_current=True,
                )
            )
        )
        .filter(
            Q(language__in=settings.NLP_SPACY_MODELS)
            | ~Exists(
                PipelineRun.objects.filter(
                    edition=OuterRef("pk"),
                    stage=PipelineRun.Stage.LEXICAL,
                    status=PipelineRun.Status.CANCELLED,
                    processor_version=LEXICAL_PROCESSOR_VERSION,
                )
            )
        )
        # one language at a time, so a process holds one language model and frequency list
        .order_by("language", "slug")
    )


class Command(BaseCommand):
    help = (
        "Run the lexical step on every edition whose words are not counted yet: local work, "
        "no model call. Published editions are announced to Almonium again with their counts. "
        "Stop and start it freely; it carries on with what is left. --shard 1/4 takes every "
        "fourth edition, so four processes can share the library."
    )

    def add_arguments(self, parser):
        parser.add_argument("--only", default="", help="comma-separated edition slugs")
        parser.add_argument("--shard", default="1/1", help="which part of how many, as 1/4")
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, only="", shard="1/1", dry_run=False, **options):
        try:
            part, parts = (int(number) for number in shard.split("/"))
        except ValueError as error:
            raise CommandError("--shard is written as 1/4.") from error
        if not 1 <= part <= parts:
            raise CommandError("--shard is written as 1/4.")
        editions = uncounted()
        if slugs := [slug.strip() for slug in only.split(",") if slug.strip()]:
            editions = editions.filter(slug__in=slugs)
        # by id and not by position, so a shard keeps its editions while others finish theirs
        mine = [
            (pk, slug)
            for pk, slug in editions.values_list("id", "slug")
            if pk.int % parts == part - 1
        ]
        if dry_run:
            self.stdout.write(f"{len(mine)} editions to count.")
            return
        failed = 0
        for number, (pk, slug) in enumerate(mine, 1):
            try:
                analyze_edition_lexicon.run(str(pk))
            except Exception as error:  # noqa: BLE001 - one bad book must not stop the rest
                failed += 1
                self.stderr.write(f"{slug}: {error}")
            self.stdout.write(f"[{number}/{len(mine)}] {slug}")
        self.stdout.write(f"Counted {len(mine) - failed} of {len(mine)} editions.")
