"""Dispatch supported source files to their format-specific adapter."""

from __future__ import annotations

import logging
from pathlib import Path

from almonium_studio.ingest.epub import ingest_epub
from almonium_studio.ingest.tei import ingest_tei
from almonium_studio.models import BlockType, BookArtifact, ContentBlock, IngestionWarning

logger = logging.getLogger(__name__)

SUPPORTED_SOURCE_EXTENSIONS = {".epub", ".xml"}


def source_format(path: str | Path) -> str:
    extension = Path(path).suffix.lower()
    if extension == ".epub":
        return "epub"
    if extension == ".xml":
        return "tei"
    raise ValueError(f"Unsupported source extension: {extension or '(none)'}")


def ingest_source(
    path: str | Path,
    *,
    edition_slug: str,
    work_slug: str,
    title: str | None = None,
    author: str | None = None,
    language: str | None = None,
    edition_type: str = "original",
    source_edition_slug: str | None = None,
    cefr_level: str | None = None,
    expected_chapters: int | None = None,
) -> BookArtifact:
    adapter = ingest_epub if source_format(path) == "epub" else ingest_tei
    artifact = adapter(
        path,
        edition_slug=edition_slug,
        work_slug=work_slug,
        title=title,
        author=author,
        language=language,
        edition_type=edition_type,
        source_edition_slug=source_edition_slug,
        cefr_level=cefr_level,
        expected_chapters=expected_chapters,
    )
    nameless = chapters_without_a_name(artifact.blocks)
    if nameless:
        message = (
            f"{len(nameless)} chapters have no name and were not cut by size: "
            + ", ".join(str(number + 1) for number in nameless[:20])
            + (" ..." if len(nameless) > 20 else "")
        )
        # nobody is kept waiting: the book is readable and its readers are shown "Chapter 7",
        # but a name the file had and the import did not find is a fault of the import
        logger.error("%s: %s", edition_slug, message)
        artifact.warnings.append(
            IngestionWarning(code="chapters_without_a_name", message=message, chapter=nameless[0])
        )
    return artifact


def chapters_without_a_name(blocks: list[ContentBlock]) -> list[int]:
    """The chapters that should have had a name and have none, by number.

    A chapter is named by its first heading. The part of a text cut by size has none by
    design, and neither have the pages before the first named chapter (a title page, a
    dedication). In a book where no chapter is named at all, a single text is one unnamed
    chapter rightly; several are a book whose chapter names the import did not find, as
    sixteen Wikisource books were until 25 December 2026.
    """

    numbers: list[int] = []
    named: set[int] = set()
    cut: set[int] = set()
    for block in blocks:
        if block.chapter not in numbers:
            numbers.append(block.chapter)
        if block.type == BlockType.HEADING and not block.attributes.get("part"):
            named.add(block.chapter)
        if block.attributes.get("cut") == "size":
            cut.add(block.chapter)
    whole = [number for number in numbers if number not in cut]
    if not named:
        return whole if len(whole) > 1 else []
    first = min(named)
    return [number for number in whole if number > first and number not in named]
