"""API keys the owner adds on the dashboard: accounts of their provider, billed per call."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from decimal import Decimal
from types import SimpleNamespace

import pytest
from django.urls import reverse

from almonium_studio.ai.claude_code_provider import ClaudeCodeProvider
from almonium_studio.ai.cli_calls import AllowanceUsedUp
from almonium_studio.ai.pricing import PLAN_SHARE_OF_LIST, plan_priced
from almonium_studio.catalog.models import (
    ApiKeyAccount,
    PlanAccountPause,
    PlanMeterReading,
    PlanRouting,
)
from almonium_studio.spending import api_keys, plan_pause
from almonium_studio.spending.plan_meters import plan_meters, plan_routing

pytestmark = pytest.mark.django_db

KEY = "sk-ant-test-0000000000000000000000000000wxyz"
BODY = {
    "input": "Say yes.",
    "instructions": "Answer.",
    "text": {"format": {"schema": {"type": "object", "properties": {"ok": {"type": "boolean"}}}}},
}


@pytest.fixture(autouse=True)
def _one_plan_account(settings, tmp_path, monkeypatch):
    settings.AI_PLANS = "codex,claude-code"
    settings.CLAUDE_CONFIG_DIRS = [str(tmp_path / "claude-main")]
    monkeypatch.setattr(plan_pause, "apply_to_workers", lambda: {})


def answered(cost=0.5, **extra):
    return SimpleNamespace(
        returncode=0,
        stderr="",
        stdout=json.dumps(
            {"structured_output": {"ok": True}, "total_cost_usd": cost, "usage": {}, **extra}
        ),
    )


def test_a_key_is_kept_encrypted_and_listed_by_its_last_four():
    row = api_keys.add("claude-code", "Org credit", KEY, "200")

    assert row.account == "key-org-credit"
    assert row.last4 == "wxyz"
    assert KEY not in row.secret
    assert api_keys.environment("claude-code", row.account) == {"ANTHROPIC_API_KEY": KEY}
    meter = next(m for m in plan_meters() if m.account == row.account)
    assert meter.is_key and meter.budget_usd == Decimal("200") and meter.period_label == "Month"
    assert meter.plan_label == "API key …wxyz"


def test_a_key_needs_a_name_a_key_and_a_budget():
    for name, key, budget in (("", KEY, "200"), ("a", "short", "200"), ("a", KEY, "0")):
        with pytest.raises(ValueError):
            api_keys.add("claude-code", name, key, budget)
    with pytest.raises(ValueError):
        api_keys.add("antigravity", "a", KEY, "200")


def test_keys_are_asked_after_the_plan_accounts_even_when_balanced():
    api_keys.add("claude-code", "first", KEY, "200")
    PlanMeterReading.objects.create(provider="claude-code", account="claude-main", week_percent=90)

    assert [p.name for p in plan_pause.open_claude_accounts()] == ["claude-main", "key-first"]

    PlanRouting.objects.create(provider="claude-code", mode=PlanRouting.Mode.BALANCED)
    # the key has 0% of its month used, the plan 90% of its week: the plan is still first
    assert [p.name for p in plan_pause.open_claude_accounts()] == ["claude-main", "key-first"]
    assert [m.account for m in plan_routing(plan_meters())[0]["accounts"]][-1] == "key-first"


def test_a_call_on_a_key_carries_it_and_counts_what_it_cost():
    row = api_keys.add("claude-code", "first", KEY, "200")
    seen = []

    def runner(command, **kwargs):
        seen.append(kwargs["env"])
        return answered(cost=0.5)

    provider = ClaudeCodeProvider(
        model="claude-opus-5-5", accounts=lambda: [api_keys.home(row.account)], runner=runner
    )
    answer = provider.respond(BODY)

    assert seen[0]["ANTHROPIC_API_KEY"] == KEY
    assert answer["plan_account"] == "key-first"
    row.refresh_from_db()
    assert row.month_usd == Decimal("0.5")
    # a key's call costs its list price; a plan's the plan's share of it
    assert plan_priced(answer, Decimal(0)) == Decimal("0.5")
    on_plan = {**answer, "plan_account": "claude-main"}
    assert plan_priced(on_plan, Decimal(0)) == Decimal("0.5") * PLAN_SHARE_OF_LIST["claude-code"]


def test_a_plan_call_carries_no_key(tmp_path):
    api_keys.add("claude-code", "first", KEY, "200")
    seen = []

    def runner(command, **kwargs):
        seen.append(kwargs["env"])
        return answered()

    ClaudeCodeProvider(
        model="claude-opus-5-5", accounts=lambda: [tmp_path / "claude-main"], runner=runner
    ).respond(BODY)

    assert seen[0].get("ANTHROPIC_API_KEY") != KEY


def test_a_key_at_its_budget_is_not_asked_until_the_month_turns():
    row = api_keys.add("claude-code", "first", KEY, "2")
    api_keys.record_spend("claude-code", row.account, "2.5")

    assert api_keys.open_accounts("claude-code") == []
    api_keys.record_meters()
    assert next(m for m in plan_meters() if m.is_key).week_percent == 100

    ApiKeyAccount.objects.update(month="2026-01-01")
    assert [p.name for p in api_keys.open_accounts("claude-code")] == ["key-first"]


def test_a_refused_key_is_paused_and_the_next_account_answers():
    one = api_keys.add("claude-code", "one", KEY, "200")
    two = api_keys.add("claude-code", "two", KEY[:-4] + "abcd", "200")
    calls = []

    def runner(command, **kwargs):
        calls.append(kwargs["env"]["ANTHROPIC_API_KEY"][-4:])
        if len(calls) == 1:
            return SimpleNamespace(
                returncode=1,
                stderr="",
                stdout=json.dumps({"is_error": True, "result": "Credit balance is too low"}),
            )
        return answered()

    provider = ClaudeCodeProvider(
        model="claude-opus-5-5",
        accounts=lambda: [api_keys.home(one.account), api_keys.home(two.account)],
        runner=runner,
        pause=lambda seconds: None,
    )
    answer = provider.respond(BODY)

    assert calls == ["wxyz", "abcd"]  # the refused key is not asked a second time
    assert answer["plan_account"] == "key-two"
    assert PlanAccountPause.objects.get(account="key-one").note == api_keys.REFUSED_NOTE


def test_with_every_key_refused_the_call_waits_like_a_used_up_plan():
    one = api_keys.add("claude-code", "one", KEY, "200")
    runner = lambda command, **kwargs: SimpleNamespace(  # noqa: E731
        returncode=1, stderr="invalid x-api-key", stdout=""
    )
    provider = ClaudeCodeProvider(
        model="claude-opus-5-5",
        accounts=lambda: [api_keys.home(one.account)],
        runner=runner,
        pause=lambda seconds: None,
        clock=lambda: 10_000_000.0,
    )
    with pytest.raises(AllowanceUsedUp):
        provider.respond(BODY)


@pytest.mark.parametrize(
    ("day", "now", "began", "ends"),
    [
        (1, (2026, 12, 28), (2026, 12, 1), (2027, 1, 1)),
        (25, (2026, 12, 28), (2026, 12, 25), (2027, 1, 25)),
        (25, (2027, 1, 24), (2026, 12, 25), (2027, 1, 25)),
        (25, (2027, 1, 25), (2027, 1, 25), (2027, 2, 25)),
        (31, (2027, 2, 27), (2027, 1, 31), (2027, 2, 28)),
        (31, (2027, 3, 1), (2027, 2, 28), (2027, 3, 31)),
    ],
)
def test_a_keys_month_turns_on_its_own_day(day, now, began, ends):
    moment = datetime(*now, 12, tzinfo=UTC)
    assert api_keys.month_began(day, moment) == date(*began)
    assert api_keys.month_ends(day, moment) == date(*ends)


def test_a_new_reset_day_keeps_what_was_spent_and_later_calls_add_to_it():
    row = api_keys.add("claude-code", "first", KEY, "200")
    api_keys.record_spend("claude-code", row.account, "6.5")

    for day in (25, 3):
        api_keys.set_reset_day("claude-code", row.account, day)
        row.refresh_from_db()
        assert api_keys.spent(row) == Decimal("6.5")
        assert row.month == api_keys.month_began(day)
    api_keys.record_spend("claude-code", row.account, "1")
    row.refresh_from_db()
    assert api_keys.spent(row) == Decimal("7.5")
    meter = next(m for m in plan_meters() if m.is_key)
    assert meter.reset_day == 3
    assert meter.resets_at.date() == api_keys.month_ends(3)

    for wrong in ("0", "32", "soon"):
        with pytest.raises(ValueError):
            api_keys.set_reset_day("claude-code", row.account, wrong)


def test_a_provider_is_switched_off_and_on():
    api_keys.add("claude-code", "first", KEY, "200")
    plan_pause.pause("claude-code", "claude-main", note="Paused by owner")

    plan_pause.switch_off("claude-code")
    assert plan_pause.open_claude_accounts() == []

    plan_pause.switch_on("claude-code")
    # the account the owner paused by hand stays paused: the key is there to call
    assert [p.name for p in plan_pause.open_claude_accounts()] == ["key-first"]

    plan_pause.switch_off("claude-code")
    api_keys.remove("claude-code", "key-first")
    plan_pause.switch_on("claude-code")
    # with nothing else to call, choosing a mode puts the hand-paused account back
    assert [p.name for p in plan_pause.open_claude_accounts()] == ["claude-main"]


def test_the_dashboard_adds_budgets_and_removes_a_key(admin_client):
    page = admin_client.post(
        reverse("catalog:plan-api-key"),
        {
            "action": "add",
            "provider": "claude-code",
            "name": "org credit",
            "key": KEY,
            "monthly_budget_usd": "200",
        },
        follow=True,
    )
    html = page.content.decode()
    assert "key-org-credit" in html and "…wxyz" in html
    assert KEY not in html
    assert "AI on this machine" in html and "Add an API key" in html

    admin_client.post(
        reverse("catalog:plan-api-key"),
        {
            "action": "budget",
            "provider": "claude-code",
            "account": "key-org-credit",
            "monthly_budget_usd": "50",
            "reset_day": "25",
        },
    )
    assert ApiKeyAccount.objects.get().monthly_budget_usd == Decimal("50")
    assert ApiKeyAccount.objects.get().reset_day == 25

    admin_client.post(
        reverse("catalog:plan-routing"),
        {"action": "mode", "provider": "claude-code", "mode": "off"},
    )
    assert PlanAccountPause.objects.filter(account="key-org-credit").exists()

    admin_client.post(
        reverse("catalog:plan-api-key"),
        {"action": "remove", "provider": "claude-code", "account": "key-org-credit"},
    )
    assert not ApiKeyAccount.objects.exists()
    assert not PlanMeterReading.objects.filter(account="key-org-credit").exists()


def test_no_key_form_where_the_provider_has_no_cli(admin_client, settings):
    settings.AI_PLANS = ""
    html = admin_client.get(reverse("catalog:dashboard")).content.decode()
    assert "AI on this machine" in html and "Add an API key" not in html


def test_the_prompt_cache_is_off_unless_the_request_keeps_it(tmp_path, monkeypatch):
    monkeypatch.delenv("DISABLE_PROMPT_CACHING", raising=False)
    seen = []

    def runner(command, **kwargs):
        seen.append(kwargs["env"].get("DISABLE_PROMPT_CACHING"))
        return answered()

    provider = ClaudeCodeProvider(
        model="claude-opus-5-5", accounts=lambda: [tmp_path / "claude-main"], runner=runner
    )
    provider.respond(BODY)
    # an entry writer sends the same rules with every word: its requests keep the cache
    provider.respond({**BODY, "prompt_cache": True})

    assert seen == ["1", None]
