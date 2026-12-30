import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from almonium_studio.ai import gateway
from almonium_studio.ai.cli_calls import AllowanceUsedUp
from almonium_studio.dictionary import formations
from almonium_studio.spending import outside_calls, plan_pause


@pytest.mark.django_db(transaction=True)
def test_only_approved_rows_advance_and_retries_reuse_the_ledger(settings, monkeypatch):
    settings.FACTORY_ENABLED = True
    settings.LEXICON_URL = "https://dictionary.invalid"
    settings.AI_PLANS = "codex,claude-code"
    monkeypatch.setenv("ALMONIUM_STUDIO_PUBLISHER_SECRET", "local-test")
    batch = {
        "id": "example",
        "language": "en",
        "reviewer": "opus",
        "entries": [
            {"word": "unfair", "base": "fair", "form": "un-"},
            {"word": "butter", "base": "butt", "form": "-er"},
        ],
    }
    calls, queued, finished = [], [], []

    def post(secret, path, data):
        if path == "take":
            return [batch]
        assert path == "finish"
        finished.append(data)
        return {"accepted": True}

    def provider(seat, *, job, subscriptions_only):
        assert job == "lexicon_entry" and subscriptions_only and seat.effort == "high"

        def respond(body):
            calls.append((seat.provider, json.loads(body["input"])["entries"]))
            if len(calls) == 1:
                raise AllowanceUsedUp("test")
            return {
                "status": "completed",
                "id": "response",
                "plan_account": "plan",
                "output": [{"content": [{"type": "output_text", "text": '{"approved":["1"]}'}]}],
                "usage": {"input_tokens": 5, "output_tokens": 2},
            }

        return SimpleNamespace(respond=respond)

    monkeypatch.setattr(formations, "_post", post)
    monkeypatch.setattr(
        "almonium_studio.spending.tasks.answer_outside_request.delay", queued.append
    )
    monkeypatch.setattr(gateway, "provider", provider)
    for _ in range(2):
        formations.advance()
        formations.advance()
        assert len(queued) == 1 and not finished
        outside_calls.answer_queued(queued.pop())
    formations.advance()
    assert finished == [{"batch": batch, "approved": [1]}]
    batch = dict(batch, reviewer="astra", entries=batch["entries"][:1])
    formations.advance()
    outside_calls.answer_queued(queued.pop())
    formations.advance()
    formations.advance()
    assert not queued and len(calls) == 3
    assert calls[0] == calls[1]
    assert calls[1][0] == "claude-code"
    assert calls[2] == ("codex", [["1", "unfair", "fair", "un-"]])
    assert finished[-1] == {"batch": batch, "approved": [1]}


@pytest.mark.parametrize(
    "response",
    ["{}", '{"approved":[1]}', '{"approved":["1","1"]}', '{"approved":["2"]}', '{"approved":null}'],
)
def test_bad_votes_cannot_publish(response):
    with pytest.raises(ValueError):
        formations.approvals(response, 1)


@pytest.mark.parametrize("line", ["claude-code:opus:high", "codex:astra:high"])
def test_formation_plans_never_fall_back_to_keys(monkeypatch, line):
    available = [Path("plan"), Path("key-first")]
    monkeypatch.setattr(plan_pause, "open_claude_accounts", lambda: available)
    monkeypatch.setattr(plan_pause, "open_codex_accounts", lambda: available)
    adapter = gateway.provider(gateway.route(line), job="lexicon_entry", subscriptions_only=True)
    assert adapter.accounts() == [Path("plan")]
    available.pop(0)
    assert adapter.accounts() == []


def test_disabled_planner_never_takes_work(monkeypatch, settings):
    settings.FACTORY_ENABLED = False
    monkeypatch.setattr(formations, "_post", lambda *args: pytest.fail("no calls"))
    formations.advance()
