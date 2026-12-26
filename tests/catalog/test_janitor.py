from datetime import timedelta

import pytest
from django.utils import timezone

from almonium_studio.catalog.models import Edition, PipelineRun, Work
from almonium_studio.jobs.janitor import (
    close_abandoned_runs,
    close_text_jobs_left_behind,
    plans_paused,
    restart_readings_left_behind,
)

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def plans_taken(monkeypatch):
    """The plans queue has its workers, unless a test says otherwise."""

    monkeypatch.setattr("almonium_studio.jobs.janitor.plans_paused", lambda: False)


def run(edition, stage, status, hours_ago):
    created = PipelineRun.objects.create(
        edition=edition,
        stage=stage,
        processor_version="test",
        input_hash="",
        idempotency_key=f"{stage}-{status}-{hours_ago}",
        status=status,
    )
    PipelineRun.objects.filter(pk=created.pk).update(
        updated_at=timezone.now() - timedelta(hours=hours_ago)
    )
    return created


def test_a_job_a_stopped_worker_left_behind_is_closed_and_says_why():
    work = Work.objects.create(slug="w", title="A book", author="Author")
    edition = Edition.objects.create(work=work, slug="w-en", language="en")
    stuck = run(edition, PipelineRun.Stage.TRANSLATE_METADATA, "running", 5)
    # a queued run waits in the broker for a free worker, however long the queue is
    queued = run(edition, PipelineRun.Stage.CHAPTER_ANALYSIS, "queued", 30)
    working = run(edition, PipelineRun.Stage.ADAPT, "running", 0.5)
    # a Batch at the provider, or a promotion, is silent while it waits: not ours to close
    waiting = run(edition, PipelineRun.Stage.TRANSLATE, "running", 20)

    assert close_abandoned_runs() == 1

    stuck.refresh_from_db()
    assert stuck.status == "failed" and "Left behind" in stuck.error
    queued.refresh_from_db()
    assert queued.status == "queued"
    for left in (working, waiting):
        left.refresh_from_db()
        assert left.status == "running"


@pytest.mark.parametrize("stage", ["sentences", "lexical", "source_qa"])
def test_a_small_job_of_a_text_is_closed_minutes_after_its_worker_stopped(stage):
    # 26 December 2026: four of them stood "running" after a release, on a text that had moved
    # on, and the book waited half an hour for each
    from almonium_studio.productions.production import _busy

    work = Work.objects.create(slug="w", title="A book", author="Author")
    edition = Edition.objects.create(work=work, slug="w-en", language="en")
    left = run(edition, stage, "running", 0.1)
    working = run(edition, stage, "running", 0.05)
    # the plans' jobs are started again by their own rule (jobs/watch.py)
    writing = run(edition, PipelineRun.Stage.ADAPT, "running", 1.5)

    assert close_text_jobs_left_behind() == 1

    left.refresh_from_db()
    assert left.status == "failed" and left.error.startswith("Left behind")
    for other in (working, writing):
        other.refresh_from_db()
        assert other.status == "running"
    assert _busy(edition) == stage
    PipelineRun.objects.filter(pk=working.pk).update(status="succeeded")
    assert _busy(edition) == ""


def test_an_offline_sentence_alignment_a_restart_killed_is_closed_and_can_be_queued_again():
    work = Work.objects.create(slug="w", title="A book", author="Author")
    edition = Edition.objects.create(work=work, slug="w-en", language="en")
    killed = run(edition, PipelineRun.Stage.ALIGN, "running", 3)
    PipelineRun.objects.filter(pk=killed.pk).update(idempotency_key="offline-sentence-v9:x:abc")
    # an inferred alignment may wait on a provider Batch: silence is not death there
    inferred = run(edition, PipelineRun.Stage.ALIGN, "running", 20)

    assert close_abandoned_runs() == 1

    killed.refresh_from_db()
    assert killed.status == "failed"
    inferred.refresh_from_db()
    assert inferred.status == "running"


def test_nothing_is_closed_while_the_plans_queue_is_paused(monkeypatch):
    # 24 October 2026: both Codex meters were empty, the workers were told to stop taking plan
    # steps, and two hours later a sweep failed the thirty-nine books waiting for the reset
    monkeypatch.setattr("almonium_studio.jobs.janitor.plans_paused", lambda: True)
    work = Work.objects.create(slug="w", title="A book", author="Author")
    edition = Edition.objects.create(work=work, slug="w-en", language="en")
    waiting = run(edition, PipelineRun.Stage.ADAPT, "running", 5)

    assert close_abandoned_runs() == 0

    waiting.refresh_from_db()
    assert waiting.status == "running"


class Inspect:
    def __init__(self, queues):
        self.queues = queues

    def active_queues(self):
        return self.queues


def test_the_plans_queue_is_paused_when_workers_answer_and_none_takes_from_it():
    taking = {"celery@yoga": [{"name": "celery"}], "plans-main@yoga": [{"name": "plans"}]}
    assert plans_paused(Inspect(taking)) is False
    paused = {"celery@yoga": [{"name": "celery"}], "plans-main@yoga": []}
    assert plans_paused(Inspect(paused)) is True
    # nobody answered: nothing is known, and the sweep goes on
    assert plans_paused(Inspect(None)) is False
    assert plans_paused(Inspect({})) is False


def test_a_reading_of_a_book_that_nobody_works_on_is_sent_again(
    monkeypatch, django_capture_on_commit_callbacks
):
    sent = []
    monkeypatch.setattr(
        "almonium_studio.difficulty.tasks.analyze_edition_chapters.delay", sent.append
    )
    work = Work.objects.create(slug="w", title="A book", author="Author")
    edition = Edition.objects.create(work=work, slug="w-en", language="en")
    left = run(edition, PipelineRun.Stage.CHAPTER_ANALYSIS, "running", 0.3)
    working = run(edition, PipelineRun.Stage.CHAPTER_ANALYSIS, "running", 0.1)

    with django_capture_on_commit_callbacks(execute=True):
        assert restart_readings_left_behind() == 1

    assert sent == [str(left.pk)]
    left.refresh_from_db()
    working.refresh_from_db()
    assert (left.status, left.summary["taken_back"], working.status) == ("queued", 1, "running")
    # one that takes its worker down every time is not started for ever
    PipelineRun.objects.filter(pk=left.pk).update(
        status="running",
        summary={"taken_back": 3},
        updated_at=timezone.now() - timedelta(hours=1),
    )
    assert restart_readings_left_behind() == 0


def test_a_translations_review_left_behind_is_closed_and_a_batch_is_waited_for():
    from almonium_studio.levels.fidelity_audit import TRANSLATION_REVIEW_VERSION

    work = Work.objects.create(slug="w", title="A book", author="Author")
    edition = Edition.objects.create(work=work, slug="w-de", language="de")
    batch = run(edition, PipelineRun.Stage.TRANSLATE, "running", 20)
    review = run(edition, PipelineRun.Stage.TRANSLATE, "running", 21)
    PipelineRun.objects.filter(pk=review.pk).update(processor_version=TRANSLATION_REVIEW_VERSION)

    assert close_abandoned_runs() == 1

    batch.refresh_from_db()
    review.refresh_from_db()
    assert (batch.status, review.status) == ("running", "failed")
