"""What every server's workers are doing now, for the dashboard.

The studio's jobs are taken by workers on several servers (its own and those that lend their
processors), and each fits its number of places to its server's load (jobs/places.py). Until
25 December 2026 that could only be read from each container's log, one server at a time.

Every worker answers one question over the queue (``places``): which server it is on, which
queues it takes, how many places it has open and how many jobs it has in hand, and what it
last read of the server's processor and memory. The clock asks all of them several times a
minute (``manage.py production_clock``) and writes the answers down in one row
(``WorkersSeen``); the dashboard reads the row, so no page waits for a worker to answer.

A worker told to stop at a release takes no more questions while it finishes the jobs it
has, so it is not in the picture; the server's processor, read by the workers that do
answer, still shows its share.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import timedelta

from celery.worker.control import inspect_command

# The clock asks this often, and waits this long for the answers.
LOOK_EVERY_SECONDS = 10
ANSWER_WITHIN_SECONDS = 2.0
# Answers older than this are shown as old: the clock is down or cannot reach the queue.
OLD_AFTER = timedelta(seconds=90)

# What a queue's jobs are, in the dashboard's words and in the order it shows them.
KINDS = {
    "plans": "Book jobs",
    "asks": "Questions",
    "asks-live": "Readers' words",
    "alignment": "Sentence alignment",
    "live": "Books a reader waits for",
    # only where a queue is named for them (settings.TEXT_QUEUE); elsewhere they are below
    "text": "Sentences and word counts",
    "celery": "Publishing and word counts",
}


@inspect_command()
def places(state, **_) -> dict:
    """This worker's answer. Runs in the worker's main process; reads nothing but memory."""

    from celery.worker import state as worker_state
    from django.conf import settings

    worker = state.consumer.controller
    autoscaler = getattr(worker, "autoscaler", None)
    answer = {
        "server": settings.STUDIO_SERVER,
        "queues": sorted(
            queue.name for queue in getattr(state.consumer.task_consumer, "queues", None) or []
        ),
    }
    if autoscaler is None:
        size = worker.pool.num_processes
        return answer | {
            "places": size,
            "most": size,
            "in_hand": len(worker_state.active_requests),
            "load": None,
        }
    load = getattr(autoscaler, "load", None)
    return answer | {
        "places": autoscaler.max_concurrency,
        "most": getattr(autoscaler, "most", autoscaler.max_concurrency),
        "in_hand": autoscaler.qty,
        "load": None
        if load is None
        else {"busy": load.busy, "memory_gb": load.memory_gb, "container": load.container},
    }


def look(within: float = ANSWER_WITHIN_SECONDS) -> int:
    """Ask every worker and write the answers down; how many answered."""

    from django.utils import timezone

    from almonium_studio.catalog.models import WorkersSeen
    from almonium_studio.config.celery import app

    answers = app.control.inspect(timeout=within)._request("places") or {}
    workers = [
        {"name": name, **answer}
        for name, answer in sorted(answers.items())
        # a worker of an image older than this module answers that it does not know the question
        if isinstance(answer, dict) and "places" in answer
    ]
    WorkersSeen.objects.update_or_create(
        pk=1, defaults={"seen_at": timezone.now(), "workers": workers}
    )
    return len(workers)


def servers(now=None) -> dict | None:
    """The servers and their workers as last seen, or None when nobody has looked yet."""

    from django.utils import timezone

    from almonium_studio.catalog.models import WorkersSeen

    seen = WorkersSeen.objects.filter(pk=1).first()
    if seen is None:
        return None
    by_server = defaultdict(list)
    for worker in seen.workers:
        by_server[worker.get("server") or worker["name"].rpartition("@")[2]].append(worker)
    rows = [_server(name, workers) for name, workers in sorted(by_server.items())]
    return {
        "seen_at": seen.seen_at,
        "old": (now or timezone.now()) - seen.seen_at > OLD_AFTER,
        "servers": rows,
        "in_hand": sum(row["in_hand"] for row in rows),
        "places": sum(row["places"] for row in rows),
    }


def _server(name: str, workers: list[dict]) -> dict:
    """One server's row: what its workers read of it, and each kind of worker on it."""

    loads = [worker["load"] for worker in workers if worker.get("load")]
    kinds = defaultdict(lambda: {"places": 0, "most": 0, "in_hand": 0, "workers": 0})
    for worker in workers:
        kind = kinds[_kind(worker)]
        kind["places"] += worker["places"]
        kind["most"] += worker["most"]
        kind["in_hand"] += worker["in_hand"]
        kind["workers"] += 1
    return {
        "name": name,
        # every worker reads the same machine; they differ by the seconds between two looks
        "busy": round(100 * sum(load["busy"] for load in loads) / len(loads)) if loads else None,
        "memory_gb": min(load["memory_gb"] for load in loads) if loads else None,
        "kinds": [{"name": kind, **numbers} for kind, numbers in sorted(kinds.items(), key=_place)],
        "in_hand": sum(worker["in_hand"] for worker in workers),
        "places": sum(worker["places"] for worker in workers),
    }


def _place(kind: tuple[str, dict]) -> tuple[int, str]:
    """Where a kind of worker stands in a server's row: the known kinds first, in their order."""

    names = list(KINDS.values())
    return (names.index(kind[0]) if kind[0] in names else len(names), kind[0])


def _kind(worker: dict) -> str:
    named = ", ".join(KINDS.get(queue, queue) for queue in worker.get("queues") or [])
    # a worker that names no queue is shown by the first part of its own name
    return named or worker["name"].partition("@")[0]
