"""The pieces of one job made side by side, as many as its server has room for.

A job over a book is made of pieces that do not depend on each other: a chapter to write, a
chapter for the judges or the auditors to read, a window for a translation's editors. Each is
minutes of waiting for a model's answer, one call after another. How many a book took at a
time was a number in the settings (3 on production, 1 before), the same for a book alone on
an idle server and for one of twenty, and a book's writing went in batches: three chapters,
and the next three when the slowest had come. ``side_by_side`` replaces both:

- A piece starts whenever the server has room (``ServerRoom``): memory, which is what a
  waiting call takes (measured 28 December 2026: 0.06 GB each, 92 at once), and the
  processor. All jobs of a worker's container ask the same question and count each other's
  latest starts, so the room is one and shared, whichever book the pieces are of.
- A job always has one piece at work, room or not, so every book goes on.
- The first piece goes alone. What fails for every piece (a seat that is not signed in, a
  schema the CLI refuses) then costs one call and not a hundred. ``proven`` says this
  job's calls have worked already, and all start at once.
- As soon as one is finished the next starts. After a failure, or when the worker is told
  to finish (``jobs/handover.py``), nothing more is started; what is in hand is finished,
  kept and paid for once, and then the failure is raised.

``take`` receives each result as it comes, not in the order of the pieces, on the job's own
thread and so on its own database connection.
"""

from __future__ import annotations

import fcntl
import json
import logging
import tempfile
import time
from collections.abc import Callable, Iterable
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from pathlib import Path
from typing import Any

from django.db import connections

from almonium_studio.jobs import handover
from almonium_studio.jobs.places import CROWDED_ABOVE, GB, Meter

logger = logging.getLogger(__name__)

# What one piece is taken to need: a CLI's own memory, 0.06 GB for Codex and for Claude
# Code, and its thread's, with half as much again to spare.
PIECE_GB = 0.12
# A piece's memory shows in the readings only once its CLI is up; until then it is counted
# from here.
STARTING_SECONDS = 20
# What pieces leave free. A worker opens a place for another job while its container is under
# 70 % of its limit and the server has 4 GB (``places.py``); pieces stop before both, so a
# long book never keeps the next one from starting.
CONTAINER_FULL_ABOVE = 0.65
MEMORY_KEPT_GB = 4.5
LOOK_AGAIN_SECONDS = 1.0


class ServerRoom:
    """Whether this server has room for one more piece, asked by every job of a container."""

    def __init__(self, starts: Path | None = None, meter: Meter | None = None, clock=time.time):
        self.starts = starts or Path(tempfile.gettempdir()) / "almonium-studio-pieces"
        self.meter = meter or Meter()
        self.clock = clock

    def take(self, *, whatever: bool = False) -> bool:
        """Note one piece as started and say so, if there is room or ``whatever``."""

        with open(self.starts, "a+") as file:
            fcntl.flock(file, fcntl.LOCK_EX)
            file.seek(0)
            now = self.clock()
            latest = [t for t in self._read(file) if now - STARTING_SECONDS < t <= now]
            if not whatever and not self._fits((len(latest) + 1) * PIECE_GB):
                return False
            file.seek(0)
            file.truncate()
            json.dump([*latest, now], file)
        return True

    @staticmethod
    def _read(file) -> list[float]:
        try:
            return json.loads(file.read() or "[]")
        except ValueError:  # cut off while it was written: the pieces show in the readings soon
            return []

    def _fits(self, needed_gb: float) -> bool:
        try:
            busy = self.meter.busy(time.monotonic())
            if busy is not None and busy > CROWDED_ABOVE:
                return False
            if self.meter.memory_gb() - needed_gb < MEMORY_KEPT_GB:
                return False
            container = self.meter.container()
        except (OSError, ValueError):  # a machine that does not say: one piece at a time
            return False
        if container is None:
            return True
        used, limit = container
        return used + needed_gb * GB < CONTAINER_FULL_ABOVE * limit


room = ServerRoom()


def in_threads() -> bool:
    """SQLite takes one writer at a time, and a test's threads would not see its data."""

    return connections["default"].vendor != "sqlite"


def side_by_side(
    do: Callable[[Any], Any],
    pieces: Iterable[Any],
    take: Callable[[Any, Any], None],
    *,
    proven: bool = False,
    leaves: bool = True,
) -> None:
    """``do`` each piece and hand ``take`` the piece and its result.

    ``leaves=False`` is for a job no other worker can go on with (it does not run under
    ``jobs/watch.py``): told to finish, it finishes every piece.
    """

    def told_to_finish() -> bool:
        return leaves and handover.asked()

    todo = list(pieces)
    if len(todo) < 2 or not in_threads():
        for piece in todo:
            if told_to_finish():
                raise handover.HandedOver
            take(piece, do(piece))
        return

    from almonium_studio.jobs.delivery import worker_thread

    @worker_thread
    def in_thread(piece: Any) -> Any:
        try:
            return do(piece)
        finally:
            # each thread opened its own database connection
            connections.close_all()

    todo.reverse()
    failure: BaseException | None = None
    at_work: dict[Future, Any] = {}
    with ThreadPoolExecutor(max_workers=len(todo), thread_name_prefix="piece") as pool:
        while at_work or (todo and failure is None):
            if todo and failure is None and told_to_finish():
                failure = handover.HandedOver()
            if (
                todo
                and failure is None
                and (proven or not at_work)
                and room.take(whatever=not at_work)
            ):
                piece = todo.pop()
                at_work[pool.submit(in_thread, piece)] = piece
                continue
            if not at_work:
                continue
            done, _ = wait(at_work, timeout=LOOK_AGAIN_SECONDS, return_when=FIRST_COMPLETED)
            for future in done:
                piece = at_work.pop(future)
                if error := future.exception():
                    failure = failure or error
                    continue
                try:
                    take(piece, future.result())
                except BaseException as error:  # noqa: BLE001 - raised below, with the rest kept
                    failure = failure or error
                proven = True
    if failure is not None:
        raise failure
