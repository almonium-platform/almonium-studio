"""A worker fits its number of places to the load of the server it is on (jobs/places.py)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from kombu.common import QoS

from almonium_studio.jobs import places as module
from almonium_studio.jobs.places import GB, Load, Meter, PlacesByLoad, places_for

FREE = Load(busy=0.60, memory_gb=11)
IDLE = Load(busy=0.20, memory_gb=11)
SETTLED = Load(busy=0.80, memory_gb=11)
CROWDED = Load(busy=0.97, memory_gb=11)


def fit(load, places, in_hand, fewest=2, most=20):
    return places_for(load, places, in_hand, fewest=fewest, most=most)


def test_a_place_opens_only_when_every_place_is_taken_and_the_server_has_room():
    assert fit(FREE, 6, 6) == 7
    assert fit(IDLE, 6, 6) == 8
    assert fit(FREE, 6, 5) == 6
    assert fit(SETTLED, 6, 6) == 6
    assert fit(IDLE, 19, 19) == 20
    assert fit(IDLE, 20, 20) == 20


def test_a_crowded_server_closes_empty_places_first_then_a_quarter_at_a_time():
    assert fit(CROWDED, 12, 5) == 5
    assert fit(CROWDED, 12, 12) == 9
    assert fit(CROWDED, 3, 3) == 2
    assert fit(CROWDED, 2, 2) == 2
    assert fit(CROWDED, 6, 0) == 2


def test_places_closed_under_running_jobs_are_not_closed_again_before_those_jobs_end():
    assert fit(CROWDED, 9, 12) == 9
    # and with room again, one more job than it has now
    assert fit(FREE, 9, 12) == 13


def test_a_worker_with_little_to_do_does_not_keep_a_busy_hours_places():
    assert fit(IDLE, 18, 3) == 17
    assert fit(IDLE, 7, 3) == 7
    assert fit(IDLE, 4, 0) == 4


def test_little_memory_closes_places_and_some_memory_opens_none():
    assert fit(Load(busy=0.2, memory_gb=2.5), 8, 8) == 6
    assert fit(Load(busy=0.2, memory_gb=3.5), 8, 8) == 8
    assert fit(Load(busy=0.2, memory_gb=9, container=0.90), 8, 8) == 6
    assert fit(Load(busy=0.2, memory_gb=9, container=0.78), 8, 8) == 8


def test_a_worker_allowed_one_place_keeps_one():
    assert fit(IDLE, 1, 1, fewest=1, most=1) == 1
    assert fit(CROWDED, 1, 1, fewest=1, most=1) == 1


@pytest.fixture
def server(tmp_path):
    """The files a server and a container say their state in."""

    proc, cgroup = tmp_path / "proc", tmp_path / "cgroup"
    proc.mkdir()
    cgroup.mkdir()

    def say(cpu, available_gb=8.0, container=None):
        (proc / "stat").write_text(f"cpu  {' '.join(map(str, cpu))} 0 0\ncpu0 1 1 1\n")
        (proc / "meminfo").write_text(
            f"MemTotal: 1 kB\nMemAvailable:   {int(available_gb * GB / 1024)} kB\n"
        )
        if container:
            limit, used, cache = container
            (cgroup / "memory.max").write_text(f"{limit}\n")
            (cgroup / "memory.current").write_text(f"{used}\n")
            (cgroup / "memory.stat").write_text(f"anon 5\ninactive_file {cache}\n")

    return SimpleNamespace(say=say, meter=Meter(proc, cgroup))


#       user nice system idle iowait irq softirq steal
START = (100, 100, 100, 100, 100, 0, 0, 0)


def test_the_meter_waits_until_it_has_watched_long_enough(server):
    server.say(START)
    assert server.meter.read(1000) is None
    assert server.meter.read(1015) is None
    server.say((150, 100, 110, 120, 110, 0, 5, 5))
    load = server.meter.read(1030)
    assert load.busy == pytest.approx(0.70)
    assert load.memory_gb == pytest.approx(8.0)
    assert load.container is None


def test_low_priority_work_counts_as_free_and_time_taken_by_the_host_as_used(server):
    server.say(START)
    server.meter.read(0)
    server.say((100, 190, 100, 100, 100, 0, 0, 10))
    assert server.meter.read(30).busy == pytest.approx(0.10)


def test_the_meter_measures_the_last_half_minute_not_since_it_started(server):
    server.say(START)
    server.meter.read(0)
    server.say((1100, 100, 100, 100, 100, 0, 0, 0))
    server.meter.read(15)
    server.meter.read(30)
    server.say((1100, 100, 100, 1100, 100, 0, 0, 0))
    assert server.meter.read(60).busy == 0


def test_a_containers_limit_is_read_without_the_file_cache_it_can_drop(server):
    server.say(START, container=(1000, 900, 400))
    server.meter.read(0)
    server.say((200, *START[1:]), container=(1000, 900, 400))
    assert server.meter.read(30).container == pytest.approx(0.5)
    server.say((300, *START[1:]), container=("max", 900, 400))
    assert server.meter.read(60).container is None


class Pool:
    def __init__(self):
        self.num_processes = 1

    def grow(self, n):
        self.num_processes += n

    def shrink(self, n):
        self.num_processes -= n

    def maintain_pool(self):
        pass


@pytest.fixture
def worker(monkeypatch):
    """A worker's autoscaler with its jobs, its clock and its server in the test's hands."""

    hands = SimpleNamespace(now=1000.0, load=IDLE, jobs=0, broken=False)
    pool = Pool()
    qos = QoS(lambda prefetch_count: None, 4)
    consumer = SimpleNamespace(prefetch_multiplier=1, initial_prefetch_count=4, qos=qos)
    consumer._update_qos_eventually = lambda change: (
        qos.decrement_eventually(-change) if change < 0 else qos.increment_eventually(change)
    )
    controller = SimpleNamespace(max_concurrency=20, consumer=consumer)
    monkeypatch.setattr(module, "monotonic", lambda: hands.now)
    monkeypatch.setattr(PlacesByLoad, "qty", property(lambda self: hands.jobs))
    monkeypatch.setattr(PlacesByLoad, "processes", property(lambda self: pool.num_processes))
    scaler = PlacesByLoad(pool, 20, 1, worker=controller)

    def read(now):
        if hands.broken:
            raise OSError("no /proc here")
        return hands.load

    scaler.meter = SimpleNamespace(read=read)

    def look():
        hands.now += module.LOOK_EVERY_SECONDS
        scaler.maybe_scale()
        return scaler.max_concurrency

    hands.scaler, hands.look, hands.qos, hands.controller = scaler, look, qos, controller
    hands.pool, hands.consumer = pool, consumer
    return hands


def test_a_worker_starts_small_and_asks_the_queue_for_as_many_jobs_as_it_has_places(worker):
    assert worker.scaler.max_concurrency == worker.controller.max_concurrency == 4
    worker.jobs = 4
    assert worker.look() == 6
    assert worker.pool.num_processes == 4  # a process comes with its job
    assert worker.qos.value == worker.consumer.initial_prefetch_count == 6
    worker.jobs = 6
    worker.scaler.maybe_scale()
    assert worker.pool.num_processes == 6
    worker.load = CROWDED
    assert worker.look() == 5
    assert worker.qos.value == 5
    assert worker.pool.num_processes == 6  # no job is stopped


def test_it_looks_on_the_timer_not_at_every_job(worker):
    worker.jobs = 4
    assert worker.look() == 6
    worker.jobs = 6
    worker.scaler.maybe_scale()
    assert worker.scaler.max_concurrency == 6


def test_a_server_that_cannot_be_read_leaves_the_worker_as_it_is(worker, caplog):
    worker.jobs, worker.broken = 4, True
    assert worker.look() == 4
    assert "Could not fit the places" in caplog.text


def test_celerys_own_command_sets_the_most_places(worker):
    assert worker.scaler.update(3, 1) == (3, 1)
    assert worker.scaler.max_concurrency == worker.qos.value == 3
    worker.jobs = 3
    assert worker.look() == 3
    assert worker.scaler.info()["most"] == 3


def test_a_worker_back_from_a_lost_connection_comes_to_ask_for_all_its_places(worker):
    worker.qos.value = 1  # what Celery comes back with when three jobs were at work
    worker.jobs = 3
    assert [worker.look() and worker.qos.value for _ in range(4)] == [2, 3, 4, 4]


def test_a_job_that_waits_for_its_hour_does_not_lower_what_the_worker_asks_for(worker):
    worker.qos.value = 6  # Celery asks for one more for each job it holds until later
    worker.look()
    assert worker.qos.value == 6
