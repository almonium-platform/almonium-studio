"""Read a stored book again with today's import rules, and mend what the old rules got wrong.

The import learns: on 25 December 2026 it learned to name the chapters of a Wikisource book
and to cut a plain-text book at chapters numbered in words. Books imported before keep what
the old rules made of them until somebody reads their files again. How a book is mended
depends on what hangs on it:

- A book nothing was made from (brought in for the shelf, no level, no translation, no
  reading by a model) is **read afresh**: the import and the free steps after it run again
  on the stored file, and the book goes back to the shelf as it arrives.
- A book whose chapters are the same, some of them stored without a name the file has, is
  **named**: the name is recorded beside the stored title (``Chapter.found_title``) and not
  a block or a title is touched, so everything made from the book stands.
- A book whose chapters are cut differently now is a **re-cut** (``recut_source``): the
  paragraphs move, the chapters' readings are made again. That costs, so it is only reported
  here.
- A book whose text reads differently now, with work made from it, is only reported.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from django.db import transaction
from django.utils import timezone

from almonium_studio import ingest_processor_version
from almonium_studio.catalog import book_lock
from almonium_studio.catalog.models import Chapter, Edition, PipelineRun
from almonium_studio.models import BlockType
from almonium_studio.sources import recut
from almonium_studio.sources.recut import (
    MATERIAL_CHANGE_SHARE,
    NEW_TEXT_SHARE,
    RecutPlan,
    plan_recut,
)

_TEXTLESS = {BlockType.IMAGE.value, BlockType.SEPARATOR.value}

# The steps of the import itself, which call no model and cost nothing to run again.
FREE_STAGES = {
    PipelineRun.Stage.INGEST,
    PipelineRun.Stage.METADATA,
    PipelineRun.Stage.SENTENCES,
    PipelineRun.Stage.SOURCE_QA,
    PipelineRun.Stage.LEXICAL,
    PipelineRun.Stage.PUBLISH,
}

SAME = "same"
AFRESH = "afresh"
NAMES = "names"
RECUT = "recut"
TEXT = "text"


@dataclass
class Reread:
    edition: Edition
    kind: str
    plan: RecutPlan
    # (chapter sequence, stored title, title read today) where they differ
    names: list[tuple[int, str, str]] = field(default_factory=list)
    untitled_before: int = 0
    untitled_after: int = 0


def _fold(text: str) -> str:
    return "".join(character for character in text.casefold() if character.isalnum())


def nothing_made_from(edition: Edition) -> bool:
    """Whether the book is only its import: for the shelf, with no level, translation or
    model's reading to lose by reading the file afresh."""

    download = getattr(edition, "source_download", None)
    if download is None or not download.shelf_only or edition.working_copy:
        return False
    if edition.source_edition_id or edition.derived_editions.exists():
        return False
    stages = set(edition.pipeline_runs.values_list("stage", flat=True))
    return stages <= {stage.value for stage in FREE_STAGES}


def _places(edition: Edition, plan: RecutPlan) -> list[tuple[int, str, str, int, bool]]:
    """Every stored block in order: its chapter, id and text, today's chapter for it, and
    whether today's reading has it.

    The re-cut leaves a block it did not look up or did not find (a picture, a break, a
    paragraph today's rules read otherwise) in the chapter of the one before; a chapter's
    opening belongs with what follows it, so here such a block takes the chapter of the next
    paragraph found in the same stored chapter.
    """

    lost = set(plan.unmatched_stored)
    rows = [
        (
            block.chapter.sequence,
            block.block_id,
            block.text,
            block.block_id not in lost and not recut._textless(block, _TEXTLESS),
        )
        for block in edition.blocks.select_related("chapter").order_by(
            "chapter__sequence", "sequence"
        )
    ]
    places: list[tuple[int, str, str, int, bool]] = []
    following: dict[int, int] = {}  # stored chapter -> today's chapter of its next found block
    for sequence, block_id, text, found in reversed(rows):
        number = plan.chapter_of_block[block_id]
        if found:
            following[sequence] = number
        else:
            number = following.get(sequence, number)
        places.append((sequence, block_id, text, number, block_id not in lost))
    places.reverse()
    return places


def _same_chapters(places: list, plan: RecutPlan) -> dict[int, int] | None:
    """Stored chapter sequence -> today's chapter number, when the cut is the same one."""

    if plan.old_chapters != plan.new_chapters:
        return None
    mapping: dict[int, int] = {}
    for sequence, _block_id, _text, number, _there in places:
        if mapping.setdefault(sequence, number) != number:
            return None
    if len(set(mapping.values())) != len(mapping):
        return None
    return mapping


def _text_is_the_same(places: list, plan: RecutPlan, titles: dict[int, str]) -> bool:
    """Today's reading has the stored paragraphs, but for the opening lines of a chapter that
    it reads as the chapter's heading ("CHAPTER II." over "THE GARDEN OF LIVE FLOWERS.") and
    a few lines it no longer takes for the book (the wiki's list of chapters)."""

    opening: dict[int, list[str]] = {}
    for _sequence, _block_id, text, number, there in places:
        if not there:
            opening.setdefault(number, []).append(_fold(text))
    unexplained = 0
    for number, lines in opening.items():
        title = _fold(titles.get(number, ""))
        spelled = ""
        for line in lines:
            if line and title.startswith(spelled + line):
                spelled += line
            else:
                unexplained += 1
    return unexplained <= MATERIAL_CHANGE_SHARE * max(plan.stored_text_blocks, 1)


def reread(edition: Edition) -> Reread:
    """Read the stored file with today's rules and say how the book differs from it."""

    plan = plan_recut(edition)
    titles = {number: title for number, title, _role in plan.chapters}
    stored = list(edition.chapters.order_by("sequence").values_list("sequence", "title"))
    result = Reread(
        edition=edition,
        kind=SAME,
        plan=plan,
        untitled_before=sum(1 for _, title in stored if not title.strip()),
        untitled_after=sum(1 for title in titles.values() if not title.strip()),
    )
    places = _places(edition, plan)
    mapping = _same_chapters(places, plan)
    same_text = _text_is_the_same(places, plan, titles)
    if mapping is not None and same_text:
        found = dict(edition.chapters.values_list("sequence", "found_title"))
        result.names = [
            (sequence, title, titles[mapping[sequence]])
            for sequence, title in stored
            if title != titles[mapping[sequence]] and found[sequence] != titles[mapping[sequence]]
        ]
    # a chapter's name is not text the old reading lacked
    names = {" ".join(title.split())[:60] for title in titles.values()}
    new_text = len([text for text in plan.unmatched_fresh if text not in names]) / max(
        plan.fresh_text_blocks, 1
    )
    unchanged = not result.names and not plan.unmatched_stored and not plan.unmatched_fresh
    if mapping is not None and unchanged:
        return result
    if nothing_made_from(edition):
        result.kind = AFRESH
    elif mapping is not None and same_text:
        # the same paragraphs in the same chapters; a heading today's rules add is not text
        # anything was made from, and a chapter that has a title keeps it
        nameless = any(not old.strip() and new.strip() for _, old, new in result.names)
        result.kind = NAMES if nameless else SAME
    elif same_text and new_text <= NEW_TEXT_SHARE:
        result.kind = RECUT
    else:
        result.kind = TEXT
    return result


@transaction.atomic
def name_chapters(result: Reread) -> int:
    """Record the name today's rules read for each chapter the book holds without one.

    The stored title is not touched: the chapter's readings, the level's meaning check and
    the cast of characters are filed under fingerprints that take it in, and a changed title
    would put that paid work out of date. The name goes into ``Chapter.found_title``, which
    readers are shown (``publishing/chapter_names.py``), a level of the book with it. A
    chapter that has a title keeps it, whatever today's rules would call it.
    """

    book_lock.take(result.edition)

    if result.kind != NAMES:
        raise ValueError(f"{result.edition.slug} is not a book whose chapters only need names.")
    named = []
    for sequence, old, new in result.names:
        if old.strip() or not new.strip():
            continue
        Chapter.objects.filter(edition=result.edition, sequence=sequence).update(found_title=new)
        named.append([sequence, new])
    version = ingest_processor_version()
    PipelineRun.objects.create(
        edition=result.edition,
        stage=PipelineRun.Stage.INGEST,
        processor_version=version,
        status=PipelineRun.Status.SUCCEEDED,
        input_hash=result.plan.file_sha256,
        idempotency_key=f"{result.edition.id}:{result.plan.file_sha256}:named:{uuid.uuid4().hex}",
        progress=100,
        finished_at=timezone.now(),
        summary={"named": named},
    )
    return len(named)
