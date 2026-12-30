"""The app asks once. Studio owns eligibility, fallback and the paid answer."""

import json
from types import SimpleNamespace

import pytest
from django.utils import timezone

from almonium_studio.ai import gateway, live, tiers
from almonium_studio.ai.cli_calls import AllowanceUsedUp, CallFailed
from almonium_studio.ai.models import current
from almonium_studio.catalog.models import AIRun, PlanAccount, PlanMeterReading, ProviderBudget
from almonium_studio.spending import outside_calls, plan_health, plan_pause

pytestmark = pytest.mark.django_db(transaction=True)
REQUEST = {
    "purpose": "daily_read",
    "tier": "fast",
    "effort": "low",
    "instructions": "Write a story.",
    "input": "A bird.",
    "salt": "day-1",
    "schema": {"type": "object", "properties": {"title": {"type": "string"}}},
}


@pytest.fixture(autouse=True)
def providers(settings, tmp_path, monkeypatch):
    settings.AI_PLANS = "codex,claude-code"
    settings.CODEX_HOMES = [str(tmp_path / "first"), str(tmp_path / "second")]
    settings.CLAUDE_CONFIG_DIRS = [str(tmp_path / "claude")]
    monkeypatch.setattr(plan_pause, "apply_to_workers", lambda: {})
    sent = []
    monkeypatch.setattr(
        "almonium_studio.spending.tasks.answer_outside_request.apply_async",
        lambda args, queue, **kwargs: sent.append((args, queue)),
    )
    return sent


def run(request=REQUEST):
    row = outside_calls.queue(request)
    outside_calls.answer_queued(str(row.id))
    return outside_calls.answer_of(str(row.id))


class Reply:
    def __init__(self, seat, calls):
        self.seat = seat
        self.calls = calls

    def respond(self, body):
        self.calls.append(body)
        if self.seat.provider == "codex":
            raise AllowanceUsedUp("closed")
        return {
            "output": [{"content": [{"text": '{"title":"Bird"}'}]}],
            "usage": {"input_tokens": 20, "output_tokens": 10},
            "plan_account": "claude",
        }


def test_app_queue_falls_back_and_recovers_the_paid_seat(client, settings, monkeypatch, providers):
    monkeypatch.setenv("ALMONIUM_STUDIO_PUBLISHER_SECRET", "test")
    secret = {"HTTP_X_ALMONIUM_STUDIO_SECRET": "test"}
    url = "/api/v1/internal/ai-requests/"
    req = client.post(url, REQUEST, "application/json", **secret)
    assert req.status_code == 202
    key = req.json()["id"]
    assert str(outside_calls.queue(REQUEST).pk) == key
    assert providers == [([key], settings.LIVE_ASK_QUEUE)]
    calls = []
    monkeypatch.setattr(gateway, "provider", lambda seat, **kw: Reply(seat, calls))
    outside_calls.answer_queued(key)
    result = client.get(f"{url}{key}/", **secret).json()
    assert result["model"] == current("sonnet")
    assert [b["model"] for b in calls] == [current("luna"), current("sonnet")]
    assert all(b["reasoning"] == {"effort": "low"} and b["learner_text"] for b in calls)
    assert AIRun.objects.get().model_configuration.purpose == "daily_read"
    settings.AI_PLANS = ""
    assert run()["cached"]
    assert run({**REQUEST, "salt": "tomorrow"})["status"] == "held"
    assert len(calls) == 2


def test_ranking_observes_limits_pauses_health_and_fable_scope():
    PlanMeterReading.objects.create(provider="codex", account="first", week_percent=30)
    PlanMeterReading.objects.create(provider="codex", account="second", week_percent=5)
    PlanMeterReading.objects.create(
        provider="claude-code", account="claude", week_percent=10, fable_week_percent=100
    )
    request = {**REQUEST, "tier": "frontier", "effort": "high"}

    def lines():
        return [name for name, _ in live.ranked(request)]

    assert lines()[:2] == ["codex:astra:high", "claude-code:opus:high"]
    assert "claude-code:fable:high" not in lines()
    plan_pause.pause("codex", "second")
    assert lines()[0] == "claude-code:opus:high"
    PlanAccount.objects.update_or_create(
        provider="codex", account="first", defaults={"pause_at_percent": 30}
    )
    assert not any(line.startswith("codex:") for line in lines())
    plan_health.refused("claude-code", "claude", "full")
    assert lines() == []


def test_session_limit_reset_and_budget(monkeypatch):
    PlanMeterReading.objects.create(
        provider="codex", account="first", week_percent=3, session_percent=100
    )
    PlanMeterReading.objects.create(
        provider="codex",
        account="second",
        week_percent=10,
        session_percent=100,
        session_resets_at=timezone.now(),
    )
    assert tiers.room(gateway.route("codex:sol"), "daily_read") == {"second": 90}
    ProviderBudget.objects.create(provider="codex", monthly_usd=0)
    calls = []
    original = gateway.provider

    def provider(seat, **kwargs):
        return original(seat, **kwargs) if seat.provider == "codex" else Reply(seat, calls)

    monkeypatch.setattr(gateway, "provider", provider)
    assert run()["model"] == current("sonnet")


def test_a_live_cli_has_no_shell_search_or_long_retry(monkeypatch):
    provider = gateway.provider(gateway.route("codex:luna"), job="daily_read", live_timeout=8)

    def runner(command, **kwargs):
        assert "features.shell_tool=false" in command and 'web_search="disabled"' in command
        assert kwargs["timeout"] == 8
        return SimpleNamespace(
            stdout=json.dumps(
                {
                    "type": "item.completed",
                    "item": {"type": "agent_message", "text": '{"title":"Bird"}'},
                }
            ),
            stderr="",
            returncode=0,
        )

    provider.runner = runner
    assert provider.pause is None
    monkeypatch.setattr(gateway, "provider", lambda *a, **kw: provider)
    assert run()["status"] == "completed"


@pytest.mark.parametrize(
    "extra",
    [
        {"seat": "codex:astra"},
        {"tier": "bogus"},
        {"effort": "infinite"},
        {"images": ["/tmp/foo"]},
        {"purpose": "book_pitch"},
    ],
)
def test_reject_mixed_or_unrecognized_requests(extra, providers):
    with pytest.raises(ValueError):
        outside_calls.queue({**REQUEST, **extra})
    assert not providers


def test_an_unavailable_line_can_use_another_on_the_only_open_provider(settings, monkeypatch):
    settings.AI_PLANS = "codex"
    called = []

    class Caller:
        def respond(self, body):
            called.append(body["model"])
            if len(called) == 1:
                raise CallFailed("model unavailable")
            return {
                "output": [{"content": [{"text": '{"title":"Bird"}'}]}],
                "usage": {"input_tokens": 50, "output_tokens": 5},
            }

    monkeypatch.setattr(gateway, "provider", lambda *args, **kw: Caller())
    assert run()["model"] == current("terra")
    assert called == [current("luna"), current("terra")]


def test_discover_uses_claude_when_codex_is_exhausted_and_reuses_the_purchase(monkeypatch):
    request = dict(REQUEST, purpose="discover_resolution", tier="balanced")
    assert all("luna" not in line and "terra" not in line for line in live.choices(request))
    calls = []
    monkeypatch.setattr(gateway, "provider", lambda seat, **kw: Reply(seat, calls))
    assert run(request)["model"] == current("sonnet")
    assert run(request)["cached"]
    assert [b["model"] for b in calls] == [current("sol"), current("sonnet")]
    assert all(b["learner_text"] for b in calls)
    assert AIRun.objects.get().model_configuration.purpose == "discover_resolution"


@pytest.mark.parametrize("purpose", ["fluency_prompts", "fluency_feedback"])
def test_fluency_uses_the_live_queue(purpose, monkeypatch):
    calls = []
    monkeypatch.setattr(gateway, "provider", lambda seat, **kw: Reply(seat, calls))
    request = dict(REQUEST, purpose=purpose)
    run(request)
    assert run(request)["cached"]
    assert all(call["learner_text"] for call in calls)
    assert AIRun.objects.get().model_configuration.purpose == purpose


def test_fluency_draft_visible_while_one_answer_is_being_bought(monkeypatch, settings):
    from almonium_studio.ai.codex_provider import CodexProvider

    settings.AI_PLANS = "codex"
    request = {
        **REQUEST,
        "purpose": "fluency_feedback",
        "schema": {
            "type": "object",
            "properties": {"note": {"type": "string"}, "natural": {"type": "string"}},
        },
    }
    key = str(outside_calls.queue(request).id)

    def respond(self, body, *, preview):
        assert list(body["text"]["format"]["schema"]["properties"])[0] == "natural"
        draft = {"natural": "Hello", "fixes": []}
        preview(draft)
        assert outside_calls.answer_of(key) == {
            "status": "queued",
            "phase": "GENERATING",
            "draft": draft,
        }
        return {
            "output": [{"content": [{"text": '{"natural":"Hello","note":"Good"}'}]}],
            "usage": {"input_tokens": 20, "output_tokens": 10},
            "plan_account": "first",
        }

    monkeypatch.setattr(CodexProvider, "respond", respond)
    outside_calls.answer_queued(key)
    assert outside_calls.answer_of(key)["status"] == "completed"
    assert "draft" not in outside_calls.answer_of(key)
    assert AIRun.objects.count() == 1


def test_chat_publishes_the_reply_first_without_an_extra_purchase(monkeypatch, settings):
    from almonium_studio.ai.codex_provider import CodexProvider
    from almonium_studio.ai.live_drafts import parser_for

    settings.AI_PLANS = "codex"
    request = {
        **REQUEST,
        "purpose": "almo_chat",
        "schema": {
            "type": "object",
            "properties": {
                k: {"type": "string"}
                for k in ["memory_suggestion", "translation", "reply", "intent"]
            },
        },
    }
    key = str(outside_calls.queue(request).id)
    answer = {
        "intent": "conversation",
        "reply": "Hello?",
        "translation": "Hi?",
        "memory_suggestion": "note",
    }

    def respond(self, body, *, preview):
        schema = body["text"]["format"]["schema"]
        assert list(schema["properties"])[:2] == ["intent", "reply"]
        preview(parser_for(schema)(json.dumps(answer)))
        assert outside_calls.answer_of(key)["draft"] == {
            "intent": "conversation",
            "reply": "Hello?",
        }
        return {
            "output": [{"content": [{"text": json.dumps(answer)}]}],
            "usage": {"input_tokens": 20, "output_tokens": 10},
            "plan_account": "first",
        }

    monkeypatch.setattr(CodexProvider, "respond", respond)
    outside_calls.answer_queued(key)
    assert json.loads(outside_calls.answer_of(key)["text"]) == answer
    assert run(request)["cached"]
    assert AIRun.objects.count() == 1
