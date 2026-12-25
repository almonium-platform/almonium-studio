"""Keeping the published library in step between environments (docs/SYNC.md).

Every environment's library is precious: the laptop is where books are made and it can die,
production is where readers open books as they arrive. There is no single source of truth, so
each environment compares its published, public editions with each peer's and takes over what
the other did since they last agreed:

- an edition only the peer has, or only the peer changed, is pulled;
- an edition only this side has, or only this side changed, is pushed where this side may push
  (``SYNC_PUSH``: the laptop, which nobody can reach) and otherwise waits for the peer to pull it;
- an edition both sides changed is a conflict, flagged and left for a person;
- an edition the peer removed is removed here once the removal is ``SYNC_REMOVAL_HOLD_HOURS``
  old, counted from the first removal, unless a person kept the copies (``spread`` false).

"Changed" is measured against ``SyncPeerEdition.base``, the fingerprint both held when they last
agreed. The fingerprint is the edition's content without what each environment keeps for
itself (its publication status, its last save, who reviewed by username), so a copy that landed
unchanged fingerprints the same as its origin. Only published editions of public works travel:
a reader's own import never does, and an edition a peer keeps unpublished is left alone.

The pass moves no money: a bundle is data, and landing it runs no model. Publishing an arrival
asks Almonium for its cover where the plan is signed in, once per work (``covers.pending``).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from almonium_studio.catalog.models import (
    Edition,
    EditionChange,
    EditionFingerprint,
    EditionTombstone,
    PipelineRun,
    SyncPeerEdition,
    SyncRun,
    Work,
)
from almonium_studio.publishing import reader_copy
from almonium_studio.publishing.promotion import (
    WORK_FIELDS,
    PieceConflict,
    PromotionError,
    _edition_section,
    _fingerprint,
    _row,
    compatibility_problem,
    edition_content_fingerprint,
    export_bundle_with_manifest,
    import_bundle,
    origin_label,
    promotion_chain,
    promotion_target,
    queue_publications,
    serialize_bundle,
    source_compatibility_problem,
    work_fingerprint,
)

logger = logging.getLogger(__name__)

# a pass still marked running after this long died with its worker
STALE_RUN = timedelta(hours=1)
TRANSFER_RETRY_DELAY = timedelta(minutes=30)

PULL, PUSH, WAIT, SYNCED, CONFLICT = "pull", "push", "wait", "synced", "conflict"
REMOVE_HERE, PUSH_REMOVAL, HOLD_REMOVAL = "remove_here", "push_removal", "hold_removal"
UNPUBLISHED_THERE, NOT_READY = "unpublished_there", "not_ready"


# --------------------------------------------------------------------------
# Fingerprints.


def compute_fingerprint(edition: Edition) -> str:
    return edition_content_fingerprint(_edition_section(edition, reader=True))


def _settle_notes() -> None:
    """One change note per edition is all a pass needs, and a deleted edition needs none."""

    from django.db.models import Max

    latest = EditionChange.objects.values("edition_id").annotate(last=Max("id")).values("last")
    EditionChange.objects.exclude(id__in=latest).delete()
    EditionChange.objects.exclude(edition_id__in=Edition.objects.values("id")).delete()


def fingerprints(editions: list[Edition], *, budget_seconds: float = 0) -> dict[Any, dict]:
    """Each edition's fingerprint and when its content last changed, or None while not known.

    A stored fingerprint stands until the database notes a change to the edition
    (``EditionChange``); those editions are computed again while ``budget_seconds`` lasts, and
    the rest are None until a later pass. The notes are read before the content, and only the
    notes read are deleted, so a change landing during the computation stays noted.
    """

    import time

    started = time.monotonic()
    ids = [edition.id for edition in editions]
    if budget_seconds > 0:
        _settle_notes()
    noted: dict[Any, list[int]] = {}
    for note_id, edition_id in EditionChange.objects.filter(edition_id__in=ids).values_list(
        "id", "edition_id"
    ):
        noted.setdefault(edition_id, []).append(note_id)
    stored = {row.edition_id: row for row in EditionFingerprint.objects.filter(edition_id__in=ids)}
    known: dict[Any, dict] = {}
    for edition in sorted(editions, key=lambda item: item.word_count or 0):
        row = stored.get(edition.id)
        if row is None or not row.reader_fingerprint or edition.id in noted:
            if time.monotonic() - started >= budget_seconds:
                known[edition.id] = None
                continue
            edition.refresh_from_db()  # the instance may predate the note
            fingerprint = compute_fingerprint(edition)
            now = timezone.now()
            changed_at = (
                row.reader_changed_at
                if row and row.reader_fingerprint == fingerprint and row.reader_changed_at
                else now
            )
            defaults = {"reader_fingerprint": fingerprint, "reader_changed_at": changed_at}
            if row is None:
                defaults.update(marker=now, changed_at=now)
            row, _ = EditionFingerprint.objects.update_or_create(edition=edition, defaults=defaults)
            EditionChange.objects.filter(id__in=noted.get(edition.id, [])).delete()
        known[edition.id] = {
            "fingerprint": row.reader_fingerprint,
            "changed_at": row.reader_changed_at,
        }
    return known


def library() -> list[Edition]:
    """What syncs from here: the published editions of public works, sources included."""

    return list(
        Edition.objects.filter(
            status=Edition.Status.PUBLISHED, work__visibility=Work.Visibility.PUBLIC
        ).select_related("work", "source_edition")
    )


def listing_extras(editions: list[Edition], *, reader: bool = True) -> dict[str, Any]:
    """What a peer needs beside the export listing: fingerprints known now, and removals."""

    known = fingerprints(editions) if reader else {}
    return {
        "reader_sync": reader,
        "work_fingerprints": _work_fingerprints(editions, reader=reader),
        "preserve_sources": True,
        "fingerprints": {
            str(edition_id): (
                {
                    "fingerprint": value["fingerprint"],
                    "changed_at": value["changed_at"].isoformat(),
                }
                if value
                else None
            )
            for edition_id, value in known.items()
        },
        "removed": [
            {
                "edition_id": str(tombstone.edition_id),
                "slug": tombstone.edition_slug,
                "title": tombstone.title,
                "reason": tombstone.reason,
                "notes": tombstone.notes,
                "removed_at": tombstone.removed_at.isoformat(),
                "removed_on": tombstone.removed_on or origin_label(),
            }
            for tombstone in EditionTombstone.objects.filter(spread=True)
        ],
    }


def _work_fingerprints(editions: list[Edition], *, reader: bool = True) -> dict[str, dict]:
    works = {edition.work_id: edition.work for edition in editions}
    known = {}
    for work_id, work in works.items():
        row = _row(work, WORK_FIELDS, None)
        known[work_id] = {
            "fingerprint": work_fingerprint(reader_copy.work_row(row) if reader else row),
            "changed_at": work.updated_at.isoformat(),
        }
    return {str(edition.id): known[edition.work_id] for edition in editions}


def _combined_fingerprint(edition: str, work: str | None) -> str:
    return _fingerprint([edition, work]) if work else edition


def _with_work(edition: Side, work: dict | None) -> Side:
    if not edition.fingerprint or not work:
        return edition
    updated = _side(work).changed_at
    return Side(
        _combined_fingerprint(edition.fingerprint, work["fingerprint"]),
        max(edition.changed_at, updated) if edition.changed_at and updated else updated,
    )


# --------------------------------------------------------------------------
# Deciding.


@dataclass
class Side:
    fingerprint: str | None
    changed_at: datetime | None


def decide(
    *,
    ours: Side | None,
    theirs: Side | None,
    base: str,
    removed_here: EditionTombstone | None,
    removed_there: dict | None,
    unpublished_there: bool,
    can_push: bool,
    now: datetime,
    hold: timedelta,
    source: bool = False,
) -> str:
    """What to do with one edition between here and one peer. Pure, so it can be read.

    On the side that is the source (``SYNC_SOURCE``: the laptop, where every book is made) a
    peer's copy never replaces or removes an edition this side has, and where the two differ
    this side's goes (owner, 5 December 2026): books are made only here, and what a peer adds
    to a copy by itself is results it computed again, which the source's own replace. A
    removal there still waits. A book only the peer has is still pulled, so a lost laptop can
    be filled again from production.
    """

    action = _decide(
        ours=ours,
        theirs=theirs,
        base=base,
        removed_here=removed_here,
        removed_there=removed_there,
        unpublished_there=unpublished_there,
        can_push=can_push,
        now=now,
        hold=hold,
    )
    if source and ours is not None:
        if action in (PULL, CONFLICT) and theirs is not None:
            # 5 December 2026: 28 books production held an older copy of waited for ever,
            # because a first meeting made production's copy look newer
            return PUSH if can_push else WAIT
        if action in (PULL, REMOVE_HERE, HOLD_REMOVAL):
            # 2 December 2026: a stale change marker and peers that fingerprint the same
            # content differently made the laptop pull older copies over 52 of its own books
            return WAIT
    return action


def _decide(
    *,
    ours: Side | None,
    theirs: Side | None,
    base: str,
    removed_here: EditionTombstone | None,
    removed_there: dict | None,
    unpublished_there: bool,
    can_push: bool,
    now: datetime,
    hold: timedelta,
) -> str:
    if removed_there is not None and ours is not None:
        removed_at = parse_datetime(removed_there["removed_at"])
        return REMOVE_HERE if removed_at + hold <= now else HOLD_REMOVAL
    if ours is None and removed_here is not None:
        if not removed_here.spread:
            return PULL if theirs is not None else SYNCED  # kept: the copies come back
        if theirs is None:
            return SYNCED
        if removed_here.removed_at + hold > now:
            return HOLD_REMOVAL
        return PUSH_REMOVAL if can_push else WAIT
    if ours is None:
        return PULL if theirs is not None else SYNCED
    if unpublished_there:
        return UNPUBLISHED_THERE
    if theirs is None:
        return PUSH if can_push else WAIT
    if ours.fingerprint is None or theirs.fingerprint is None:
        return NOT_READY
    if ours.fingerprint == theirs.fingerprint:
        return SYNCED
    if base:
        if ours.fingerprint == base:
            return PULL
        if theirs.fingerprint == base:
            return PUSH if can_push else WAIT
        return CONFLICT
    # a first meeting: the newer content goes, a tie is for a person
    if theirs.changed_at and ours.changed_at:
        if theirs.changed_at > ours.changed_at:
            return PULL
        if ours.changed_at > theirs.changed_at:
            return PUSH if can_push else WAIT
    return CONFLICT


# --------------------------------------------------------------------------
# A pass.


@dataclass
class Pass:
    peer: str
    run: SyncRun
    dry_run: bool = False
    done: dict[str, list[str]] = field(default_factory=dict)
    transfers: int = 0
    settled_sources: set[str] = field(default_factory=set)

    def note(self, what: str, slug: str) -> None:
        self.done.setdefault(what, []).append(slug)


def peers() -> list[str]:
    return list(settings.SYNC_PEERS)


def sync_all(*, budget_seconds: float = 240, dry_run: bool = False) -> list[SyncRun]:
    """One pass over every peer, after publishing what is ready here (unless switched off)
    and bringing this side's fingerprints up to date."""

    if not dry_run:
        from almonium_studio.publishing.release_state import (
            publish_ready_automatically,
            resplit_unsplit,
        )

        published = publish_ready_automatically()
        if published:
            logger.info("Published %s ready edition(s) here", len(published))
        if resplit := resplit_unsplit():
            logger.info("Queued the lost re-split of %s", ", ".join(resplit))
    fingerprints(library(), budget_seconds=budget_seconds)
    return [sync_with(peer, dry_run=dry_run) for peer in peers()]


def sync_with(peer: str, *, dry_run: bool = False) -> SyncRun:
    from almonium_studio.publishing.promotion_client import PromotionClient

    running = SyncRun.objects.filter(
        peer=peer,
        status=SyncRun.Status.RUNNING,
        started_at__gt=timezone.now() - STALE_RUN,
    )
    if running.exists():
        return running.first()
    run = SyncRun.objects.create(peer=peer, summary={"dry_run": dry_run})
    current = Pass(peer=peer, run=run, dry_run=dry_run)
    try:
        target = promotion_target(peer)
        if target is None:
            return _finish(current, SyncRun.Status.BLOCKED, f"No promotion target named {peer}.")
        client = PromotionClient(target)
        listing = client.exports(reader=True)
        if problem := source_compatibility_problem(listing):
            return _finish(current, SyncRun.Status.BLOCKED, problem)
        if not listing.get("reader_sync"):
            return _finish(
                current, SyncRun.Status.BLOCKED, f"{peer} has not enabled reader sync yet."
            )
        _compare_and_act(current, client, listing)
        _push_cover_decisions(current, client)
        return _finish(current, SyncRun.Status.DONE, "")
    except PromotionError as error:
        return _finish(current, SyncRun.Status.FAILED, str(error))
    except Exception as error:  # a pass must always end, or the next one waits an hour
        logger.exception("Sync with %s failed", peer)
        return _finish(current, SyncRun.Status.FAILED, str(error)[:2000])


def _push_cover_decisions(current: Pass, client) -> None:
    """Hand the peer every cover decision it has not taken yet: what ``send_cover_decisions``
    could not deliver when the decision was made. It holds no book up."""

    if not settings.SYNC_PUSH or current.dry_run:
        return
    sent, failed = _hand_cover_decisions(current.peer, client)
    for slug in sent:
        current.note("covers_sent", slug)
    for slug in failed:
        current.note("covers_failed", slug)


def _hand_cover_decisions(peer: str, client) -> tuple[list[str], list[str]]:
    from almonium_studio.catalog.models import CoverDecision

    sent: list[str] = []
    failed: list[str] = []
    for kept in CoverDecision.objects.all():
        stamp = kept.decided_at.isoformat()
        if kept.sent_to.get(peer) == stamp:
            continue
        try:
            client.cover_decision({"decision": kept.decision, "decided_at": stamp})
        except PromotionError as error:
            logger.warning("Cover decision for %s not taken by %s: %s", kept.work_slug, peer, error)
            failed.append(kept.work_slug)
            continue
        kept.sent_to[peer] = stamp
        kept.save(update_fields=["sent_to", "updated_at"])
        sent.append(kept.work_slug)
    return sent, failed


def send_cover_decisions() -> None:
    """Right after a cover is decided on the side that pushes (extras/covers.py): hand every
    peer what it has not taken, without waiting for a pass. A peer that cannot be reached is
    logged; the next pass tries again."""

    from almonium_studio.publishing.promotion_client import PromotionClient

    if not settings.SYNC_PUSH:
        return
    for peer in peers():
        try:
            target = promotion_target(peer)
            if target is not None:
                _hand_cover_decisions(peer, PromotionClient(target))
        except Exception:  # the decision is kept either way; a pass delivers it later
            logger.exception("Cover decisions could not be sent to %s", peer)


def _finish(current: Pass, status: str, note: str) -> SyncRun:
    run = current.run
    run.status = status
    run.note = note
    run.finished_at = timezone.now()
    run.summary = {
        "dry_run": current.dry_run,
        **{key: sorted(value) for key, value in current.done.items()},
    }
    run.save(update_fields=["status", "note", "finished_at", "summary"])
    return run


def _compare_and_act(current: Pass, client, listing: dict) -> None:
    now = timezone.now()
    hold = timedelta(hours=settings.SYNC_REMOVAL_HOLD_HOURS)
    can_push = settings.SYNC_PUSH
    theirs_known = listing.get("fingerprints") or {}
    entries = {entry["id"]: entry for entry in listing["editions"]}
    published_there = {
        edition_id for edition_id, entry in entries.items() if entry["status"] == "published"
    }
    # A peer deployed before the hold list was added still needs the old safeguard.
    held_there = set(listing.get("held_editions", entries.keys() - published_there))
    removed_there = {row["edition_id"]: row for row in listing["removed"]}

    ours_editions = {str(edition.id): edition for edition in library()}
    ours_known = fingerprints(list(ours_editions.values()))
    include_work = "work_fingerprints" in listing
    ours_works = _work_fingerprints(list(ours_editions.values())) if include_work else {}
    theirs_works = listing.get("work_fingerprints", {}).copy()
    removed_here = {
        str(tombstone.edition_id): tombstone
        for tombstone in EditionTombstone.objects.filter(
            edition_id__in=list(entries) + list(removed_there) + list(ours_editions)
        )
    }
    bases = {str(row.edition_id): row for row in SyncPeerEdition.objects.filter(peer=current.peer)}
    # here, but not published here: this side keeps it back, and a peer's copy does not
    # replace it; a removal still reaches it
    kept_back = {
        str(edition_id)
        for edition_id in Edition.objects.filter(id__in=list(published_there | set(removed_there)))
        .exclude(id__in=list(ours_editions))
        .values_list("id", flat=True)
    }

    ids = set(ours_editions) | published_there | set(removed_there)
    actions: dict[str, str] = {}
    work_members: dict[Any, list[str]] = {}
    for edition_id, edition in ours_editions.items():
        work_members.setdefault(edition.work_id, []).append(edition_id)
    for edition_id in _sources_first(ids, ours_editions, entries):
        if edition_id in kept_back:
            removing = edition_id in removed_there and not settings.SYNC_SOURCE
            actions[edition_id] = REMOVE_HERE if removing else SYNCED
            if edition_id not in removed_there:
                continue
        if edition_id in ours_editions:
            ours = _side(ours_known.get(ours_editions[edition_id].id))
        elif edition_id in kept_back:
            ours = Side(None, None)
        else:
            ours = None
        theirs = _side(theirs_known.get(edition_id)) if edition_id in published_there else None
        if ours is not None:
            ours = _with_work(ours, ours_works.get(edition_id))
        if theirs is not None:
            theirs = _with_work(theirs, theirs_works.get(edition_id))
        previous = bases.get(edition_id)
        action = decide(
            ours=ours,
            theirs=theirs,
            base=previous.base if previous else "",
            removed_here=removed_here.get(edition_id),
            removed_there=removed_there.get(edition_id),
            unpublished_there=edition_id in held_there,
            can_push=can_push,
            now=now,
            hold=hold,
            source=settings.SYNC_SOURCE,
        )
        if action == PUSH and not current.dry_run and _in_production(edition_id):
            actions[edition_id] = WAIT
            current.note("in_production", ours_editions[edition_id].slug)
            continue
        preserve_sources: set[str] = set()
        if action in (PULL, PUSH):
            source = _source_id(edition_id, ours_editions, entries)
            seen = {edition_id}
            while source and source not in seen:
                seen.add(source)
                published_at_destination = (
                    source in ours_editions if action == PULL else source in published_there
                )
                if (
                    (source in actions and actions[source] not in (SYNCED, action))
                    or source in kept_back
                    or (action == PUSH and source in held_there)
                ):
                    if not published_at_destination or (
                        action == PUSH and not listing.get("preserve_sources")
                    ):
                        action = WAIT
                        break
                    preserve_sources.add(source)
                source = _source_id(source, ours_editions, entries)
        if (
            action in (PULL, PUSH, REMOVE_HERE, PUSH_REMOVAL)
            and previous
            and previous.state == SyncPeerEdition.State.FAILED
            and previous.updated_at + TRANSFER_RETRY_DELAY > now
        ):
            current.note("retry_later", previous.slug)
            actions[edition_id] = WAIT
            continue
        actions[edition_id] = action
        slug = (
            ours_editions[edition_id].slug
            if edition_id in ours_editions
            else (entries.get(edition_id) or removed_there.get(edition_id) or {}).get("slug", "")
        )
        if action == SYNCED:
            if edition_id in published_there:
                current.settled_sources.add(edition_id)
            if (
                not current.dry_run
                and ours
                and ours.fingerprint
                and (
                    previous is None
                    or previous.base != ours.fingerprint
                    or previous.state != SyncPeerEdition.State.SYNCED
                )
            ):
                _agree(current.peer, edition_id, slug, ours.fingerprint)
            continue
        moved_work = _act(
            current, client, listing, action, edition_id, slug, preserve_sources, (ours, theirs)
        )
        if slug in current.done.get("failed", ()) or slug in current.done.get("later", ()):
            actions[edition_id] = WAIT
        if action == PUSH and moved_work:
            for sibling in work_members[ours_editions[edition_id].work_id]:
                theirs_works[sibling] = moved_work


def _side(value: dict | None) -> Side:
    if not value:
        return Side(None, None)
    changed = value["changed_at"]
    if isinstance(changed, str):
        changed = parse_datetime(changed)
    return Side(value["fingerprint"], changed)


def _source_id(edition_id: str, ours: dict, entries: dict) -> str | None:
    if edition_id in ours and ours[edition_id].source_edition_id:
        return str(ours[edition_id].source_edition_id)
    source_slug = (entries.get(edition_id) or {}).get("source_edition")
    if not source_slug:
        return None
    for other_id, entry in entries.items():
        if entry["slug"] == source_slug:
            return other_id
    return None


def _sources_first(ids: set[str], ours: dict, entries: dict) -> list[str]:
    def depth(edition_id: str) -> int:
        seen, level, current = set(), 0, edition_id
        while (source := _source_id(current, ours, entries)) and source not in seen:
            seen.add(source)
            level += 1
            current = source
        return level

    return sorted(ids, key=lambda edition_id: (depth(edition_id), edition_id))


def _act(
    current: Pass,
    client,
    listing: dict,
    action: str,
    edition_id: str,
    slug: str,
    preserve_sources: set[str],
    copies: tuple[Side | None, Side | None],
) -> dict | None:
    if current.dry_run:
        # what a pass would do, and nothing else: no transfer, no removal, no state
        if action != SYNCED:
            current.note(f"would_{action}", slug)
        return None
    if action in (PULL, PUSH, REMOVE_HERE, PUSH_REMOVAL):
        if current.transfers >= settings.SYNC_MAX_TRANSFERS:
            current.note("later", slug)
            return None
        current.transfers += 1
    try:
        if action == PULL:
            _pull(
                current, client, edition_id, slug, preserve_sources, "work_fingerprints" in listing
            )
        elif action == PUSH:
            return _push(
                current, client, edition_id, slug, preserve_sources, "work_fingerprints" in listing
            )
        elif action == REMOVE_HERE:
            _remove_here(current, edition_id, slug, listing)
        elif action == PUSH_REMOVAL:
            _push_removal(current, client, edition_id, slug)
        elif action == CONFLICT:
            ours, theirs = copies
            SyncPeerEdition.objects.update_or_create(
                peer=current.peer,
                edition_id=edition_id,
                defaults={
                    "slug": slug,
                    "state": SyncPeerEdition.State.CONFLICT,
                    "ours": (ours and ours.fingerprint) or "",
                    "theirs": (theirs and theirs.fingerprint) or "",
                    "note": "Changed here and there since they last agreed.",
                },
            )
            current.note("conflicts", slug)
        elif action == HOLD_REMOVAL:
            current.note("removals_held", slug)
        elif action in (WAIT, NOT_READY, UNPUBLISHED_THERE):
            current.note(
                {WAIT: "waiting", NOT_READY: "not_fingerprinted"}.get(action, action), slug
            )
    except PromotionError as error:
        _mark(current.peer, edition_id, slug, SyncPeerEdition.State.FAILED, str(error))
        current.note("failed", slug)
    return None


def _in_production(edition_id) -> bool:
    """Whether an active production is finishing this particular derived edition."""

    from almonium_studio.productions.production import ACTIVE, VERSION, unfinished_outputs

    source_id = (
        Edition.objects.filter(id=edition_id).values_list("source_edition_id", flat=True).first()
    )
    if source_id is None:
        return False
    active = PipelineRun.objects.filter(
        edition_id=source_id, processor_version=VERSION, status__in=ACTIVE
    ).values_list("summary", flat=True)
    return any(str(edition_id) in unfinished_outputs(summary) for summary in active)


def _agree(peer: str, edition_id: str, slug: str, fingerprint: str) -> None:
    SyncPeerEdition.objects.update_or_create(
        peer=peer,
        edition_id=edition_id,
        defaults={
            "slug": slug,
            "base": fingerprint,
            "state": SyncPeerEdition.State.SYNCED,
            "note": "",
        },
    )


def _mark(peer: str, edition_id: str, slug: str, state: str, note: str) -> None:
    SyncPeerEdition.objects.update_or_create(
        peer=peer,
        edition_id=edition_id,
        defaults={"slug": slug, "state": state, "note": note[:2000]},
    )


def _pull(
    current: Pass,
    client,
    edition_id: str,
    slug: str,
    preserve_sources: set[str],
    include_work: bool,
) -> None:
    data = client.pull(slug, reader=True)
    result = import_bundle(data, origin=current.peer, preserve_sources=preserve_sources)
    published = queue_publications(
        result["imported"] + result["skipped"], changed_works=result["changed_works"]
    )
    edition = Edition.objects.get(id=edition_id)
    landed = result["fingerprints"][edition_id]
    work = result["work_fingerprints"][str(edition.work_id)] if include_work else None
    _agree(current.peer, edition_id, slug, _combined_fingerprint(landed, work))
    for tombstone in EditionTombstone.objects.filter(edition_id=edition_id, spread=False):
        logger.info("Restored %s, removed here and kept elsewhere", tombstone.edition_slug)
    current.note("pulled", slug)
    if published:
        current.note("published", slug)


def _push(
    current: Pass,
    client,
    edition_id: str,
    slug: str,
    preserve_sources: set[str],
    include_work: bool,
) -> dict | None:
    edition = Edition.objects.select_related("work", "source_edition").get(id=edition_id)
    chain = promotion_chain(edition)
    remote = client.capabilities([item.slug for item in chain])
    if problem := compatibility_problem(remote):
        raise PromotionError(problem)
    if preserve_sources and not remote.get("preserve_sources"):
        raise PromotionError(f"{current.peer} cannot preserve the sources of {slug} yet.")
    reference_sources = set()
    if remote.get("source_references"):
        reusable = current.settled_sources | preserve_sources
        published_sources = {
            entry["id"]
            for entry in remote.get("editions", {}).values()
            if entry.get("status") == Edition.Status.PUBLISHED
        }
        reference_sources = published_sources & reusable
    inventory = None
    if (
        remote.get("reader_piece_schema_version") == reader_copy.READER_PIECE_SCHEMA
        and remote.get("editions", {}).get(slug, {}).get("id") == edition_id
    ):
        try:
            inventory = client.piece_inventory(slug, reader=True)
        except PromotionError as error:
            logger.info(
                "Sending a full bundle for %s after inventory lookup failed: %s", slug, error
            )
    bundle, manifest = export_bundle_with_manifest(
        edition,
        preserve_sources=preserve_sources,
        reference_sources=reference_sources,
        inventory=inventory,
        reader=True,
    )
    expected = edition_content_fingerprint(manifest["editions"][-1])
    work = next(row for row in manifest["works"] if row["id"] == edition.work_id)
    expected_work = work_fingerprint(work) if include_work else None
    try:
        result = client.push(bundle, file_name=f"{slug}.zip", publish=True)
    except PieceConflict:
        if not inventory:
            raise
        del bundle
        result = client.push(
            serialize_bundle(edition, manifest), file_name=f"{slug}.zip", publish=True
        )
    del manifest
    acknowledged_work = None
    if (fingerprints := result.get("fingerprints")) is not None:
        if fingerprints.get(edition_id) != expected:
            raise PromotionError(f"{current.peer} did not acknowledge the content sent for {slug}.")
        if include_work:
            if result.get("work_fingerprints", {}).get(str(edition.work_id)) != expected_work:
                raise PromotionError(
                    f"{current.peer} did not acknowledge the work sent for {slug}."
                )
            acknowledged_work = {
                "fingerprint": expected_work,
                "changed_at": work["updated_at"].isoformat(),
            }
        _agree(
            current.peer,
            edition_id,
            slug,
            _combined_fingerprint(expected, (acknowledged_work or {}).get("fingerprint")),
        )
    current.note("pushed", slug)
    return acknowledged_work


def _remove_here(current: Pass, edition_id: str, slug: str, listing: dict) -> None:
    row = next(item for item in listing["removed"] if item["edition_id"] == edition_id)
    edition = Edition.objects.select_related("work").get(id=edition_id)
    if edition.derived_editions.exists():
        current.note("removals_waiting_for_derived", slug)
        return
    remove_here(
        edition,
        reason=row["reason"],
        notes=row.get("notes") or "",
        removed_at=parse_datetime(row["removed_at"]),
        removed_on=row.get("removed_on") or current.peer,
    )
    SyncPeerEdition.objects.filter(peer=current.peer, edition_id=edition_id).delete()
    current.note("removed", slug)


def remove_here(edition: Edition, *, reason: str, notes: str, removed_at, removed_on: str) -> None:
    """Take an edition another environment removed off this one: Almonium first, then the text."""

    from almonium_studio.publishing.publication import withdraw_from_almonium
    from almonium_studio.storage.purge import purge_edition

    note = f"Removed on {removed_on}. {notes}".strip()
    if edition.status == Edition.Status.PUBLISHED:
        withdraw_from_almonium(edition)
        purge_edition(
            edition,
            reason=reason,
            notes=note,
            withdrawn=True,
            force=True,
            removed_at=removed_at,
            removed_on=removed_on,
        )
    else:
        purge_edition(
            edition,
            reason=reason,
            notes=note,
            force=True,
            removed_at=removed_at,
            removed_on=removed_on,
        )


def _push_removal(current: Pass, client, edition_id: str, slug: str) -> None:
    tombstone = EditionTombstone.objects.get(edition_id=edition_id)
    answer = client.remove(
        {
            "edition_id": str(tombstone.edition_id),
            "slug": tombstone.edition_slug,
            "reason": tombstone.reason,
            "notes": tombstone.notes,
            "removed_at": tombstone.removed_at.isoformat(),
            "removed_on": tombstone.removed_on or origin_label(),
        }
    )
    if answer.get("removed"):
        SyncPeerEdition.objects.filter(peer=current.peer, edition_id=edition_id).delete()
        current.note("removed_there", slug)
    else:
        current.note("removals_held", slug)


def receive_removal(row: dict) -> dict[str, Any]:
    """A peer that cannot be pulled from (a laptop) says it removed an edition; follow it.

    The hold is checked here as well: a removal younger than the hold is not taken.
    """

    removed_at = parse_datetime(row["removed_at"])
    hold = timedelta(hours=settings.SYNC_REMOVAL_HOLD_HOURS)
    if removed_at is None or removed_at + hold > timezone.now():
        return {"removed": False, "reason": "The removal is still held."}
    edition = Edition.objects.select_related("work").filter(id=row["edition_id"]).first()
    if edition is None:
        return {"removed": True, "reason": "Not here."}
    if edition.derived_editions.exists():
        return {"removed": False, "reason": "Editions generated from it are here still."}
    with transaction.atomic():
        remove_here(
            edition,
            reason=row["reason"],
            notes=row.get("notes") or "",
            removed_at=removed_at,
            removed_on=row.get("removed_on") or "",
        )
    return {"removed": True, "reason": ""}


# --------------------------------------------------------------------------
# What the dashboard shows.


# what a pass's summary keys mean, in the order the dashboard says them
SUMMARY_WORDS = [
    ("pulled", "pulled"),
    ("pushed", "pushed"),
    ("published", "published here"),
    ("removed", "removed here"),
    ("removed_there", "removed there"),
    ("removals_held", "removals held"),
    ("conflicts", "conflicts"),
    ("failed", "failed"),
    ("covers_sent", "cover decisions sent"),
    ("covers_failed", "cover decisions not taken"),
    ("waiting", "waiting for the peer to pull"),
    ("later", "left for the next pass"),
    ("retry_later", "waiting to retry"),
    ("not_fingerprinted", "not fingerprinted yet"),
    ("in_production", "held back while in production here"),
    ("unpublished_there", "unpublished there"),
    ("removals_waiting_for_derived", "removals waiting for derived editions"),
    ("would_pull", "would pull"),
    ("would_push", "would push"),
    ("would_remove_here", "would remove here"),
    ("would_push_removal", "would remove there"),
    ("would_conflict", "would conflict"),
]


def summary_words(summary: dict) -> list[tuple[str, int]]:
    return [(word, len(summary[key])) for key, word in SUMMARY_WORDS if summary.get(key)]


def status() -> list[dict[str, Any]]:
    """Per peer: the last pass, what it moved, and what waits for a person."""

    rows = []
    for peer in peers():
        last = SyncRun.objects.filter(peer=peer).first()
        finished = SyncRun.objects.filter(peer=peer).exclude(status=SyncRun.Status.RUNNING).first()
        conflicts = list(
            SyncPeerEdition.objects.filter(peer=peer, state=SyncPeerEdition.State.CONFLICT)
        )
        failed = list(SyncPeerEdition.objects.filter(peer=peer, state=SyncPeerEdition.State.FAILED))
        rows.append(
            {
                "peer": peer,
                "last": last,
                "finished": finished,
                "running": bool(last and last.status == SyncRun.Status.RUNNING),
                "conflicts": conflicts,
                "failed": failed,
                "summary": (finished.summary if finished else {}) or {},
                "words": summary_words((finished.summary if finished else {}) or {}),
            }
        )
    return rows


def held_removals() -> list[dict[str, Any]]:
    """Removals made here that have not reached the other copies yet."""

    hold = timedelta(hours=settings.SYNC_REMOVAL_HOLD_HOURS)
    now = timezone.now()
    return [
        {"tombstone": tombstone, "spreads_at": tombstone.removed_at + hold}
        for tombstone in EditionTombstone.objects.filter(spread=True)
        if tombstone.removed_at + hold > now
    ]


def settle_conflict(peer: str, edition_id, *, keep: str) -> SyncPeerEdition:
    """A person's answer to a conflict: ``theirs`` is pulled on the next pass, ``ours`` stays
    and the peer takes it (pushed from a laptop, pulled by a deployed peer). Only the point of
    agreement moves; the pass does the rest."""

    row = SyncPeerEdition.objects.get(peer=peer, edition_id=edition_id)
    if keep not in ("ours", "theirs"):
        raise ValueError("Keep ours or theirs.")
    # ours as the agreement: only theirs differs from it, so theirs is taken; and the reverse
    row.base = row.ours if keep == "theirs" else row.theirs
    row.state = SyncPeerEdition.State.SYNCED
    row.note = f"A person kept {keep}."
    row.save(update_fields=["base", "state", "note", "updated_at"])
    return row


def settle_conflicts(peer: str, *, keep: str) -> int:
    """The same answer for every conflict with ``peer``; returns how many were settled."""

    rows = SyncPeerEdition.objects.filter(peer=peer, state=SyncPeerEdition.State.CONFLICT)
    count = 0
    for row in rows:
        settle_conflict(peer, row.edition_id, keep=keep)
        count += 1
    return count


def keep_copies(tombstone: EditionTombstone) -> None:
    """Stop a removal made here from reaching the other environments; the book comes back."""

    tombstone.spread = False
    tombstone.save(update_fields=["spread", "updated_at"])


def indicator() -> dict[str, Any] | None:
    """The top bar's word on the sync: off, running, in step, or something for a person."""

    if not peers():
        return None
    last_runs = [SyncRun.objects.filter(peer=peer).first() for peer in peers()]
    conflicts = SyncPeerEdition.objects.filter(
        peer__in=peers(), state=SyncPeerEdition.State.CONFLICT
    ).count()
    stale = timezone.now() - timedelta(minutes=45)
    if any(run and run.status == SyncRun.Status.RUNNING for run in last_runs):
        state, label = "running", "Syncing"
    elif conflicts:
        state, label = "attention", f"Sync · {conflicts} conflict{'s' * (conflicts != 1)}"
    elif any(
        run is None
        or run.status in (SyncRun.Status.BLOCKED, SyncRun.Status.FAILED)
        or run.started_at < stale
        for run in last_runs
    ):
        state, label = "attention", "Sync · check"
    else:
        state, label = "ok", "In sync"
    title = "; ".join(
        f"{peer}: {run.get_status_display().lower()} {timezone.localtime(run.started_at):%H:%M}"
        + (f" ({run.note[:80]})" if run.note else "")
        if run
        else f"{peer}: never"
        for peer, run in zip(peers(), last_runs, strict=True)
    )
    return {"state": state, "label": label, "title": title}
