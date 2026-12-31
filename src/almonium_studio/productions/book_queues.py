"""Prepare lists of source editions. Preparing and reading them never dispatch production.

One thing is started from a list, and only when asked: ``bring_in`` fetches the books of an
import list for the shelf alone, the original text with nothing made of it.
"""

import logging
import uuid
from datetime import UTC
from uuid import UUID

from django.db import IntegrityError, transaction
from django.utils import timezone

from almonium_studio.catalog.catalogue import WorkGroup
from almonium_studio.catalog.models import (
    Edition,
    PipelineRun,
    PreparedBookQueue,
    SourceDownload,
    Work,
)
from almonium_studio.productions.only_started import _begun_in
from almonium_studio.productions.production import VERSION

Goal = PreparedBookQueue.Goal


def sources():
    return (
        Edition.objects.filter(
            work__visibility=Work.Visibility.PUBLIC, withdrawal_requested_at=None
        )
        .exclude(edition_type=Edition.EditionType.ADAPTATION)
        .select_related("work")
        .order_by("work__author", "work__title", "slug")
    )


def picked(references):
    editions = sources()
    result = []
    for ref in references:
        try:
            edition_id = UUID(ref)
        except ValueError:
            edition = editions.filter(slug=ref).first()
        else:
            edition = editions.filter(pk=edition_id).first()
        if edition is None:
            raise ValueError(f"No public source edition matches {ref!r}.")
        if edition.pk not in result:
            result.append(edition.pk)
    return result


def unfinished_sources(goal):
    if goal == Goal.FINAL:
        originals = sources().filter(
            edition_type=Edition.EditionType.ORIGINAL, parallel_role=Edition.ParallelRole.CANONICAL
        )
        return [e.pk for e in originals if not WorkGroup(work=e.work).floor_final]

    # A later production can concern different languages or levels. Keep the last
    # real decision per target, even if a later run never attempted that target.
    targets = {}
    closed = {"ready", "not needed", "not reached"}
    for source_id, state in (
        PipelineRun.objects.filter(processor_version=VERSION, edition__in=sources())
        .order_by("created_at", "pk")
        .values_list("edition_id", "summary")
    ):
        for kind in ("levels", "languages"):
            if (kind == "levels" and goal == Goal.TRANSLATIONS) or (
                kind == "languages" and goal == Goal.ADAPTATIONS
            ):
                continue
            for target in state.get(kind, []):
                register = state.get("register") if kind == "languages" else None
                key = (source_id, kind, target, register)
                outcome = (state.get("outcomes", {}).get(target) or {}).get("outcome")
                if outcome in closed:
                    targets[key] = False
                elif _begun_in(state, target):
                    targets[key] = True
                elif goal != Goal.STARTED:
                    targets.setdefault(key, True)

    pending = {key[0] for key, unfinished in targets.items() if unfinished}
    # Editions can also be made outside a production, including jobs awaiting review.
    kinds = []
    if goal != Goal.TRANSLATIONS:
        kinds.append(Edition.EditionType.ADAPTATION)
    if goal != Goal.ADAPTATIONS:
        kinds.append(Edition.EditionType.MACHINE_TRANSLATION)
    pending.update(
        Edition.objects.filter(
            edition_type__in=kinds,
            work__visibility=Work.Visibility.PUBLIC,
            withdrawal_requested_at=None,
        )
        .exclude(status__in=(Edition.Status.READY, Edition.Status.PUBLISHED))
        .values_list("source_edition_id", flat=True)
    )
    return list(sources().filter(pk__in=pending).values_list("pk", flat=True))


def prepare(name, goal, references=None, *, books=()):
    name = name.strip()
    if not name or len(name) > 160:
        raise ValueError("Give the queue a name of 1 to 160 characters.")
    if goal not in Goal.values:
        raise ValueError("Choose a queue goal.")
    if goal == Goal.IMPORT and references:
        raise ValueError(
            "This goal takes books to bring in. Choose an existing-work goal for Studio editions."
        )
    if goal == Goal.IMPORT and not books:
        raise ValueError("Choose a catalogue work or enter an external reference to import.")
    if references is not None and not references and not books:
        raise ValueError("Pick at least one source edition.")
    ids = unfinished_sources(goal) if references is None else picked(references)
    try:
        with transaction.atomic():
            return PreparedBookQueue.objects.create(
                name=name,
                goal=goal,
                hand_picked=references is not None,
                edition_ids=list(map(str, ids)),
                book_references=list(books),
            )
    except IntegrityError as error:
        if PreparedBookQueue.objects.filter(name=name).exists():
            raise ValueError(f"A queue called {name!r} already exists.") from error
        raise


def members(queue):
    editions = {str(pk): e for pk, e in sources().in_bulk(queue.edition_ids).items()}
    return [(pk, editions.get(pk)) for pk in queue.edition_ids]


SHELF_PATH = "/internal/books/factory/shelf"

BRING_IN_AT_ONCE = 25

UNASKED_IN_A_ROW = 3

logger = logging.getLogger(__name__)


def bring_in(queue, limit=BRING_IN_AT_ONCE):
    """Fetch the next books of an import list for the shelf alone; what happened to each.

    For each catalogue work Almonium is asked for the original's best free text
    (``POST /internal/books/factory/shelf``): it checks the rights, refuses a work that is
    on the shelf or being prepared, and reserves the rest. The text is then fetched like any
    source ingest. A shelf import (``SourceDownload.shelf_only``) waits for its source
    check before publication. Published originals can receive automatic summaries, pitches
    and subjects. Importing a list does not order levels or translations.

    ``limit`` is how many downloads are started in one call, so a library is not asked for
    a thousand files at once; books already started or refused do not count toward it, and
    a second call goes on where the first stopped. A work the catalogue lists with no year
    is asked about first (``publication_year``): it is left for the next call while the
    models answer, and refused when they are not sure of one year. A reference by Wikidata
    or Gutenberg number is skipped: only a catalogue work can be reserved.
    """

    from almonium_studio.productions import publication_year
    from almonium_studio.publishing.publication import (
        PublicationError,
        PublicationRefused,
        _signed_post,
    )
    from almonium_studio.sources.intake import SourceIngestConflict, create_source_ingest
    from almonium_studio.sources.source_download import (
        DownloadRefused,
        check_download_url,
        check_page_url,
    )

    if queue.goal != Goal.IMPORT:
        raise ValueError("Only a list of books to bring in can be brought in.")
    if waits_for_its_day(queue):
        # asked now, Almonium would refuse a book that is not free yet, and a refusal stands
        raise ValueError(
            f"This list is brought in by itself on {queue.bring_in_from:%-d %B %Y}, not before."
        )
    outcomes = dict(queue.shelf_outcomes)
    started = unasked = 0
    for ref in queue.book_references:
        if started >= limit:
            break
        key = f"{ref['kind']}:{ref['id']}"
        if key in outcomes:
            continue
        if ref["kind"] != "catalogue":
            outcomes[key] = {"refused": "Only a catalogue work can be brought in this way."}
            continue
        try:
            # The catalogue lists the work with no year, and Almonium shelves none without one:
            # two models are asked for it, and the book waits for a later call while they answer.
            if "year" in ref and ref["year"] is None:
                year, why = publication_year.find(ref)
                if why == publication_year.WAITING:
                    continue
                if year is None:
                    outcomes[key] = {"refused": why}
                    continue
                _signed_post(
                    publication_year.PATH,
                    {"catalogWorkId": ref["id"], "publicationYear": year},
                    failure="The year could not be recorded",
                )
            reserved = _signed_post(
                SHELF_PATH, {"catalogWorkId": ref["id"]}, failure="The work could not be reserved"
            )
        except PublicationRefused as error:
            outcomes[key] = {"refused": error.reason or str(error)}
            continue
        except PublicationError as error:
            # Almonium could not be asked about this one: it is tried again on the next call,
            # and after a few in a row the call stops rather than time out on every book
            logger.warning("Bringing in %s: %s", ref.get("title") or key, error)
            unasked += 1
            if unasked >= UNASKED_IN_A_ROW:
                break
            continue
        unasked = 0
        try:
            texts = [reserved["source"], *reserved.get("fallbacks", [])]
            for text in texts:
                check_download_url(text["downloadUrl"], text["kind"])
                check_page_url(text["pageUrl"], text["kind"])
            edition, _ = create_source_ingest(
                external_id=uuid.UUID(reserved["preparationId"]),
                download_url=texts[0]["downloadUrl"],
                source_kind=texts[0]["kind"],
                source_page_url=texts[0]["pageUrl"],
                title=reserved["title"],
                author=reserved.get("author") or "",
                language=reserved["language"],
                publication_year=reserved.get("publicationYear"),
                shelf_only=True,
                fallbacks=[
                    {
                        "download_url": text["downloadUrl"],
                        "source_kind": text["kind"],
                        "source_page_url": text["pageUrl"],
                    }
                    for text in texts[1:]
                ],
            )
        except (DownloadRefused, SourceIngestConflict, KeyError, ValueError) as error:
            outcomes[key] = {"refused": str(error)}
            continue
        outcomes[key] = {"edition": str(edition.pk)}
        started += 1
    queue.shelf_outcomes = outcomes
    queue.save(update_fields=["shelf_outcomes", "updated_at"])
    return outcomes


@transaction.atomic
def defer_extras(queue_id, edition_ids, *, deferred=True):
    """Hold or release just these arrivals for the three automatic editorial queues."""

    queue = PreparedBookQueue.objects.select_for_update(no_key=True).get(
        pk=queue_id, goal=Goal.IMPORT
    )
    wanted = {str(pk) for pk in edition_ids}
    found = set()
    for outcome in queue.shelf_outcomes.values():
        if outcome.get("edition") in wanted:
            found.add(outcome["edition"])
            if deferred:
                outcome["defer_extras"] = True
            else:
                outcome.pop("defer_extras", None)
    if wanted != found:
        raise ValueError("Every edition must be an arrival of this import list.")
    queue.save(update_fields=["shelf_outcomes", "updated_at"])


def deferred_extras():
    """Originals held on their import lists. Existing work and published text stay in place."""

    outcomes = PreparedBookQueue.objects.filter(goal=Goal.IMPORT).values_list(
        "shelf_outcomes", flat=True
    )
    return {
        UUID(row["edition"])
        for batch in outcomes
        for row in batch.values()
        if row.get("edition") and row.get("defer_extras")
    }


def set_day(queue, written: str) -> None:
    """Give an import list the day it is brought in by itself; "never" takes the day away."""

    from datetime import date

    if queue.goal != Goal.IMPORT:
        raise ValueError("Only a list of books to bring in has a day.")
    if written.strip().lower() == "never":
        queue.bring_in_from = None
    else:
        try:
            queue.bring_in_from = date.fromisoformat(written.strip())
        except ValueError as error:
            raise ValueError("The day is written YYYY-MM-DD, or never.") from error
    queue.save(update_fields=["bring_in_from", "updated_at"])


def waits_for_its_day(queue) -> bool:
    """Whether the list has a day that has not come: nothing of it is fetched until then."""

    return bool(queue.bring_in_from and queue.bring_in_from > _today())


def _today():
    """The day by the clock Almonium reads a copyright term's year from: UTC."""

    return timezone.now().astimezone(UTC).date()


def bring_in_due() -> dict[str, dict]:
    """Bring in every import list whose day has come; what happened to each list's books.

    A work that becomes free on 1 January (its author died seventy years ago, or was
    rehabilitated then) is put on a list dated that day: nothing of it is fetched before, and
    from that day each pass of the factory's timer brings in what the list still holds, so
    the book is on the shelf within the quarter of an hour, with nobody pressing anything.
    A book Almonium refuses on its day is an error in the log: somebody was promised it.
    """

    told: dict[str, dict] = {}
    due = PreparedBookQueue.objects.filter(goal=Goal.IMPORT, bring_in_from__lte=_today())
    for queue in due.order_by("bring_in_from", "pk"):
        before = dict(queue.shelf_outcomes)
        if all(f"{ref['kind']}:{ref['id']}" in before for ref in queue.book_references):
            continue
        outcomes = bring_in(queue)
        new = {key: outcome for key, outcome in outcomes.items() if key not in before}
        for key, outcome in new.items():
            if "refused" in outcome:
                logger.error(
                    "The list %r was due on %s and %s was not brought in: %s",
                    queue.name,
                    queue.bring_in_from,
                    key,
                    outcome["refused"],
                )
        if new:
            told[queue.name] = new
    return told


def shelf_progress(queue):
    """Each book of an import list with what came of bringing it in, for the list's page."""

    outcomes = queue.shelf_outcomes
    editions = {
        str(e.pk): e
        for e in Edition.objects.filter(
            pk__in=[o["edition"] for o in outcomes.values() if "edition" in o]
        ).select_related("source_download")
    }
    rows = []
    for ref in queue.book_references:
        outcome = outcomes.get(f"{ref['kind']}:{ref['id']}")
        edition = editions.get(outcome.get("edition")) if outcome else None
        if outcome is None:
            state = ""
        elif "refused" in outcome:
            state = f"Not brought in: {outcome['refused']}"
        elif edition is None:
            state = "Removed since"
        elif edition.status == Edition.Status.PUBLISHED:
            state = "On the shelf"
        elif edition.status == Edition.Status.FAILED or (
            edition.source_download.status == SourceDownload.Status.FAILED
        ):
            state = f"Failed: {edition.source_download.error or 'see the edition'}"
        else:
            state = "Arriving"
        rows.append((ref, edition, state))
    return rows
