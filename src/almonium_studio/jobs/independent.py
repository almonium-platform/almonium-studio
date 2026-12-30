"""Finish independent work before yielding the delivery to the clock.

A pass lasts one delivery at most. Each reader stores its own validated answers,
as before. Only capacity failures can be postponed, and no partial result can
reach a join (a verdict, a correction, a further reading or a publication).
"""

from contextlib import contextmanager
from contextvars import ContextVar
from threading import Lock

from almonium_studio.ai.cli_calls import AllowanceUsedUp, NetworkDown
from almonium_studio.jobs.retry import Unavailable
from almonium_studio.jobs.side_by_side import side_by_side
from almonium_studio.spending.plan_health import plan_of_error

# Retrying a refused reader for every chapter of a long book can tie up a
# worker for hours. Threads in side_by_side inherit the pass via copy_context.
_unavailable = ContextVar("unavailable_readers", default=None)


@contextmanager
def reading_pass():
    token = _unavailable.set({})
    try:
        yield
    finally:
        _unavailable.reset(token)


class Pending:
    """Collect holds in a group of independent pieces. Raise before combining them."""

    holds = (AllowanceUsedUp, NetworkDown, Unavailable)

    def __init__(self):
        self.errors = []
        self.lock = Lock()

    @contextmanager
    def attempt(self):
        try:
            yield
        except self.holds as error:
            with self.lock:
                self.errors.append(error)

    def finish(self):
        if self.errors:
            # An outage has its own backoff. For two closed plans, resume
            # as soon as either can make progress.
            for error in self.errors:
                if not isinstance(error, AllowanceUsedUp):
                    raise error
            plans = set()
            for error in self.errors:
                plans.update(getattr(error, "waiting_plans", (plan_of_error(str(error)),)))
            error = self.errors[0]
            error.waiting_plans = tuple(sorted(plans))
            raise error


def panel(readers, read, *, standing=None):
    """Keep configured order and require every answer, even when the first reader is away."""
    pending = Pending()
    answers = []
    closed = _unavailable.get()
    for i, reader in enumerate(readers):
        if standing and standing[i]:
            answers.append(standing[i])
            continue
        key = (reader.get("provider"), reader.get("model")) if isinstance(reader, dict) else reader
        if closed is not None and key in closed:
            # Do not keep extending one traceback across hundreds of chapters.
            pending.errors.append(closed[key].with_traceback(None))
            continue
        with pending.attempt():
            try:
                answers.append(read(reader))
            except pending.holds as error:
                if closed is not None:
                    closed[key] = error
                raise
    pending.finish()
    return answers


def across(do, pieces, take):
    """Keep the server's normal concurrency limits. Only completed pieces reach take."""
    pending = Pending()
    missing = object()

    def work(piece):
        with pending.attempt():
            return do(piece)
        return missing

    def save(piece, result):
        if result is not missing:
            take(piece, result)

    with reading_pass():
        side_by_side(work, pieces, save)
    pending.finish()
