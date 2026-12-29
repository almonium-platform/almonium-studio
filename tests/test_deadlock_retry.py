"""A job PostgreSQL aborted to end a deadlock is run again (config/celery.py, ``StudioTask``)."""

from __future__ import annotations

import pytest
from celery.exceptions import Ignore
from django.db import OperationalError
from django.utils import timezone

from almonium_studio.catalog.models import WaitingJob
from almonium_studio.config.celery import app


def _refused(state: str) -> OperationalError:
    """What Django raises for a statement PostgreSQL refused with this SQLSTATE."""

    cause = Exception("refused")
    cause.sqlstate = state
    error = OperationalError("refused")
    error.__cause__ = cause
    return error


def _job(error: Exception):
    seen = {}

    @app.task(name=f"tests.deadlock.{id(seen)}", bind=True, max_retries=7)
    def job(self, book):
        seen["tries"], seen["book"] = self.request.retries, book
        raise error

    return job, seen


@pytest.mark.django_db
@pytest.mark.parametrize(("state", "seconds"), [("40P01", 5), ("40001", 5), ("57P01", 30)])
def test_a_database_interruption_is_run_again_by_the_clock(state, seconds):
    job, seen = _job(_refused(state))
    job.push_request(id="message", called_directly=False, retries=8)
    try:
        with pytest.raises(Ignore):
            job("emma")
    finally:
        job.pop_request()
    wait = WaitingJob.objects.get()
    assert seconds * 0.75 - 2 < (wait.due_at - timezone.now()).total_seconds() <= seconds * 1.25
    assert wait.tries == 8
    assert seen == {"tries": 8, "book": "emma"}


def test_a_job_called_as_a_function_gets_the_error_itself():
    job, _ = _job(_refused("40P01"))
    with pytest.raises(OperationalError):
        job("emma")


@pytest.mark.django_db
def test_a_permission_refusal_does_not_retry():
    job, _ = _job(_refused("42501"))
    job.push_request(id="message", called_directly=False)
    try:
        with pytest.raises(OperationalError):
            job("emma")
    finally:
        job.pop_request()
    assert not WaitingJob.objects.exists()
