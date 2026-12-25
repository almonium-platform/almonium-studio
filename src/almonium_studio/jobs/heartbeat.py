"""Keeping a long job's run visibly alive while one slow call runs.

A job is taken for dead when nothing has touched its run for a while (``production.STALL``,
``janitor.ABANDONED_AFTER``) and is started again beside it or closed. A job whose one call
to a model lasts longer than that is alive, and has to say so: on 24 October 2026 a fidelity
audit silent for half an hour over one chapter was started a second time and paid twice.
"""

from __future__ import annotations

import logging
import threading
from contextlib import contextmanager

from django.db import connection
from django.utils import timezone

from almonium_studio.catalog.models import PipelineRun

logger = logging.getLogger(__name__)


@contextmanager
def heartbeat(run_id, every: float = 60.0):
    """Touch the run's ``updated_at`` every ``every`` seconds while the block runs."""

    done = threading.Event()

    def beat() -> None:
        while not done.wait(every):
            try:
                PipelineRun.objects.filter(pk=run_id, status=PipelineRun.Status.RUNNING).update(
                    updated_at=timezone.now()
                )
            except Exception:  # noqa: BLE001 - one touch missed must not end the others
                logger.exception("Could not touch run %s.", run_id)
            finally:
                # the thread has a database connection of its own; it is not kept for the
                # minute between two touches
                connection.close()

    thread = threading.Thread(target=beat, daemon=True)
    thread.start()
    try:
        yield
    finally:
        done.set()
        thread.join()
