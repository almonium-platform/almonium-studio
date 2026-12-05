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
from almonium_studio.catalog.promotion import (
    PromotionError,
    _canonical,
    _edition_section,
    compatibility_problem,
    export_bundle,
    import_bundle,
    origin_label,
    promotion_chain,
    promotion_target,
    queue_publications,
    source_compatibility_problem,
)

logger = logging.getLogger(__name__)

# what each environment keeps for itself, left out of the fingerprint: its publication, its
# last save, and the name its storage gave the source file (whose bytes source_sha256 holds)
LOCAL_EDITION_FIELDS = ("status", "updated_at", "source_file")
# a pass still marked running after this long died with its worker
STALE_RUN = timedelta(hours=1)

PULL, PUSH, WAIT, SYNCED, CONFLICT = "pull", "push", "wait", "synced", "conflict"
REMOVE_HERE, PUSH_REMOVAL, HOLD_REMOVAL = "remove_here", "push_removal", "hold_removal"
UNPUBLISHED_THERE, NOT_READY = "unpublished_there", "not_ready"


# --------------------------------------------------------------------------
# Fingerprints.


def _content(value: Any) -> Any:
    """The section without what an environment keeps for itself."""

    if isinstance(value, dict):
        return {key: _content(item) for key, item in value.items() if not key.endswith("_username")}
    if isinstance(value, list):
        return [_content(item) for item in value]
    return value


def compute_fingerprint(edition: Edition) -> str:
    import hashlib

    section = _edition_section(edition)
    section["edition"] = {
        key: item for key, item in section["edition"].items() if key not in LOCAL_EDITION_FIELDS
    }
    return hashlib.sha256(_canonical(_content(section))).hexdigest()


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
        if row is None or edition.id in noted:
            if time.monotonic() - started >= budget_seconds:
                known[edition.id] = None
                continue
            edition.refresh_from_db()  # the instance may predate the note
            fingerprint = compute_fingerprint(edition)
            now = timezone.now()
            changed_at = now if row is None or row.fingerprint != fingerprint else row.changed_at
            row, _ = EditionFingerprint.objects.update_or_create(
                edition=edition,
                defaults={"fingerprint": fingerprint, "marker": now, "changed_at": changed_at},
            )
            EditionChange.objects.filter(id__in=noted.get(edition.id, [])).delete()
        known[edition.id] = {"fingerprint": row.fingerprint, "changed_at": row.changed_at}
    return known


def library() -> list[Edition]:
    """What syncs from here: the published editions of public works, sources included."""

    return list(
        Edition.objects.filter(
            status=Edition.Status.PUBLISHED, work__visibility=Work.Visibility.PUBLIC
        ).select_related("work", "source_edition")
    )


def listing_extras(editions: list[Edition]) -> dict[str, Any]:
    """What a peer needs beside the export listing: fingerprints known now, and removals."""

    known = fingerprints(editions)
    return {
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

    def note(self, what: str, slug: str) -> None:
        self.done.setdefault(what, []).append(slug)


def peers() -> list[str]:
    return list(settings.SYNC_PEERS)


def sync_all(*, budget_seconds: float = 240, dry_run: bool = False) -> list[SyncRun]:
    """One pass over every peer, after publishing what is ready here (unless switched off)
    and bringing this side's fingerprints up to date."""

    if not dry_run:
        from almonium_studio.catalog.release_state import (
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
    from almonium_studio.catalog.promotion_client import PromotionClient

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
        listing = client.exports()
        if problem := source_compatibility_problem(listing):
            return _finish(current, SyncRun.Status.BLOCKED, problem)
        if "removed" not in listing:
            return _finish(
                current, SyncRun.Status.BLOCKED, f"{peer} runs a build without the sync yet."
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
    """Right after a cover is decided on the side that pushes (catalog/covers.py): hand every
    peer what it has not taken, without waiting for a pass. A peer that cannot be reached is
    logged; the next pass tries again."""

    from almonium_studio.catalog.promotion_client import PromotionClient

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
        action = decide(
            ours=ours,
            theirs=theirs,
            base=bases[edition_id].base if edition_id in bases else "",
            removed_here=removed_here.get(edition_id),
            removed_there=removed_there.get(edition_id),
            unpublished_there=edition_id in held_there,
            can_push=can_push,
            now=now,
            hold=hold,
            source=settings.SYNC_SOURCE,
        )
        source = _source_id(edition_id, ours_editions, entries)
        if action in (PULL, PUSH) and source in actions and actions[source] not in (SYNCED, action):
            action = WAIT  # its source has to settle first: the bundle carries the source too
        actions[edition_id] = action
        if action == SYNCED and edition_id in ours_editions:
            known = ours_known.get(ours_editions[edition_id].id)
            row = bases.get(edition_id)
            if not known or (
                row
                and row.base == known["fingerprint"]
                and row.state == SyncPeerEdition.State.SYNCED
            ):
                continue  # in step and recorded so already
        slug = (
            ours_editions[edition_id].slug
            if edition_id in ours_editions
            else (entries.get(edition_id) or removed_there.get(edition_id) or {}).get("slug", "")
        )
        _act(current, client, listing, action, edition_id, slug, ours_known, theirs_known)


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
    ours_known: dict,
    theirs_known: dict,
) -> None:
    if current.dry_run:
        # what a pass would do, and nothing else: no transfer, no removal, no state
        if action != SYNCED:
            current.note(f"would_{action}", slug)
        return
    if action == SYNCED:
        mine = Edition.objects.filter(id=edition_id).first()
        known = ours_known.get(mine.id) if mine else None
        if known:
            _agree(current.peer, edition_id, slug, known["fingerprint"])
        return
    if action == PUSH and _in_production(edition_id):
        # its production changes it every few minutes: pushing it now is sent again on every
        # pass and takes the transfers the settled books are waiting for (1 December 2026)
        current.note("in_production", slug)
        return
    if action in (PULL, PUSH, REMOVE_HERE, PUSH_REMOVAL):
        if current.transfers >= settings.SYNC_MAX_TRANSFERS:
            current.note("later", slug)
            return
        current.transfers += 1
    try:
        if action == PULL:
            _pull(current, client, edition_id, slug, theirs_known)
        elif action == PUSH:
            _push(current, client, edition_id, slug)
        elif action == REMOVE_HERE:
            _remove_here(current, edition_id, slug, listing)
        elif action == PUSH_REMOVAL:
            _push_removal(current, client, edition_id, slug)
        elif action == CONFLICT:
            mine = Edition.objects.filter(id=edition_id).first()
            SyncPeerEdition.objects.update_or_create(
                peer=current.peer,
                edition_id=edition_id,
                defaults={
                    "slug": slug,
                    "state": SyncPeerEdition.State.CONFLICT,
                    "ours": ((ours_known.get(mine.id) if mine else None) or {}).get(
                        "fingerprint", ""
                    ),
                    "theirs": (theirs_known.get(edition_id) or {}).get("fingerprint", ""),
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


def _in_production(edition_id) -> bool:
    """Whether an active production is finishing this particular derived edition."""

    from almonium_studio.catalog.production import ACTIVE, VERSION, unfinished_outputs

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


def _pull(current: Pass, client, edition_id: str, slug: str, theirs_known: dict) -> None:
    data = client.pull(slug)
    result = import_bundle(data, origin=current.peer)
    published = queue_publications(result["imported"] + result["skipped"])
    edition = Edition.objects.get(id=edition_id)
    mine = compute_fingerprint(edition)
    theirs = (theirs_known.get(edition_id) or {}).get("fingerprint")
    if theirs and mine != theirs:
        # the same content must fingerprint the same on both sides; if not, the next pass
        # would pull it again, so say so instead of agreeing on what was never the same
        raise PromotionError(
            f"{slug} landed but fingerprints differently here ({mine[:12]}) than on "
            f"{current.peer} ({theirs[:12]})."
        )
    _agree(current.peer, edition_id, slug, theirs or mine)
    for tombstone in EditionTombstone.objects.filter(edition_id=edition_id, spread=False):
        logger.info("Restored %s, removed here and kept elsewhere", tombstone.edition_slug)
    current.note("pulled", slug)
    if published:
        current.note("published", slug)


def _push(current: Pass, client, edition_id: str, slug: str) -> None:
    edition = Edition.objects.select_related("work", "source_edition").get(id=edition_id)
    remote = client.capabilities([item.slug for item in promotion_chain(edition)])
    if problem := compatibility_problem(remote):
        raise PromotionError(problem)
    client.push(export_bundle(edition), file_name=f"{slug}.zip", publish=True)
    _agree(current.peer, edition_id, slug, compute_fingerprint(edition))
    current.note("pushed", slug)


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

    from almonium_studio.catalog.publication import withdraw_from_almonium
    from almonium_studio.catalog.purge import purge_edition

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
