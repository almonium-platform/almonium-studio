import json
import sys

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from almonium_studio.spending import chat_use, job_use


class Command(BaseCommand):
    help = (
        "Keep what another machine drew from the plan accounts: the owner's chats, as its "
        "session logs count them, and its own Studio's jobs, as its ledger does. One JSON "
        'object on standard input: {"machine": "yoga", "since": "2026-12-11T00:00:00+00:00", '
        '"chats": [{"provider": "claude-code", "account": ".claude", "hour": '
        '"2026-12-24T17:00:00+00:00", "model": "claude-fable-5-2", "replies": 12, '
        '"input_tokens": 0, "cached_input_tokens": 0, "cache_write_tokens": 0, '
        '"cache_write_hour_tokens": 0, "output_tokens": 0}], "jobs": [{"provider": '
        '"claude-code", "account": "claude-family", "hour": "2026-12-24T17:00:00+00:00", '
        '"purpose": "lexicon_entry", "model": "claude-opus-5-6", "calls": 40, '
        '"input_tokens": 0, "cached_input_tokens": 0, "output_tokens": 0, "plan_usd": '
        '"0.05"}]}. Each list replaces what that machine sent before for the hours since '
        "`since`; a list left out is left as it was. ./chat-use-for-production sends them."
    )

    def handle(self, *args, **options):
        try:
            payload = json.loads(sys.stdin.read())
        except ValueError as error:
            raise CommandError(f"Not JSON: {error}") from error
        if not isinstance(payload, dict) or not ({"chats", "jobs"} & set(payload)):
            raise CommandError("Send an object with machine, since and chats or jobs.")
        head = {"machine": payload.get("machine"), "since": payload.get("since")}
        kept = []
        try:
            with transaction.atomic():
                if "chats" in payload:
                    hours = chat_use.record({**head, "rows": payload["chats"]})
                    kept.append(f"{hours} hours of chats")
                if "jobs" in payload:
                    hours = job_use.record({**head, "rows": payload["jobs"]})
                    kept.append(f"{hours} hours of jobs")
        except chat_use.Refused as error:
            raise CommandError(str(error)) from error
        self.stdout.write(f"{' and '.join(kept)} kept for {payload['machine']}")
