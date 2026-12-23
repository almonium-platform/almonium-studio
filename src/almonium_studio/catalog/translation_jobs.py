"""Translations and library and source ingests the product API orders, as jobs it can watch.

The product's /ops console decides; this service runs. An order arrives with the
API's own job id, which becomes the edition's ``external_job_id``: the second
identical order returns the first edition instead of paying the provider twice,
and the id rides the publication payload back so the API can settle what it
started. Nothing here is a new pipeline: the entry points are the ones the staff
form already uses, plus a deterministic cost estimate the console shows before
anyone approves.
"""

from __future__ import annotations

import logging
import math
import uuid
from decimal import Decimal
from typing import Any

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from almonium_studio.ai.translation import (
    TRANSLATION_SYSTEM_PROMPT,
    TRANSLATION_USER_TEMPLATE,
)
from almonium_studio.catalog.ai_translation import (
    PROMPT_NAME,
    TRANSLATION_MODEL_PRICING,
    create_parallel_translation,
)
from almonium_studio.catalog.models import (
    AIRun,
    Edition,
    PipelineRun,
    SourceDownload,
    Work,
)
from almonium_studio.languages import LANGUAGE_CHOICES

logger = logging.getLogger(__name__)

TRANSLATION_TIERS = tuple(TRANSLATION_MODEL_PRICING)
TRANSLATION_MODES = ("batch", "inline")
DEFAULT_REGISTER = Edition.LiteraryRegister.CONTEMPORARY

# Rough token arithmetic, deliberately simple and deterministic: about four
# characters to a token, every chapter re-sends the prompts, the model answers
# in roughly the source's length plus a JSON envelope per block.
CHARS_PER_TOKEN = 4
OUTPUT_TO_INPUT_RATIO = Decimal("1.15")
ENVELOPE_TOKENS_PER_BLOCK = 24
COST_PLACES = Decimal("0.000001")

LANGUAGE_CODES = {code for code, _ in LANGUAGE_CHOICES}


class JobNotFound(LookupError):
    pass


class JobConflict(RuntimeError):
    pass


def _tokens(chars: int) -> int:
    return math.ceil(chars / CHARS_PER_TOKEN)


def _price(tier: str, input_tokens: int, output_tokens: int, *, mode: str) -> Decimal:
    """The price of the work: on a plan its share of the plan, with no Batch discount, since
    a plan has no Batch service; on the API the tier's table, halved through Batch."""

    from almonium_studio.ai import gateway
    from almonium_studio.catalog.ai_translation import tier_seat

    seat = tier_seat(tier)
    cost = gateway.cost(
        seat,
        input_tokens=input_tokens,
        cached_input_tokens=0,
        output_tokens=output_tokens,
        api_table=TRANSLATION_MODEL_PRICING[tier],
        batch=mode == "batch" and gateway.batches(seat),
    )
    return cost.quantize(COST_PLACES)


def _published_canonical(edition_slug: str) -> Edition:
    edition = (
        Edition.objects.select_related("work")
        .filter(
            slug=edition_slug,
            status=Edition.Status.PUBLISHED,
            work__visibility=Work.Visibility.PUBLIC,
            parallel_role=Edition.ParallelRole.CANONICAL,
        )
        .first()
    )
    if edition is None:
        raise JobNotFound("Published canonical edition not found.")
    return edition


def _check_options(edition: Edition, target_language: str, tier: str, mode: str) -> None:
    if target_language not in LANGUAGE_CODES:
        raise ValueError(f"Unsupported target language: {target_language}")
    if target_language == edition.language:
        raise ValueError("The target language must differ from the source language")
    if tier not in TRANSLATION_TIERS:
        raise ValueError(f"Unknown translation tier: {tier}")
    if mode not in TRANSLATION_MODES:
        raise ValueError(f"Unknown translation mode: {mode}")


def estimate_translation(
    *, edition_slug: str, target_language: str, tier: str = "quality", mode: str = "batch"
) -> dict[str, Any]:
    """What a translation of this edition should cost, before anyone pays for it."""

    edition = _published_canonical(edition_slug)
    _check_options(edition, target_language, tier, mode)

    from .translation_cefr import estimate

    usage = translation_usage(edition)
    return {
        "edition_id": str(edition.id),
        "edition_slug": edition.slug,
        "target_language": target_language,
        "tier": tier,
        "mode": mode,
        **usage,
        "estimated_cost_usd": str(
            estimate(edition)
            + _price(
                tier,
                usage["estimated_input_tokens"],
                usage["estimated_output_tokens"],
                mode=mode,
            )
        ),
    }


def translation_usage(edition: Edition) -> dict[str, int]:
    prompt_tokens = _tokens(len(TRANSLATION_SYSTEM_PROMPT) + len(TRANSLATION_USER_TEMPLATE))
    chapters = blocks = source_chars = 0
    input_tokens = output_tokens = 0
    for chapter in edition.chapters.order_by("sequence"):
        texts = list(chapter.blocks.exclude(text="").values_list("text", flat=True))
        if not texts:
            continue
        chapters += 1
        blocks += len(texts)
        chapter_chars = sum(len(text) for text in texts)
        source_chars += chapter_chars
        text_tokens = _tokens(chapter_chars)
        input_tokens += text_tokens + prompt_tokens
        output_tokens += math.ceil(text_tokens * OUTPUT_TO_INPUT_RATIO)
        output_tokens += ENVELOPE_TOKENS_PER_BLOCK * len(texts)
    return {
        "chapters": chapters,
        "blocks": blocks,
        "source_chars": source_chars,
        "estimated_input_tokens": input_tokens,
        "estimated_output_tokens": output_tokens,
    }


def price_edition(
    edition: Edition, tier: str, *, batch: bool, usage: dict[str, int] | None = None
) -> Decimal:
    """The staff form's price for translating this edition, same arithmetic as the API's."""

    usage = usage or translation_usage(edition)
    return _price(
        tier,
        usage["estimated_input_tokens"],
        usage["estimated_output_tokens"],
        mode="batch" if batch else "inline",
    )


def start_translation_job(
    *,
    job_id: uuid.UUID,
    edition_slug: str,
    target_language: str,
    tier: str = "quality",
    mode: str = "batch",
    register: str = DEFAULT_REGISTER,
    auto_publish: bool = True,
) -> tuple[Edition, bool]:
    """Create and queue the parallel edition for one approved request.

    Returns the edition and whether it was created by this call; a repeated
    ``job_id`` finds the edition it already made.
    """

    existing = Edition.objects.select_related("work", "source_edition").filter(
        external_job_id=job_id
    )
    found = existing.first()
    if found is not None:
        return found, False

    source = _published_canonical(edition_slug)
    _check_options(source, target_language, tier, mode)

    from almonium_studio.catalog.tasks import (
        prepare_translation,
        translate_edition_inline,
    )

    with transaction.atomic():
        edition = create_parallel_translation(
            source_edition=source,
            target_language=target_language,
            register=register,
            tier=tier,
        )
        edition.external_job_id = job_id
        edition.auto_publish = auto_publish
        edition.save(update_fields=["external_job_id", "auto_publish", "updated_at"])
        if mode == "batch":
            transaction.on_commit(lambda: prepare_translation.delay(str(edition.id), tier=tier))
        else:
            transaction.on_commit(lambda: translate_edition_inline.delay(str(edition.id), tier))
    return edition, True


def _latest_translation_run(edition: Edition) -> AIRun | None:
    return (
        AIRun.objects.filter(edition=edition, prompt_template__name=PROMPT_NAME)
        .order_by("-created_at")
        .first()
    )


def _translation_phase(edition: Edition, run: AIRun | None) -> str:
    if edition.status == Edition.Status.PUBLISHED:
        return "published"
    if edition.status == Edition.Status.FAILED:
        return "failed"
    if edition.status == Edition.Status.REVIEW:
        return "qa_gate"
    if edition.status == Edition.Status.READY:
        return "publishing"
    if run is not None and run.status == AIRun.Status.SUCCEEDED:
        return "aligning"
    return "translating"


def _progress(run: AIRun | None) -> dict[str, int] | None:
    if run is None:
        return None
    counts = (run.response_payload or {}).get("request_counts") or {}
    total = counts.get("total")
    if not total:
        return None
    return {"completed": int(counts.get("completed", 0)), "total": int(total)}


def _edition_cost(edition: Edition) -> str:
    total = Decimal("0")
    for value in AIRun.objects.filter(edition=edition).values_list("estimated_cost_usd", flat=True):
        if value is not None:
            total += value
    return str(total.quantize(COST_PLACES)) if total else "0"


def translation_job(edition_id: uuid.UUID) -> Edition:
    edition = (
        Edition.objects.select_related("source_edition", "work")
        .filter(
            id=edition_id,
            external_job_id__isnull=False,
            edition_type=Edition.EditionType.MACHINE_TRANSLATION,
        )
        .first()
    )
    if edition is None:
        raise JobNotFound("Translation job not found.")
    return edition


def translation_status(edition: Edition) -> dict[str, Any]:
    run = _latest_translation_run(edition)
    return {
        "edition_id": str(edition.id),
        "edition_slug": edition.slug,
        "source_edition_slug": edition.source_edition.slug if edition.source_edition else None,
        "target_language": edition.language,
        "status": edition.status,
        "phase": _translation_phase(edition, run),
        "progress": _progress(run),
        "estimated_cost_usd": _edition_cost(edition),
        "error": (run.error if run else "") or "",
        "started_at": edition.created_at,
        "published_at": edition.published_at,
        "published_book_id": edition.published_book_id,
    }


def cancel_translation(edition: Edition) -> Edition:
    """Stop a translation the console no longer wants; the ledger keeps its cost."""

    if edition.status == Edition.Status.PUBLISHED:
        raise JobConflict("Published editions cannot be cancelled.")
    run = _latest_translation_run(edition)
    now = timezone.now()
    if run is not None and run.status in {AIRun.Status.QUEUED, AIRun.Status.SUBMITTED}:
        execution = (run.request_payload or {}).get("execution")
        if run.provider_request_id and execution == "batch":
            try:
                from almonium_studio.ai import gateway

                gateway.batch().cancel(run.provider_request_id)
            except Exception:
                logger.exception(
                    "Could not cancel batch %s at the provider", run.provider_request_id
                )
        run.status = AIRun.Status.FAILED
        run.error = "Cancelled by operator"
        run.finished_at = now
        run.save(update_fields=["status", "error", "finished_at", "updated_at"])
    edition.status = Edition.Status.FAILED
    edition.auto_publish = False
    edition.save(update_fields=["status", "auto_publish", "updated_at"])
    return edition


def continue_after_translation(edition_id: str) -> bool:
    """Queue what follows a finished translation: enrichment, and publication if ordered.

    Returns whether publication was queued. A parallel edition is aligned by
    construction, so it only needs sentence splitting before it may go out; the
    chain runs that first because publication insists on a current split.
    """

    from almonium_studio.catalog.tasks import split_edition_sentences

    edition = Edition.objects.get(id=edition_id)
    if edition.auto_publish and edition.status == Edition.Status.READY:
        from .tasks import publish_assessed_translation

        (
            split_edition_sentences.si(edition_id) | publish_assessed_translation.si(edition_id)
        ).delay()
        return True
    split_edition_sentences.delay(edition_id)
    return False


# --- Library ingests -------------------------------------------------------


def _ingest_phase(edition: Edition, download: SourceDownload | None = None) -> str:
    if download is not None and download.status == SourceDownload.Status.PENDING:
        return "downloading"
    if edition.status == Edition.Status.PUBLISHED:
        return "published"
    if edition.status == Edition.Status.FAILED:
        return "failed"
    if edition.status == Edition.Status.REVIEW:
        return "review"
    if edition.status == Edition.Status.READY:
        return "ready"
    return "ingesting"


def library_ingest(edition_id: uuid.UUID) -> Edition:
    edition = (
        Edition.objects.select_related("work")
        .filter(
            id=edition_id,
            external_job_id__isnull=False,
            work__visibility=Work.Visibility.PUBLIC,
            source_edition__isnull=True,
        )
        .first()
    )
    if edition is None:
        raise JobNotFound("Library ingest not found.")
    return edition


def _work_runs(edition: Edition):
    """The runs that prepare this edition: its own and its derived editions'.

    A production is a run on the source edition, but the adaptations and
    translations it starts write their runs on the editions they make, so the
    product's view of "preparing the work" has to read both.
    """

    return PipelineRun.objects.filter(Q(edition=edition) | Q(edition__source_edition=edition))


def _stage_progress(edition: Edition) -> dict[str, Any]:
    runs = _work_runs(edition)
    succeeded = set(
        runs.filter(status=PipelineRun.Status.SUCCEEDED).values_list("stage", flat=True)
    )
    active = (
        runs.filter(status__in=[PipelineRun.Status.QUEUED, PipelineRun.Status.RUNNING])
        .order_by("-created_at")
        .values_list("stage", flat=True)
        .first()
    )
    return {
        "completed_stages": [stage for stage in PipelineRun.Stage.values if stage in succeeded],
        "current_stage": active,
    }


def source_ingest(edition_id: uuid.UUID) -> Edition:
    edition = (
        Edition.objects.select_related("work", "source_download")
        .filter(
            id=edition_id, source_download__isnull=False, work__visibility=Work.Visibility.PUBLIC
        )
        .first()
    )
    if edition is None:
        raise JobNotFound("Source ingest not found.")
    return edition


def library_ingest_status(edition: Edition) -> dict[str, Any]:
    """The status body of a library or a source ingest; one shape for both."""

    latest_run = edition.pipeline_runs.order_by("-created_at").first()
    download = SourceDownload.objects.filter(edition=edition).first()
    error = (latest_run.error if latest_run else "") or ""
    phase = _ingest_phase(edition, download)
    if download is not None and download.status == SourceDownload.Status.FAILED:
        error = download.error
    elif download is not None and download.live and phase in ("ready", "review"):
        # a live text goes to the shelf as it arrives; one that was refused there has
        # failed the reader, whatever the word lists that follow report
        refused = (
            edition.pipeline_runs.filter(stage=PipelineRun.Stage.PUBLISH)
            .order_by("-created_at")
            .first()
        )
        if refused is not None and refused.status == PipelineRun.Status.FAILED:
            phase, error = "failed", refused.error
    return {
        "edition_id": str(edition.id),
        "slug": edition.slug,
        "status": edition.status,
        "phase": phase,
        # the text the edition is made from; after a fallback, not the one first asked for
        "source": (
            {
                "kind": download.source_kind,
                "page_url": download.source_page_url,
                "download_url": download.download_url,
            }
            if download is not None
            else None
        ),
        "progress": latest_run.progress if latest_run else 0,
        "error": error,
        "published_at": edition.published_at,
        "published_book_id": edition.published_book_id,
        **_stage_progress(edition),
    }
