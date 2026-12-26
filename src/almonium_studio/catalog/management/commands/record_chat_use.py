import json
import sys

from django.core.management.base import BaseCommand, CommandError

from almonium_studio.spending import chat_use


class Command(BaseCommand):
    help = (
        "Keep the owner's own chats on the plan accounts, as a machine's session logs count "
        "them. One JSON object on standard input: "
        '{"machine": "yoga", "since": "2026-12-11T00:00:00+00:00", "rows": [{"provider": '
        '"claude-code", "account": ".claude", "hour": "2026-12-24T17:00:00+00:00", "model": '
        '"claude-fable-5-2", "replies": 12, "input_tokens": 0, "cached_input_tokens": 0, '
        '"cache_write_tokens": 0, "cache_write_hour_tokens": 0, "output_tokens": 0}]}. '
        "The rows replace what that machine sent before for the hours since `since`; "
        "./chat-use-for-production sends them."
    )

    def handle(self, *args, **options):
        try:
            payload = json.loads(sys.stdin.read())
        except ValueError as error:
            raise CommandError(f"Not JSON: {error}") from error
        try:
            kept = chat_use.record(payload)
        except chat_use.Refused as error:
            raise CommandError(str(error)) from error
        self.stdout.write(f"{kept} hours of chats kept for {payload['machine']}")
