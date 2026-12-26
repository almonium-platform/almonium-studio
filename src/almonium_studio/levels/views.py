"""Staff actions on adapted editions: pilots, whole books, the floor probe, the fidelity audit."""

from __future__ import annotations

import uuid

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from almonium_studio.catalog.models import Chapter, Edition, PipelineRun, Work
from almonium_studio.levels.adaptation import PILOT_VERSIONS, pilot_context, queue_pilot


@staff_member_required
@require_POST
def queue_book_adaptation(request: HttpRequest, edition_id: str) -> HttpResponse:
    from almonium_studio.levels.book_adaptation import queue_book

    edition = get_object_or_404(Edition, pk=edition_id, work__visibility=Work.Visibility.PUBLIC)
    try:
        target_level = request.POST.get("target_level", "B2")
        if target_level not in {"B1", "B2"}:
            raise ValueError("Choose B1 or B2 from the level ladder.")
        run = queue_book(edition.id, target_level=target_level)
    except ValueError as error:
        messages.error(request, str(error))
        return redirect("catalog:edition-detail", edition_id=edition.id)
    messages.success(
        request,
        f"{run.summary['target_level']} edition queued. Completed chunks are reused; "
        "publication requires review.",
    )
    return redirect("catalog:edition-detail", edition_id=run.edition_id)


@staff_member_required
@require_POST
def queue_floor_probe(request: HttpRequest, edition_id: str) -> HttpResponse:
    from almonium_studio.levels.adaptation_floor import queue_probe

    edition = get_object_or_404(Edition, pk=edition_id, work__visibility=Work.Visibility.PUBLIC)
    try:
        run = queue_probe(
            edition.id,
            request.POST.get("target_level", ""),
            again=request.POST.get("again") == "1",
            afresh=request.POST.get("afresh") == "1",
        )
    except ValueError as error:
        messages.error(request, str(error))
    else:
        messages.success(
            request,
            f"{run.summary['target_level']} probe queued on "
            f"{len(run.summary['chapters'])} chapters: each is generated, judged blind "
            "and audited for fidelity. The verdict appears on the ladder.",
        )
    return redirect("catalog:edition-detail", edition_id=edition.id)


@staff_member_required
@require_POST
def queue_fidelity_audit(request: HttpRequest, edition_id: str) -> HttpResponse:
    from almonium_studio.levels.fidelity_audit import queue_edition_audit

    edition = get_object_or_404(Edition, pk=edition_id, work__visibility=Work.Visibility.PUBLIC)
    try:
        run = queue_edition_audit(edition.id)
    except ValueError as error:
        messages.error(request, str(error))
    else:
        messages.success(
            request,
            f"Fidelity audit {run.get_status_display().lower()}: {run.summary['chapters']} "
            "chapters read beside the source. Each finding can be applied or dismissed.",
        )
    return redirect("catalog:edition-detail", edition_id=edition.id)


def _severities(request: HttpRequest) -> list[str]:
    chosen = [
        s for s in request.POST.getlist("severity") if s in ("material", "minor", "uncertain")
    ]
    return chosen or ["material", "minor", "uncertain"]


@staff_member_required
@require_POST
def apply_fidelity_findings_view(request: HttpRequest, edition_id: str) -> HttpResponse:
    from almonium_studio.catalog.findings import apply_fidelity_findings

    edition = get_object_or_404(Edition, pk=edition_id, work__visibility=Work.Visibility.PUBLIC)
    if not request.POST.get("confirm"):
        messages.error(request, "Tick the confirmation before applying suggestions in bulk.")
        return redirect("catalog:edition-detail", edition_id=edition.id)
    try:
        count = apply_fidelity_findings(
            edition=edition, reviewer=request.user, severities=_severities(request)
        )
    except ValueError as error:
        messages.error(request, str(error))
    else:
        messages.success(
            request,
            f"Applied {count} fidelity suggestion{'' if count == 1 else 's'} as audited "
            "revisions; sentence, vocabulary "
            "and difficulty refresh are queued, and the audit needs running again on the "
            "changed chapters.",
        )
    return redirect("catalog:edition-detail", edition_id=edition.id)


@staff_member_required
@require_POST
def dismiss_fidelity_findings_view(request: HttpRequest, edition_id: str) -> HttpResponse:
    from almonium_studio.catalog.findings import dismiss_fidelity_findings

    edition = get_object_or_404(Edition, pk=edition_id, work__visibility=Work.Visibility.PUBLIC)
    if not request.POST.get("confirm"):
        messages.error(request, "Tick the confirmation before dismissing findings in bulk.")
        return redirect("catalog:edition-detail", edition_id=edition.id)
    try:
        count = dismiss_fidelity_findings(
            edition=edition, reviewer=request.user, severities=_severities(request)
        )
    except ValueError as error:
        messages.error(request, str(error))
    else:
        messages.success(
            request,
            f"Dismissed {count} fidelity finding{'' if count == 1 else 's'} as acceptable wording.",
        )
    return redirect("catalog:edition-detail", edition_id=edition.id)


@staff_member_required
@require_POST
def queue_adaptation_pilot(request: HttpRequest, edition_id: str) -> HttpResponse:
    edition = get_object_or_404(Edition, pk=edition_id, work__visibility=Work.Visibility.PUBLIC)
    try:
        chapter_id = uuid.UUID(request.POST.get("chapter_id", ""))
    except (ValueError, AttributeError):
        messages.error(request, "Choose a source chapter.")
        return redirect("catalog:edition-detail", edition_id=edition.id)
    chapter = get_object_or_404(edition.chapters, pk=chapter_id)
    try:
        target_level = request.POST.get("target_level", "B2")
        if target_level not in {"B1", "B2"}:
            raise ValueError("Choose B1 or B2 from the level ladder.")
        run = queue_pilot(
            str(edition.id),
            str(chapter.id),
            target_level=target_level,
            editorial_feedback=request.POST.get("editorial_feedback", ""),
        )
    except ValueError as error:
        messages.error(request, str(error))
        return redirect("catalog:edition-detail", edition_id=edition.id)
    return redirect("catalog:adaptation-pilot", edition_id=edition.id, run_id=run.id)


@staff_member_required
@require_POST
def queue_modernisation_advice_view(request: HttpRequest, edition_id: str) -> HttpResponse:
    from almonium_studio.levels.modernisation import queue_advice

    edition = get_object_or_404(Edition, pk=edition_id, work__visibility=Work.Visibility.PUBLIC)
    try:
        queue_advice(edition.id)
    except ValueError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "Modernisation advice queued. The original remains unchanged.")
    return redirect("catalog:edition-detail", edition_id=edition.id)


@staff_member_required
@require_POST
def queue_modernisation_pilot_view(request: HttpRequest, edition_id: str) -> HttpResponse:
    from almonium_studio.levels.modernisation import recommended_now

    edition = get_object_or_404(Edition, pk=edition_id, work__visibility=Work.Visibility.PUBLIC)
    try:
        if not recommended_now(edition):
            raise ValueError("Current positive advice is required before a modernisation sample.")
        chapter_id = uuid.UUID(request.POST.get("chapter_id", ""))
        if not edition.chapters.filter(pk=chapter_id).exists():
            raise ValueError("Choose a chapter from this edition.")
        run = queue_pilot(
            edition.id,
            chapter_id,
            target_level=edition.cefr_level,
        )
    except (ValueError, AttributeError) as error:
        messages.error(request, str(error))
        return redirect("catalog:edition-detail", edition_id=edition.id)
    return redirect("catalog:adaptation-pilot", edition_id=edition.id, run_id=run.id)


@staff_member_required
@require_POST
def queue_modernisation_book_view(request: HttpRequest, edition_id: str) -> HttpResponse:
    from almonium_studio.levels.book_adaptation import queue_book
    from almonium_studio.levels.modernisation import ready_to_generate

    edition = get_object_or_404(Edition, pk=edition_id, work__visibility=Work.Visibility.PUBLIC)
    try:
        if not ready_to_generate(edition):
            raise ValueError(
                "A current positive recommendation and a clean judged pilot are required."
            )
        run = queue_book(edition.id, target_level=edition.cefr_level)
    except ValueError as error:
        messages.error(request, str(error))
        return redirect("catalog:edition-detail", edition_id=edition.id)
    messages.success(request, "Same-level modernized edition queued for review.")
    return redirect("catalog:edition-detail", edition_id=run.edition_id)


@staff_member_required
def adaptation_pilot(request: HttpRequest, edition_id: str, run_id: str) -> HttpResponse:
    run = get_object_or_404(
        PipelineRun.objects.select_related("edition"),
        pk=run_id,
        edition_id=edition_id,
        edition__work__visibility=Work.Visibility.PUBLIC,
        processor_version__in=PILOT_VERSIONS,
        stage=PipelineRun.Stage.ADAPT,
    )
    from almonium_studio.levels.pilot_application import chapter_revision

    context = pilot_context(run)
    choices = []
    if not context["stale"] and run.status == "succeeded" and run.summary.get("block_ids") is None:
        source_chapter = run.edition.chapters.filter(pk=run.summary["chapter_id"]).first()
        if source_chapter:
            for edition in run.edition.derived_editions.filter(
                edition_type="adaptation",
                language=run.edition.language,
                status__in=["draft", "review", "ready"],
                withdrawal_requested_at__isnull=True,
            ):
                chapter = edition.chapters.filter(sequence=source_chapter.sequence).first()
                from almonium_studio.levels.adaptation_quality import adaptation_target

                if chapter and adaptation_target(edition) == run.summary.get("target_level"):
                    choices.append(
                        {"edition": edition, "value": f"{edition.id}:{chapter_revision(chapter)}"}
                    )
    context["application_targets"] = choices
    return render(request, "catalog/adaptation_pilot.html", context)


@staff_member_required
@require_POST
def apply_adaptation_pilot(request: HttpRequest, edition_id: str, run_id: str) -> HttpResponse:
    from almonium_studio.levels.pilot_application import apply_pilot

    get_object_or_404(
        PipelineRun,
        pk=run_id,
        edition_id=edition_id,
        edition__work__visibility="public",
        processor_version__in=PILOT_VERSIONS,
    )
    try:
        target_id, revision = request.POST.get("target_choice", "").split(":", 1)
        count = apply_pilot(
            pilot_id=run_id,
            target_id=uuid.UUID(target_id),
            expected_revision=revision,
            editor=request.user,
            notes=request.POST.get("notes", ""),
        )
    except (ValueError, Edition.DoesNotExist, Chapter.DoesNotExist) as error:
        messages.error(
            request,
            str(error)
            if isinstance(error, ValueError)
            else "The selected edition or chapter is unavailable.",
        )
        return redirect("catalog:adaptation-pilot", edition_id=edition_id, run_id=run_id)
    messages.success(
        request,
        f"Applied {count} block changes. The edition remains in review; fresh analysis is queued.",
    )
    return redirect("catalog:edition-detail", edition_id=target_id)
