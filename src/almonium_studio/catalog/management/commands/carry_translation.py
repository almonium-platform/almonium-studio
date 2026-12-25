import json
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from almonium_studio.catalog.models import Edition
from almonium_studio.translations.carried_translation import carry, stored


class Command(BaseCommand):
    help = (
        "Bring the chapters an unwritten translation was paid for in another Studio to the "
        "book as it stands here. --read writes them out of this Studio's ledger to a file; "
        "--file holds them against the book here and reports which chapters have their "
        "answer; --apply files those chapters, and --start has the translation written from "
        "them, asking a model only for the chapters that are left."
    )

    def add_arguments(self, parser):
        parser.add_argument("file", help="the file of answers to write (--read) or to take")
        parser.add_argument("--read", nargs="+", metavar="SLUG", help="translations to read")
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--start", action="store_true", help="--apply, and write them")
        parser.add_argument("--tier", default=settings.PRODUCTION_TRANSLATION_TIER)

    def handle(self, *args, **options):
        path = Path(options["file"])
        if options["read"]:
            read = {}
            for slug in options["read"]:
                answers = stored(self._edition(slug))
                read[slug] = answers
                self.stdout.write(
                    f"{slug}: {len(answers['paragraphs'])} paragraphs from "
                    f"{len(answers['runs'])} run(s)"
                )
            path.write_text(json.dumps(read, ensure_ascii=False), encoding="utf-8")
            return
        apply = options["apply"] or options["start"]
        for slug, answers in json.loads(path.read_text(encoding="utf-8")).items():
            edition = self._edition(slug)
            try:
                with transaction.atomic():
                    found = carry(edition, answers, tier=options["tier"], apply=apply)
                    if options["start"]:
                        from almonium_studio.translations.tasks import translate_edition_on_plan

                        transaction.on_commit(
                            lambda edition=edition: translate_edition_on_plan.delay(
                                str(edition.id), options["tier"]
                            )
                        )
            except ValueError as error:
                raise CommandError(f"{slug}: {error}") from error
            how = ", ".join(f"{number} {name}" for name, number in sorted(found.how.items()))
            self.stdout.write(
                f"{slug}: {len(found.lines)} of {found.chapters} chapters have their answer "
                f"({how or 'none'}); {len(found.left)} to ask"
            )
            for chapter, why in list(found.left.items())[:20]:
                self.stdout.write(f"  {chapter}: {why}")
            self.stdout.write(
                self.style.SUCCESS("  filed and started" if options["start"] else "  filed")
                if apply
                else "  nothing was changed; --apply files them, --start writes the translation"
            )

    def _edition(self, slug: str) -> Edition:
        edition = Edition.objects.filter(slug=slug).select_related("source_edition__work").first()
        if edition is None or edition.source_edition is None:
            raise CommandError(f"No translation {slug}.")
        return edition
