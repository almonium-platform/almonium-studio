"""Ask a model once where a book's own text starts and ends, before anything is made from it.

A source file brings more than the author's text: title pages, an editor's introduction, notes,
advertisements, captions. Rules caught the kinds they had seen; the rest was levelled,
translated and paid for with the book, and found by a reader (22 December 2026: a school
edition's vocabulary in a Spanish novel, a friend's afterword in a German one).

The model sees every chapter's title, length, opening and ending, every block of the first and
last chapters and every short line below a picture, never the whole book. What it is sure of is
taken out in place (``text_cleanup``), what it doubts becomes a review item, and the chapters
before and after the story are marked as the matter around it. A production waits
for this before it reads or writes anything.

Since 26 December 2026 it also says whether the chapters are the book's own division. The
question rode in on the outline the model already reads. An answer given before that day has
no word on it and is taken as it stands: a book is asked once per text (``latest`` finds its
check by the text's hash, never by the wording of the question), so no checked book is asked
again for the new question.

Since 29 December 2026 it names the one chapter to give a reader who gets only one
(``only_chapter``), in the same way; the books checked before were asked that alone.
"""

from __future__ import annotations

import json
import logging
import uuid
from datetime import timedelta
from itertools import pairwise

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from almonium_studio.ai import gateway, tiers
from almonium_studio.catalog.front_matter import Story
from almonium_studio.catalog.models import ContentBlock, Edition, PipelineRun, QAWarning, Work
from almonium_studio.jobs import outbox
from almonium_studio.jobs.causes import StillRunning
from almonium_studio.sources import only_chapter, repeats
from almonium_studio.sources.text_cleanup import Cleaning, clean

logger = logging.getLogger(__name__)

# Part of the name a check that has not answered yet is found by (``queue_check``). It did
# not change with the question about the chapters (26 December 2026): a check queued under
# the old name would have been queued, and asked, a second time under a new one.
VERSION = "source-check-v2"
ACTIVE = (PipelineRun.Status.QUEUED, PipelineRun.Status.RUNNING)
STALL = timedelta(minutes=30)
WARNING_CODE = "source_not_the_authors"
# Once the model has said where the story starts and ends, a book with less than this share of
# its text in story chapters, or none, was not read right: the smallest of 154 books checked by
# 26 December 2026 had 69%. Nothing is made from it until someone has looked.
STORY_WARNING = "story_not_found"
# The file is not the book: the model found the work in it more than once (several editions on
# one Wikisource page: Толстый и тонкий four times), or most of it missing (Вечера на хуторе
# близ Диканьки: two prefaces and no story). Another text of the book is fetched in its place
# where there is one (tasks.replace_source_text).
NOT_WHOLE_WARNING = "source_not_whole"
# The chapters are not the book's own division, the model says: a novel in one chapter, thirty
# "chapters" of a few lines, names that are no chapter names. The text is the book's, so it
# goes to the shelf; nothing is paid for on it until the chapters are right or someone has
# said they are (26 December 2026: two ELTeC novels came in as one and three chapters, and
# were found by a person who happened to look).
CHAPTERS_WARNING = "chapters_doubted"
MIN_STORY_SHARE = 0.50
# What a model alone may take out of a book: more than this share of its words, or a longer
# stretch than this inside the story, is for a person to decide.
MAX_SHARE = 0.10
MAX_INSIDE_WORDS = 80

RULES = f"""You check the text of a public-domain book before people learning its language read \
it. The text came from a digitised file. A splitter cut it into chapters; you see every \
chapter's title, word count, and its opening and closing blocks, each block with its id. "…" \
marks text left out. The first and last chapters show every block, those in their middle by \
their first words only. A line marked "after a picture" stands directly below an illustration: \
it is a caption, and so debris, if it names the picture or repeats a line of the story, and it \
is the author's if the story runs on through it.

Find where the author's own text starts and ends, and what in the file is not the author's text.

Answer:
- story_start, story_end: the ids of the first and last block of the work itself (its narrative, \
or in a collection the first story's title through the last story). A chapter title belongs to \
the work, and so does the work's own title when it stands directly above its first line, and a \
closing word such as "THE END". A preface, dedication or epigraph by the author stands before \
the start, and is listed in author_matter.
- author_matter: the author's own text around the work: preface, dedication, epigraph, \
afterword, the author's own notes. Name the chapter and its first and last block.
- foreign: everything that is not the author's text. Give the chapter, first and last block, and \
one kind:
  editor: an introduction, biography, note, footnotes, glossary or vocabulary, or afterword \
written by someone else
  publisher: title page, imprint, copyright, printer, price, dedication by a publisher, \
advertisements, lists of the publisher's books
  digitiser: transcriber's notes, credits, encoding or licence text
  navigation: table of contents, list of illustrations, index
  other_work: a text that belongs to another work
  debris: page numbers, running heads, line numbers, captions, stray markup or scanning damage. \
One item with the count you see is enough for a repeated pattern.
  whole is true when every word of the blocks first to last is foreign and they can go as they \
stand. It is false when they also hold words of the author, such as a story paragraph with an \
editor's note or a caption inside it.
- misplaced: a block that opens or closes a chapter but belongs to the neighbouring one (a \
heading or "PART TWO" left at the end of the chapter before).
Use what you know of the book: who wrote the preface, whether the notes are the author's. Name \
the writer if you know. If you cannot tell whether a text is the author's, list it in foreign \
with sure=false and say why in the note. Do not list ordinary story text, and do not comment on \
spelling. A title page is publisher matter even when it carries only the title and the author's \
name. If something is missing or out of order in the book, say it in problems, otherwise leave \
problems empty. Keep notes under 20 words.
- repeated: true when the work, or most of it, stands in the file more than once: two editions \
of it, the same text in an old and a modern spelling. A passage or a chapter opening printed \
twice does not make it true.
- incomplete: true when most of the work is not in the file: only prefaces or a contents list \
without the texts, a collection without its stories. A missing dedication, epigraph, part \
heading, note or single story does not make it true, and neither does a work its author left \
unfinished.
- chapters_plausible: false when the chapters you were shown cannot be this book's own \
division: a long novel as one chapter or two, dozens of "chapters" of a few lines each where \
the book has none such, chapter titles that are plainly no chapter titles (a sentence of the \
story, a page number, a name from a dialogue, the publisher's line), a known book with far \
more or far fewer chapters than it has. Leave it true for a short story or a novella in one \
piece, a book in a few parts, a collection of many short tales, poems, letters, aphorisms or \
diary entries, a play in acts or scenes, chapters without titles, and chapters marked "(the \
chapter before goes on)": those were cut by length in a text its author did not divide. Leave \
it true when you are not sure.
- chapters_note: when chapters_plausible is false, what is wrong, in under 20 words; \
otherwise empty.
{only_chapter.QUESTION}"""


def _object(**properties) -> dict:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": list(properties),
        "properties": properties,
    }


_TEXT, _NUMBER, _YES_NO = {"type": "string"}, {"type": "integer"}, {"type": "boolean"}
_SPAN = {"chapter": _NUMBER, "first": _TEXT, "last": _TEXT, "note": _TEXT}
KINDS = ("editor", "publisher", "digitiser", "navigation", "other_work", "debris")
SCHEMA = _object(
    story_start=_TEXT,
    story_end=_TEXT,
    author_matter={"type": "array", "items": _object(**_SPAN)},
    foreign={
        "type": "array",
        "items": _object(
            **_SPAN, kind={"type": "string", "enum": list(KINDS)}, sure=_YES_NO, whole=_YES_NO
        ),
    },
    misplaced={"type": "array", "items": _object(block=_TEXT, belongs_to_chapter=_NUMBER)},
    problems={"type": "array", "items": _TEXT},
    repeated=_YES_NO,
    incomplete=_YES_NO,
    chapters_plausible=_YES_NO,
    chapters_note=_TEXT,
    **only_chapter.FIELDS,
)


def _short(text: str, size: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= size else text[:size].rstrip() + "…"


# How much of a block each part of the outline shows, in characters.
EDGE_SIZE, MIDDLE_SIZE, SIZE = 240, 60, 110
# A line this short below a picture may be its caption.
CAPTION_WORDS = 45


def outline(edition: Edition) -> str:
    """The book as the model sees it.

    A contents list, an advertisement or a transcriber's list starts wherever it starts, so of
    the first and last chapters every block is shown. Hiding their middle left the first half
    of such lists in seven books, below answers that said they could not see it. A caption can
    stand anywhere in the book, so every short line below a picture is shown too.
    """

    lines = [
        f"BOOK: {edition.title} — {edition.author} — language: {edition.language} — "
        f"first published: {edition.work.publication_year or 'unknown'}"
    ]
    chapters = list(edition.chapters.order_by("sequence").prefetch_related("blocks"))
    for index, chapter in enumerate(chapters):
        ordered = sorted(chapter.blocks.all(), key=lambda block: block.sequence)
        captions = {
            block.block_id
            for before, block in pairwise(ordered)
            if before.block_type == ContentBlock.BlockType.IMAGE
            and 0 < len(block.text.split()) <= CAPTION_WORDS
        }
        blocks = [block for block in ordered if block.text.strip()]
        edge = index < 3 or index >= len(chapters) - 3
        head, tail = (14, 8) if edge else (4, 3)
        lines.append(
            f"\n== chapter {chapter.sequence} | title: {chapter.title or '(none)'} | "
            f"{sum(len(block.text.split()) for block in blocks)} words | {len(blocks)} blocks"
            + (" | (the chapter before goes on)" if chapter.continues else "")
        )
        left_out = False
        for place, block in enumerate(blocks):
            caption = block.block_id in captions
            middle = head <= place < len(blocks) - tail
            if middle and not (edge or caption):
                left_out = True
                continue
            if left_out:
                lines.append("…")
                left_out = False
            size = (EDGE_SIZE if edge else SIZE) if caption or not middle else MIDDLE_SIZE
            mark = " (after a picture)" if caption else ""
            lines.append(f"[{block.block_id}]{mark} {_short(block.text, size)}")
    return "\n".join(lines)


def _request(edition: Edition) -> dict:
    return {
        "seat": settings.SOURCE_CHECK_SEAT,
        "purpose": "source_check",
        "caller": "source-check",
        "instructions": RULES,
        "input": outline(edition),
        "schema": SCHEMA,
    }


class _Places:
    """The original's blocks in reading order, to turn an answer's ids into blocks."""

    def __init__(self, edition: Edition):
        rows = list(
            edition.blocks.order_by("chapter__sequence", "sequence").values_list(
                "block_id", "chapter__sequence", "text"
            )
        )
        self.ids = [row[0] for row in rows]
        self.chapter = [row[1] for row in rows]
        self.words = [len(row[2].split()) for row in rows]
        self.index = {block_id: place for place, block_id in enumerate(self.ids)}

    def span(self, item: dict) -> range | None:
        first, last = self.index.get(item["first"]), self.index.get(item["last"])
        return None if first is None or last is None or last < first else range(first, last + 1)

    def count(self, span) -> int:
        return sum(self.words[place] for place in span)


def decide(edition: Edition, answer: dict) -> tuple[Cleaning, list[dict]]:
    """What to do about an answer: the clean-up it is sure enough for, and what it leaves open."""

    places = _Places(edition)
    start, end = places.index.get(answer["story_start"]), places.index.get(answer["story_end"])
    if start is None or end is None or end < start:
        return Cleaning(reason="source_check"), [
            {"note": "The check could not say where the story starts and ends.", "kind": "problem"}
        ]
    remove: set[int] = set()
    unsure: list[dict] = []
    sure: list[tuple[dict, range]] = []
    protected = {place for item in answer["author_matter"] for place in places.span(item) or ()} | {
        start,
        end,
    }
    for item in answer["foreign"]:
        span = places.span(item)
        if span is None:
            continue
        inside = span[0] <= end and span[-1] >= start
        if item["kind"] == "debris" and not item["whole"]:
            continue  # a mark inside a paragraph: the rules of ingest.text_marks take those out
        if (
            item["sure"]
            and item["whole"]
            and not protected & set(span)
            and not (inside and places.count(span) > MAX_INSIDE_WORDS)
        ):
            sure.append((item, span))
        else:
            unsure.append(item)
    # No model alone takes more than MAX_SHARE of a book's words out: an introduction as long
    # as that may be the author's after all. The smallest go first, and what would pass the
    # share is left open. Until 24 December 2026 one long item kept everything in the book,
    # the title page and the captions with it, and all of it waited for a person.
    limit = MAX_SHARE * sum(places.words)
    for item, span in sorted(sure, key=lambda found: places.count(found[1])):
        if places.count(remove | set(span)) > limit:
            unsure.append(item)
        else:
            remove.update(span)
    unsure = [item for item in unsure if not set(places.span(item)) <= remove]
    story = Story(answer["story_start"], answer["story_end"])
    roles = story.roles(dict(zip(places.ids, places.chapter, strict=True)), set(places.chapter))
    cleaning = Cleaning(
        reason="source_check", remove={places.ids[place] for place in remove}, roles=roles
    )
    return cleaning, unsure


def applies(edition: Edition) -> bool:
    """Whether the check is for this edition, and this environment has the plan it asks."""

    if (
        edition.edition_type != Edition.EditionType.ORIGINAL
        or edition.source_edition_id
        or edition.work.visibility != Work.Visibility.PUBLIC
        or not settings.SOURCE_CHECK_SEAT.strip()
    ):
        return False
    # Capacity is checked only by the worker. A full plan still owes this book a check.
    return any(
        seat.on_plan and not gateway.unavailable(seat)
        for seat in map(gateway.route, tiers.lines(settings.SOURCE_CHECK_SEAT))
    )


def latest(edition: Edition) -> PipelineRun | None:
    """The check of the edition's text as it stands, or None if it has not been asked for.

    A re-ingest brings a new text and is checked again; a clean-up moves the check along.
    """

    from almonium_studio.catalog.content_hashes import _edition_content_hash

    return edition.pipeline_runs.filter(
        stage=PipelineRun.Stage.SOURCE_CHECK, input_hash=_edition_content_hash(edition)
    ).first()


def queue_check(edition: Edition) -> PipelineRun:
    """Queue the check, once per text; one that failed or went quiet starts over."""

    from almonium_studio.catalog.content_hashes import _edition_content_hash
    from almonium_studio.sources.tasks import check_source_text

    digest = _edition_content_hash(edition)
    with transaction.atomic():
        run, created = PipelineRun.objects.get_or_create(
            idempotency_key=f"{edition.pk}:{digest}:source-check:{VERSION}",
            defaults={
                "edition": edition,
                "stage": PipelineRun.Stage.SOURCE_CHECK,
                "processor_version": VERSION,
                "input_hash": digest,
            },
        )
        if not created:
            if run.status in ACTIVE and run.updated_at > timezone.now() - STALL:
                return run
            run.status, run.error = PipelineRun.Status.QUEUED, ""
            run.save(update_fields=["status", "error", "updated_at"])
        outbox.enqueue(check_source_text, str(run.pk))
    return run


def waits_for() -> str:
    """The plan a held check waits for (``spending/plan_health.py``)."""

    from almonium_studio.spending.plan_health import plan_of_seat

    # A tier waits on the clock so either provider can take it on the next pass.
    lines = tiers.lines(settings.SOURCE_CHECK_SEAT)
    return plan_of_seat(gateway.route(lines[0])) if len(lines) == 1 else ""


@transaction.atomic
def strip_repeats(run: PipelineRun) -> None:
    """Take second copies of the text out before the model is asked, and move the run along.

    The import does it for a new book; this is for one that came before the rule, or whose
    other jobs were changing it at the time. Where the clean-up is refused the model sees the
    book as it is and says that it stands there twice. An answer kept from an earlier check
    of the same run speaks of the text with its copies, so it goes with them.
    """

    from almonium_studio.catalog.content_hashes import _edition_content_hash

    try:
        with transaction.atomic():
            gone = repeats.strip(run.edition, but=run)
    except StillRunning:
        raise
    except ValueError:
        logger.exception("%s: its second copies could not be taken out.", run.edition.slug)
        return
    if not gone:
        return
    run.edition = Edition.objects.select_related("work").get(pk=run.edition_id)
    run.input_hash = _edition_content_hash(run.edition)
    key = f"{run.edition_id}:{run.input_hash}:source-check:{VERSION}"
    if not PipelineRun.objects.filter(idempotency_key=key).exclude(pk=run.pk).exists():
        run.idempotency_key = key
    kept = {name: value for name, value in run.summary.items() if name != "answer"}
    run.summary = {**kept, "copies_removed": gone}
    run.save(update_fields=["input_hash", "idempotency_key", "summary", "updated_at"])


def ask(run: PipelineRun) -> dict | None:
    """The model's answer for the run's text, or None while the plan cannot be asked."""

    from almonium_studio.spending import outside_calls

    if run.summary.get("answer"):
        return run.summary["answer"]
    said = outside_calls.ask_for_job(_request(run.edition), pipeline_run=run)
    if said["status"] == "held":
        return None
    if said["status"] != "completed":
        raise RuntimeError(said.get("error") or "The source check got no answer.")
    answer = json.loads(said["text"])
    run.summary = {**run.summary, "answer": answer}
    run.save(update_fields=["summary", "updated_at"])
    return answer


@transaction.atomic
def act(run: PipelineRun, answer: dict) -> None:
    """Do what the answer says to the book, and leave what it doubts to a person."""

    from almonium_studio.catalog.content_hashes import _edition_content_hash

    edition = Edition.objects.select_related("work").get(pk=run.edition_id)
    places = _Places(edition)  # as the model was shown them
    # A file that is not the book is replaced, or waits for a person: nothing in it is trimmed.
    # (A trim that a published book refuses would otherwise fail the run before it said so.)
    whole = not (answer.get("repeated") or answer.get("incomplete"))
    cleaning, unsure = decide(edition, answer) if whole else (Cleaning(reason="not the book"), [])
    if whole:
        clean(edition, cleaning, apply=True, but=run)
        edition.refresh_from_db()
    for item in unsure:
        block = edition.blocks.filter(block_id=item.get("first")).first()
        QAWarning.objects.create(
            edition=edition,
            pipeline_run=run,
            block=block,
            code=WARNING_CODE,
            severity=QAWarning.Severity.WARNING,
            message=(
                f"Perhaps not the author's text ({item['kind']}): "
                + (f"{item['first']} to {item['last']}. " if item.get("first") else "")
                + item["note"]
            )[:2000],
        )
    run.status, run.progress = PipelineRun.Status.SUCCEEDED, 100
    run.finished_at = timezone.now()
    run.input_hash = _edition_content_hash(edition)
    run.idempotency_key = f"{edition.pk}:{run.input_hash}:source-check:{uuid.uuid4().hex[:8]}"
    run.summary = {
        **run.summary,
        "removed": sorted(cleaning.remove),
        # by paragraph, so that it holds when the chapters are numbered or cut anew
        **(
            {"story": {"start": answer["story_start"], "end": answer["story_end"]}}
            if cleaning.roles
            else {}
        ),
        **_only_chapter(places, cleaning, answer),
        "unsure": len(unsure),
        "problems": answer["problems"],
    }
    run.save()
    lost = _story_lost(edition, run)
    not_whole = _not_whole(edition, run, answer)
    doubted = _chapters_doubted(edition, run, answer)
    if (unsure or lost or not_whole or doubted) and edition.status == Edition.Status.READY:
        Edition.objects.filter(pk=edition.pk).update(status=Edition.Status.REVIEW)
    if lost or not_whole or doubted:
        from almonium_studio.sources import import_faults

        import_faults.look_for_patterns()


def _only_chapter(places: _Places, cleaning: Cleaning, answer: dict) -> dict:
    """The chapter the answer names, by its first paragraph that stays in the book."""

    if not cleaning.roles:
        return {}
    first: dict[int, str] = {}
    for block_id, chapter, words in zip(places.ids, places.chapter, places.words, strict=True):
        if words and block_id not in cleaning.remove:
            first.setdefault(chapter, block_id)
    kept = only_chapter.kept(answer, first)
    return {} if kept is None else {"only_chapter": kept}


def _not_whole(edition: Edition, run: PipelineRun, answer: dict) -> bool:
    """Say that the file is not the book, and have another text of it fetched in its place."""

    edition.warnings.filter(code=NOT_WHOLE_WARNING, resolved_at=None).delete()
    what = [
        said
        for key, said in (
            ("repeated", "holds the work more than once"),
            ("incomplete", "lacks most of the work"),
        )
        if answer.get(key)
    ]
    if not what and (twice := repeats.find_in(edition).left_over) > repeats.LEFT_OVER:
        what = [f"prints {twice:.0%} of its text twice"]
    if not what:
        return False
    message = (f"The file {' and '.join(what)}. " + " ".join(answer.get("problems") or [])).strip()[
        :2000
    ]
    QAWarning.objects.create(
        edition=edition,
        pipeline_run=run,
        code=NOT_WHOLE_WARNING,
        severity=QAWarning.Severity.WARNING,
        message=message,
    )
    logger.error("%s: %s", edition.slug, message)
    from almonium_studio.sources.tasks import replace_source_text

    outbox.enqueue(replace_source_text, str(edition.pk))
    return True


def _chapters_doubted(edition: Edition, run: PipelineRun, answer: dict) -> bool:
    """Write it on the book when the model says its chapters are not the book's own division.

    An answer from before the question was asked has no word on it and says nothing here.
    """

    edition.warnings.filter(code=CHAPTERS_WARNING, resolved_at=None).delete()
    if answer.get("chapters_plausible", True):
        return False
    chapters = edition.chapters.count()
    QAWarning.objects.create(
        edition=edition,
        pipeline_run=run,
        code=CHAPTERS_WARNING,
        severity=QAWarning.Severity.WARNING,
        message=(
            f"The {chapters} chapter(s) are perhaps not the book's own division: "
            f"{(answer.get('chapters_note') or 'the check gave no reason').strip()} The text "
            "is the book's and may stand on the shelf; no level, translation, level reading, "
            "summary or pitch is made until the chapters are cut right (recut_source) or this "
            "is marked as resolved."
        )[:2000],
    )
    return True


def chapters_cut_again(edition: Edition) -> int:
    """The book's chapters were cut anew: what was doubted about the old ones goes."""

    return edition.warnings.filter(code=CHAPTERS_WARNING, resolved_at=None).delete()[0]


def story_share(edition: Edition) -> float | None:
    """The share of the edition's text that stands in chapters marked as the story."""

    from django.db.models import Sum
    from django.db.models.functions import Length

    from almonium_studio.sources.source_shape import story_share as share

    sizes = dict(
        edition.blocks.exclude(block_type__in=("heading", "image", "separator"))
        .values_list("chapter__analysis_role")
        .annotate(chars=Sum(Length("text")))
    )
    return share(sizes.get("body", 0), sum(sizes.values()))


def _story_lost(edition: Edition, run: PipelineRun) -> bool:
    """Say it, loudly, when the chapters marked as the story are a small part of the book."""

    share = story_share(edition)
    edition.warnings.filter(code=STORY_WARNING, resolved_at=None).delete()
    if share is None or share >= MIN_STORY_SHARE:
        return False
    message = (
        f"The chapters marked as the story hold {share:.0%} of the text, where a book has at "
        f"least {MIN_STORY_SHARE:.0%}. The chapters were cut or marked wrong; nothing is made "
        "from this book until they are right (chapter_roles, recut_source)."
    )
    QAWarning.objects.create(
        edition=edition,
        pipeline_run=run,
        code=STORY_WARNING,
        severity=QAWarning.Severity.WARNING,
        message=message,
    )
    logger.error("%s: %s", edition.slug, message)
    return True


def unsound(edition: Edition) -> str:
    """Why nothing is paid for on this text as it stands, or an empty string.

    The file is not the book, its story was not found, it cannot be read as one, or its
    chapters are perhaps not the book's own. A level reading, a summary and a pitch ask this
    first (26 December 2026: judges read and summaries were written on Russian books that
    held their text two to four times, after this check had said so). A doubt about one
    passage is not this: it holds a production (``open_question``) and nothing else.
    """

    found = edition.warnings.filter(code__in=unsound_codes(), resolved_at=None).first()
    return found.message if found else ""


def unsound_codes() -> tuple[str, ...]:
    """The notes that say nothing is paid for on a text as it stands."""

    from almonium_studio.sources.source_shape import UNREADABLE_WARNING

    return (NOT_WHOLE_WARNING, STORY_WARNING, UNREADABLE_WARNING, CHAPTERS_WARNING)


def being_read(edition: Edition) -> bool:
    """Whether the check of this edition is queued or running, and has not gone quiet."""

    return edition.pipeline_runs.filter(
        stage=PipelineRun.Stage.SOURCE_CHECK,
        status__in=ACTIVE,
        updated_at__gt=timezone.now() - STALL,
    ).exists()


def open_question(edition: Edition) -> str:
    """What the check left for a person, or an empty string once it is settled."""

    items = edition.warnings.filter(
        code__in=(WARNING_CODE, STORY_WARNING, NOT_WHOLE_WARNING, CHAPTERS_WARNING),
        resolved_at=None,
    )
    return " ".join(items.values_list("message", flat=True))
