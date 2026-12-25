"""The dashboard shows what every server's workers are doing (jobs/servers.py)."""

from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.contrib.auth import get_user_model
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from almonium_studio.catalog.models import WorkersSeen
from almonium_studio.config.celery import app
from almonium_studio.jobs import servers
from almonium_studio.jobs.places import Load


def _state(queues, *, autoscaler=None, processes=1):
    controller = SimpleNamespace(
        autoscaler=autoscaler, pool=SimpleNamespace(num_processes=processes)
    )
    consumer = SimpleNamespace(
        controller=controller,
        task_consumer=SimpleNamespace(queues=[SimpleNamespace(name=name) for name in queues]),
    )
    return SimpleNamespace(consumer=consumer)


def test_a_worker_says_its_server_its_queues_its_places_and_what_it_read_of_the_server(settings):
    settings.STUDIO_SERVER = "altair"
    scaler = SimpleNamespace(
        max_concurrency=6, most=20, qty=4, load=Load(busy=0.18, memory_gb=20.3, container=0.17)
    )

    assert servers.places(_state(["plans"], autoscaler=scaler)) == {
        "server": "altair",
        "queues": ["plans"],
        "places": 6,
        "most": 20,
        "in_hand": 4,
        "load": {"busy": 0.18, "memory_gb": 20.3, "container": 0.17},
    }
    # before its first reading it has nothing to say of the server
    scaler.load = None
    assert servers.places(_state(["plans"], autoscaler=scaler))["load"] is None


def test_a_worker_with_a_fixed_number_of_processes_answers_with_that_number(settings, monkeypatch):
    from celery.worker import state as worker_state

    settings.STUDIO_SERVER = ""
    monkeypatch.setattr(worker_state, "active_requests", {object()})

    assert servers.places(_state(["live"], processes=1)) == {
        "server": "",
        "queues": ["live"],
        "places": 1,
        "most": 1,
        "in_hand": 1,
        "load": None,
    }


def test_every_worker_of_this_code_knows_the_question():
    from celery.worker.control import Panel

    app.loader.import_default_modules()

    assert Panel.data["places"] is servers.places


def _answer(server, queue, places, in_hand, *, most=20, busy=None, memory=None):
    load = None if busy is None else {"busy": busy, "memory_gb": memory, "container": 0.1}
    return {
        "server": server,
        "queues": [queue],
        "places": places,
        "most": most,
        "in_hand": in_hand,
        "load": load,
    }


@pytest.fixture
def asked(monkeypatch):
    """The answers the workers give when the clock asks; the test fills them in."""

    answers = {}

    class Inspect:
        def __init__(self, timeout):
            assert timeout == servers.ANSWER_WITHIN_SECONDS

        def _request(self, command):
            assert command == "places"
            return answers or None

    monkeypatch.setattr(app.control, "inspect", lambda timeout: Inspect(timeout))
    return answers


@pytest.mark.django_db
def test_the_clock_writes_down_what_the_workers_answer_and_the_next_look_replaces_it(asked):
    asked["plans-reserve-r1@altair"] = _answer("altair", "plans", 6, 4, busy=0.2, memory=20.0)
    # a worker of an image from before the question existed
    asked["plans-oci@old"] = {"error": "KeyError('places')"}

    assert servers.look() == 1
    seen = WorkersSeen.objects.get()
    assert [worker["name"] for worker in seen.workers] == ["plans-reserve-r1@altair"]
    assert seen.workers[0]["in_hand"] == 4

    asked.clear()
    assert servers.look() == 0
    assert WorkersSeen.objects.get().workers == []


@pytest.mark.django_db
def test_the_workers_are_shown_by_server_and_by_what_their_jobs_are():
    assert servers.servers() is None  # nobody has looked yet

    now = timezone.now()
    WorkersSeen.objects.create(
        seen_at=now,
        workers=[
            {"name": "plans-oci@3f1c", **_answer("andromeda", "plans", 8, 8, busy=0.9, memory=3.5)},
            {"name": "asks-oci@77aa", **_answer("andromeda", "asks", 5, 2, busy=0.8, memory=4.0)},
            {"name": "live@9b2c", **_answer("andromeda", "live", 1, 0, most=1)},
            {
                "name": "plans-reserve-r2@altair",
                **_answer("altair", "plans", 6, 4, busy=0.18, memory=20.3),
            },
            {
                "name": "plans-reserve-r3@altair",
                **_answer("altair", "plans", 4, 1, busy=0.2, memory=20.1),
            },
            # a worker whose deployment does not say the server is shown under its own host
            {"name": "asks-reserve@almonium", **_answer("", "asks", 4, 0)},
        ],
    )

    seen = servers.servers(now=now + timedelta(seconds=30))

    assert not seen["old"]
    assert (seen["in_hand"], seen["places"]) == (15, 28)
    almonium, altair, andromeda = seen["servers"]
    assert (altair["name"], altair["busy"], altair["memory_gb"]) == ("altair", 19, 20.1)
    assert altair["kinds"] == [
        {"name": "Book jobs", "places": 10, "most": 40, "in_hand": 5, "workers": 2}
    ]
    assert (almonium["name"], almonium["busy"], almonium["memory_gb"]) == ("almonium", None, None)
    assert (andromeda["busy"], andromeda["memory_gb"]) == (85, 3.5)
    assert [(kind["name"], kind["in_hand"], kind["places"]) for kind in andromeda["kinds"]] == [
        ("Book jobs", 8, 8),
        ("Questions", 2, 5),
        ("Books a reader waits for", 0, 1),
    ]
    assert servers.servers(now=now + servers.OLD_AFTER + timedelta(seconds=1))["old"]


@pytest.fixture
def staff():
    user = get_user_model().objects.create_user(
        "owner", password="safe-test-password", is_staff=True
    )
    client = Client()
    client.force_login(user)
    return client


@pytest.mark.django_db
def test_the_dashboard_has_the_servers_and_gives_that_part_alone_to_whoever_asks_again(staff):
    page = staff.get(reverse("catalog:dashboard")).content.decode()
    assert '<details class="book-queue" id="servers">' in page
    assert "no worker has been asked yet" in page

    WorkersSeen.objects.create(
        seen_at=timezone.now(),
        workers=[
            {
                "name": "plans-reserve-r2@altair",
                **_answer("altair", "plans", 6, 4, busy=0.18, memory=20.3),
            }
        ],
    )
    part = staff.get(reverse("catalog:servers")).content.decode()

    assert part.lstrip().startswith("{#") is False
    assert "<summary" in part and "<html" not in part
    assert "altair 18%" in part
    assert "processor 18% busy · 20.3 GB free" in part
    assert "Book jobs 4 of 6" in part
    assert "4 of 6 places taken" in part
    assert "These numbers are old" not in part

    WorkersSeen.objects.update(seen_at=timezone.now() - timedelta(minutes=5))
    assert "These numbers are old" in staff.get(reverse("catalog:servers")).content.decode()


@pytest.mark.django_db
def test_the_servers_are_shown_to_staff_only(client):
    assert client.get(reverse("catalog:servers")).status_code == 302
