from __future__ import annotations

import re
import uuid
from collections import defaultdict
from urllib.parse import quote

from django.conf import settings
from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.core.paginator import Paginator
from django.db import connection
from django.db.models import Count, Q, Sum
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from almonium_studio import __version__
from almonium_studio.ai import gateway
from almonium_studio.alignment.ai_alignment import tier_seat as alignment_seat
from almonium_studio.alignment.alignment_overview import alignment_overview
from almonium_studio.alignment.tasks import align_edition_to_source, prepare_ai_alignment
from almonium_studio.catalog.catalogue import (
    catalogue_groups,
    catalogue_page,
    import_rows,
)
from almonium_studio.catalog.forms import (
    EditionMetadataForm,
    EditionPurgeForm,
    EditionUploadForm,
    ParallelTranslationForm,
)
from almonium_studio.catalog.metadata import (
    METADATA_FIELDS,
    PROVENANCE_AI,
    PROVENANCE_SOURCE,
    confirm_metadata,
    form_provenance,
    has_provisional_slug,
    metadata_seat,
)
from almonium_studio.catalog.models import (
    AlignmentGroupReview,
    BlockAlignment,
    Chapter,
    ChapterAlignment,
    ContentBlock,
    Edition,
    EditionTombstone,
    GlossNote,
    PipelineRun,
    PlanRouting,
    QAWarning,
    SourceDownload,
    TextQualityFinding,
    Work,
)
from almonium_studio.catalog.review_items import review_items
from almonium_studio.catalog.services import (
    BULK_DETACHED_INITIAL_MIN_CONFIDENCE,
    apply_high_confidence_detached_initials,
    apply_text_quality_finding,
    complete_review,
    confirm_ai_alignment_groups,
    dismiss_text_quality_finding,
    release_private_import,
    repair_alignment_group,
    resolve_review_warning,
    resolve_review_warnings,
    review_alignment_chapter,
    review_alignment_group,
    revise_block_text,
    translate_coverage_gap,
)
from almonium_studio.catalog.tasks import analyze_edition_lexicon, analyze_edition_source_quality
from almonium_studio.difficulty import difficulty_notes
from almonium_studio.difficulty.chapter_analysis import analysis_context, queue_analysis
from almonium_studio.difficulty.chapter_projections import (
    queue_projection_refresh,
    set_chapter_role,
)
from almonium_studio.levels.adaptation import (
    PILOT_VERSIONS,
    pilot_context,
    queue_pilot,
)
from almonium_studio.levels.adaptation import (
    TARGET_LEVEL as ADAPTATION_TARGET_LEVEL,
)
from almonium_studio.publishing.gate import (
    publication_blocker,
    publication_stale,
    unpublish_blocker,
)
from almonium_studio.publishing.promotion import (
    promotion_blocker,
    promotion_chain,
    promotion_target,
    promotion_targets,
)
from almonium_studio.publishing.publication import vocabulary_profile
from almonium_studio.publishing.tasks import promote_edition, publish_edition, withdraw_edition
from almonium_studio.sources.tasks import (
    detect_edition_metadata,
    process_book_pipeline,
    process_normalized_edition,
    retry_source_download,
)
from almonium_studio.spending.plan_meters import (
    PlanMeter,
    archived_plan_meters,
    key_providers,
    plan_meters,
    plan_routing,
)
from almonium_studio.spending.spend_guard import latest_report, summary_line
from almonium_studio.storage import backups
from almonium_studio.storage.purge import purge_edition, removal_blocker
from almonium_studio.translations.ai_translation import (
    create_parallel_translation,
    last_translation_mode,
    last_translation_tier,
)
from almonium_studio.translations.ai_translation import tier_seat as translation_seat
from almonium_studio.translations.tasks import prepare_translation, translate_edition_inline


@staff_member_required
def dashboard(request: HttpRequest) -> HttpResponse:
    catalogue = catalogue_page(request.GET, catalogue_groups(Work.Visibility.PUBLIC))
    return render(
        request,
        "catalog/dashboard.html",
        {
            "catalogue": catalogue,
            "groups": catalogue.groups,
            "summary": catalogue.summary,
            "meters": (meters := plan_meters()),
            "archived_meters": archived_plan_meters(),
            "routing": plan_routing(meters),
            "key_providers": key_providers(),
            "guard": _guard_context(),
            "budgets": _budgets_context(),
            "factory": _factory_context(),
            "alignment": alignment_overview(),
            "sync": _promotion_sync_context(request),
            "peer_sync": _peer_sync_context(),
            "backups": backups.status(),
            **_entries_context(),
        },
    )


def _promotion_sync_context(request: HttpRequest) -> dict:
    """Local ready count, per-target promotion counts, and any remote check in session."""

    from almonium_studio.publishing.release_state import promotion_sync_summary

    remote_checks = request.session.get("promotion_sync") or {}
    targets = promotion_sync_summary(remote_checks)
    in_flight = set(
        PipelineRun.objects.filter(
            stage=PipelineRun.Stage.PUBLISH,
            status__in=[PipelineRun.Status.QUEUED, PipelineRun.Status.RUNNING],
            edition__work__visibility=Work.Visibility.PUBLIC,
        ).values_list("edition_id", flat=True)
    )
    ready_count = (
        Edition.objects.filter(
            work__visibility=Work.Visibility.PUBLIC,
            status=Edition.Status.READY,
        )
        .exclude(id__in=in_flight)
        .count()
    )
    return {
        "targets": targets,
        "publish_total": ready_count,
        "publish_ready": ready_count,
        "publish_stale": 0,
        "publish_queued": len(in_flight),
        "has_newer": any(row["remote"] and row["remote"].get("newer_on_target") for row in targets),
        "has_pull": any(row["pull_count"] for row in targets),
        "has_error": any(row["remote"] and row["remote"].get("error") for row in targets),
    }


def _peer_sync_context() -> dict:
    """The sync between environments, for the dashboard's panel (publishing/sync.py)."""

    from almonium_studio.publishing import sync
    from almonium_studio.publishing.release_state import publish_switch

    return {
        "peers": sync.status(),
        "held": sync.held_removals(),
        "push": settings.SYNC_PUSH,
        "switch": publish_switch(),
        "kept": Edition.objects.filter(status=Edition.Status.READY, keep_unpublished=True).count(),
    }


def _entries_context() -> dict:
    """The dictionary's entry writers and what they have written, for the dashboard's panel."""

    from almonium_studio.catalog.models import LexiconWriter
    from almonium_studio.dictionary import lexicon_writers
    from almonium_studio.dictionary.lexicon_status import lexicon_status

    writers = list(LexiconWriter.objects.all())
    on = sum(writer.running for writer in writers)
    return {
        "entries": lexicon_status(),
        "writers": writers,
        "writer_choices": lexicon_writers.choices(),
        "entry_writers": {"on": on, "off": len(writers) - on},
        "lexicon_publish": lexicon_writers.publish_summary(),
    }


def _factory_context() -> dict:
    """The factory's switch, where this host has one, and every book under way."""

    from almonium_studio.productions import factory
    from almonium_studio.productions.production import held

    queue = factory.queue()
    return {
        "held": len(held()),
        "enabled": settings.FACTORY_ENABLED,
        "switch": factory.switch(),
        "queue": queue,
        "paused_count": sum(row["paused"] for row in queue),
        "max": settings.FACTORY_MAX_PRODUCTIONS,
    }


def _budgets_context() -> dict:
    """Each provider's month against its cap, for the dashboard's spending panel."""

    from almonium_studio.spending import budgets

    lines = budgets.overview()
    return {
        "lines": lines,
        "month": budgets.month_start(),
        "reached": [line.name for line in lines if line.reached],
    }


def _guard_context() -> dict | None:
    """The newest spend-guard report for the dashboard line, or None before the first run."""

    report = latest_report()
    if report is None:
        return None
    return {"report": report, "line": summary_line(report), "clean": report.clean}


@staff_member_required
def private_imports(request: HttpRequest) -> HttpResponse:
    return render(request, "catalog/private_imports.html", {"rows": import_rows()})


@staff_member_required
def removed_books(request: HttpRequest) -> HttpResponse:
    """Where a removed book's record lives once the book itself is gone.

    A purge deletes the edition, so every other page can only show its absence.
    Here are the tombstones removals leave behind, and above them the
    withdrawals Almonium has not confirmed yet — the only place a withdrawal
    that never completed is visible.
    """

    from almonium_studio.publishing.sync import held_removals as sync_held_removals

    tombstones = (
        EditionTombstone.objects.select_related("purged_by")
        .annotate(ai_run_count=Count("ai_runs"), ai_cost_usd=Sum("ai_runs__estimated_cost_usd"))
        .order_by("-purged_at")
    )
    page = Paginator(tombstones, 50).get_page(request.GET.get("page"))
    return render(
        request,
        "catalog/removed.html",
        {
            "held_until": {row["tombstone"].id: row["spreads_at"] for row in sync_held_removals()},
            "syncing": bool(settings.SYNC_PEERS),
            "page": page,
            "removed_count": page.paginator.count,
            "withdrawing": (
                Edition.objects.filter(withdrawal_requested_at__isnull=False)
                .select_related("work", "withdrawal_requested_by")
                .order_by("withdrawal_requested_at")
            ),
        },
    )


@staff_member_required
def upload_source(request: HttpRequest) -> HttpResponse:
    form = EditionUploadForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        edition = form.save()
        label = edition.title or form.cleaned_data["source_file"].name
        messages.success(
            request,
            f"Queued source ingestion for {label}. "
            "Title, author, language, and slugs are detected from the file; "
            "confirm them on this page once processing finishes.",
        )
        return redirect("catalog:edition-detail", edition_id=edition.id)
    return render(request, "catalog/upload.html", {"form": form})


@staff_member_required
@require_POST
def confirm_edition_metadata(request: HttpRequest, edition_id: str) -> HttpResponse:
    edition = get_object_or_404(Edition.objects.select_related("work"), id=edition_id)
    if edition.work.visibility == Work.Visibility.PRIVATE:
        messages.error(request, "Private imports are confirmed by their owner in Almonium.")
        return redirect("catalog:edition-detail", edition_id=edition.id)
    form = EditionMetadataForm.for_edition(edition, request.POST)
    if not form.is_valid():
        messages.error(request, "Fix the highlighted metadata fields.")
        return _render_edition_detail(request, edition, metadata_form=form)
    data = form.cleaned_data
    language_changed = confirm_metadata(
        edition,
        title=data["edition_title"],
        work_title=data["work_title"],
        author=data["author"],
        description=data["description"],
        language=data["language"],
        original_language=data["original_language"],
        publication_year=data["publication_year"],
        clear_publication_year=data["publication_year"] is None,
        work_slug=data["work_slug"],
        edition_slug=data["edition_slug"],
        cover_url=data["cover_url"],
        cefr_level=data["cefr_level"] or None,
        clear_cefr_level=not data["cefr_level"],
    )
    note = ""
    if language_changed:
        note = " Sentence splitting is re-running for the new language."
    elif publication_stale(edition) and not publication_blocker(edition):
        # A published book keeps the old title on the website until it is
        # sent again; the editor confirmed, so send it now.
        publish_edition.delay(str(edition.id))
        note = " Almonium is being updated with these values."
    messages.success(request, "Metadata confirmed." + note)
    return redirect("catalog:edition-detail", edition_id=edition.id)


@staff_member_required
@require_POST
def queue_metadata_detection(request: HttpRequest, edition_id: str) -> HttpResponse:
    """Run the metadata stage on a book that missed it: the model fills the open fields."""

    edition = get_object_or_404(Edition.objects.select_related("work"), id=edition_id)
    if edition.work.visibility == Work.Visibility.PRIVATE:
        messages.error(request, "Private imports are confirmed by their owner in Almonium.")
    elif reason := gateway.unavailable(metadata_seat()):
        messages.error(request, f"There is no model to ask: {reason}")
    elif not edition.blocks.exists():
        messages.error(request, "Nothing to read yet: the source has not been ingested.")
    else:
        detect_edition_metadata.delay(str(edition.id), rerun=True)
        messages.success(
            request,
            "Metadata detection queued. Reload in a moment: detected values are labelled "
            "and wait for your confirmation. Fields you confirmed before are kept.",
        )
    return redirect("catalog:edition-detail", edition_id=edition.id)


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
        run = queue_probe(edition.id, request.POST.get("target_level", ""))
    except ValueError as error:
        messages.error(request, str(error))
    else:
        messages.success(
            request,
            f"{run.summary['target_level']} probe queued on "
            f"{len(run.summary['chapters'])} chapter(s): each is generated, judged blind "
            "and audited for fidelity. The verdict appears on the ladder.",
        )
    return redirect("catalog:edition-detail", edition_id=edition.id)


@staff_member_required
@require_POST
def queue_production_view(request: HttpRequest, edition_id: str) -> HttpResponse:
    from almonium_studio.productions.production import queue_production

    edition = get_object_or_404(Edition, pk=edition_id, work__visibility=Work.Visibility.PUBLIC)
    if not request.POST.get("confirm"):
        messages.error(
            request, "Tick the confirmation: a production signs editions off without a person."
        )
        return redirect("catalog:edition-detail", edition_id=edition.id)
    try:
        run = queue_production(
            edition.id,
            request.POST.getlist("levels"),
            languages=request.POST.get("languages", "").replace(" ", "").split(","),
        )
    except ValueError as error:
        messages.error(request, str(error))
    else:
        made = [*run.summary["levels"], *run.summary.get("languages", [])]
        messages.success(
            request,
            f"Production of {', '.join(made)} started. Each level is probed, written, read by "
            "the judges, mended, audited and corrected in turn, and each language translated, "
            "read by two editors and corrected; this panel shows where it is and, at the end, "
            "whether each is ready or held and why.",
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
            "chapter(s) read beside the source. Each finding can be applied or dismissed.",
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
    from almonium_studio.catalog.services import apply_fidelity_findings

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
            f"Applied {count} fidelity suggestion(s) as audited revisions; sentence, vocabulary "
            "and difficulty refresh are queued, and the audit needs running again on the "
            "changed chapters.",
        )
    return redirect("catalog:edition-detail", edition_id=edition.id)


@staff_member_required
@require_POST
def dismiss_fidelity_findings_view(request: HttpRequest, edition_id: str) -> HttpResponse:
    from almonium_studio.catalog.services import dismiss_fidelity_findings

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
        messages.success(request, f"Dismissed {count} fidelity finding(s) as acceptable wording.")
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


@staff_member_required
@require_POST
def update_chapter_role(request: HttpRequest, edition_id: str, chapter_id: str) -> HttpResponse:
    get_object_or_404(Edition, id=edition_id)
    try:
        set_chapter_role(str(edition_id), str(chapter_id), request.POST.get("analysis_role", ""))
    except ValueError as error:
        messages.error(request, str(error))
    else:
        messages.success(
            request, "Chapter role saved. Refresh projections to update the book estimate."
        )
    return redirect("catalog:edition-detail", edition_id=edition_id)


@staff_member_required
def edition_detail(request: HttpRequest, edition_id: str) -> HttpResponse:
    edition = get_object_or_404(
        Edition.objects.select_related("work", "source_edition").prefetch_related(
            "warnings",
            "pipeline_runs",
            "chapters",
            "review_decisions__reviewer",
            "artifacts",
            "text_quality_findings__block",
            "block_revisions__editor",
        ),
        id=edition_id,
    )
    return _render_edition_detail(request, edition)


def _metadata_state(edition: Edition) -> str:
    """pending → detected → confirmed; a confirmation covers every detected value."""

    work = edition.work
    detected_values = {
        source for name, source in work.metadata_provenance.items() if name in METADATA_FIELDS
    } & {PROVENANCE_AI, PROVENANCE_SOURCE}
    if work.metadata_confirmed_at and not detected_values:
        return "confirmed"
    if work.metadata_detected_at:
        return "detected"
    return "pending"


def _render_edition_detail(
    request: HttpRequest, edition: Edition, *, metadata_form: EditionMetadataForm | None = None
) -> HttpResponse:
    from almonium_studio.extras.glosses import current as current_gloss
    from almonium_studio.levels.adaptation_floor import ladder_context
    from almonium_studio.levels.adaptation_quality import adaptation_quality
    from almonium_studio.levels.fidelity_audit import audit_context
    from almonium_studio.levels.modernisation import ready_to_generate, recommended_now
    from almonium_studio.translations import translation_cefr

    assessment = analysis_context(edition)
    assessment.update(adaptation_quality(edition, assessment))
    if edition.work.visibility == Work.Visibility.PUBLIC:
        if edition.edition_type == Edition.EditionType.ADAPTATION:
            assessment.update(audit_context(edition))
        else:
            assessment.update(ladder_context(edition, assessment))
            from almonium_studio.productions.production import production_context

            assessment.update(production_context(edition))
            if edition.edition_type == Edition.EditionType.MACHINE_TRANSLATION:
                # A reviewed translation shows its findings in the same panel.
                assessment.update(audit_context(edition))
    from almonium_studio.difficulty.difficulty_panel import cited_block_ids, difficulty_panel

    cited = cited_block_ids(assessment)
    blocks = dict(
        edition.blocks.filter(block_id__in=cited).values_list("block_id", "id") if cited else []
    )
    assessment["difficulty_panel"] = difficulty_panel(assessment, blocks)
    if assessment.get("chapter_analysis_run"):
        # Only calls this run made: windows it reused were billed to earlier runs.
        assessment["chapter_analysis_spend"] = assessment["chapter_analysis_run"].ai_runs.aggregate(
            calls=Count("id"),
            usd=Sum("estimated_cost_usd"),
            input_tokens=Sum("input_tokens"),
            output_tokens=Sum("output_tokens"),
        )
    pipeline_runs = list(
        edition.pipeline_runs.annotate(
            ai_call_count=Count("ai_runs", distinct=True),
            ai_cost_usd=Sum("ai_runs__estimated_cost_usd"),
            ai_input_tokens=Sum("ai_runs__input_tokens"),
            ai_output_tokens=Sum("ai_runs__output_tokens"),
        )
        # Meta.ordering is dropped on grouped queries; newest first is what the
        # page's "Last:" label, run split and promotion history all assume.
        .order_by("-created_at", "-id")
    )
    active_runs = [
        run
        for run in pipeline_runs
        if run.status in (PipelineRun.Status.QUEUED, PipelineRun.Status.RUNNING)
    ]
    source_qa_artifacts = edition.artifacts.filter(kind="source_qa")
    source_qa_artifact = source_qa_artifacts.filter(is_current=True).first()
    text_quality_findings = edition.text_quality_findings.filter(
        status=TextQualityFinding.Status.OPEN
    ).exclude(code__startswith="fidelity_")
    tree_root = edition if edition.is_canonical else edition.source_edition
    parallel_editions = (
        Edition.objects.filter(
            work=edition.work,
            parallel_role__in=[
                Edition.ParallelRole.CANONICAL,
                Edition.ParallelRole.PARALLEL,
            ],
        )
        .exclude(id=edition.id)
        .order_by("parallel_role", "language")
        if tree_root is not None
        else Edition.objects.none()
    )
    open_review_items = review_items(edition)
    from almonium_studio.alignment.parallel_status import companion_rows

    parallel_companions = companion_rows(edition) if edition.blocks.exists() else []
    from almonium_studio.spending.spend import edition_spend, work_spend

    spend = {"edition": edition_spend(edition), "work": work_spend(edition.work)}
    from almonium_studio.publishing.release_state import release_rows

    release = release_rows(edition)
    current_glosses = [
        note for note in edition.glosses.select_related("block") if current_gloss(note)
    ]
    from almonium_studio.catalog.catalogue import SHORT_ROLE_LABELS
    from almonium_studio.catalog.edition_page import next_step, review_groups, work_tree
    from almonium_studio.spending.estimates import EditionEstimates

    context = {
        "edition": edition,
        "costs": EditionEstimates(edition),
        "parallel_companions": parallel_companions,
        "spend": spend,
        "release_rows": release,
        "release_behind": sum(row["state"] == "behind" for row in release),
        "parallel_companions_due": sum(
            row["state"] in ("stale", "failed", "missing", "incomplete")
            for row in parallel_companions
        ),
        "parallel_companions_running": sum(
            row["state"] == "running" for row in parallel_companions
        ),
        # Joined through the original, which one side is not aligned with yet: that job
        # is the original's row, here or on the companion's page, not this pair's.
        "parallel_companions_waiting": sum(
            row["state"] == "bridge-waiting" for row in parallel_companions
        ),
        "is_private": edition.work.visibility == Work.Visibility.PRIVATE,
        "source_download": SourceDownload.objects.filter(edition=edition).first(),
        **assessment,
        "adaptation_level": ADAPTATION_TARGET_LEVEL,
        "adaptation_pilots": edition.pipeline_runs.filter(
            stage=PipelineRun.Stage.ADAPT,
            processor_version__in=[
                v for v in PILOT_VERSIONS if v != "modernisation-chapter-pilot-v1"
            ],
        ),
        "modernisation_pilots": edition.pipeline_runs.filter(
            stage=PipelineRun.Stage.ADAPT,
            processor_version="modernisation-chapter-pilot-v1",
        ),
        "modernisation_advice": edition.pipeline_runs.filter(
            stage=PipelineRun.Stage.ADAPT,
            processor_version="modernisation-advice-v1",
        ).first(),
        "gloss_drafts": sum(note.status == GlossNote.Status.DRAFT for note in current_glosses),
        "gloss_approved": sum(note.status == GlossNote.Status.APPROVED for note in current_glosses),
        "modernisation_available": (
            edition.edition_type == Edition.EditionType.ORIGINAL
            and edition.cefr_level in {"C1", "C2"}
        ),
        "modernisation_can_generate": (
            ready_to_generate(edition)
            if edition.edition_type == Edition.EditionType.ORIGINAL
            and edition.cefr_level in {"C1", "C2"}
            else False
        ),
        "modernisation_recommended": (
            recommended_now(edition)
            if edition.edition_type == Edition.EditionType.ORIGINAL
            and edition.cefr_level in {"C1", "C2"}
            else False
        ),
        "book_adaptation_run": edition.pipeline_runs.filter(
            stage=PipelineRun.Stage.ADAPT,
            processor_version__in=("b1-book-v1", "b2-book-v1", "modernisation-book-v1"),
        ).first(),
        # The table's column is "Role", so the default reads as one word.
        "chapter_role_choices": [
            (value, "Body" if value == Chapter.AnalysisRole.BODY else label)
            for value, label in Chapter.AnalysisRole.choices
        ],
        "metadata_form": metadata_form or EditionMetadataForm.for_edition(edition),
        "metadata_state": _metadata_state(edition),
        "metadata_provenance": form_provenance(edition),
        "has_provisional_slug": has_provisional_slug(edition),
        "purge_form": EditionPurgeForm(edition=edition),
        "purge_blocked": removal_blocker(edition),
        "publish_blocked": (
            publication_blocker(edition) if edition.status == Edition.Status.READY else ""
        ),
        "publication_stale": publication_stale(edition),
        "unpublish_blocked": (
            unpublish_blocker(edition) if edition.status == Edition.Status.PUBLISHED else ""
        ),
        "is_parallel_translation": edition.is_parallel_translation,
        "translation_cefr": edition.pipeline_runs.filter(
            processor_version=translation_cefr.VERSION
        ).first()
        if edition.is_parallel_translation
        else None,
        "metadata_translation_unavailable": gateway.unavailable(translation_seat("quality"))
        if edition.is_parallel_translation
        else "",
        "reader_translation_run": next(
            (run for run in pipeline_runs if run.stage == PipelineRun.Stage.TRANSLATE_READER),
            None,
        ),
        "metadata_translation_run": next(
            (run for run in pipeline_runs if run.stage == PipelineRun.Stage.TRANSLATE_METADATA),
            None,
        ),
        **_promotion_context(edition, pipeline_runs),
        "has_blocks": edition.blocks.exists(),
        "active_runs": active_runs,
        "pipeline_run_count": len(pipeline_runs),
        "recent_pipeline_runs": pipeline_runs[:3],
        "older_pipeline_runs": pipeline_runs[3:],
        "actionable_warnings": [item["warning"] for item in open_review_items],
        "review_items": open_review_items,
        "import_notices": [
            warning
            for warning in edition.warnings.all()
            if warning.severity == QAWarning.Severity.INFO
        ],
        "current_review": next(
            (
                decision
                for decision in edition.review_decisions.all()
                if decision.source_sha256 == edition.source_sha256
            ),
            None,
        ),
        "lexical_profile": edition.artifacts.filter(
            kind="lexical_profile", is_current=True
        ).first(),
        "useful_words": edition.artifacts.filter(kind="useful_words", is_current=True).first(),
        "vocabulary": vocabulary_profile(edition),
        "source_qa_artifact": source_qa_artifact,
        "has_source_qa_history": source_qa_artifacts.exists(),
        "text_quality_findings": text_quality_findings,
        "bulk_detached_initial_count": text_quality_findings.filter(
            code="detached_initial",
            confidence__gte=BULK_DETACHED_INITIAL_MIN_CONFIDENCE,
            block__isnull=False,
            start_offset__isnull=False,
            end_offset__isnull=False,
        ).count(),
        "recent_revisions": _recent_revisions(edition.block_revisions.all()),
        "translation_form": (
            ParallelTranslationForm(source_edition=edition)
            if edition.is_canonical and edition.blocks.exists()
            else None
        ),
        "parallel_editions": parallel_editions,
        "inferred_alignment_source": edition.inferred_alignment_source,
        "has_inferred_alignment": BlockAlignment.objects.filter(target_edition=edition).exists(),
        "review_groups": review_groups(open_review_items),
        "role_label": SHORT_ROLE_LABELS[edition.parallel_role],
        "work_tree": work_tree(edition),
        # An editor who has confirmed metadata anywhere has read the helper
        # paragraphs once; from then on they fold to a line.
        "helpers_clamped": Work.objects.filter(metadata_confirmed_at__isnull=False).exists(),
    }
    context["next_step"] = next_step(edition, context)
    return render(request, "catalog/edition_detail.html", context)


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


def _recent_revisions(revisions, limit: int = 10) -> list:
    """The latest text corrections, each with the word-level diff its panel prints."""

    from almonium_studio.levels.adaptation import change_diff

    rows = list(revisions.select_related("editor")[:limit])
    for revision in rows:
        revision.diff = change_diff(revision.previous_text, revision.revised_text)
    return rows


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
    from almonium_studio.catalog.services import remove_block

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
    from almonium_studio.catalog.services import reopen_text_quality_finding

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
    from almonium_studio.catalog.services import apply_finding_with_block_text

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


def _review_redirect(edition_id: str, chapter: str, view_filter: str = "") -> HttpResponse:
    url = f"{reverse('catalog:alignment-review', args=[edition_id])}?chapter={chapter}"
    if view_filter == "issues":
        url += "&filter=issues"
    return redirect(url)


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


@staff_member_required
@require_POST
def resolve_warning(request: HttpRequest, edition_id: str, warning_id: uuid.UUID):
    edition = get_object_or_404(Edition, id=edition_id)
    try:
        resolve_review_warning(edition=edition, warning_id=warning_id, reviewer=request.user)
    except ValueError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "Review item resolved.")
    if edition.inferred_alignment_source and request.POST.get("return") != "edition":
        return _review_redirect(
            str(edition.id),
            request.POST.get("chapter", "1"),
            request.POST.get("filter", ""),
        )
    return redirect("catalog:edition-detail", edition_id=edition.id)


@staff_member_required
@require_POST
def resolve_warnings_by_code(request: HttpRequest, edition_id: str) -> HttpResponse:
    """Resolve every open review item of one code at once, from its group bar."""

    edition = get_object_or_404(Edition, id=edition_id)
    try:
        count = resolve_review_warnings(
            edition=edition, code=request.POST.get("code", ""), reviewer=request.user
        )
    except ValueError as error:
        messages.error(request, str(error))
    else:
        messages.success(
            request, f"{count} review item{'' if count == 1 else 's'} resolved under your name."
        )
    return redirect("catalog:edition-detail", edition_id=edition.id)


@staff_member_required
@require_POST
def complete_edition_review(request: HttpRequest, edition_id: str) -> HttpResponse:
    edition = get_object_or_404(Edition, id=edition_id)
    try:
        complete_review(
            edition=edition,
            reviewer=request.user,
            notes=request.POST.get("notes", "").strip(),
        )
    except ValueError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "Review completed. This edition is ready for the next step.")
    return redirect("catalog:edition-detail", edition_id=edition.id)


def _promotion_context(edition: Edition, pipeline_runs) -> dict:
    """The release rows that carry a finished edition to another environment.

    Every public edition has them, so an editor sees where the book will go
    before it is approved; the promote button is disabled with the reason
    until it may travel. A page without configured targets only says where to
    add one.
    """

    promotion_runs = [run for run in pipeline_runs if run.stage == PipelineRun.Stage.PROMOTE]
    if edition.work.visibility != Work.Visibility.PUBLIC:
        return {"promotion_targets": [], "promotion_runs": [], "show_promotion": False}
    return {
        "show_promotion": True,
        "promotion_targets": promotion_targets(),
        "promotion_blocked": promotion_blocker(edition),
        "promotion_runs": promotion_runs[:5],
        "promotion_chain_slugs": [
            item.slug for item in promotion_chain(edition) if item.id != edition.id
        ],
    }


@staff_member_required
@require_POST
def promote_edition_view(request: HttpRequest, edition_id: str) -> HttpResponse:
    edition = get_object_or_404(
        Edition.objects.select_related("work", "source_edition"), id=edition_id
    )
    target = promotion_target(request.POST.get("target"))
    if target is None:
        messages.error(request, "Choose a configured promotion target.")
    elif blocked := promotion_blocker(edition):
        messages.error(request, blocked)
    else:
        publish = request.POST.get("publish") == "on"
        run = PipelineRun.objects.create(
            edition=edition,
            stage=PipelineRun.Stage.PROMOTE,
            processor_version=__version__,
            input_hash="",
            idempotency_key=f"{edition.id}:promote:{target.name}:{uuid.uuid4().hex}",
            summary={"target": target.name, "target_url": target.base_url, "publish": publish},
        )
        promote_edition.delay(str(run.id), publish=publish)
        messages.success(
            request,
            f"Promotion to {target.name} queued. The processing history shows when it lands"
            + (" and whether publication was queued there." if publish else "."),
        )
    return redirect("catalog:edition-detail", edition_id=edition.id)


@staff_member_required
@require_POST
def plan_account_pause_view(request: HttpRequest) -> HttpResponse:
    """Take a plan account out of the pipeline, or put it back; or all of them at once."""

    from almonium_studio.spending import plan_pause

    action = request.POST.get("action", "")
    provider = request.POST.get("provider", "")
    account = request.POST.get("account", "")
    plans = redirect(f"{reverse('catalog:dashboard')}#plans")
    if (
        action not in ("archive", "restore")
        and ("pause_at" in request.POST or "pause_at_session" in request.POST)
        and provider
        and account
    ):
        # The row's limits travel with every press of its form, so neither field is lost.
        try:
            if "pause_at" in request.POST:
                plan_pause.set_limit(provider, account, request.POST["pause_at"])
            if "pause_at_session" in request.POST:
                plan_pause.set_session_limit(provider, account, request.POST["pause_at_session"])
        except ValueError as error:
            messages.error(request, str(error))
            return plans
        if action in ("limit", ""):
            from almonium_studio.catalog.models import PlanAccount

            row = PlanAccount.objects.filter(provider=provider, account=account).first()
            week_limit = row.pause_at_percent if row else None
            session_limit = row.pause_at_session_percent if row else None
            if week_limit is not None and session_limit is not None:
                note = (
                    f"{account} pauses itself at {week_limit}% of its week "
                    f"or {session_limit}% of its session."
                )
            elif week_limit is not None:
                note = f"{account} pauses itself at {week_limit}% of its week."
            elif session_limit is not None:
                note = f"{account} pauses itself at {session_limit}% of its session."
            else:
                note = f"{account} has no limit; it runs until paused."
            messages.info(request, note)
            return plans
    try:
        if action == "pause-all":
            plan_pause.pause_all(note=f"Paused by {request.user}")
            messages.info(request, "Every plan account is paused; the workers take no more jobs.")
        elif action == "resume-all":
            plan_pause.resume_all()
            messages.info(request, "Every plan account is back; the workers take jobs again.")
        elif action == "pause":
            plan_pause.pause(provider, account, note=f"Paused by {request.user}")
            messages.info(request, f"{account} is paused; its worker takes no more plan jobs.")
        elif action == "resume":
            plan_pause.resume(provider, account)
            messages.info(request, f"{account} is back in the pipeline.")
        elif action == "archive":
            plan_pause.archive(provider, account)
            messages.info(
                request,
                f"{account} is archived and hidden; restore it anytime under Archived.",
            )
        elif action == "restore":
            plan_pause.restore(provider, account)
            messages.info(request, f"{account} is restored.")
        else:
            messages.error(request, "Choose pause, resume, archive or restore.")
    except ValueError as error:
        messages.error(request, str(error))
    return plans


@staff_member_required
@require_POST
def lexicon_writer_view(request: HttpRequest) -> HttpResponse:
    """Add an entry writer, start or pause one, or remove it; the host acts within a minute."""

    from almonium_studio.catalog.models import LexiconWriter
    from almonium_studio.dictionary import lexicon_writers

    action = request.POST.get("action", "")
    by = str(request.user)
    back = (
        f"{reverse('catalog:dashboard')}#entries"
        if request.POST.get("back") == "dashboard"
        else f"{reverse('catalog:operations')}?show=entries"
    )
    try:
        if action == "add":
            writer = lexicon_writers.add_writer(
                account=request.POST.get("account", ""),
                language=request.POST.get("language", ""),
                word_list=request.POST.get("word_list", ""),
                workers=int(request.POST.get("workers") or 2),
                pause_at_percent=int(request.POST.get("pause_at_percent") or 100),
                model=request.POST.get("model", "claude-opus-5-6"),
                effort=request.POST.get("effort", "high"),
                by=by,
            )
            if request.POST.get("start"):
                lexicon_writers.set_running(writer, True, by=by)
            messages.info(request, f"Writer added: {writer}. The host picks it up within a minute.")
            return redirect(back)
        writer = get_object_or_404(LexiconWriter, pk=request.POST.get("writer"))
        if action in ("start", "pause"):
            lexicon_writers.set_running(writer, action == "start", by=by)
            messages.info(
                request,
                f"{writer}: {'starts' if action == 'start' else 'stops'} within a minute.",
            )
        elif action == "remove":
            writer.delete()
            messages.info(request, f"{writer} removed; the host stops it within a minute.")
        else:
            messages.error(request, "Choose add, start, pause or remove.")
    except ValueError as error:
        messages.error(request, str(error))
    return redirect(back)


@staff_member_required
@require_POST
def lexicon_publish_view(request: HttpRequest) -> HttpResponse:
    """Queue an ingest + publish pass of dictionary entries to local, staging, or prod."""

    from almonium_studio.dictionary import lexicon_writers

    back = (
        f"{reverse('catalog:dashboard')}#entries"
        if request.POST.get("back") == "dashboard"
        else f"{reverse('catalog:operations')}?show=entries"
    )
    target = request.POST.get("target", "")
    languages = request.POST.get("languages", "")
    try:
        run = lexicon_writers.request_publish(
            target=target, languages=languages, by=str(request.user)
        )
        scope = run.languages or "all languages"
        messages.info(
            request,
            f"Queued ingest + publish of dictionary entries ({scope}) to {run.target}; "
            "the host picks it up within a minute.",
        )
    except ValueError as error:
        messages.error(request, str(error))
    return redirect(back)


@staff_member_required
@require_POST
def sync_action_view(request: HttpRequest) -> HttpResponse:
    """The sync's buttons: a pass now, a person's answer to a conflict, keeping the copies."""

    from almonium_studio.publishing import sync
    from almonium_studio.publishing.tasks import sync_peers_now

    action = request.POST.get("action", "")
    back = request.POST.get("back") or "dashboard"
    if action in ("auto-publish-on", "auto-publish-off"):
        from almonium_studio.publishing.release_state import set_auto_publish

        on = action == "auto-publish-on"
        set_auto_publish(on, by=request.user.get_username())
        messages.success(
            request,
            "Ready editions are published on the next pass, and the sync carries them on."
            if on
            else "Ready editions wait for a person to publish them.",
        )
    elif action == "run":
        sync_peers_now.delay()
        messages.success(request, "A sync pass is queued; this page shows it once it has run.")
    elif action in ("keep-ours", "keep-theirs"):
        row = sync.settle_conflict(
            request.POST.get("peer", ""),
            request.POST.get("edition_id", ""),
            keep=action.removeprefix("keep-"),
        )
        what = (
            "this copy stays and the peer takes it"
            if action == "keep-ours"
            else "the peer's copy replaces this one"
        )
        messages.success(request, f"{row.slug}: {what} on the next pass.")
    elif action in ("keep-ours-all", "keep-theirs-all"):
        peer = request.POST.get("peer", "")
        keep = action.removeprefix("keep-").removesuffix("-all")
        settled = sync.settle_conflicts(peer, keep=keep)
        messages.success(
            request,
            f"{settled} conflict{'s' * (settled != 1)} with {peer} settled: "
            + ("the copies here stay." if keep == "ours" else f"{peer}'s copies replace them.")
            + " The next pass moves them.",
        )
    elif action == "keep-copies":
        tombstone = get_object_or_404(EditionTombstone, id=request.POST.get("tombstone_id"))
        sync.keep_copies(tombstone)
        messages.success(
            request,
            f"The other environments keep {tombstone.title}; the next pass brings it back here.",
        )
    else:
        messages.error(request, "Unknown sync action.")
    if back == "removed":
        return redirect("catalog:removed-books")
    return redirect(f"{reverse('catalog:dashboard')}#peer-sync")


@staff_member_required
@require_POST
def factory_switch_view(request: HttpRequest) -> HttpResponse:
    """Let the factory start new books, or stop it starting them; or every book at once."""

    from almonium_studio.productions import factory
    from almonium_studio.productions.production import pause_book, requeue_held, resume_book

    action = request.POST.get("action", "")
    if action == "start":
        factory.set_running(True, by=str(request.user))
        messages.info(
            request, "The factory is running; its next tick starts a book if the plans have room."
        )
    elif action == "pause":
        factory.set_running(False, by=str(request.user))
        messages.info(request, "The factory is paused; books under way go on until you pause them.")
    elif action == "pause-books":
        rows = factory.queue()
        for row in rows:
            pause_book(row["edition"].id, note=f"Paused by {request.user}")
        messages.info(
            request,
            f"{len(rows)} book(s) paused; steps already running finish, nothing new starts.",
        )
    elif action == "resume-books":
        for row in factory.queue():
            resume_book(row["edition"].id)
        messages.info(request, "Every book under way goes on from where it stood.")
    elif action in ("only-started", "everything"):
        from almonium_studio.productions.only_started import set_only_started

        on = action == "only-started"
        set_only_started(on, by=str(request.user))
        messages.info(
            request,
            "Only work already started is finished: no new book, production, level or language "
            "is begun; held work is still taken up."
            if on
            else "New work may be started again: the factory and the production buttons begin "
            "new books, and productions begin each level and language they name.",
        )
    elif action == "start-held":
        started = requeue_held()
        messages.info(
            request,
            f"{len(started)} held book(s) started again; each goes on from what it has.",
        )
    else:
        messages.error(request, "Choose start or pause.")
    return redirect("catalog:dashboard")


@staff_member_required
@require_POST
def book_pause_view(request: HttpRequest, edition_id) -> HttpResponse:
    """Stop a book's production starting anything new, or let it go on."""

    from almonium_studio.productions.production import pause_book, resume_book

    edition = get_object_or_404(Edition, id=edition_id)
    action = request.POST.get("action", "")
    if action == "pause":
        pause_book(edition.id, note=f"Paused by {request.user}")
        messages.info(
            request,
            f"{edition.title} is paused; a step already running finishes, nothing new starts.",
        )
    elif action == "resume":
        resume_book(edition.id)
        messages.info(request, f"{edition.title} goes on from where it stood.")
    else:
        messages.error(request, "Choose pause or resume.")
    if request.POST.get("next") == "edition":
        return redirect(reverse("catalog:edition-detail", args=[edition.id]) + "#production")
    return redirect("catalog:dashboard")


@staff_member_required
@require_POST
def plan_routing_view(request: HttpRequest) -> HttpResponse:
    """Choose how a plan's calls pick an account (in order, balanced, side by side), or which
    goes first."""

    from almonium_studio.spending import plan_pause

    provider = request.POST.get("provider", "")
    action = request.POST.get("action", "")
    try:
        if action == "mode" and request.POST.get("mode") == "off":
            plan_pause.switch_off(provider)
            messages.info(
                request,
                f"{PlanMeter.label(provider)} is off; nothing calls it until a mode is chosen.",
            )
        elif action == "mode":
            mode = request.POST.get("mode", "")
            plan_pause.set_mode(provider, mode)
            plan_pause.switch_on(provider)
            messages.info(
                request,
                {
                    PlanRouting.Mode.BALANCED: (
                        "Calls now go to the account with the least of its week used."
                    ),
                    PlanRouting.Mode.SPREAD: (
                        "Calls now fall on every plan account at once, each starting at another."
                    ),
                }.get(
                    mode, "Calls now spend the first account until it is used up, then the next."
                ),
            )
        elif action == "first":
            account = request.POST.get("account", "")
            order = [
                meter.account
                for plan in plan_routing(plan_meters())
                if plan["provider"] == provider
                for meter in plan["accounts"]
            ]
            plan_pause.put_first(provider, account, order)
            messages.info(request, f"{account} is spent first from the next call.")
        else:
            messages.error(request, "Choose a mode or the account to spend first.")
    except ValueError as error:
        messages.error(request, str(error))
    return redirect(f"{reverse('catalog:dashboard')}#plans")


@staff_member_required
@require_POST
def plan_api_key_view(request: HttpRequest) -> HttpResponse:
    """Add an API key as an account of its provider, change its monthly budget, or remove it."""

    from almonium_studio.spending import api_keys

    action = request.POST.get("action", "")
    provider = request.POST.get("provider", "")
    account = request.POST.get("account", "")
    try:
        if action == "add":
            row = api_keys.add(
                provider,
                request.POST.get("name", ""),
                request.POST.get("key", ""),
                request.POST.get("monthly_budget_usd", ""),
            )
            messages.info(
                request,
                f"{row.account} is kept, ending …{row.last4}. It is asked after the plans, "
                f"up to ${row.monthly_budget_usd} a month.",
            )
        elif action == "budget" and api_keys.is_key_account(account):
            budget = api_keys.set_budget(
                provider, account, request.POST.get("monthly_budget_usd", "")
            )
            messages.info(request, f"{account} may spend ${budget} a month.")
        elif action == "remove" and api_keys.is_key_account(account):
            api_keys.remove(provider, account)
            messages.info(request, f"{account} is removed from this environment.")
        else:
            messages.error(request, "Add a key, set its budget, or remove it.")
    except ValueError as error:
        messages.error(request, str(error))
    return redirect(f"{reverse('catalog:dashboard')}#plans")


@staff_member_required
@require_POST
def plan_account_details_view(request: HttpRequest) -> HttpResponse:
    """Keep what no CLI knows about an account: when it renews, and a label if wanted."""

    from datetime import date

    from almonium_studio.catalog.models import PlanAccount

    provider = request.POST.get("provider", "")
    account = request.POST.get("account", "")
    renews = request.POST.get("renews_on", "").strip()
    try:
        renews_on = date.fromisoformat(renews) if renews else None
    except ValueError:
        messages.error(request, "Give the renewal date as YYYY-MM-DD.")
        return redirect("catalog:dashboard")
    if not provider or not account:
        messages.error(request, "Name the account.")
        return redirect("catalog:dashboard")
    PlanAccount.objects.update_or_create(
        provider=provider, account=account, defaults={"renews_on": renews_on}
    )
    messages.info(request, f"{account}: renewal date saved.")
    return redirect(f"{reverse('catalog:dashboard')}#plans")


@staff_member_required
@require_POST
def run_spend_guard_view(request: HttpRequest) -> HttpResponse:
    """Read the ledger for money paid twice, now, from the dashboard."""

    from almonium_studio.spending.tasks import run_spend_guard

    run_spend_guard.delay()
    messages.info(request, "The spend guard is reading the ledger; the line updates in a minute.")
    return redirect("catalog:dashboard")


@staff_member_required
def spending_view(request: HttpRequest) -> HttpResponse:
    """What each provider cost by day, week or month, what it went on, and the caps."""

    from almonium_studio.spending.spending_report import report

    context = report(request.GET.get("by", "day"))
    context["charts"] = [
        (
            "OpenAI API and Modal",
            "The OpenAI API is paid in dollars. Modal runs on the free monthly credits behind a "
            "$0 spend limit, so it is never charged; its bars show the credits it used, in "
            "dollars.",
            context["billed_chart"],
        ),
        (
            "Plans, valued at API prices",
            "Calls on the owner's Claude, Codex and Gemini plans, at what the API would charge.",
            context["plans_chart"],
        ),
    ]
    return render(request, "catalog/spending.html", context)


@staff_member_required
@require_POST
def set_budgets_view(request: HttpRequest) -> HttpResponse:
    """The monthly caps from the dashboard's spending panel; an empty field is no cap."""

    from decimal import Decimal, InvalidOperation

    from almonium_studio.spending import budgets

    back = (
        reverse("catalog:spending") + "#caps"
        if request.POST.get("return") == "spending"
        else reverse("catalog:dashboard") + "#spending"
    )
    caps: dict[str, Decimal | None] = {}
    for line in budgets.overview():
        raw = (request.POST.get(f"cap-{line.provider}") or "").strip()
        if raw == "":
            caps[line.provider] = None
            continue
        try:
            value = Decimal(raw)
        except InvalidOperation:
            value = Decimal("-1")
        if value < 0 or not value.is_finite():
            messages.error(request, f"{line.name}: a cap is an amount of dollars, 0 or more.")
            return redirect(back)
        caps[line.provider] = value.quantize(Decimal("0.01"))
    budgets.set_caps(caps)
    messages.success(request, "Monthly caps saved; the next call is checked against them.")
    return redirect(back)


@staff_member_required
@require_POST
def promote_behind_view(request: HttpRequest) -> HttpResponse:
    """Catch one target up on every edition it is behind on, from the catalogue."""

    from almonium_studio.publishing.release_state import (
        editions_behind,
        queue_promotions_behind,
    )

    target = promotion_target(request.POST.get("target"))
    if target is None:
        messages.error(request, "Choose a configured promotion target.")
        return redirect("catalog:dashboard")
    editions = editions_behind(target.name)
    if not editions:
        messages.info(request, f"Nothing is behind on {target.name}.")
        return redirect("catalog:dashboard")
    runs = queue_promotions_behind(target, editions)
    slugs = ", ".join(run.edition.slug for run in runs)
    messages.success(
        request,
        f"{len(runs)} promotion{'s' if len(runs) != 1 else ''} to {target.name} queued: {slugs}. "
        "Each row shows its promotion as it lands.",
    )
    return redirect("catalog:dashboard")


@staff_member_required
@require_POST
def promotion_sync_view(request: HttpRequest) -> HttpResponse:
    """Promote all ready editions to a target, check for remote changes, or pull them."""

    from almonium_studio.publishing.release_state import (
        check_target_sync,
        editions_to_promote,
        queue_promotions,
    )
    from almonium_studio.publishing.tasks import pull_from_target

    action = request.POST.get("action", "")
    target = promotion_target(request.POST.get("target"))
    back = redirect(f"{reverse('catalog:dashboard')}#sync")
    if target is None:
        messages.error(request, "Choose a configured promotion target.")
        return back

    if action == "check":
        result = check_target_sync(target)
        stored = dict(request.session.get("promotion_sync") or {})
        stored[target.name] = result
        request.session["promotion_sync"] = stored
        if result.get("error"):
            messages.error(request, f"Could not check {target.name}: {result['error']}")
        else:
            only_n = len(result["only_on_target"])
            newer_n = len(result["newer_on_target"])
            if only_n or newer_n:
                parts = []
                if only_n:
                    parts.append(f"{only_n} only on {target.name}")
                if newer_n:
                    parts.append(f"{newer_n} newer on {target.name}")
                messages.warning(
                    request,
                    f"{target.name} has changes to pull first: {', '.join(parts)}.",
                )
            else:
                messages.info(
                    request,
                    f"Checked {target.name} ({result['remote_count']} reviewed editions): "
                    "nothing to pull.",
                )
        return back

    if action == "pull":
        stored = dict(request.session.get("promotion_sync") or {})
        remote = stored.get(target.name) or check_target_sync(target)
        if remote.get("error"):
            messages.error(request, f"Could not pull from {target.name}: {remote['error']}")
            return back
        slugs = remote.get("pull_slugs") or []
        if not slugs:
            messages.info(request, f"Nothing to pull from {target.name}.")
            return back
        pull_from_target.delay(target.name, slugs)
        stored.pop(target.name, None)
        request.session["promotion_sync"] = stored
        messages.success(
            request,
            f"Pulling {len(slugs)} edition{'s' if len(slugs) != 1 else ''} from {target.name} "
            f"in the background: {', '.join(slugs)}.",
        )
        return back

    if action in ("promote-all", "promote-behind"):
        include_never = action == "promote-all"
        editions = editions_to_promote(target.name, include_never=include_never)
        if not editions:
            messages.info(request, f"Nothing to promote to {target.name}.")
            return back
        runs = queue_promotions(target, editions, publish_new=True)
        slugs = ", ".join(run.edition.slug for run in runs[:10])
        if len(runs) > 10:
            slugs += f" and {len(runs) - 10} more"
        messages.success(
            request,
            f"{len(runs)} promotion{'s' if len(runs) != 1 else ''} to {target.name} queued: "
            f"{slugs}. Each row shows its promotion as it lands.",
        )
        return back

    messages.error(request, "Choose check, pull, or promote.")
    return back


@staff_member_required
@require_POST
def publish_ready_view(request: HttpRequest) -> HttpResponse:
    """Queue publication to this environment's Almonium for every ready/stale public edition."""

    from almonium_studio.publishing.tasks import publish_ready_editions

    publish_ready_editions.delay()
    messages.success(
        request,
        "Queued publication of all ready editions to Almonium in the background.",
    )
    return redirect(f"{reverse('catalog:dashboard')}#sync")


@staff_member_required
@require_POST
def publish_edition_to_almonium(request: HttpRequest, edition_id: str) -> HttpResponse:
    edition = get_object_or_404(
        Edition.objects.select_related("work", "source_edition"), id=edition_id
    )
    if edition.work.visibility != Work.Visibility.PUBLIC:
        messages.error(request, "Private imports are released to their owner, not published.")
    elif edition.status == Edition.Status.PUBLISHED and not publication_stale(edition):
        messages.info(request, "Almonium already has the current metadata of this edition.")
    elif edition.status not in {Edition.Status.READY, Edition.Status.PUBLISHED}:
        messages.error(request, "Complete review before publishing this edition.")
    elif blocked := publication_blocker(edition):
        messages.error(request, blocked)
    elif edition.status == Edition.Status.PUBLISHED:
        publish_edition.delay(str(edition.id))
        messages.success(request, "Update queued. Almonium takes the current metadata shortly.")
    else:
        publish_edition.delay(str(edition.id))
        messages.success(
            request,
            "Publication queued. It will appear in Almonium after the hand-off succeeds.",
        )
    return redirect("catalog:edition-detail", edition_id=edition.id)


@staff_member_required
@require_POST
def unpublish_edition_view(request: HttpRequest, edition_id: str) -> HttpResponse:
    """Take an edition off Almonium without removing it from Books."""

    from almonium_studio.publishing.tasks import unpublish_edition

    edition = get_object_or_404(Edition.objects.select_related("work"), id=edition_id)
    if blocked := unpublish_blocker(edition):
        messages.error(request, blocked)
    else:
        unpublish_edition.delay(str(edition.id))
        messages.success(
            request,
            "Unpublish queued. Almonium stops serving it shortly; the edition stays here as "
            "ready, and readers keep their progress.",
        )
    return redirect("catalog:edition-detail", edition_id=edition.id)


@staff_member_required
@require_POST
def purge_edition_view(request: HttpRequest, edition_id: str) -> HttpResponse:
    """Remove a book from Almonium at an editor's explicit request.

    A published edition is withdrawn from the product API first and purged by
    the worker once that succeeds. Anything else is purged here and now: no
    reader can be holding it, so there is nothing to coordinate.
    """

    edition = get_object_or_404(Edition.objects.select_related("work"), id=edition_id)
    form = EditionPurgeForm(request.POST, edition=edition)
    if not form.is_valid():
        for error in form.errors.values():
            messages.error(request, error[0])
        return redirect("catalog:edition-detail", edition_id=edition.id)
    reason = form.cleaned_data["reason"]
    notes = form.cleaned_data["notes"]
    blocked = removal_blocker(edition)
    if blocked:
        messages.error(request, blocked)
        return redirect("catalog:edition-detail", edition_id=edition.id)
    if edition.status == Edition.Status.PUBLISHED:
        # Record the request before queueing it, so the removal is visible from
        # the moment it is asked for rather than only once the worker finishes.
        Edition.objects.filter(id=edition.id).update(
            withdrawal_requested_at=timezone.now(),
            withdrawal_requested_by=request.user,
            withdrawal_reason=reason,
            updated_at=timezone.now(),
        )
        withdraw_edition.delay(
            str(edition.id), reason=reason, notes=notes, actor_id=request.user.pk
        )
        messages.success(
            request,
            "Withdrawal queued. Almonium stops serving the book first; the text "
            "and the source file go once it confirms.",
        )
        return redirect("catalog:removed-books")
    title = edition.title
    try:
        purge_edition(edition, reason=reason, notes=notes, actor=request.user)
    except ValueError as error:
        messages.error(request, str(error))
        return redirect("catalog:edition-detail", edition_id=edition.id)
    messages.success(request, f"Purged {title}. The AI spend ledger kept its rows.")
    return redirect("catalog:removed-books")


@staff_member_required
@require_POST
def retry_failed_edition(request: HttpRequest, edition_id: str) -> HttpResponse:
    edition = get_object_or_404(Edition.objects.select_related("work"), id=edition_id)
    if edition.status != Edition.Status.FAILED:
        messages.error(request, "Only failed editions can be retried.")
    elif retry_source_download(edition):
        messages.success(request, "Download queued again.")
    elif (
        edition.edition_type == Edition.EditionType.ADAPTATION
        and edition.pipeline_runs.filter(
            processor_version__in=("b1-book-v1", "b2-book-v1", "modernisation-book-v1")
        ).exists()
    ):
        from almonium_studio.levels.book_adaptation import queue_book

        try:
            from almonium_studio.levels.adaptation_quality import adaptation_target

            run = queue_book(edition.source_edition_id, target_level=adaptation_target(edition))
        except ValueError as error:
            messages.error(request, str(error))
        else:
            messages.success(request, "Adaptation resumed; completed chunks are reused.")
            return redirect("catalog:edition-detail", edition_id=run.edition_id)
    elif edition.source_file:
        process_book_pipeline.delay(str(edition.id))
        messages.success(request, "Source reprocessing queued.")
    elif edition.blocks.exists():
        process_normalized_edition.delay(str(edition.id))
        messages.success(request, "Normalized content reprocessing queued.")
    elif (
        edition.parallel_role == Edition.ParallelRole.PARALLEL
        and edition.source_edition is not None
    ):
        # A parallel edition has no source file of its own; it is rebuilt by
        # translating its canonical source again.
        tier = last_translation_tier(edition)
        mode = last_translation_mode(edition)
        Edition.objects.filter(id=edition.id).update(
            status=Edition.Status.PROCESSING, updated_at=timezone.now()
        )
        if mode == "batch":
            prepare_translation.delay(str(edition.id), tier=tier)
        else:
            translate_edition_inline.delay(str(edition.id), tier)
        messages.success(request, f"Translation resubmitted on the {tier} tier ({mode}).")
    else:
        messages.error(request, "No source file or normalized content is available to retry.")
    return redirect("catalog:edition-detail", edition_id=edition.id)


@staff_member_required
@require_POST
def release_private_import_to_owner(request: HttpRequest, edition_id: str) -> HttpResponse:
    edition = get_object_or_404(Edition.objects.select_related("work"), id=edition_id)
    try:
        release_private_import(
            edition=edition,
            reviewer=request.user,
            notes=request.POST.get("notes", "").strip(),
        )
    except ValueError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "Availability update queued for the owning user.")
    return redirect("catalog:edition-detail", edition_id=edition.id)


def health(request: HttpRequest) -> HttpResponse:
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except Exception:
        return HttpResponse("database unavailable", content_type="text/plain", status=503)
    return HttpResponse("ok", content_type="text/plain")
