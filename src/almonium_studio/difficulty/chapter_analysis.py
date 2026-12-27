"""Resumable chapter analysis. Every provider attempt has its own spend-ledger row.

Validated window results live in AIRun; deterministic chapter and book
projections are separate versioned artifacts.
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.db import connection, transaction
from django.db.models import Prefetch
from django.utils import timezone

from almonium_studio.ai import gateway
from almonium_studio.ai.chapter_analysis import (
    LOCALIZED_PROCESSOR_VERSION,
    LOCALIZED_PROMPT_VERSION,
    LOCALIZED_SYSTEM_PROMPT,
    MAX_OUTPUT_TOKENS,
    MAX_REQUEST_BYTES,
    MAX_WINDOW_BYTES,
    MAX_WINDOWS,
    OUTPUT_SCHEMA,
    PROCESSOR_VERSION,
    PROMPT_NAME,
    PROMPT_VERSION,
    SYSTEM_PROMPT,
    ChapterAnalysis,
)
from almonium_studio.ai.cli_calls import AllowanceUsedUp, NetworkDown
from almonium_studio.ai.openai_provider import response_output_text
from almonium_studio.ai.output_language import (
    OutputLanguageError,
    validate_analysis_language,
)
from almonium_studio.ai.pricing import plan_priced
from almonium_studio.ai.seats import Seat
from almonium_studio.catalog.models import (
    AIRun,
    Chapter,
    ContentBlock,
    Edition,
    ModelConfiguration,
    PipelineRun,
    PromptTemplate,
    Work,
)
from almonium_studio.jobs.causes import ALREADY_RUNNING, StillRunning
from almonium_studio.jobs.handover import HandedOver, leave_if_asked
from almonium_studio.translations.ai_translation import TRANSLATION_MODEL_PRICING

LEASE_DURATION = timedelta(minutes=10)


class AnalysisBusy(Exception):
    """Another worker still owns this run."""


class StaleAnalysis(ValueError):
    """The source changed while analysis was queued or running."""


class AnalysisRejected(ValueError):
    """A validated-but-unacceptable model answer; the message never contains book text."""


class CitationRejected(AnalysisRejected):
    """The judge cited words that are not in the text: one bad answer, asked for once more."""


class LanguageRejected(AnalysisRejected):
    """What the judge wrote for readers is not in the book's language: asked for once more."""


class ReadingBusy(StillRunning):
    """Another worker is making this judge's reading of a chapter now, or died making it a
    moment ago."""


PART_READ = "Read the chapters that changed; the others keep the levels they have."


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _hash(value) -> str:
    return hashlib.sha256(_json(value).encode()).hexdigest()


def spec_identity(spec: dict) -> dict:
    """What a reading depends on: the spec without its prices.

    A price is what a call cost, not what was asked; the price table changed five times in
    October 2026 and each change made every chapter read again.
    """

    if isinstance(spec, dict):
        return {k: spec_identity(v) for k, v in spec.items() if k != "pricing_per_million"}
    if isinstance(spec, list):
        return [spec_identity(item) for item in spec]
    return spec


def analysis_spec(language: str = "en") -> dict:
    # Reuse the deployed draft-model setting, but snapshot it independently.
    # No translation configuration or historical price row is mutated.
    localized = language != "en"
    seat = gateway.route(settings.OPENAI_TRANSLATION_DRAFT_MODEL)
    return {
        "provider": seat.provider,
        "model": seat.model,
        "pricing_per_million": gateway.prices(seat, TRANSLATION_MODEL_PRICING["draft"]),
        "processor_version": LOCALIZED_PROCESSOR_VERSION if localized else PROCESSOR_VERSION,
        "prompt_version": LOCALIZED_PROMPT_VERSION if localized else PROMPT_VERSION,
        "system_prompt": LOCALIZED_SYSTEM_PROMPT if localized else SYSTEM_PROMPT,
        "output_schema": OUTPUT_SCHEMA,
        "reasoning_effort": "low",
        "max_output_tokens": MAX_OUTPUT_TOKENS,
        "window_bytes": MAX_WINDOW_BYTES,
        "request_bytes": MAX_REQUEST_BYTES,
        "max_windows": MAX_WINDOWS,
    }


PANEL_PROCESSOR_VERSION = "chapter-analysis-panel-v1"


def edition_spec(edition: Edition) -> dict:
    """What analyses this edition: the configured judges together, or the single API model.

    Where judges are configured (``DIFFICULTY_JUDGES``) they are the chapter analysis: each
    reads every chapter, the strictest decides its level, and that judge's reading supplies
    the chapter's description and recap. One judge of levels, not the single model's
    estimate beside the judges' own. An adaptation is read for its wording alone and three
    times, an original by the whole rubric and once (``pilot_difficulty.judge_readings``).
    With no judges configured the single model reads, as a deployed environment does.
    """

    if not settings.DIFFICULTY_JUDGES:
        return analysis_spec(edition.language)
    from almonium_studio.levels.adaptation_wording import reads_wording
    from almonium_studio.levels.pilot_difficulty import judge_readings, judge_specs

    wording = reads_wording(edition)
    judges = judge_specs(edition.language, wording=wording)
    return {
        "panel": judges,
        "readings": judge_readings(wording=wording),
        "provider": "panel",
        "model": " + ".join(judge["model"] for judge in judges),
        "processor_version": PANEL_PROCESSOR_VERSION,
        **{key: judges[0][key] for key in ("window_bytes", "request_bytes", "max_windows")},
    }


def needs_api_key(spec: dict) -> bool:
    """Whether any reader of this spec is the paid API."""

    return any(reader["provider"] == "openai" for reader in spec.get("panel", [spec]))


def chapter_blocks(chapter: Chapter) -> list[dict]:
    """The nonblank text blocks a chapter is analyzed from, in their stored order.

    An adaptation is read without its protected verse (``ContentBlock.PROTECTED_VERSE``): the
    poem is the original's by rule, and a level that promises the wording must not be closed
    by lines nobody may reword. A chapter that is only verse is read as it is.
    """

    blocks = [
        {"block_id": b.block_id, "text": b.text, "type": b.block_type}
        for b in chapter.blocks.all()
        if b.text.strip()
    ]
    return judged_blocks(blocks, adaptation=chapter.edition.edition_type == "adaptation")


def judged_blocks(blocks: list[dict], *, adaptation: bool) -> list[dict]:
    """The blocks an adaptation's judges read: all of them but the protected verse.

    A chapter that is only verse, a dedication poem, is kept whole by rule, so there is nothing
    in it for the judges to read: it has no level of its own and does not hold the book.
    """

    if not adaptation:
        return blocks
    return [block for block in blocks if block["type"] not in ContentBlock.PROTECTED_VERSE]


_SENTENCE_END = re.compile(r"(?<=[.!?…»«\"“”])\s+")


def fitted_blocks(blocks: list[dict], window_bytes: int) -> list[dict]:
    """The blocks as a reader of ``window_bytes`` windows takes them in.

    A block that fits is passed on untouched, so every window made from such blocks keeps the
    bytes, and the hash, it was read under. A paragraph larger than one window (Kafka writes
    paragraphs of 4,000 words) is read in consecutive pieces cut at sentence ends: each is an
    exact slice of the paragraph with its ``block_id``, its place (``part`` of ``parts``) and
    the character ``offset`` it starts at, so a citation in it still points into the whole
    paragraph. The text is never cut inside a sentence: a sentence longer than a window is
    refused and nothing is truncated.
    """

    fitted = []
    for block in blocks:
        if len(_json([block]).encode()) <= window_bytes:
            fitted.append(block)
            continue
        text = block["text"]
        cuts = [(m.start(), m.end()) for m in _SENTENCE_END.finditer(text)] + [
            (len(text), len(text))
        ]
        pieces, start, end = [], 0, None

        for cut_start, cut_end in cuts:
            if end is not None and not _piece_fits(block, start, cut_start, window_bytes):
                pieces.append((start, end[0]))
                start = end[1]
            end = (cut_start, cut_end)
        pieces.append((start, len(text)))
        for index, (a, b) in enumerate(pieces, 1):
            if not _piece_fits(block, a, b, window_bytes):
                raise ValueError(
                    f"Block {block['block_id']} holds a sentence longer than one analysis "
                    "window; review its segmentation before analysis. No text was truncated."
                )
            fitted.append(
                {**block, "text": text[a:b], "part": index, "parts": len(pieces), "offset": a}
            )
    return fitted


def _piece_fits(block: dict, start: int, end: int, window_bytes: int) -> bool:
    piece = {**block, "text": block["text"][start:end], "part": 999, "parts": 999, "offset": start}
    return len(_json([piece]).encode()) <= window_bytes


def window_parts(blocks: list[dict], window_bytes: int) -> list[list[dict]]:
    """A chapter's blocks cut into the windows the analysis reads, each within ``window_bytes``.

    A window's size is that of ``_json(window)``: its blocks, a comma between two of them and
    the two brackets. It is added up block by block, because writing the whole window out again
    for every block took a second of each request for a long book's contents.
    """

    parts, current, size = [], [], 1
    for block in fitted_blocks(blocks, window_bytes):
        added = len(_json(block).encode()) + 1
        if current and size + added > window_bytes:
            parts.append(current)
            current, size = [], 1
        current.append(block)
        size += added
    if current:
        parts.append(current)
    return parts


def chapter_hash(edition: Edition, chapter: Chapter, blocks: list[dict]) -> str:
    """Fingerprint of one chapter's analyzable text and identity, independent of the spec."""
    return _hash(
        [
            edition.source_sha256,
            edition.language,
            str(chapter.id),
            chapter.sequence,
            chapter.title,
            blocks,
        ]
    )


def _chapters_with_text(edition: Edition):
    """The edition's chapters, each with its blocks loaded without the columns nobody reads here.

    A block's ``sentences`` and ``attributes`` are JSON, and decoding them for the six thousand
    blocks of a long book took as long as fetching its text.
    """

    text = ContentBlock.objects.only(
        "chapter_id", "sequence", "block_id", "block_type", "text"
    ).order_by("sequence")
    return edition.chapters.order_by("sequence").prefetch_related(Prefetch("blocks", text))


def current_chapter_hashes(edition: Edition) -> dict[str, str]:
    """Each chapter's fingerprint for the text as it is now, keyed by chapter id."""
    return {
        str(chapter.id): chapter_hash(edition, chapter, chapter_blocks(chapter))
        for chapter in _chapters_with_text(edition)
    }


def current_chapter_words(edition: Edition) -> dict[str, str]:
    """Each chapter's own words as they are now (``chapter_projections.words_hash``), by id."""

    from almonium_studio.difficulty.chapter_projections import words_hash

    return {
        str(chapter.id): words_hash(chapter_blocks(chapter))
        for chapter in _chapters_with_text(edition)
    }


def snapshot(edition: Edition, spec: dict) -> dict:
    if edition.work.visibility != Work.Visibility.PUBLIC:
        raise ValueError("Chapter analysis is currently available only for public editions.")
    if edition.withdrawal_requested_at:
        raise ValueError("This edition is being withdrawn.")
    if edition.is_parallel_translation:
        raise ValueError(
            "Translation CEFR runs separately. Descriptions follow the source edition."
        )
    if not edition.language:
        raise ValueError("Confirm the edition language before analysis.")
    windows = []
    chapters = []
    for chapter in _chapters_with_text(edition):
        blocks = chapter_blocks(chapter)
        if not blocks:
            continue
        digest = chapter_hash(edition, chapter, blocks)
        parts = window_parts(blocks, spec["window_bytes"])
        chapters.append({"id": str(chapter.id), "hash": digest, "windows": len(parts)})
        for index, part in enumerate(parts, 1):
            data = {
                "language": edition.language,
                "chapter_id": str(chapter.id),
                "chapter_sequence": chapter.sequence,
                "chapter_title": chapter.title,
                "window": index,
                "window_count": len(parts),
                "partial": len(parts) > 1,
                "blocks": part,
            }
            if len(_json(data).encode()) > spec["request_bytes"]:
                raise ValueError("Chapter metadata exceeds the analysis request limit.")
            windows.append(
                {
                    "hash": _hash([spec_identity(spec), digest, data]),
                    # the hash a reading of this window was kept under before prices left it
                    "legacy_hash": _hash([spec, digest, data]),
                    "data": data,
                }
            )
            if len(windows) > spec["max_windows"]:
                raise ValueError(
                    f"Analysis is limited to {spec['max_windows']} windows per edition."
                )
    if not windows:
        raise ValueError("No chapter text is available to analyze.")
    return {
        "hash": _hash([spec_identity(spec), chapters]),
        "chapters": chapters,
        "windows": windows,
    }


def queue_analysis(edition_id: str, *, only: set[str] | None = None) -> PipelineRun:
    """Snapshot inputs in HTTP; dispatch only after the queued record commits.

    ``only`` names the chapters to have read, by id, in a book whose other chapters keep the
    levels they show though their readings cannot be found again (the text was respelled since).
    Such a run has not read the book and does not end as one that has.
    """
    from almonium_studio.difficulty.chapter_projections import enqueue_projection
    from almonium_studio.difficulty.tasks import analyze_edition_chapters
    from almonium_studio.sources import source_check

    edition = Edition.objects.select_related("work").get(id=edition_id)
    if edition.edition_type == Edition.EditionType.ORIGINAL:
        # nobody is paid to read a file that is not the book, or one whose words the source
        # check is about to change: a first reading waits for the check's answer. A book read
        # before keeps its readings by the chapter, so that one goes on.
        if said := source_check.unsound(edition):
            raise ValueError(f"The level reading is not started on this text. {said}")
        if (
            source_check.being_read(edition)
            and not edition.pipeline_runs.filter(stage=PipelineRun.Stage.CHAPTER_ANALYSIS).exists()
        ):
            raise ValueError(
                "The level reading waits for the source check, which is reading this text."
            )
    spec = edition_spec(edition)
    if needs_api_key(spec) and not settings.OPENAI_API_KEY:
        raise ValueError("No OpenAI key is configured.")
    plan = snapshot(edition, spec)
    with transaction.atomic():
        run, _ = PipelineRun.objects.get_or_create(
            idempotency_key=f"{edition.id}:chapter-analysis:{plan['hash']}",
            defaults={
                "edition": edition,
                "stage": PipelineRun.Stage.CHAPTER_ANALYSIS,
                "processor_version": spec["processor_version"],
                "input_hash": plan["hash"],
                "summary": {
                    "spec": spec,
                    "chapters": len(plan["chapters"]),
                    "windows": len(plan["windows"]),
                    "completed_windows": 0,
                },
            },
        )
        run = PipelineRun.objects.select_for_update(no_key=True).get(id=run.id)
        # Re-dispatch queued runs too: a broker failure after commit is repairable.
        live = run.status == PipelineRun.Status.RUNNING and (
            run.updated_at > timezone.now() - LEASE_DURATION
        )
        if run.status == PipelineRun.Status.SUCCEEDED:
            enqueue_projection(str(run.id))
        if run.status != PipelineRun.Status.SUCCEEDED and not live:
            run.status = PipelineRun.Status.QUEUED
            run.error = ""
            run.finished_at = None
            run.summary = {**run.summary, "only": sorted(only or ())}
            run.save(update_fields=["status", "error", "finished_at", "summary", "updated_at"])

            def dispatch():
                try:
                    analyze_edition_chapters.delay(str(run.id))
                except Exception:
                    PipelineRun.objects.filter(id=run.id, status=PipelineRun.Status.QUEUED).update(
                        status=PipelineRun.Status.FAILED,
                        error="Could not reach the job queue. Use Analyze / resume to try again.",
                        finished_at=timezone.now(),
                        updated_at=timezone.now(),
                    )
                    raise ValueError("Could not reach the job queue. Please retry.") from None

            transaction.on_commit(dispatch)
    return run


def _configuration(spec: dict) -> tuple[ModelConfiguration, PromptTemplate]:
    values = {
        "provider": spec["provider"],
        "model": spec["model"],
        "purpose": PROMPT_NAME,
        "parameters": spec,
    }
    configuration, _ = ModelConfiguration.objects.get_or_create(
        name=f"chapter-analysis-{_hash(spec)[:32]}", defaults=values
    )
    prompt_values = {
        "purpose": PROMPT_NAME,
        "system_prompt": spec["system_prompt"],
        "user_template": "{chapter_json}",
        "output_schema": spec["output_schema"],
    }
    prompt, _ = PromptTemplate.objects.get_or_create(
        name=PROMPT_NAME,
        version=spec["prompt_version"],
        defaults={**prompt_values, "active": True},
    )
    if not configuration.enabled or not prompt.active:
        raise ValueError("Chapter analysis model or prompt is disabled.")
    if any(getattr(configuration, key) != value for key, value in values.items()) or any(
        getattr(prompt, key) != value for key, value in prompt_values.items()
    ):
        raise ValueError("Analysis configuration changed in place; create a new version.")
    return configuration, prompt


def _claim(run_id: str) -> tuple[PipelineRun, str] | None:
    with transaction.atomic():
        run = PipelineRun.objects.select_for_update(no_key=True).filter(id=run_id).first()
        # A cancelled run stays cancelled when its message comes round again after a worker
        # restart; asking for the analysis anew queues it first.
        if run is None or run.status in (
            PipelineRun.Status.SUCCEEDED,
            PipelineRun.Status.CANCELLED,
        ):
            return None
        if run.stage != PipelineRun.Stage.CHAPTER_ANALYSIS:
            raise ValueError("Not a chapter-analysis run.")
        if (
            run.status == PipelineRun.Status.RUNNING
            and run.updated_at > timezone.now() - LEASE_DURATION
        ):
            raise AnalysisBusy(f"Chapter analysis is {ALREADY_RUNNING}.")
        token = uuid.uuid4().hex
        run.status = PipelineRun.Status.RUNNING
        run.started_at = timezone.now()
        run.finished_at = None
        run.error = ""
        run.summary = {**run.summary, "lease": token}
        run.save()
        run.ai_runs.filter(status=AIRun.Status.SUBMITTED).update(
            status=AIRun.Status.FAILED,
            error="Worker lease expired; provider usage may be unknown. Retrying is a new attempt.",
            finished_at=timezone.now(),
            updated_at=timezone.now(),
        )
        return run, token


def _update_run(run: PipelineRun, token: str, **fields) -> None:
    updated = PipelineRun.objects.filter(id=run.id, summary__lease=token).update(
        **fields, updated_at=timezone.now()
    )
    if not updated:
        raise StaleAnalysis("Analysis was removed or another worker took over.")


def _current_plan(run: PipelineRun, spec: dict) -> dict:
    edition = Edition.objects.select_related("work").filter(id=run.edition_id).first()
    if edition is None:
        raise StaleAnalysis("Edition was removed during analysis.")
    plan = snapshot(edition, spec)
    if plan["hash"] != run.input_hash:
        raise StaleAnalysis("Text or chapter metadata changed. Queue analysis for the new version.")
    return plan


def _locate(text: str, quote: str) -> tuple[int, int] | None:
    """Exact match first; then forgive stray or missing whitespace and letter case."""
    start = text.find(quote)
    if start >= 0:
        return start, start + len(quote)
    compact = "".join(quote.split())
    if not compact:
        return None
    pattern = r"\s*".join(re.escape(char) for char in compact)
    match = re.search(pattern, text, re.IGNORECASE)
    return (match.start(), match.end()) if match else None


def _verify_citations(result: ChapterAnalysis, data: dict) -> tuple[ChapterAnalysis, list, list]:
    """Drop citations the text cannot back; reject only when nothing verifiable remains.

    Quotes and surfaces are rewritten to the exact source substring so stored
    payloads never carry the model's spelling of the book.
    """
    blocks = {b["block_id"]: b["text"] for b in data["blocks"]}
    # a paragraph read in pieces: a citation's place counts from the paragraph's start
    offsets = {b["block_id"]: b.get("offset", 0) for b in data["blocks"]}
    spans, notes = [], []
    evidence, hard_words = [], []
    for kind, items, keep in (
        ("evidence", result.evidence, evidence),
        ("hard word", result.hard_words, hard_words),
    ):
        for item in items:
            quote = getattr(item, "quote", None) or item.surface
            located = _locate(blocks.get(item.block_id, ""), quote)
            if located is None:
                notes.append(f"Dropped {kind} not found in block {item.block_id}.")
                continue
            start, end = located
            exact = blocks[item.block_id][start:end]
            field = "quote" if kind == "evidence" else "surface"
            keep.append(item.model_copy(update={field: exact}))
            shift = offsets[item.block_id]
            spans.append({"block_id": item.block_id, "start": start + shift, "end": end + shift})
    if not evidence:
        raise CitationRejected("No cited evidence occurs in the analyzed text.")
    if any(len(s) > 100 for s in [*result.themes, *result.characters, *result.content_flags]):
        raise AnalysisRejected("Analysis labels exceed the output limit.")
    unsupported = []
    if result.content_flags and not any(e.dimension == "content" for e in evidence):
        unsupported = list(result.content_flags)
        notes.append("Content flags lack cited content evidence; kept as unsupported suggestions.")
    result = result.model_copy(
        update={
            "evidence": evidence,
            "hard_words": hard_words,
            "content_flags": [f for f in result.content_flags if f not in unsupported],
        }
    )
    return result, spans, [*notes, *(f"Unsupported content flag: {f}" for f in unsupported)]


def _record_response(ai_run: AIRun, response: dict, spec: dict) -> bool:
    """Save usage before parsing; purge and late responses must not resurrect text."""
    usage = response.get("usage") or {}
    inputs = usage.get("input_tokens", 0)
    outputs = usage.get("output_tokens", 0)
    cached = (usage.get("input_tokens_details") or {}).get("cached_tokens", 0)
    prices = spec["pricing_per_million"]
    cost = (
        Decimal(max(0, inputs - cached)) * Decimal(prices["input"])
        + Decimal(cached) * Decimal(prices["cached_input"])
        + Decimal(outputs) * Decimal(prices["output"])
    ) / Decimal(1_000_000)
    cost = plan_priced(response, cost)
    with transaction.atomic():
        current = AIRun.objects.select_for_update(no_key=True).get(id=ai_run.id)
        current.input_tokens = inputs
        current.cached_input_tokens = cached
        current.output_tokens = outputs
        current.reasoning_tokens = (usage.get("output_tokens_details") or {}).get(
            "reasoning_tokens", 0
        )
        current.estimated_cost_usd = cost if usage else None
        current.plan_account = response.get("plan_account", "")
        current.provider_request_id = response.get("id", "")
        current.save(update_fields=[*AIRun.USAGE_FIELDS, "provider_request_id", "updated_at"])
        return current.edition_id is not None


def _attempt(
    run: PipelineRun,
    window: dict,
    spec: dict,
    configuration,
    prompt,
    provider,
    *,
    reader_facing: bool = True,
) -> AIRun:
    """One window's analysis. ``reader_facing`` is false when only the level is used.

    The language gate exists for prose a reader is shown. A pilot's blind judge shows none,
    and the detector misreads short Latinate English ("Financial protection against specified
    losses or damage." scores as Spanish), which would fail a sound reading.
    """

    cached = (
        AIRun.objects.filter(
            edition_id=run.edition_id,
            input_hash__in=[h for h in (window["hash"], window.get("legacy_hash")) if h],
            status=AIRun.Status.SUCCEEDED,
            prompt_template=prompt,
            model_configuration=configuration,
        )
        .order_by("created_at", "id")
        .first()
    )
    if cached:
        return cached
    ai_run = AIRun.objects.create(
        edition_id=run.edition_id,
        pipeline_run=run,
        input_hash=window["hash"],
        idempotency_key=f"chapter-analysis:{uuid.uuid4()}",
        model_configuration=configuration,
        prompt_template=prompt,
        status=AIRun.Status.SUBMITTED,
        started_at=timezone.now(),
        request_payload={"execution": "direct", "window": window["data"]},
    )
    body = {
        "model": spec["model"],
        "instructions": spec["system_prompt"],
        "input": _json(window["data"]),
        "reasoning": {"effort": spec["reasoning_effort"]},
        "max_output_tokens": spec["max_output_tokens"],
        "text": {
            "format": {
                "type": "json_schema",
                "name": "chapter_analysis",
                "strict": True,
                "schema": spec["output_schema"],
            }
        },
        "store": False,
    }
    result = None
    try:
        response = (
            provider
            or gateway.provider(Seat(spec["provider"], spec["model"]), job="chapter-analysis")
        ).respond(body)
        if not _record_response(ai_run, response, spec):
            raise StaleAnalysis("Edition was removed while the provider was responding.")
        if response.get("status") != "completed":
            raise ValueError("Provider response was incomplete or refused.")
        result = ChapterAnalysis.model_validate_json(response_output_text(response))
        if reader_facing:
            validate_analysis_language(result, window["data"]["language"])
        result, spans, notes = _verify_citations(result, window["data"])
        _current_plan(run, spec)
        with transaction.atomic():
            current = AIRun.objects.select_for_update(no_key=True).get(id=ai_run.id)
            if current.edition_id is None:
                raise StaleAnalysis("Edition was removed during analysis.")
            current.status = AIRun.Status.SUCCEEDED
            current.response_payload = {
                "analysis": result.model_dump(mode="json"),
                "evidence_spans": spans,
                "validation_notes": notes,
            }
            current.finished_at = timezone.now()
            current.save(update_fields=["status", "response_payload", "finished_at", "updated_at"])
        return current
    except Exception as error:
        from almonium_studio.spending.spend import record_failed_call

        record_failed_call(
            ai_run.id,
            error,
            provider=spec["provider"],
            model=spec["model"],
            prices=spec["pricing_per_million"],
        )
        # Schema and provider exceptions can contain book text, so only our own
        # messages are stored verbatim; source-bearing payloads are handled by purge.
        if isinstance(error, OutputLanguageError) and result is not None:
            # Keep rejected prose reviewable without ever projecting it as accepted.
            # The ownership filter prevents a late failure from undoing a purge.
            AIRun.objects.filter(id=ai_run.id, edition__isnull=False).update(
                response_payload={"rejected_analysis": result.model_dump(mode="json")}
            )
        data = window["data"]
        where = f"Chapter {data['chapter_sequence']} window {data['window']}/{data['window_count']}"
        # a used-up allowance is the plan's state, not the answer's: its message has no book text
        if isinstance(
            error,
            (
                StaleAnalysis,
                AnalysisRejected,
                CitationRejected,
                OutputLanguageError,
                AllowanceUsedUp,
                NetworkDown,
            ),
        ):
            reason = str(error)
        else:
            reason = f"{type(error).__name__}: the answer did not complete validation."
        AIRun.objects.filter(id=ai_run.id).update(
            status=AIRun.Status.FAILED,
            error=f"{where}: {reason}",
            finished_at=timezone.now(),
            updated_at=timezone.now(),
        )
        # each of these is handled by name above: a stale plan stops the run, a used-up
        # allowance holds the book without a start, a bad citation or an answer in another
        # language is asked for once more
        if isinstance(error, (StaleAnalysis, AllowanceUsedUp, NetworkDown)):
            raise
        if isinstance(error, CitationRejected):
            raise CitationRejected(f"{where}: {reason}") from None
        if isinstance(error, OutputLanguageError):
            raise LanguageRejected(f"{where}: {reason}") from None
        raise AnalysisRejected(f"{where}: {reason}") from None


def _named(error: Exception) -> str:
    """An error as a run records it: our own messages and a used-up allowance in full, since
    they carry no book text; anything else by type only."""

    if isinstance(error, (AnalysisRejected, ReadingBusy, AllowanceUsedUp, NetworkDown)):
        return str(error)
    return type(error).__name__


def analyze_chapters(run_id: str, *, provider=None) -> None:
    from almonium_studio.difficulty.chapter_projections import refresh_projections

    if PipelineRun.objects.filter(id=run_id, status=PipelineRun.Status.SUCCEEDED).exists():
        refresh_projections(run_id)
        return
    claimed = _claim(run_id)
    if claimed is None:
        return
    run, token = claimed
    spec = run.summary["spec"]
    try:
        plan = _current_plan(run, spec)
        if "panel" in spec:
            _read_with_judges(run, token, spec, plan, provider)
            _current_plan(run, spec)
            part = bool(run.summary.get("only"))
            _update_run(
                run,
                token,
                status=PipelineRun.Status.CANCELLED if part else PipelineRun.Status.SUCCEEDED,
                error=PART_READ if part else "",
                finished_at=timezone.now(),
            )
            from almonium_studio.translations.metadata_translation import (
                queue_for_translations_of,
            )

            queue_for_translations_of(run.edition)
            return
        configuration, prompt = _configuration(spec)
        refresh_projections(run_id, token=token)
        results = []
        for window in plan["windows"]:
            leave_if_asked()
            _current_plan(run, spec)
            _update_run(run, token, status=PipelineRun.Status.RUNNING)
            ai_run = _attempt(run, window, spec, configuration, prompt, provider)
            results.append(str(ai_run.id))
            run.summary = {**run.summary, "completed_windows": len(results), "results": results}
            _update_run(
                run,
                token,
                summary=run.summary,
                progress=int(100 * len(results) / len(plan["windows"])),
            )
            refresh_projections(run_id, token=token)
        _current_plan(run, spec)
        _update_run(run, token, status=PipelineRun.Status.SUCCEEDED, finished_at=timezone.now())
    except HandedOver:
        # This worker was told to finish (jobs/handover.py). The chapters read are kept under
        # their text; the run is given up, so that the worker the job is sent to takes it at
        # once and not when the lease has run out.
        PipelineRun.objects.filter(id=run.id, summary__lease=token).update(
            status=PipelineRun.Status.QUEUED, updated_at=timezone.now()
        )
        raise
    except Exception as error:
        PipelineRun.objects.filter(id=run.id, summary__lease=token).update(
            status=(
                PipelineRun.Status.CANCELLED
                if isinstance(error, StaleAnalysis)
                # its job comes back for it (difficulty/tasks.py)
                else PipelineRun.Status.QUEUED
                if isinstance(error, ReadingBusy)
                else PipelineRun.Status.FAILED
            ),
            error=(
                str(error)
                if isinstance(error, StaleAnalysis)
                else (f"{_named(error)} — retry reuses validated windows.")
            ),
            finished_at=timezone.now(),
            updated_at=timezone.now(),
        )
        raise
    # The descriptions changed; each companion's contents are translated from them.
    from almonium_studio.translations.metadata_translation import queue_for_translations_of

    queue_for_translations_of(run.edition)


@contextmanager
def _lease_kept(run: PipelineRun, token: str):
    """Keep a run's lease while a slow reader works.

    The single model answers a window in seconds and the run is touched after each. A judge
    on a plan can take minutes over one chapter, and a run nobody has touched for the length
    of the lease is taken for abandoned and started again by whoever asks next.
    """

    done = threading.Event()

    def beat():
        try:
            while not done.wait(60):
                PipelineRun.objects.filter(id=run.id, summary__lease=token).update(
                    updated_at=timezone.now()
                )
        finally:
            connection.close()

    thread = threading.Thread(target=beat, daemon=True)
    thread.start()
    try:
        yield
    finally:
        done.set()
        thread.join()


def _read_with_judges(run: PipelineRun, token: str, spec: dict, plan: dict, provider) -> None:
    """The judges read every chapter; the strictest judge's reading is the chapter's analysis.

    Each judge's reading is saved by ``judge_text`` under the chapter and its text, so a
    chapter already read, or carried over a small edit, costs nothing here. The run records
    which reading stands for each window of its plan, and the projections are built from
    those as they are from the single model's results.
    """

    from almonium_studio.difficulty.chapter_projections import refresh_projections
    from almonium_studio.levels.adaptation_wording import judge_verdicts
    from almonium_studio.levels.pilot_difficulty import decisive_runs

    edition = Edition.objects.select_related("work").get(id=run.edition_id)
    chapters = {str(c.id): c for c in edition.chapters.prefetch_related("blocks")}
    windows: dict[str, list[dict]] = {}
    only = set(run.summary.get("only") or ())
    for window in plan["windows"]:
        if only and window["data"]["chapter_id"] not in only:
            continue
        windows.setdefault(window["data"]["chapter_id"], []).append(window)
    workers = max(1, settings.DIFFICULTY_JUDGE_WORKERS)

    def read(chapter_id: str) -> tuple[str, list[dict]]:
        # a worker told to finish reads the chapters it has begun and leaves the others
        leave_if_asked()
        try:
            return chapter_id, judge_verdicts(edition, chapters[chapter_id], provider=provider)
        finally:
            if workers > 1:
                # each thread opened its own database connection
                connection.close()

    standing: dict[str, str] = {}
    judges: dict[str, list[dict]] = {}
    refresh_projections(str(run.id), token=token)
    with _lease_kept(run, token), ThreadPoolExecutor(max_workers=workers) as pool:
        answers = pool.map(read, windows) if workers > 1 else map(read, windows)
        for chapter_id, verdicts in answers:
            _current_plan(run, spec)
            kept = decisive_runs(verdicts)
            if len(kept) != len(windows[chapter_id]):
                raise AnalysisRejected("The judges read a chapter in other windows than its plan.")
            for window, ai_run_id in zip(windows[chapter_id], kept, strict=True):
                standing[window["hash"]] = ai_run_id
            judges[chapter_id] = [
                {
                    "model": verdict["model"],
                    "level": verdict["max_level"],
                    "readings": verdict.get("readings", [verdict["max_level"]]),
                }
                for verdict in verdicts
            ]
            run.summary = {
                **run.summary,
                "completed_windows": len(standing),
                "results": list(standing.values()),
                "window_results": standing,
                "judges": judges,
            }
            _update_run(
                run,
                token,
                status=PipelineRun.Status.RUNNING,
                summary=run.summary,
                progress=int(100 * len(standing) / len(plan["windows"])),
            )
            refresh_projections(str(run.id), token=token)


def carry_analysis_forward(edition: Edition, *, max_change: float = 0.02) -> dict | None:
    """Keep the difficulty verdict for text that changed by a phrase, not by a chapter.

    A judged window whose words differ from the judged text by no more than
    ``max_change`` keeps its result under the new text: the run and its
    windows are re-keyed and the projections rebuilt from them, for free. A
    bigger change, or a window that was never judged, returns None and the
    caller queues a real analysis. Re-judging a whole book to confirm a few
    corrected phrases costs money and, worse, invites judge noise into a gate
    the text did not move.
    """

    import difflib

    from almonium_studio.difficulty.chapter_projections import refresh_projections

    spec = edition_spec(edition)
    if "panel" in spec:
        # The judges' readings are carried chapter by chapter (carry_wording_forward); the
        # analysis is then run again, and reads only the chapters they have not read.
        return None
    run = (
        edition.pipeline_runs.filter(
            stage=PipelineRun.Stage.CHAPTER_ANALYSIS,
            status=PipelineRun.Status.SUCCEEDED,
            summary__spec=spec,
        )
        .order_by("-created_at")
        .first()
    )
    if run is None:
        return None
    plan = snapshot(edition, spec)
    if plan["hash"] == run.input_hash:
        return {"carried": []}
    key = f"{edition.id}:chapter-analysis:{plan['hash']}"
    if PipelineRun.objects.filter(idempotency_key=key).exclude(id=run.id).exists():
        return None  # an analysis of this exact text already exists or is queued
    judged = {}
    for result in AIRun.objects.filter(
        id__in=run.summary.get("results", []), status=AIRun.Status.SUCCEEDED
    ):
        data = result.request_payload["window"]
        judged[(data["chapter_id"], data["window"])] = result
    known = set(
        AIRun.objects.filter(
            edition=edition,
            status=AIRun.Status.SUCCEEDED,
            input_hash__in=[w["hash"] for w in plan["windows"]],
        ).values_list("input_hash", flat=True)
    )
    rekey, carried = [], []
    for window in plan["windows"]:
        if window["hash"] in known:
            continue
        data = window["data"]
        result = judged.get((data["chapter_id"], data["window"]))
        if result is None or result.input_hash in known:
            return None
        before = re.findall(
            r"\S+", " ".join(b["text"] for b in result.request_payload["window"]["blocks"])
        )
        after = re.findall(r"\S+", " ".join(b["text"] for b in data["blocks"]))
        change = 1 - difflib.SequenceMatcher(None, before, after, autojunk=False).ratio()
        if change > max_change:
            return None
        rekey.append((result, window["hash"]))
        carried.append(
            {"chapter_id": data["chapter_id"], "window": data["window"], "change": round(change, 4)}
        )
    with transaction.atomic():
        for result, new_hash in rekey:
            AIRun.objects.filter(id=result.id).update(
                input_hash=new_hash, updated_at=timezone.now()
            )
        run.input_hash = plan["hash"]
        run.idempotency_key = key
        run.summary = {**run.summary, "carried": [*run.summary.get("carried", []), *carried]}
        run.save(update_fields=["input_hash", "idempotency_key", "summary", "updated_at"])
    refresh_projections(str(run.id))
    return {"carried": carried}


def analysis_context(edition: Edition) -> dict:
    """Only results for the exact current snapshot appear as current proposals.

    A parallel translation has no analysis of its own to show: its level and
    descriptions come from the source, and a run queued before that rule
    stays in the ledger without surfacing as this edition's assessment.
    """
    if edition.work.visibility != Work.Visibility.PUBLIC or edition.is_parallel_translation:
        return {}
    run = edition.pipeline_runs.filter(stage=PipelineRun.Stage.CHAPTER_ANALYSIS).first()
    context = {
        "chapter_analysis_run": run,
        "chapter_analysis_enabled": bool(settings.OPENAI_API_KEY or settings.DIFFICULTY_JUDGES),
        "projection_state": "pending",
    }
    if not run:
        return context
    try:
        plan = snapshot(edition, edition_spec(edition))
        # The text was read to answer whether the run is current; who needs the chapters'
        # fingerprints next (``public_chapters``) takes them from here and reads it once.
        context["chapter_hashes"] = {row["id"]: row["hash"] for row in plan["chapters"]}
        from almonium_studio.difficulty.chapter_projections import words_hash

        read: dict[str, list] = {}
        for window in plan["windows"]:
            read.setdefault(window["data"]["chapter_id"], []).extend(window["data"]["blocks"])
        context["chapter_words"] = {chapter: words_hash(blocks) for chapter, blocks in read.items()}
        current = edition.pipeline_runs.filter(
            stage=PipelineRun.Stage.CHAPTER_ANALYSIS,
            input_hash=plan["hash"],
        ).first()
        if current:
            run = current
            context["chapter_analysis_run"] = run
        stale = plan["hash"] != run.input_hash
    except (ValueError, KeyError):
        stale = True
    context["chapter_analysis_stale"] = stale
    context["chapter_analysis_results"] = (
        []
        if stale
        else AIRun.objects.filter(
            id__in=run.summary.get("results", []),
            edition=edition,
            status=AIRun.Status.SUCCEEDED,
        ).order_by("created_at")
    )
    from almonium_studio.difficulty.chapter_projections import projection_context

    context.update(projection_context(edition, context))
    return context
