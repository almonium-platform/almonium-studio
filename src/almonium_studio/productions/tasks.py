"""The background job that moves a production one step."""

from __future__ import annotations

from celery import shared_task


@shared_task(name="almonium_studio.catalog.tasks.produce_edition", acks_late=True)
def produce_edition(run_id: str) -> None:
    """Move a production as far as it goes without waiting: one tick.

    Each call is short unless it mends a chapter: the long jobs a production starts run as
    their own tasks, and this one only looks at where they are. It does not ask to be called
    again. The clock sends the next tick (``productions/clock.py``), so a production does
    not depend on a message one worker holds.
    """

    from almonium_studio.productions.production import advance

    advance(run_id)
