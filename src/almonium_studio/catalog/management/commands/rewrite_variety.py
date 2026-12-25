"""Put a Portuguese text of ours into the Portuguese it was to be written in, where it stands."""

from django.core.management.base import BaseCommand, CommandError

from almonium_studio.ai.cli_calls import AllowanceUsedUp, NetworkDown
from almonium_studio.catalog.models import Edition
from almonium_studio.spellings.spelling import NAMES, measure
from almonium_studio.spellings.variety_rewrite import label, rewrite


class Command(BaseCommand):
    help = (
        "Put a Portuguese level or translation of ours into the Portuguese it was to be "
        "written in (Brazilian, or its author's for a level), where it stands. The "
        "translation writer is asked paragraph by paragraph, as an editor: the book is not "
        "translated again. Each answer is kept, so a run that was stopped goes on where it "
        "stopped. Every paragraph must come back with its sentences and punctuation as they "
        "were, or it is left as it is. Readings, audits, reviews and links are filed under "
        "the new text, and a book whose editions would stand otherwise afterwards is "
        "refused. A preview unless --apply: it asks the writer too, and takes the change "
        "back."
    )

    def add_arguments(self, parser):
        parser.add_argument("--only", required=True, help="comma-separated edition slugs")
        parser.add_argument("--apply", action="store_true")
        parser.add_argument(
            "--limit",
            type=int,
            default=0,
            help="preview only: ask about the first stretches of the book and no more",
        )
        parser.add_argument(
            "--workers", type=int, default=1, help="stretches asked about at a time"
        )
        parser.add_argument(
            "--again",
            action="store_true",
            help="also a text that was rewritten before or reads as it should already",
        )
        parser.add_argument(
            "--matching",
            default="",
            help=(
                "a second look at a text that was rewritten: only the paragraphs this "
                "pattern is found in are sent (a word of the other side that was left)"
            ),
        )

    def handle(
        self, *args, only, apply=False, limit=0, workers=1, again=False, matching="", **options
    ):
        slugs = [slug.strip() for slug in only.split(",") if slug.strip()]
        editions = {
            edition.slug: edition
            for edition in Edition.objects.filter(slug__in=slugs).select_related(
                "work", "source_edition"
            )
        }
        if missing := [slug for slug in slugs if slug not in editions]:
            raise CommandError(f"No such edition: {', '.join(missing)}")
        for slug in slugs:
            edition = editions[slug]
            measure(edition)
            before = label(edition)
            try:
                said = rewrite(
                    edition,
                    apply=apply,
                    limit=limit,
                    workers=workers,
                    again=again,
                    matching=matching,
                )
            except ValueError as error:
                self.stdout.write(f"{slug}: left as it is. {error}")
                continue
            except (AllowanceUsedUp, NetworkDown) as error:
                # the answers so far are kept: the same command goes on from them
                raise CommandError(f"{slug}: stopped, nothing was changed. {error}") from error
            calls = ", ".join(
                f"{count} {how}" for how, count in sorted(said.calls.items()) if count
            )
            self.stdout.write(
                f"{slug}: to {NAMES[said.target]}, {len(said.edits)} paragraphs, "
                f"{said.words} places; stretches: {calls}"
            )
            for block_id, old, new in said.examples if not apply else []:
                self.stdout.write(f"  {block_id}\n    - {old[:400]}\n    + {new[:400]}")
            for block_id, why in sorted(said.left.items()):
                self.stdout.write(f"  left as it is: {block_id}, {why}")
            for what, count in sorted(said.counts.items()):
                if count:
                    self.stdout.write(f"  {count} {what}")
            if apply:
                self.stdout.write(f"  read as {before}; reads as {label(edition)}")
            else:
                self.stdout.write("  preview: nothing was changed (--apply to change it)")
