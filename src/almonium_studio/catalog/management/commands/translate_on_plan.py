from django.core.management.base import BaseCommand, CommandError

from almonium_studio.ai.codex_provider import codex_meter
from almonium_studio.catalog.models import Edition
from almonium_studio.translations.ai_translation import (
    ANTIGRAVITY_TIER,
    CODEX_TIER,
    SUBSCRIPTION_TIER,
    create_parallel_translation,
    run_translation_inline,
)
from almonium_studio.translations.translation_jobs import continue_after_translation


class Command(BaseCommand):
    help = (
        "Translate a canonical edition into a new parallel edition through the Claude Code, "
        "the Codex or the Antigravity CLI on one of the owner's plans. Runs here, on the machine "
        "where the CLI is signed in; promote the result as a bundle."
    )

    def add_arguments(self, parser):
        parser.add_argument("source_slug", help="slug of the canonical edition to translate")
        parser.add_argument("target_language", help="language code of the translation, e.g. uk")
        parser.add_argument(
            "--register",
            default=Edition.LiteraryRegister.values[0],
            choices=Edition.LiteraryRegister.values,
        )
        parser.add_argument(
            "--through",
            default="claude-code",
            choices=["claude-code", "codex", "antigravity"],
            help="the CLI, and so the plan and the model, that writes the translation",
        )
        parser.add_argument(
            "--edition",
            help="slug of an existing empty parallel edition to fill instead of creating one",
        )

    def handle(self, *args, **options):
        try:
            source = Edition.objects.get(slug=options["source_slug"])
        except Edition.DoesNotExist as error:
            raise CommandError(f"No edition with slug {options['source_slug']}") from error
        tier = {"codex": CODEX_TIER, "antigravity": ANTIGRAVITY_TIER}.get(
            options["through"], SUBSCRIPTION_TIER
        )
        if options["edition"]:
            edition = Edition.objects.get(slug=options["edition"])
        else:
            edition = create_parallel_translation(
                source_edition=source,
                target_language=options["target_language"],
                register=options["register"],
                tier=tier,
            )
        self.stdout.write(f"Translating into {edition.slug} through {options['through']} ...")
        before = codex_meter() if tier == CODEX_TIER else None
        run = run_translation_inline(str(edition.id), tier=tier)
        after = codex_meter() if tier == CODEX_TIER else None
        # the run is completed under a lock on a fresh row; this instance is stale
        run.refresh_from_db()
        if run.status == run.Status.SUCCEEDED:
            continue_after_translation(str(edition.id))
        if before and after:
            # kept with the run: meter points beside the run's tokens are what the plan's
            # share of the list price is measured from
            run.response_payload = {
                **(run.response_payload or {}),
                "codex_meter": {"before": before, "after": after},
            }
            run.save(update_fields=["response_payload", "updated_at"])
            self.stdout.write(
                f"Codex meter: {before['used_percent']:.0f}% to {after['used_percent']:.0f}% "
                "of the week"
            )
        summary = (run.response_payload or {}).get("summary") or {}
        self.stdout.write(
            f"{run.status}: {summary.get('chapters', 0)} chapters, "
            f"{run.output_tokens} output tokens, edition {edition.slug}"
        )
        if run.error:
            self.stdout.write(self.style.WARNING(run.error[:1000]))
