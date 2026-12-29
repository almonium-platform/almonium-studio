"""A level published as its first chapter; the rest is written when readers ask for it.

The owner's rule of 27 December 2026: four books with a first chapter at a level say which of
the four is wanted, for about what one whole book costs. A *sample* is an adaptation that
holds the first chapter of the story and nothing else (``Edition.sample``). It is written,
judged, mended, audited and published by the same steps as a whole level, on its own text, so
it never stands for the level of the book: the ladder, the floor and "is this level written"
leave samples out.

Of a collection it is one tale, and not always the first: a preface of the author's own or a
frame stands before the tales, and the one to give a reader is asked once (``only_chapter``). A
tale its author divided into chapters is given whole.

When the whole book is written at that level, the sample's chapter goes into it as it was
checked (``written_text``), and at its publication the book takes the sample's address
(``take_place``), so a link, a saved place and a favourite go on working.
"""

from __future__ import annotations

import uuid

from django.db import transaction

from almonium_studio.catalog.models import Chapter, Edition
from almonium_studio.sources import only_chapter

# A book of fewer chapters is written whole: one chapter of three is most of it.
LEAST_CHAPTERS = 5
# The sample is the first chapter, and the ones after it only until it has this many words: a
# chapter of one paragraph shows nobody what the book reads like.
LEAST_WORDS = 300


def story(source: Edition) -> list[list[Chapter]]:
    """The author's chapters of the story in order, each as the pieces it is stored in.

    A preface, a dedication and notes at the back are not the story. A chapter without a word
    in it (a page that only names a part) is not one either.
    """

    from almonium_studio.publishing.public_chapters import chapter_outline

    pieces = {
        chapter.sequence: chapter for chapter in source.chapters.prefetch_related("blocks").all()
    }
    chapters = [[pieces[sequence] for sequence in row] for row in chapter_outline(source)]
    return [
        chapter
        for chapter in chapters
        if chapter[0].analysis_role == Chapter.AnalysisRole.BODY and _words(chapter)
    ]


def _words(chapter: list[Chapter]) -> int:
    return sum(len(block.text.split()) for piece in chapter for block in piece.blocks.all())


def refusal(source: Edition) -> str:
    """Why no sample is made of this book, or an empty string."""

    count = len(story(source))
    if count < LEAST_CHAPTERS:
        return (
            f"{source.title} has {count} chapter(s) of story. A book of fewer than "
            f"{LEAST_CHAPTERS} is written whole."
        )
    return ""


def opening(source: Edition) -> list[list[Chapter]]:
    """The chapters a sample of this book holds.

    Nearly always one: a tale chosen from a collection may stand in several, and a first
    chapter of a few words takes the next one with it (``LEAST_WORDS``).
    """

    chapters = story(source)
    start, end = only_chapter.tale_in(only_chapter.said(source), chapters) or (0, 1)
    while end < len(chapters) and sum(map(_words, chapters[start:end])) < LEAST_WORDS:
        end += 1
    return chapters[start:end]


def chosen_title(source: Edition) -> str:
    """The name of the tale a sample would hold, where it is not simply the first chapter."""

    said = only_chapter.said(source)
    if not said or not said["collection"]:
        return ""
    chapters = story(source)
    tale = only_chapter.tale_in(said, chapters)
    return chapters[tale[0]][0].title if tale and tale != (0, 1) else ""


def holds_the_opening(edition: Edition) -> bool:
    """Whether a sample is of the chapter a sample of its book holds today."""

    held = set(edition.chapters.values_list("sequence", flat=True))
    return held == {p.sequence for chapter in opening(edition.source_edition) for p in chapter}


def samples(source: Edition, level: str | None = None) -> list[Edition]:
    """The samples written of this book, newest first; of one level where one is named."""

    from almonium_studio.levels.adaptation_quality import adaptation_target

    found = source.derived_editions.filter(
        edition_type=Edition.EditionType.ADAPTATION,
        sample=True,
        withdrawal_requested_at__isnull=True,
    ).order_by("-created_at")
    return [e for e in found if level is None or adaptation_target(e) == level]


def place(edition: Edition) -> dict | None:
    """What a reader is told about a sample: how much of the book it is, and where the original
    goes on. ``None`` for a whole edition."""

    source = edition.source_edition
    if not edition.sample or source is None:
        return None
    held = set(edition.chapters.values_list("sequence", flat=True))
    chapters = story(source)
    after = [c for c in chapters if held and c[0].sequence > max(held)]
    told = {
        "chapters": sum(chapter[0].sequence in held for chapter in chapters),
        "of": len(chapters),
        "next": after[0][0].sequence if after else None,
    }
    tale = only_chapter.tale_in(only_chapter.said(source), chapters)
    whole = chapters[slice(*tale)] if tale else []
    if held and whole and whole[0][0].sequence == min(held) and whole[-1][0].sequence in held:
        # "that was one story of this book", not "chapter 1 of 8": it may be the third. Its
        # readers are told stories, so a story in four chapters counts as one
        told["oneStory"] = True
        told["chapters"] -= len(whole) - 1
    return told


def written_text(source: Edition, level: str) -> dict[str, dict]:
    """The chapters a finished sample of the level holds, by the source's chapter and block.

    The text is taken as it stands, with what the judges and auditors had put right in it, and
    only while the source's chapter is what the sample was written from.
    """

    from almonium_studio.levels.book_adaptation import book_plan

    done = (Edition.Status.READY, Edition.Status.PUBLISHED)
    written: dict[str, dict] = {}
    # more than one where another chapter came to stand for the book
    for sample in samples(source, level):
        if sample.status not in done:
            continue
        chapters = {c.sequence: str(c.id) for c in source.chapters.all()}
        held = sorted(sample.chapters.values_list("sequence", flat=True))
        if not held or any(sequence not in chapters for sequence in held):
            continue
        ids = [chapters[sequence] for sequence in held]
        today = book_plan(source, chapter_ids=ids)["source_hash"]
        blocks = list(sample.blocks.select_related("chapter"))
        if any(
            (b.attributes.get("adaptation") or {}).get("source_revision") != today for b in blocks
        ):
            continue
        here: dict[str, dict] = {chapter_id: {} for chapter_id in ids}
        for block in blocks:
            made = block.attributes["adaptation"]
            here.setdefault(chapters[block.chapter.sequence], {})[block.block_id] = {
                "text": block.text,
                "decision": made["decision"],
                "reason": made["reason"],
                "ai_run_id": made["ai_run_id"],
            }
        written = {**here, **written}
    return written


def _step_aside(sample: Edition, slug: str) -> None:
    """The sample leaves its address and the shelf; its text stays here."""

    sample.slug = slug
    sample.status = Edition.Status.READY
    sample.keep_unpublished = True
    sample.hold_reason = Edition.HoldReason.REPLACED
    sample.hold_note = "The whole book is written at this level and has this sample's address."
    sample.save(
        update_fields=[
            "slug",
            "status",
            "keep_unpublished",
            "hold_reason",
            "hold_note",
            "updated_at",
        ]
    )


def set_aside_others(source: Edition, level: str) -> None:
    """Another chapter is to stand for the book: what is written of the old one stays here.

    A published one keeps its readers until the new one takes its address (``take_place``).
    """

    for sample in samples(source, level):
        if (
            sample.status == Edition.Status.PUBLISHED
            or sample.hold_reason == Edition.HoldReason.REPLACED
            or not sample.blocks.exists()
            or holds_the_opening(sample)
        ):
            continue
        sample.slug = f"sample-{uuid.uuid4().hex}"
        sample.keep_unpublished = True
        sample.hold_reason = Edition.HoldReason.REPLACED
        sample.hold_note = "Another chapter was chosen to stand for the book at this level."
        sample.save(
            update_fields=["slug", "keep_unpublished", "hold_reason", "hold_note", "updated_at"]
        )


@transaction.atomic
def take_place(edition: Edition) -> Edition | None:
    """Give a level, about to be published, the address of its published sample.

    A whole level, or a sample of another chapter of the same book.

    The product API knows an edition by its slug: published under the sample's, the book is the
    same row there, and every reader's place, favourite and request stays on it. Returns the
    sample that stepped aside, or ``None`` where there was none.
    """

    from almonium_studio.levels.adaptation_quality import adaptation_target

    if (
        edition.edition_type != Edition.EditionType.ADAPTATION
        or edition.literary_register == Edition.LiteraryRegister.LIGHTLY_MODERNISED
        or edition.source_edition_id is None
        or edition.status == Edition.Status.PUBLISHED
    ):
        return None
    level = adaptation_target(edition)
    sample = next(
        (
            e
            for e in samples(edition.source_edition, level)
            if e.status == Edition.Status.PUBLISHED and e.pk != edition.pk
        ),
        None,
    )
    if level is None or sample is None:
        return None
    address, freed = sample.slug, edition.slug
    # an address belongs to one edition at a time: the sample waits on one of its own
    _step_aside(sample, f"sample-{uuid.uuid4().hex}")
    if edition.sample:
        Edition.objects.filter(pk=sample.pk).update(
            hold_note="Another chapter stands for the book at this level, at this address."
        )
    edition.slug = address
    edition.save(update_fields=["slug", "updated_at"])
    Edition.objects.filter(pk=sample.pk).update(slug=freed)
    sample.slug = freed
    return sample


def make_room_for(edition_id, slug: str) -> None:
    """A whole level arrives in a bundle at an address a sample still has here."""

    sample = Edition.objects.filter(slug=slug, sample=True).exclude(pk=edition_id).first()
    if sample is not None:
        _step_aside(sample, f"sample-{uuid.uuid4().hex}")
