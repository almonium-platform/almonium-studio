"""Staff actions on a text's own quality: the scans, and what is done with a finding."""

from __future__ import annotations

import uuid

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST

from almonium_studio.catalog.findings import (
    apply_high_confidence_detached_initials,
    apply_text_quality_finding,
    dismiss_text_quality_finding,
)
from almonium_studio.catalog.models import Edition
from almonium_studio.catalog.tasks import analyze_edition_lexicon, analyze_edition_source_quality


@staff_member_required
@require_POST
def queue_lexical_analysis(request: HttpRequest, edition_id: str) -> HttpResponse:
    edition = get_object_or_404(Edition, id=edition_id)
    analyze_edition_lexicon.delay(str(edition.id))
    messages.success(request, "Lexical analysis queued.")
    return redirect("catalog:edition-detail", edition_id=edition.id)


@staff_member_required
@require_POST
def queue_source_quality_scan(request: HttpRequest, edition_id: str) -> HttpResponse:
    edition = get_object_or_404(Edition, id=edition_id)
    analyze_edition_source_quality.delay(str(edition.id))
    messages.success(request, "Source-text QA scan queued.")
    return redirect("catalog:edition-detail", edition_id=edition.id)


@staff_member_required
@require_POST
def approve_detached_initials(request: HttpRequest, edition_id: str) -> HttpResponse:
    edition = get_object_or_404(Edition, id=edition_id)
    try:
        revisions = apply_high_confidence_detached_initials(
            edition=edition,
            reviewer=request.user,
        )
    except ValueError as error:
        messages.error(request, str(error))
    else:
        messages.success(
            request,
            f"Applied {len(revisions)} detached-initial corrections with audit revisions; "
            "derived data refresh queued.",
        )
    return redirect("catalog:edition-detail", edition_id=edition.id)


@staff_member_required
@require_POST
def apply_source_quality_finding(
    request: HttpRequest, edition_id: str, finding_id: uuid.UUID
) -> HttpResponse:
    edition = get_object_or_404(Edition, id=edition_id)
    try:
        apply_text_quality_finding(
            edition=edition,
            finding_id=finding_id,
            replacement=request.POST.get("replacement", ""),
            reviewer=request.user,
            notes=request.POST.get("notes", "").strip(),
        )
    except ValueError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "Correction applied with an audit revision; refresh queued.")
    return redirect("catalog:edition-detail", edition_id=edition.id)


@staff_member_required
@require_POST
def reopen_source_quality_finding(
    request: HttpRequest, edition_id: str, finding_id: uuid.UUID
) -> HttpResponse:
    from almonium_studio.catalog.findings import reopen_text_quality_finding

    edition = get_object_or_404(Edition, id=edition_id)
    try:
        reopen_text_quality_finding(edition=edition, finding_id=finding_id, reviewer=request.user)
    except ValueError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "Finding reopened.")
    return redirect("catalog:edition-detail", edition_id=edition.id)


@staff_member_required
@require_POST
def edit_finding_block(
    request: HttpRequest, edition_id: str, finding_id: uuid.UUID
) -> HttpResponse:
    from almonium_studio.catalog.findings import apply_finding_with_block_text

    edition = get_object_or_404(Edition, id=edition_id)
    try:
        apply_finding_with_block_text(
            edition=edition,
            finding_id=finding_id,
            revised_text=request.POST.get("text", ""),
            reviewer=request.user,
            notes=request.POST.get("notes", "").strip(),
        )
    except ValueError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "Block revised and the finding closed; refresh queued.")
    return redirect("catalog:edition-detail", edition_id=edition.id)


@staff_member_required
@require_POST
def dismiss_source_quality_finding(
    request: HttpRequest, edition_id: str, finding_id: uuid.UUID
) -> HttpResponse:
    edition = get_object_or_404(Edition, id=edition_id)
    try:
        dismiss_text_quality_finding(
            edition=edition,
            finding_id=finding_id,
            reviewer=request.user,
        )
    except ValueError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "Finding dismissed.")
    return redirect("catalog:edition-detail", edition_id=edition.id)
