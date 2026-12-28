"""The pieces of a job made side by side, as many as the server has room for."""

from __future__ import annotations

import threading
from types import SimpleNamespace

import pytest

from almonium_studio.jobs import handover
from almonium_studio.jobs import side_by_side as module
from almonium_studio.jobs.places import GB
from almonium_studio.jobs.side_by_side import PIECE_GB, STARTING_SECONDS, ServerRoom

WAIT = 5


def meter(*, busy=0.2, memory_gb=11.0, container=None):
    return SimpleNamespace(
        busy=lambda now: busy, memory_gb=lambda: memory_gb, container=lambda: container
    )


@pytest.fixture
def threads(monkeypatch):
    """Pieces in threads, on a server with room for ``places`` of them at a time."""

    monkeypatch.setattr(module, "in_threads", lambda: True)
    monkeypatch.setattr(module, "LOOK_AGAIN_SECONDS", 0.01)

    def with_room(room):
        monkeypatch.setattr(module, "room", SimpleNamespace(take=room))

    with_room(lambda whatever=False: True)
    return with_room


class Pieces:
    """Pieces that are at work until the test finishes them."""

    def __init__(self, count, fails=()):
        self.fails = fails
        self.begun = [threading.Event() for _ in range(count)]
        self.finish = [threading.Event() for _ in range(count)]
        self.taken = []

    def do(self, number):
        self.begun[number].set()
        assert self.finish[number].wait(WAIT)
        if number in self.fails:
            raise ValueError(f"piece {number}")
        return number * 10

    def take(self, number, result):
        self.taken.append((number, result))

    def start(self, **options):
        self.error = None

        def job():
            try:
                module.side_by_side(self.do, range(len(self.begun)), self.take, **options)
            except BaseException as error:  # noqa: BLE001 - looked at by the test
                self.error = error

        self.job = threading.Thread(target=job)
        self.job.start()

    def end(self):
        for event in self.finish:
            event.set()
        self.job.join(WAIT)
        assert not self.job.is_alive()

    def at_work(self):
        return [number for number, event in enumerate(self.begun) if event.is_set()]


def test_the_first_piece_goes_alone_and_then_all_the_others(threads):
    pieces = Pieces(4)
    pieces.start()
    assert pieces.begun[0].wait(WAIT)
    assert not pieces.begun[1].wait(0.1)

    pieces.finish[0].set()
    assert all(pieces.begun[number].wait(WAIT) for number in (1, 2, 3))
    pieces.end()
    assert pieces.error is None
    assert sorted(pieces.taken) == [(0, 0), (1, 10), (2, 20), (3, 30)]


def test_a_job_whose_calls_have_worked_starts_all_at_once(threads):
    pieces = Pieces(4)
    pieces.start(proven=True)
    assert all(event.wait(WAIT) for event in pieces.begun)
    pieces.end()
    assert len(pieces.taken) == 4


def test_the_next_piece_starts_when_one_ends_and_not_when_the_slowest_has(threads):
    pieces = Pieces(4)
    threads(lambda whatever=False: whatever or len(pieces.at_work()) - len(pieces.taken) < 2)
    pieces.start(proven=True)
    assert pieces.begun[1].wait(WAIT)
    assert not pieces.begun[2].wait(0.1)

    pieces.finish[1].set()
    # the first is still at work
    assert pieces.begun[2].wait(WAIT)
    assert pieces.taken == [(1, 10)]
    pieces.end()
    assert len(pieces.taken) == 4


def test_a_job_keeps_one_piece_at_work_on_a_server_without_room(threads):
    threads(lambda whatever=False: whatever)
    pieces = Pieces(3)
    pieces.start(proven=True)
    assert pieces.begun[0].wait(WAIT)
    assert not pieces.begun[1].wait(0.1)
    pieces.end()
    assert pieces.taken == [(0, 0), (1, 10), (2, 20)]


def test_after_a_failure_nothing_is_started_and_what_is_in_hand_is_kept(threads):
    pieces = Pieces(4, fails={0})
    threads(lambda whatever=False: whatever or len(pieces.at_work()) < 2)
    pieces.start(proven=True)
    assert pieces.begun[1].wait(WAIT)
    pieces.finish[0].set()
    assert not pieces.begun[2].wait(0.1)
    pieces.end()
    assert str(pieces.error) == "piece 0"
    assert pieces.taken == [(1, 10)]
    assert pieces.at_work() == [0, 1]


def test_the_first_piece_failing_costs_one_call(threads):
    pieces = Pieces(50, fails={0})
    pieces.start()
    pieces.end()
    assert str(pieces.error) == "piece 0" and pieces.at_work() == [0]


def test_a_result_that_is_refused_stops_the_job_like_a_failure(threads):
    pieces = Pieces(3)

    def refuse(number, result):
        raise RuntimeError("the text changed")

    pieces.take = refuse
    pieces.start()
    pieces.end()
    assert str(pieces.error) == "the text changed" and pieces.at_work() == [0]


def test_a_worker_told_to_finish_starts_nothing_more_and_keeps_what_it_has(threads, monkeypatch):
    told = threading.Event()
    monkeypatch.setattr(handover, "asked", told.is_set)
    pieces = Pieces(5)
    threads(lambda whatever=False: whatever or len(pieces.at_work()) < 2)
    pieces.start(proven=True)
    assert pieces.begun[1].wait(WAIT)
    told.set()
    pieces.end()
    assert isinstance(pieces.error, handover.HandedOver)
    assert sorted(pieces.taken) == [(0, 0), (1, 10)]


def test_a_job_nobody_can_go_on_with_finishes_all_its_pieces(monkeypatch):
    monkeypatch.setattr(handover, "asked", lambda: True)
    taken = []
    module.side_by_side(str, range(3), lambda *piece: taken.append(piece), leaves=False)
    assert taken == [(0, "0"), (1, "1"), (2, "2")]
    with pytest.raises(handover.HandedOver):
        module.side_by_side(str, range(3), lambda *piece: taken.append(piece))
    assert len(taken) == 3


def test_there_is_room_while_the_server_and_the_container_have_memory(tmp_path):
    def room(**load):
        return ServerRoom(tmp_path / f"starts-{len(list(tmp_path.iterdir()))}", meter(**load))

    assert room().take()
    assert not room(memory_gb=4.55).take()
    assert not room(busy=0.95).take()
    # the processor has not been watched for long enough to say
    assert room(busy=None).take()
    assert room(container=(4 * GB, 8 * GB)).take()
    assert not room(container=(5.15 * GB, 8 * GB)).take()
    # a job without a piece at work always gets one
    assert room(memory_gb=1).take(whatever=True)


def test_pieces_just_started_are_counted_by_every_job_until_their_memory_shows(tmp_path):
    now = [1000.0]
    # room for three pieces, asked by two jobs of one container
    load = meter(memory_gb=4.5 + 3.5 * PIECE_GB)
    first, second = (ServerRoom(tmp_path / "starts", load, clock=lambda: now[0]) for _ in "12")
    assert first.take() and second.take() and first.take()
    assert not second.take() and not first.take()

    now[0] += STARTING_SECONDS + 1
    assert second.take()


def test_a_half_written_note_of_the_starts_stops_nothing(tmp_path):
    (tmp_path / "starts").write_text("[1000.0, 10")
    room = ServerRoom(tmp_path / "starts", meter(), clock=lambda: 1001.0)
    assert room.take() and room.take()
