"""If a reader gets only one chapter of a book, which one?

A level can be published as one chapter alone (``levels/samples.py``). Of a novel that is the
first. A collection of tales is another matter: Hauff's *Märchen-Almanach* opens with his own
allegory about the queen of fantasy and then with the frame its tales are told in, all of it
the author's and rightly marked as the story, and none of it a tale to win a reader with
(the owner, 29 December 2026: "use Kalif Storch as the first chapter instead").

The source check asks it of every new book, among its other questions. ``ask`` asks it alone,
of a book checked before that day, over a much shorter outline. The answer is kept on the
check's run by paragraph (``summary["only_chapter"]``), as where the story starts is, so it
holds when chapters are numbered or cut anew. Only a collection can open anywhere but at its
first chapter: whatever the model names for a novel, its reader starts at the start.

A tale its author divided is given whole: "The Lady with the Dog" is four chapters of its book,
and until the question asked where the piece ends, the title story of a collection was passed
over for one that fits in a chapter.
"""

from __future__ import annotations

import json

from django.conf import settings

from almonium_studio.catalog.models import Chapter, Edition, PipelineRun

QUESTION = """- collection: true when the book is made of separate pieces that are each complete \
and can be read alone: tales, short stories, fables, essays, poems, also when a frame story \
holds them together. False for a novel, a novella, a play, a memoir or any book told in order, \
also when its chapters have names of their own or are episodes about the same people.
- only_chapter: if a reader is given one chapter of this book and no more, which one? The \
number of the chapter. When collection is false: the first chapter of the story. When it is \
true: the chapter that begins the earliest complete piece that shows what the book is like. A \
piece may stand in several chapters, because its author divided it: a tale's name over the \
first, then "II", "III" and so on. It is as good a choice as a piece in one chapter. Pass over \
a preface, an allegory or address to the reader, a frame that only sets up the pieces, and a \
fragment; pass over a piece of more than about 8,000 words, all its chapters together, when a \
shorter one serves as well.
- only_chapter_last: the last chapter of that same piece. The same number as only_chapter when \
the piece is one chapter, and when collection is false.
- only_chapter_why: the reason, in under 15 words."""

FIELDS = {
    "collection": {"type": "boolean"},
    "only_chapter": {"type": "integer"},
    "only_chapter_last": {"type": "integer"},
    "only_chapter_why": {"type": "string"},
}

RULES = f"""You choose what a reader is shown first of a public-domain book. You see its \
chapters in order, each with its number, title, word count, opening and ending. "…" marks text \
left out. Use what you know of the book as well.

Answer:
{QUESTION}"""

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": list(FIELDS),
    "properties": FIELDS,
}

OPENING, ENDING = 400, 200
# A piece in several chapters is given whole up to this many words. The question asks for about
# 8,000; this is where an answer that ran on into the next tale, or took a novel for one, stops.
LONGEST_TALE = 12_000


def outline(source: Edition, story: list[list[Chapter]]) -> str:
    """The story's chapters by their openings: a few hundred characters each."""

    lines = [
        f"BOOK: {source.title} — {source.author} — language: {source.language} — "
        f"first published: {source.work.publication_year or 'unknown'}"
    ]
    for chapter in story:
        text = " ".join(
            " ".join(block.text.split())
            for piece in chapter
            for block in sorted(piece.blocks.all(), key=lambda block: block.sequence)
            if block.text.strip()
        )
        shown = (
            text
            if len(text) <= OPENING + ENDING
            else f"{text[:OPENING].rstrip()} … {text[-ENDING:].lstrip()}"
        )
        lines.append(
            f"\n== chapter {chapter[0].sequence} | title: {chapter[0].title or '(none)'} | "
            f"{len(text.split())} words\n{shown}"
        )
    return "\n".join(lines)


def kept(answer: dict, first_block: dict[int, str]) -> dict | None:
    """An answer as it is stored: the chapter by its first paragraph.

    ``None`` for an answer without the question (a check from before it was asked).
    """

    if "collection" not in answer:
        return None
    begins, ends = answer["only_chapter"], answer.get("only_chapter_last", 0)
    block = first_block.get(begins, "") if answer["collection"] else ""
    last = first_block.get(ends, "") if block and ends > begins else ""
    if ends > begins and not last:
        block = ""  # a piece without its end is no whole piece
    return {
        "collection": answer["collection"],
        "block": block,
        # the chapter the piece ends with, by its first paragraph too; empty where it is one
        "last": last,
        "why": answer["only_chapter_why"][:300],
    }


def said(source: Edition) -> dict | None:
    """What was answered of this original, or ``None`` while it has not been asked."""

    run = (
        source.pipeline_runs.filter(
            stage=PipelineRun.Stage.SOURCE_CHECK,
            status=PipelineRun.Status.SUCCEEDED,
            summary__has_key="only_chapter",
        )
        .order_by("-created_at")
        .first()
    )
    return run.summary["only_chapter"] if run else None


def tale_in(answer: dict | None, story: list[list[Chapter]]) -> tuple[int, int] | None:
    """Where in the story's chapters the piece chosen from a collection stands: from, up to.

    ``None`` where the reader starts at the start: a book told in order, a piece that is gone
    from the book, and one in several chapters that is too long to give away.
    """

    if not (answer and answer["collection"] and answer["block"]):
        return None
    start = _with_block(answer["block"], story)
    end = _with_block(answer["last"], story) if answer.get("last") else start
    if start is None or end is None or end < start:
        return None
    words = sum(
        len(block.text.split())
        for chapter in story[start : end + 1]
        for piece in chapter
        for block in piece.blocks.all()
    )
    return None if end > start and words > LONGEST_TALE else (start, end + 1)


def _with_block(block_id: str, story: list[list[Chapter]]) -> int | None:
    for place, chapter in enumerate(story):
        if any(b.block_id == block_id for piece in chapter for b in piece.blocks.all()):
            return place
    return None


def _checked(source: Edition) -> PipelineRun | None:
    """The run of the source check the answer is kept on."""

    return (
        source.pipeline_runs.filter(
            stage=PipelineRun.Stage.SOURCE_CHECK, status=PipelineRun.Status.SUCCEEDED
        )
        .order_by("-created_at")
        .first()
    )


def missing(sources, *, again: bool = False) -> list[Edition]:
    """Those of ``sources`` that could be given as one chapter and were not asked about it.

    ``again`` takes those that were asked too.
    """

    from almonium_studio.levels import samples
    from almonium_studio.sources import source_check

    return [
        source
        for source in sources
        if source_check.applies(source)
        and _checked(source) is not None
        and (again or said(source) is None)
        and not samples.refusal(source)
    ]


def ask(source: Edition) -> dict | None:
    """Ask the one question of a book checked before it was part of the check.

    The answer as it is kept, or ``None`` while the plan cannot be asked.
    """

    from almonium_studio.levels import samples
    from almonium_studio.spending import outside_calls

    run = _checked(source)
    if run is None:
        raise ValueError(f"{source.slug} has no finished source check; the check will ask it.")
    story = samples.story(source)
    answered = outside_calls.ask_for_job(
        {
            "seat": settings.SOURCE_CHECK_SEAT,
            "purpose": "only_chapter",
            "caller": "only-chapter",
            "instructions": RULES,
            "input": outline(source, story),
            "schema": SCHEMA,
        },
        pipeline_run=run,
    )
    if answered["status"] == "held":
        return None
    if answered["status"] != "completed":
        raise RuntimeError(answered.get("error") or "The question got no answer.")
    first = {
        chapter[0].sequence: min(
            (block for block in chapter[0].blocks.all() if block.text.strip()),
            key=lambda block: block.sequence,
        ).block_id
        for chapter in story
        if any(block.text.strip() for block in chapter[0].blocks.all())
    }
    answer = kept(json.loads(answered["text"]), first)
    run.refresh_from_db(fields=["summary"])
    run.summary = {**run.summary, "only_chapter": answer}
    run.save(update_fields=["summary", "updated_at"])
    return answer
