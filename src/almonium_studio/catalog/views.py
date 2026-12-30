from __future__ import annotations

import uuid

from django.conf import settings
from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.core.paginator import Paginator
from django.db import connection
from django.db.models import Count, Sum
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from almonium_studio.ai import gateway
from almonium_studio.ai.switch import levels as plan_or_api_levels
from almonium_studio.alignment.alignment_overview import alignment_overview
from almonium_studio.catalog.catalogue import catalogue_groups, catalogue_page, import_rows
from almonium_studio.catalog.coverage import coverage
from almonium_studio.catalog.findings import BULK_DETACHED_INITIAL_MIN_CONFIDENCE
from almonium_studio.catalog.forms import (
    EditionMetadataForm,
    EditionPurgeForm,
    EditionUploadForm,
    ParallelTranslationForm,
)
from almonium_studio.catalog.library import overview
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
    BlockAlignment,
    Chapter,
    Edition,
    EditionTombstone,
    GlossNote,
    PipelineRun,
    QAWarning,
    SourceDownload,
    TextQualityFinding,
    Work,
)
from almonium_studio.catalog.review_decisions import (
    complete_review,
    resolve_review_warning,
    resolve_review_warnings,
)
from almonium_studio.catalog.review_items import review_items
from almonium_studio.difficulty.chapter_analysis import analysis_context
from almonium_studio.difficulty.chapter_projections import set_chapter_role
from almonium_studio.jobs.queues import queues
from almonium_studio.jobs.servers import servers
from almonium_studio.levels.adaptation import PILOT_VERSIONS
from almonium_studio.levels.adaptation import TARGET_LEVEL as ADAPTATION_TARGET_LEVEL
from almonium_studio.publishing.gate import (
    publication_blocker,
    publication_stale,
    text_held,
    unpublish_blocker,
)
from almonium_studio.publishing.promotion import (
    promotion_blocker,
    promotion_chain,
    promotion_targets,
)
from almonium_studio.publishing.publication import vocabulary_profile
from almonium_studio.publishing.tasks import publish_edition
from almonium_studio.sources.tasks import (
    detect_edition_metadata,
    process_book_pipeline,
    process_normalized_edition,
    retry_source_download,
)
from almonium_studio.spending.plan_meters import (
    archived_plan_meters,
    key_providers,
    plan_meters,
    plan_routing,
)
from almonium_studio.spending.spend_guard import latest_report, summary_line
from almonium_studio.storage import backups
from almonium_studio.storage.purge import removal_blocker
from almonium_studio.translations.ai_translation import last_translation_mode, last_translation_tier
from almonium_studio.translations.ai_translation import tier_seat as translation_seat
from almonium_studio.translations.tasks import prepare_translation, translate_edition_inline


def _plans_context() -> dict:
    every_meter = plan_meters(include_archived=True)
    meters = [meter for meter in every_meter if not meter.archived]
    return {
        "meters": meters,
        "archived_meters": archived_plan_meters(every_meter),
        "routing": plan_routing(meters),
        "key_providers": key_providers(),
        "switch": plan_or_api_levels(),
    }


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
            **_plans_context(),
            "guard": _guard_context(),
            "budgets": _budgets_context(),
            "factory": _factory_context(),
            "alignment": alignment_overview(),
            "seen": servers(),
            "queues": queues(),
            "sync": _promotion_sync_context(request),
            "peer_sync": _peer_sync_context(),
            "backups": backups.status(),
            **_entries_context(),
        },
    )


@staff_member_required
@require_GET
def library_overview(request: HttpRequest) -> HttpResponse:
    return render(request, "catalog/library.html", overview(request.GET))


@staff_member_required
@require_GET
def catalogue_coverage(request: HttpRequest) -> HttpResponse:
    return render(request, "catalog/coverage.html", coverage(request.GET))


@staff_member_required
def catalogue_results(request: HttpRequest) -> HttpResponse:
    # Tab totals and language choices stay on the dashboard, so only the
    # matching works need their edition details here.
    groups = catalogue_groups(Work.Visibility.PUBLIC, search=request.GET.get("q", "").strip())
    return render(
        request, "catalog/_works.html", {"catalogue": catalogue_page(request.GET, groups)}
    )


@staff_member_required
def servers_now(request: HttpRequest) -> HttpResponse:
    """The servers' part of the dashboard alone; the page asks for it every few seconds."""

    return render(request, "catalog/_servers.html", {"seen": servers()})


@staff_member_required
def queues_now(request: HttpRequest) -> HttpResponse:
    """The queues' part of the dashboard alone; the page asks for it every few seconds."""

    return render(request, "catalog/_queues.html", {"queues": queues()})


@staff_member_required
def plans_now(request: HttpRequest) -> HttpResponse:
    """The AI entry of the dashboard alone, for its own buttons: the page around it counts
    every edition, and pausing an account waits for none of that."""

    return render(request, "catalog/plans_now.html", _plans_context())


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
            "Metadata detection queued. Detected values appear here, labelled, "
            "and wait for your confirmation. Fields you confirmed before are kept.",
        )
    return redirect("catalog:edition-detail", edition_id=edition.id)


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
        "text_held": text_held(edition),
        "hold_reasons": Edition.HoldReason.choices,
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
    if edition.status == Edition.Status.PUBLISHED and not edition.work.owner_id:
        from almonium_studio.dictionary.book_sync import panel

        context["dictionary_sync"] = panel(edition)
    return render(request, "catalog/edition_detail.html", context)


def _recent_revisions(revisions, limit: int = 10) -> list:
    """The latest text corrections, each with the word-level diff its panel prints."""

    from almonium_studio.levels.adaptation import change_diff

    rows = list(revisions.select_related("editor")[:limit])
    for revision in rows:
        revision.diff = change_diff(revision.previous_text, revision.revised_text)
    return rows


def _review_redirect(edition_id: str, chapter: str, view_filter: str = "") -> HttpResponse:
    url = f"{reverse('catalog:alignment-review', args=[edition_id])}?chapter={chapter}"
    if view_filter == "issues":
        url += "&filter=issues"
    return redirect(url)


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
def retry_failed_edition(request: HttpRequest, edition_id: str) -> HttpResponse:
    edition = get_object_or_404(Edition.objects.select_related("work"), id=edition_id)
    # Pressed in the catalogue's list, it leaves the editor in the list.
    in_list = request.POST.get("next") == "dashboard"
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
            if not in_list:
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
    if in_list:
        return redirect("catalog:dashboard")
    return redirect("catalog:edition-detail", edition_id=edition.id)


def health(request: HttpRequest) -> HttpResponse:
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except Exception:
        return HttpResponse("database unavailable", content_type="text/plain", status=503)
    return HttpResponse("ok", content_type="text/plain")
