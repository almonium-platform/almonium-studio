"""Prepare lists of source editions. Preparing and reading them never dispatch production."""

from uuid import UUID

from django.db import IntegrityError, transaction
from django.db.models import Q

from almonium_studio.catalog.catalogue import WorkGroup
from almonium_studio.catalog.models import Edition, PipelineRun, PreparedBookQueue, Work
from almonium_studio.catalog.only_started import _begun_in
from almonium_studio.catalog.production import VERSION

Goal = PreparedBookQueue.Goal


def sources():
    return (
        Edition.objects.filter(
            work__visibility=Work.Visibility.PUBLIC, withdrawal_requested_at=None
        )
        .filter(Q(reader_supplements__isnull=True) | Q(working_copy=True))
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
            raise ValueError(f"No public working source edition matches {ref!r}.")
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
