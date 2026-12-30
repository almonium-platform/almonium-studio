from __future__ import annotations

import asyncio
import json
import os
import subprocess
import tempfile
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

from django.conf import settings

from almonium_studio.ai.cli_calls import (
    CallFailed,
    KeyRefused,
    every_account_paused,
    fits_schema,
    let_go_of_the_database,
    on_open_account,
)
from almonium_studio.ai.codex_stream import prime, stream_turn
from almonium_studio.ai.pricing import KEY_ACCOUNT_PREFIX, LIST_COST, has_price, list_cost
from almonium_studio.ai.protected import purchase


def codex_home(home: str | Path | None = None) -> Path:
    """The directory that holds a Codex account: its login, config and session logs.

    The CLI reads it from ``CODEX_HOME`` and falls back to ``~/.codex``, so a second account
    is a second directory, and a worker started with ``CODEX_HOME`` set works on that account.
    """

    return Path(home or os.environ.get("CODEX_HOME") or Path.home() / ".codex")


EVERY_ACCOUNT_PAUSED = every_account_paused("Codex")


def configured_accounts() -> list[Path]:
    """The accounts the settings name, in the order a call tries them; else the worker's own."""

    return [codex_home(home) for home in settings.CODEX_HOMES] or [codex_home()]


def codex_meter(
    *,
    home: str | Path | None = None,
    binary: str | None = None,
) -> dict[str, Any] | None:
    """Read the account's weekly allowance, even when it has no model turns left."""

    try:
        limits = asyncio.run(
            _account_rate_limits(binary or settings.CODEX_BINARY, codex_home(home))
        )
        # Some plans report the five-hour window first, others have only a weekly window.
        for name in ("primary", "secondary"):
            window = limits.get(name) or {}
            duration = window.get("windowDurationMins")
            used = window.get("usedPercent")
            resets = window.get("resetsAt")
            if duration == 7 * 24 * 60 and type(used) is int:
                return {
                    "used_percent": used,
                    "window_minutes": duration,
                    "resets_at": resets if type(resets) is int else None,
                    "plan_type": limits.get("planType") or "",
                }
    except (OSError, ValueError):
        # Leave the previous reading to age when the CLI or its usage service is unavailable.
        pass
    return None


async def _account_rate_limits(binary: str, account: Path) -> dict[str, Any]:
    process = await asyncio.create_subprocess_exec(
        binary,
        "-c",
        "mcp_servers={}",
        "app-server",
        "--listen",
        "stdio://",
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        cwd=tempfile.gettempdir(),
        env={**os.environ, "CODEX_HOME": str(account)},
    )
    stdin, stdout = process.stdin, process.stdout
    assert stdin is not None and stdout is not None

    async def send(method: str, **fields: Any) -> None:
        stdin.write((json.dumps({"method": method, **fields}) + "\n").encode())
        await stdin.drain()

    async def receive(request_id: int) -> dict[str, Any]:
        while line := await stdout.readline():
            message = json.loads(line)
            if message.get("id") == request_id:
                return message.get("result") or {}
        return {}

    try:
        async with asyncio.timeout(30):
            await send(
                "initialize",
                id=0,
                params={"clientInfo": {"name": "almonium-studio", "version": "1"}},
            )
            if not await receive(0):
                return {}
            await send("initialized")
            await send("account/rateLimits/read", id=1)
            result = await receive(1)
            return result.get("rateLimits") or {}
    finally:
        stdin.close()
        try:
            # Drain stdout while the server exits so a pending notification cannot block it.
            await asyncio.wait_for(process.communicate(), timeout=2)
        except TimeoutError:
            if process.returncode is None:
                process.kill()
            await process.wait()


class CodexProvider:
    """Run a Responses-shaped request through the Codex CLI on the owner's ChatGPT plan.

    One ``codex exec`` call per request: an ephemeral session in an empty directory with a
    read-only sandbox and no MCP servers, the prompt on standard input and the output held to
    the request's JSON schema. It takes the body the OpenAI provider takes and returns a body
    of the same shape, so the jobs that call ``respond`` need no other change.

    Like the Claude Code provider, it needs a login that exists only on the owner's machine,
    so it never runs on a deployed worker and has no Batch service behind it. Every call also
    carries the CLI's own instructions, about fifteen thousand input tokens, mostly cached.

    An account may also be an API key the owner added (``spending/api_keys.py``): the same
    CLI and the same call, paid by the call at list price instead of drawn from a week.
    """

    name = "codex"

    def __init__(
        self,
        *,
        binary: str | None = None,
        timeout_seconds: float | None = None,
        runner: Callable[..., Any] = subprocess.run,
        pause: Callable[[float], None] | None = time.sleep,
        accounts: Callable[[], list[Path]] = configured_accounts,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.binary = binary or settings.CODEX_BINARY
        # Which accounts a call may use, asked afresh for every call: the owner pauses one on
        # the dashboard and the next call goes to the next (spending/plan_pause.py).
        self.accounts = accounts
        self.clock = clock
        self.timeout_seconds = timeout_seconds or settings.CODEX_TIMEOUT_SECONDS
        self.runner = runner
        self.pause = pause
        self.workdir = Path(tempfile.gettempdir()) / "almonium-codex-empty"
        self.workdir.mkdir(parents=True, exist_ok=True)

    def prepare_live_session(self, model):
        accounts = self.accounts()
        if accounts and not self._on_key(accounts[0]):
            prime(self.binary, self._environment(accounts[0]), self.workdir, model)
            return True
        return False

    @purchase
    def respond(self, body: dict[str, Any], *, preview=None) -> dict[str, Any]:
        """One request on the first open account, tried once more if the CLI fails in passing.

        Calls are ephemeral and leave no session log, so the meter of whichever account answered
        comes directly from the account usage endpoint (``codex_meter``).
        """

        from almonium_studio.jobs.cut_off import in_flight
        from almonium_studio.spending import budgets

        budgets.check("codex")  # the owner's monthly cap, before any account is asked
        with in_flight("codex", body):
            return on_open_account(
                "Codex",
                self.accounts(),
                lambda account: self._ask(body, account, preview=preview),
                pause=self.pause,
                clock=self.clock,
            )

    @staticmethod
    def _on_key(account: Path | None) -> bool:
        """Whether the account is an API key the owner added (spending/api_keys.py)."""

        return account is not None and account.name.startswith(KEY_ACCOUNT_PREFIX)

    def _environment(self, account: Path | None) -> dict[str, str]:
        """What the CLI is started with: the account's directory and, for a key, the key.

        The CLI signs in with ``CODEX_API_KEY`` where its directory holds no login (tried on
        27 December 2026 with 0.172.0: an empty directory and the key answered; the same key
        as ``OPENAI_API_KEY`` did not). A plan account is never handed a key, whatever the
        worker's own environment holds: its calls are the plan's.
        """

        environment = {k: v for k, v in os.environ.items() if k != "CODEX_API_KEY"}
        environment["CODEX_HOME"] = str(account or codex_home())
        if self._on_key(account):
            from almonium_studio.spending import api_keys

            environment.update(api_keys.environment("codex", account.name))
        return environment

    def _paid_on_key(self, account: Path | None, model: str, usage: dict[str, Any]) -> dict:
        """A key's call at its list price, added to the key's month: the CLI names no price and
        OpenAI keeps no meter a CLI could read."""

        if not self._on_key(account) or not has_price(model):
            return {}
        from almonium_studio.spending import api_keys

        cost = list_cost(
            model,
            input_tokens=usage["input_tokens"],
            cached_input_tokens=usage["input_tokens_details"]["cached_tokens"],
            output_tokens=usage["output_tokens"],
        )
        api_keys.record_spend("codex", account.name, cost)
        return {LIST_COST: str(cost)}

    def _hand_over_if_key_refused(self, account: Path | None, said: str) -> None:
        """A key out of credit or not accepted is paused, and the call goes to the next account."""

        if not self._on_key(account):
            return
        from almonium_studio.spending import api_keys, plan_pause

        if not api_keys.REFUSED.search(said):
            return
        plan_pause.pause("codex", account.name, note=api_keys.REFUSED_NOTE)
        raise KeyRefused(f"the key {account.name} was refused: {said[:200]}")

    def _ask(
        self, body: dict[str, Any], account: Path | None = None, *, preview=None
    ) -> dict[str, Any]:
        text_format = (body.get("text") or {}).get("format") or {}
        schema = text_format.get("schema")
        # The Responses API's own two shapes of answer: held to a schema, or ``{"type": "text"}``
        # for prose, which a caller from outside (spending/outside_calls.py) may ask for.
        prose = text_format.get("type") == "text"
        if not schema and not prose:
            raise ValueError("Codex requests need a JSON schema for the output")
        effort = (body.get("reasoning") or {}).get("effort", "medium")
        # ``tools: [{"type": "web_search"}]``, as the Responses API writes it, lets the model
        # look things up: the dictionary's reader checks a word in the dictionaries of its
        # language. Nothing else is ever allowed, and no other step asks for it.
        search = any(tool.get("type") == "web_search" for tool in body.get("tools") or [])
        how = (
            "Do not run commands or read files. Look up on the web whatever you are not sure of."
            if search
            else "Do not run commands or read files; answer from the material below."
        )
        parts = (body.get("instructions"), how, body["input"])
        prompt = "\n\n".join(part for part in parts if part)
        if (
            preview is not None
            and body.get("learner_text")
            and schema
            and not search
            and not self._on_key(account)
        ):
            let_go_of_the_database()
            text, usage, error = stream_turn(
                self.binary,
                env=self._environment(account),
                cwd=self.workdir,
                timeout=self.timeout_seconds,
                model=body["model"],
                instructions=body["instructions"] + "\n" + how,
                prompt=body["input"],
                effort=effort,
                schema=schema,
                preview=preview,
            )
        else:
            text, usage, error = self._exec(body, account, schema, prose, effort, prompt, search)
        spent = {
            "usage": {
                "input_tokens": usage.get("input_tokens") or 0,
                "output_tokens": usage.get("output_tokens") or 0,
                "input_tokens_details": {"cached_tokens": usage.get("cached_input_tokens") or 0},
                "output_tokens_details": {
                    "reasoning_tokens": usage.get("reasoning_output_tokens") or 0
                },
            }
        }
        if usage:
            spent.update(self._paid_on_key(account, body["model"], spent["usage"]))
        try:
            if not text:
                detail = error or "no answer"
                self._hand_over_if_key_refused(account, detail)
                raise RuntimeError(f"Codex returned no answer: {detail}")
            if not prose:
                try:
                    answer = json.loads(text)
                except json.JSONDecodeError as failure:
                    raise RuntimeError("Codex returned an answer that is not JSON") from failure
                fits_schema(answer, schema)
        except KeyRefused:
            raise
        except RuntimeError as failure:
            # the turn was paid for whether or not its answer can be used
            raise CallFailed(str(failure), spent if usage else None) from failure
        return {
            "id": f"codex-{uuid.uuid4()}",
            "model": body["model"],
            "status": "completed",
            "output": [{"type": "message", "content": [{"type": "output_text", "text": text}]}],
            **spent,
        }

    def _exec(self, body, account, schema, prose, effort, prompt, search):
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".schema.json", dir=tempfile.gettempdir(), delete=False
        ) as stream:
            schema_path = Path(stream.name)
            json.dump(schema or {}, stream, ensure_ascii=False)
        try:
            environment = self._environment(account)
            let_go_of_the_database()
            completed = self.runner(
                [
                    self.binary,
                    "exec",
                    "-m",
                    body["model"],
                    "--skip-git-repo-check",
                    "--ephemeral",
                    "--json",
                    "--sandbox",
                    "read-only",
                    "-c",
                    "mcp_servers={}",
                    "-c",
                    f"model_reasoning_effort={effort}",
                    *(
                        [
                            "-c",
                            "features.shell_tool=false",
                            "-c",
                            "features.unified_exec=false",
                            "-c",
                            "features.apps=false",
                            "-c",
                            "features.plugins=false",
                            "-c",
                            'web_search="disabled"',
                        ]
                        if body.get("learner_text")
                        else []
                    ),
                    *(["-c", 'web_search="live"'] if search else []),
                    *([] if prose else ["--output-schema", str(schema_path)]),
                    # the prompt comes on standard input; an open stdin would make the CLI wait
                    "-",
                ],
                input=prompt,
                capture_output=True,
                text=True,
                timeout=self.timeout_seconds,
                cwd=self.workdir,
                env=environment,
            )
        finally:
            schema_path.unlink(missing_ok=True)

        text, usage, error = "", {}, ""
        for line in (completed.stdout or "").splitlines():
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            kind = event.get("type")
            if (
                kind == "item.completed"
                and (event.get("item") or {}).get("type") == "agent_message"
            ):
                text = event["item"].get("text", "")
            elif kind == "turn.completed":
                usage = event.get("usage") or {}
            elif kind in ("error", "turn.failed") and (
                said := event.get("message") or event.get("error")
            ):
                # the failed turn may say less than the error before it did; keep what was said
                error = str(said)[:500]
        return text, usage, error or (completed.stderr or "").strip()[-500:]

    def submit(self, requests, *, metadata):  # noqa: ARG002
        raise NotImplementedError("Codex has no Batch service here; run requests directly")

    def retrieve(self, batch_id):  # noqa: ARG002
        raise NotImplementedError("Codex has no Batch service here; run requests directly")

    def cancel(self, batch_id):  # noqa: ARG002
        raise NotImplementedError("Codex has no Batch service here; run requests directly")

    def output_lines(self, output_file_id):  # noqa: ARG002
        raise NotImplementedError("Codex has no Batch service here; run requests directly")
