"""A job that waits is a row the clock sends, not a delayed message a worker holds."""

from __future__ import annotations

import ast
import inspect
import logging
from datetime import timedelta
from io import StringIO
from pathlib import Path

import pytest
from django.conf import settings as django_settings
from django.core.management import call_command
from django.utils import timezone

from almonium_studio.catalog.management.commands import factory_tick, production_clock
from almonium_studio.catalog.models import WaitingJob
from almonium_studio.config import settings as config
from almonium_studio.config.celery import app
from almonium_studio.jobs import waiting

SOURCE = Path(__file__).resolve().parents[1] / "src" / "almonium_studio"
TASK = "almonium_studio.catalog.tasks.check_source_text"


@pytest.fixture
def sent(monkeypatch):
    """What was sent to the queue, as (task name, arguments, retries)."""

    messages = []
    monkeypatch.setattr(
        app,
        "send_task",
        lambda name, args=None, retries=0, **rest: messages.append((name, args, retries)),
    )
    return messages


def _due(wait, seconds_ago):
    WaitingJob.objects.filter(pk=wait.pk).update(
        due_at=timezone.now() - timedelta(seconds=seconds_ago)
    )


class _Task:
    """What ``run_again`` reads of a bound task."""

    name = TASK
    MaxRetriesExceededError = RuntimeError

    def __init__(self, retries=0, max_retries=None):
        self.request = type("Request", (), {"retries": retries})()
        self.max_retries = max_retries


@pytest.mark.django_db
def test_a_wait_is_one_row_however_often_the_job_asks(sent):
    before = timezone.now()
    waiting.later(TASK, ["run-1"], seconds=60)
    wait = waiting.later(TASK, ["run-1"], seconds=900, tries=2)
    waiting.later(TASK, ["run-2"], seconds=60)

    assert WaitingJob.objects.count() == 2
    assert wait.arguments == ["run-1"] and wait.tries == 2
    assert timedelta(seconds=899) < wait.due_at - before < timedelta(seconds=905)
    # nothing is sent to the queue while it waits: no worker holds anything
    assert sent == []


@pytest.mark.django_db
def test_the_clock_sends_what_is_due_once_and_leaves_what_is_not(sent):
    due = waiting.later(TASK, ["due"], seconds=60, tries=3)
    waiting.later(TASK, ["not yet"], seconds=60)
    _due(due, 1)

    assert waiting.send_due() == 1
    assert waiting.send_due() == 0

    # it goes out under the task's name, so the routes send it to its queue, and carries
    # how often it waited
    assert sent == [(TASK, ["due"], 3)]
    assert list(WaitingJob.objects.values_list("arguments", flat=True)) == [["not yet"]]


@pytest.mark.django_db
def test_a_wait_the_queue_could_not_take_stays_for_the_next_round(monkeypatch):
    def away(name, **options):
        raise OSError("the queue is away")

    _due(waiting.later(TASK, ["kept"], seconds=60), 1)
    monkeypatch.setattr(app, "send_task", away)

    with pytest.raises(OSError):
        waiting.send_due()

    assert WaitingJob.objects.count() == 1


@pytest.mark.django_db
def test_a_job_that_waits_counts_against_the_tasks_tries():
    waiting.run_again(_Task(retries=4, max_retries=5), ["run"], seconds=30)
    assert WaitingJob.objects.get().tries == 5

    # past them it is not run again: the cause is raised, or Celery's own error
    busy = ValueError("still busy")
    with pytest.raises(ValueError) as raised:
        waiting.run_again(_Task(retries=5, max_retries=5), ["run"], seconds=30, cause=busy)
    assert raised.value is busy
    with pytest.raises(RuntimeError, match="waited 5 times"):
        waiting.run_again(_Task(retries=5, max_retries=5), ["run"], seconds=30)
    # a task without a limit waits as often as it has to
    waiting.run_again(_Task(retries=10_000), ["run"], seconds=30)
    assert WaitingJob.objects.get().tries == 10_001


@pytest.mark.django_db
def test_a_wait_ten_minutes_past_its_time_is_overdue():
    late = waiting.later(TASK, ["late"], seconds=60)
    _due(late, 11 * 60)
    _due(waiting.later(TASK, ["just due"], seconds=60), 9 * 60)
    waiting.later(TASK, ["waiting"], seconds=60)

    assert waiting.overdue() == [late]


@pytest.mark.django_db
def test_one_round_by_hand_sends_the_waits_and_the_ticks(sent):
    _due(waiting.later(TASK, ["by hand"], seconds=60), 1)
    out = StringIO()

    call_command("production_clock", "--once", stdout=out)

    assert out.getvalue().strip() == "Sent 1 waiting job(s) and a tick to 0 production(s)."
    assert sent == [(TASK, ["by hand"], 0)]


class _Stop(Exception):
    pass


def test_waits_that_cannot_be_sent_do_not_cost_the_productions_their_ticks(monkeypatch, caplog):
    rounds = []

    def broken():
        raise OSError("no database")

    now = [0.0]

    def sleep(seconds):
        now[0] += seconds
        if rounds.count("ticks") == 2:
            raise _Stop

    monkeypatch.setattr(production_clock, "close_text_jobs_left_behind", lambda: 0)
    monkeypatch.setattr(production_clock, "restart_readings_left_behind", lambda: 0)
    monkeypatch.setattr(production_clock, "send_due", broken)
    monkeypatch.setattr(production_clock, "send_ticks", lambda: rounds.append("ticks") or 4)
    monkeypatch.setattr(production_clock, "look", lambda: 0)
    monkeypatch.setattr(production_clock, "look_at_queues", lambda: 0)
    monkeypatch.setattr(production_clock.time, "sleep", sleep)
    monkeypatch.setattr(production_clock.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(production_clock.connections, "close_all", lambda: rounds.append("closed"))

    with caplog.at_level(logging.ERROR), pytest.raises(_Stop):
        call_command("production_clock", stdout=StringIO())

    assert rounds == ["closed", "ticks", "closed", "ticks"]
    assert "could not send the waiting jobs" in caplog.text


@pytest.mark.django_db
def test_the_factory_pass_sends_overdue_waits_and_says_the_clock_is_down(
    sent, monkeypatch, settings, caplog
):
    settings.FACTORY_ENABLED = False
    for name in ("recover_due", "check_translations"):
        monkeypatch.setattr(factory_tick, name, lambda: None)
    monkeypatch.setattr(factory_tick.book_senses, "recover_due", lambda: None)
    monkeypatch.setattr(factory_tick.translation_cefr, "dispatch_due", lambda: None)
    monkeypatch.setattr(factory_tick, "record_if_due", lambda: None)
    monkeypatch.setattr(factory_tick.book_examples, "tick", lambda: {})
    _due(waiting.later(TASK, ["late"], seconds=60), 30 * 60)

    with caplog.at_level(logging.ERROR):
        call_command("factory_tick", stdout=StringIO())

    assert "1 waiting job(s) are overdue" in caplog.text and "production_clock" in caplog.text
    assert sent == [(TASK, ["late"], 0)]

    # with nothing overdue the pass sends nothing: the clock does
    caplog.clear()
    _due(waiting.later(TASK, ["due"], seconds=60), 5)
    with caplog.at_level(logging.ERROR):
        call_command("factory_tick", stdout=StringIO())
    assert len(sent) == 1 and "overdue" not in caplog.text


def _plans_tasks() -> dict:
    """Every task that can be sent to the plans queue, by the name of its function."""

    models = {
        "quality": "gpt-5.6-terra",
        "draft": "gpt-5.6-luna",
        "primary": "gpt-5.6-luna",
        "escalation": "gpt-5.6-terra",
        "metadata": "gpt-5.6-luna",
    }
    plans = (config.PLAN_QUEUE, config.LOCAL_PLAN_QUEUE)
    names = (
        set(config.plan_task_routes("codex:gpt-6-astra"))
        | set(config.step_task_routes(models, plans="codex"))
        | {
            name
            for name, route in django_settings.CELERY_TASK_ROUTES.items()
            if route["queue"] in plans
        }
    )
    app.loader.import_default_modules()
    return {name.rsplit(".", 1)[1]: app.tasks[name] for name in names}


def test_no_job_of_the_plans_queue_waits_in_a_workers_memory():
    """A delayed retry there is held for hours by a worker finishing its jobs at a release."""

    tasks = _plans_tasks()
    assert {"check_source_text", "produce_edition", "adjudicate_sentence_alignment"} <= set(tasks)
    asking = {
        name
        for name, task in tasks.items()
        for node in ast.walk(ast.parse(inspect.getsource(inspect.unwrap(task.run)).lstrip()))
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "retry"
    }
    assert asking == set(), f"use jobs.waiting.run_again, not a retry, in: {sorted(asking)}"

    for options in (task for task in tasks.values()):
        assert not getattr(options, "autoretry_for", ()), options.name


def test_nothing_sends_a_job_of_the_plans_queue_with_a_delay():
    tasks = set(_plans_tasks())
    delayed = []
    for path in sorted(SOURCE.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text())):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
                continue
            if node.func.attr != "apply_async":
                continue
            if not any(keyword.arg in ("countdown", "eta") for keyword in node.keywords):
                continue
            target = node.func.value
            name = target.id if isinstance(target, ast.Name) else getattr(target, "attr", "")
            if name in tasks:
                delayed.append(f"{path.relative_to(SOURCE)}:{node.lineno} {name}")
    assert delayed == [], f"use jobs.waiting.later, not a countdown: {delayed}"


@pytest.mark.django_db
@pytest.mark.parametrize("busy_with", ["AnalysisBusy", "ReadingBusy"])
def test_a_chapter_reading_that_is_busy_waits_as_a_row_and_never_gives_up(monkeypatch, busy_with):
    # 26 December 2026: it gave up after 25 waits, minutes after a release had stopped the
    # worker it was waiting for, and twelve books were left half read
    from almonium_studio.difficulty import chapter_analysis, tasks

    def busy(run_id):
        raise getattr(chapter_analysis, busy_with)("another worker is reading it")

    monkeypatch.setattr(chapter_analysis, "analyze_chapters", busy)

    tasks.analyze_edition_chapters.apply(args=["run-1"], retries=25, throw=True)

    wait = WaitingJob.objects.get()
    assert (wait.task.rsplit(".", 1)[1], wait.arguments, wait.tries) == (
        "analyze_edition_chapters",
        ["run-1"],
        25,
    )
    assert timedelta(minutes=4) < wait.due_at - timezone.now() <= timedelta(minutes=5)


@pytest.mark.django_db
def test_a_batch_of_the_alignment_is_polled_through_a_row(sent, settings):
    from types import SimpleNamespace

    from almonium_studio.alignment import tasks
    from almonium_studio.catalog.models import AIRun

    settings.OPENAI_BATCH_POLL_SECONDS = 60
    submitted = SimpleNamespace(id="ai-run-1", status=AIRun.Status.SUBMITTED, request_payload={})

    tasks._follow_alignment(submitted)

    wait = WaitingJob.objects.get()
    assert (wait.task.rsplit(".", 1)[1], wait.arguments) == (
        "poll_ai_alignment_batch",
        ["ai-run-1"],
    )
    assert sent == []


@pytest.mark.django_db
def test_many_small_changes_ask_for_one_refresh(sent):
    name = "almonium_studio.catalog.tasks.refresh_edition_after_revision"
    waiting.once(name, ["book"], seconds=60)
    first = WaitingJob.objects.get().due_at
    waiting.once(name, ["book"], seconds=60)

    # the second does not push the first back, or a long pass would never be followed by one
    assert WaitingJob.objects.get().due_at == first
    WaitingJob.objects.update(due_at=timezone.now())
    assert waiting.send_due() == 1

    # a change made after the sending has one of its own
    waiting.once(name, ["book"], seconds=60)
    assert WaitingJob.objects.count() == 1
