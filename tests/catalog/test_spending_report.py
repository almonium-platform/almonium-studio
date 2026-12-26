"""The Spending page: each provider by day, week and month, all time, and what it went on."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from almonium_studio.catalog.models import (
    AIRun,
    ChatUse,
    Edition,
    JobUse,
    ModelConfiguration,
    PipelineRun,
    PromptTemplate,
    Work,
)
from almonium_studio.spending import budgets, spending_report

pytestmark = pytest.mark.django_db

NOW = datetime(2026, 11, 18, 15, 0, tzinfo=UTC)  # a Wednesday


@pytest.fixture
def ledger():
    work = Work.objects.create(slug="w", title="A book", author="Author")
    edition = Edition.objects.create(work=work, slug="w-en", language="en", status="ready")
    prompt = PromptTemplate.objects.create(
        name="p", version=1, purpose="p", system_prompt="s", user_template="u"
    )

    def call(provider, cost, at, purpose="literary_translation"):
        configuration, _ = ModelConfiguration.objects.get_or_create(
            name=f"{provider}-{purpose}",
            defaults={"provider": provider, "model": "m", "purpose": purpose},
        )
        run = AIRun.objects.create(
            edition=edition,
            model_configuration=configuration,
            prompt_template=prompt,
            idempotency_key=uuid.uuid4().hex,
            estimated_cost_usd=Decimal(cost),
            input_tokens=1000,
            output_tokens=500,
        )
        AIRun.objects.filter(pk=run.pk).update(created_at=at)

    def modal(usd, at):
        run = PipelineRun.objects.create(
            edition=edition,
            stage=PipelineRun.Stage.ALIGN,
            processor_version="offline-sentence",
            input_hash=uuid.uuid4().hex,
            idempotency_key=uuid.uuid4().hex,
            summary={"embedding": {"device": "modal", "modal_calls": 3, "usd": usd}},
        )
        PipelineRun.objects.filter(pk=run.pk).update(updated_at=at)

    return call, modal


def test_days_weeks_and_months_put_each_cost_in_its_own_bucket(ledger):
    call, modal = ledger
    call("openai", "1.00", NOW)
    call("openai", "0.50", NOW - timedelta(days=1))
    call("codex", "7.00", NOW - timedelta(days=2))  # Monday: still this week
    call("openai", "2.00", NOW - timedelta(days=3))  # Sunday: last week
    call("claude-code", "3.00", datetime(2026, 10, 30, tzinfo=UTC))  # last month
    modal("0.0400", NOW)

    days = spending_report.buckets("day", NOW)
    assert len(days) == 30 and days[-1].label == "18 Nov"
    assert days[-1].values["openai"] == Decimal("1.00")
    assert days[-1].values["modal"] == Decimal("0.04")
    assert days[-2].values["openai"] == Decimal("0.50")

    weeks = spending_report.buckets("week", NOW)
    assert len(weeks) == 12 and weeks[-1].start == datetime(2026, 11, 16, tzinfo=UTC)
    assert weeks[-1].billed == Decimal("1.54") and weeks[-1].plans == Decimal("7.00")
    assert weeks[-2].values["openai"] == Decimal("2.00")

    months = spending_report.buckets("month", NOW)
    assert [m.label for m in months[-2:]] == ["Oct 2026", "Nov 2026"]
    assert months[-1].billed == Decimal("3.54")
    assert months[-2].values["claude-code"] == Decimal("3.00")
    assert months[0].label == "Dec 2025"


def test_all_time_counts_every_month_not_only_this_one(ledger):
    call, modal = ledger
    call("openai", "1.00", NOW)
    call("openai", "9.00", datetime(2026, 8, 1, tzinfo=UTC))
    modal("0.5000", datetime(2026, 9, 1, tzinfo=UTC))
    spans = {span["name"]: span for span in spending_report.totals(NOW)}
    # only the OpenAI API is money; Modal's dollars are free credits used
    assert spans["All time"]["paid"] == "$10.00"
    assert spans["All time"]["credits"] == "$0.50"
    assert spans["This month"]["paid"] == "$1.00"
    assert spans["This month"]["of_credits"] == "$30.00"
    assert spans["Today"]["paid"] == "$1.00" and spans["Today"]["of_credits"] == ""


def test_the_chart_stacks_each_provider_in_its_own_colour_and_scales_to_the_peak(ledger):
    call, _ = ledger
    call("openai", "5.95", NOW)
    series = spending_report.buckets("day", NOW)
    chart = spending_report.chart(series, spending_report.BILLED)
    assert not chart["empty"]
    assert chart["ticks"][-1]["label"] == "$8.00"
    last = chart["columns"][-1]
    assert [s["provider"] for s in last["segments"]] == ["openai"]
    assert last["show_label"]
    assert chart["providers"] == [
        ("openai", "OpenAI API (paid)", 1),
        ("modal", "Modal GPU (free credits)", 2),
    ]


def _laptop(at):
    """An hour of the laptop's own jobs and an hour of chats, both on the Claude plan."""

    JobUse.objects.create(
        machine="yoga",
        provider="claude-code",
        account="claude-family",
        hour=at,
        purpose="lexicon_entry",
        model="claude-fable-5-2",
        calls=40,
        input_tokens=1000,
        output_tokens=500,
        list_usd=Decimal("200"),  # 6.00 at the Claude plan's 3%
    )
    ChatUse.objects.create(
        machine="yoga",
        provider="claude-code",
        account=".claude",
        hour=at,
        model="claude-fable-5-2",
        replies=7,
        output_tokens=2_500_000,  # 100.00 at list, 3.00 at the plan's share
    )


def test_the_laptops_jobs_and_the_chats_are_in_the_plan_bars_and_charted_by_place(ledger):
    call, _ = ledger
    call("claude-code", "1.00", NOW)
    call("openai", "2.00", NOW)
    _laptop(NOW.replace(minute=0))
    _laptop(NOW.replace(minute=0) - timedelta(days=40))  # before the days charted

    today = spending_report.buckets("day", NOW)[-1]
    assert today.values["claude-code"] == Decimal("10.00")
    assert today.plans == Decimal("10.00") and today.billed == Decimal("2.00")
    assert [today.values[origin] for origin in spending_report.ORIGINS] == [
        Decimal("1.00"),
        Decimal("6.00"),
        Decimal("3.00"),
    ]
    month = spending_report.buckets("month", NOW)
    assert month[-1].values["claude-code"] == Decimal("10.00")
    assert month[-2].values[spending_report.LAPTOP_JOBS] == Decimal("6.00")

    chart = spending_report.chart([today], spending_report.ORIGINS)
    assert chart["providers"] == [
        ("server-jobs", "Server jobs", 6),
        ("laptop-jobs", "Laptop jobs", 7),
        ("chats", "Chats", 8),
    ]
    assert chart["columns"][0]["total"] == "$10.00"

    spans = {span["name"]: span for span in spending_report.totals(NOW)}
    assert spans["Today"]["plans"] == "$10.00" and spans["All time"]["plans"] == "$19.00"
    # a cap holds this server's calls: what ran elsewhere is not counted against it
    assert budgets.spent("claude-code", NOW - timedelta(days=1)) == Decimal("1.00")


def test_what_it_went_on_says_where_each_job_ran(ledger):
    call, _ = ledger
    call("claude-code", "1.00", NOW)
    _laptop(NOW.replace(minute=0))
    lines = {
        (line["purpose"], line["where"]): line
        for line in spending_report.breakdown(NOW - timedelta(days=1))
    }
    assert lines[("Chats", "yoga")]["usd_label"] == "$3.00"
    assert lines[("Chats", "yoga")]["calls"] == "7"
    assert lines[("Chats", "yoga")]["tokens"] == "2,500,000"
    laptop = next(
        line for (_, where), line in lines.items() if where == "yoga" and line["calls"] == "40"
    )
    assert laptop["usd_label"] == "$6.00" and laptop["tokens"] == "1,500"
    assert laptop["provider_name"] == "Claude plan" and laptop["tag"] == "3% of API price"
    assert [where for _, where in lines if where == "server"] == ["server"]


def test_staff_see_the_page_and_save_caps_back_to_it(client, ledger):
    call, modal = ledger
    now = timezone.now()  # the page shows the days up to today
    call("openai", "1.25", now)
    modal("0.0300", now)
    assert client.get(reverse("catalog:spending")).status_code == 302  # not staff
    staff = get_user_model().objects.create_user("staff", password="x", is_staff=True)
    client.force_login(staff)
    for by in ("day", "week", "month", "nonsense"):
        assert client.get(reverse("catalog:spending"), {"by": by}).status_code == 200
    page = client.get(reverse("catalog:spending")).content.decode()
    assert "What it went on" in page and "Sentence alignment embeddings" in page
    assert "Modal GPU (free credits)" in page and "free credits, not charged" in page
    assert "billed in dollars" not in page
    assert "Plans, by where the calls ran" in page and "Laptop jobs" in page
    # a plan's dollars are a share of the API price, and the page says which
    assert "Plans, at their share of API prices" in page and "valued at" not in page
    assert "Claude 3%, Codex 6%, Gemini 3%" in page and "at 3–6% of API prices" in page
    assert "plan, counted at 6% of API prices" in page
    response = client.post(
        reverse("catalog:set-budgets"), {"cap-openai": "3", "return": "spending"}
    )
    assert response["Location"].endswith(reverse("catalog:spending") + "#caps")
