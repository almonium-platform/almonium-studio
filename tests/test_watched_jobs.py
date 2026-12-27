"""A job whose worker stops under it is started again by itself (jobs/watch.py)."""

from __future__ import annotations

import ast
import inspect
import time
from datetime import timedelta

import pytest
from django.conf import settings as django_settings
from django.db import OperationalError
from django.utils import timezone

from almonium_studio.catalog.models import Edition, PipelineRun, WaitingJob, Work
from almonium_studio.config import settings as config
from almonium_studio.config.celery import app
from almonium_studio.jobs import waiting, watch
from almonium_studio.jobs.causes import Cause, causes_of

TASK = "almonium_studio.catalog.tasks.audit_edition_fidelity"


class _Task:
    """What ``watched`` reads of a bound task."""

    name = TASK
    max_retries = None

    def __init__(self, retries=0):
        self.request = type("Request", (), {"retries": retries})()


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


def _run(status=PipelineRun.Status.QUEUED, *, silent_for: timedelta | None = None, **summary):
    work, _ = Work.objects.get_or_create(slug="road", defaults={"title": "The Road"})
    edition, _ = Edition.objects.get_or_create(
        work=work, slug="road-en-original-b1", defaults={"title": "The Road", "language": "en"}
    )
    run = PipelineRun.objects.create(
        edition=edition,
        stage=PipelineRun.Stage.ADAPT,
        idempotency_key=f"watched:{PipelineRun.objects.count()}",
        status=status,
        summary=summary,
    )
    if silent_for is not None:
        PipelineRun.objects.filter(pk=run.pk).update(updated_at=timezone.now() - silent_for)
        run.refresh_from_db()
    return run


def _note():
    return WaitingJob.objects.get(task=TASK)


@pytest.mark.django_db
def test_a_job_at_work_leaves_a_note_for_the_clock_and_takes_it_away_when_it_ends(sent):
    run = _run()
    args = [str(run.pk)]

    with watch.watched(_Task(retries=2), args, run.pk) as ours:
        assert ours
        note = _note()
        # the clock would send exactly this job, counted as the same try, once it has heard
        # nothing from it for SILENT
        assert (note.arguments, note.tries) == (args, 2)
        assert timedelta(minutes=4) < note.due_at - timezone.now() <= watch.SILENT
        assert waiting.send_due() == 0

    assert not WaitingJob.objects.exists() and sent == []


@pytest.mark.django_db
def test_a_job_that_fails_takes_its_note_away_too():
    run = _run()

    with pytest.raises(ValueError), watch.watched(_Task(), [str(run.pk)], run.pk):
        raise ValueError("the text changed")

    assert not WaitingJob.objects.exists()


@pytest.mark.django_db
def test_a_job_whose_worker_stopped_is_sent_again_and_takes_its_run_back(sent):
    run = _run(PipelineRun.Status.RUNNING, silent_for=timedelta(minutes=6))
    args = [str(run.pk)]
    # what a worker that stopped in the middle leaves: the run "running", and its note, due
    watch._note(TASK, args, 0)
    WaitingJob.objects.update(due_at=timezone.now() - timedelta(seconds=1))

    assert waiting.send_due() == 1
    assert sent == [(TASK, args, 0)]

    # the job the clock sent finds the run silent, puts it back and does it
    with watch.watched(_Task(), args, run.pk) as ours:
        assert ours
        run.refresh_from_db()
        assert run.status == PipelineRun.Status.QUEUED
        assert run.summary["taken_back"] == 1


@pytest.mark.django_db
def test_a_run_another_worker_is_touching_is_left_and_looked_at_again_later(sent):
    run = _run(PipelineRun.Status.RUNNING, silent_for=timedelta(minutes=4))

    with watch.watched(_Task(), [str(run.pk)], run.pk) as ours:
        assert not ours

    run.refresh_from_db()
    assert run.status == PipelineRun.Status.RUNNING and "taken_back" not in run.summary
    # it may be a dead worker's that has not been silent long enough yet: the note stays
    assert timedelta(minutes=4) < _note().due_at - timezone.now() <= watch.SILENT


@pytest.mark.django_db
def test_a_finished_run_is_nobody_elses_and_the_job_decides_for_itself():
    for status in (PipelineRun.Status.SUCCEEDED, PipelineRun.Status.FAILED):
        run = _run(status, silent_for=timedelta(hours=1))
        with watch.watched(_Task(), [str(run.pk)], run.pk) as ours:
            assert ours
        run.refresh_from_db()
        assert run.status == status
    assert not WaitingJob.objects.exists()


@pytest.mark.django_db
def test_a_run_that_lost_its_worker_three_times_is_closed_and_not_started_for_ever():
    run = _run(
        PipelineRun.Status.RUNNING,
        silent_for=timedelta(minutes=6),
        taken_back=watch.TAKEN_BACK_AT_MOST,
    )

    with watch.watched(_Task(), [str(run.pk)], run.pk) as ours:
        # the job is let through and finds nothing queued to take
        assert ours

    run.refresh_from_db()
    assert run.status == PipelineRun.Status.FAILED and run.finished_at
    assert Cause.LEFT_BEHIND in causes_of(run.error)
    assert "started again 3 times" in run.error
    assert not WaitingJob.objects.exists()


@pytest.mark.django_db
def test_the_note_and_a_wait_the_job_asks_for_itself_do_not_remove_each_other():
    run = _run()
    args = [str(run.pk)]

    with watch.watched(_Task(), args, run.pk):
        # the job has nothing to do yet and asks to be run again (a held plan, say)
        waiting.later(TASK, args, seconds=900)
        assert WaitingJob.objects.count() == 2

    wait = WaitingJob.objects.get()
    assert timedelta(minutes=14) < wait.due_at - timezone.now() <= timedelta(minutes=15)


@pytest.mark.django_db
def test_a_job_that_decides_for_itself_is_only_sent_again():
    run = _run(PipelineRun.Status.RUNNING, silent_for=timedelta(minutes=6))

    # without a run, and with take=False, a running run is the job's own business
    with watch.watched(_Task(), [str(run.pk)]) as ours:
        assert ours and WaitingJob.objects.count() == 1
    with watch.watched(_Task(), [str(run.pk)], run.pk, take=False) as ours:
        assert ours

    run.refresh_from_db()
    assert run.status == PipelineRun.Status.RUNNING and "taken_back" not in run.summary


def _patiently(ask):
    """The test's database lets one connection at a time at a table and turns the other away
    instead of having it wait; the thread that gives the signs of life has its own."""

    for _ in range(100):
        try:
            return ask()
        except OperationalError:
            time.sleep(0.02)
    return ask()


@pytest.mark.django_db(transaction=True)
def test_a_living_job_touches_its_run_and_moves_its_note_forward():
    run = _run(PipelineRun.Status.RUNNING)
    args = [str(run.pk)]
    before = run.updated_at

    with watch.watched(_Task(), args, run.pk, take=False, every=0.05):
        first = _patiently(_note).due_at
        # somebody else's copy of the job ended and took the note away: the next sign of
        # life writes it again
        _patiently(WaitingJob.objects.all().delete)
        moved_on = WaitingJob.objects.filter(due_at__gt=first)
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            _patiently(run.refresh_from_db)
            if run.updated_at > before and _patiently(moved_on.all().exists):
                break
            time.sleep(0.05)
        assert run.updated_at > before
        assert _patiently(_note).due_at > first

    assert not WaitingJob.objects.exists()


@pytest.mark.django_db
def test_a_fidelity_check_a_release_stopped_is_done_when_the_clock_sends_it(monkeypatch):
    """25 December 2026: six checks stood "running" for 78 minutes and were started by hand."""

    from almonium_studio.levels import fidelity_audit, tasks

    done = []

    def audit(run_id):
        done.append(PipelineRun.objects.get(pk=run_id).status)

    monkeypatch.setattr(fidelity_audit, "run_edition_audit", audit)
    stopped = _run(PipelineRun.Status.RUNNING, silent_for=timedelta(minutes=6))
    alive = _run(PipelineRun.Status.RUNNING, silent_for=timedelta(seconds=30))

    tasks.audit_edition_fidelity.run(str(alive.pk))
    assert done == []

    tasks.audit_edition_fidelity.run(str(stopped.pk))
    # the check finds its run queued, as it takes it up from there
    assert done == [PipelineRun.Status.QUEUED]
    # only the check another worker has is looked at again
    assert [note.arguments for note in WaitingJob.objects.all()] == [[str(alive.pk)]]


@pytest.mark.django_db
def test_a_translation_reading_in_other_hands_is_looked_at_again(monkeypatch, settings):
    from almonium_studio.translations import tasks, translation_review

    run = _run(PipelineRun.Status.RUNNING)
    settings.TRANSLATION_REVIEW_WORKERS = 1
    monkeypatch.setattr(translation_review, "review_translation", lambda *a, **k: run)

    tasks.review_edition_translation.run("an-edition", [3])

    wait = WaitingJob.objects.get()
    assert wait.arguments == ["an-edition", [3]]
    assert timedelta(minutes=4) < wait.due_at - timezone.now() <= watch.SILENT

    # a reading that is done, or failed, is not asked for again
    WaitingJob.objects.all().delete()
    run.status = PipelineRun.Status.SUCCEEDED
    tasks.review_edition_translation.run("an-edition", [3])
    assert not WaitingJob.objects.exists()


@pytest.mark.django_db
def test_a_reading_whose_worker_is_told_to_finish_is_sent_to_another(monkeypatch, settings):
    from almonium_studio.jobs.handover import HandedOver
    from almonium_studio.translations import tasks, translation_review

    def told(*args, **kwargs):
        raise HandedOver

    settings.TRANSLATION_REVIEW_WORKERS = 1
    monkeypatch.setattr(translation_review, "review_translation", told)

    tasks.review_edition_translation.run("an-edition", [3])

    wait = WaitingJob.objects.get()
    assert (wait.task, wait.arguments) == (
        tasks.review_edition_translation.name,
        ["an-edition", [3]],
    )
    assert wait.due_at <= timezone.now() + timedelta(seconds=1)


@pytest.mark.django_db
@pytest.mark.parametrize("job", ["translate_edition_on_plan", "translate_edition_inline"])
def test_what_follows_a_translation_is_started_by_the_job_that_wrote_its_last_chapter(
    job, monkeypatch
):
    from types import SimpleNamespace

    from almonium_studio.catalog.models import AIRun
    from almonium_studio.jobs.handover import HandedOver
    from almonium_studio.translations import ai_translation, tasks, translation_jobs

    task = getattr(tasks, job)
    followed, became = [], []
    for module in (tasks, translation_jobs):
        monkeypatch.setattr(module, "continue_after_translation", followed.append)
    for later in ("analyze_edition_lexicon", "analyze_edition_source_quality"):
        monkeypatch.setattr(getattr(tasks, later), "delay", lambda *a: None)

    def writing(*args, **kwargs):
        outcome = became.pop(0)
        if outcome is HandedOver:
            raise HandedOver
        return SimpleNamespace(status=outcome, id="a-run")

    monkeypatch.setattr(ai_translation, "run_translation_inline", writing)
    args = ["an-edition", "codex"]

    # this worker was told to finish: the job goes to another at once, and nothing follows
    became.append(HandedOver)
    task.run(*args)
    wait = WaitingJob.objects.get()
    assert (wait.task, wait.arguments) == (task.name, args)
    assert wait.due_at <= timezone.now() + timedelta(seconds=1)
    assert followed == []

    # another worker is writing it: it is looked at again once that one would have fallen
    # silent, and a job that only found it busy starts nothing
    WaitingJob.objects.all().delete()
    became.append(AIRun.Status.SUBMITTED)
    task.run(*args)
    wait = WaitingJob.objects.get()
    assert timedelta(minutes=4) < wait.due_at - timezone.now() <= watch.SILENT
    assert followed == []

    # written to its end here
    WaitingJob.objects.all().delete()
    became.append(AIRun.Status.SUCCEEDED)
    task.run(*args)
    assert followed == ["an-edition"] and not WaitingJob.objects.exists()


def test_a_reading_is_taken_over_as_soon_as_its_note_brings_the_job_back():
    from almonium_studio.translations import translation_review

    # the clock sends the job SILENT after its last sign of life; a longer wait here and the
    # job would find the reading "still running" and leave it
    assert translation_review.TAKEN_OVER_AFTER <= watch.SILENT


# What a job calls to be watched: ``watched`` itself, or the one way a translation is written
# (translations/tasks.py), which is under it.
WATCHES = {"watched", "_written_here"}

# Jobs of the plans queue that are not watched, and why.
NOT_WATCHED = {
    # a tick: short, and the clock sends the next one whatever became of this one
    "produce_edition",
    # hands the writing of a translation to translate_edition_inline, which is watched, or
    # to a Batch at the provider that is asked after by itself
    "prepare_translation",
    # these wait on a Batch at the provider and ask again by themselves
    "prepare_ai_alignment",
    "poll_ai_alignment_batch",
    # one small call for a reader's upload; a failed one is asked for again from the page
    "detect_edition_metadata",
    # a question keeps a claim of its own and is sent again when the claim runs out
    # (outside_calls.answer_queued, ``redispatch_at``)
    "answer_outside_request",
    # a work without a cover stays pending for the next publication or choose_covers
    "choose_work_cover",
    # The backend leases one author for an hour. The next tick reclaims expired leases.
    "introduce_author",
}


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


def test_a_plan_that_refuses_is_not_logged_as_a_fault_of_the_job():
    """Celery logs what a task ``throws`` at INFO; anything else is an error and alerts."""

    import logging
    from types import SimpleNamespace

    from celery.app.trace import get_log_policy

    from almonium_studio.ai.cli_calls import AllowanceUsedUp, NetworkDown

    raised = SimpleNamespace(internal=False)
    for name, task in _plans_tasks().items():
        for refusal in (AllowanceUsedUp("the week is used up"), NetworkDown("no route")):
            assert get_log_policy(task, raised, refusal).severity == logging.INFO, name
        assert get_log_policy(task, raised, ValueError("a fault")).severity == logging.ERROR, name


def test_a_reading_overtaken_by_a_correction_is_not_logged_as_a_fault():
    import logging
    from types import SimpleNamespace

    from celery.app.trace import get_log_policy

    from almonium_studio.ai.cli_calls import AllowanceUsedUp
    from almonium_studio.difficulty import tasks as difficulty_tasks
    from almonium_studio.difficulty.chapter_analysis import (
        AnalysisRejected,
        ReadingBusy,
        StaleAnalysis,
    )

    raised = SimpleNamespace(internal=False)
    for task in (
        difficulty_tasks.analyze_edition_chapters,
        difficulty_tasks.project_chapter_analysis,
    ):
        for no_fault in (
            StaleAnalysis("Text changed before chapter results could be projected."),
            ReadingBusy("Assessment already running"),
            AllowanceUsedUp("the week is used up"),
        ):
            assert get_log_policy(task, raised, no_fault).severity == logging.INFO
        # an answer the judges got wrong is still a fault
        rejected = AnalysisRejected("The judges read a chapter in other windows than its plan.")
        assert get_log_policy(task, raised, rejected).severity == logging.ERROR


def test_every_job_of_the_plans_queue_is_watched_or_named_here_with_its_reason():
    """A new long job that nobody watches stays "running" for ever when a release stops it."""

    tasks = _plans_tasks()
    watched = {
        name
        for name, task in tasks.items()
        for node in ast.walk(ast.parse(inspect.getsource(inspect.unwrap(task.run)).lstrip()))
        # a translation's two jobs are watched in the one place that writes it
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") in WATCHES
    }
    assert {"audit_edition_fidelity", "analyze_edition_chapters", "check_source_text"} <= watched
    unwatched = set(tasks) - watched
    assert unwatched == NOT_WATCHED & set(tasks), (
        f"put jobs.watch.watched around the work of: {sorted(unwatched - NOT_WATCHED)}"
    )


@pytest.mark.django_db
def test_a_job_whose_piece_is_another_workers_is_put_back_and_looks_again_uncounted():
    from almonium_studio.jobs.causes import StillRunning

    run = _run()
    args = [str(run.pk)]

    with watch.watched(_Task(retries=1), args, run.pk):
        PipelineRun.objects.filter(pk=run.pk).update(status=PipelineRun.Status.RUNNING)
        raise StillRunning("The writing of a chapter")

    run.refresh_from_db()
    assert run.status == PipelineRun.Status.QUEUED and "taken_back" not in run.summary
    wait = WaitingJob.objects.get()
    assert (wait.task, wait.arguments, wait.tries) == (TASK, args, 1)
    # by then the piece is done, or its worker has been silent long enough to be replaced
    assert timedelta(minutes=4) < wait.due_at - timezone.now() <= watch.SILENT


@pytest.mark.django_db
def test_a_run_that_waited_long_for_a_worker_does_not_look_silent_once_it_is_taken():
    run = _run(silent_for=timedelta(hours=1))

    with watch.watched(_Task(), [str(run.pk)], run.pk):
        # the way every job claims its run: the status alone
        PipelineRun.objects.filter(pk=run.pk).update(status=PipelineRun.Status.RUNNING)
        assert not watch.take_back(run.pk)
