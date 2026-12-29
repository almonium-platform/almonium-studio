"""Background jobs for what a reader gets beside the text: the guide, the cast, notes, the cover."""

from __future__ import annotations

import logging

from celery import shared_task

from almonium_studio.catalog.models import Edition

logger = logging.getLogger(__name__)


# Each of the four is started again if its worker stops under it (jobs/watch.py).


@shared_task(name="almonium_studio.catalog.tasks.generate_book_summary", bind=True, acks_late=True)
def generate_book_summary(self, run_id):
    from almonium_studio.extras.book_summaries import generate
    from almonium_studio.jobs.watch import watched

    with watched(self, [run_id], run_id) as ours:
        if ours:
            generate(run_id)


@shared_task(name="almonium_studio.catalog.tasks.write_book_pitch", bind=True, acks_late=True)
def write_book_pitch(self, run_id):
    from almonium_studio.extras.book_pitches import generate
    from almonium_studio.jobs.watch import watched

    with watched(self, [run_id], run_id) as ours:
        if ours:
            generate(run_id)


@shared_task(name="almonium_studio.catalog.tasks.describe_book_subjects", bind=True, acks_late=True)
def describe_book_subjects(self, run_id):
    from almonium_studio.extras.book_subjects import generate
    from almonium_studio.jobs.watch import watched

    with watched(self, [run_id], run_id) as ours:
        if ours:
            generate(run_id)


@shared_task(
    name="almonium_studio.catalog.tasks.generate_character_cast", bind=True, acks_late=True
)
def generate_character_cast(self, run_id):
    from almonium_studio.extras.character_cast import run_cast
    from almonium_studio.jobs.watch import watched

    with watched(self, [run_id], run_id) as ours:
        if ours:
            run_cast(run_id)


@shared_task(
    name="almonium_studio.catalog.tasks.generate_chapter_glosses", bind=True, acks_late=True
)
def generate_chapter_glosses(self, run_id):
    from almonium_studio.extras.glosses import run_chapter
    from almonium_studio.jobs.watch import watched

    with watched(self, [run_id], run_id) as ours:
        return run_chapter(run_id) if ours else None


@shared_task(name="almonium_studio.catalog.tasks.queue_approved_gloss", acks_late=True)
def queue_approved_gloss(note_id: str) -> None:
    from almonium_studio.translations.reader_translation import queue_for_approval

    queue_for_approval(note_id)


@shared_task(name="almonium_studio.catalog.tasks.queue_published_cast", acks_late=True)
def queue_published_cast(source_id: str, cast_hash: str) -> None:
    from almonium_studio.translations.reader_translation import queue_for_cast

    queue_for_cast(source_id, cast_hash)


def queue_cover_choice(edition: Edition) -> None:
    """A published public work gets its cover looked for, where the judge's plan is signed in.

    A reader's own upload has no place on the shelf and no Commons page; its cover comes from
    the file itself. Queuing must never fail the publication it follows.
    """

    from almonium_studio.extras import covers

    if edition.work.owner_id is not None:
        return
    try:
        if covers.judge_here():
            choose_work_cover.delay(edition.work.slug)
    except Exception:  # noqa: BLE001 - the book is published either way
        logger.exception("Could not queue the cover choice for %s", edition.work.slug)


@shared_task(
    name="almonium_studio.catalog.tasks.choose_work_cover",
    bind=True,
    acks_late=True,
    max_retries=24,
)
def choose_work_cover(self, work_slug: str, *, decision=None) -> None:
    """Choose a work's cover if Almonium has none decided for it yet.

    A work already decided is left alone: its other editions' publications must not look
    again. A held call waits for the plan to reopen.
    An Almonium with no room to search Wikimedia is asked again later, each time a little
    later, and not all the waiting works in the same second.
    """

    from almonium_studio.extras import covers
    from almonium_studio.jobs import waiting

    try:
        if work_slug not in covers.pending():
            return
        if decision is not None:
            if decision["workSlug"] != work_slug:
                raise ValueError("Cover belongs to another work")
            said = covers.publish(decision)
        else:
            said = covers.choose_cover(work_slug)
    except covers.Held as held:
        from django.conf import settings

        from almonium_studio.ai import gateway

        waiting.hold(
            self, [work_slug], plan=gateway.route(settings.COVER_JUDGE).provider, seconds=1800
        )
        logger.info("Cover choice for %s held: %s", work_slug, held)
        return
    except covers.Busy as busy:
        from almonium_studio.jobs.delivery import current

        if current.get():
            raise
        waiting.pause(self, [work_slug], seconds=busy.retry_after, reason="busy")
        return
    logger.info("Cover for %s: %s %s", work_slug, said["status"], said["reason"][:200])


def queue_cover_maintenance():
    """Run on the clock. Network and archive work belong on ordinary workers."""
    from django.utils import timezone

    from almonium_studio.catalog.models import MuseumIndex
    from almonium_studio.extras import covers, museums
    from almonium_studio.jobs import waiting

    if not covers.judge_here():
        return
    fresh = MuseumIndex.objects.filter(updated_at__gte=timezone.now() - museums.WEEK).values_list(
        "source", flat=True
    )
    for source in sorted(set(museums.DUMPS).difference(fresh)):
        waiting.once(refresh_museum.name, [source], seconds=0)
    waiting.once(find_missing_covers.name, [], seconds=0)


@shared_task(name="almonium_studio.catalog.tasks.refresh_museum", acks_late=True)
def refresh_museum(source):
    from almonium_studio.extras import museums

    count = museums.refresh(source)
    logger.info("Indexed %s public domain works from %s", count, source)


@shared_task(name="almonium_studio.catalog.tasks.find_missing_covers", acks_late=True)
def find_missing_covers():
    from django.utils import timezone

    from almonium_studio.catalog.models import CoverSearch
    from almonium_studio.extras import covers, museums
    from almonium_studio.jobs import waiting

    CoverSearch.objects.filter(updated_at__lt=timezone.now() - museums.WEEK).delete()
    if covers.judge_here():
        for position, slug in enumerate(covers.pending()):
            waiting.once(choose_work_cover.name, [slug], seconds=position * 30)


@shared_task(name="almonium_studio.catalog.tasks.introduce_author", acks_late=True)
def introduce_author(*, introduction=None):
    from almonium_studio.extras import author_profiles

    if introduction is None:
        author_profiles.introduce()
    else:
        author_profiles.publish(introduction)
