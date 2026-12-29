"""Compact chapter records for the reader's selected paragraph alignments."""

import hashlib
import json
import time
from collections import defaultdict
from itertools import combinations

from django.db import transaction
from django.db.models import Q

from almonium_studio.alignment.parallel_content import (
    alignment_versions,
    canonical_root,
    inherited_pairs,
    pair_hash,
    served_alignments,
)
from almonium_studio.catalog.models import (
    Chapter,
    Edition,
    ReaderAlignmentChapter,
    ReaderAlignmentPair,
    ReaderAlignmentRevision,
    Work,
)

VERSION = 1


def _ordered(edition, other):
    return (edition, other) if edition.id < other.id else (other, edition)


def _selector(first, second):
    versions = alignment_versions()
    data = [VERSION, first.language, second.language, *versions]
    return hashlib.sha256(json.dumps(data).encode()).hexdigest()


def _revisions(ids):
    return dict(
        ReaderAlignmentRevision.objects.filter(edition_id__in=ids).values_list(
            "edition_id", "revision"
        )
    )


def _stamp(first, second, revisions):
    return {
        "selector": _selector(first, second),
        "first_revision": revisions.get(first.id, 0),
        "second_revision": revisions.get(second.id, 0),
    }


def _pack(row):
    groups = [
        [group["primary"], group["secondary"], group.get("certain"), group.get("granularity")]
        for group in row.get("groups", ())
    ]
    return [
        groups,
        row.get("primary_spans"),
        row.get("secondary_spans"),
        row.get("segmentation"),
        row["provenance"],
    ]


def _unpack(packed):
    groups, primary, secondary, segmentation, provenance = packed
    row = {
        "groups": [
            {
                "primary": left,
                "secondary": right,
                **({"certain": certain} if certain is not None else {}),
                **({"granularity": granularity} if granularity else {}),
            }
            for left, right, certain, granularity in groups
        ],
        "provenance": provenance,
    }
    if primary is not None:
        row.update(primary_spans=primary, secondary_spans=secondary)
    if segmentation is not None:
        row["segmentation"] = segmentation
    return row


def projected_alignments(edition, other, digests):
    """Return selected rows for a current pair, or None while it needs refreshing."""

    first, second = _ordered(edition, other)
    stamp = _stamp(first, second, _revisions([first.id, second.id]))
    documents = list(
        ReaderAlignmentPair.objects.filter(
            first=first, second=second, complete=True, **stamp
        ).values_list("chapters__rows", flat=True)
    )
    if not documents:
        return None
    wanted = set(digests)
    return {
        digest: _unpack(row)
        for document in documents
        for digest, row in (document or {}).items()
        if digest in wanted
    }


def rebuild_pair(edition, other, *, read=None, revisions=None):
    """Build direct results from local evidence. Joined pairs continue to use their legs."""

    first, second = _ordered(edition, other)
    ids = [first.id, second.id]
    stamp = _stamp(first, second, revisions if revisions is not None else _revisions(ids))
    pairs = inherited_pairs(first, second, read)
    if not pairs:
        _record_incomplete(first, second, stamp)
        return False
    chapters_by_digest = {
        digest: primary.chapter_id
        for primary, secondary in pairs
        for digest in (pair_hash(primary, secondary), pair_hash(secondary, primary))
    }
    selected = served_alignments([first, second], chapters_by_digest)
    rows = defaultdict(dict)
    for digest, row in selected.items():
        rows[chapters_by_digest[digest]][digest] = _pack(row)

    with transaction.atomic():
        pair, _ = ReaderAlignmentPair.objects.select_for_update(no_key=True).get_or_create(
            first=first, second=second, defaults=stamp
        )
        if stamp != _stamp(first, second, _revisions(ids)):
            # The live evidence moved while it was being read. Keep the previous projection
            # and let readers fall back until another refresh gets a stable snapshot.
            transaction.set_rollback(True)
            return False
        previous = dict(pair.chapters.values_list("chapter_id", "rows"))
        pair.chapters.exclude(chapter_id__in=rows).delete()
        ReaderAlignmentChapter.objects.bulk_create(
            [
                ReaderAlignmentChapter(pair=pair, chapter_id=chapter, rows=document)
                for chapter, document in rows.items()
                if document != previous.get(chapter)
            ],
            update_conflicts=True,
            unique_fields=["pair", "chapter"],
            update_fields=["rows"],
        )
        for field, value in {**stamp, "complete": True}.items():
            setattr(pair, field, value)
        pair.save(update_fields=[*stamp, "complete"])
    return True


def _record_incomplete(first, second, stamp):
    """Remember that the two cannot be read side by side as they now stand.

    Without the record every refresh, and every listing of the pairs, read both books again
    to find the same answer: 415 such pairs made the listing take twenty seconds
    (25 December 2026). A change to either book moves its revision and the pair is read again.
    """

    with transaction.atomic():
        pair, _ = ReaderAlignmentPair.objects.select_for_update(no_key=True).get_or_create(
            first=first, second=second, defaults={**stamp, "complete": False}
        )
        if stamp != _stamp(first, second, _revisions([first.id, second.id])):
            transaction.set_rollback(True)
            return
        pair.chapters.all().delete()
        for field, value in {**stamp, "complete": False}.items():
            setattr(pair, field, value)
        pair.save(update_fields=[*stamp, "complete"])


def refresh_published(*, budget_seconds=0, work_slug=None):
    """Catch up published pairs using existing records and no model calls."""

    started = time.monotonic()
    if work_slug is None:
        # A deletion during rollout can come from the older slot.
        live_editions = Edition.objects.values("id")
        ReaderAlignmentRevision.objects.exclude(edition_id__in=live_editions).delete()
        ReaderAlignmentPair.objects.exclude(
            Q(first_id__in=live_editions) & Q(second_id__in=live_editions)
        ).delete()
        ReaderAlignmentChapter.objects.exclude(chapter_id__in=Chapter.objects.values("id")).delete()
    editions = Edition.objects.filter(
        status=Edition.Status.PUBLISHED,
        work__visibility=Work.Visibility.PUBLIC,
        withdrawal_requested_at=None,
    ).select_related("source_edition", "source_edition__source_edition")
    if work_slug:
        editions = editions.filter(work__slug=work_slug)
    families = defaultdict(list)
    for edition in editions.order_by("id"):
        if not edition.supports_parallel_reading:
            continue
        try:
            root = canonical_root(edition)
        except ValueError:
            continue
        families[root].append(edition)
    ids = [edition.id for family in families.values() for edition in family]
    revisions = _revisions(ids)
    stamps = {
        (row.pop("first_id"), row.pop("second_id")): row
        for row in ReaderAlignmentPair.objects.filter(first_id__in=ids).values(
            "first_id", "second_id", "selector", "first_revision", "second_revision"
        )
    }
    refreshed = 0
    for family in families.values():
        read = {}
        for first, second in combinations(family, 2):
            if budget_seconds and time.monotonic() - started >= budget_seconds:
                return refreshed
            if stamps.get((first.id, second.id)) != _stamp(first, second, revisions):
                refreshed += rebuild_pair(first, second, read=read, revisions=revisions)
    return refreshed


def available_companions(editions):
    """Index the same two kinds of paragraph pairs as the public parallel reader."""
    from almonium_studio.catalog.models import BlockAlignment

    published = {
        edition.id: edition
        for edition in editions.select_related(None)
        .select_related("source_edition__source_edition")
        .only(
            "id",
            "work_id",
            "slug",
            "parallel_role",
            "sample",
            "source_edition__source_edition__id",
        )
    }
    result = defaultdict(set)

    def link(first, second):
        if first.work_id == second.work_id and first != second:
            result[first.slug].add(second.slug)
            result[second.slug].add(first.slug)

    for left, right in (
        BlockAlignment.objects.filter(
            source_edition_id__in=published, target_edition_id__in=published
        )
        .order_by()
        .values_list("source_edition_id", "target_edition_id")
        .distinct()
    ):
        link(published[left], published[right])

    # The pair's record answers, even one made before a later edit: the listing is asked for
    # by every page, and reading both books to answer it took twenty seconds on the day 415
    # records were behind (25 December 2026). The refresh corrects a record within its pass.
    # A complete record proves inherited groups even if no sentences could be paired.
    recorded = {
        (first, second): complete
        for first, second, complete in ReaderAlignmentPair.objects.filter(
            first_id__in=published, second_id__in=published
        ).values_list("first_id", "second_id", "complete")
    }
    families = defaultdict(list)
    for edition in published.values():
        if edition.supports_parallel_reading:
            try:
                root = canonical_root(edition)
            except ValueError:
                continue
            families[root].append(edition)
    for family in families.values():
        read = {}
        for first, second in combinations(family, 2):
            key = tuple(sorted((first.id, second.id)))
            if key in recorded:
                if not recorded[key]:
                    continue
            else:
                # A newly published pair has no record yet. Check the actual
                # groups, without reading sentences or running a model.
                for edition in (first, second):
                    if edition.id not in read:
                        read[edition.id] = list(
                            edition.blocks.only("edition_id", "align_group", "text").order_by()
                        )
                if not inherited_pairs(first, second, read):
                    continue
            link(first, second)
    return {slug: sorted(others) for slug, others in result.items()}
