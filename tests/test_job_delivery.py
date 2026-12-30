"""Exercise the real worker boundary including the routes that don't call watched()."""

from contextlib import contextmanager
from datetime import timedelta
from urllib.error import HTTPError

import pytest
from celery.exceptions import Ignore, Reject
from django.db import OperationalError
from django.utils import timezone

from almonium_studio.catalog.models import WaitingJob
from almonium_studio.config.celery import StudioTask, app
from almonium_studio.jobs import delivery, handover, retry, waiting
from almonium_studio.publishing.publication import PublicationError

pytestmark = pytest.mark.django_db


@contextmanager
def worker(job, **request):
    job.push_request(called_directly=False, id="delivery", **request)
    try:
        yield
    finally:
        job.pop_request()


def registry():
    app.loader.import_default_modules()
    return sorted(name for name in app.tasks if name.startswith("almonium_studio."))


@pytest.mark.parametrize("name", registry())
def test_every_worker_resumes_outages_and_hands_over_at_release(monkeypatch, name):
    task = app.tasks[name]
    assert isinstance(task, StudioTask) and task.acks_late
    calls = []

    def work(*args, **kwargs):
        calls.append(True)
        raise TimeoutError

    monkeypatch.setattr(task, "run", work)
    with worker(task, retries=700, headers={"studio_outages": 400}), pytest.raises(Ignore):
        task()
    note = WaitingJob.objects.get()
    assert note.tries == 700 and note.options["headers"]["studio_outages"] == 401
    assert 670 < (note.due_at - timezone.now()).total_seconds() <= 900
    note.delete()
    monkeypatch.setattr(handover, "asked", lambda: True)
    with worker(task), pytest.raises(Ignore):
        task()
    assert WaitingJob.objects.get().due_at <= timezone.now()
    assert calls == [True]


@pytest.mark.parametrize("status", [400, 401, 403, 404, 409, 422, 429, 500, 502, 503, 504])
def test_a_wrapped_response_keeps_its_status(status):
    error = PublicationError("503 service unavailable")
    error.__cause__ = HTTPError("https://example.test", status, "answer", {}, None)
    assert bool(retry.cause(error)) == (status == 429 or status >= 500)
    assert retry.cause(ValueError("timeout")) is None


def test_a_duplicate_cannot_erase_a_live_lease_or_lose_a_chain(monkeypatch):
    job = app.tasks[registry()[0]]
    chain = [{"task": "next", "immutable": True}]
    with worker(job, delivery_info={"routing_key": "live"}, chain=chain, timelimit=(180, 175)):
        first = delivery.Delivery(job, ("book",), {"tier": "quality"})
        with pytest.raises(Ignore):
            job("book", tier="quality")
        first.checkpoint(approved=True)
    note = WaitingJob.objects.get()
    note.due_at = timezone.now() - timedelta(seconds=1)
    note.save()
    sent = []
    monkeypatch.setattr(app, "send_task", lambda name, **options: sent.append(options))
    assert waiting.send_due() == 1
    assert sent == [
        dict(
            args=["book"],
            retries=0,
            kwargs={"tier": "quality", "approved": True},
            queue="live",
            chain=chain,
            task_id="delivery",
            time_limit=180,
            soft_time_limit=175,
            headers={"studio_losses": 1, "studio_outages": 0},
        )
    ]
    with worker(job):
        second = delivery.Delivery(job, (), {})
    first.defer(0)
    assert second.owned.get().due_at > timezone.now()


def test_a_database_that_cannot_take_a_receipt_leaves_the_message_with_the_broker(monkeypatch):
    job = app.tasks[registry()[0]]

    def down(*args):
        raise OperationalError()

    monkeypatch.setattr(delivery, "Delivery", down)
    monkeypatch.setattr(delivery.time, "sleep", lambda seconds: None)
    with worker(job), pytest.raises(Reject) as refused:
        job()
    assert refused.value.requeue


def test_a_failed_initial_send_is_recovered_with_keywords_and_route(monkeypatch):
    from celery import Task
    from kombu.exceptions import OperationalError as BrokerAway

    from almonium_studio.sources.tasks import detect_edition_metadata

    def offline(*args, **kwargs):
        raise BrokerAway()

    monkeypatch.setattr(app.conf, "task_always_eager", False)
    monkeypatch.setattr(Task, "apply_async", offline)
    result = detect_edition_metadata.apply_async(("edition",), {"then_on": "live"}, queue="plans")
    from almonium_studio.catalog.models import JobDispatch

    note = JobDispatch.objects.get()
    assert note.task == detect_edition_metadata.name
    assert note.arguments == ["edition"]
    assert note.options == {"task_id": result.id, "queue": "plans", "kwargs": {"then_on": "live"}}


def test_an_author_profile_is_sent_again_without_leasing_a_different_author(monkeypatch, settings):
    from almonium_studio.extras import author_profiles
    from almonium_studio.extras.tasks import introduce_author

    settings.BOOK_PITCH_CHECKERS = ["writer:search"]
    asks = []

    def ask(request):
        asks.append(request)
        return {"status": "completed", "text": '{"verified":true,"biography":"A","guide":"B"}'}

    posts = []

    def post(path, body, **options):
        posts.append((path, body))
        if path.endswith("/next"):
            return {"wikidataId": "Q1"}
        if len(posts) == 2:
            raise TimeoutError()

    monkeypatch.setattr(author_profiles, "_signed_post", post)
    monkeypatch.setattr(author_profiles.outside_calls, "ask", ask)
    monkeypatch.setattr(author_profiles, "announce_to_mirrors", lambda *a, **k: None)
    with worker(introduce_author), pytest.raises(Ignore):
        introduce_author()
    note = WaitingJob.objects.get()
    note.delete()
    with worker(introduce_author):
        introduce_author(**note.options["kwargs"])
    assert len(asks) == 1 and posts[1] == posts[2]
    assert not WaitingJob.objects.exists()


def test_a_closed_plan_and_budget_do_not_use_up_a_jobs_tries(monkeypatch):
    from almonium_studio.ai.cli_calls import AllowanceUsedUp, BudgetReached
    from almonium_studio.spending import plan_health

    task = app.tasks[registry()[0]]
    monkeypatch.setattr(plan_health, "is_open", lambda plan: False)

    from unittest.mock import Mock

    for error, plan in [(AllowanceUsedUp("Codex"), "codex"), (BudgetReached("cap"), "")]:
        monkeypatch.setattr(task, "run", Mock(side_effect=error))
        with worker(task, retries=50), pytest.raises(Ignore):
            task()
        note = WaitingJob.objects.get()
        assert note.tries == 50 and note.plan == plan
        assert note.options["headers"]["studio_outages"] == 0
        note.delete()


def test_two_closed_readers_resume_as_soon_as_either_is_available(monkeypatch):
    from almonium_studio.ai.cli_calls import AllowanceUsedUp
    from almonium_studio.jobs import independent
    from almonium_studio.spending import plan_health

    task = app.tasks["almonium_studio.catalog.tasks.run_floor_probe"]
    opened = set()
    monkeypatch.setattr(plan_health, "is_open", lambda plan: plan in opened)
    monkeypatch.setattr(plan_health, "take_trial", lambda plan: False)

    def closed(reader):
        raise AllowanceUsedUp(reader)

    monkeypatch.setattr(task, "run", lambda: independent.panel(["Claude", "Codex"], closed))
    with worker(task), pytest.raises(Ignore):
        task()
    note = WaitingJob.objects.get()
    assert set(note.plan.split("|")) == {"claude-code", "codex"}
    WaitingJob.objects.update(due_at=timezone.now())
    sent = []
    monkeypatch.setattr(app, "send_task", lambda name, **kw: sent.append(name))
    assert waiting.send_due() == 0
    opened.add("codex")
    assert waiting.send_due() == 1
    assert sent == [task.name]
