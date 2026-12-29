"""The pieces of a chapter that were stored before pieces were marked, and say they are chapters.

A chapter too long to handle whole is cut by size at the import, and since 25 December 2026
each further piece says so (``Chapter.continues``). The books stored before were marked once,
by the note a cut leaves on its paragraphs; the first imports left no such note. On 29
December 2026 *Der Schimmelreiter*, one story without a chapter, stood in the shop as twelve
nameless ones, and *Der Untertan*, six chapters, as 52.

``unmarked`` reads the stored file again with today's rules and calls no model. A nameless
chapter whose first paragraph stands in the same chapter of the author's as the last paragraph
before it is a piece. ``mark`` writes it down; no text, title or number is touched, so
everything made from the book stands, and its levels and translations are read through it.
"""

from __future__ import annotations

import uuid

from django.db import transaction
from django.utils import timezone

from almonium_studio import ingest_processor_version
from almonium_studio.catalog import book_lock
from almonium_studio.catalog.models import Chapter, Edition, PipelineRun
from almonium_studio.sources import reread
from almonium_studio.sources.recut import RecutPlan, plan_recut


def candidates(source: Edition) -> list[Chapter]:
    """The chapters without a name that say they are chapters: only these can be pieces."""

    first = source.chapters.order_by("sequence").first()
    return [
        chapter
        for chapter in source.chapters.order_by("sequence")
        if chapter.pk != first.pk
        and not (chapter.continues or chapter.title.strip() or chapter.found_title.strip())
    ]


def _authors_chapter(plan: RecutPlan) -> dict[int, int]:
    """Today's stored chapter -> which of the author's it belongs to."""

    place, told = -1, {}
    for number in sorted(number for number, _title, _role in plan.chapters):
        place += number not in plan.continues
        told[number] = place
    return told


def unmarked(source: Edition) -> list[int]:
    """The chapters that only go on with the one before them, by sequence."""

    nameless = {chapter.sequence for chapter in candidates(source)}
    if not nameless:
        return []
    plan = plan_recut(source)
    authors = _authors_chapter(plan)
    opens: dict[int, int] = {}
    ends: dict[int, int] = {}
    for sequence, _block, text, number, there in reread._places(source, plan):
        if there and text.strip():
            opens.setdefault(sequence, authors[number])
            ends[sequence] = authors[number]
    files: dict[int, set[str]] = {}
    for sequence, ref in source.blocks.exclude(block_type="image").values_list(
        "chapter__sequence", "source_ref"
    ):
        files.setdefault(sequence, set()).add((ref or "").split("#")[0])
    pieces: list[int] = []
    order = list(source.chapters.order_by("sequence").values_list("sequence", flat=True))
    for before, sequence in zip(order, order[1:], strict=False):
        if sequence not in nameless:
            continue
        if sequence in opens and before in ends:
            goes_on = opens[sequence] == ends[before]
        else:
            # today's reading spells the paragraphs of one of the two otherwise (old quotation
            # marks) and found none: a cut is made inside one file of the book
            goes_on = bool((files.get(sequence, set()) & files.get(before, set())) - {""})
        if goes_on:
            pieces.append(sequence)
    return pieces


@transaction.atomic
def mark(source: Edition, sequences: list[int]) -> int:
    """Say of these chapters that they go on with the one before them."""

    book_lock.take(source)
    allowed = {chapter.sequence for chapter in candidates(source)}
    if wrong := sorted(set(sequences) - allowed):
        raise ValueError(
            f"{source.slug}: not nameless chapters after the first: {', '.join(map(str, wrong))}"
        )
    marked = Chapter.objects.filter(edition=source, sequence__in=sequences).update(
        continues=True, updated_at=timezone.now()
    )
    PipelineRun.objects.create(
        edition=source,
        stage=PipelineRun.Stage.INGEST,
        processor_version=ingest_processor_version(),
        status=PipelineRun.Status.SUCCEEDED,
        idempotency_key=f"{source.id}:pieces:{uuid.uuid4().hex}",
        progress=100,
        finished_at=timezone.now(),
        summary={"marked_as_pieces": sorted(sequences)},
    )
    return marked
