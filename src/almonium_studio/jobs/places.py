"""How many jobs a worker runs side by side, from how busy its server is.

A server used to be given a number of places by hand, and the queue gives a job to any worker
with a free place. The number knew nothing of what else the server does (the database, a
release's second set of workers, the dictionary's passes), so one server stood at five times
its cores while another had room. A worker started with ``PLACES_BY_LOAD`` finds its number
itself: every few seconds it reads the processor and the memory of the server it is on, opens
a place while there is room and work for it, and closes places while there is not. Every kind
of worker on every server follows the same rule, and each reads the whole server, so they
make room for one another and for everything that is not a worker.

A closed place never stops a job: the worker takes nothing new until enough jobs have ended.
``--autoscale=N,M`` keeps its meaning as the limits: never more than N places, never fewer
than M processes.
"""

from __future__ import annotations

import logging
from collections import deque
from pathlib import Path
from time import monotonic
from typing import NamedTuple

from celery.worker.autoscale import Autoscaler

logger = logging.getLogger(__name__)

# The processor's share in use, between which nothing changes.
ROOM_BELOW = 0.75
CROWDED_ABOVE = 0.85
# With this little in use, places open two at a time.
PLENTY_BELOW = 0.50
# The server's memory left for whoever asks next, in gigabytes, between which nothing changes.
MEMORY_FOR_ONE_MORE_GB = 4.0
MEMORY_KEPT_GB = 3.0
# The container's own memory limit, as the share of it in use: Docker kills what goes over it.
CONTAINER_ROOM_BELOW = 0.70
CONTAINER_CROWDED_ABOVE = 0.85
# A worker starts with this many places and, when it has little to do, returns to this many
# more than the jobs it has, so that a sudden queue is not taken all at once.
PLACES_AT_START = 4
# A crowded server's workers go down to this many and no further: every kind of job goes on.
FEWEST_PLACES = 2
LOOK_EVERY_SECONDS = 15
# One reading of the processor covers at least this long.
MEASURED_OVER_SECONDS = 30

GB = 1024**3


class Load(NamedTuple):
    busy: float
    memory_gb: float
    container: float | None = None

    @property
    def crowded(self) -> bool:
        return (
            self.busy > CROWDED_ABOVE
            or self.memory_gb < MEMORY_KEPT_GB
            or (self.container is not None and self.container > CONTAINER_CROWDED_ABOVE)
        )

    @property
    def has_room(self) -> bool:
        return (
            self.busy < ROOM_BELOW
            and self.memory_gb > MEMORY_FOR_ONE_MORE_GB
            and (self.container is None or self.container < CONTAINER_ROOM_BELOW)
        )

    def __str__(self) -> str:
        said = f"processor {self.busy:.0%} busy, {self.memory_gb:.1f} GB free"
        if self.container is not None:
            said += f", container {self.container:.0%} full"
        return said


def places_for(load: Load, places: int, in_hand: int, *, fewest: int, most: int) -> int:
    """The number of places to have next, for a worker with ``places`` and ``in_hand`` jobs."""

    if load.crowded:
        if in_hand > places:
            return places  # closed already; its jobs have not ended yet
        if in_hand < places:
            return max(fewest, in_hand)  # the empty ones first
        return max(fewest, places - max(1, places // 4))
    if in_hand >= places:
        if load.has_room:
            return min(most, max(places, in_hand) + (2 if load.busy < PLENTY_BELOW else 1))
        return places
    if places > in_hand + PLACES_AT_START:
        return max(fewest, places - 1)
    return places


class Meter:
    """Reads the server this process is on. Inside a container /proc is still the server's."""

    def __init__(self, proc: Path = Path("/proc"), cgroup: Path = Path("/sys/fs/cgroup")):
        self.proc = proc
        self.cgroup = cgroup
        self.seen: deque[tuple[float, int, int]] = deque()

    def read(self, now: float) -> Load | None:
        """The load now, or None until the processor has been watched for long enough."""

        busy = self.busy(now)
        if busy is None:
            return None
        container = self.container()
        return Load(
            busy=busy,
            memory_gb=self.memory_gb(),
            container=container and container[0] / container[1],
        )

    def busy(self, now: float) -> float | None:
        """The processor's share in use, or None until it has been watched for long enough."""

        busy, total = self._processor()
        self.seen.append((now, busy, total))
        # the newest reading that is old enough, and nothing before it
        while len(self.seen) > 1 and now - self.seen[1][0] >= MEASURED_OVER_SECONDS:
            self.seen.popleft()
        then, busy_then, total_then = self.seen[0]
        if now - then < MEASURED_OVER_SECONDS or total <= total_then:
            return None
        return (busy - busy_then) / (total - total_then)

    def _processor(self) -> tuple[int, int]:
        """Ticks in use and all ticks since the server started.

        What runs with a low priority (``nice``: the dictionary's passes) gives way to a job,
        so its time counts as free. Time the machine's owner took back (steal) does not.
        """

        line = (self.proc / "stat").read_text().split("\n", 1)[0]
        user, nice, system, idle, iowait, irq, softirq, steal = map(int, line.split()[1:9])
        busy = user + system + irq + softirq + steal
        return busy, busy + nice + idle + iowait

    def memory_gb(self) -> float:
        """The server's memory left for whoever asks next."""

        for line in (self.proc / "meminfo").read_text().splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) * 1024 / GB
        raise ValueError("The server does not say how much memory is available.")

    def container(self) -> tuple[int, int] | None:
        """The container's memory in use, file cache it can drop aside, and its limit."""

        try:
            limit = (self.cgroup / "memory.max").read_text().strip()
            used = int((self.cgroup / "memory.current").read_text())
            stat = dict(
                line.split() for line in (self.cgroup / "memory.stat").read_text().splitlines()
            )
        except (OSError, ValueError):
            return None  # not in a container
        if limit == "max":
            return None
        return used - int(stat.get("inactive_file", 0)), int(limit)


class PlacesByLoad(Autoscaler):
    """Celery's autoscaler, whose upper limit follows the server's load.

    Celery starts and ends processes between the two limits as jobs come. This moves the upper
    one, and with it the number of jobs the worker asks the queue for.
    """

    def __init__(self, pool, max_concurrency, min_concurrency=0, worker=None, **options):
        start = min(max_concurrency, PLACES_AT_START)
        options["keepalive"] = LOOK_EVERY_SECONDS
        super().__init__(pool, start, min_concurrency, worker=worker, **options)
        self._limit(max_concurrency)
        self.meter = Meter()
        self.looked_at = None
        # the last reading, for whoever asks what this worker sees (jobs/servers.py)
        self.load: Load | None = None
        # the consumer is made after this and asks the queue for this many jobs at first
        worker.max_concurrency = start

    def _limit(self, most: int) -> None:
        self.most = most
        self.fewest = min(FEWEST_PLACES, most)

    def maybe_scale(self, req=None):
        # Called for every job that arrives as well as on the timer.
        now = monotonic()
        if self.looked_at is None or now - self.looked_at >= LOOK_EVERY_SECONDS - 1:
            self.looked_at = now
            try:
                self._look(now)
            except Exception:  # the worker goes on with the places it has
                logger.exception("Could not fit the places to the server's load.")
        super().maybe_scale(req)

    def _look(self, now: float) -> None:
        load = self.meter.read(now)
        if load is None:
            return
        self.load = load
        places, in_hand = self.max_concurrency, self.qty
        wanted = places_for(load, places, in_hand, fewest=self.fewest, most=self.most)
        if wanted != places:
            logger.info("Places %s -> %s: %s, %s jobs in hand.", places, wanted, load, in_hand)
            self._open(wanted)
        elif in_hand < places:
            self._ask_for_what_a_lost_connection_took()

    def _open(self, places: int) -> None:
        change, self.max_concurrency = places - self.max_concurrency, places
        consumer = self.worker.consumer
        # what a new connection to the queue starts with
        consumer.initial_prefetch_count = places * consumer.prefetch_multiplier
        if getattr(consumer, "qos", None) is not None:
            consumer._update_qos_eventually(change)

    def _ask_for_what_a_lost_connection_took(self) -> None:
        """Celery comes back from a lost connection asking for as many jobs as it had processes
        then, less those at work, which can stay under the places it has: one more each look."""

        consumer = self.worker.consumer
        qos = getattr(consumer, "qos", None)
        if qos is not None and 0 < qos.value < self.max_concurrency * consumer.prefetch_multiplier:
            qos.increment_eventually(1)

    def update(self, max=None, min=None):  # noqa: A002 - Celery's names
        """``celery control autoscale N M``: N is the most places from now on."""

        with self.mutex:
            if max is not None:
                self._limit(max)
                if self.max_concurrency > max:
                    self._open(max)
        if min is not None:
            super().update(min=min)
        return self.most, self.min_concurrency

    def info(self):
        return {**super().info(), "most": self.most}
