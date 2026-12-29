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
true: the earliest chapter that is a complete piece of its own and shows what the book is \
like. Pass over a preface, an allegory or address to the reader, a frame that only sets up the \
pieces, and a fragment; pass over a piece of more than about 8,000 words when a shorter one \
serves as well.
- only_chapter_why: the reason, in under 15 words."""

FIELDS = {
    "collection": {"type": "boolean"},
    "only_chapter": {"type": "integer"},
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
    block = first_block.get(answer["only_chapter"], "") if answer["collection"] else ""
    return {
        "collection": answer["collection"],
        "block": block,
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


def place_in(answer: dict | None, story: list[list[Chapter]]) -> int:
    """Where in the story's chapters the one a reader is given stands; the first unless said."""

    if answer and answer["collection"] and answer["block"]:
        for place, chapter in enumerate(story):
            if any(b.block_id == answer["block"] for piece in chapter for b in piece.blocks.all()):
                return place
    return 0


def _checked(source: Edition) -> PipelineRun | None:
    """The run of the source check the answer is kept on."""

    return (
        source.pipeline_runs.filter(
            stage=PipelineRun.Stage.SOURCE_CHECK, status=PipelineRun.Status.SUCCEEDED
        )
        .order_by("-created_at")
        .first()
    )


def missing(sources) -> list[Edition]:
    """Those of ``sources`` that could be given as one chapter and were not asked about it."""

    from almonium_studio.levels import samples
    from almonium_studio.sources import source_check

    return [
        source
        for source in sources
        if source_check.applies(source)
        and _checked(source) is not None
        and said(source) is None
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
    answered = outside_calls.ask(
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
