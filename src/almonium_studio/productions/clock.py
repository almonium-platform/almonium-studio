"""The clock that keeps the productions moving.

A production moves when a tick looks at it (``tasks.produce_edition``). Until
25 December 2026 a tick asked for the next one itself, as a message a worker held for thirty
seconds. That message was the only thing that would ever call the production again: a plans
worker told to stop at a release keeps the delayed messages it holds until it has finished
its jobs, which is hours, and sixteen productions stood still behind two such workers.

Now nothing a worker holds decides it. A process of its own (``manage.py production_clock``,
the ``clock`` container) reads from the database which productions are under way and sends
each of them a tick, every ``TICK_SECONDS``. A tick that is lost costs thirty seconds. A tick
nobody ran in time is thrown away where it waits, so a queue that stood for an hour does not
come back as an hour of ticks; one that arrives twice finds the production claimed
(``production._one_tick``) and does nothing.
"""

from __future__ import annotations

from datetime import timedelta

from django.utils import timezone

from almonium_studio.catalog.models import PipelineRun
from almonium_studio.productions.production import ACTIVE, TICK_SECONDS, VERSION

# A tick no worker took for this long is not run: the clock has sent the next one since.
TICK_EXPIRES_SECONDS = 2 * TICK_SECONDS
# A production no tick has looked at for this long stands still: the clock is down, or no
# plans worker takes its ticks. A tick at work on it (it mends a chapter for minutes) holds
# the claim and is not counted.
STANDING_STILL = timedelta(minutes=10)


def under_way():
    """The productions a tick has something to do for."""

    return PipelineRun.objects.filter(processor_version=VERSION, status__in=ACTIVE)


def send_ticks() -> int:
    """Send every production under way one tick; how many were sent."""

    from almonium_studio.productions.tasks import produce_edition

    run_ids = [str(run_id) for run_id in under_way().values_list("pk", flat=True)]
    for run_id in run_ids:
        produce_edition.apply_async((run_id,), expires=TICK_EXPIRES_SECONDS)
    return len(run_ids)


def standing_still(after: timedelta = STANDING_STILL) -> list[PipelineRun]:
    """The productions under way that no tick has looked at for ``after``."""

    now = timezone.now()
    return list(
        under_way()
        .filter(updated_at__lt=now - after)
        .exclude(tick__expires_at__gt=now)
        .select_related("edition")
        .order_by("updated_at")
    )
