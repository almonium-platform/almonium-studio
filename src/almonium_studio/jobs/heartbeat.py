"""One pulse per delivery, including the runs it touches while it works."""

from __future__ import annotations

import logging
import threading
from contextlib import contextmanager
from contextvars import ContextVar

from django.db import connection
from django.utils import timezone

from almonium_studio.catalog.models import PipelineRun

logger = logging.getLogger(__name__)
BEAT = 60.0
_active = ContextVar("heartbeat", default=None)


@contextmanager
def pulse(renew, every: float = BEAT, *, owner=None):
    """Renew the worker's note and touch all runs in its scope on the same connection."""
    active = _active.get()
    if active is not None and owner is None:
        runs, callbacks, lock = active
        with lock:
            callbacks.add(renew)
        try:
            yield
        finally:
            with lock:
                callbacks.discard(renew)
        return
    callbacks = {renew} if renew else set()
    runs = set()
    lock = threading.Lock()
    done = threading.Event()

    def beat() -> None:
        while not done.wait(every):
            try:
                if owner is not None and not owner():
                    return
                with lock:
                    ids = list(runs)
                    renewals = list(callbacks)
                if ids:
                    PipelineRun.objects.filter(
                        pk__in=ids, status=PipelineRun.Status.RUNNING
                    ).update(updated_at=timezone.now())
                for callback in renewals:
                    try:
                        callback()
                    except Exception:
                        logger.exception("Could not renew a job's lease.")
            except Exception:
                logger.exception("Could not renew a job's lease.")
            finally:
                connection.close()

    thread = threading.Thread(target=beat, daemon=True)
    thread.start()
    token = _active.set((runs, callbacks, lock))
    try:
        yield
    finally:
        _active.reset(token)
        done.set()
        thread.join()


@contextmanager
def heartbeat(run_id, every: float = BEAT):
    """Also works for management commands and pieces run in their own thread."""
    if run_id is None:
        yield
        return
    active = _active.get()
    if active is None:
        with pulse(None, every), heartbeat(run_id):
            yield
        return
    runs, _, lock = active
    key = str(run_id)
    with lock:
        added = key not in runs
        runs.add(key)
    try:
        yield
    finally:
        if added:
            with lock:
                runs.discard(key)
