"""The dashboard shows everything that waits (jobs/queues.py)."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.contrib.auth import get_user_model
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from almonium_studio.catalog.models import Edition, PipelineRun, QueueSeen, Work
from almonium_studio.config.celery import app
from almonium_studio.jobs import queues

pytestmark = pytest.mark.django_db


class _Channel:
    def __init__(self, counts):
        self.counts = counts

    def queue_declare(self, queue, passive):
        assert passive
        if queue not in self.counts:
            raise LookupError(queue)
        return SimpleNamespace(message_count=self.counts[queue], consumer_count=1)


@pytest.fixture
def broker(monkeypatch):
    counts = {"plans": 7, "asks": 0}
    opened = []

    @contextmanager
    def connection():
        def channel():
            opened.append("again")
            return _Channel(counts)

        yield SimpleNamespace(default_channel=_Channel(counts), channel=channel)

    monkeypatch.setattr(app, "connection_for_read", connection)
    return counts, opened


@pytest.fixture
def staff():
    client = Client()
    client.force_login(get_user_model().objects.create_user(username="owner", is_staff=True))
    return client


def _run(edition, stage, status, *, touched=None, key):
    run = PipelineRun.objects.create(
        edition=edition,
        stage=stage,
        processor_version="x",
        status=status,
        input_hash="0" * 64,
        idempotency_key=key,
    )
    if touched:
        PipelineRun.objects.filter(pk=run.pk).update(updated_at=touched)
    return run


def test_the_clock_writes_down_how_many_jobs_wait_in_each_queue(broker):
    counts, opened = broker

    # the queues nobody has made yet are passed over, on a channel opened anew
    assert queues.look_at_queues() == 2
    assert dict(QueueSeen.objects.values_list("name", "waiting")) == {
        "queue:plans": 7,
        "queue:asks": 0,
    }
    assert opened

    counts["plans"] = 0
    queues.look_at_queues()
    assert QueueSeen.objects.get(name="queue:plans").waiting == 0


def test_what_waits_is_the_queues_the_steps_of_the_books_and_the_work_that_takes_its_turn(broker):
    queues.look_at_queues()
    queues.record_backlog("Book summaries", waiting=128, under_way=12, at_once=12)
    work = Work.objects.create(slug="book", title="Book", author="Author")
    edition = Edition.objects.create(work=work, slug="book-en", title="Book", language="en")
    stage = PipelineRun.Stage
    _run(edition, stage.ADAPT, "running", key="a")
    _run(edition, stage.ADAPT, "queued", key="b")
    _run(edition, stage.ADAPT, "succeeded", key="c")
    _run(
        edition, stage.BOOK_SUMMARY, "running", key="d", touched=timezone.now() - timedelta(hours=8)
    )

    seen = queues.queues()

    assert [(row["name"], row["waiting"]) for row in seen["sent"]] == [
        ("Book jobs", 7),
        ("Questions", 0),
    ]
    assert seen["backlogs"][0] | {"seen_at": None} == {
        "name": "Book summaries",
        "waiting": 128,
        "under_way": 12,
        "at_once": 12,
        "seen_at": None,
    }
    assert [
        (row["name"], row["running"], row["queued"], row["silent"]) for row in seen["steps"]
    ] == [("Level adaptation", 1, 1, 0), ("Book summary", 0, 0, 1)]
    assert seen["waiting"] == 7 + 1 + 128


def test_the_dashboard_has_the_queues_and_gives_that_part_alone_to_whoever_asks_again(staff):
    page = staff.get(reverse("catalog:dashboard")).content.decode()
    assert '<details class="book-queue" id="queues">' in page
    assert "Queues · 0 waiting" in page

    queues.record_backlog("Book summaries", waiting=128, under_way=12, at_once=12)
    QueueSeen.objects.create(name="queue:plans", waiting=3, seen_at=timezone.now())
    part = staff.get(reverse("catalog:queues")).content.decode()

    assert "<summary" in part and "<html" not in part
    assert "Queues · 131 waiting" in part
    assert "128 waiting · 12 under way" in part and "up to 12 at once" in part
    assert "3 sent and not yet taken" in part


def test_the_queues_are_shown_to_staff_only(client):
    assert client.get(reverse("catalog:queues")).status_code == 302


def test_receipts_do_not_count_as_waits_and_inputs_stay_private(staff):
    from almonium_studio.catalog.models import JobDispatch, ServiceOutage, WaitingJob

    now = timezone.now()
    for index, reason in enumerate(("active", "active", "network", "plan", "scheduled", "circuit")):
        WaitingJob.objects.create(
            task="jobs.read_book",
            key=str(index),
            arguments=["private"],
            reason=reason,
            due_at=now + timedelta(minutes=1 if index else -1),
        )
    JobDispatch.objects.create(
        task_id="send", task="jobs.book", options={"kwargs": {"text": "private"}}
    )
    ServiceOutage.objects.create(service="dictionary", failed_at=now, retry_at=now, failures=3)
    seen = queues.queues(now)
    assert seen["later"] == 4 and seen["health"] == {
        "Active": 1,
        "Expired": 1,
        "Scheduled": 1,
        "Retrying": 1,
        "Blocked": 2,
        "Unsent": 1,
    }
    part = staff.get(reverse("catalog:queues")).content.decode()
    assert "private" not in part and "dictionary" in part and "Read book" in part
