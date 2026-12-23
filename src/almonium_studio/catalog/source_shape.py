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
"""

from __future__ import annotations

import re
import statistics
from typing import Any

from almonium_studio.catalog.front_matter import chapter_roles, prose_words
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
# Prose whose paragraphs are the lines of the print: enough of them to tell, none longer than
# a line and a bit, and hardly one ending where a sentence does. Verse set a line to a
# paragraph ends its lines on punctuation far more often than this; real prose nearly always.
WRAPPED_MIN_PARAGRAPHS = 200
WRAPPED_LONG_PARAGRAPH_CHARS = 100
WRAPPED_SENTENCE_END_SHARE = 0.25
_SENTENCE_END = re.compile(r"[.!?…:][\s\"'“”‘’»«›‹)\]*_]*$")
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
        return {"paragraphs": 0, "long_paragraph_chars": None, "sentence_end_share": None}
    return {
        "paragraphs": len(lengths),
        # the 90th percentile: a book of real paragraphs has many far past a line's width
        "long_paragraph_chars": lengths[min(len(lengths) - 1, len(lengths) * 9 // 10)],
        "sentence_end_share": round(
            sum(1 for text in texts if _SENTENCE_END.search(text)) / len(lengths), 3
        ),
    }


def unreadable(metrics: dict[str, Any]) -> str | None:
    """Why this text cannot be a book as it stands, or None: its paragraphs are lines of print."""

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
    body = [chapter for chapter in ordered if chapter["role"] == "body"]
    body_chars = sum(chapter["chars"] for chapter in body)
    body_numbers = {
        sequence for sequence in sorted(chapters) if chapters[sequence]["role"] == "body"
    }
    return {
        **paragraph_shape(
            [
                block.text
                for block in artifact.blocks
                if block.type == BlockType.PARAGRAPH and block.chapter in body_numbers
            ]
        ),
        "chapters": len(ordered),
        "body_chapters": len(body),
        "chars": sum(chapter["chars"] for chapter in ordered),
        "body_chars": body_chars,
        "largest_body_share": (
            round(max(chapter["chars"] for chapter in body) / body_chars, 3)
            if body and body_chars
            else None
        ),
        "median_body_chars": int(statistics.median(c["chars"] for c in body)) if body else None,
        "tiny_body_chapters": sum(1 for c in body if c["chars"] < TINY_CHAPTER_CHARS),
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
    tiny = metrics["tiny_body_chapters"]
    if body and tiny / body > TINY_CHAPTER_SHARE:
        reasons.append(f"{tiny} of {body} body chapters under {TINY_CHAPTER_CHARS} characters")
    if unreadable(metrics):
        reasons.append(f"{metrics['paragraphs']:,} paragraphs that are lines of print")
    return ("suspect" if reasons else "ok"), reasons


def record_shape(edition, artifact: BookArtifact, file_sha256: str, run=None):
    """Measure what was just ingested and keep the verdict with the edition and the source.

    Every real ingest is measured the way the shake-down measures a book it never keeps, so
    the catalogue knows the shape of what it stores and a source's record can be ranked on
    it. The verdict and its reasons also go on the edition as a note (never a review item: a
    collection of short tales is "suspect" by shape and nobody has to read it for that).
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
        code="source_shape",
        severity=QAWarning.Severity.INFO,
        message=(
            f"Shape {verdict}: {metrics['body_chapters']} body chapter(s) of {metrics['chapters']}"
            + ("; " + "; ".join(reasons) if reasons else "")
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

    from almonium_studio.catalog.publication import PublicationError, _signed_post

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
