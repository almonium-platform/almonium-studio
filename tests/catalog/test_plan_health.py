"""One record says which plan accounts answer, and work that waits for a plan goes by it."""

from datetime import timedelta
from pathlib import Path

import pytest
from django.utils import timezone

from almonium_studio.ai.cli_calls import AllowanceUsedUp, NotSignedIn, on_open_account
from almonium_studio.ai.seats import Seat
from almonium_studio.catalog.models import PlanAccountPause, PlanRefusal, WaitingJob
from almonium_studio.config.celery import app
from almonium_studio.jobs import waiting
from almonium_studio.jobs.causes import Cause, causes_of
from almonium_studio.productions.production import _waits_again
from almonium_studio.spending import plan_health

pytestmark = pytest.mark.django_db
TASK = "almonium_studio.catalog.tasks.check_source_text"
LIMIT = "Codex returned no answer: You've hit your usage limit"


@pytest.fixture(autouse=True)
def accounts(settings):
    settings.CODEX_HOMES = ["/plans/one", "/plans/two"]
    settings.CLAUDE_CONFIG_DIRS = ["/plans/claude"]


@pytest.fixture
def sent(monkeypatch):
    messages = []
    monkeypatch.setattr(app, "send_task", lambda name, args=None, **rest: messages.append(args[0]))
    return messages


def call(refusing=(), plan="Codex", names=("one", "two"), scope="", asked=None):
    asked = [] if asked is None else asked

    def ask(account):
        asked.append(account.name)
        if account.name in refusing:
            raise RuntimeError(LIMIT)
        return {"status": "ok"}

    accounts = [Path("/plans") / name for name in names]
    return on_open_account(plan, accounts, ask, scope=scope, pause=lambda _: None)


def later(minutes):
    """Move every time on the record back, as if so many minutes had passed."""

    ago = timedelta(minutes=minutes)
    for row in PlanRefusal.objects.all():
        for name in ("refused_at", "last_refused_at", "ask_again_at", "trial_at"):
            if value := getattr(row, name):
                setattr(row, name, value - ago)
        row.save()


def test_one_refusal_closes_the_account_for_every_worker():
    asked = []
    assert call({"one"}, asked=asked)["plan_account"] == "two"
    # another worker has the record, not this process's memory
    assert call({"one"}, asked=asked)["plan_account"] == "two"
    assert asked == ["one", "two", "two"]
    assert plan_health.is_open("codex")

    with pytest.raises(AllowanceUsedUp):
        call({"one", "two"})
    assert not plan_health.is_open("codex")
    with pytest.raises(AllowanceUsedUp) as nobody:
        call(asked=asked)
    assert asked == ["one", "two", "two"], "a closed plan is not asked at all"
    assert plan_health.plan_of_error(str(nobody.value)) == "codex"


def test_one_call_in_five_minutes_looks_and_its_answer_opens_the_account():
    with pytest.raises(AllowanceUsedUp):
        call({"one"}, names=["one"])
    later(6)
    assert plan_health.may_ask("codex", "one")
    assert not plan_health.may_ask("codex", "one"), "the second caller does not look too"
    later(6)
    assert call(names=["one"])["plan_account"] == "one"
    assert not PlanRefusal.objects.exists()


def test_an_answer_to_a_call_made_before_the_refusal_opens_nothing():
    asked_at = timezone.now() - timedelta(minutes=10)
    plan_health.refused("codex", "one", LIMIT)
    plan_health.answered("codex", "one", asked_at)
    assert PlanRefusal.objects.exists()


def test_a_meter_with_room_opens_the_account_whatever_reset_was_announced():
    plan_health.refused("codex", "one", LIMIT)
    plan_health.meter_read("codex", "one", week_percent=3)
    assert PlanRefusal.objects.exists(), "the reading may be from before the refusal"
    later(3)
    plan_health.meter_read("codex", "one", week_percent=100)
    plan_health.meter_read("codex", "one", week_percent=40, session_percent=100)
    assert PlanRefusal.objects.exists()
    plan_health.meter_read("codex", "one", week_percent=3)
    assert not PlanRefusal.objects.exists()


def test_fable_used_up_leaves_the_accounts_other_models_open():
    with pytest.raises(AllowanceUsedUp):
        call({"claude"}, plan="Claude", names=["claude"], scope="fable")
    fable = plan_health.plan_of_seat(Seat("claude-code", "claude-fable-5-2", ""))
    opus = plan_health.plan_of_seat(Seat("claude-code", "claude-opus-5-6", ""))
    assert (fable, opus) == ("claude-code:fable", "claude-code")
    assert (plan_health.is_open(fable), plan_health.is_open(opus)) == (False, True)
    assert call(plan="Claude", names=["claude"])["status"] == "ok"
    assert not plan_health.is_open(fable), "another model's answer says nothing of Fable"
    later(3)
    plan_health.meter_read("claude-code", "claude", week_percent=50, fable_week_percent=100)
    assert not plan_health.is_open(fable)
    plan_health.meter_read("claude-code", "claude", week_percent=50, fable_week_percent=0)
    assert plan_health.is_open(fable)


def test_a_login_lost_on_one_machine_closes_nothing_for_the_others():
    def ask(account):
        raise NotSignedIn("The Gemini plan is not signed in")

    with pytest.raises(AllowanceUsedUp):
        on_open_account("Gemini", [Path("agy")], ask, pause=lambda _: None)
    assert not PlanRefusal.objects.exists()


def test_a_record_that_cannot_be_read_costs_neither_the_call_nor_its_answer(monkeypatch):
    def away(*args, **kwargs):
        raise OSError("no database")

    for name in ("may_ask", "answered", "refused"):
        monkeypatch.setattr(plan_health, name, away)
    asked = []
    assert call({"one"}, asked=asked)["plan_account"] == "two"
    assert call({"one"}, asked=asked)["plan_account"] == "two"
    assert asked == ["one", "two", "two"], "this process remembers by itself"


class _Task:
    name = TASK
    MaxRetriesExceededError = RuntimeError
    max_retries = 96

    def __init__(self, retries=0):
        self.request = type("Request", (), {"retries": retries})()


def test_held_jobs_wait_for_the_plan_however_long_and_go_together_when_it_answers(sent):
    for account in ("one", "two"):
        plan_health.refused("codex", account, LIMIT)
    # past the task's tries: a plan's wait does not count against them
    for job in ("a", "b", "c"):
        waiting.hold(_Task(retries=96), [job], plan="codex", seconds=1800)
    waiting.later(TASK, ["other"], seconds=0)
    WaitingJob.objects.update(due_at=timezone.now() - timedelta(days=6))

    assert waiting.send_due() == 1
    assert sent == ["other"]
    assert waiting.overdue() == [], "a closed plan is not a clock that is down"

    # one goes to look, not all, and no second one until the next time
    later(6)
    assert waiting.send_due() == 1
    assert waiting.send_due() == 0
    assert len(sent) == 2

    plan_health.answered("codex", "two", timezone.now())
    assert waiting.send_due() == 2
    assert sorted(sent) == ["a", "b", "c", "other"]
    assert not WaitingJob.objects.exists()


def test_a_job_held_while_its_plan_answers_is_run_again_on_time_and_counted():
    waiting.hold(_Task(retries=1), ["a"], plan="codex", seconds=1800)
    wait = WaitingJob.objects.get()
    assert (wait.plan, wait.tries) == ("", 2)
    assert wait.due_at > timezone.now() + timedelta(minutes=29)


def test_a_plan_with_every_account_paused_is_closed_and_not_tried(sent):
    for account in ("one", "two"):
        PlanAccountPause.objects.create(provider="codex", account=account)
    waiting.hold(_Task(), ["a"], plan="codex", seconds=1800)
    WaitingJob.objects.update(due_at=timezone.now() - timedelta(hours=1))
    assert waiting.send_due() == 0
    PlanAccountPause.objects.filter(account="one").delete()
    assert waiting.send_due() == 1


def test_a_book_goes_on_when_the_plan_that_refused_it_answers():
    error = f"Allowance used up: {LIMIT}"
    assert causes_of(error) == {Cause.ALLOWANCE, Cause.CODEX_USED_UP}
    long_ago = timezone.now() - timedelta(days=3)
    for account in ("one", "two"):
        plan_health.refused("codex", account, LIMIT)
    assert _waits_again(error, long_ago) == "Going on as soon as the plan answers"
    plan_health.answered("codex", "one", timezone.now())
    assert _waits_again(error, long_ago) == ""
    # a refusal no plan is named in, the network's, is tried again by the clock as before
    assert _waits_again("Network unreachable: x", timezone.now()).startswith("Trying again at")
    assert _waits_again("Network unreachable: x", long_ago) == ""


def test_the_dashboard_says_an_account_is_used_up(client, django_user_model):
    from almonium_studio.catalog.models import PlanMeterReading

    PlanMeterReading.objects.create(provider="codex", account="one", week_percent=100)
    plan_health.refused("codex", "one", LIMIT)
    client.force_login(django_user_model.objects.create_user(username="staff", is_staff=True))
    page = client.get("/").content.decode()
    assert "Used up since" in page
    assert "1 of 1 on, 1 used up" in page
