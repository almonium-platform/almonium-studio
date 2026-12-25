"""The background job that moves a production one step."""

from __future__ import annotations

from celery import shared_task


@shared_task(name="almonium_studio.catalog.tasks.produce_edition", acks_late=True)
def produce_edition(run_id: str) -> None:
    """Move a production one step and ask to be called again until it is finished.

    Each call is short unless it mends a chapter: the long jobs a production starts run as
    their own tasks, and this one only looks at where they are.
    """

    from almonium_studio.productions.production import TICK_SECONDS, advance

    if not advance(run_id):
        produce_edition.apply_async((run_id,), countdown=TICK_SECONDS)
