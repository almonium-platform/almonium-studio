"""A job gives the rest of its work to another worker when its own is told to finish.

A release tells every earlier plans worker to take nothing new and finish what it has. A job
there is a whole step of a book (every chapter read by the judges, every chapter audited,
every window of a level written), an hour or two of calls, so the worker stayed that long.
On 26 December 2026, with releases minutes apart, three such workers held the three places
allowed to finish on one server for over two hours, and three releases in twenty minutes
each removed the worker before them with its jobs.

What a job has paid for is kept by the piece (a chapter's readings, a window's audit, a
window's writing), and a job started again finds it by its content. So the job need not stay:

- The worker says it was told to finish (``worker_shutting_down``) by leaving a file named
  after its main process. A job runs in a process that worker started, or in a thread of
  one, and looks for the file of its parent.
- A job asks ``leave_if_asked()`` before it starts each piece. The pieces in hand are
  finished and kept; the next one raises ``HandedOver`` instead of starting.
- ``watched`` (``jobs/watch.py``) catches it: the run goes back to "queued" and the job is
  sent again at once, to a worker that takes new jobs. It is no failure and no retry.

A long job is written the same way, whatever it makes: it runs under ``watched``, it finds
what it paid for again by its content, it calls ``leave_if_asked()`` between its pieces, and
where it keeps a run of its own it gives that up as it leaves (``put_back``, or what its
record needs). The chapter analysis, the fidelity audit, a level's writing, the floor probe,
a translation and its review do.

``HandedOver`` is not an ``Exception``: the jobs close a run as failed on any ``Exception``,
and this is not one of the things that can go wrong with the work.
"""

from __future__ import annotations

import logging
import os
import tempfile
from pathlib import Path

from celery.signals import worker_init, worker_shutting_down

logger = logging.getLogger(__name__)


class HandedOver(BaseException):
    """The worker was told to finish; the rest of this job is another worker's."""


def _file(pid: int) -> Path:
    return Path(tempfile.gettempdir()) / f"almonium-studio-finishing-{pid}"


def asked() -> bool:
    """Whether the worker this job runs in was told to finish.

    The job's process is the worker's child (the usual pool) or the worker itself (a pool of
    threads, or one process). Anywhere else, a shell or a test, nobody was told anything.
    """

    try:
        return _file(os.getppid()).exists() or _file(os.getpid()).exists()
    except OSError:
        return False


def leave_if_asked() -> None:
    """Called before a job starts its next piece of work."""

    if asked():
        raise HandedOver


def put_back(run_id) -> None:
    """Give a run up, so that the worker the job is sent to takes it at once.

    A job claims a run that is queued; one left "running" would look like another worker's
    until it had been silent for long enough.
    """

    from django.utils import timezone

    from almonium_studio.catalog.models import PipelineRun

    PipelineRun.objects.filter(pk=run_id, status=PipelineRun.Status.RUNNING).update(
        status=PipelineRun.Status.QUEUED, updated_at=timezone.now()
    )


@worker_shutting_down.connect
def _told_to_finish(**_) -> None:
    try:
        _file(os.getpid()).touch()
    except OSError:  # the worker finishes its jobs whole, as before
        logger.exception("Could not say that this worker was told to finish.")


@worker_init.connect
def _not_told_yet(**_) -> None:
    """A worker that starts was not told; a file left by one with its number is not its own."""

    try:
        _file(os.getpid()).unlink(missing_ok=True)
    except OSError:
        logger.exception("Could not remove an earlier worker's note that it was told to finish.")
