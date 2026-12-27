import logging
from datetime import UTC, datetime

from django.conf import settings
from django.core.management.base import BaseCommand

from almonium_studio.ai.claude_code_provider import (
    claude_account,
    claude_config_dir,
    claude_meter,
)
from almonium_studio.ai.codex_provider import codex_home, codex_meter
from almonium_studio.ai.model_watch import behind
from almonium_studio.ai.pricing import PLAN_WEEK_USD, plan_week_usd
from almonium_studio.catalog.models import PlanAccount, PlanMeterReading
from almonium_studio.spending.plan_health import is_open, meter_read
from almonium_studio.spending.plan_pause import (
    archived_accounts,
    pause_on_limit,
    seed_priorities,
)

logger = logging.getLogger(__name__)


def _instant(value):
    return datetime.fromisoformat(value) if value else None


class Command(BaseCommand):
    help = (
        "Read every plan account's weekly meter and what the used part of each week cost; "
        "with --record, keep the readings for the pages (the host's timer does this)."
    )

    def add_arguments(self, parser):
        parser.add_argument("--record", action="store_true")

    def handle(self, *args, **options):
        record = options["record"]
        archived = archived_accounts()
        if record:
            # the settings' order is where the dashboard's order of the accounts starts
            seed_priorities(
                "codex",
                [
                    codex_home(home).name
                    for home in settings.CODEX_HOMES
                    if ("codex", codex_home(home).name) not in archived
                ],
            )
            seed_priorities(
                "claude-code",
                [
                    claude_config_dir(path).name
                    for path in settings.CLAUDE_CONFIG_DIRS
                    if ("claude-code", claude_config_dir(path).name) not in archived
                ],
            )
        for home in settings.CODEX_HOMES or [None]:
            account = codex_home(home)
            if ("codex", account.name) in archived:
                continue
            meter = codex_meter(home=account)
            if meter is None:
                self.stdout.write(
                    self.style.WARNING(f"The Codex meter of {account.name} could not be read.")
                )
                continue
            used = int(meter["used_percent"])
            allocation = plan_week_usd("codex", account.name)
            spent = allocation * used / 100
            resets_at = meter["resets_at"]
            resets = datetime.fromtimestamp(resets_at, UTC) if resets_at is not None else None
            reset_note = f"; resets {resets.astimezone():%a %d %b %H:%M %Z}" if resets else ""
            self.stdout.write(
                f"codex ({meter['plan_type']}, {account.name}): {used}% of the week used, "
                f"about ${spent:.2f} of ${allocation:.2f}{reset_note}"
            )
            if record:
                meter_read("codex", account.name, week_percent=used)
                if pause_on_limit("codex", account.name, used):
                    self.stdout.write(f"codex ({account.name}): paused at its limit")
                PlanMeterReading.objects.create(
                    provider="codex",
                    account=account.name,
                    week_percent=used,
                    resets_at=resets,
                    plan_type=meter["plan_type"],
                )
                PlanAccount.objects.update_or_create(
                    provider="codex",
                    account=account.name,
                    defaults={"plan_label": meter["plan_type"] or ""},
                )
        # a line that has a newer model, or a setting that still names an older one
        for sentence in behind(codex_home(home) for home in settings.CODEX_HOMES or [None]):
            self.stdout.write(self.style.ERROR(sentence))
            if record:
                logger.error(sentence)
        # work the switch sends to the API where no key is open to pay for it (ai/switch.py)
        from almonium_studio.ai import switch

        for sentence in switch.keys_missing():
            self.stdout.write(self.style.ERROR(sentence))
            if record:
                logger.error(sentence)
        if record:
            from almonium_studio.spending import api_keys

            kept = api_keys.record_meters()
            if kept:
                self.stdout.write(f"{kept} API key{'s' if kept != 1 else ''}: month's spend read")
        for config_dir in settings.CLAUDE_CONFIG_DIRS or [None]:
            account = claude_config_dir(config_dir)
            if ("claude-code", account.name) in archived:
                continue
            claude = claude_meter(config_dir=account)
            if claude is None:
                self.stdout.write(
                    self.style.WARNING(f"The Claude meter of {account.name} could not be read.")
                )
                continue
            week = claude["week_percent"]
            allocation = plan_week_usd("claude-code", account.name)
            spent = allocation * week / 100
            fable = claude.get("fable_week_percent")
            self.stdout.write(
                f"claude-code ({account.name}): {week}% of the week used by every session of "
                f"the account, about ${spent:.2f} of ${allocation:.2f}"
                + (f"; Fable's own week {fable}%" if fable is not None else "")
            )
            if record:
                meter_read(
                    "claude-code",
                    account.name,
                    week_percent=week,
                    session_percent=claude.get("session_percent"),
                    fable_week_percent=fable,
                )
                if pause_on_limit(
                    "claude-code",
                    account.name,
                    week,
                    session_percent=claude.get("session_percent"),
                ):
                    self.stdout.write(f"claude-code ({account.name}): paused at its limit")
                PlanMeterReading.objects.create(
                    provider="claude-code",
                    account=account.name,
                    week_percent=week,
                    session_percent=claude.get("session_percent"),
                    fable_week_percent=fable,
                    resets_at=_instant(claude.get("week_resets_at")),
                    session_resets_at=_instant(claude.get("session_resets_at")),
                )
                who = claude_account(config_dir=account)
                PlanAccount.objects.update_or_create(
                    provider="claude-code",
                    account=account.name,
                    defaults={
                        key: value
                        for key, value in (
                            ("email", who.get("email")),
                            ("plan_label", who.get("plan")),
                        )
                        if value
                    },
                )
        if "antigravity" in {plan.strip() for plan in settings.AI_PLANS.split(",")}:
            from almonium_studio.ai.antigravity_provider import (
                ACCOUNT,
                antigravity_meter,
            )

            gemini = None if ("antigravity", ACCOUNT) in archived else antigravity_meter()
            if ("antigravity", ACCOUNT) in archived:
                pass
            elif gemini is None:
                self.stdout.write(self.style.WARNING("The Gemini plan's meter could not be read."))
            else:
                week = gemini["week_percent"]
                spent = PLAN_WEEK_USD["antigravity"] * week / 100
                self.stdout.write(
                    f"antigravity ({ACCOUNT}): {week}% of the Gemini models' week used, about "
                    f"${spent:.2f} of ${PLAN_WEEK_USD['antigravity']:.2f}; "
                    f"session {gemini.get('session_percent', 0)}%"
                )
                if record:
                    meter_read(
                        "antigravity",
                        ACCOUNT,
                        week_percent=week,
                        session_percent=gemini.get("session_percent"),
                    )
                    if pause_on_limit(
                        "antigravity",
                        ACCOUNT,
                        week,
                        session_percent=gemini.get("session_percent"),
                    ):
                        self.stdout.write(f"antigravity ({ACCOUNT}): paused at its limit")
                    PlanMeterReading.objects.create(
                        provider="antigravity",
                        account=ACCOUNT,
                        week_percent=week,
                        session_percent=gemini.get("session_percent"),
                        resets_at=gemini.get("week_resets_at"),
                        session_resets_at=gemini.get("session_resets_at"),
                        plan_type="AI Pro",
                    )
                    PlanAccount.objects.get_or_create(
                        provider="antigravity",
                        account=ACCOUNT,
                        defaults={"plan_label": "AI Pro"},
                    )
        from almonium_studio.ai.elevenlabs_meter import (
            ACCOUNT as ELEVENLABS_ACCOUNT,
        )
        from almonium_studio.ai.elevenlabs_meter import (
            elevenlabs_api_key,
            elevenlabs_meter,
        )

        if elevenlabs_api_key():
            eleven = elevenlabs_meter()
            if eleven is None:
                self.stdout.write(self.style.WARNING("The ElevenLabs meter could not be read."))
            else:
                used = eleven["used_percent"]
                resets = eleven["resets_at"]
                reset_note = f"; resets {resets.astimezone():%a %d %b %H:%M %Z}" if resets else ""
                self.stdout.write(
                    f"elevenlabs ({eleven['plan_type'] or 'api'}): {used}% of the month used, "
                    f"{eleven['units_used']:,} of {eleven['units_limit']:,} chars{reset_note}"
                )
                if record:
                    PlanMeterReading.objects.create(
                        provider="elevenlabs",
                        account=ELEVENLABS_ACCOUNT,
                        week_percent=used,
                        units_used=eleven["units_used"],
                        units_limit=eleven["units_limit"],
                        resets_at=resets,
                        plan_type=eleven["plan_type"],
                    )
                    defaults = {
                        key: value
                        for key, value in (
                            ("plan_label", eleven["plan_label"]),
                            ("renews_on", eleven["renews_on"]),
                        )
                        if value
                    }
                    PlanAccount.objects.update_or_create(
                        provider="elevenlabs",
                        account=ELEVENLABS_ACCOUNT,
                        defaults=defaults,
                    )
        # The books a plan held go on once that plan answers. Until 25 December 2026 this
        # asked whether Codex answered, whichever plan had held the book.
        answering = {plan: is_open(plan) for plan in ("codex", "claude-code")} if record else {}
        if any(answering.values()):
            from almonium_studio.jobs.causes import Cause
            from almonium_studio.productions.production import requeue_held

            # paused by the owner or used up: either way the book waits for that plan
            waiting = tuple(
                cause
                for plan, held_by in (
                    ("claude-code", (Cause.CLAUDE_CLOSED, Cause.CLAUDE_USED_UP)),
                    ("codex", (Cause.CODEX_CLOSED, Cause.CODEX_USED_UP)),
                )
                if not answering[plan]
                for cause in held_by
            )
            for run in requeue_held(allowance_only=True, not_held_for=waiting):
                self.stdout.write(f"{run.edition.slug}: started again after the allowance hold")
        if record:
            # a production the janitor closed because its own worker stopped says nothing
            # about the book: it goes on from where it stood, without anyone asking
            from almonium_studio.productions.production import requeue_held

            for run in requeue_held(interrupted_only=True):
                self.stdout.write(f"{run.edition.slug}: started again after its worker stopped")
            # calls that never returned are dated while the day they were lost is still known
            from almonium_studio.jobs.cut_off import mark_cut_off

            if lost := mark_cut_off():
                self.stdout.write(f"{lost} plan call(s) cut off with their worker")
