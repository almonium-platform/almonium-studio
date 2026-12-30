"""Background jobs that resolve a book's words against the dictionary and build its examples."""

from __future__ import annotations

import logging

from celery import shared_task
from django.utils import timezone

from almonium_studio.catalog.models import Edition, PipelineRun
from almonium_studio.jobs import retry, waiting

logger = logging.getLogger(__name__)


@shared_task(
    name="almonium_studio.catalog.tasks.resolve_passage",
    bind=True,
    acks_late=True,
    max_retries=None,
)
def resolve_passage(self, key):

    from almonium_studio.dictionary.passage_resolution import advance

    delay = advance(key)
    if delay is not None:
        waiting.run_again(self, [key], seconds=delay)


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

    from almonium_studio.dictionary.book_senses import advance

    try:
        delay = advance(run_id)
    except Exception as exc:
        if retry.cause(exc):
            raise
        PipelineRun.objects.filter(pk=run_id, status__in=["queued", "running"]).update(
            status=PipelineRun.Status.FAILED, error=str(exc)[:2000], finished_at=timezone.now()
        )
        raise
    if delay is not None:
        waiting.run_again(self, [run_id], seconds=delay)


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


@shared_task(name="almonium_studio.catalog.tasks.advance_classifications", ignore_result=True)
def advance_classifications():
    """Only exchange work and cached decisions here. Sol runs on the question workers."""
    from almonium_studio.dictionary.classification import advance

    advance()
