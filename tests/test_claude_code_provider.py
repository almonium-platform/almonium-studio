from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from almonium_studio.ai.claude_code_provider import ClaudeCodeProvider

BODY = {
    "model": "ignored-by-the-cli-provider",
    "instructions": "You are a translator.",
    "input": "Translate this chapter.",
    "reasoning": {"effort": "medium"},
    "text": {
        "format": {
            "type": "json_schema",
            "name": "chapter_translation",
            "schema": {
                "$schema": "https://json-schema.org/draft/2020-12/schema",
                "$defs": {"Block": {"type": "object"}},
                "type": "object",
                "properties": {"blocks": {"type": "array", "items": {"$ref": "#/$defs/Block"}}},
            },
        }
    },
}


def cli_result(**overrides):
    result = {
        "is_error": False,
        "session_id": "session-1",
        "structured_output": {"blocks": [{"block_id": "c1.p1", "text": "Привіт"}]},
        "duration_ms": 1200,
        "total_cost_usd": 0.05,
        "usage": {
            "input_tokens": 2,
            "cache_read_input_tokens": 4000,
            "cache_creation_input_tokens": 100,
            "output_tokens": 700,
            "output_tokens_details": {"thinking_tokens": 300},
        },
    }
    result.update(overrides)
    return result


def provider_with(stdout="", returncode=0, stderr=""):
    calls = []

    def runner(command, **kwargs):
        calls.append((command, kwargs))
        return SimpleNamespace(returncode=returncode, stdout=stdout, stderr=stderr)

    provider = ClaudeCodeProvider(
        model="claude-opus-5-5",
        binary="claude",
        timeout_seconds=5,
        runner=runner,
        pause=lambda _: None,
    )
    return provider, calls


def test_respond_returns_a_responses_shaped_body():
    provider, calls = provider_with(stdout=json.dumps(cli_result()))

    body = provider.respond(BODY)

    text = body["output"][0]["content"][0]["text"]
    # jobs shaped for the API ask whether the answer is complete
    assert body["status"] == "completed"
    assert json.loads(text) == {"blocks": [{"block_id": "c1.p1", "text": "Привіт"}]}
    # cached tokens are counted inside input_tokens, as the Responses API does
    assert body["usage"] == {
        "input_tokens": 4102,
        "output_tokens": 700,
        "input_tokens_details": {"cached_tokens": 4000},
        "output_tokens_details": {"reasoning_tokens": 300},
    }
    assert body["model"] == "claude-opus-5-5"


def test_respond_runs_the_cli_without_tools_servers_or_project_context():
    provider, calls = provider_with(stdout=json.dumps(cli_result()))

    provider.respond(BODY)

    command, kwargs = calls[0]
    # the prompt travels on standard input, so its length is not bounded by an argument's
    assert command[:2] == ["claude", "-p"]
    assert "Translate this chapter." not in command
    assert kwargs["input"] == "Translate this chapter."
    assert command[command.index("--tools") + 1] == ""
    assert command[command.index("--system-prompt") + 1] == "You are a translator."
    assert command[command.index("--effort") + 1] == "medium"
    assert "--strict-mcp-config" in command
    assert kwargs["cwd"] == provider.workdir
    assert list(provider.workdir.iterdir()) == []


def test_instructions_too_long_for_an_argument_go_in_a_file_that_is_gone_afterwards():
    from pathlib import Path

    read = []

    def runner(command, **kwargs):
        path = Path(command[command.index("--system-prompt-file") + 1])
        read.append((path, path.read_text(encoding="utf-8"), "--system-prompt" in command))
        return SimpleNamespace(returncode=0, stdout=json.dumps(cli_result()), stderr="")

    provider = ClaudeCodeProvider(
        model="claude-opus-5-5",
        binary="claude",
        timeout_seconds=5,
        runner=runner,
        pause=lambda _: None,
    )
    rules = "Лісова пісня. " * 9000

    provider.respond({**BODY, "instructions": rules})

    (path, text, also_as_argument) = read[0]
    assert text == rules and not also_as_argument
    assert not path.exists()


def test_a_request_that_may_search_gets_the_web_search_tool_and_leave_to_use_it():
    provider, calls = provider_with(json.dumps(cli_result()))

    provider.respond({**BODY, "tools": [{"type": "web_search"}]})

    command, _ = calls[0]
    assert command[command.index("--tools") + 1] == "WebSearch"
    assert command[command.index("--allowedTools") + 1] == "WebSearch"


def test_a_request_with_images_gets_the_read_tool_their_directories_and_nothing_else(tmp_path):
    first, second = tmp_path / "a" / "sheet.jpg", tmp_path / "b" / "plate.png"
    provider, calls = provider_with(json.dumps(cli_result()))

    provider.respond({**BODY, "images": [str(first), str(second)]})

    command, kwargs = calls[0]
    assert command[command.index("--tools") + 1] == "Read"
    at = command.index("--add-dir")
    assert command[at + 1 : at + 3] == [str(first.parent), str(second.parent)]
    assert command[at + 3] == "--system-prompt"
    # the paths go in ahead of the prompt, in the order the caller numbered them
    assert kwargs["input"].index(str(first)) < kwargs["input"].index(str(second))
    assert kwargs["input"].endswith("Translate this chapter.")


def test_schema_is_converted_to_the_shape_the_cli_validates():
    provider, calls = provider_with(stdout=json.dumps(cli_result()))

    provider.respond(BODY)

    command, _ = calls[0]
    schema = json.loads(command[command.index("--json-schema") + 1])
    assert "$schema" not in schema and "$defs" not in schema
    assert schema["definitions"] == {"Block": {"type": "object"}}
    assert schema["properties"]["blocks"]["items"] == {"$ref": "#/definitions/Block"}


@pytest.mark.parametrize(
    ("stdout", "returncode", "message"),
    [
        ("", 1, "exited with 1"),
        ("not json", 0, "not JSON"),
        (json.dumps(cli_result(is_error=True, result="rate limited")), 0, "reported an error"),
        (json.dumps(cli_result(structured_output=None)), 0, "no structured output"),
    ],
)
def test_failures_raise_so_the_chapter_is_recorded_as_failed(stdout, returncode, message):
    provider, _ = provider_with(stdout=stdout, returncode=returncode, stderr="boom")

    with pytest.raises(RuntimeError, match=message):
        provider.respond(BODY)


def test_a_request_without_a_schema_is_refused():
    provider, _ = provider_with(stdout=json.dumps(cli_result()))

    with pytest.raises(ValueError, match="JSON schema"):
        provider.respond({**BODY, "text": {}})


def test_there_is_no_batch_service():
    provider, _ = provider_with()

    with pytest.raises(NotImplementedError):
        provider.submit([], metadata={})


def test_a_call_that_fails_in_passing_is_tried_once_more():
    results = [
        SimpleNamespace(returncode=1, stdout="", stderr="connection reset"),
        SimpleNamespace(returncode=0, stdout=json.dumps(cli_result()), stderr=""),
    ]
    pauses = []
    provider = ClaudeCodeProvider(
        model="claude-opus-5-5",
        binary="claude",
        timeout_seconds=5,
        runner=lambda command, **kwargs: results.pop(0),
        pause=pauses.append,
    )

    assert provider.respond(BODY)["status"] == "completed"
    assert results == [] and len(pauses) == 1


def test_the_prompt_cache_is_off_because_a_chapter_is_never_read_back():
    provider, calls = provider_with(stdout=json.dumps(cli_result()))

    provider.respond(BODY)

    assert calls[0][1]["env"]["DISABLE_PROMPT_CACHING"] == "1"


def test_the_plan_meters_are_read_from_the_usage_screen():
    from almonium_studio.ai.claude_code_provider import claude_meter

    screen = (
        "Current session: 15% used · resets Oct 6\n"
        "Current week (all models): 41% used · resets Oct 8\n"
        "Current week (Fable): 67% used · resets Oct 8\n"
    )
    asked = []

    def runner(command, **kwargs):
        asked.append((kwargs["input"], kwargs["env"]["CLAUDE_CONFIG_DIR"]))
        return SimpleNamespace(stdout=json.dumps({"result": screen}))

    assert claude_meter(config_dir="/home/owner/.claude-2", binary="claude", runner=runner) == {
        "session_percent": 15,
        "week_percent": 41,
        "fable_week_percent": 67,
    }
    # the account asked is the one named, through the CLI's own variable
    assert asked == [("/usage", "/home/owner/.claude-2")]
    # a screen that cannot be read is no meter, never an error
    assert claude_meter(binary="claude", runner=lambda *a, **k: SimpleNamespace(stdout="")) is None


def test_the_reset_times_are_read_from_the_usage_screen_in_its_own_zone(monkeypatch):
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from almonium_studio.ai import claude_code_provider
    from almonium_studio.ai.claude_code_provider import _reset_time, claude_meter

    class OnTheDayTheScreenWasRead(datetime):
        """The screen below was read on 25 October 2026; read later, "Oct 29" is next year's,
        before that year's clocks go back, and the test failed from 29 October 2026 on."""

        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 10, 25, 12, tzinfo=tz)

    monkeypatch.setattr(claude_code_provider, "datetime", OnTheDayTheScreenWasRead)

    screen = (
        "Current session: 32% used · resets Oct 26, 4:20am (Europe/Kyiv)\n"
        "Current week (all models): 92% used · resets Oct 29, 4am (Europe/Kyiv)\n"
        "Current week (Fable): 67% used · resets Oct 29, 4am (Europe/Kyiv)\n"
    )
    meter = claude_meter(
        binary="claude",
        runner=lambda *a, **k: SimpleNamespace(stdout=json.dumps({"result": screen})),
    )

    assert meter["week_percent"] == 92 and meter["session_percent"] == 32
    week = datetime.fromisoformat(meter["week_resets_at"])
    assert (week.month, week.day, week.hour, week.minute) == (10, 29, 4, 0)
    assert week.utcoffset().total_seconds() == 2 * 3600  # Kyiv, after the clocks went back
    session = datetime.fromisoformat(meter["session_resets_at"])
    assert (session.hour, session.minute) == (4, 20)
    # a reset just past New Year belongs to the coming year
    now = datetime(2026, 12, 30, tzinfo=ZoneInfo("Europe/Kyiv"))
    assert _reset_time("Jan 2, 4am", "Europe/Kyiv", now=now).startswith("2027-01-02")


def test_the_account_is_read_from_auth_status():
    from almonium_studio.ai.claude_code_provider import claude_account

    status = {"loggedIn": True, "email": "almonium.app@gmail.com", "subscriptionType": "max"}
    who = claude_account(
        config_dir="/home/owner/.claude-2",
        binary="claude",
        runner=lambda *a, **k: SimpleNamespace(stdout=json.dumps(status)),
    )
    assert who == {"email": "almonium.app@gmail.com", "plan": "max"}
    assert claude_account(binary="claude", runner=lambda *a, **k: SimpleNamespace(stdout="")) == {}


class Accounts:
    """A CLI that answers per account: refusing ones say the CLI's limit words."""

    def __init__(self, refusing=()):
        self.refusing = set(refusing)
        self.asked = []

    def __call__(self, command, **kwargs):
        account = kwargs["env"]["CLAUDE_CONFIG_DIR"]
        self.asked.append(account)
        if account in self.refusing:
            return SimpleNamespace(
                returncode=1, stdout="", stderr="You've hit your weekly limit · resets Nov 5"
            )
        return SimpleNamespace(returncode=0, stdout=json.dumps(cli_result()), stderr="")


def test_a_call_goes_to_the_first_open_account():
    from pathlib import Path

    runner = Accounts()
    provider = ClaudeCodeProvider(
        model="claude-opus-5-5",
        runner=runner,
        pause=lambda _: None,
        accounts=lambda: [Path("/h/.claude-2"), Path("/h/.claude")],
    )

    provider.respond(BODY)

    assert runner.asked == ["/h/.claude-2"]


def test_an_account_out_of_allowance_hands_the_call_on_and_rests():
    from pathlib import Path

    runner = Accounts(refusing={"/h/.claude-2"})
    provider = ClaudeCodeProvider(
        model="claude-opus-5-5",
        runner=runner,
        pause=lambda _: None,
        accounts=lambda: [Path("/h/.claude-2"), Path("/h/.claude")],
    )

    assert provider.respond(BODY)["status"] == "completed"
    # a refusal is never asked twice: the allowance would refuse the same way
    assert runner.asked == ["/h/.claude-2", "/h/.claude"]

    runner.asked.clear()
    provider.respond(BODY)
    assert runner.asked == ["/h/.claude"]


def test_a_model_warning_cannot_hide_an_allowance_refusal_in_the_json_result():
    from almonium_studio.ai.cli_calls import AllowanceUsedUp

    provider, calls = provider_with(
        returncode=1,
        stderr='[claude-code:unrecognized_model] {"model":"claude-opus-5-6"}',
        stdout=json.dumps(
            {
                "is_error": True,
                "result": "You've hit your weekly limit · resets 4am (Europe/Kyiv)",
            }
        ),
    )
    with pytest.raises(AllowanceUsedUp, match="weekly limit"):
        provider.respond(BODY)
    assert len(calls) == 1


def test_with_every_account_paused_or_refusing_the_call_holds_its_book():
    from pathlib import Path

    from almonium_studio.ai.claude_code_provider import EVERY_ACCOUNT_PAUSED
    from almonium_studio.ai.cli_calls import AllowanceUsedUp

    runner = Accounts(refusing={"/h/.claude-2"})
    paused = ClaudeCodeProvider(model="claude-opus-5-5", runner=runner, accounts=lambda: [])
    with pytest.raises(AllowanceUsedUp, match=EVERY_ACCOUNT_PAUSED):
        paused.respond(BODY)
    assert runner.asked == []

    alone = ClaudeCodeProvider(
        model="claude-opus-5-5",
        runner=runner,
        pause=lambda _: None,
        accounts=lambda: [Path("/h/.claude-2")],
    )
    with pytest.raises(AllowanceUsedUp, match="weekly limit"):
        alone.respond(BODY)


def test_a_place_that_takes_two_types_is_sent_as_a_choice_of_one_type_each():
    """The CLI's validator, where strict, refuses "type": ["string", "integer"] outright."""
    import json

    schema = {
        "type": "object",
        "properties": {
            "Person": {
                "type": ["string", "integer"],
                "pattern": "^[123]$",
                "minimum": 1,
                "maximum": 3,
                "description": "the person",
            },
            "note": {"type": ["string", "null"], "maxLength": 9},
            "many": {"type": "array", "items": {"type": ["integer", "string", "null"]}},
        },
    }
    sent = json.loads(ClaudeCodeProvider._cli_schema(schema))["properties"]

    assert sent["Person"] == {
        "description": "the person",
        "anyOf": [
            {"type": "string", "pattern": "^[123]$"},
            {"type": "integer", "minimum": 1, "maximum": 3},
        ],
    }
    assert sent["note"] == {"type": ["string", "null"], "maxLength": 9}  # "or null" is no union
    assert sent["many"]["items"] == {
        "anyOf": [{"type": "integer"}, {"type": "string"}, {"type": "null"}]
    }


def test_subscription_only_call_ignores_inherited_api_credentials(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "fake")
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "fake")
    provider, calls = provider_with(stdout=json.dumps(cli_result()))
    provider.plan_only = True
    provider.respond({**BODY, "prompt_cache": True})
    environment = calls[0][1]["env"]
    assert "ANTHROPIC_API_KEY" not in environment
    assert "ANTHROPIC_AUTH_TOKEN" not in environment
