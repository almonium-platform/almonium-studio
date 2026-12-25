"""Staff actions on the chapter analysis."""

from __future__ import annotations

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST

from almonium_studio.catalog.models import Edition, PipelineRun
from almonium_studio.difficulty.chapter_analysis import queue_analysis
from almonium_studio.difficulty.chapter_projections import queue_projection_refresh


@staff_member_required
@require_POST
def queue_chapter_analysis(request: HttpRequest, edition_id: str) -> HttpResponse:
    edition = get_object_or_404(Edition.objects.select_related("work"), id=edition_id)
    try:
        run = queue_analysis(str(edition.id))
    except ValueError as error:
        messages.error(request, str(error))
    else:
        messages.success(
            request,
            "Current chapter analysis is complete; refreshing its projections from saved results."
            if run.status == PipelineRun.Status.SUCCEEDED
            else "Chapter analysis queued. Validated windows are reused on retry. "
            "Reload to see progress and proposals; the editorial level is unchanged.",
        )
    return redirect("catalog:edition-detail", edition_id=edition.id)


@staff_member_required
@require_POST
def refresh_chapter_projections(request: HttpRequest, edition_id: str) -> HttpResponse:
    get_object_or_404(Edition, id=edition_id)
    try:
        queue_projection_refresh(str(edition_id))
    except ValueError as error:
        messages.error(request, str(error))
    else:
        messages.success(
            request, "Projection refresh queued. This uses saved results, with no AI calls."
        )
    return redirect("catalog:edition-detail", edition_id=edition_id)
