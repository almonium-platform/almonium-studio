from django.conf import settings
from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_POST

from almonium_studio.alignment.offline_sentence_alignment import available_models
from almonium_studio.alignment.parallel_content import common_origin, inherited_payload
from almonium_studio.alignment.sentence_rows import LOW, chapter_rows, short_model
from almonium_studio.catalog.models import Edition, Work
from almonium_studio.processing.sentence_correspondence import VERSION


def _cost_note():
    if settings.NLP_EMBEDDING_BACKEND == "modal":
        return "Embedded on a Modal GPU, billed per second."
    return "No paid API calls."


@staff_member_required
@require_http_methods(["GET", "POST"])
def sentence_preview(request, edition_id, other_id):
    editions = Edition.objects.filter(work__visibility=Work.Visibility.PUBLIC)
    primary = get_object_or_404(editions, pk=edition_id)
    secondary = get_object_or_404(editions, pk=other_id, work=primary.work)
    payload = inherited_payload(primary, secondary)
    if payload is None:
        raise Http404("No complete inherited pair")
    # Both made from a third edition: the page shows their join through it, and what it
    # offers is a model's reading of the join's unconfirmed stretches, not a job of the pair.
    origin = common_origin(primary, secondary)
    if request.method == "POST" and origin is not None:
        from almonium_studio.alignment.sentence_adjudication import queue_joined

        if reason := queue_joined(primary, secondary):
            messages.error(request, reason)
        else:
            messages.success(
                request,
                "A model is reading this pair's unconfirmed stretches; each is bought once. "
                "Reload in a minute.",
            )
        return redirect(request.get_full_path())
    if request.method == "POST":
        from almonium_studio.alignment.offline_sentence_alignment import queue_alignment

        try:
            run = queue_alignment(primary.id, secondary.id, model=request.POST.get("model") or None)
            messages.success(
                request,
                f"Offline sentence alignment: {run.get_status_display()}. {_cost_note()}",
            )
        except ValueError as error:
            messages.error(request, str(error))
        return redirect(request.get_full_path())
    chapters = list(primary.chapters.order_by("sequence"))
    try:
        chapter = int(request.GET.get("chapter", chapters[0].sequence))
    except ValueError:
        raise Http404("Invalid chapter") from None
    aligned_chapters = {b["chapter"] for b in payload["blocks"] if b.get("alignment_provenance")}
    blocks = [b for b in payload["blocks"] if b["chapter"] == chapter]
    rows, stats = chapter_rows(blocks, primary, secondary)
    positions = {item.sequence: index for index, item in enumerate(chapters)}
    index = positions.get(chapter)
    models = available_models()
    unread, model_costs = None, {}
    if origin is not None:
        from almonium_studio.alignment.sentence_adjudication import joined_unread

        unread = joined_unread(primary, secondary, payload)
    else:
        from almonium_studio.alignment.parallel_status import pair_status
        from almonium_studio.spending import estimates

        embed_chars = pair_status(primary, secondary)["embed_chars"]
        model_costs = {model: estimates.offline_alignment(embed_chars, model) for model in models}
    return render(
        request,
        "catalog/sentence_preview.html",
        {
            "rows": rows,
            "stats": stats,
            "paragraphs": request.GET.get("view") == "paragraphs",
            "other_aligned": len(aligned_chapters - {chapter}),
            "models": [{"id": model, "label": short_model(model)} for model in models],
            "default_model": "sentence-transformers/LaBSE"
            if "sentence-transformers/LaBSE" in models
            else models[0],
            "model_costs": model_costs if any(model_costs.values()) else None,
            "on_modal": settings.NLP_EMBEDDING_BACKEND == "modal",
            "primary": primary,
            "secondary": secondary,
            "origin": origin,
            "unread": unread,
            "primary_level": primary.cefr_level,
            "secondary_level": secondary.cefr_level,
            "chapters": chapters,
            "chapter": chapter,
            "current_chapter": chapters[index] if index is not None else None,
            "previous_chapter": chapters[index - 1] if index else None,
            "next_chapter": (
                chapters[index + 1] if index is not None and index + 1 < len(chapters) else None
            ),
            "low_threshold": round(LOW * 100),
            "alignment_run": primary.pipeline_runs.filter(
                summary__method=VERSION, summary__secondary_id=str(secondary.id)
            ).first(),
        },
    )


@staff_member_required
@require_POST
def queue_sentence_alignment(request, edition_id, other_id):
    """Queue the offline sentence job for one companion pair from the edition page."""

    from almonium_studio.alignment.offline_sentence_alignment import queue_alignment

    edition = get_object_or_404(Edition, pk=edition_id)
    other = get_object_or_404(Edition, pk=other_id, work=edition.work)
    try:
        run = queue_alignment(edition.id, other.id, model=request.POST.get("model") or None)
        messages.success(
            request,
            f"Offline sentence alignment with {other.language.upper()}: "
            f"{run.get_status_display()}. {_cost_note()}",
        )
    except ValueError as error:
        messages.error(request, str(error))
    return redirect(reverse("catalog:edition-detail", args=[edition.id]) + "#parallel-companions")
