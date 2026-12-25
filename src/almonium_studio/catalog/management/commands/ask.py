import json
import sys

from django.core.management.base import BaseCommand

from almonium_studio.spending import outside_calls

HELD = 75  # EX_TEMPFAIL: nothing was paid; ask again later


class Command(BaseCommand):
    # Django's system checks import every view and the admin before a command runs: 1.3 GB and
    # 16 seconds for each call, where the call itself needs 100 MB. Twelve entry writers asking
    # at once filled the laptop's memory and swap on 3 December 2026 and it had to be rebooted.
    requires_system_checks = []
    help = (
        "Answer one model request from outside this processor through the AI gateway "
        "(./plan-manage ask < request.json). The request is one JSON object on standard input: "
        '{"seat": "antigravity:gemini-4-carbon:medium" (a seat or a bare model; a codex or '
        'claude-code seat may end in ":search"), "purpose": "lexicon_review_rule", '
        '"caller": "review_v4", '
        '"instructions": "...", "input": "...", "schema": {...} (left out, a codex seat answers '
        'in prose), "salt": "" (to ask the same thing again on purpose), "prompt_cache": true (the '
        "instructions are the same for many requests: have a claude-code seat cache them), "
        '"images": ["/abs/a.jpg"] '
        "(up to eight files a claude-code seat reads before it answers)}. The answer is one JSON "
        'object on the last line of standard output: {"status": "completed", "text", "cached", '
        '"usage", "cost_usd", "plan_account"} with exit 0; {"status": "held", "reason"} with '
        "exit 75 when a cap, a paused account or a plan's limit refused and nothing was paid; "
        '{"status": "failed", "error"} with exit 1.'
    )

    def handle(self, *args, **options):
        try:
            request = json.loads(sys.stdin.read())
            if not isinstance(request, dict):
                raise outside_calls.Refused("A request is one JSON object")
            if request.get("live"):

                def generating():
                    self.stdout.write(json.dumps({"phase": "GENERATING"}))
                    self.stdout.flush()

                def draft(senses):
                    self.stdout.write(json.dumps({"draft": senses}, ensure_ascii=False))
                    self.stdout.flush()

                said = outside_calls.ask(request, started_call=generating, preview=draft)
            else:
                said = outside_calls.ask(request)
        except (json.JSONDecodeError, outside_calls.Refused) as refused:
            said = {"status": "failed", "error": str(refused)[:500]}
        self.stdout.write(json.dumps(said, ensure_ascii=False))
        if said["status"] != "completed":
            sys.exit(HELD if said["status"] == "held" else 1)
