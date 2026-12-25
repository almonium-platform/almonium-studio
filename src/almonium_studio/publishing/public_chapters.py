"""Reader-safe chapter metadata. No provider calls or staff-only evidence."""

from almonium_studio.catalog.models import Edition
from almonium_studio.difficulty.chapter_analysis import (
    analysis_context,
    current_chapter_hashes,
    current_chapter_words,
)
from almonium_studio.difficulty.chapter_projections import made_from_these_words, shown_level


def retained_projections(edition) -> dict[str, tuple[dict, dict]]:
    """The latest complete difficulty and summary of each chapter, from any run.

    A text correction or a prompt change makes the whole run stale, but the
    description written for a chapter still describes that chapter. Readers
    keep it until a new run replaces it; the caller says whether the chapter's
    own words have changed since (``made_from_these_words``).
    """
    from almonium_studio.difficulty.chapter_projections import (
        DIFFICULTY_VERSION,
        KINDS,
        SUMMARY_VERSION,
    )

    difficulties: dict[str, dict] = {}
    for artifact in edition.artifacts.filter(
        kind=KINDS[0],
        chapter__isnull=False,
        processor_version=DIFFICULTY_VERSION,
        payload__complete=True,
    ).order_by("-created_at"):
        difficulties.setdefault(str(artifact.chapter_id), artifact.payload)
    summaries: dict[tuple, dict] = {}
    for artifact in edition.artifacts.filter(
        kind=KINDS[1],
        chapter__isnull=False,
        processor_version=SUMMARY_VERSION,
        payload__complete=True,
    ).order_by("-created_at"):
        key = (
            str(artifact.chapter_id),
            artifact.payload.get("chapter_hash"),
            artifact.payload.get("analysis_spec_hash"),
        )
        summaries.setdefault(key, artifact.payload)
    retained = {}
    for chapter_id, difficulty in difficulties.items():
        summary = summaries.get(
            (chapter_id, difficulty.get("chapter_hash"), difficulty.get("analysis_spec_hash"))
        )
        if summary:
            retained[chapter_id] = (difficulty, summary)
    return retained


def chapter_rows(edition) -> list[dict]:
    """Each chapter's reader-facing analysis, with the hashes it was made for."""

    if edition.reader_supplements is not None:
        return edition.reader_supplements["chapters"]
    context = analysis_context(edition)
    projections = {row["chapter"].id: row for row in context.get("chapter_projections", [])}
    state = context.get("projection_state", "pending")
    # a level's chapter is shown at the lower judge's level, an original's at the stricter's
    adaptation = edition.edition_type == Edition.EditionType.ADAPTATION
    retained = hashes = words = None
    chapters = []
    for chapter in edition.chapters.order_by("sequence"):
        row = projections.get(chapter.id, {})
        difficulty = row.get("difficulty") or {}
        summary = row.get("summary") or {}
        status = "complete" if difficulty.get("complete") else state
        if not (difficulty.get("complete") and summary.get("complete")):
            if retained is None:
                retained = retained_projections(edition)
                hashes = context.get("chapter_hashes")
                words = context.get("chapter_words")
                if hashes is None:
                    hashes = current_chapter_hashes(edition)
                if words is None:
                    words = current_chapter_words(edition)
            kept = retained.get(str(chapter.id))
            if kept:
                difficulty, summary = kept
                # out of date only when this chapter's own words are no longer what was read
                unchanged = made_from_these_words(
                    difficulty, hashes.get(str(chapter.id)), words.get(str(chapter.id))
                )
                status = "complete" if unchanged else "stale"
        chapters.append(
            {
                "id": str(chapter.id),
                "sequence": chapter.sequence,
                "title": chapter.title,
                "analysisStatus": status,
                "cefrEstimate": shown_level(difficulty, adaptation=adaptation)
                if difficulty.get("complete")
                else None,
                "descriptions": [
                    section["spoiler_free_description"] for section in summary.get("sections", [])
                ]
                if summary.get("complete")
                else [],
                "chapter_hash": summary.get("chapter_hash"),
                "analysis_spec_hash": summary.get("analysis_spec_hash"),
            }
        )
    return chapters


PUBLIC_KEYS = ("id", "sequence", "title", "analysisStatus", "cefrEstimate", "descriptions")


def chapter_parts(edition) -> dict[int, dict]:
    """Which chapters are only parts of one the import cut by size, by sequence.

    ``first`` is the sequence of the part the chapter begins with, which carries its title when
    it has one. The cut is the original's: a level and a translation keep its chapter numbers,
    and a translation's own blocks do not say it. A titled chapter begins anew; an untitled one
    cut by size goes on with the cut chapter before it. An edition whose chapters are not
    numbered as the original's are is told nothing.
    """

    from almonium_studio.alignment.parallel_content import canonical_root
    from almonium_studio.catalog.models import Chapter, ContentBlock

    root = canonical_root(edition)
    cut = set(
        ContentBlock.objects.filter(edition_id=root, attributes__cut="size")
        .order_by()
        .values_list("chapter_id", flat=True)
        .distinct()
    )
    if not cut:
        return {}
    chapters = list(
        Chapter.objects.filter(edition_id=root)
        .order_by("sequence")
        .values_list("id", "sequence", "title")
    )
    if root != edition.id and [sequence for _, sequence, _ in chapters] != list(
        edition.chapters.order_by("sequence").values_list("sequence", flat=True)
    ):
        return {}
    groups: list[list[int]] = []
    going_on = False
    for chapter_id, sequence, title in chapters:
        if chapter_id not in cut:
            going_on = False
            continue
        if going_on and not title.strip():
            groups[-1].append(sequence)
        else:
            groups.append([sequence])
        going_on = True
    return {
        sequence: {"first": group[0], "number": number, "count": len(group)}
        for group in groups
        if len(group) > 1
        for number, sequence in enumerate(group, start=1)
    }


def public_chapters(edition):
    if edition.is_parallel_translation:
        rows = _translated_chapters(edition)
    else:
        rows = [{key: row[key] for key in PUBLIC_KEYS} for row in chapter_rows(edition)]
    parts = chapter_parts(edition)
    return [{**row, "part": parts.get(row["sequence"])} for row in rows]


def _translated_chapters(edition):
    """The translation's own levels and its translated source descriptions."""

    from almonium_studio.levels.adaptation import digest
    from almonium_studio.translations.metadata_translation import translated_summaries
    from almonium_studio.translations.translation_cefr import current

    source_rows = {row["sequence"]: row for row in chapter_rows(edition.source_edition)}
    translated = translated_summaries(edition)
    assessment = current(edition)
    levels = assessment.payload["chapters"] if assessment else {}
    chapters = []
    for chapter in edition.chapters.order_by("sequence"):
        row = source_rows.get(chapter.sequence)
        level = levels.get(str(chapter.sequence), {}).get("cefr_estimate")
        # Both readers hide the entire row unless it is complete. A translated
        # summary and a target-language grade can finish in either order.
        descriptions = []
        stale = row and row["analysisStatus"] == "stale"
        if row and row["descriptions"] and (not stale or not level):
            summary = translated.get((row["id"], digest(row["descriptions"])))
            if summary:
                descriptions = summary.payload["descriptions"]
        status = "complete" if level or descriptions else "pending"
        if stale and not level:
            status = "stale"
        chapters.append(
            {
                "id": str(chapter.id),
                "sequence": chapter.sequence,
                "title": chapter.title,
                "analysisStatus": status,
                "cefrEstimate": level,
                "descriptions": descriptions,
            }
        )
    return chapters
