from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from almonium_studio.ai.codex_provider import CodexProvider, codex_meter

BODY = {
    "model": "gpt-6.1-sol",
    "instructions": "You are an editor.",
    "input": '{"blocks": []}',
    "reasoning": {"effort": "high"},
    "text": {"format": {"type": "json_schema", "name": "review", "schema": {"type": "object"}}},
}


def events(*items):
    return "\n".join(json.dumps(item) for item in items)


def answer(text='{"issues": [], "assessment": "ok"}'):
    return events(
        {"type": "thread.started"},
        {"type": "item.completed", "item": {"type": "agent_message", "text": text}},
        {
            "type": "turn.completed",
            "usage": {
                "input_tokens": 15000,
                "cached_input_tokens": 12000,
                "output_tokens": 900,
                "reasoning_output_tokens": 300,
            },
        },
    )


def provider_with(stdout="", stderr=""):
    calls = []

    def runner(command, **kwargs):
        schema_path = Path(command[command.index("--output-schema") + 1])
        calls.append((command, kwargs, json.loads(schema_path.read_text())))
        return SimpleNamespace(returncode=0, stdout=stdout, stderr=stderr)

    provider = CodexProvider(binary="codex", timeout_seconds=5, runner=runner, pause=lambda _: None)
    return provider, calls


def test_respond_returns_a_responses_shaped_body():
    provider, _ = provider_with(stdout=answer())

    body = provider.respond(BODY)

    assert json.loads(body["output"][0]["content"][0]["text"]) == {"issues": [], "assessment": "ok"}
    assert body["status"] == "completed"
    assert body["usage"] == {
        "input_tokens": 15000,
        "output_tokens": 900,
        "input_tokens_details": {"cached_tokens": 12000},
        "output_tokens_details": {"reasoning_tokens": 300},
    }


def test_respond_runs_an_ephemeral_read_only_session_with_the_prompt_on_stdin():
    provider, calls = provider_with(stdout=answer())

    provider.respond(BODY)

    command, kwargs, schema = calls[0]
    assert command[:4] == ["codex", "exec", "-m", "gpt-6.1-sol"]
    assert "--ephemeral" in command and command[command.index("--sandbox") + 1] == "read-only"
    assert "mcp_servers={}" in command and "model_reasoning_effort=high" in command
    # the prompt is read from standard input, and the schema file is gone afterwards
    assert command[-1] == "-"
    assert kwargs["input"].startswith("You are an editor.") and '{"blocks": []}' in kwargs["input"]
    assert schema == {"type": "object"}
    assert not Path(command[command.index("--output-schema") + 1]).exists()
    assert kwargs["cwd"] == provider.workdir


@pytest.mark.parametrize(
    ("stdout", "message"),
    [
        (events({"type": "error", "message": "You have hit your usage limit."}), "usage limit"),
        (answer(text="not json"), "not JSON"),
        ("", "no answer"),
    ],
)
def test_failures_raise_so_the_step_is_recorded_as_failed(stdout, message):
    provider, _ = provider_with(stdout=stdout)

    with pytest.raises(RuntimeError, match=message):
        provider.respond(BODY)


def test_a_request_without_a_schema_is_refused():
    provider, _ = provider_with(stdout=answer())

    with pytest.raises(ValueError, match="JSON schema"):
        provider.respond({**BODY, "text": {}})


def fake_usage_cli(tmp_path, response):
    """A stdio server that checks the account and accepts only usage requests."""

    account = tmp_path / "codex-family"
    cli = tmp_path / "codex"
    cli.write_text(
        f"#!{sys.executable}\n"
        "import json, os, sys\n"
        "assert sys.argv[1:] == ['-c', 'mcp_servers={}', 'app-server', '--listen', 'stdio://']\n"
        f"assert os.environ['CODEX_HOME'] == {str(account)!r}\n"
        "initialize = json.loads(input())\n"
        "assert initialize['method'] == 'initialize'\n"
        "assert initialize['params']['clientInfo']['name'] == 'almonium-studio'\n"
        "print(json.dumps({'id': initialize['id'], 'result': {'userAgent': 'test'}}), flush=True)\n"
        "assert json.loads(input()) == {'method': 'initialized'}\n"
        "usage = json.loads(input())\n"
        "assert usage['method'] == 'account/rateLimits/read'\n"
        "print(json.dumps({'method': 'account/rateLimits/updated'}), flush=True)\n"
        f"print(json.dumps({{'id': usage['id'], **{response!r}}}), flush=True)\n"
        "assert not sys.stdin.read()\n"
    )
    cli.chmod(0o755)
    return account, cli


WEEKLY = {"usedPercent": 100, "windowDurationMins": 10080, "resetsAt": 1791734040}
SESSION = {"usedPercent": 5, "windowDurationMins": 300, "resetsAt": 1791730000}


@pytest.mark.parametrize("primary, secondary", [(WEEKLY, None), (SESSION, WEEKLY)])
def test_the_meter_reads_exhausted_weekly_quota_without_a_turn(tmp_path, primary, secondary):
    response = {
        "result": {"rateLimits": {"primary": primary, "secondary": secondary, "planType": "plus"}}
    }
    account, cli = fake_usage_cli(tmp_path, response)

    assert codex_meter(home=account, binary=str(cli)) == {
        "used_percent": 100,
        "window_minutes": 10080,
        "resets_at": WEEKLY["resetsAt"],
        "plan_type": "plus",
    }
    assert not (account / "sessions").exists()


@pytest.mark.django_db
def test_plan_meter_records_exhausted_codex_even_without_a_reset_time(
    tmp_path, settings, monkeypatch
):
    from io import StringIO

    from django.core.management import call_command

    from almonium_studio.catalog.models import PlanMeterReading

    weekly = {**WEEKLY, "resetsAt": None}
    response = {"result": {"rateLimits": {"primary": SESSION, "secondary": weekly}}}
    account, cli = fake_usage_cli(tmp_path, response)
    settings.CODEX_HOMES = [str(account)]
    settings.CODEX_BINARY = str(cli)
    settings.AI_PLANS = ""
    settings.ELEVENLABS_API_KEY = ""
    settings.LEXICON_CHECKOUT_DIR = ""
    monkeypatch.setattr(
        "almonium_studio.catalog.management.commands.plan_meter.claude_meter",
        lambda **kwargs: None,
    )

    out = StringIO()
    call_command("plan_meter", "--record", stdout=out)

    reading = PlanMeterReading.objects.get(provider="codex", account="codex-family")
    assert reading.week_percent == 100
    assert reading.resets_at is None
    assert "100% of the week used" in out.getvalue()


@pytest.mark.parametrize(
    "response",
    [
        {"error": {"code": -32600, "message": "ChatGPT authentication required"}},
        {"result": {"rateLimits": {"primary": SESSION, "secondary": None}}},
    ],
)
def test_no_weekly_usage_leaves_the_meter_unreadable(tmp_path, response):
    account, cli = fake_usage_cli(tmp_path, response)
    assert codex_meter(home=account, binary=str(cli)) is None


def test_a_missing_cli_leaves_the_meter_unreadable(tmp_path):
    assert codex_meter(home=tmp_path, binary=str(tmp_path / "missing")) is None


def test_a_call_that_fails_in_passing_is_tried_once_more():
    outputs = ["", answer()]
    pauses = []
    provider = CodexProvider(
        binary="codex",
        timeout_seconds=5,
        runner=lambda command, **kwargs: SimpleNamespace(
            returncode=0, stdout=outputs.pop(0), stderr=""
        ),
        pause=pauses.append,
    )

    assert provider.respond(BODY)["status"] == "completed"
    assert outputs == [] and len(pauses) == 1


def test_a_timeout_is_not_tried_again_in_the_same_call():
    """The CLI was killed, but the model may have finished and the plan paid: asking again
    pays twice for the slowest call of the book. The window fails and is resumed later."""

    import subprocess

    from almonium_studio.ai.cli_calls import CallFailed

    calls = []

    def runner(command, **kwargs):
        calls.append(command)
        raise subprocess.TimeoutExpired(command, 5)

    provider = CodexProvider(binary="codex", timeout_seconds=5, runner=runner, pause=lambda _: None)

    with pytest.raises(CallFailed, match="not asked again"):
        provider.respond(BODY)
    assert len(calls) == 1


def test_a_plan_whose_allowance_is_used_up_is_not_asked_again():
    provider, calls = provider_with(
        stdout=events({"type": "error", "message": "You have hit your usage limit."})
    )

    with pytest.raises(RuntimeError, match="usage limit"):
        provider.respond(BODY)
    assert len(calls) == 1


def test_an_answer_that_breaks_the_schema_is_asked_for_again_and_never_quoted():
    schema = {
        "type": "object",
        "properties": {"quote": {"type": "string", "maxLength": 5}},
        "required": ["quote"],
    }
    body = {**BODY, "text": {"format": {"type": "json_schema", "name": "x", "schema": schema}}}
    outputs = [answer(text='{"quote": "a secret sentence"}'), answer(text='{"quote": "short"}')]
    provider = CodexProvider(
        binary="codex",
        timeout_seconds=5,
        runner=lambda command, **kwargs: SimpleNamespace(
            returncode=0, stdout=outputs.pop(0), stderr=""
        ),
        pause=lambda _: None,
    )

    assert provider.respond(body)["status"] == "completed"
    assert outputs == []

    always_long, _ = provider_with(stdout=answer(text='{"quote": "a secret sentence"}'))
    with pytest.raises(RuntimeError, match=r"quote \(maxLength\)") as failure:
        always_long.respond(body)
    assert "secret" not in str(failure.value)


def test_a_failed_call_that_used_tokens_is_counted_with_the_one_that_answered():
    outputs = [answer(text="not json"), answer()]
    provider = CodexProvider(
        binary="codex",
        timeout_seconds=5,
        runner=lambda command, **kwargs: SimpleNamespace(
            returncode=0, stdout=outputs.pop(0), stderr=""
        ),
        pause=lambda _: None,
    )

    usage = provider.respond(BODY)["usage"]

    # two turns were paid for: the one whose answer could not be used, and the good one
    assert usage["input_tokens"] == 30000 and usage["output_tokens"] == 1800
    assert usage["input_tokens_details"]["cached_tokens"] == 24000


def test_a_call_that_fails_twice_says_what_both_attempts_used():
    from almonium_studio.ai.cli_calls import spent_by

    provider, calls = provider_with(stdout=answer(text="not json"))

    with pytest.raises(RuntimeError, match="not JSON") as failure:
        provider.respond(BODY)

    assert len(calls) == 2
    assert spent_by(failure.value)["usage"]["output_tokens"] == 1800


def test_a_usage_limit_refusal_is_an_allowance_used_up_error():
    from almonium_studio.ai.cli_calls import AllowanceUsedUp

    provider, calls = provider_with(
        stdout=events(
            {"type": "thread.started"},
            {
                "type": "error",
                "message": (
                    "You’ve hit your usage limit. Visit https://chatgpt.com/settings/usage to "
                    "purchase more credits or try again at Oct 30th, 2026 7:43 PM."
                ),
            },
            {"type": "turn.failed"},
        )
    )

    with pytest.raises(AllowanceUsedUp) as refused:
        provider.respond(BODY)

    # refused once: a second call would be refused the same way
    assert len(calls) == 1
    assert refused.value.until == "Oct 30th, 2026 7:43 PM"


def test_a_codex_account_out_of_allowance_hands_the_call_to_the_next_open_one():
    refusal = events(
        {"type": "thread.started"},
        {"type": "error", "message": "You've hit your usage limit. Try again at Nov 6th."},
        {"type": "turn.failed"},
    )
    asked = []

    def runner(command, **kwargs):
        home = kwargs["env"]["CODEX_HOME"]
        asked.append(home)
        stdout = refusal if home == "/h/.codex" else answer()
        return SimpleNamespace(returncode=0, stdout=stdout, stderr="")

    provider = CodexProvider(
        binary="codex",
        timeout_seconds=5,
        runner=runner,
        pause=lambda _: None,
        accounts=lambda: [Path("/h/.codex"), Path("/h/.codex-2")],
    )

    assert provider.respond(BODY)["status"] == "completed"
    assert asked == ["/h/.codex", "/h/.codex-2"]
    # the refusing account rests; the next call goes straight to the other
    asked.clear()
    provider.respond(BODY)
    assert asked == ["/h/.codex-2"]


def test_with_every_codex_account_paused_the_call_holds_its_book():
    from almonium_studio.ai.cli_calls import AllowanceUsedUp
    from almonium_studio.ai.codex_provider import EVERY_ACCOUNT_PAUSED

    provider = CodexProvider(binary="codex", runner=lambda *a, **k: None, accounts=lambda: [])

    with pytest.raises(AllowanceUsedUp, match=EVERY_ACCOUNT_PAUSED):
        provider.respond(BODY)


def test_a_request_for_prose_with_web_search_has_no_schema_and_may_look_things_up():
    calls = []

    def runner(command, **kwargs):
        calls.append((command, kwargs))
        return SimpleNamespace(returncode=0, stdout=answer(text="1. lexeme 1: fine"), stderr="")

    provider = CodexProvider(binary="codex", timeout_seconds=5, runner=runner, pause=lambda _: None)

    body = provider.respond(
        {
            **BODY,
            "instructions": "",
            "text": {"format": {"type": "text"}},
            "tools": [{"type": "web_search"}],
        }
    )

    command, kwargs = calls[0]
    assert body["output"][0]["content"][0]["text"] == "1. lexeme 1: fine"
    assert "--output-schema" not in command and 'web_search="live"' in command
    assert kwargs["input"].startswith("Do not run commands or read files. Look up on the web")


def test_no_step_searches_the_web_unless_its_request_asks():
    provider, calls = provider_with(stdout=answer())

    provider.respond(BODY)

    assert 'web_search="live"' not in calls[0][0]
    assert "answer from the material below" in calls[0][1]["input"]
