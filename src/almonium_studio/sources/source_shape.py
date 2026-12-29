"""The shape of a source as ingest would cut it, judged without storing or spending a cent.

Wrong splits show up only at scale: on 24 October 2026, 12 of 86 ingested originals had three
body chapters or fewer, one of them A Christmas Carol in two pieces of which one was 91% of the
book, and 18 counted the Gutenberg preamble as a body chapter. Every one of these is visible in
the chapter sizes and titles before any judge reads a word. ``measure`` takes an ingest's
artifact and ``judge`` says whether the shape is sound; the shake-down command runs both over
books it never keeps, and an ingest can ask the same of what it is about to store.

One shape is worse than a wrong cut. A file made from a plain-text transcription can hold
every line of the print as a paragraph of its own: Gutenberg's Sklepy cynamonowe (8119) came in
as 2,460 paragraphs of 69 characters, one in twenty of them ending a sentence. It was published
so, and a level probe was paid for on fragments no writer could restructure. Nothing downstream
can mend it, so ``unreadable`` says it in a sentence and the download refuses the file, taking
the next library's text where the request named one.

The same lines can come in as verse. Gutenberg's Os Maias (40409) has no paragraph element:
two line breaks part its paragraphs, and inside one every line of the 1888 print is a line of
the file. It was read as 4,572 stanzas, 86% of the novel, and published so; a level may not
rewrite verse, so none could be written. The reader of the file was taught that markup, and a
novel that still comes out as verse is ``unreadable`` too.

And a file can hold no book at all. On 25 December 2026 two came in from Wikisource with a
title page and nothing else: Perrault's tales in the 1842 Curmer edition, whose pages are
engravings, text included (54 words: a note and the list of tales), and a page listing the
editions of Verga's Vita dei campi (133 words). Both were published and stood on the shelf
for hours until someone noticed. The smallest real book the library held that day, The Tale
of Peter Rabbit, has 4,981 characters; a text under ``MIN_BOOK_CHARS`` is ``unreadable``.
"""

from __future__ import annotations

import re
import statistics
from typing import Any

from almonium_studio.catalog.front_matter import chapter_roles, prose_words
from almonium_studio.ingest.common import further_pieces
from almonium_studio.models import BlockType, BookArtifact

# A book this long cut into this few pieces was not cut at its chapters.
LONG_BOOK_CHARS = 60_000
FEW_CHAPTERS = 2  # Die Verwandlung and Heart of Darkness are three parts, rightly
# One body chapter holding this share of the body text, among several, is a missed heading.
LOPSIDED_SHARE = 0.40
# A body chapter shorter than this is a heading that caught little text; a few are a book's
# own short sections (Zarathustra's aphorisms), this share of them is a cut gone wrong.
TINY_CHAPTER_CHARS = 400
TINY_CHAPTER_SHARE = 0.25
# A story that is less than this share of the text was marked wrong: of the books a model had
# read for where their story starts and ends by 26 December 2026, the smallest was 69% (Le
# Dernier Jour d'un condamné, with Hugo's long preface). Guessed from titles, Mumu came out
# at 0% (the story untitled, its editor's notes the one "chapter") and Just So Stories at 46%.
STORY_SHARE = 0.60
# Nameless chapters of nearly one length are our own cuts, which must say so
# (``Chapter.continues``): authors do not write by the page. This many of them, of at least
# this length, and this share within a tenth of the middle one.
PIECES_LEAST = 3
PIECE_CHARS = 8_000
PIECES_EVEN_SHARE = 0.6
# Less text than this is a title page, a list of editions or a book of pictures, not a book.
MIN_BOOK_CHARS = 2_000
# Prose whose paragraphs are the lines of the print: enough of them to tell, none longer than
# a line and a bit, and hardly one ending where a sentence does. Verse set a line to a
# paragraph ends its lines on punctuation far more often than this; real prose nearly always.
# A paragraph longer than this is a chapter that lost its paragraph breaks. Of 242 originals
# on the shelf on 26 December 2026 the longest real one had 29,823 characters (Der Prozess);
# Герой нашего времени came from Wikisource with whole chapters as one paragraph, the longest
# 137,500 characters, and was published so. No reader, judge or writer can do anything with it.
GIANT_PARAGRAPH_CHARS = 60_000
WRAPPED_MIN_PARAGRAPHS = 200
WRAPPED_LONG_PARAGRAPH_CHARS = 100
WRAPPED_SENTENCE_END_SHARE = 0.25
_SENTENCE_END = re.compile(r"[.!?…:][\s\"'“”‘’»«›‹)\]*_]*$")
# Prose set as verse: this share of the body's words in verse, enough lines to tell, and the
# lines broken where the print ran out, not where a poet ended them. Of the verse the library
# holds, 71% to 84% of the lines end on punctuation and at most 8% start in lower case (The
# Jungle Book, both Alice books); of Os Maias 33% and 74%. A poem of run-on lines keeps its
# capitals, one in lower case keeps its line ends, so both must fail before a book is refused.
VERSE_PROSE_WORD_SHARE = 0.30
VERSE_PROSE_MIN_LINES = 200
VERSE_LINE_END_SHARE = 0.50
VERSE_LOWER_START_SHARE = 0.50
_LINE_END = re.compile(r"[.,;:!?…—–-][\s\"'“”‘’»«›‹)\]*_]*$")
_FIRST_LETTER = re.compile(r"[^\W\d_]")
_VERSE = (BlockType.VERSE_LINE, BlockType.VERSE_STANZA)
UNREADABLE_WARNING = "source_unreadable"
# Titles of pages that are matter around a book and never the story; ingest should see them.
MATTER_TITLES = re.compile(
    r"^\s*(contents|table of contents|illustrations|list of illustrations|inhalt(sverzeichnis)?|"
    r"table des mati[eè]res|[íi]ndice|indice|sommaire|note|notes|preface|pr[ée]face|vorwort|"
    r"pr[óo]logo|prefazione|introduction|einleitung|introducci[óo]n|introduzione|"
    r"transcriber'?s note|there are several editions of this ebook.*)\s*\.?$",
    re.IGNORECASE,
)


def paragraph_shape(texts: list[str]) -> dict[str, Any]:
    """How the paragraphs run: how many, how long the long ones are, how many end a sentence."""

    lengths = sorted(len(text) for text in texts)
    if not lengths:
        return {
            "paragraphs": 0,
            "long_paragraph_chars": None,
            "longest_paragraph_chars": None,
            "sentence_end_share": None,
        }
    return {
        "paragraphs": len(lengths),
        "longest_paragraph_chars": lengths[-1],
        # the 90th percentile: a book of real paragraphs has many far past a line's width
        "long_paragraph_chars": lengths[min(len(lengths) - 1, len(lengths) * 9 // 10)],
        "sentence_end_share": round(
            sum(1 for text in texts if _SENTENCE_END.search(text)) / len(lengths), 3
        ),
    }


def verse_shape(verse: list[str], words: int) -> dict[str, Any]:
    """How the verse runs: its share of the words, and how its lines end and begin."""

    lines = [line.strip() for text in verse for line in text.split("\n") if line.strip()]
    if not lines or not words:
        return {
            "verse_word_share": 0.0 if words else None,
            "verse_lines": 0,
            "verse_line_end_share": None,
            "verse_lower_start_share": None,
        }
    lower = sum(
        1 for line in lines if (first := _FIRST_LETTER.search(line)) and first.group().islower()
    )
    return {
        "verse_word_share": round(sum(len(text.split()) for text in verse) / words, 3),
        "verse_lines": len(lines),
        "verse_line_end_share": round(
            sum(1 for line in lines if _LINE_END.search(line)) / len(lines), 3
        ),
        "verse_lower_start_share": round(lower / len(lines), 3),
    }


def story_share(body_chars: int, chars: int) -> float | None:
    """The share of a book's text that stands in chapters marked as the story."""

    return round(body_chars / chars, 3) if chars else None


def unreadable(metrics: dict[str, Any]) -> str | None:
    """Why this text cannot be a book as it stands, or None.

    It holds hardly any text, its paragraphs are lines of print, a chapter of it is one
    paragraph, or its prose is set as verse, a printed line to a line.
    """

    chars = metrics.get("chars")
    if chars is not None and chars < MIN_BOOK_CHARS:
        return (
            f"The file holds hardly any text: {chars:,} characters, where the shortest book "
            f"has over {MIN_BOOK_CHARS:,}. It is a title page or a list of editions, or its "
            "pages are pictures of the print."
        )
    longest = metrics.get("longest_paragraph_chars")
    if longest is not None and longest > GIANT_PARAGRAPH_CHARS:
        return (
            f"The file lost its paragraph breaks: one paragraph has {longest:,} characters, "
            f"where the longest in a real book has under {GIANT_PARAGRAPH_CHARS:,}."
        )
    paragraphs = metrics.get("paragraphs") or 0
    long_chars = metrics.get("long_paragraph_chars")
    ending = metrics.get("sentence_end_share")
    if (
        paragraphs >= WRAPPED_MIN_PARAGRAPHS
        and long_chars is not None
        and long_chars <= WRAPPED_LONG_PARAGRAPH_CHARS
        and ending is not None
        and ending < WRAPPED_SENTENCE_END_SHARE
    ):
        return (
            f"The file has no paragraphs: each of its {paragraphs:,} is a line of the print, "
            f"hardly one over {long_chars} characters and {ending:.0%} of them ending a sentence."
        )
    share, ends, lower = (
        metrics.get("verse_word_share"),
        metrics.get("verse_line_end_share"),
        metrics.get("verse_lower_start_share"),
    )
    if (
        share is not None
        and share >= VERSE_PROSE_WORD_SHARE
        and (metrics.get("verse_lines") or 0) >= VERSE_PROSE_MIN_LINES
        and ends is not None
        and ends < VERSE_LINE_END_SHARE
        and lower is not None
        and lower > VERSE_LOWER_START_SHARE
    ):
        return (
            f"The file sets its prose as verse: {share:.0%} of the words stand in "
            f"{metrics['verse_lines']:,} short lines, {ends:.0%} of them ending on punctuation "
            f"and {lower:.0%} starting in lower case."
        )
    return None


def unreadable_file(path, *, title: str = "", language: str = "") -> str | None:
    """``unreadable`` for a file not yet stored. A file that cannot be read says nothing here."""

    from almonium_studio.ingest.source import ingest_source

    try:
        artifact = ingest_source(
            path,
            edition_slug="shape",
            work_slug="shape",
            title=title or None,
            language=language or None,
        )
    except Exception:  # the ingest proper reports what is wrong with it, in its own words
        return None
    return unreadable(measure(artifact))


def unmarked_pieces(chars: list[int]) -> int:
    """How many of the nameless chapters, given by their lengths, look like cuts of ours."""

    if len(chars) < PIECES_LEAST:
        return 0
    middle = statistics.median(chars)
    even = sum(1 for length in chars if abs(length - middle) <= 0.1 * middle)
    cuts = middle >= PIECE_CHARS and even >= max(PIECES_LEAST, PIECES_EVEN_SHARE * len(chars))
    return len(chars) if cuts else 0


def measure(artifact: BookArtifact) -> dict[str, Any]:
    """What ingest would store of this book, in numbers: chapters, their roles, sizes, titles."""

    chapters: dict[int, dict[str, Any]] = {}
    for block in artifact.blocks:
        chapter = chapters.setdefault(
            block.chapter, {"title": "", "chars": 0, "cut": False, "prose": 0}
        )
        if block.attributes.get("cut") == "size":
            chapter["cut"] = True
        if block.type == BlockType.HEADING and not chapter["title"]:
            if not block.attributes.get("part"):
                chapter["title"] = block.text.strip()
        elif block.type not in (BlockType.IMAGE, BlockType.SEPARATOR):
            chapter["chars"] += len(block.text)
            chapter["prose"] += prose_words([block.text])
    ordered = [chapters[sequence] for sequence in sorted(chapters)]
    roles = chapter_roles(
        [chapter["title"] for chapter in ordered],
        book_title=artifact.edition.title,
        author=artifact.edition.author,
        cut_by_size={index for index, chapter in enumerate(ordered) if chapter["cut"]},
        prose=[chapter["prose"] for chapter in ordered],
    )
    for chapter, role in zip(ordered, roles, strict=True):
        chapter["role"] = role
    for sequence in further_pieces(artifact.blocks):
        chapters[sequence]["goes_on"] = True
    body = [chapter for chapter in ordered if chapter["role"] == "body"]
    body_chars = sum(chapter["chars"] for chapter in body)
    body_numbers = {
        sequence for sequence in sorted(chapters) if chapters[sequence]["role"] == "body"
    }
    in_body = [
        block
        for block in artifact.blocks
        if block.chapter in body_numbers
        and block.type not in (BlockType.HEADING, BlockType.IMAGE, BlockType.SEPARATOR)
    ]
    return {
        **paragraph_shape([block.text for block in in_body if block.type == BlockType.PARAGRAPH]),
        **verse_shape(
            [block.text for block in in_body if block.type in _VERSE],
            sum(len(block.text.split()) for block in in_body),
        ),
        "chapters": len(ordered),
        "body_chapters": len(body),
        "chars": sum(chapter["chars"] for chapter in ordered),
        "body_chars": body_chars,
        "story_share": story_share(body_chars, sum(chapter["chars"] for chapter in ordered)),
        "largest_body_share": (
            round(max(chapter["chars"] for chapter in body) / body_chars, 3)
            if body and body_chars
            else None
        ),
        "median_body_chars": int(statistics.median(c["chars"] for c in body)) if body else None,
        "tiny_body_chapters": sum(1 for c in body if c["chars"] < TINY_CHAPTER_CHARS),
        "unmarked_pieces": unmarked_pieces(
            [c["chars"] for c in body if not c["title"] and not c.get("goes_on")]
        ),
        "first_sequence": min(chapters) if chapters else None,
        "first_role": ordered[0]["role"] if ordered else None,
        "matter_titles_in_body": [
            chapter["title"][:60]
            for chapter in body
            if chapter["title"] and MATTER_TITLES.match(chapter["title"])
        ],
        "titles": [chapter["title"][:60] for chapter in ordered[:40]],
        "warnings": sorted({warning.code for warning in artifact.warnings}),
        "language": artifact.edition.language,
    }


def judge(metrics: dict[str, Any]) -> tuple[str, list[str]]:
    """``("ok", [])`` or ``("suspect", reasons)``: whether ingest would cut this book right."""

    reasons = []
    body, chars = metrics["body_chapters"], metrics["chars"]
    if body == 0:
        reasons.append("no body chapter")
    if chars >= LONG_BOOK_CHARS and 0 < body <= FEW_CHAPTERS:
        reasons.append(f"{chars:,} characters in {body} body chapter(s)")
    if body > FEW_CHAPTERS and (metrics["largest_body_share"] or 0) > LOPSIDED_SHARE:
        reasons.append(f"one body chapter is {metrics['largest_body_share']:.0%} of the body")
    if metrics["matter_titles_in_body"]:
        reasons.append(
            "matter pages counted as body: " + ", ".join(metrics["matter_titles_in_body"][:3])
        )
    share = metrics.get("story_share")
    if body and share is not None and share < STORY_SHARE:
        reasons.append(f"the story is {share:.0%} of the text")
    tiny = metrics["tiny_body_chapters"]
    if body and tiny / body > TINY_CHAPTER_SHARE:
        reasons.append(f"{tiny} of {body} body chapters under {TINY_CHAPTER_CHARS} characters")
    if pieces := metrics.get("unmarked_pieces"):
        reasons.append(f"{pieces} nameless chapters of nearly one length")
    if said := unreadable(metrics):
        reasons.append(
            f"hardly any text: {chars:,} characters"
            if chars < MIN_BOOK_CHARS
            else f"a paragraph of {metrics['longest_paragraph_chars']:,} characters"
            if "paragraph breaks" in said
            else f"{metrics['verse_lines']:,} lines of prose set as verse"
            if "as verse" in said
            else f"{metrics['paragraphs']:,} paragraphs that are lines of print"
        )
    return ("suspect" if reasons else "ok"), reasons


# What each reason ``judge`` gives is a case of, so that books can be counted by it (the
# page of imports to look at, ``sources/import_faults.py``). The numbers differ from book to
# book and the kind does not. A reason added to ``judge`` gets its line here.
REASON_KINDS = (
    ("no_story_chapter", re.compile(r"^no body chapter$")),
    ("few_chapters", re.compile(r" characters in \d+ body chapter\(s\)$")),
    ("one_big_chapter", re.compile(r"^one body chapter is ")),
    ("matter_in_story", re.compile(r"^matter pages counted as body: ")),
    ("small_story", re.compile(r"^the story is ")),
    ("tiny_chapters", re.compile(r" body chapters under \d+ characters$")),
    ("unmarked_pieces", re.compile(r" nameless chapters of nearly one length$")),
    ("hardly_any_text", re.compile(r"^hardly any text: ")),
    ("no_paragraph_breaks", re.compile(r"^a paragraph of ")),
    ("prose_as_verse", re.compile(r" lines of prose set as verse$")),
    ("lines_as_paragraphs", re.compile(r" paragraphs that are lines of print$")),
)
# The same for the sentence ``unreadable`` says, which a refused download keeps as its error.
UNREADABLE_KINDS = (
    ("hardly_any_text", "The file holds hardly any text"),
    ("no_paragraph_breaks", "The file lost its paragraph breaks"),
    ("lines_as_paragraphs", "The file has no paragraphs"),
    ("prose_as_verse", "The file sets its prose as verse"),
)
SHAPE_NOTE = "source_shape"
_NOTE = re.compile(r"^Shape (?P<verdict>\w+): (?P<counts>[^;]+)(?:; (?P<reasons>.*))?$", re.DOTALL)


def reason_kind(reason: str) -> str:
    """Which case a reason of ``judge`` is, or "other" for one this table does not know."""

    return next((kind for kind, shape in REASON_KINDS if shape.search(reason)), "other")


def unreadable_kind(said: str) -> str | None:
    """Which case a sentence of ``unreadable`` is, or None if it is not one of them."""

    return next((kind for kind, opening in UNREADABLE_KINDS if said.startswith(opening)), None)


def read_note(message: str) -> tuple[str, str, list[str]]:
    """The verdict, the chapter counts and the reasons a shape note on an edition holds."""

    found = _NOTE.match(message)
    if not found:
        return "", "", []
    reasons = found["reasons"]
    return found["verdict"], found["counts"], reasons.split("; ") if reasons else []


def record_shape(edition, artifact: BookArtifact, file_sha256: str, run=None):
    """Measure what was just ingested and keep the verdict with the edition and the source.

    Every real ingest is measured the way the shake-down measures a book it never keeps, so
    the catalogue knows the shape of what it stores and a source's record can be ranked on
    it. The verdict and its reasons also go on the edition as a note (never a review item: a
    collection of short tales is "suspect" by shape and nobody has to read it for that). A
    text that is ``unreadable`` is another matter: a download refuses such a file, so this one
    was handed in, and it waits for someone before anything is made from it.
    """

    from almonium_studio import ingest_processor_version
    from almonium_studio.catalog.models import QAWarning, SourceShape

    metrics = measure(artifact)
    verdict, reasons = judge(metrics)
    download = getattr(edition, "source_download", None)
    url = (download.download_url if download else "") or f"upload:{file_sha256}"
    SourceShape.objects.update_or_create(
        source_url=url[:500],
        source_sha256=file_sha256,
        defaults={
            "source_kind": (download.source_kind if download else "upload")[:40],
            "title": (edition.title or artifact.edition.title or "")[:500],
            "author": (edition.author or artifact.edition.author or "")[:300],
            "language": (edition.language or artifact.edition.language or "")[:16],
            "verdict": verdict,
            "reasons": reasons,
            "metrics": metrics,
            "processor_version": ingest_processor_version(),
        },
    )
    if download and download.download_url:
        report_shape(download.download_url, verdict)
    QAWarning.objects.create(
        edition=edition,
        pipeline_run=run,
        code=SHAPE_NOTE,
        severity=QAWarning.Severity.INFO,
        message=(
            f"Shape {verdict}: {metrics['body_chapters']} body chapter(s) of {metrics['chapters']}"
            + ("; " + "; ".join(reasons) if reasons else "")
        ),
    )
    if said := unreadable(metrics):
        QAWarning.objects.create(
            edition=edition,
            pipeline_run=run,
            code=UNREADABLE_WARNING,
            severity=QAWarning.Severity.WARNING,
            message=(
                f"{said} Nothing made from this text would be right. Take the book from "
                "another source; or, where the file itself holds the paragraphs, teach the "
                "reader of the file its markup and run mend_paragraphs."
            ),
        )
    return verdict, reasons


def report_shape(download_url: str, verdict: str, checked_at=None) -> bool:
    """Tell Almonium what shape the file at ``download_url`` has, so it can rank the source.

    Best effort: a catalogue that is not configured or not reachable loses a ranking signal,
    never a book. Returns whether the report was taken.
    """

    import logging
    import os

    from almonium_studio.publishing.publication import PublicationError, _signed_post

    if not os.getenv("ALMONIUM_API_URL") or not os.getenv("ALMONIUM_STUDIO_PUBLISHER_SECRET"):
        return False
    payload = {"downloadUrl": download_url[:1000], "verdict": verdict}
    if checked_at is not None:
        payload["checkedAt"] = checked_at.isoformat()
    try:
        _signed_post(
            "/internal/books/sources/shape",
            payload,
            failure="Almonium did not take the shape report",
        )
        return True
    except PublicationError as error:
        logging.getLogger(__name__).warning("%s", error)
        return False
