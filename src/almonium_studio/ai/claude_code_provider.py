from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import time
import uuid
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from django.conf import settings

from almonium_studio.ai.claude_stream import run_stream
from almonium_studio.ai.cli_calls import (
    CallFailed,
    KeyRefused,
    every_account_paused,
    fits_schema,
    let_go_of_the_database,
    on_open_account,
)
from almonium_studio.ai.fluency_stream import draft_feedback
from almonium_studio.ai.pricing import KEY_ACCOUNT_PREFIX
from almonium_studio.ai.protected import purchase

# The CLI writes every prompt to a one-hour cache and charges that write above the input
# price. A request here is one chapter under one prompt: almost nothing is ever read back
# (a tenth of the input on 102 audit calls), so the cache only costs. With it off the same
# Opus call came to USD 0.045 instead of USD 0.070.
# A caller whose every request repeats one long set of instructions is the other case: the
# dictionary's writers read nineteen thousand tokens back from the cache on each word, a third
# of what the word would cost without it. Such a request says ``prompt_cache`` and keeps it.
UNCACHED = {**os.environ, "DISABLE_PROMPT_CACHING": "1"}
# The operating system lets one argument be 131,072 bytes. Instructions longer than this go
# to the CLI in a file: the subjects' writer is sent the lists it answers from, a quarter of
# a megabyte, the same for every book (extras/book_subjects.py).
LONGEST_INSTRUCTIONS = 100_000

EVERY_ACCOUNT_PAUSED = every_account_paused("Claude")

_LIVE_ENTRY_ORDER = (
    "For live display, start each lexeme with its lemma and part of speech, then emit its senses "
    "before the other fields. Start each sense with its definition, followed by its example. "
    "This changes only the property order. Apply every dictionary rule and include the same fields."
)

# The keywords that speak of one type of value. A schema that lets a value be a string or a
# number in one place ("type": ["string", "integer"]) is refused by the CLI's validator where
# it runs strict: "use allowUnionTypes" (the Oracle host, 3 December 2026, on the dictionary's
# entry schema; the same version of the CLI took it on the owner's machine). Such a place is
# rewritten as a choice between whole schemas of one type each, which says the same.
_ONLY_FOR = {
    "string": {"pattern", "minLength", "maxLength", "format"},
    "number": {"minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf"},
    "array": {"items", "prefixItems", "minItems", "maxItems", "uniqueItems", "contains"},
    "object": {
        "properties",
        "required",
        "additionalProperties",
        "patternProperties",
        "minProperties",
        "maxProperties",
        "propertyNames",
    },
}
_TYPED = set().union(*_ONLY_FOR.values())


def _one_type_each(node: Any) -> Any:
    """``node`` with every union of types other than "or null" turned into ``anyOf``."""

    if isinstance(node, list):
        return [_one_type_each(item) for item in node]
    if not isinstance(node, dict):
        return node
    node = {key: _one_type_each(value) for key, value in node.items()}
    types = node.get("type")
    if not isinstance(types, list) or len([t for t in types if t != "null"]) < 2:
        return node
    shared = {key: value for key, value in node.items() if key != "type" and key not in _TYPED}
    choices = []
    for one in types:
        family = "number" if one == "integer" else one
        own = {key: node[key] for key in _ONLY_FOR.get(family, ()) if key in node}
        choices.append({"type": one, **own})
    return {**shared, "anyOf": choices}


_METERS = {
    "session_percent": r"Current session: (\d+)% used",
    "week_percent": r"Current week \(all models\): (\d+)% used",
    "fable_week_percent": r"Current week \(Fable\): (\d+)% used",
}
# "resets Oct 29, 4am (Europe/Kyiv)" or "resets Oct 26, 4:20am (Europe/Kyiv)": the screen's
# own words, in the zone it names. A screen without the time or the zone gives no reset.
_RESETS = {
    "session_resets_at": (
        r"Current session: .*?resets ([A-Z][a-z]{2} \d{1,2}, [\d:]+[ap]m) \(([^)]+)\)"
    ),
    "week_resets_at": (
        r"Current week \(all models\): .*?resets ([A-Z][a-z]{2} \d{1,2}, [\d:]+[ap]m) \(([^)]+)\)"
    ),
}


def _reset_time(when: str, zone: str, now: datetime | None = None) -> str | None:
    """The screen's "Oct 29, 4am" in its zone as an ISO instant; the year is the one that
    puts the moment in the coming year, never more than a few days back."""

    try:
        tz = ZoneInfo(zone)
    except Exception:
        return None
    now = now or datetime.now(tz)
    for fmt in ("%b %d, %I:%M%p", "%b %d, %I%p"):
        try:
            naive = datetime.strptime(f"{when}", fmt)
        except ValueError:
            continue
        moment = naive.replace(year=now.year, tzinfo=tz)
        if (now - moment).days > 7:
            moment = moment.replace(year=now.year + 1)
        return moment.isoformat()
    return None


def claude_account(
    *,
    config_dir: str | Path | None = None,
    binary: str | None = None,
    runner: Callable[..., Any] = subprocess.run,
) -> dict[str, str]:
    """Who the account is, as ``claude auth status`` says: email and subscription; {} if unknown."""

    try:
        completed = runner(
            [binary or settings.CLAUDE_CODE_BINARY, "auth", "status"],
            capture_output=True,
            text=True,
            timeout=60,
            env={**os.environ, "CLAUDE_CONFIG_DIR": str(claude_config_dir(config_dir))},
        )
        status = json.loads(completed.stdout)
    except Exception:
        return {}
    return {
        key: str(status[source])
        for key, source in (("email", "email"), ("plan", "subscriptionType"))
        if status.get(source)
    }


def claude_config_dir(config_dir: str | Path | None = None) -> Path:
    """The directory that holds a Claude Code account: its login and settings.

    The CLI reads it from ``CLAUDE_CONFIG_DIR`` and falls back to ``~/.claude``, so a second
    account is a second directory, and a worker started with it set works on that account.
    """

    return Path(config_dir or os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


def configured_accounts() -> list[Path]:
    """The accounts the settings name, in the order a call tries them; else the worker's own."""

    return [claude_config_dir(path) for path in settings.CLAUDE_CONFIG_DIRS] or [
        claude_config_dir()
    ]


def claude_meter(
    *,
    config_dir: str | Path | None = None,
    binary: str | None = None,
    runner: Callable[..., Any] = subprocess.run,
) -> dict[str, int] | None:
    """An account's meters as the CLI's /usage screen shows them, or None when unreadable.

    Whole percent of the five-hour session, of the week for all models, and of the week for
    Fable, which is metered apart. Asking costs no tokens. The meters are the account's:
    every Claude Code session on it moves them, so a reading before and after a job
    measures that job only if nothing else ran.
    """

    workdir = Path(tempfile.gettempdir()) / "almonium-claude-code-empty"
    workdir.mkdir(parents=True, exist_ok=True)
    try:
        completed = runner(
            [
                binary or settings.CLAUDE_CODE_BINARY,
                "-p",
                "--output-format",
                "json",
                "--no-session-persistence",
                "--strict-mcp-config",
                "--mcp-config",
                '{"mcpServers": {}}',
            ],
            input="/usage",
            capture_output=True,
            text=True,
            timeout=120,
            cwd=workdir,
            env={**os.environ, "CLAUDE_CONFIG_DIR": str(claude_config_dir(config_dir))},
        )
        screen = json.loads(completed.stdout)["result"]
    except Exception:  # a meter that cannot be read must never fail the run it surrounds
        return None
    found = {name: re.search(pattern, screen) for name, pattern in _METERS.items()}
    if not found["week_percent"]:
        return None
    meter: dict[str, Any] = {name: int(match.group(1)) for name, match in found.items() if match}
    for name, pattern in _RESETS.items():
        match = re.search(pattern, screen)
        instant = _reset_time(match.group(1), match.group(2)) if match else None
        if instant:
            meter[name] = instant
    return meter


class ClaudeCodeProvider:
    """Run a Responses-shaped request through the Claude Code CLI on the owner's subscription.

    One headless ``claude -p`` call per request: a fresh session with no tools,
    no MCP servers and no project context, so the input is the prompt alone.
    A request that carries ``images`` (file paths) is the one exception: the
    session gets the Read tool and those files' directories, and nothing else,
    because the CLI has no other way to be shown a picture.
    It takes the same request body the OpenAI provider takes and returns a body
    of the same shape, so the jobs that call ``respond`` need no other change.

    The CLI needs the owner's login, so this runs only where that login is: a
    worker or management command on the owner's machine, never the deployed
    worker. Editions produced this way reach other environments as promotion
    bundles, like any other edition. There is no Batch service behind it.
    """

    name = "claude-code"

    def __init__(
        self,
        *,
        model: str | None = None,
        plan_only: bool = False,
        binary: str | None = None,
        timeout_seconds: float | None = None,
        runner: Callable[..., Any] = subprocess.run,
        pause: Callable[[float], None] | None = time.sleep,
        accounts: Callable[[], list[Path]] = configured_accounts,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.plan_only = plan_only
        self.model = model or settings.CLAUDE_CODE_MODEL
        # Which accounts a call may use, asked afresh for every call: the owner pauses one on
        # the dashboard and the next call goes to the next (spending/plan_pause.py).
        self.accounts = accounts
        self.clock = clock
        self.binary = binary or settings.CLAUDE_CODE_BINARY
        self.timeout_seconds = timeout_seconds or settings.CLAUDE_CODE_TIMEOUT_SECONDS
        self.runner = runner
        self.pause = pause
        # An empty directory: the CLI loads CLAUDE.md, memory and project
        # settings from where it runs, and none of that belongs in a request.
        self.workdir = Path(tempfile.gettempdir()) / "almonium-claude-code-empty"
        self.workdir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _key_of(account: Path | None) -> dict[str, str]:
        """The key of an account the owner added as an API key (spending/api_keys.py)."""

        if account is None or not account.name.startswith(KEY_ACCOUNT_PREFIX):
            return {}
        from almonium_studio.spending import api_keys

        return api_keys.environment("claude-code", account.name)

    @staticmethod
    def _count_on_key(account: Path | None, result: dict[str, Any] | None) -> None:
        """Add what the call cost to the key's month: the provider keeps no meter to read."""

        if account is None or not result or not account.name.startswith(KEY_ACCOUNT_PREFIX):
            return
        from almonium_studio.spending import api_keys

        api_keys.record_spend("claude-code", account.name, result.get("total_cost_usd"))

    @staticmethod
    def _hand_over_if_key_refused(account: Path | None, said: str) -> None:
        """A key out of credit or not accepted is paused, and the call goes to the next account."""

        if account is None or not account.name.startswith(KEY_ACCOUNT_PREFIX):
            return
        from almonium_studio.spending import api_keys, plan_pause

        if not api_keys.REFUSED.search(said):
            return
        plan_pause.pause("claude-code", account.name, note=api_keys.REFUSED_NOTE)
        raise KeyRefused(f"the key {account.name} was refused: {said[:200]}")

    @staticmethod
    def _cli_schema(schema: dict[str, Any], *, preview: bool = False) -> str:
        """The CLI validates draft-07 shapes: no ``$schema`` and ``definitions`` for ``$defs``."""

        converted = _one_type_each(dict(schema))
        converted.pop("$schema", None)
        if "$defs" in converted:
            converted["definitions"] = converted.pop("$defs")
        if preview:
            lexeme = converted.get("definitions", {}).get("lexeme", {})
            if properties := lexeme.get("properties"):
                # Put learner-facing text first while keeping the same validation schema.
                first = {
                    key: properties[key] for key in ("lemma", "pos", "senses") if key in properties
                }
                lexeme["properties"] = {**first, **properties}
        return json.dumps(converted, ensure_ascii=False).replace("#/$defs/", "#/definitions/")

    @purchase
    def respond(self, body: dict[str, Any], *, preview=None) -> dict[str, Any]:
        """One request on the first open account, tried once more if the CLI fails in passing.

        An account whose allowance is used up hands the request to the next open one; with
        none left the call raises ``AllowanceUsedUp``, which holds the book without a start.
        """

        from almonium_studio.jobs.cut_off import in_flight
        from almonium_studio.spending import budgets
        from almonium_studio.spending.plan_health import scope_of

        budgets.check("claude-code")  # the owner's monthly cap, before any account is asked
        with in_flight("claude-code", body):
            return on_open_account(
                "Claude",
                self.accounts(),
                lambda account: self._ask(body, account, preview=preview),
                scope=scope_of(self.model),
                pause=self.pause,
                clock=self.clock,
            )

    def _ask(
        self, body: dict[str, Any], account: Path | None = None, *, preview=None
    ) -> dict[str, Any]:
        text_format = (body.get("text") or {}).get("format") or {}
        schema = text_format.get("schema")
        if not schema:
            raise ValueError("Claude Code requests need a JSON schema for the output")
        effort = (body.get("reasoning") or {}).get("effort", "medium")
        # The prompt goes in on standard input: a chapter's worth of findings with their
        # blocks is longer than the operating system lets a single argument be.
        images = [str(Path(image)) for image in body.get("images") or []]
        # ``tools: [{"type": "web_search"}]``, as the Responses API writes it and the Codex
        # adapter reads it: the one tool besides reading a picture a call here may be given.
        # The CLI asks leave for it, and nobody is there to give it, so it is allowed by name.
        search = any(tool.get("type") == "web_search" for tool in body.get("tools") or [])
        tools = [*(["Read"] if images else []), *(["WebSearch"] if search else [])]
        prompt = body["input"]
        if images:
            listed = "\n".join(images)
            prompt = (
                "Read each of these image files with the Read tool before you answer, "
                f"in this order:\n{listed}\n\n{prompt}"
            )
        instructions = body["instructions"] + (
            "\n\n" + _LIVE_ENTRY_ORDER
            if preview is not None and not body.get("learner_text")
            else ""
        )
        rules = None
        if len(instructions.encode("utf-8")) > LONGEST_INSTRUCTIONS:
            with tempfile.NamedTemporaryFile(
                "w", encoding="utf-8", prefix="instructions-", suffix=".txt", delete=False
            ) as stream:
                stream.write(instructions)
                rules = stream.name
        command = [
            self.binary,
            "-p",
            "--model",
            self.model,
            "--effort",
            effort,
            "--tools",
            ",".join(tools),
            *(["--allowedTools", "WebSearch"] if search else []),
            *(
                ["--add-dir", *sorted({str(Path(image).parent) for image in images})]
                if images
                else []
            ),
            *(["--system-prompt-file", rules] if rules else ["--system-prompt", instructions]),
            "--json-schema",
            self._cli_schema(schema, preview=preview is not None),
            "--output-format",
            "json",
            "--no-session-persistence",
            "--strict-mcp-config",
            "--mcp-config",
            '{"mcpServers": {}}',
        ]
        runner = self.runner if preview is None else run_stream
        environment = os.environ if body.get("prompt_cache") else UNCACHED
        if self.plan_only:
            environment = {
                k: v
                for k, v in environment.items()
                if k
                not in {
                    "ANTHROPIC_API_KEY",
                    "ANTHROPIC_AUTH_TOKEN",
                    "ANTHROPIC_BASE_URL",
                    "CLAUDE_CODE_USE_BEDROCK",
                    "CLAUDE_CODE_USE_VERTEX",
                    "CLAUDE_CODE_USE_FOUNDRY",
                }
            }
        try:
            key = self._key_of(account)
            let_go_of_the_database()
            completed = runner(
                command,
                input=prompt,
                **(
                    {"capture_output": True, "text": True}
                    if preview is None
                    else {
                        "preview": preview,
                        **({"parse": draft_feedback} if body.get("learner_text") else {}),
                    }
                ),
                timeout=self.timeout_seconds,
                cwd=self.workdir,
                env={
                    **environment,
                    "CLAUDE_CONFIG_DIR": str(account or claude_config_dir()),
                    **key,
                },
            )
        finally:
            if rules:
                Path(rules).unlink(missing_ok=True)
        try:
            result = json.loads(completed.stdout)
        except json.JSONDecodeError as error:
            result = None
            if completed.returncode == 0:
                raise RuntimeError("Claude Code returned output that is not JSON") from error
        self._count_on_key(account, result)
        if completed.returncode != 0 or (result or {}).get("is_error"):
            said = (result or {}).get("result") or completed.stderr or completed.stdout or ""
            self._hand_over_if_key_refused(account, str(said))
            if completed.returncode != 0:
                # A warning on stderr can accompany a weekly refusal in the JSON result.
                detail = str(said).strip()[-500:]
                raise RuntimeError(f"Claude Code exited with {completed.returncode}: {detail}")
        usage = result.get("usage") or {}
        cache_read = usage.get("cache_read_input_tokens") or 0
        cache_write = usage.get("cache_creation_input_tokens") or 0
        thinking = (usage.get("output_tokens_details") or {}).get("thinking_tokens") or 0
        spent = {
            # Responses usage counts cached tokens inside input_tokens; the CLI
            # reports them apart, so they are added back here.
            "usage": {
                "input_tokens": (usage.get("input_tokens") or 0) + cache_read + cache_write,
                "output_tokens": usage.get("output_tokens") or 0,
                "input_tokens_details": {"cached_tokens": cache_read},
                "output_tokens_details": {"reasoning_tokens": thinking},
            },
            "claude_code": {
                "duration_ms": result.get("duration_ms"),
                "api_equivalent_cost_usd": result.get("total_cost_usd"),
            },
        }
        try:
            if result.get("is_error"):
                raise RuntimeError(
                    f"Claude Code reported an error: {str(result.get('result'))[:500]}"
                )
            structured = result.get("structured_output")
            if structured is None:
                raise RuntimeError("Claude Code returned no structured output")
            fits_schema(structured, schema)
        except RuntimeError as failure:
            # the call was paid for whether or not its answer can be used
            raise CallFailed(
                str(failure), spent if result.get("total_cost_usd") else None
            ) from failure
        return {
            "id": result.get("session_id") or f"claude-code-{uuid.uuid4()}",
            "model": self.model,
            # the CLI answered in full or raised above; callers shaped for the API ask
            "status": "completed",
            "output": [
                {
                    "type": "message",
                    "content": [
                        {
                            "type": "output_text",
                            "text": json.dumps(structured, ensure_ascii=False),
                        }
                    ],
                }
            ],
            **spent,
        }

    def submit(self, requests, *, metadata):  # noqa: ARG002
        raise NotImplementedError("Claude Code has no Batch service; run requests directly")

    def retrieve(self, batch_id):  # noqa: ARG002
        raise NotImplementedError("Claude Code has no Batch service; run requests directly")

    def cancel(self, batch_id):  # noqa: ARG002
        raise NotImplementedError("Claude Code has no Batch service; run requests directly")

    def output_lines(self, output_file_id):  # noqa: ARG002
        raise NotImplementedError("Claude Code has no Batch service; run requests directly")
