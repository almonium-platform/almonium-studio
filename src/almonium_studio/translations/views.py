"""Staff actions that order a translation of a book or of its title and description."""

from __future__ import annotations

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST

from almonium_studio.catalog.forms import ParallelTranslationForm
from almonium_studio.catalog.models import Edition, PipelineRun
from almonium_studio.translations.ai_translation import create_parallel_translation
from almonium_studio.translations.tasks import prepare_translation, translate_edition_inline


@staff_member_required
@require_POST
def queue_metadata_translation_view(request: HttpRequest, edition_id: str) -> HttpResponse:
    """Name and describe a parallel translation from its source, in its own language."""

    from almonium_studio.translations.metadata_translation import queue_metadata_translation

    edition = get_object_or_404(Edition.objects.select_related("work"), id=edition_id)
    try:
        run = queue_metadata_translation(str(edition.id))
    except ValueError as error:
        messages.error(request, str(error))
    else:
        if run.stage == PipelineRun.Stage.TRANSLATE_READER:
            messages.success(request, f"Reader notes · {run.get_status_display()}")
            return redirect("catalog:edition-detail", edition_id=edition.id)
        messages.success(
            request,
            "The title page and chapter descriptions are already translated from the "
            "source's current values. Any pending reader notes are queued separately."
            if run.status == PipelineRun.Status.SUCCEEDED
            else "Metadata translation queued. Finished calls are reused.",
        )
    return redirect("catalog:edition-detail", edition_id=edition.id)


@staff_member_required
@require_POST
def queue_parallel_translation(request: HttpRequest, edition_id: str) -> HttpResponse:
    """Generate a block-for-block parallel edition from a canonical original."""

    source = get_object_or_404(Edition.objects.select_related("work"), id=edition_id)
    form = ParallelTranslationForm(request.POST, source_edition=source)
    if not form.is_valid():
        messages.error(request, "; ".join(form.errors.get("__all__", ["Check the form."])))
        return redirect("catalog:edition-detail", edition_id=source.id)
    try:
        edition = create_parallel_translation(
            source_edition=source,
            target_language=form.cleaned_data["target_language"],
            register=form.cleaned_data["register"],
            tier=form.cleaned_data["tier"],
        )
    except ValueError as error:
        messages.error(request, str(error))
        return redirect("catalog:edition-detail", edition_id=source.id)
    tier = form.cleaned_data["tier"]
    if form.cleaned_data["mode"] == "batch":
        prepare_translation.delay(str(edition.id), tier=tier)
        note = "Batch results can take up to 24 hours; the edition fills in when they arrive. "
    else:
        translate_edition_inline.delay(str(edition.id), tier)
        note = "Running directly; this usually finishes in a few minutes. "
    note += "Two editors then read it and it is published once their corrections are in."
    messages.success(
        request,
        f"Queued a {edition.get_language_display()} parallel translation. {note}",
    )
    return redirect("catalog:edition-detail", edition_id=edition.id)
