"""A job gives the rest of its work to another worker when its own is told to finish
(jobs/handover.py)."""

from __future__ import annotations

import os
from datetime import timedelta

import pytest
from django.utils import timezone

from almonium_studio.catalog.models import Edition, PipelineRun, WaitingJob, Work
from almonium_studio.config.celery import app
from almonium_studio.jobs import handover, waiting, watch

TASK = "almonium_studio.catalog.tasks.audit_edition_fidelity"


class _Task:
    name = TASK
    max_retries = None

    def __init__(self, retries=0):
        self.request = type("Request", (), {"retries": retries})()


@pytest.fixture
def flag_files(tmp_path, monkeypatch):
    monkeypatch.setattr(handover.tempfile, "gettempdir", lambda: str(tmp_path))
    return tmp_path


def test_nobody_was_told_anything_until_the_worker_is_told_to_finish(flag_files):
    assert not handover.asked()
    handover.leave_if_asked()

    # what Celery calls in the worker's main process when it is told to stop
    handover._told_to_finish(sig="SIGTERM", how="Warm", exitcode=0)

    assert handover.asked()
    with pytest.raises(handover.HandedOver):
        handover.leave_if_asked()

    # a worker that starts with the same process number was not told
    handover._not_told_yet()
    assert not handover.asked()


def test_a_job_in_a_process_the_worker_started_hears_it_too(flag_files):
    handover._file(os.getppid()).touch()

    assert handover.asked()


def test_being_handed_over_is_not_a_fault_a_job_closes_its_run_for():
    # the jobs mark a run failed on any Exception; this must pass them by
    assert not issubclass(handover.HandedOver, Exception)


def test_every_worker_learns_to_say_it_was_told():
    assert "almonium_studio.jobs.handover" in app.conf.imports


@pytest.mark.django_db
def test_a_job_handed_over_leaves_its_run_queued_and_is_sent_again_at_once(monkeypatch):
    messages = []
    monkeypatch.setattr(
        app,
        "send_task",
        lambda name, args=None, retries=0, **rest: messages.append((name, args, retries)),
    )
    work = Work.objects.create(slug="road", title="The Road")
    edition = Edition.objects.create(
        work=work, slug="road-en-original-b1", title="The Road", language="en"
    )
    run = PipelineRun.objects.create(
        edition=edition, stage=PipelineRun.Stage.ADAPT, idempotency_key="handed-over"
    )
    args = [str(run.pk)]

    with watch.watched(_Task(retries=2), args, run.pk) as ours:
        assert ours
        # the job took its run, did some of the work and was told to stop before the rest
        PipelineRun.objects.filter(pk=run.pk).update(status=PipelineRun.Status.RUNNING)
        raise handover.HandedOver

    run.refresh_from_db()
    # the next worker takes it the usual way, and it was not "taken back" from a dead one
    assert run.status == PipelineRun.Status.QUEUED and "taken_back" not in run.summary
    wait = WaitingJob.objects.get()
    assert (wait.task, wait.arguments, wait.tries) == (TASK, args, 2)
    assert wait.due_at <= timezone.now() + timedelta(seconds=1)
    assert waiting.send_due() == 1
    assert messages == [(TASK, args, 2)]
    assert not WaitingJob.objects.exists()


@pytest.mark.django_db
def test_a_job_handed_over_after_its_run_ended_changes_nothing_of_the_run(monkeypatch):
    monkeypatch.setattr(app, "send_task", lambda *a, **k: None)
    work = Work.objects.create(slug="road", title="The Road")
    edition = Edition.objects.create(
        work=work, slug="road-en-original-b1", title="The Road", language="en"
    )
    run = PipelineRun.objects.create(
        edition=edition, stage=PipelineRun.Stage.ADAPT, idempotency_key="ended"
    )

    with watch.watched(_Task(), [str(run.pk)], run.pk):
        PipelineRun.objects.filter(pk=run.pk).update(status=PipelineRun.Status.SUCCEEDED)
        raise handover.HandedOver

    run.refresh_from_db()
    assert run.status == PipelineRun.Status.SUCCEEDED
