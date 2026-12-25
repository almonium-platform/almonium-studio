"""The alignment review page and the staff actions on it."""

from __future__ import annotations

import uuid
from collections import defaultdict

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from almonium_studio.ai import gateway
from almonium_studio.alignment.ai_alignment import tier_seat as alignment_seat
from almonium_studio.alignment.review import (
    confirm_ai_alignment_groups,
    repair_alignment_group,
    review_alignment_chapter,
    review_alignment_group,
    translate_coverage_gap,
)
from almonium_studio.alignment.tasks import align_edition_to_source, prepare_ai_alignment
from almonium_studio.catalog.models import (
    AlignmentGroupReview,
    BlockAlignment,
    ChapterAlignment,
    Edition,
    QAWarning,
)
from almonium_studio.catalog.text_revisions import revise_block_text
from almonium_studio.catalog.views import _recent_revisions, _review_redirect


@staff_member_required
@require_POST
def queue_source_alignment(request: HttpRequest, edition_id: str) -> HttpResponse:
    """Infer how a standalone edition corresponds to the work's canonical text.

    Generated parallel editions never need this: they inherit canonical block
    groups at translation time. It stays available, on demand, for an
    independently imported text.
    """

    edition = get_object_or_404(Edition.objects.select_related("work"), id=edition_id)
    source = edition.inferred_alignment_source
    if source is None:
        messages.error(
            request,
            "Inferred alignment applies only to a standalone edition whose work has a "
            "canonical edition to measure it against.",
        )
        return redirect("catalog:edition-detail", edition_id=edition.id)
    align_edition_to_source.delay(str(edition.id))
    messages.success(request, f"Inferred alignment against {source.slug} queued.")
    return redirect("catalog:edition-detail", edition_id=edition.id)


def _inferred_alignment_edition(edition_id: str) -> Edition:
    """The standalone edition an alignment workspace URL names, or 404."""

    edition = get_object_or_404(Edition.objects.select_related("work"), id=edition_id)
    if edition.inferred_alignment_source is None:
        raise Http404("This edition has no canonical text to be aligned against.")
    return edition


@staff_member_required
def alignment_review(request: HttpRequest, edition_id: str) -> HttpResponse:
    from almonium_studio.spending.estimates import alignment_review as alignment_estimate

    edition = _inferred_alignment_edition(edition_id)
    source_edition = edition.inferred_alignment_source
    chapter_numbers = list(edition.chapters.order_by("sequence").values_list("sequence", flat=True))
    if not chapter_numbers:
        return render(
            request,
            "catalog/alignment_review.html",
            {
                "edition": edition,
                "source_edition": source_edition,
                "chapter_numbers": [],
                "alignment_groups": [],
                "recent_ai_runs": edition.ai_runs.select_related("model_configuration")[:5],
                "ai_enabled": not gateway.unavailable(alignment_seat("primary")),
            },
        )
    unresolved_warnings = list(
        edition.warnings.filter(resolved_at=None)
        .exclude(severity=QAWarning.Severity.INFO)
        .select_related("block__chapter")
    )
    all_chapter_mappings = list(
        ChapterAlignment.objects.filter(target_edition=edition).select_related(
            "source_chapter", "target_chapter"
        )
    )
    target_chapters_by_group: dict[uuid.UUID, set[int]] = defaultdict(set)
    target_chapters_by_source: dict[uuid.UUID, set[int]] = defaultdict(set)
    for mapping in all_chapter_mappings:
        target_chapters_by_group[mapping.group_id].add(mapping.target_chapter.sequence)
        target_chapters_by_source[mapping.source_chapter_id].add(mapping.target_chapter.sequence)

    warnings_by_chapter: dict[int, list[QAWarning]] = defaultdict(list)
    edition_level_warnings = []
    for warning in unresolved_warnings:
        if warning.block_id and warning.block and warning.block.chapter:
            warnings_by_chapter[warning.block.chapter.sequence].append(warning)
            continue
        if warning.source_ref.startswith("chapter-group:"):
            try:
                group_id = uuid.UUID(warning.source_ref.removeprefix("chapter-group:"))
            except ValueError:
                pass
            else:
                for target_chapter in target_chapters_by_group.get(group_id, set()):
                    warnings_by_chapter[target_chapter].append(warning)
                continue
        edition_level_warnings.append(warning)

    aligned_source_ids = set(
        BlockAlignment.objects.filter(target_edition=edition).values_list(
            "source_block_id", flat=True
        )
    )
    aligned_target_ids = set(
        BlockAlignment.objects.filter(target_edition=edition).values_list(
            "target_block_id", flat=True
        )
    )
    unmatched_source_blocks = source_edition.blocks.exclude(id__in=aligned_source_ids)
    unmatched_target_blocks = edition.blocks.exclude(id__in=aligned_target_ids).select_related(
        "chapter"
    )
    coverage_gaps_by_chapter: dict[int, int] = defaultdict(int)
    for block in unmatched_source_blocks.select_related("chapter"):
        if block.chapter_id:
            for target_chapter in target_chapters_by_source.get(block.chapter_id, set()):
                warnings_by_chapter[target_chapter]
                coverage_gaps_by_chapter[target_chapter] += 1
    for block in unmatched_target_blocks:
        if block.chapter:
            warnings_by_chapter[block.chapter.sequence]
            coverage_gaps_by_chapter[block.chapter.sequence] += 1

    issue_chapter_numbers = [number for number in chapter_numbers if number in warnings_by_chapter]
    view_filter = request.GET.get("filter", "")
    visible_chapter_numbers = (
        issue_chapter_numbers
        if view_filter == "issues" and issue_chapter_numbers
        else chapter_numbers
    )
    try:
        chapter = int(request.GET.get("chapter", visible_chapter_numbers[0]))
    except (TypeError, ValueError):
        chapter = visible_chapter_numbers[0]
    if chapter not in visible_chapter_numbers:
        chapter = visible_chapter_numbers[0]

    chapter_mappings = list(
        ChapterAlignment.objects.filter(
            target_edition=edition,
            target_chapter__sequence=chapter,
        ).select_related("source_chapter", "target_chapter")
    )
    source_chapter_numbers = sorted(
        {mapping.source_chapter.sequence for mapping in chapter_mappings}
    ) or [chapter]
    source_blocks = list(
        source_edition.blocks.filter(chapter__sequence__in=source_chapter_numbers).order_by(
            "chapter__sequence", "sequence"
        )
    )
    target_blocks = list(edition.blocks.filter(chapter__sequence=chapter).order_by("sequence"))
    alignments = list(
        BlockAlignment.objects.filter(
            target_edition=edition,
            target_block__chapter__sequence=chapter,
        ).select_related("source_block", "target_block")
    )
    grouped: dict[uuid.UUID, dict] = {}
    for alignment in alignments:
        group = grouped.setdefault(
            alignment.group_id,
            {
                "id": alignment.group_id,
                "confidence": alignment.confidence,
                "strategy": alignment.strategy,
                "sources": {},
                "targets": {},
            },
        )
        group["confidence"] = min(group["confidence"], alignment.confidence)
        group["sources"][alignment.source_block_id] = alignment.source_block
        group["targets"][alignment.target_block_id] = alignment.target_block

    reviews = {
        review.group_id: review
        for review in AlignmentGroupReview.objects.filter(
            target_edition=edition,
            group_id__in=grouped,
        ).select_related("reviewer")
    }
    warnings_by_block: dict[uuid.UUID, list[QAWarning]] = {}
    for warning in unresolved_warnings:
        if warning.block_id:
            warnings_by_block.setdefault(warning.block_id, []).append(warning)

    alignment_groups = []
    for group in grouped.values():
        sources = sorted(group["sources"].values(), key=lambda block: block.sequence)
        targets = sorted(group["targets"].values(), key=lambda block: block.sequence)
        confidence = group["confidence"]
        alignment_groups.append(
            {
                **group,
                "sources": sources,
                "targets": targets,
                "review": reviews.get(group["id"]),
                "warnings": [
                    warning for block in targets for warning in warnings_by_block.get(block.id, [])
                ],
                "confidence_percent": round(confidence * 100),
                "confidence_class": (
                    "high" if confidence >= 0.72 else "medium" if confidence >= 0.55 else "low"
                ),
            }
        )
    alignment_groups.sort(key=lambda group: min(block.sequence for block in group["targets"]))
    chapter_level_warnings = [
        warning for warning in warnings_by_chapter.get(chapter, []) if warning.block_id is None
    ]
    chapter_warning_count = len(warnings_by_chapter.get(chapter, []))
    if view_filter == "issues":
        if chapter_level_warnings:
            alignment_groups = [group for group in alignment_groups if not group["review"]]
        else:
            alignment_groups = [group for group in alignment_groups if group["warnings"]]

    current_group_ids = (
        BlockAlignment.objects.filter(target_edition=edition)
        .values_list("group_id", flat=True)
        .distinct()
    )
    reviews_for_current_groups = AlignmentGroupReview.objects.filter(
        target_edition=edition,
        group_id__in=current_group_ids,
    )
    total_group_count = current_group_ids.count()
    ai_approved_count = reviews_for_current_groups.filter(
        decision=AlignmentGroupReview.Decision.AI_ACCEPTED
    ).count()
    staff_approved_count = reviews_for_current_groups.exclude(
        decision=AlignmentGroupReview.Decision.AI_ACCEPTED
    ).count()
    pending_group_count = total_group_count - ai_approved_count - staff_approved_count
    ai_run_summaries = []
    for run in edition.ai_runs.select_related("model_configuration", "prompt_template")[:5]:
        uncertain_count = len(run.response_payload.get("uncertain_chapter_group_ids", []))
        tier = run.request_payload.get("tier")
        ai_run_summaries.append(
            {
                "run": run,
                "display_status": (
                    "Completed" if run.status == run.Status.SUCCEEDED else run.get_status_display()
                ),
                "outcome": (
                    f"{uncertain_count} sent to the stronger model"
                    if uncertain_count and tier == "primary"
                    else f"{uncertain_count} chapter groups still need review"
                    if uncertain_count
                    else "all submitted chapter groups accepted"
                    if run.status == run.Status.SUCCEEDED
                    else ""
                ),
            }
        )

    return render(
        request,
        "catalog/alignment_review.html",
        {
            "edition": edition,
            "source_edition": source_edition,
            "chapter": chapter,
            "chapter_numbers": visible_chapter_numbers,
            "all_chapter_count": len(chapter_numbers),
            "chapter_nav": [
                {
                    "number": number,
                    "issue_count": (
                        len(warnings_by_chapter.get(number, [])) + coverage_gaps_by_chapter[number]
                    ),
                }
                for number in visible_chapter_numbers
            ],
            "view_filter": view_filter,
            "issue_chapter_count": len(issue_chapter_numbers),
            "chapter_mappings": chapter_mappings,
            "source_chapter_numbers": source_chapter_numbers,
            "alignment_groups": alignment_groups,
            "source_blocks": source_blocks,
            "target_blocks": target_blocks,
            "unmatched_source": [
                block for block in source_blocks if block.id not in aligned_source_ids
            ],
            "unmatched_target": [
                block for block in target_blocks if block.id not in aligned_target_ids
            ],
            "global_warnings": edition_level_warnings,
            "chapter_level_warnings": chapter_level_warnings,
            "chapter_warning_count": chapter_warning_count,
            "unresolved_warning_count": len(unresolved_warnings),
            "total_group_count": total_group_count,
            "ai_approved_count": ai_approved_count,
            "staff_approved_count": staff_approved_count,
            "pending_group_count": pending_group_count,
            "unmatched_source_count": unmatched_source_blocks.count(),
            "unmatched_target_count": unmatched_target_blocks.count(),
            "recent_revisions": _recent_revisions(
                edition.block_revisions.filter(block__chapter__sequence=chapter)
            ),
            "ai_run_summaries": ai_run_summaries,
            "ai_enabled": not gateway.unavailable(alignment_seat("primary")),
            "ai_estimate": alignment_estimate(edition),
        },
    )


@staff_member_required
@require_POST
def queue_ai_alignment_review(request: HttpRequest, edition_id: str) -> HttpResponse:
    edition = _inferred_alignment_edition(edition_id)
    if reason := gateway.unavailable(alignment_seat("primary")):
        messages.error(request, reason)
    else:
        prepare_ai_alignment.delay(str(edition.id))
        messages.success(
            request,
            "Hierarchical alignment and OpenAI Batch review queued. "
            "The Batch window is up to 24 hours.",
        )
    return _review_redirect(
        str(edition.id), request.POST.get("chapter", "1"), request.POST.get("filter", "")
    )


@staff_member_required
@require_POST
def confirm_ai_safe_alignments(request: HttpRequest, edition_id: str) -> HttpResponse:
    edition = _inferred_alignment_edition(edition_id)
    confirmed_count = confirm_ai_alignment_groups(edition=edition, reviewer=request.user)
    if confirmed_count:
        messages.success(request, f"Confirmed {confirmed_count} AI-approved alignment groups.")
    else:
        messages.info(request, "There are no unconfirmed AI-approved groups.")
    return _review_redirect(
        str(edition.id), request.POST.get("chapter", "1"), request.POST.get("filter", "")
    )


@staff_member_required
@require_POST
def accept_alignment_group(request: HttpRequest, edition_id: str, group_id: uuid.UUID):
    edition = _inferred_alignment_edition(edition_id)
    try:
        review_alignment_group(
            edition=edition,
            group_id=group_id,
            reviewer=request.user,
            notes=request.POST.get("notes", "").strip(),
        )
    except ValueError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "Alignment group accepted and its warnings resolved.")
    return _review_redirect(
        str(edition.id), request.POST.get("chapter", "1"), request.POST.get("filter", "")
    )


@staff_member_required
@require_POST
def accept_alignment_chapter(request: HttpRequest, edition_id: str):
    edition = _inferred_alignment_edition(edition_id)
    chapter = request.POST.get("chapter", "1")
    try:
        accepted_count = review_alignment_chapter(
            edition=edition,
            chapter=int(chapter),
            reviewer=request.user,
            notes=request.POST.get("notes", "").strip(),
        )
    except (TypeError, ValueError) as error:
        messages.error(request, str(error))
    else:
        messages.success(request, f"Accepted {accepted_count} alignment groups in chapter.")
    return _review_redirect(str(edition.id), chapter, request.POST.get("filter", ""))


@staff_member_required
@require_POST
def repair_alignment(request: HttpRequest, edition_id: str):
    edition = _inferred_alignment_edition(edition_id)
    try:
        repair_alignment_group(
            edition=edition,
            source_block_ids=[uuid.UUID(value) for value in request.POST.getlist("source_blocks")],
            target_block_ids=[uuid.UUID(value) for value in request.POST.getlist("target_blocks")],
            reviewer=request.user,
            notes=request.POST.get("notes", "").strip(),
        )
    except (ValueError, TypeError) as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "Manual alignment saved with an audit record.")
    return _review_redirect(
        str(edition.id), request.POST.get("chapter", "1"), request.POST.get("filter", "")
    )


@staff_member_required
@require_POST
def translate_alignment_gap(request: HttpRequest, edition_id: str, source_block_id: uuid.UUID):
    edition = _inferred_alignment_edition(edition_id)
    chapter = request.POST.get("chapter", "1")
    try:
        translate_coverage_gap(
            edition=edition,
            source_block_id=source_block_id,
            target_chapter_sequence=int(chapter),
            translated_text=request.POST.get("text", ""),
            editor=request.user,
            notes=request.POST.get("notes", "").strip(),
        )
    except (TypeError, ValueError) as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "Translation added and the coverage gap was aligned.")
    return _review_redirect(str(edition.id), chapter, request.POST.get("filter", ""))


@staff_member_required
@require_POST
def edit_alignment_target(request: HttpRequest, edition_id: str, block_id: uuid.UUID):
    edition = _inferred_alignment_edition(edition_id)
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
        messages.success(request, "Target text updated; sentence splitting was queued.")
    return _review_redirect(
        str(edition.id), request.POST.get("chapter", "1"), request.POST.get("filter", "")
    )
