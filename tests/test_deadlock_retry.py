"""A job PostgreSQL aborted to end a deadlock is run again (config/celery.py, ``StudioTask``)."""

from __future__ import annotations

import pytest
from celery.exceptions import Retry
from django.db import OperationalError

from almonium_studio.config.celery import DEADLOCK_PAUSE, app, is_deadlock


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


def _in_a_worker(job, monkeypatch, *, tries: int = 0) -> dict:
    """Call the job as a worker does: its request is there before the call."""

    asked = {}

    def retry(**how):
        asked.update(how)
        return Retry()

    monkeypatch.setattr(job, "retry", retry)
    job.push_request(called_directly=False, retries=tries)
    return asked


def test_a_job_aborted_to_end_a_deadlock_is_run_again(monkeypatch):
    job, seen = _job(_refused("40P01"))
    asked = _in_a_worker(job, monkeypatch, tries=2)
    try:
        with pytest.raises(Retry):
            job("emma")
    finally:
        job.pop_request()
    assert asked["countdown"] == DEADLOCK_PAUSE
    assert is_deadlock(asked["exc"])
    # the job saw the worker's request, not an empty one put over it
    assert seen == {"tries": 2, "book": "emma"}


def test_another_refusal_of_the_database_is_the_jobs_own_to_handle(monkeypatch):
    job, _ = _job(_refused("57P01"))  # the server is shutting down
    asked = _in_a_worker(job, monkeypatch)
    try:
        with pytest.raises(OperationalError):
            job("emma")
    finally:
        job.pop_request()
    assert asked == {}


def test_a_job_called_as_a_function_gets_the_error_itself():
    job, _ = _job(_refused("40P01"))
    with pytest.raises(OperationalError):
        job("emma")


def test_only_a_deadlock_is_a_deadlock():
    assert is_deadlock(_refused("40P01"))
    assert not is_deadlock(_refused("40001"))
    assert not is_deadlock(OperationalError("no cause"))
