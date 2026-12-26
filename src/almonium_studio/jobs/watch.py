"""A job whose worker stops under it is started again, by itself.

A release, a reboot or a worker out of memory stops a job in the middle. Its run still says
"running", and the jobs are written to leave a running run alone: the message the queue gives
out again finds it running and does nothing, and where no message comes back nothing ever
looks at the run again. Inside a production the step notices after half an hour
(``production._left``); a check asked for on its own had nobody. On 25 December 2026 six
fidelity checks stood "running" for 78 minutes after a release, until they were started by
hand, and the janitor would only have closed them as failed after two hours.

``watched`` is put around the job's work, in its task:

- While the job lives it says so once a minute: it touches its run, and it moves forward a
  note for the clock (a ``WaitingJob`` of its own, ``jobs/waiting.py``) that says "send this
  job again in ``SILENT``". A job that ends, well or badly, takes the note away.
- A job that stops without ending leaves the note, and the clock sends the job again
  ``SILENT`` after its last sign of life.
- A job that arrives and finds its run running looks at when the run was last touched. Silent
  for ``SILENT``: its worker is gone, the run is put back to "queued" and this job takes it
  the usual way; what the first worker paid for is found again by its content, as after any
  failure. Touched since: another worker has it (or had it until a moment ago), so this job
  leaves it and the note brings it back.

A run taken back ``TAKEN_BACK_AT_MOST`` times is closed as left behind instead: a job that
takes its worker down every time (out of memory, say) must not be started for ever.

A worker told to finish at a release does not keep a long job to its end: the job stops
before its next piece (``jobs/handover.py``), and ``watched`` puts its run back to "queued"
and has it sent again at once.

A job that finds one of its pieces (a chapter's writing, its audit) still counted as another
worker's (``causes.StillRunning``) is put back the same way and sent again in ``SILENT``: by
then the piece is done, or its worker is known to have stopped and ``take_back`` frees it.
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
from contextlib import contextmanager
from datetime import timedelta

from django.db import connection, transaction
from django.utils import timezone

from almonium_studio.catalog.models import PipelineRun, WaitingJob
from almonium_studio.jobs.causes import StillRunning, left_behind
from almonium_studio.jobs.handover import HandedOver

logger = logging.getLogger(__name__)

# How long a watched job may show no sign of life before it is taken for stopped. It gives
# one every BEAT seconds, so this is five missed in a row.
SILENT = timedelta(minutes=5)
BEAT = 60.0
# How often one run is taken back from a worker that stopped, before it is closed.
TAKEN_BACK_AT_MOST = 3


def _note_key(args: list) -> str:
    """The key of a job's note for the clock; never the key of a wait the job asks for itself
    (``waiting.later``), so neither removes the other's."""

    return hashlib.sha256(("watch:" + json.dumps(args, sort_keys=True)).encode()).hexdigest()


def _tries(task) -> int:
    """How often the job has waited so far: the clock's sending is not a retry of its own."""

    return getattr(getattr(task, "request", None), "retries", 0) or 0


def _note(name: str, args: list, tries: int) -> None:
    """Have the clock send this job again in SILENT, unless it is heard from before."""

    WaitingJob.objects.update_or_create(
        task=name,
        key=_note_key(args),
        defaults={"arguments": args, "due_at": timezone.now() + SILENT, "tries": tries},
    )


def look_again(task, args: list) -> None:
    """Called by a job that found its work in another worker's hands: send me again in
    SILENT. For a job that decides by its own rule whether a running run is taken over; if
    the other worker lives the job finds the work done, or still theirs, and asks again."""

    from almonium_studio.jobs import waiting

    waiting.later(task.name, list(args), seconds=int(SILENT.total_seconds()), tries=_tries(task))


def take_back(run_id) -> bool:
    """Whether the run is not another worker's; one its worker left is taken back first.

    For a run that says it lives while it is worked on, under ``watched`` or ``heartbeat``.
    """

    now = timezone.now()
    with transaction.atomic():
        run = (
            PipelineRun.objects.select_for_update()
            .filter(pk=run_id, status=PipelineRun.Status.RUNNING)
            .first()
        )
        if run is None:
            return True
        if run.updated_at > now - SILENT:
            return False
        taken = int((run.summary or {}).get("taken_back") or 0)
        if taken >= TAKEN_BACK_AT_MOST:
            minutes = int(SILENT.total_seconds() // 60)
            run.status = PipelineRun.Status.FAILED
            run.error = (
                left_behind(f"{minutes} minutes")
                + f" It was started again {taken} times and its worker stopped each time."
            )
            run.finished_at = now
            run.save(update_fields=["status", "error", "finished_at", "updated_at"])
            logger.error("Run %s lost its worker %s times and was closed.", run_id, taken + 1)
        else:
            run.status = PipelineRun.Status.QUEUED
            run.summary = {**(run.summary or {}), "taken_back": taken + 1}
            run.save(update_fields=["status", "summary", "updated_at"])
            logger.warning("Run %s was left by its worker and is started again.", run_id)
    return True


@contextmanager
def watched(task, args: list, run_id=None, *, take: bool = True, every: float = BEAT):
    """Work on a job so that it is started again if this worker stops under it.

    Yields whether the job is this worker's to do. ``run_id`` names the run the job touches
    while it lives. A job is taken up only when its run is queued, so a running one that fell
    silent is put back to queued here, and one another worker is touching is not ours
    (False). With ``take=False``, or without a run, the job decides by its own rule whether
    a running run is taken over, and is only sent again.
    """

    arguments = json.loads(json.dumps(list(args)))
    # read here: a task's request belongs to the thread that runs it
    name, tries = task.name, _tries(task)
    if run_id is not None and take and not take_back(run_id):
        # theirs, or theirs until a moment ago: look again when it has been silent long enough
        _note(name, arguments, tries)
        yield False
        return
    _note(name, arguments, tries)
    if run_id is not None:
        # The job is about to claim it, and a claim that sets only the status would leave a
        # run that waited for an hour looking as if it had been silent for one.
        PipelineRun.objects.filter(pk=run_id, status=PipelineRun.Status.QUEUED).update(
            updated_at=timezone.now()
        )
    done = threading.Event()

    def beat() -> None:
        while not done.wait(every):
            try:
                if run_id is not None:
                    PipelineRun.objects.filter(pk=run_id, status=PipelineRun.Status.RUNNING).update(
                        updated_at=timezone.now()
                    )
                _note(name, arguments, tries)
            except Exception:  # noqa: BLE001 - a sign of life missed is not the job's end
                logger.exception("Could not say that %s%s lives.", name, tuple(arguments))
            finally:
                # the thread has a database connection of its own; it is not kept for the
                # minute between two signs of life
                connection.close()

    thread = threading.Thread(target=beat, daemon=True)
    thread.start()
    try:
        yield True
    except HandedOver:
        # the worker was told to finish and the job stopped before its next piece
        # (jobs/handover.py): the run is anybody's again and the job is sent at once
        done.set()
        thread.join()
        _give_on(name, arguments, tries, run_id)
        logger.info(
            "%s%s is handed to another worker: this one was told to finish.",
            name,
            tuple(arguments),
        )
    except StillRunning as busy:
        done.set()
        thread.join()
        _give_on(name, arguments, tries, run_id, seconds=int(SILENT.total_seconds()))
        logger.info("%s%s waits and is sent again: %s", name, tuple(arguments), busy)
    finally:
        done.set()
        thread.join()
        WaitingJob.objects.filter(task=name, key=_note_key(arguments)).delete()


def _give_on(name: str, arguments: list, tries: int, run_id, *, seconds: int = 0) -> None:
    """Put the run back for whoever takes the job next, and have the job sent.

    The clock sends it (``waiting.later``) within its half minute, or ``seconds`` later, with
    the tries it had: being handed on is not a retry, and not one of the times a run was taken
    back from a worker that stopped.
    """

    from almonium_studio.jobs import waiting

    if run_id is not None:
        PipelineRun.objects.filter(pk=run_id, status=PipelineRun.Status.RUNNING).update(
            status=PipelineRun.Status.QUEUED, updated_at=timezone.now()
        )
    waiting.later(name, arguments, seconds=seconds, tries=tries)
