"""The staff reader: an edition's text, beside another edition or its notes, and edits to it."""

from __future__ import annotations

import re
import uuid
from collections import defaultdict
from urllib.parse import quote

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.db.models import Q
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from almonium_studio.catalog.models import ContentBlock, Edition
from almonium_studio.catalog.text_revisions import revise_block_text
from almonium_studio.catalog.views import _recent_revisions
from almonium_studio.difficulty import difficulty_notes
from almonium_studio.difficulty.chapter_analysis import analysis_context

READER_SEARCH_LIMIT = 200


def _reader_redirect(
    edition_id: str,
    chapter: str,
    query: str = "",
    block_id: str = "",
    parallel: str = "",
    diff: str = "",
    notes: str = "",
) -> HttpResponse:
    url = f"{reverse('catalog:edition-reader', args=[edition_id])}?chapter={chapter}"
    if notes == difficulty_notes.LAYER:
        url += f"&notes={notes}"
    if query:
        url += f"&q={quote(query)}"
    if parallel:
        url += f"&parallel={quote(parallel)}"
    if diff in ("0", "1"):
        url += f"&diff={diff}"
    if block_id:
        url += f"#block-{block_id}"
    return redirect(url)


def _parallel_options(edition: Edition) -> list[Edition]:
    """Editions that share this edition's canonical block groups."""

    if not edition.supports_parallel_reading:
        return []
    return list(
        Edition.objects.filter(
            work=edition.work,
            parallel_role__in=[Edition.ParallelRole.CANONICAL, Edition.ParallelRole.PARALLEL],
        )
        .exclude(id=edition.id)
        .order_by("parallel_role", "language")
    )


def _parallel_rows(
    blocks: list[ContentBlock], parallel_edition: Edition | None, chapter: int | None
) -> tuple[list[dict], int]:
    """Pair each block with its counterpart through the canonical align group.

    Correspondence in a generated edition is inherited rather than inferred, so
    a block that fails to pair is a defect in the translation and not a
    low-confidence guess. Every such case gets its own row, including blocks the
    other edition has and this one does not, so nothing can be scrolled past.
    """

    if parallel_edition is None:
        return [{"block": block, "counterparts": [], "status": "paired"} for block in blocks], 0

    other = parallel_edition.language.upper()
    groups = {block.align_group for block in blocks if block.align_group}
    counterparts: dict[uuid.UUID, list[ContentBlock]] = defaultdict(list)
    for block in parallel_edition.blocks.select_related("chapter").filter(align_group__in=groups):
        counterparts[block.align_group].append(block)

    rows: list[dict] = []
    for block in blocks:
        matched = counterparts.get(block.align_group, []) if block.align_group else []
        if not block.align_group:
            status, label = "ungrouped", "No group"
            note = (
                "This block carries no canonical group, so it can never pair. "
                "The canonical edition needs its groups re-seeded."
            )
        elif not matched:
            status, label = "missing", f"Missing in {other}"
            note = f"No block in the {other} edition carries this group."
        elif len(matched) > 1:
            status, label = "duplicate", f"Duplicated in {other}"
            note = f"{len(matched)} blocks in the {other} edition claim this group."
        else:
            status, label, note = "paired", "", ""
        rows.append(
            {
                "block": block,
                "counterparts": matched,
                "status": status,
                "label": label,
                "note": note,
            }
        )

    # Blocks the other edition has here and this one does not. Only meaningful
    # while reading a single chapter; search results have no chapter frame.
    if chapter is not None:
        for block in parallel_edition.blocks.select_related("chapter").filter(
            chapter__sequence=chapter
        ):
            if block.align_group and block.align_group in groups:
                continue
            rows.append(
                {
                    "block": None,
                    "counterparts": [block],
                    "status": "extra",
                    "label": f"Extra in {other}",
                    "note": (
                        f"The {other} edition has this block in chapter {chapter} but no block "
                        "here carries its group."
                    ),
                }
            )

    return rows, sum(1 for row in rows if row["status"] != "paired")


def _mark_word_changes(rows: list[dict], edition: Edition, parallel_edition: Edition) -> None:
    """Attach word-level diff segments to rows that pair one block with one counterpart.

    Only same-language companions can be compared word by word; the adapted side
    (the edition derived from the other) shows insertions, its source deletions.
    """

    from almonium_studio.levels.adaptation import word_diff

    this_is_source = parallel_edition.source_edition_id == edition.id
    for row in rows:
        if row["block"] is None or len(row["counterparts"]) != 1:
            continue
        counterpart = row["counterparts"][0]
        if this_is_source:
            counterpart_segments, block_segments = word_diff(row["block"].text, counterpart.text)
        else:
            counterpart_segments, block_segments = word_diff(counterpart.text, row["block"].text)
        row["changed"] = any(seg["op"] != "equal" for seg in block_segments + counterpart_segments)
        row["rewritten"] = (
            _changed_word_share(block_segments + counterpart_segments) > REWRITTEN_SHARE
        )
        if row["rewritten"]:
            # Highlighting most of a paragraph says less than the chip does.
            continue
        row["block_segments"] = block_segments
        row["counterpart_segments"] = counterpart_segments


REWRITTEN_SHARE = 0.5


def _changed_word_share(segments: list[dict]) -> float:
    words = changed = 0
    for segment in segments:
        count = len(re.findall(r"\w+", segment["text"]))
        words += count
        if segment["op"] != "equal":
            changed += count
    return changed / words if words else 0.0


def _level_label(edition: Edition | None) -> str:
    """The assessed level, else an adaptation's target marked as one; blank while pending."""
    from almonium_studio.levels.adaptation_quality import adaptation_target

    if edition is None:
        return ""
    if edition.cefr_level:
        return edition.cefr_level
    target = adaptation_target(edition)
    return f"{target} target" if target else ""


def _compare_choices(options: list[Edition]) -> list[dict]:
    """Compare-select entries: language · level · type, with the slug when two collide.

    Not the title: two translations of one book into one language usually share it.
    """
    choices = []
    for option in options:
        level = option.cefr_level or ""
        label = " · ".join(part for part in (level, option.get_edition_type_display()) if part)
        choices.append({"edition": option, "language": option.language.upper(), "label": label})
    seen: dict[tuple, int] = {}
    for choice in choices:
        key = (choice["language"], choice["label"])
        seen[key] = seen.get(key, 0) + 1
    for choice in choices:
        if seen[(choice["language"], choice["label"])] > 1:
            choice["label"] += f" · {choice['edition'].slug}"
    return choices


ADAPTATION_VERDICTS = {"adapted": "Adapted", "kept": "Kept as written"}


def _adaptation_verdict(block: ContentBlock) -> dict | None:
    adaptation = block.attributes.get("adaptation") or {}
    verdict = ADAPTATION_VERDICTS.get(adaptation.get("decision"))
    reason = adaptation.get("reason", "")
    # A heading or line kept with no reason says nothing worth a line of its own.
    if not verdict or (adaptation.get("decision") == "kept" and not reason):
        return None
    return {"verdict": verdict, "reason": reason}


@staff_member_required
def edition_reader(request: HttpRequest, edition_id: str) -> HttpResponse:
    """Read the whole normalized text of any edition and correct blocks in place.

    This is deliberately independent of alignment: a generated parallel edition
    has no alignment queue, and polishing the text is a prerequisite for
    alignment rather than a part of it.
    """

    edition = get_object_or_404(
        Edition.objects.select_related("work", "source_edition"), id=edition_id
    )
    chapters = list(edition.chapters.order_by("sequence"))
    query = request.GET.get("q", "").strip()

    if query:
        blocks = list(
            edition.blocks.select_related("chapter")
            .filter(Q(block_id__icontains=query) | Q(text__icontains=query))
            .order_by("chapter__sequence", "sequence")[:READER_SEARCH_LIMIT]
        )
        match_count = (
            edition.blocks.filter(Q(block_id__icontains=query) | Q(text__icontains=query))
            .order_by()
            .count()
        )
        chapter = blocks[0].chapter.sequence if blocks else None
    else:
        chapter_numbers = [item.sequence for item in chapters]
        try:
            requested = int(request.GET.get("chapter", ""))
        except ValueError:
            requested = None
        chapter = requested if requested in chapter_numbers else next(iter(chapter_numbers), None)
        blocks = (
            list(
                edition.blocks.select_related("chapter")
                .filter(chapter__sequence=chapter)
                .order_by("sequence")
            )
            if chapter is not None
            else []
        )
        match_count = len(blocks)

    parallel_options = _parallel_options(edition)
    # The notes layer and a compared edition both take the right-hand column.
    notes_layer = request.GET.get("notes") == difficulty_notes.LAYER and not query
    requested_parallel = "" if notes_layer else request.GET.get("parallel", "").strip()
    parallel_edition = next(
        (option for option in parallel_options if str(option.id) == requested_parallel), None
    )
    rows, gap_count = _parallel_rows(blocks, parallel_edition, None if query else chapter)
    # Words are compared only within one language; a level adaptation rewrites so much that
    # the highlights start off.
    diff_available = parallel_edition is not None and parallel_edition.language == edition.language
    adapted = Edition.EditionType.ADAPTATION in (
        edition.edition_type,
        getattr(parallel_edition, "edition_type", None),
    )
    show_diff = diff_available and request.GET.get("diff", "0" if adapted else "1") != "0"
    if show_diff:
        _mark_word_changes(rows, edition, parallel_edition)
    from almonium_studio.dictionary.passage_provenance import passage_provenance

    visible_blocks = [
        b for row in rows for b in ([row["block"]] if row["block"] else []) + row["counterparts"]
    ]
    provenance = passage_provenance(visible_blocks)
    for block in visible_blocks:
        block.passage_provenance = provenance[(block.edition_id, block.block_id)]
    changed_count = sum(1 for row in rows if row.get("changed"))
    for row in rows:
        row["verdict"] = _adaptation_verdict(row["block"]) if row["block"] else None

    positions = {item.sequence: index for index, item in enumerate(chapters)}
    current_index = positions.get(chapter)
    current_chapter = chapters[current_index] if current_index is not None else None
    analysis = analysis_context(edition) if current_chapter and not query else {}
    notes = (
        difficulty_notes.attach_notes(edition, current_chapter, rows, analysis)
        if notes_layer and current_chapter
        else None
    )
    return render(
        request,
        "catalog/reader.html",
        {
            "notes": notes,
            "notes_available": difficulty_notes.notes_available(edition, analysis),
            "notes_count": (
                notes["count"]
                if notes
                else difficulty_notes.chapter_evidence_count(edition, current_chapter, analysis)
                if analysis
                else 0
            ),
            "notes_param": f"&notes={difficulty_notes.LAYER}" if notes_layer else "",
            "edition": edition,
            "chapters": chapters,
            "chapter": chapter,
            "current_chapter": current_chapter,
            "previous_chapter": (
                chapters[current_index - 1] if current_index else None  # index 0 has no previous
            ),
            "next_chapter": (
                chapters[current_index + 1]
                if current_index is not None and current_index + 1 < len(chapters)
                else None
            ),
            "blocks": blocks,
            "rows": rows,
            "chapter_position": current_index + 1 if current_index is not None else None,
            "parallel_options": parallel_options,
            "compare_choices": _compare_choices(parallel_options),
            "parallel_edition": parallel_edition,
            "parallel_param": (
                f"&parallel={parallel_edition.id}"
                f"{('&diff=1' if show_diff else '&diff=0') if diff_available else ''}"
                if parallel_edition
                else ""
            ),
            "level_label": _level_label(edition),
            "parallel_level_label": _level_label(parallel_edition),
            "diff_available": diff_available,
            "show_diff": show_diff,
            "changed_count": changed_count,
            "gap_count": gap_count,
            "query": query,
            "match_count": match_count,
            "truncated": bool(query) and match_count > len(blocks),
            "search_limit": READER_SEARCH_LIMIT,
            "block_count": edition.blocks.count(),
            "recent_revisions": _recent_revisions(edition.block_revisions.all()),
        },
    )


@staff_member_required
@require_POST
def edit_block_text(request: HttpRequest, edition_id: str, block_id: uuid.UUID) -> HttpResponse:
    edition = get_object_or_404(Edition, id=edition_id)
    try:
        revise_block_text(
            edition=edition,
            block_id=block_id,
            revised_text=request.POST.get("text", ""),
            editor=request.user,
            notes=request.POST.get("notes", "").strip(),
        )
    except ValueError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "Block text updated; derived data was queued for a refresh.")
    return _reader_redirect(
        str(edition.id),
        request.POST.get("chapter", ""),
        request.POST.get("q", ""),
        str(block_id),
        request.POST.get("parallel", ""),
        request.POST.get("diff", ""),
        request.POST.get("layer", ""),
    )


@staff_member_required
@require_POST
def remove_block_view(request: HttpRequest, edition_id: str, block_id: uuid.UUID) -> HttpResponse:
    from almonium_studio.catalog.text_revisions import remove_block

    edition = get_object_or_404(Edition, id=edition_id)
    try:
        remove_block(
            edition=edition,
            block_id=block_id,
            editor=request.user,
            notes=request.POST.get("notes", "").strip(),
        )
    except ValueError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "Block removed; derived data was queued for a refresh.")
    if "chapter" in request.POST:
        return _reader_redirect(
            str(edition.id),
            request.POST.get("chapter", ""),
            request.POST.get("q", ""),
            "",
            request.POST.get("parallel", ""),
            request.POST.get("diff", ""),
        )
    return redirect(f"{reverse('catalog:edition-detail', args=[edition.id])}#source-qa")
