"""Background jobs that resolve a book's words against the dictionary and build its examples."""

from __future__ import annotations

import logging

from celery import shared_task
from django.utils import timezone

from almonium_studio.catalog.models import Edition, PipelineRun

logger = logging.getLogger(__name__)


@shared_task(
    name="almonium_studio.catalog.tasks.resolve_passage",
    bind=True,
    acks_late=True,
    max_retries=None,
)
def resolve_passage(self, key):
    from django.db import OperationalError

    from almonium_studio.dictionary.passage_resolution import advance
    from almonium_studio.dictionary.sense_candidates import DictionaryAway

    try:
        delay = advance(key)
    except (OperationalError, DictionaryAway) as error:
        # the database or the dictionary is away for a moment; the passage is asked again
        raise self.retry(exc=error, countdown=10) from error
    if delay is not None:
        raise self.retry(countdown=delay)


@shared_task(name="almonium_studio.catalog.tasks.recheck_book_gaps", acks_late=True)
def recheck_book_gaps():
    from almonium_studio.dictionary.book_gap_rechecks import run

    run()


@shared_task(
    name="almonium_studio.catalog.tasks.resolve_book_chapter",
    bind=True,
    acks_late=True,
    max_retries=None,
)
def resolve_book_chapter(self, run_id):
    from django.db import OperationalError

    from almonium_studio.dictionary.book_senses import advance
    from almonium_studio.dictionary.sense_candidates import DictionaryAway

    try:
        delay = advance(run_id)
    except (OperationalError, DictionaryAway) as exc:
        # the database or the dictionary is away for a moment; the chapter is not failed for it
        raise self.retry(exc=exc, countdown=60) from exc
    except Exception as exc:
        PipelineRun.objects.filter(pk=run_id, status__in=["queued", "running"]).update(
            status=PipelineRun.Status.FAILED, error=str(exc)[:2000], finished_at=timezone.now()
        )
        raise
    if delay is not None:
        raise self.retry(countdown=delay)


@shared_task(name="almonium_studio.catalog.tasks.build_book_examples", acks_late=True)
def build_book_examples(edition_id: str) -> int:
    """Choose the edition's candidate example sentences: free rules, no model call."""

    from almonium_studio.dictionary import book_examples

    edition = Edition.objects.select_related("work").get(id=edition_id)
    return book_examples.build(edition)


def queue_book_examples(edition: Edition) -> None:
    """A published book's sentences become candidates for the dictionary's examples.

    Which meaning each one shows is asked later, by ``manage.py book_examples --tag``
    (``docs/BOOK_EXAMPLES.md``). Queuing must never fail the publication it follows.
    """

    try:
        build_book_examples.delay(str(edition.id))
    except Exception:  # noqa: BLE001 - the book is published either way
        logger.exception("Could not queue the example sentences of %s", edition.slug)
