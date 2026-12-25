from __future__ import annotations

import json
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from almonium_studio.ai import antigravity_provider, gateway
from almonium_studio.ai.antigravity_provider import AntigravityProvider, antigravity_meter
from almonium_studio.ai.cli_calls import AllowanceUsedUp, CallFailed
from almonium_studio.ai.seats import Seat, parse_seat

SCHEMA = {
    "type": "object",
    "required": ["title"],
    "additionalProperties": False,
    "properties": {"title": {"type": "string"}},
}
BODY = {
    "model": "gemini-4-carbon",
    "instructions": "Translate the title.",
    "input": "Alice",
    "reasoning": {"effort": "medium"},
    "text": {"format": {"schema": SCHEMA}},
}


def said(result: dict, stderr: str = ""):
    return SimpleNamespace(stdout="a notice\n" + json.dumps(result), stderr=stderr)


@pytest.fixture(autouse=True)
def no_cap(monkeypatch):
    from almonium_studio.spending import budgets

    monkeypatch.setattr(budgets, "check", lambda provider: None)
    monkeypatch.setattr("almonium_studio.ai.cli_calls._resting_until", {})


def provider(runner):
    return AntigravityProvider(binary="agy", runner=runner, pause=lambda seconds: None)


def test_a_request_is_one_call_with_the_rules_before_the_material_and_the_shape_in_words():
    calls = []

    def runner(command, **kwargs):
        calls.append((command, kwargs))
        return said(
            {
                "status": "SUCCESS",
                "response": '```json\n{"title": "Аліса"}\n```',
                "usage": {
                    "input_tokens": 900,
                    "output_tokens": 20,
                    "thinking_tokens": 300,
                    "cache_read_tokens": 700,
                },
            }
        )

    body = provider(runner).respond(BODY)
    command, kwargs = calls[0]
    assert command[:2] == ["agy", "-p"]
    assert command[2].startswith("Translate the title.\n\nDo not run commands")
    assert "Alice" in command[2] and json.dumps(SCHEMA) in command[2]
    # the CLI names a model with its effort
    assert command[command.index("--model") + 1] == "gemini-4-carbon-medium"
    assert kwargs["cwd"].name == "almonium-antigravity-empty"
    assert json.loads(body["output"][0]["content"][0]["text"]) == {"title": "Аліса"}
    # thinking is charged as output
    assert body["usage"]["output_tokens"] == 320
    assert body["usage"]["input_tokens_details"]["cached_tokens"] == 700
    assert body["plan_account"] == antigravity_provider.ACCOUNT


def test_an_answer_that_does_not_fit_was_paid_for_and_is_not_an_answer():
    def runner(command, **kwargs):
        return said(
            {
                "status": "SUCCESS",
                "response": '{"name": "x"}',
                "usage": {"input_tokens": 10, "output_tokens": 5},
            }
        )

    with pytest.raises(CallFailed) as failure:
        provider(runner).respond(BODY)
    assert failure.value.spent["usage"]["input_tokens"] == 20  # tried twice, both paid


def test_a_used_up_plan_holds_the_work_instead_of_failing_it():
    def runner(command, **kwargs):
        return said({"status": "ERROR", "error": "You have exhausted your quota for Gemini models"})

    with pytest.raises(AllowanceUsedUp):
        provider(runner).respond(BODY)


def test_a_paused_account_is_not_asked():
    asked = []
    paused = AntigravityProvider(
        binary="agy", runner=lambda *a, **k: asked.append(a), accounts=lambda: []
    )
    with pytest.raises(AllowanceUsedUp, match="every Gemini account is paused"):
        paused.respond(BODY)
    assert not asked


def test_a_request_too_long_for_one_argument_is_refused_before_the_plan_is_asked():
    asked = []
    long = {**BODY, "input": "я" * 70_000}
    with pytest.raises(ValueError, match="bytes"):
        provider(lambda *a, **k: asked.append(a)).respond(long)
    assert not asked


def test_the_meter_is_what_is_used_of_the_gemini_models_week_and_session():
    def runner(command, **kwargs):
        assert command[1:] == ["-p", "/usage"]
        return SimpleNamespace(
            stdout=(
                "Gemini Models\tWeekly Limit Remaining\t93%\t2026-11-27T14:44:13Z\n"
                "Gemini Models\tFive Hour Limit Remaining\t60%\t2026-11-20T19:44:13Z\n"
                "Claude and GPT models\tWeekly Limit Remaining\t100%\t2026-11-27T14:53:37Z\n"
            ),
            stderr="",
        )

    meter = antigravity_meter(binary="agy", runner=runner)
    assert (meter["week_percent"], meter["session_percent"]) == (7, 40)
    assert meter["week_resets_at"] == datetime(2026, 11, 27, 14, 44, 13, tzinfo=UTC)
    assert antigravity_meter(binary="agy", runner=lambda *a, **k: 1 / 0) is None


def test_a_gemini_model_is_routed_to_googles_plan_and_never_to_openais_api(settings):
    assert gateway.route("gemini-4-carbon:medium", plans="codex,antigravity") == Seat(
        "antigravity", "gemini-4-carbon", "medium"
    )
    assert gateway.route("gemini-4-carbon", plans="codex").provider == "antigravity"
    assert parse_seat("antigravity:gemini-4-argon:high").on_plan
    settings.AI_PLANS = "codex"
    assert "not signed in" in gateway.unavailable(Seat("antigravity", "gemini-4-carbon"))
    settings.AI_PLANS = "codex,antigravity"
    assert gateway.unavailable(Seat("antigravity", "gemini-4-carbon")) == ""
    assert not gateway.batches(Seat("antigravity", "gemini-4-carbon"))


def test_a_lost_login_holds_the_work_and_is_not_counted_as_its_failure():
    asked = []

    def runner(command, **kwargs):
        asked.append(command)
        return SimpleNamespace(stdout="", stderr="error: authentication failed or timed out")

    with pytest.raises(AllowanceUsedUp, match="not signed in"):
        provider(runner).respond(BODY)
    assert len(asked) == 2  # once more after the pause, as any plan call; then held


def test_calls_start_one_at_a_time_so_the_keyring_is_never_asked_twice_at_once(
    tmp_path, monkeypatch
):
    import sys
    import threading
    import time

    monkeypatch.setattr(antigravity_provider, "START_LOCK", tmp_path / "start.lock")
    monkeypatch.setattr(antigravity_provider, "START_SECONDS", 0.4)
    started = tmp_path / "started"
    script = (
        "import sys, time; open(sys.argv[1], 'a').write(f'{time.time()}\\n'); time.sleep(1); "
        "print('done')"
    )
    results = []

    def call():
        results.append(
            antigravity_provider.one_start_at_a_time(
                [sys.executable, "-c", script, str(started)],
                stdin=None,
                capture_output=True,
                text=True,
                timeout=20,
            )
        )

    threads = [threading.Thread(target=call) for _ in range(3)]
    began = time.time()
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    times = sorted(float(line) for line in started.read_text().split())
    assert all(later - earlier >= 0.35 for earlier, later in zip(times, times[1:], strict=False))
    assert [result.stdout.strip() for result in results] == ["done"] * 3
    # only the start waits its turn: the three ran side by side, not one after another
    assert time.time() - began < 2.8


def test_the_cli_never_waits_on_the_keyring(tmp_path, monkeypatch):
    """A locked or slow keyring signed the plan out; the CLI gets a bus it cannot reach."""
    import sys

    monkeypatch.setattr(antigravity_provider, "START_LOCK", tmp_path / "start.lock")
    monkeypatch.setattr(antigravity_provider, "START_SECONDS", 0.1)
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", "unix:path=/run/user/1000/bus")
    said = antigravity_provider.one_start_at_a_time(
        [
            sys.executable,
            "-c",
            "import os; print(os.environ['DBUS_SESSION_BUS_ADDRESS'], os.environ['HOME'])",
        ],
        capture_output=True,
        text=True,
        timeout=20,
        env={"PATH": "/usr/bin", "KEPT": "yes"},
    )
    assert said.stdout.split() == [
        antigravity_provider.NO_KEYRING["DBUS_SESSION_BUS_ADDRESS"],
        str(antigravity_provider.AGY_HOME),
    ]


def test_the_cli_cannot_open_a_browser_to_sign_in(tmp_path, monkeypatch):
    """Signed out, the CLI opened a tab a call and waited for a pasted code; it is ended instead."""
    import subprocess

    monkeypatch.setattr(antigravity_provider, "NO_BROWSER", tmp_path / "bin")
    env = antigravity_provider.agy_env({"PATH": "/usr/bin:/bin"})
    assert env["PATH"].split(":")[0] == str(tmp_path / "bin")
    waiting = subprocess.Popen(
        ["sh", "-c", "xdg-open https://accounts.google.com/o/oauth2/auth; sleep 30"], env=env
    )
    assert waiting.wait(timeout=10) != 0


def test_a_limit_the_plan_does_not_have_is_left_out_of_the_meter():
    said = (
        "Gemini Models\tWeekly Limit Remaining\t0%\t2026-12-08T16:51:18Z\n"
        "Gemini Models\tFive Hour Limit Remaining\tdisabled\t\n"
        "Claude and GPT models\tWeekly Limit Remaining\t100%\t2026-12-11T20:58:36Z\n"
    )

    meter = antigravity_meter(
        binary="agy", runner=lambda *a, **k: SimpleNamespace(stdout=said, returncode=0)
    )

    assert meter["week_percent"] == 100 and "session_percent" not in meter
