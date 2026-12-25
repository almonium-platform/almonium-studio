"""The clock sends the ticks; no production waits on a message a worker holds."""

from __future__ import annotations

import logging
from datetime import timedelta
from io import StringIO

import pytest
from django.core.management import call_command
from django.utils import timezone

from almonium_studio.catalog.management.commands import factory_tick, production_clock
from almonium_studio.catalog.models import Edition, PipelineRun, ProductionTick, Work
from almonium_studio.productions import clock, tasks
from almonium_studio.productions.production import TICK_SECONDS, VERSION


def _production(slug, status=PipelineRun.Status.RUNNING, *, version=VERSION, silent_for=None):
    work = Work.objects.create(slug=f"clock-{slug}", title=slug, author="Author")
    source = Edition.objects.create(work=work, slug=f"clock-{slug}-en", language="en")
    run = PipelineRun.objects.create(
        edition=source,
        stage=PipelineRun.Stage.ADAPT,
        processor_version=version,
        status=status,
        input_hash="",
        idempotency_key=f"{slug}:production",
        summary={"levels": ["B2"], "languages": []},
    )
    if silent_for is not None:
        PipelineRun.objects.filter(pk=run.pk).update(updated_at=timezone.now() - silent_for)
    return run


@pytest.fixture
def sent(monkeypatch):
    """The ticks sent, as (run id, options)."""

    ticks = []
    monkeypatch.setattr(
        tasks.produce_edition,
        "apply_async",
        lambda args, **options: ticks.append((args[0], options)),
    )
    return ticks


@pytest.mark.django_db
def test_the_clock_sends_one_tick_to_every_production_under_way_and_to_nothing_else(sent):
    running = _production("running")
    queued = _production("queued", PipelineRun.Status.QUEUED)
    _production("ready", PipelineRun.Status.SUCCEEDED)
    _production("held", PipelineRun.Status.FAILED)
    # a job of another kind on a book is not a production
    _production("audit", version="fidelity-audit-v1")

    assert clock.send_ticks() == 2

    assert {run_id for run_id, _ in sent} == {str(running.pk), str(queued.pk)}
    # a tick no worker took before the clock has sent two more is not run
    assert all(options == {"expires": 2 * TICK_SECONDS} for _, options in sent)


def test_a_tick_moves_the_production_and_does_not_ask_for_the_next_one(monkeypatch, sent):
    moved = []
    monkeypatch.setattr(
        "almonium_studio.productions.production.advance",
        lambda run_id: moved.append(run_id) and False,
    )
    monkeypatch.setattr(tasks.produce_edition, "delay", lambda *args: sent.append(args))

    tasks.produce_edition.run("a-run")

    # the production is not finished, and the tick still sends nothing: a message held by
    # a worker that is stopping must not be what a production waits for
    assert moved == ["a-run"] and sent == []


@pytest.mark.django_db
def test_a_production_whose_tick_was_lost_gets_the_next_one(sent):
    run = _production("lost")

    clock.send_ticks()
    sent.clear()  # no worker ever ran it
    clock.send_ticks()

    assert [run_id for run_id, _ in sent] == [str(run.pk)]


@pytest.mark.django_db
def test_one_round_by_hand_says_how_many_it_sent(sent):
    _production("by-hand")
    out = StringIO()

    call_command("production_clock", "--once", stdout=out)

    assert out.getvalue().strip() == "Sent 0 waiting job(s) and a tick to 1 production(s)."
    assert len(sent) == 1


class _Stop(Exception):
    pass


@pytest.mark.django_db
def test_the_clock_outlives_a_round_that_could_not_be_sent(monkeypatch, caplog):
    rounds = []

    def send():
        rounds.append(len(rounds))
        if len(rounds) == 1:
            raise OSError("the queue is away")
        return 3

    now = [0.0]

    def sleep(seconds):
        now[0] += seconds
        if len(rounds) == 4:
            raise _Stop

    monkeypatch.setattr(production_clock, "send_ticks", send)
    monkeypatch.setattr(production_clock, "send_due", lambda: 0)
    monkeypatch.setattr(production_clock, "look", lambda: 0)
    monkeypatch.setattr(production_clock, "look_at_queues", lambda: 0)
    monkeypatch.setattr(production_clock.time, "sleep", sleep)
    monkeypatch.setattr(production_clock.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(production_clock.connections, "close_all", lambda: rounds.append("closed"))
    out = StringIO()

    with caplog.at_level(logging.ERROR), pytest.raises(_Stop):
        call_command("production_clock", stdout=out)

    # the failed round is logged, its connection dropped, and the next rounds are sent
    assert rounds == [0, "closed", 2, 3]
    assert "could not send its ticks" in caplog.text
    # the number of productions is said when it changes, not every thirty seconds
    assert out.getvalue().splitlines() == [f"Ticking 3 production(s) every {TICK_SECONDS}s."]


def test_between_two_rounds_the_clock_asks_the_workers_and_a_round_is_no_longer_for_it(
    monkeypatch,
):
    now = [100.0]
    asked, rounds = [], []

    def look():
        asked.append(now[0])
        now[0] += 2.0  # the seconds the workers are given to answer
        if len(asked) == 2:
            raise OSError("the queue is away")
        return 9

    def send():
        rounds.append(now[0])
        return 0

    def sleep(seconds):
        # the command catches what a round raises, so only its wait can end the test
        if len(rounds) == 3:
            raise _Stop
        assert len(asked) < 20, "the clock does not come back from its wait"
        now[0] += seconds

    monkeypatch.setattr(production_clock, "send_ticks", send)
    monkeypatch.setattr(production_clock, "send_due", lambda: 0)
    monkeypatch.setattr(production_clock, "look", look)
    monkeypatch.setattr(production_clock, "look_at_queues", lambda: 0)
    monkeypatch.setattr(production_clock.time, "sleep", sleep)
    monkeypatch.setattr(production_clock.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(production_clock.connections, "close_all", lambda: None)

    with pytest.raises(_Stop):
        call_command("production_clock", stdout=StringIO())

    # three questions in a round, one of them lost, and the next round starts on time
    assert asked == [100.0, 112.0, 124.0, 130.0, 142.0, 154.0, 160.0]
    assert rounds == [100.0, 100.0 + TICK_SECONDS, 100.0 + 2 * TICK_SECONDS]


@pytest.mark.django_db
def test_a_production_no_tick_looked_at_for_ten_minutes_stands_still():
    still = _production("still", silent_for=timedelta(minutes=11))
    _production("fresh", silent_for=timedelta(minutes=9))
    _production("done", PipelineRun.Status.SUCCEEDED, silent_for=timedelta(hours=3))
    # a tick at work on it (it mends a chapter) holds the claim: that is not standing still
    mending = _production("mending", silent_for=timedelta(minutes=20))
    ProductionTick.objects.create(
        run=mending,
        token="00000000-0000-0000-0000-000000000001",
        expires_at=timezone.now() + timedelta(minutes=4),
    )
    # a claim that ended is a tick that died
    died = _production("died", silent_for=timedelta(minutes=30))
    ProductionTick.objects.create(
        run=died,
        token="00000000-0000-0000-0000-000000000002",
        expires_at=timezone.now() - timedelta(minutes=20),
    )

    assert clock.standing_still() == [died, still]


@pytest.fixture
def quiet_pass(monkeypatch, settings):
    """The factory pass with everything but the productions' check switched off."""

    settings.FACTORY_ENABLED = False
    for name in ("recover_due", "check_translations"):
        monkeypatch.setattr(factory_tick, name, lambda: None)
    monkeypatch.setattr(factory_tick.book_senses, "recover_due", lambda: None)
    monkeypatch.setattr(factory_tick.translation_cefr, "dispatch_due", lambda: None)
    monkeypatch.setattr(factory_tick, "record_if_due", lambda: None)
    monkeypatch.setattr(factory_tick.book_examples, "tick", lambda: {})


@pytest.mark.django_db
def test_the_factory_pass_logs_an_error_and_ticks_when_productions_stand_still(
    quiet_pass, sent, caplog
):
    still = _production("stood", silent_for=timedelta(minutes=40))
    moving = _production("moving")

    with caplog.at_level(logging.ERROR):
        call_command("factory_tick", stdout=StringIO())

    assert "1 production(s) were not looked at for over 10 minutes (clock-stood-en)" in caplog.text
    assert "production_clock" in caplog.text
    assert {run_id for run_id, _ in sent} == {str(still.pk), str(moving.pk)}


@pytest.mark.django_db
def test_the_factory_pass_sends_nothing_while_the_clock_does_its_work(quiet_pass, sent, caplog):
    _production("ticked")

    with caplog.at_level(logging.ERROR):
        call_command("factory_tick", stdout=StringIO())

    assert sent == [] and "not looked at" not in caplog.text


@pytest.mark.django_db
def test_the_factory_pass_survives_a_check_that_cannot_be_made(quiet_pass, monkeypatch, caplog):
    def broken():
        raise RuntimeError("no database")

    monkeypatch.setattr(factory_tick.clock, "standing_still", broken)

    with caplog.at_level(logging.ERROR):
        call_command("factory_tick", stdout=StringIO())

    assert "Could not check whether the productions are being ticked" in caplog.text
