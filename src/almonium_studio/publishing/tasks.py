"""Background jobs that publish, withdraw and carry editions between environments."""

from __future__ import annotations

import logging

from celery import shared_task
from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from almonium_studio import __version__
from almonium_studio.catalog.models import Edition, PipelineRun
from almonium_studio.dictionary.tasks import queue_book_examples
from almonium_studio.extras.tasks import queue_cover_choice
from almonium_studio.jobs.delivery import current
from almonium_studio.levels.samples import take_place
from almonium_studio.publishing.gate import (
    publication_blocker,
    publication_description_hash,
    publication_input_hash,
    publishes_as_arrived,
    unpublish_blocker,
)
from almonium_studio.publishing.promotion import (
    PromotionError,
    bundle_hash,
    compatibility_problem,
    export_bundle,
    promotion_chain,
    promotion_target,
)
from almonium_studio.publishing.promotion_client import PromotionClient
from almonium_studio.publishing.publication import (
    PublicationRefused,
    publish_to_almonium,
    withdraw_from_almonium,
)
from almonium_studio.sources.import_events import send_private_import_event
from almonium_studio.spellings.spelling import measure as measure_spelling
from almonium_studio.storage.purge import purge_edition, removal_blocker

logger = logging.getLogger(__name__)


def _pin(edition, expected, digest=None):
    """A late retry must never undo an editor's later publication or withdrawal."""
    stamp = [str(edition.published_at), edition.keep_unpublished, edition.source_sha256, digest]
    if expected is not None and expected != stamp:
        raise ValueError("The edition changed since this action was requested.")
    if (
        expected is None
        and (job := current.get())
        and job.task in {publish_edition.name, unpublish_edition.name, withdraw_edition.name}
    ):
        job.checkpoint(expected=stamp)


@shared_task(name="almonium_studio.catalog.tasks.publish_edition", acks_late=True)
def publish_edition(edition_id: str, *, expected=None) -> None:
    edition = Edition.objects.select_related("work", "source_edition").get(id=edition_id)
    blocked = publication_blocker(edition)
    if blocked:
        raise ValueError(blocked)
    if sample := take_place(edition):
        logger.info("%s takes the address of its sample %s", edition.slug, sample.id)
    as_arrived = publishes_as_arrived(edition)
    # an edition that arrived in a bundle was never through the lexical step here
    try:
        measure_spelling(edition)
    except Exception:
        logger.exception("Could not measure the spelling of edition %s", edition.id)
    input_hash = publication_input_hash(edition)
    run, _ = PipelineRun.objects.get_or_create(
        idempotency_key=f"{edition.id}:{input_hash}:publish:almonium-v2",
        defaults={
            "edition": edition,
            "stage": PipelineRun.Stage.PUBLISH,
            "processor_version": __version__,
            "input_hash": input_hash,
        },
    )
    # sent already, and still on the shelf. A book taken down since (read again from its
    # source, or unpublished by a person) is sent again though nothing Almonium is told
    # about it changed: it would stay down otherwise.
    if run.status == PipelineRun.Status.SUCCEEDED and edition.status == Edition.Status.PUBLISHED:
        return
    _pin(edition, expected, input_hash)
    if (job := current.get()) and job.task in {publish_edition.name, promote_edition.name}:
        job.watching(run.pk)
    run.status = PipelineRun.Status.RUNNING
    run.started_at = timezone.now()
    run.error = ""
    run.save(update_fields=["status", "started_at", "error", "updated_at"])
    try:
        book_id = publish_to_almonium(edition)
        with transaction.atomic():
            edition.published_book_id = book_id
            edition.status = Edition.Status.PUBLISHED
            edition.published_at = timezone.now()
            edition.keep_unpublished = False
            edition.hold_reason = edition.hold_note = None
            edition.save(
                update_fields=[
                    "published_book_id",
                    "status",
                    "published_at",
                    "keep_unpublished",
                    "hold_reason",
                    "hold_note",
                    "updated_at",
                ]
            )
            run.status = PipelineRun.Status.SUCCEEDED
            run.progress = 100
            run.finished_at = timezone.now()
            # sent with a stand-in level: once the level is judged this publication is redone by
            # itself (release_state.publish_ready_automatically)
            run.summary = {
                "almonium_book_id": book_id,
                "as_arrived": as_arrived,
                "description_hash": publication_description_hash(edition),
            }
            run.save(update_fields=["status", "progress", "finished_at", "summary", "updated_at"])
    except Exception as error:
        run.status = PipelineRun.Status.FAILED
        run.finished_at = timezone.now()
        run.error = str(error)[:10000]
        # a refusal is Almonium's verdict on the work, not a transport failure, and the
        # editor reads its reason as Almonium wrote it
        run.summary = {"refused": error.reason} if isinstance(error, PublicationRefused) else {}
        run.save(update_fields=["status", "finished_at", "error", "summary", "updated_at"])
        raise
    queue_cover_choice(edition)
    queue_book_examples(edition)


@shared_task(name="almonium_studio.catalog.tasks.promote_edition")
def promote_edition(run_id: str, *, publish: bool = False) -> None:
    """Carry an edition to another environment and record what happened.

    The run was created by the view so the page shows it as queued at once;
    the bundle is built here, off the request, and the target is asked what
    it runs before anything is sent, so a stale deployment refuses cleanly
    instead of half-reading a newer bundle.
    """

    run = PipelineRun.objects.select_related("edition__work", "edition__source_edition").get(
        id=run_id
    )
    if run.status == PipelineRun.Status.SUCCEEDED:
        return
    edition = run.edition
    if (job := current.get()) and job.task in {publish_edition.name, promote_edition.name}:
        job.watching(run.pk)
    run.status = PipelineRun.Status.RUNNING
    run.started_at = timezone.now()
    run.error = ""
    run.save(update_fields=["status", "started_at", "error", "updated_at"])
    try:
        target = promotion_target(run.summary.get("target"))
        if target is None:
            raise PromotionError(
                f"No promotion target named {run.summary.get('target')!r} is configured here."
            )
        bundle = export_bundle(edition)
        digest = bundle_hash(bundle)
        run.input_hash = digest
        run.save(update_fields=["input_hash", "updated_at"])
        client = PromotionClient(target)
        remote = client.capabilities([item.slug for item in promotion_chain(edition)])
        problem = compatibility_problem(remote)
        if problem:
            raise PromotionError(problem)
        result = client.push(bundle, file_name=f"{edition.slug}.zip", publish=publish)
        run.summary = {
            **run.summary,
            "bundle_hash": digest,
            "bundle_bytes": len(bundle),
            "target_version": remote.get("processor_version"),
            "result": result,
        }
        run.status = PipelineRun.Status.SUCCEEDED
        run.progress = 100
        run.finished_at = timezone.now()
        run.save(update_fields=["status", "progress", "finished_at", "summary", "updated_at"])
    except Exception as error:
        run.status = PipelineRun.Status.FAILED
        run.finished_at = timezone.now()
        run.error = str(error)[:10000]
        run.save(update_fields=["status", "finished_at", "error", "updated_at"])
        raise


@shared_task(name="almonium_studio.catalog.tasks.sync_peers_now")
def sync_peers_now() -> list[str]:
    """One sync pass over every peer, as the dashboard's button asks (publishing/sync.py)."""

    from almonium_studio.publishing.sync import sync_all

    return [f"{run.peer}: {run.status}" for run in sync_all()]


@shared_task(name="almonium_studio.catalog.tasks.publish_ready_editions")
def publish_ready_editions() -> dict:
    """Queue publication for every ready/stale public edition in the background."""

    from almonium_studio.publishing.release_state import (
        editions_to_publish,
        queue_bulk_publications,
    )

    queued = queue_bulk_publications(editions_to_publish())
    return {"queued": [edition.slug for edition in queued]}


@shared_task(name="almonium_studio.catalog.tasks.pull_from_target")
def pull_from_target(target_name: str, slugs: list[str]) -> dict:
    """Pull edition bundles from a promotion target and import them here in the background."""

    from almonium_studio.publishing.promotion import (
        import_bundle,
        source_compatibility_problem,
    )

    target = promotion_target(target_name)
    if target is None:
        raise PromotionError(f"No promotion target named {target_name!r} is configured here.")
    client = PromotionClient(target)
    listing = client.exports()
    problem = source_compatibility_problem(listing)
    if problem:
        raise PromotionError(problem)
    imported: list[str] = []
    skipped: list[str] = []
    for slug in dict.fromkeys(slugs):
        bundle = client.pull(slug)
        result = import_bundle(bundle, origin=listing.get("origin"))
        imported.extend(result["imported"])
        skipped.extend(result["skipped"])
    return {"target": target_name, "imported": imported, "skipped": skipped}


@shared_task(
    name="almonium_studio.catalog.tasks.withdraw_edition",
    acks_late=True,
)
def withdraw_edition(
    edition_id: str, *, reason: str, notes: str = "", actor_id: int | None = None, expected=None
) -> None:
    """Take a published edition off Almonium, then purge what it left here.

    The product API goes first. It stops serving the book while keeping every
    reader's progress and favourites, so a withdrawal is reversible for the
    reader even though the text here is not. Only once it confirms does the
    content go, because the API reads our blocks live: purging first would
    leave a live catalogue entry whose text endpoint fails.
    """

    edition = Edition.objects.select_related("work").get(id=edition_id)
    blocked = removal_blocker(edition)
    if blocked:
        raise ValueError(blocked)
    _pin(edition, expected)
    withdraw_from_almonium(edition)
    actor = None
    if actor_id is not None:
        actor = get_user_model().objects.filter(pk=actor_id).first()
    purge_edition(edition, reason=reason, notes=notes, actor=actor, withdrawn=True)
    logger.info("Withdrew and purged edition %s (%s)", edition_id, reason)


@shared_task(
    name="almonium_studio.catalog.tasks.unpublish_edition",
    acks_late=True,
)
def unpublish_edition(edition_id: str, *, expected=None) -> None:
    """Take a published edition off Almonium and keep it here, ready to publish again.

    The product API stops serving the book and keeps every reader's progress,
    as for a removal; unlike a removal, the text, its review and its history
    stay, so a replacement edition can take its place without losing this one.
    """

    edition = Edition.objects.select_related("work").get(id=edition_id)
    if blocked := unpublish_blocker(edition):
        raise ValueError(blocked)
    _pin(edition, expected)
    withdraw_from_almonium(edition)
    # a person took it down: the automatic publication of ready editions leaves it alone
    Edition.objects.filter(id=edition.id).update(
        status=Edition.Status.READY, keep_unpublished=True, updated_at=timezone.now()
    )
    logger.info("Unpublished edition %s; it stays here as ready", edition_id)


@shared_task(
    name="almonium_studio.catalog.tasks.report_private_import_available",
    acks_late=True,
)
def report_private_import_available(edition_id: str) -> None:
    edition = Edition.objects.select_related("work").get(id=edition_id)
    if edition.work.visibility != edition.work.Visibility.PRIVATE:
        raise ValueError("Only private imports have owner availability callbacks.")
    if edition.status != Edition.Status.READY or not edition.blocks.exists():
        raise ValueError("Only private imports with available content can be released.")
    send_private_import_event(edition, progress=100)
