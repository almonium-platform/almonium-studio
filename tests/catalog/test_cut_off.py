"""A plan call killed with its worker leaves a note, and the spend guard counts the notes."""

from __future__ import annotations

import uuid
from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from almonium_studio.catalog import cut_off
from almonium_studio.catalog.cut_off import cut_off_report, in_flight, longest_call, mark_cut_off
from almonium_studio.catalog.models import AIRun, ModelConfiguration, PlanCall, PromptTemplate
from almonium_studio.catalog.spend_guard import record_report, summary_line

pytestmark = pytest.mark.django_db

BODY = {"model": "gpt-6.1-sol", "instructions": "i" * 400, "input": "t" * 3600}


def _lost(*, ago: timedelta, chars: int = 4000, model: str = "gpt-6.1-sol") -> PlanCall:
    return PlanCall.objects.create(
        provider="codex", model=model, input_chars=chars, started_at=timezone.now() - ago
    )


def _ledger_row(provider: str, *, status: str = "submitted", silent: timedelta) -> AIRun:
    configuration, _ = ModelConfiguration.objects.get_or_create(
        name=f"writer on {provider}", provider=provider, model="m", purpose="adapt"
    )
    prompt, _ = PromptTemplate.objects.get_or_create(
        name="adaptation", version=1, purpose="adapt", system_prompt="x", user_template="y"
    )
    row = AIRun.objects.create(
        model_configuration=configuration,
        prompt_template=prompt,
        idempotency_key=uuid.uuid4().hex,
        status=status,
    )
    AIRun.objects.filter(pk=row.pk).update(updated_at=timezone.now() - silent)
    return row


def test_a_call_is_noted_while_it_is_made_and_the_note_goes_when_it_returns():
    with in_flight("codex", BODY):
        note = PlanCall.objects.get()
        assert (note.provider, note.model, note.input_chars) == ("codex", "gpt-6.1-sol", 4000)
        assert note.worker and note.cut_off_at is None
    assert not PlanCall.objects.exists()


def test_a_call_that_fails_is_not_a_call_that_was_cut_off():
    with pytest.raises(RuntimeError), in_flight("claude-code", BODY):
        raise RuntimeError("the CLI answered with an error")
    assert not PlanCall.objects.exists()


def test_a_call_is_made_even_when_it_cannot_be_noted(monkeypatch):
    def broken(**fields):
        raise RuntimeError("no table yet")

    monkeypatch.setattr(PlanCall.objects, "create", broken)
    with in_flight("codex", BODY):
        made = True
    assert made


def test_a_note_older_than_any_call_is_dated_and_a_call_still_being_made_is_left():
    dead = _lost(ago=longest_call() + timedelta(minutes=1))
    slow = _lost(ago=longest_call() - timedelta(minutes=1))

    assert mark_cut_off() == 1
    assert mark_cut_off() == 0  # found once
    dead.refresh_from_db()
    slow.refresh_from_db()
    assert dead.cut_off_at is not None and slow.cut_off_at is None


def test_the_ledger_row_of_a_lost_plan_call_is_dated_and_keeps_its_status():
    lost = _ledger_row("claude-code", silent=timedelta(hours=3))
    working = _ledger_row("claude-code", silent=timedelta(minutes=20))
    batch = _ledger_row("openai", silent=timedelta(hours=30))  # waiting at the provider
    done = _ledger_row("codex", status="succeeded", silent=timedelta(hours=3))

    mark_cut_off()

    for row in (lost, working, batch, done):
        row.refresh_from_db()
    assert lost.status == "submitted"
    assert timezone.now() - lost.cut_off_at > timedelta(hours=2, minutes=59)
    assert working.cut_off_at is None and batch.cut_off_at is None and done.cut_off_at is None


def test_the_guard_counts_lost_calls_by_day_and_prices_what_they_sent(monkeypatch):
    monkeypatch.setattr(
        "almonium_studio.ai.pricing.call_cost",
        lambda provider, model, *, input_tokens, cached_input_tokens, output_tokens: (
            Decimal(input_tokens) / 1000
        ),
    )
    _lost(ago=timedelta(hours=3))
    _lost(ago=timedelta(hours=4), chars=8000)
    _lost(ago=timedelta(days=3))
    _lost(ago=timedelta(days=30))  # too old to list
    _lost(ago=timedelta(minutes=5))  # still being made
    _ledger_row("codex", silent=timedelta(hours=3))

    report = record_report()
    found = report.report

    assert found["cut_off_calls"] == 2 and found["cut_off_sent_usd"] == "3.0000"
    assert sum(day["calls"] for day in found["cut_off_days"]) == 3
    assert found["cut_off_days"] == sorted(
        found["cut_off_days"], key=lambda day: day["day"], reverse=True
    )
    assert sum(day["sent_tokens"] for day in found["cut_off_days"]) == 4000
    assert found["cut_off_unfinished"] == 1
    assert found["cut_off_work"] == [{"work": "adaptation", "model": "writer on codex", "calls": 1}]
    assert "2 call(s) cut off with their worker (at least $3.00 already sent)" in summary_line(
        report
    )
    assert report.clean  # two lost calls are a stopped worker, not an alarm


def test_many_lost_calls_in_a_day_turn_the_line_red():
    for _ in range(cut_off.CUT_OFF_ALARM_CALLS):
        _lost(ago=timedelta(hours=3))

    report = record_report()

    assert report.report["cut_off_alarm"] and not report.clean


def test_a_model_without_a_list_price_is_counted_and_costs_nothing():
    _lost(ago=timedelta(hours=3), model="a-model-nobody-priced")
    mark_cut_off()

    found = cut_off_report(timezone.now() - timedelta(hours=24))

    assert found["cut_off_calls"] == 1 and found["cut_off_sent_usd"] == "0.0000"
