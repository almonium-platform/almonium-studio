"""Paid fidelity audit: adapted blocks read beside their source by a literary-editor prompt.

Two shapes share one ledger contract. A pilot audit reads a chapter sample's
output beside the snapshot it was generated from and hangs off the pilot run.
An edition audit reads every chapter of an adaptation beside its source
edition, keeps material findings as review items on the adaptation, and is one
of the two gates a level has to pass before the work's floor counts it.

An edition's paragraph is read once as it stands. When a chapter changes after
its audit (a correction written in, a paragraph rewritten), the auditors are
sent the paragraphs that changed and no others, and what they found in the rest
is kept (``read_by_all``, ``_keep_findings``). Until 24 December 2026 they were
sent the whole chapter again after every round of corrections.
"""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.db import connection, transaction
from django.utils import timezone

from almonium_studio.ai import gateway
from almonium_studio.ai.cli_calls import AllowanceUsedUp, NetworkDown, recorded_error
from almonium_studio.ai.fidelity import (
    MAX_OUTPUT_TOKENS,
    OUTPUT_SCHEMA,
    PROMPT_NAME,
    PROMPT_VERSION,
    PURPOSE,
    SECOND_OPINION_PROMPT,
    SECOND_OPINION_PROMPT_NAME,
    SECOND_OPINION_SCHEMA,
    SYSTEM_PROMPT,
    Review,
    SecondOpinion,
)
from almonium_studio.ai.openai_provider import response_output_text
from almonium_studio.ai.output_language import validate_rewritten_language
from almonium_studio.ai.pricing import has_price, plan_priced, seat_prices
from almonium_studio.ai.seats import Seat
from almonium_studio.catalog.models import (
    AIRun,
    Edition,
    ModelConfiguration,
    PipelineRun,
    PromptTemplate,
    TextQualityFinding,
)
from almonium_studio.jobs.causes import StillRunning
from almonium_studio.jobs.handover import leave_if_asked
from almonium_studio.jobs.heartbeat import heartbeat
from almonium_studio.jobs.watch import take_back
from almonium_studio.levels.adaptation import (
    PILOT_VERSIONS,
    digest,
    source_snapshot,
)
from almonium_studio.translations.ai_translation import TRANSLATION_MODEL_PRICING

AUDIT_VERSION = "fidelity-audit-v1"
# A machine translation's findings come from translations/translation_review.py and share this
# queue.
TRANSLATION_REVIEW_VERSION = "translation-review-v3"
SEVERITIES = ("material", "minor", "uncertain")
# Every finding is a reviewable text-quality finding the editor applies or
# dismisses, never a note to acknowledge. Only material ones hold the gate.
FINDING_PREFIX = "fidelity_"
FINDING_CODES = {severity: f"{FINDING_PREFIX}{severity}" for severity in SEVERITIES}
CONFIDENCE = {"material": 0.9, "minor": 0.6, "uncertain": 0.3}
# A whole pilot-sized chapter (40,000 characters) pairs into well under this,
# so a sample is one request; a long chapter of a full edition splits by block.
WINDOW_BYTES = 160_000
LEASE_DURATION = timedelta(minutes=15)
# Sent with the paragraphs of a chapter that was audited before, so that a gap between two of
# them is not taken for text the level left out. It is part of the request, not of the prompt:
# PROMPT_VERSION does not move and a whole chapter's reading is found by the same key as before.
CHANGED_ONLY_NOTE = (
    "These are the paragraphs of this chapter that changed since it was last read. The "
    "paragraphs between them were read as they stand and are not shown."
)


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _hash(value) -> str:
    return hashlib.sha256(_json(value).encode()).hexdigest()


def audit_spec(tier: str | None = None) -> dict:
    tier = tier or settings.OPENAI_FIDELITY_TIER
    if tier not in TRANSLATION_MODEL_PRICING:
        raise ValueError("The fidelity audit tier must be 'quality' or 'draft'.")
    return {
        "provider": "openai",
        "tier": tier,
        "model": (
            settings.OPENAI_TRANSLATION_QUALITY_MODEL
            if tier == "quality"
            else settings.OPENAI_TRANSLATION_DRAFT_MODEL
        ),
        "reasoning_effort": "high",
        "pricing_per_million": TRANSLATION_MODEL_PRICING[tier],
        "prompt_name": PROMPT_NAME,
        "prompt_version": PROMPT_VERSION,
        "max_output_tokens": MAX_OUTPUT_TOKENS,
        "window_bytes": WINDOW_BYTES,
    }


def auditor_specs() -> list[dict]:
    """The fidelity auditors of a pilot, each as the audit spec it reads with.

    With no seats configured the auditor is the API tier's model alone, under the spec every
    past pilot audit was saved with.
    """

    base = audit_spec()
    if not settings.FIDELITY_AUDITORS:
        return [base]
    specs = []
    for setting in settings.FIDELITY_AUDITORS.split(","):
        seat = gateway.route(setting)
        if not has_price(seat.model):
            raise ValueError(f"No price is known for {seat.model}; add it to ai/pricing.py")
        specs.append(
            {
                **base,
                "provider": seat.provider,
                "tier": "seat",
                "model": seat.model,
                "reasoning_effort": seat.effort or base["reasoning_effort"],
                "pricing_per_million": seat_prices(seat.provider, seat.model),
            }
        )
    return specs


def auditor_label() -> str:
    """The auditors by name, as a review and a probe record who audited."""

    return " + ".join(spec["model"] for spec in auditor_specs())


def _identity(spec: dict) -> dict:
    """What can change an answer: model, effort, prompt. Prices and tier names cannot."""

    return {
        # a plan's CLI wraps the request in its own instructions, so it is not the API's reader
        **({"provider": spec["provider"]} if spec["provider"] != "openai" else {}),
        "model": spec["model"],
        "reasoning_effort": spec["reasoning_effort"],
        "prompt_version": spec["prompt_version"],
        "window_bytes": spec["window_bytes"],
    }


# An auditor's reading stands when its model moves to the next version: it was asked the same
# thing the same way, and the owner chose that model when it read. Reading a book again
# because a name changed buys the same answer twice (83 finished levels on 25 December 2026).
# A model whose readings are not to be trusted is named here, and only then are they dropped.
DISCARDED_AUDIT_MODELS: frozenset[str] = frozenset()


def stands_for(read: dict | None, asked: dict) -> bool:
    """Whether a reading made under ``read`` answers what ``asked`` asks today.

    The same provider, effort, prompt and window size: everything that changes the question.
    The model's name is who answered, not what was asked.
    """

    try:
        read, asked = _identity(read), _identity(asked)
    except (KeyError, TypeError):
        return False
    if read["model"] in DISCARDED_AUDIT_MODELS:
        return False
    return {**read, "model": None} == {**asked, "model": None}


def _run_specs(run: PipelineRun) -> list[dict]:
    """The auditors an audit was read by, as it recorded them."""

    return run.summary.get("specs") or [run.summary["spec"]]


def _asked_alike(run: PipelineRun, specs: list[dict]) -> list[dict] | None:
    """The run's own auditors, when each one's reading stands for today's in its place."""

    try:
        own = _run_specs(run)
    except KeyError:
        return None
    if len(own) != len(specs):
        return None
    if all(stands_for(was, now) for was, now in zip(own, specs, strict=True)):
        return own
    return None


def _readers(spec: dict) -> tuple[list, PromptTemplate]:
    """Every saved auditor whose readings stand for ``spec``: today's and its earlier versions."""

    configuration, prompt = _configuration(spec)
    standing = [
        saved.pk
        for saved in ModelConfiguration.objects.filter(purpose=PURPOSE)
        if saved.pk == configuration.pk or stands_for(saved.parameters, spec)
    ]
    return standing, prompt


def _configuration(spec: dict) -> tuple[ModelConfiguration, PromptTemplate]:
    configuration, _ = ModelConfiguration.objects.get_or_create(
        name=f"fidelity-audit-{_hash(_identity(spec))[:32]}",
        defaults={
            "provider": spec["provider"],
            "model": spec["model"],
            "purpose": PURPOSE,
            "parameters": spec,
        },
    )
    prompt, _ = PromptTemplate.objects.get_or_create(
        name=PROMPT_NAME,
        version=spec["prompt_version"],
        defaults={
            "purpose": PURPOSE,
            "system_prompt": SYSTEM_PROMPT,
            "user_template": "{pairs_json}",
            "output_schema": OUTPUT_SCHEMA,
            "active": True,
        },
    )
    if prompt.system_prompt != SYSTEM_PROMPT or prompt.output_schema != OUTPUT_SCHEMA:
        raise ValueError(
            f"Fidelity prompt v{spec['prompt_version']} is already saved with different text "
            "or schema. Bump PROMPT_VERSION instead of editing a saved prompt."
        )
    if not configuration.enabled or not prompt.active:
        raise ValueError("The fidelity audit model or prompt is disabled.")
    return configuration, prompt


def _windows(pairs: list[dict], spec: dict) -> list[list[dict]]:
    parts: list[list[dict]] = []
    current: list[dict] = []
    for pair in pairs:
        if len(_json([pair]).encode()) > spec["window_bytes"]:
            raise ValueError(f"Block {pair['block_id']} exceeds the fidelity audit window limit.")
        if current and len(_json([*current, pair]).encode()) > spec["window_bytes"]:
            parts.append(current)
            current = []
        current.append(pair)
    if current:
        parts.append(current)
    return parts


def _normalize(text: str) -> str:
    replacements = {"“": '"', "”": '"', "’": "'", "‘": "'", "—": "-"}
    for old, new in replacements.items():
        text = text.replace(old, new)
    return " ".join(text.split()).casefold()


def _quote(text: str) -> str:
    """The model tends to wrap its quotes in quotation marks; those are not part of the book."""

    return _normalize(text).strip("\"' ").rstrip(".,;:")


def _verified(review: Review, pairs: list[dict]) -> list[dict]:
    """Issues as dicts, each saying whether its quotes really occur in the texts."""

    by_id = {pair["block_id"]: pair for pair in pairs}
    issues = []
    for issue in review.issues:
        pair = by_id.get(issue.block_id)
        data = issue.model_dump()
        data["quote_verified"] = bool(
            pair
            and _quote(issue.source_quote)
            and _quote(issue.source_quote) in _normalize(pair["source"])
            and _quote(issue.adapted_quote) in _normalize(pair["adapted"])
        )
        issues.append(data)
    return issues


def _record_usage(ai_id, response: dict, spec: dict) -> None:
    usage = response.get("usage") or {}
    inputs = usage.get("input_tokens", 0)
    cached = (usage.get("input_tokens_details") or {}).get("cached_tokens", 0)
    outputs = usage.get("output_tokens", 0)
    prices = spec["pricing_per_million"]
    cost = (
        Decimal(max(0, inputs - cached)) * Decimal(prices["input"])
        + Decimal(cached) * Decimal(prices["cached_input"])
        + Decimal(outputs) * Decimal(prices["output"])
    ) / Decimal(1_000_000)
    cost = plan_priced(response, cost)
    with transaction.atomic():
        ai = AIRun.objects.select_for_update(no_key=True).get(pk=ai_id)
        ai.add_attempt_usage(
            input_tokens=inputs,
            cached_input_tokens=cached,
            output_tokens=outputs,
            reasoning_tokens=(usage.get("output_tokens_details") or {}).get("reasoning_tokens", 0),
            estimated_cost_usd=cost,
            plan_account=response.get("plan_account", ""),
        )
        ai.provider_request_id = response.get("id", "")
        ai.response_payload = {"raw": response} if ai.edition_id else {}
        ai.save(
            update_fields=[
                *AIRun.USAGE_FIELDS,
                "provider_request_id",
                "response_payload",
                "updated_at",
            ]
        )


def _record_failed(ai_id, error: BaseException, spec: dict) -> None:
    from almonium_studio.spending.spend import record_failed_call

    record_failed_call(
        ai_id,
        error,
        provider=spec["provider"],
        model=spec["model"],
        prices=spec["pricing_per_million"],
    )


def _audit_window(
    run, window: dict, spec: dict, configuration, prompt, provider, *, unread=None
) -> AIRun | None:
    """One paid comparison of a block-pair window; a validated answer is reused verbatim.

    ``unread`` are the window's paragraphs the auditors have not all read as they stand; left
    out, the whole window is sent, as a pilot's is. An edition's first audit has read nothing,
    so it sends every paragraph; after a change only the ones that changed go, and a window
    with none of those makes no call and has no reading. The reading is kept under the whole
    window's key either way, so the same text finds it again and pays once.
    """

    cached = (
        AIRun.objects.filter(
            edition_id=run.edition_id,
            input_hash=window["hash"],
            status=AIRun.Status.SUCCEEDED,
            prompt_template=prompt,
            model_configuration=configuration,
        )
        .order_by("created_at", "id")
        .first()
    )
    if cached:
        return cached
    sent = window["data"]
    if unread is not None and len(unread) < len(sent["blocks"]):
        if not unread:
            # every paragraph was read as it stands: one was removed, the chapter was renamed,
            # or what changed is in another window of the chapter
            return None
        sent = {**sent, "blocks": unread, "note": CHANGED_ONLY_NOTE}
    read_before = len(window["data"]["blocks"]) - len(sent["blocks"])
    body = {
        "model": spec["model"],
        "instructions": SYSTEM_PROMPT,
        "input": _json(sent),
        "reasoning": {"effort": spec["reasoning_effort"]},
        "max_output_tokens": spec["max_output_tokens"],
        "store": False,
        "text": {
            "format": {
                "type": "json_schema",
                "name": "fidelity_review",
                "strict": True,
                "schema": OUTPUT_SCHEMA,
            }
        },
    }
    ai = AIRun.objects.create(
        edition_id=run.edition_id,
        pipeline_run=run,
        model_configuration=configuration,
        prompt_template=prompt,
        input_hash=window["hash"],
        idempotency_key=f"fidelity-audit:{uuid.uuid4()}",
        status=AIRun.Status.SUBMITTED,
        started_at=timezone.now(),
        request_payload={
            "body": body,
            "window": sent,
            # paragraphs of the window left out because the auditors had read them as they stand
            **({"read_before": read_before} if read_before else {}),
        },
    )
    try:
        response = (
            provider
            or gateway.provider(Seat(spec["provider"], spec["model"]), job="adaptation_fidelity")
        ).respond(body)
        _record_usage(ai.id, response, spec)
        if response.get("status") != "completed":
            raise ValueError("Provider did not complete the audit; partial output is not accepted.")
        review = Review.model_validate_json(response_output_text(response))
        issues = _verified(review, sent["blocks"])
        # A correction is text an editor may write into the book; the audit
        # itself may explain in any language, so only the corrections are gated.
        validate_rewritten_language(
            [usable_suggestion(issue.suggested_correction) for issue in review.issues],
            sent["language"],
        )
        with transaction.atomic():
            current = AIRun.objects.select_for_update(no_key=True).get(pk=ai.id)
            if current.edition_id is None:
                raise ValueError("Edition was removed during the audit.")
            current.response_payload = {
                **current.response_payload,
                "review": {"issues": issues, "assessment": review.assessment},
            }
            current.status = AIRun.Status.SUCCEEDED
            current.finished_at = timezone.now()
            current.save(update_fields=["response_payload", "status", "finished_at", "updated_at"])
        return current
    except Exception as error:
        _record_failed(ai.id, error, spec)
        AIRun.objects.filter(pk=ai.id).update(
            status=AIRun.Status.FAILED,
            error=recorded_error(error, ValueError),
            finished_at=timezone.now(),
        )
        raise


def _review(results: list[AIRun], spec: dict, pair_count: int) -> dict:
    issues = [issue for r in results for issue in r.response_payload["review"]["issues"]]
    return {
        "prompt_version": spec["prompt_version"],
        "model": spec["model"],
        "blocks": pair_count,
        "issues": issues,
        "counts": {s: sum(i["severity"] == s for i in issues) for s in SEVERITIES},
        "assessment": " ".join(
            r.response_payload["review"]["assessment"].strip() for r in results
        ).strip(),
        "ai_run_ids": [str(r.id) for r in results],
        "cost_usd": str(sum((r.estimated_cost_usd or Decimal("0")) for r in results)),
    }


# ---------------------------------------------------------------------------
# Two auditors: what only one of them calls material is put to the other.

STRICTNESS = ("uncertain", "minor", "material")


def _same_issue(a: dict, b: dict) -> bool:
    """Two auditors' issues about the same words of the same block."""

    if a["block_id"] != b["block_id"]:
        return False
    x, y = _quote(a["adapted_quote"]), _quote(b["adapted_quote"])
    return bool(x and y and (x in y or y in x))


def _second_opinion(run, spec: dict, items: list[dict], pairs: list[dict], language, provider):
    """One recorded call: ``spec``'s auditor says which of another's findings are material."""

    by_id = {pair["block_id"]: pair for pair in pairs}
    block_ids = list(dict.fromkeys(item["block_id"] for item in items))
    payload = {
        "language": language,
        "blocks": {
            block_id: {
                "source": by_id[block_id]["source"],
                "adapted": by_id[block_id]["adapted"],
            }
            for block_id in block_ids
            if block_id in by_id
        },
        "findings": [
            {
                "id": index,
                "block_id": item["block_id"],
                "source_quote": item["source_quote"],
                "adapted_quote": item["adapted_quote"],
                "claim": item["explanation"],
            }
            for index, item in enumerate(items)
        ],
    }
    identity = {**_identity(spec), "step": "second-opinion"}
    configuration, _ = ModelConfiguration.objects.get_or_create(
        name=f"fidelity-second-opinion-{_hash(identity)[:32]}",
        defaults={
            "provider": spec["provider"],
            "model": spec["model"],
            "purpose": PURPOSE,
            "parameters": {"reasoning_effort": "medium"},
        },
    )
    prompt, _ = PromptTemplate.objects.get_or_create(
        name=SECOND_OPINION_PROMPT_NAME,
        version=1,
        defaults={
            "purpose": PURPOSE,
            "system_prompt": SECOND_OPINION_PROMPT,
            "user_template": "{findings_json}",
            "output_schema": SECOND_OPINION_SCHEMA,
            "active": True,
        },
    )
    input_hash = _hash([identity, payload])
    ai = AIRun.objects.filter(
        edition_id=run.edition_id,
        input_hash=input_hash,
        status=AIRun.Status.SUCCEEDED,
        prompt_template=prompt,
        model_configuration=configuration,
    ).first()
    if ai is None:
        body = {
            "model": spec["model"],
            "instructions": SECOND_OPINION_PROMPT,
            "input": _json(payload),
            "reasoning": {"effort": "medium"},
            "store": False,
            "text": {
                "format": {
                    "type": "json_schema",
                    "name": "fidelity_second_opinion",
                    "strict": True,
                    "schema": SECOND_OPINION_SCHEMA,
                }
            },
        }
        ai = AIRun.objects.create(
            edition_id=run.edition_id,
            pipeline_run=run,
            model_configuration=configuration,
            prompt_template=prompt,
            input_hash=input_hash,
            idempotency_key=f"fidelity-second-opinion:{uuid.uuid4()}",
            status=AIRun.Status.SUBMITTED,
            started_at=timezone.now(),
            request_payload={"body": body},
        )
        try:
            response = (
                provider
                or gateway.provider(
                    Seat(spec["provider"], spec["model"]), job="adaptation_fidelity"
                )
            ).respond(body)
            _record_usage(ai.id, response, spec)
            opinion = SecondOpinion.model_validate_json(response_output_text(response))
            ai.refresh_from_db()
            ai.response_payload = {**ai.response_payload, "opinion": opinion.model_dump()}
            ai.status = AIRun.Status.SUCCEEDED
            ai.finished_at = timezone.now()
            ai.save(update_fields=["response_payload", "status", "finished_at", "updated_at"])
        except Exception as error:
            _record_failed(ai.id, error, spec)
            AIRun.objects.filter(pk=ai.id).update(
                status=AIRun.Status.FAILED,
                error=recorded_error(error, ValueError),
                finished_at=timezone.now(),
            )
            raise
    return ai, {v["id"]: v for v in ai.response_payload["opinion"]["verdicts"]}


def _cross_checked(run, reads: list[dict], specs: list[dict], pairs, language, provider) -> dict:
    """One review from two auditors' readings.

    An issue both raised is kept once, at the stricter severity. A material issue only one
    raised is put to the other: confirmed, it stays material and holds the gate; not
    confirmed, it becomes uncertain, kept for the editor with the objection beside it.
    """

    first, second = reads
    merged = [{**issue, "raised_by": [first["model"]]} for issue in first["issues"]]
    for issue in second["issues"]:
        match = next(
            (m for m in merged if len(m["raised_by"]) == 1 and _same_issue(m, issue)), None
        )
        if match is None:
            merged.append({**issue, "raised_by": [second["model"]]})
            continue
        match["raised_by"].append(second["model"])
        match["severity"] = max(match["severity"], issue["severity"], key=STRICTNESS.index)
    opinions = []
    for asked, raiser in ((specs[1], first["model"]), (specs[0], second["model"])):
        items = [
            issue
            for issue in merged
            if issue["severity"] == "material" and issue["raised_by"] == [raiser]
        ]
        if not items:
            continue
        ai, verdicts = _second_opinion(run, asked, items, pairs, language, provider)
        opinions.append(ai)
        for index, issue in enumerate(items):
            verdict = verdicts.get(index)
            confirmed = bool(verdict and verdict["material"])
            issue["second_opinion"] = {
                "by": asked["model"],
                "material": confirmed,
                "reason": verdict["reason"] if verdict else "no verdict returned",
            }
            if not confirmed:
                issue["severity"] = "uncertain"
    return {
        "prompt_version": first["prompt_version"],
        "model": " + ".join(read["model"] for read in reads),
        "blocks": first["blocks"],
        "issues": merged,
        "counts": {s: sum(i["severity"] == s for i in merged) for s in SEVERITIES},
        "assessment": " ".join(
            f"{read['model']}: {read['assessment']}" for read in reads if read["assessment"]
        ),
        "ai_run_ids": [
            *(run_id for read in reads for run_id in read["ai_run_ids"]),
            *(str(ai.id) for ai in opinions),
        ],
        "cost_usd": str(
            sum((Decimal(read["cost_usd"]) for read in reads), Decimal("0"))
            + sum(((ai.estimated_cost_usd or Decimal("0")) for ai in opinions), Decimal("0"))
        ),
    }


# ---------------------------------------------------------------------------
# Pilot audit: a chapter sample beside the snapshot it was generated from.


def audit_pilot(pilot_id, *, provider=None) -> dict:
    pilot = PipelineRun.objects.select_related("edition__work").get(pk=pilot_id)
    if pilot.processor_version not in PILOT_VERSIONS or pilot.status != "succeeded":
        raise ValueError("A completed chapter pilot is required.")
    if pilot.summary.get("source_edition_id") != str(pilot.edition_id):
        raise ValueError("Audit standalone pilots, not full-book generation chunks.")
    generation = AIRun.objects.get(pk=pilot.summary["ai_run_id"], edition=pilot.edition)
    source = generation.request_payload["source"]
    chapter = pilot.edition.chapters.get(pk=source["chapter_id"])
    if (
        digest(
            source_snapshot(
                chapter, pilot.summary.get("block_ids"), target_level=source["target_level"]
            )
        )
        != pilot.summary["source_hash"]
    ):
        raise ValueError("Pilot source changed; generate a current pilot first.")
    adapted = {b["block_id"]: b for b in generation.response_payload["adaptation"]["blocks"]}
    pairs = [
        {"block_id": b["block_id"], "source": b["text"], "adapted": adapted[b["block_id"]]["text"]}
        for b in source["blocks"]
        if adapted[b["block_id"]]["text"].strip()
    ]
    if not pairs:
        raise ValueError("No pilot text to audit.")
    specs = auditor_specs()
    if len(specs) > 2:
        raise ValueError("A pilot is audited by one auditor or by two that check each other.")
    spec = specs[0]

    def key(auditors: list[dict]) -> str:
        # One auditor keeps the identity past audits were saved under.
        return _hash(
            [
                _identity(auditors[0]) if len(auditors) == 1 else [_identity(a) for a in auditors],
                str(generation.id),
                pairs,
            ]
        )

    # the pilot was audited already, by today's auditors or their earlier versions
    for earlier in pilot.edition.pipeline_runs.filter(
        processor_version=AUDIT_VERSION,
        status=PipelineRun.Status.SUCCEEDED,
        summary__kind="pilot",
        summary__pilot_id=str(pilot.id),
    ):
        own = _asked_alike(earlier, specs)
        if own is not None and earlier.input_hash == key(own):
            return earlier.summary["review"]
    identity = key(specs)
    run, _ = PipelineRun.objects.get_or_create(
        idempotency_key=f"{pilot.id}:fidelity-audit:{identity}",
        defaults={
            "edition": pilot.edition,
            "stage": PipelineRun.Stage.ADAPT,
            "processor_version": AUDIT_VERSION,
            "input_hash": identity,
            "summary": {
                "kind": "pilot",
                "pilot_id": str(pilot.id),
                "spec": spec,
                **({"specs": specs} if len(specs) > 1 else {}),
            },
        },
    )
    if run.status == PipelineRun.Status.SUCCEEDED:
        return run.summary["review"]
    # one its worker left silent is free again (``run_pilot``)
    take_back(run.id)
    if not PipelineRun.objects.filter(
        pk=run.id, status__in=[PipelineRun.Status.QUEUED, PipelineRun.Status.FAILED]
    ).update(
        status=PipelineRun.Status.RUNNING,
        started_at=timezone.now(),
        updated_at=timezone.now(),
        error="",
    ):
        raise StillRunning("The audit of a chapter")
    run.refresh_from_db()
    alive = ExitStack()
    alive.enter_context(heartbeat(run.id))
    try:
        reads = []
        for auditor in specs:
            configuration, prompt = _configuration(auditor)
            results = [
                _audit_window(
                    run,
                    {
                        "hash": _hash([_identity(auditor), str(generation.id), part]),
                        "data": {"language": pilot.edition.language, "blocks": part},
                    },
                    auditor,
                    configuration,
                    prompt,
                    provider,
                )
                for part in _windows(pairs, auditor)
            ]
            reads.append(_review(results, auditor, len(pairs)))
        review = (
            reads[0]
            if len(reads) == 1
            else _cross_checked(run, reads, specs, pairs, pilot.edition.language, provider)
        )
        run.summary = {**run.summary, "review": review}
        run.status = PipelineRun.Status.SUCCEEDED
        run.finished_at = timezone.now()
        run.save(update_fields=["summary", "status", "finished_at", "updated_at"])
        pilot.summary = {**pilot.summary, "fidelity_audit": review}
        pilot.save(update_fields=["summary", "updated_at"])
        return review
    except Exception as error:
        PipelineRun.objects.filter(pk=run.id).update(
            status=PipelineRun.Status.FAILED,
            finished_at=timezone.now(),
            # a refused plan or an unreachable network is named: the production holds the
            # book without a start; other errors may carry book text and are typed only
            error=(
                str(error)[:1000]
                if isinstance(error, (ValueError, AllowanceUsedUp, NetworkDown))
                else type(error).__name__
            ),
        )
        raise
    finally:
        alive.close()


# ---------------------------------------------------------------------------
# Edition audit: every chapter of an adaptation beside its source edition.


def edition_plan(edition: Edition, spec: dict) -> dict:
    """Pair every nonblank adapted block with the source block that shares its id."""

    if edition.edition_type != Edition.EditionType.ADAPTATION or not edition.source_edition_id:
        raise ValueError("Only an adaptation generated from a source edition can be audited.")
    source = edition.source_edition
    if source.language != edition.language:
        raise ValueError("A fidelity audit compares same-language editions.")
    if edition.withdrawal_requested_at:
        raise ValueError("This edition is being withdrawn.")
    originals = dict(source.blocks.values_list("block_id", "text"))
    chapters, windows = [], []
    for chapter in edition.chapters.order_by("sequence").prefetch_related("blocks"):
        pairs = []
        for block in sorted(chapter.blocks.all(), key=lambda b: b.sequence):
            if not block.text.strip():
                continue
            if block.block_id not in originals:
                raise ValueError(
                    f"Block {block.block_id} has no source block with the same id; "
                    "the audit needs block-for-block lineage."
                )
            pairs.append(
                {
                    "block_id": block.block_id,
                    "source": originals[block.block_id],
                    "adapted": block.text,
                }
            )
        if not pairs:
            continue
        chapter_hash = _hash([str(chapter.id), chapter.sequence, chapter.title, pairs])
        parts = _windows(pairs, spec)
        chapters.append(
            {
                "id": str(chapter.id),
                "sequence": chapter.sequence,
                "title": chapter.title,
                "hash": chapter_hash,
                "pairs": len(pairs),
                "windows": len(parts),
            }
        )
        for index, part in enumerate(parts, 1):
            data = {
                "language": edition.language,
                "chapter_sequence": chapter.sequence,
                "window": index,
                "window_count": len(parts),
                "blocks": part,
            }
            windows.append({"hash": _hash([_identity(spec), chapter_hash, data]), "data": data})
    if not windows:
        raise ValueError("The edition has no text to audit.")
    return {
        "hash": _plan_hash(spec, chapters),
        "chapters": chapters,
        "windows": windows,
    }


def _plan_hash(spec: dict, chapters: list[dict]) -> str:
    """One auditor's reading of the whole text: who is asked how, and every chapter as it is."""

    return _hash([_identity(spec), [c["hash"] for c in chapters]])


def _pair_key(pair: dict) -> str:
    """A paragraph as an auditor reads it: its place, the source and the adapted text."""

    return _hash([pair["block_id"], pair["source"], pair["adapted"]])


def read_by_all(edition: Edition, specs: list[dict]) -> set[str]:
    """The paragraphs every auditor in ``specs`` has read as they stand, by ``_pair_key``.

    A reading counts for the effort and prompt version that made it, whichever version of
    the auditor's model read (``stands_for``): another way of asking, or a new prompt, has
    read nothing yet. What a reading was sent is in its ledger row, so a window carried over
    a correction without a reading (``carry_audit_forward``, a clean-up) still says the text
    it was really read with.
    """

    read: set[str] | None = None
    for spec in specs:
        readers, prompt = _readers(spec)
        seen = {
            _pair_key(pair)
            for blocks in AIRun.objects.filter(
                edition=edition,
                status=AIRun.Status.SUCCEEDED,
                prompt_template=prompt,
                model_configuration__in=readers,
            )
            # a long book's readings are its text several times over: one row at a time
            .values_list("request_payload__window__blocks", flat=True)
            .iterator(chunk_size=20)
            for pair in blocks or []
        }
        read = seen if read is None else read & seen
    return read or set()


def _unread(window: dict, covered: set[str]) -> list[dict]:
    return [pair for pair in window["data"]["blocks"] if _pair_key(pair) not in covered]


def _sent(results: list[AIRun]) -> set[str]:
    """The paragraphs the readings were sent, by block id."""

    return {
        pair["block_id"]
        for result in results
        for pair in (result.request_payload.get("window") or {}).get("blocks") or []
    }


def _keep_findings(run: PipelineRun, edition: Edition, plan: dict, read: set[str]) -> int:
    """File what was found in paragraphs this audit did not send under this audit.

    A paragraph the auditors had read as it stands is not sent again, so its findings are
    still their word on the text: the open ones stay to be applied or decided, the dismissed
    ones stay dismissed. Without this the audit would supersede them as it does the findings
    of a paragraph that was read again, and nothing would raise them a second time. A
    paragraph that changed is always sent, so its older findings are never kept.
    """

    unsent = {
        pair["block_id"] for window in plan["windows"] for pair in window["data"]["blocks"]
    } - read
    if not unsent:
        return 0
    findings = [
        finding
        for finding in edition.text_quality_findings.filter(
            code__startswith=FINDING_PREFIX,
            status__in=[TextQualityFinding.Status.OPEN, TextQualityFinding.Status.DISMISSED],
        )
        .order_by("-created_at")
        .values("id", "fingerprint", "stable_block_id", "input_hash")
        if finding["stable_block_id"] in unsent
    ]
    # one finding a fingerprint under one audit: the newest stands for its older copies
    filed = {f["fingerprint"] for f in findings if f["input_hash"] == run.input_hash}
    keep = []
    for finding in findings:
        if finding["input_hash"] != run.input_hash and finding["fingerprint"] not in filed:
            filed.add(finding["fingerprint"])
            keep.append(finding["id"])
    return TextQualityFinding.objects.filter(id__in=keep).update(
        input_hash=run.input_hash, updated_at=timezone.now()
    )


def _edition_audit_hash(edition: Edition, specs: list[dict]) -> str:
    """What an edition audit is of. One auditor keeps the hash past audits were saved under."""

    return _audit_hash(specs, edition_plan(edition, specs[0])["chapters"])


def _audit_hash(specs: list[dict], chapters: list[dict]) -> str:
    """``_edition_audit_hash`` from chapters already paired: they are the same for any auditor."""

    hashes = [_plan_hash(spec, chapters) for spec in specs]
    return hashes[0] if len(hashes) == 1 else _hash(hashes)


def standing_audit(edition: Edition, specs: list[dict], plan: dict) -> PipelineRun | None:
    """The finished audit of the text as it stands, by today's auditors or earlier versions.

    An audit is of a text under the auditors that read it, so it is found by its own
    auditors' key for the text as it is now, and it stands when they were asked as today's
    are (``stands_for``).
    """

    finished = edition.pipeline_runs.filter(
        processor_version=AUDIT_VERSION,
        summary__kind="edition",
        status=PipelineRun.Status.SUCCEEDED,
    )
    for run in finished:
        own = _asked_alike(run, specs)
        if own is not None and run.input_hash == _audit_hash(own, plan["chapters"]):
            return run
    return None


def queue_edition_audit(edition_id, *, tier: str | None = None, record: bool = True) -> PipelineRun:
    """Queue the audit of an edition's current text.

    A run with ``record=False`` is a comparison: it reads the same text under
    another tier and keeps its review in the ledger, but writes no findings
    and never counts as the edition's audit.
    """

    from almonium_studio.levels.tasks import audit_edition_fidelity

    edition = Edition.objects.select_related("source_edition", "work").get(pk=edition_id)
    # A named tier is one API model, as a comparison asks for; otherwise the configured
    # auditors, which are that same model alone unless two seats are set.
    specs = [audit_spec(tier)] if tier else auditor_specs()
    if len(specs) > 2:
        raise ValueError("An edition is audited by one auditor or by two that check each other.")
    if any(s["provider"] == "openai" for s in specs) and not settings.OPENAI_API_KEY:
        raise ValueError("Configure an OpenAI key to audit fidelity.")
    spec = specs[0]
    plan = edition_plan(edition, spec)
    if record and not tier and (standing := standing_audit(edition, specs, plan)):
        return standing
    plan_hash = _audit_hash(specs, plan["chapters"])
    with transaction.atomic():
        run, _ = PipelineRun.objects.get_or_create(
            idempotency_key=f"{edition.id}:fidelity-audit:{plan_hash}",
            defaults={
                "edition": edition,
                "stage": PipelineRun.Stage.ADAPT,
                "processor_version": AUDIT_VERSION,
                "input_hash": plan_hash,
                "summary": {
                    "kind": "edition" if record else "comparison",
                    "spec": spec,
                    **({"specs": specs} if len(specs) > 1 else {}),
                    "chapters": len(plan["chapters"]),
                    "chapter_hashes": {c["id"]: c["hash"] for c in plan["chapters"]},
                    "windows": len(plan["windows"]),
                    "completed_windows": 0,
                },
            },
        )
        run = PipelineRun.objects.select_for_update(no_key=True).get(pk=run.id)
        if run.status == PipelineRun.Status.SUCCEEDED:
            return run
        if run.status == PipelineRun.Status.RUNNING and (
            run.updated_at > timezone.now() - LEASE_DURATION
        ):
            return run
        run.status = PipelineRun.Status.QUEUED
        run.error = ""
        run.finished_at = None
        run.save(update_fields=["status", "error", "finished_at", "updated_at"])
        transaction.on_commit(lambda: audit_edition_fidelity.delay(str(run.id)))
    return run


def run_edition_audit(run_id, *, provider=None) -> None:
    if not PipelineRun.objects.filter(pk=run_id, status=PipelineRun.Status.QUEUED).update(
        status=PipelineRun.Status.RUNNING, started_at=timezone.now(), progress=1
    ):
        return
    run = PipelineRun.objects.select_related("edition__source_edition", "edition__work").get(
        pk=run_id
    )
    edition = run.edition
    spec = run.summary["spec"]
    try:
        if run.summary.get("specs"):
            _run_cross_checked_audit(run, edition, run.summary["specs"], provider)
            from almonium_studio.levels.adaptation_floor import refresh_adaptation_floor

            refresh_adaptation_floor(edition.work)
            return
        plan = edition_plan(edition, spec)
        if plan["hash"] != run.input_hash:
            raise ValueError("The text changed after this audit was queued; queue it again.")
        configuration, prompt = _configuration(spec)
        # what the auditor has read as it stands, before this audit reads anything; a
        # comparison writes no findings, so its review has to hold the whole text
        records = run.summary.get("kind") == "edition"
        covered = read_by_all(edition, [spec]) if records else set()
        results = []
        for done, window in enumerate(plan["windows"], 1):
            leave_if_asked()
            result = _audit_window(
                run,
                window,
                spec,
                configuration,
                prompt,
                provider,
                unread=_unread(window, covered),
            )
            if result is not None:
                results.append(result)
            run.summary = {
                **run.summary,
                "completed_windows": done,
                "results": [str(r.id) for r in results],
            }
            run.progress = int(95 * done / len(plan["windows"]))
            run.save(update_fields=["summary", "progress", "updated_at"])
        if edition_plan(edition, spec)["hash"] != run.input_hash:
            raise ValueError("The text changed during the audit; queue it again.")
        review = _review(results, spec, sum(c["pairs"] for c in plan["chapters"]))
        with transaction.atomic():
            if records:
                _file_findings(run, edition, plan, review, _sent(results))
            run.summary = {**run.summary, "review": review}
            run.status = PipelineRun.Status.SUCCEEDED
            run.progress = 100
            run.finished_at = timezone.now()
            run.save(update_fields=["summary", "status", "progress", "finished_at", "updated_at"])
    except Exception as error:
        PipelineRun.objects.filter(pk=run_id).update(
            status=PipelineRun.Status.FAILED,
            finished_at=timezone.now(),
            # a refused plan or an unreachable network is named: the production holds the
            # book without a start; other errors may carry book text and are typed only
            error=(
                str(error)[:1000]
                if isinstance(error, (ValueError, AllowanceUsedUp, NetworkDown))
                else type(error).__name__
            ),
        )
        raise
    from almonium_studio.levels.adaptation_floor import refresh_adaptation_floor

    refresh_adaptation_floor(edition.work)


def _run_cross_checked_audit(run, edition, specs: list[dict], provider) -> None:
    """An edition read by two auditors, chapter by chapter, each chapter cross-checked.

    Chapters are independent until the findings are recorded, and two readings of a book one
    window after another take hours, so FIDELITY_AUDIT_WORKERS chapters are read at a time.
    """

    if _edition_audit_hash(edition, specs) != run.input_hash:
        raise ValueError("The text changed after this audit was queued; queue it again.")
    plans = [edition_plan(edition, spec) for spec in specs]
    configured = [_configuration(spec) for spec in specs]
    chapters = plans[0]["chapters"]
    # what both auditors have read as it stands, before this audit reads anything; a
    # comparison writes no findings, so its review has to hold the whole text
    records = run.summary.get("kind") == "edition"
    covered = read_by_all(edition, specs) if records else set()

    def read(sequence: int) -> tuple[dict, set[str]]:
        # a worker told to finish audits the chapters it has begun and leaves the others
        # (jobs/handover.py); what was read is found again by its text
        leave_if_asked()
        reads, pairs, seen = [], [], None
        for auditor, plan, (configuration, prompt) in zip(specs, plans, configured, strict=True):
            windows = [w for w in plan["windows"] if w["data"]["chapter_sequence"] == sequence]
            results = [
                result
                for window in windows
                if (
                    result := _audit_window(
                        run,
                        window,
                        auditor,
                        configuration,
                        prompt,
                        provider,
                        unread=_unread(window, covered),
                    )
                )
                is not None
            ]
            pairs = [pair for window in windows for pair in window["data"]["blocks"]]
            reads.append(_review(results, auditor, len(pairs)))
            # a paragraph was read here when both were sent it: one auditor's reading alone
            # (the other's was cut off, and found the paragraph read when it started again)
            # does not stand in for what the two found in it together
            seen = _sent(results) if seen is None else seen & _sent(results)
        return _cross_checked(run, reads, specs, pairs, edition.language, provider), seen

    def in_thread(sequence: int) -> tuple[dict, set[str]]:
        try:
            return read(sequence)
        finally:
            # each thread opened its own database connection
            connection.close()

    workers = max(1, settings.FIDELITY_AUDIT_WORKERS)
    sequences = [chapter["sequence"] for chapter in chapters]
    reviews, sent = [], set()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for review, blocks in (
            pool.map(in_thread, sequences) if workers > 1 else map(read, sequences)
        ):
            reviews.append(review)
            sent.update(blocks)
            run.summary = {**run.summary, "completed_chapters": len(reviews)}
            run.progress = int(95 * len(reviews) / len(sequences))
            run.save(update_fields=["summary", "progress", "updated_at"])
    if _edition_audit_hash(edition, specs) != run.input_hash:
        raise ValueError("The text changed during the audit; queue it again.")
    issues = [issue for review in reviews for issue in review["issues"]]
    for issue in issues:
        # who raised a finding and what the other auditor said go to the editor's queue with it
        issue["evidence"] = {
            key: issue[key] for key in ("raised_by", "second_opinion") if key in issue
        }
    review = {
        "prompt_version": reviews[0]["prompt_version"],
        "model": reviews[0]["model"],
        "blocks": sum(chapter["pairs"] for chapter in chapters),
        "issues": issues,
        "counts": {s: sum(i["severity"] == s for i in issues) for s in SEVERITIES},
        "assessment": "",
        "ai_run_ids": [run_id for r in reviews for run_id in r["ai_run_ids"]],
        "cost_usd": str(sum((Decimal(r["cost_usd"]) for r in reviews), Decimal("0"))),
    }
    with transaction.atomic():
        if records:
            _file_findings(run, edition, plans[0], review, sent)
        run.summary = {**run.summary, "review": review}
        run.status = PipelineRun.Status.SUCCEEDED
        run.progress = 100
        run.finished_at = timezone.now()
        run.save(update_fields=["summary", "status", "progress", "finished_at", "updated_at"])


def _file_findings(run, edition, plan: dict, review: dict, sent: set[str]) -> None:
    """Keep the findings of the paragraphs that were not sent, then record the new ones."""

    kept = _keep_findings(run, edition, plan, sent)
    _record_findings(run, edition, review)
    # how much of the text this audit read, and what it kept from earlier readings
    review["paragraphs"] = {"read": len(sent), "of": sum(c["pairs"] for c in plan["chapters"])}
    review["kept_findings"] = kept


def _words(text: str) -> list[tuple[int, int]]:
    return [(m.start(), m.end()) for m in re.finditer(r"\S+", text)]


def _same(a: str, b: str) -> bool:
    return _normalize(a).strip(".,;:!?\"'") == _normalize(b).strip(".,;:!?\"'")


INSTRUCTION = re.compile(
    r"^(use|replace|change|consider|keep|rewrite|delete|remove|omit"
    r"|check (whether|if|that)|(move|drop|restore|put|join|split|merge) the)\b",
    re.I,
)
# A word to the editor inside a correction: another wording to choose from ("(or: a pauper)"),
# what to do with it ("(If a gloss is needed, put it in the narration)"), or a paragraph by
# its number, which no book has.
ASIDE = re.compile(
    r"\(\s*(or|ou|oder|o|of|eller|або)\s*:"
    r"|\(\s*(or|and|but)\s+(keep|use|simply|start|put|move|drop|omit)\b"
    r"|\(\s*(if|where|put|keep|move|add|omit|drop|adjust)\b[^)]*"
    r"\b(gloss|needed|wanted|preferred|narration|wording|dialect|quotation marks)\b"
    r"|\bc\d+\.[a-z]+\d+\b",
    re.I,
)


def usable_suggestion(suggestion: str) -> str:
    """The correction as text to write in, or empty when the editor wrote advice instead."""

    suggestion = _bare(suggestion)
    if (
        not suggestion
        or INSTRUCTION.match(suggestion)
        or ASIDE.search(suggestion)
        or suggestion.count('"') >= 2
    ):
        return ""
    return suggestion


def repeats_text(text: str, start: int, end: int, suggestion: str) -> bool:
    """Whether writing the suggestion over the span would leave old wording beside the new.

    The auditor quotes a few words and often writes its correction for the whole sentence, or
    for two sentences joined into one. ``replacement_span`` grows the span where the words on
    either side match; where it cannot, pasting the correction in repeats a sentence or leaves
    a tail: "I gathered around me the tools I needed to give life. I gathered around me the
    tools I needed so that I could put a spark of life…". Sixteen paragraphs of one book came
    out that way when its corrections were applied in bulk. Such a correction is right, but it
    is not safe to write in unseen, so it is shown and not offered for one-click applying.
    """

    def twice(value: str) -> set:
        words = re.findall(r"\w+", value.lower())
        seen, repeated = set(), set()
        for index in range(len(words) - 4):
            run = tuple(words[index : index + 5])
            (repeated if run in seen else seen).add(run)
        return repeated

    result = text[:start] + suggestion + text[end:]
    if twice(result) - twice(text):
        return True
    # a correction that ends its sentence, pasted before the rest of the old one
    return suggestion.rstrip()[-1:] in ".!?" and text[end:].lstrip()[:1].islower()


_WORD = r"[^\W\d_]+(?:['\u2019][^\W\d_]+)*"
_ELLIPSIS = r"(?:\u2026|\.\.\.)"


def _doubled(left: str, right: str) -> bool:
    """Whether ``right`` begins with the words ``left`` ends in: "But" and "But she", "She had"
    and "She had helped".

    One word alone counts only where nothing but a space or a dash stands between, and two only
    within a sentence: words taken up again after a stop are ordinary ("He despised the captain.
    The captain only spoke when spoken to").
    """

    # what stands between the two belongs to neither
    between = re.match(r"[\W\d_]*", right).group()
    left, right = left + between, right[len(between) :]
    before = [m.group().casefold() for m in re.finditer(_WORD, left)][-8:]
    after = [m.group().casefold() for m in re.finditer(_WORD, right)][:8]
    if re.search(r"[.!?\u2026:;][\"\u201c\u201d\u00bb\u2019')\s]*$", left):
        least = 3
    else:
        least = 1 if re.search(rf"{_WORD}[\s\u2014\u2013-]+$", left) else 2
    return any(before[-n:] == after[:n] for n in range(least, min(len(before), len(after)) + 1))


def misfits(text: str, start: int, end: int, suggestion: str) -> bool:
    """Whether the correction, right in itself, would read as broken in the place it goes to.

    An auditor quotes some words and writes its correction for more or for fewer than those.
    Of the 12,808 corrections written in before 23 December 2026, some forty left a mark a
    reader could see: "But But she began to fear", "She had She had helped", "furiously, and
    Immediately he ducked", "heavily\u2026, and yesterday". No model reads the seam before the text
    is changed, so such a correction is never written in as it stands: the adapter is given its
    paragraph where both auditors stand behind it, and an editor sees it otherwise.
    """

    before, quoted, after = text[:start], text[start:end], text[end:]
    if repeats_text(text, start, end, suggestion):
        return True
    # words the text had twice before the correction are the author's: "die, die"
    if _doubled(before, suggestion) and not _doubled(before, quoted):
        return True
    if _doubled(suggestion, after) and not _doubled(quoted, after):
        return True
    # words left out of the correction, not a pause of the author's
    for edge in (rf"^{_ELLIPSIS}", rf"{_ELLIPSIS}$"):
        if re.search(edge, suggestion) and not re.search(edge, quoted):
            return True
    # a sentence of its own in the middle of another: its first word is an ordinary one, which
    # the text also writes small, so it is neither a name nor a German noun
    first = re.match(_WORD, suggestion)
    if first and quoted[:1].islower() and first.group()[0].isupper():
        small = first.group()[0].lower() + first.group()[1:]
        within = re.search(rf"(?:{_WORD}|,)\s+$", before)
        return bool(within and re.search(rf"\b{re.escape(small)}\b", f"{text} {suggestion}"))
    return False


def replacement_span(text: str, start: int, end: int, suggestion: str) -> tuple[int, int, str]:
    """The stretch of ``text`` the suggestion really rewrites, and the words to write in.

    The editor prompt quotes a few words but often writes its correction for
    the whole clause around them. Pasting the correction over the quote alone
    duplicates the words on either side ("blow us quickly blow us quickly").
    So the span grows outward while the suggestion's leading words match the
    words just before it and its trailing words match the words just after,
    or to the sentence's edge when the correction rewrites it from its first
    or through its last words, however few of the first the quote left out
    ("But"). Punctuation and quotation marks at the span's edges belong to
    the sentence: they stay, and the correction's own closing mark is dropped
    when the text already supplies one.
    """

    words = _words(text)
    suggested = suggestion.split()
    before = [w for w in words if w[1] <= start]
    after = [w for w in words if w[0] >= end]
    inner = len([w for w in words if w[0] >= start and w[1] <= end])
    lead = 0
    for n in range(1, min(len(before), len(suggested) - inner) + 1):
        window = " ".join(text[a:b] for a, b in before[-n:])
        if _same(" ".join(suggested[:n]), window):
            lead = n
    if lead:
        start = before[-lead][0]
    s_start, s_end = _sentence_bounds(text, start, end)
    opening = [w for w in words if s_start <= w[0] < start][:3]
    if (
        not lead
        and opening
        and _same(" ".join(suggested[: len(opening)]), " ".join(text[a:b] for a, b in opening))
        # "No, no, not that": the words quoted begin as the sentence does
        and (len(opening) == 3 or not _same(suggested[0], text[start:end].split()[0]))
    ):
        start = s_start
    trail = 0
    for n in range(1, min(len(after), len(suggested) - inner - lead) + 1):
        window = " ".join(text[a:b] for a, b in after[:n])
        if _same(" ".join(suggested[-n:]), window):
            trail = n
    if trail:
        end = after[trail - 1][1]
    closing = [w for w in words if end < w[1] <= s_end][-3:]
    if (
        not trail
        and len(closing) == 3
        and _same(" ".join(suggested[-3:]), " ".join(text[a:b] for a, b in closing))
    ):
        end = s_end
    # Edges: the text keeps its opening quote, its closing mark and its closing quote.
    leading = re.match(r"[\"\u201c\u2018'(]+", text[start:end])
    if leading and not re.match(r"[\"\u201c\u2018'(]", suggestion):
        start += len(leading.group())
    trailing = re.search(r"[.!?,;:]*[\"\u201d\u2019')]*$", text[start:end])
    if trailing and trailing.group():
        end -= len(trailing.group())
    if re.search(r"[.!?,;:]$", suggestion) and (
        (trailing and trailing.group())
        or re.match(r"[.!?,;:\"\u201d\u2019')]", text[end : end + 1])
    ):
        suggestion = suggestion.rstrip(".!?,;:")
    return start, end, suggestion


def _record_findings(run: PipelineRun, edition: Edition, review: dict) -> None:
    """Every issue becomes a finding to apply or dismiss; older runs' open ones are superseded."""

    from almonium_studio.difficulty.chapter_analysis import _locate

    edition.text_quality_findings.filter(
        status=TextQualityFinding.Status.OPEN, code__startswith=FINDING_PREFIX
    ).exclude(input_hash=run.input_hash).update(
        status=TextQualityFinding.Status.SUPERSEDED, updated_at=timezone.now()
    )
    blocks = {b.block_id: b for b in edition.blocks.all()}
    for issue in review["issues"]:
        block = blocks.get(issue["block_id"])
        if block is None:
            continue
        located = (
            _locate(block.text, _bare(issue["adapted_quote"])) if issue["quote_verified"] else None
        )
        advice = _bare(issue["suggested_correction"])
        suggested = usable_suggestion(advice)
        if located and suggested:
            *located, suggested = replacement_span(block.text, located[0], located[1], suggested)
        start, end = located if located else (None, None)
        ready = bool(located and suggested) and not misfits(block.text, start, end, suggested)
        fingerprint = _hash(
            [issue["block_id"], issue["source_quote"], issue["adapted_quote"], issue["explanation"]]
        )
        # A re-read of unchanged text, or a window carried over its own applied
        # suggestion, repeats the same issue: what the editor already applied is
        # done, and what they dismissed stays dismissed rather than reopening.
        settled_before = (
            edition.text_quality_findings.filter(
                fingerprint=fingerprint,
                status__in=[
                    TextQualityFinding.Status.DISMISSED,
                    TextQualityFinding.Status.APPLIED,
                ],
            )
            .order_by("-reviewed_at")
            .first()
        )
        if settled_before and settled_before.status == TextQualityFinding.Status.APPLIED:
            continue
        dismissed_before = settled_before
        TextQualityFinding.objects.update_or_create(
            edition=edition,
            input_hash=run.input_hash,
            fingerprint=fingerprint,
            defaults={
                "pipeline_run": run,
                "block": block,
                "stable_block_id": block.block_id,
                "code": FINDING_CODES[issue["severity"]],
                "status": (
                    TextQualityFinding.Status.DISMISSED
                    if dismissed_before
                    else TextQualityFinding.Status.OPEN
                ),
                "reviewed_by": dismissed_before.reviewed_by if dismissed_before else None,
                "reviewed_at": dismissed_before.reviewed_at if dismissed_before else None,
                "start_offset": start,
                "end_offset": end,
                "original_text": block.text[start:end]
                if located
                else _bare(issue["adapted_quote"]),
                "suggested_text": suggested if ready else "",
                # A translation review ranks by how many reviewers raised the issue.
                "confidence": issue.get("confidence", CONFIDENCE[issue["severity"]]),
                "message": issue["explanation"],
                "evidence": {
                    "severity": issue["severity"],
                    "source_quote": _bare(issue["source_quote"]),
                    "adapted_quote": _bare(issue["adapted_quote"]),
                    "suggested_correction": suggested,
                    # what cannot be written in still tells the adapter what to do
                    **({"advice": advice} if advice and not suggested else {}),
                    "quote_verified": issue["quote_verified"],
                    "audit_run_id": str(run.id),
                    **(issue.get("evidence") or {}),
                },
            },
        )


def _bare(text: str) -> str:
    """A quote or correction without the quotation marks the model wraps it in."""

    text = " ".join(text.split())
    for old, new in {"\u201c": '"', "\u201d": '"', "\u2019": "'", "\u2018": "'"}.items():
        text = text.replace(old, new)
    return text.strip("\"' ")


def excerpt(text: str, quote: str, *, whole: bool = False) -> tuple[str, str, str]:
    """The sentence around ``quote`` in ``text`` as (before, span, after), or the whole text.

    When the quote cannot be placed the text comes back unmarked in ``before``.
    """

    from almonium_studio.difficulty.chapter_analysis import _locate

    located = _locate(text, _bare(quote)) if quote else None
    if located is None:
        # A quote with ellipses names several spans; the longest piece places it well enough.
        pieces = sorted(
            (piece.strip(" ,;") for piece in re.split(r"\.\.\.|\u2026", _bare(quote or ""))),
            key=len,
            reverse=True,
        )
        for piece in pieces:
            if len(piece) >= 8 and (located := _locate(text, piece)) is not None:
                break
    if located is None:
        return (text if whole or len(text) <= 320 else text[:300].rsplit(" ", 1)[0] + " …"), "", ""
    start, end = located
    if whole:
        return text[:start], text[start:end], text[end:]
    left = max((text.rfind(stop, 0, start) for stop in (". ", "! ", "? ", ".\n")), default=-1)
    left = 0 if left < 0 else left + 2
    rights = [i for i in (text.find(stop, end) for stop in (". ", "! ", "? ")) if i >= 0]
    right = min(rights) + 1 if rights else len(text)
    return text[left:start], text[start:end], text[end:right]


def _fragments(quote: str) -> list[str]:
    """The pieces of a quote the model wrote with ellipses, longest first."""

    pieces = (piece.strip(" ,;") for piece in re.split(r"\.\.\.|\u2026", _bare(quote or "")))
    return sorted((p for p in pieces if len(p) >= 8), key=len, reverse=True)


def _sentence_bounds(text: str, start: int, end: int) -> tuple[int, int]:
    left = max((text.rfind(stop, 0, start) for stop in (". ", "! ", "? ", ".\n")), default=-1)
    left = 0 if left < 0 else left + 2
    rights = [i for i in (text.find(stop, end) for stop in (". ", "! ", "? ")) if i >= 0]
    return left, (min(rights) + 1 if rights else len(text))


def side_excerpt(text: str, quote: str, counterpart: str = "") -> list[dict]:
    """One side of a finding: the sentences that hold any quoted words, the finding's own marked.

    The counterpart quote is searched too, unmarked, so that when an adaptation
    split one source sentence into two, both halves show and the two sides
    line up. Text that holds no quoted words shows its first three hundred
    characters, so a reviewer still sees where they are.
    """

    from almonium_studio.difficulty.chapter_analysis import _locate

    marked, plain = [], []
    for fragments, keep in ((_fragments(quote), marked), (_fragments(counterpart), plain)):
        for fragment in fragments:
            located = _locate(text, fragment)
            if located and not any(a <= located[0] < b for a, b in [*marked, *plain]):
                keep.append(located)
    spans = sorted([*marked, *plain])
    if not spans:
        short = text if len(text) <= 320 else text[:300].rsplit(" ", 1)[0] + " …"
        return [{"text": short, "marked": False}] if short else []
    bounds = [_sentence_bounds(text, a, b) for a, b in spans]
    left, right = min(b[0] for b in bounds), max(b[1] for b in bounds)
    segments, cursor = [], left
    for a, b in sorted(marked):
        if a < cursor:
            continue
        segments.append({"text": text[cursor:a], "marked": False})
        segments.append({"text": text[a:b], "marked": True})
        cursor = b
    segments.append({"text": text[cursor:right], "marked": False})
    return [s for s in segments if s["text"]]


def _word_changes(current: str, revised: str) -> list[dict]:
    """Word-level segments from current to revised; equal runs of two words or fewer
    caught between two changes are folded into them, so a rewritten clause reads as
    one replacement instead of a scatter of single words."""

    import difflib

    a = re.findall(r"\s+|\S+", current)
    b = re.findall(r"\s+|\S+", revised)
    chunks: list[list] = []  # ["equal", text] or ["change", deleted, inserted]
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal":
            chunks.append(["equal", "".join(a[i1:i2])])
        else:
            chunks.append(["change", "".join(a[i1:i2]), "".join(b[j1:j2])])
    merged = True
    while merged:
        merged = False
        for i in range(1, len(chunks) - 1):
            middle = chunks[i]
            if (
                middle[0] == "equal"
                and len(re.findall(r"\S+", middle[1])) <= 2
                and chunks[i - 1][0] == "change"
                and chunks[i + 1][0] == "change"
            ):
                left, right = chunks[i - 1], chunks[i + 1]
                chunks[i - 1 : i + 2] = [
                    ["change", left[1] + middle[1] + right[1], left[2] + middle[1] + right[2]]
                ]
                merged = True
                break
    segments = []
    for chunk in chunks:
        if chunk[0] == "equal":
            segments.append({"op": "equal", "text": chunk[1]})
        else:
            if chunk[1]:
                segments.append({"op": "delete", "text": chunk[1]})
            if chunk[2]:
                segments.append({"op": "insert", "text": chunk[2]})
    return [seg for seg in segments if seg["text"]]


def change_preview(text: str, quote: str, suggestion: str) -> tuple[list[dict], bool]:
    """The adapted sentence as it would read with the suggestion in, word by word.

    Uses the span the apply will use. Returns the segments and whether the
    suggestion could be placed; when it could not, the sentence the quote
    pointed at is diffed against the suggestion so the reviewer still sees
    what the editor meant to change.
    """

    before, span, after = excerpt(text, quote)
    suggestion = _bare(suggestion)
    if span:
        start = text.index(before + span + after) + len(before)
        s, e, words = replacement_span(text, start, start + len(span), suggestion)
        left, right = _sentence_bounds(text, s, e)
        current = text[left:right]
        revised = text[left:s] + words + text[e:right]
    else:
        current, revised = before, suggestion
    return _word_changes(current, revised), bool(span)


def backed(evidence: dict) -> bool:
    """Whether more than one model stands behind a finding.

    An adaptation's audit: both auditors raised it, or the other confirmed it when asked.
    A translation's review: both reviewers raised it or the second confirmed it; where an
    earlier review had an adjudicator rule, the ruling was to change the text.
    """

    ruling = (evidence.get("adjudication") or {}).get("verdict")
    if ruling:
        return ruling in ("apply_proposed", "new_fix")
    if evidence.get("agreement"):
        return evidence["agreement"] in ("both", "confirmed")
    return len(evidence.get("raised_by") or []) > 1 or bool(
        (evidence.get("second_opinion") or {}).get("material")
    )


def open_findings(edition: Edition):
    return (
        edition.text_quality_findings.filter(
            status=TextQualityFinding.Status.OPEN, code__startswith=FINDING_PREFIX
        )
        .select_related("block__chapter")
        .order_by("-confidence", "block__chapter__sequence", "block__sequence", "start_offset")
    )


def carry_audit_forward(
    edition: Edition, findings, *, run: PipelineRun | None = None
) -> PipelineRun | None:
    """Keep the audit current after its own suggestions were written in verbatim.

    The auditor proposed the wording, so its verdict covers the text that now
    stands; re-reading twenty chapters to confirm the auditor's own words is
    money for nothing. The run is re-keyed to the new text and records which
    blocks it was carried over, so the trail from run to text stays honest.
    A hand edit or a changed replacement never carries: that text is unread.
    """

    findings = list(findings)
    if not findings:
        return None
    run = run or (
        edition.pipeline_runs.filter(
            processor_version=AUDIT_VERSION,
            summary__kind="edition",
            status=PipelineRun.Status.SUCCEEDED,
            input_hash=findings[0].input_hash,
        )
        .order_by("-created_at")
        .first()
    )
    if run is None:
        return None
    spec = run.summary["spec"]
    plan = edition_plan(edition, spec)
    old_hash = run.input_hash
    # The windows the run read follow it: a window whose chapter changed only by
    # the auditor's own words keeps its result under the new window hash, so a
    # later re-read pays for hand-edited chapters alone.
    known = set(
        AIRun.objects.filter(
            edition=edition,
            status=AIRun.Status.SUCCEEDED,
            input_hash__in=[w["hash"] for w in plan["windows"]],
        ).values_list("input_hash", flat=True)
    )
    read = {}
    for result in AIRun.objects.filter(
        id__in=run.summary.get("results", []), status=AIRun.Status.SUCCEEDED
    ):
        data = result.request_payload["window"]
        read[(data["chapter_sequence"], data["window"])] = result
    for window in plan["windows"]:
        if window["hash"] in known:
            continue
        data = window["data"]
        result = read.get((data["chapter_sequence"], data["window"]))
        if result is not None and result.input_hash not in known:
            AIRun.objects.filter(id=result.id).update(
                input_hash=window["hash"], updated_at=timezone.now()
            )
            known.add(window["hash"])
    carried = list(run.summary.get("carried") or [])
    carried.extend(
        {
            "block_id": f.stable_block_id,
            "finding_id": str(f.id),
            "at": timezone.now().isoformat(),
        }
        for f in findings
    )
    # an audit by two auditors is keyed by both their readings of the text
    new_hash = _edition_audit_hash(edition, run.summary.get("specs") or [spec])
    run.input_hash = new_hash
    run.idempotency_key = f"{edition.id}:fidelity-audit:{new_hash}"
    run.summary = {
        **run.summary,
        "chapter_hashes": {c["id"]: c["hash"] for c in plan["chapters"]},
        "carried": carried,
    }
    run.save(update_fields=["input_hash", "idempotency_key", "summary", "updated_at"])
    edition.text_quality_findings.filter(
        code__startswith=FINDING_PREFIX, input_hash=old_hash
    ).update(input_hash=new_hash)
    return run


def relocate_fidelity_findings(edition: Edition, block_ids) -> None:
    """After a block changed, place its other open findings again instead of dropping them.

    A finding whose span is still in the text keeps working; one whose span is
    gone stays open without offsets, which the page shows as a hand edit.
    """

    from almonium_studio.difficulty.chapter_analysis import _locate

    for finding in edition.text_quality_findings.filter(
        status=TextQualityFinding.Status.OPEN,
        code__startswith=FINDING_PREFIX,
        block_id__in=list(block_ids),
    ).select_related("block"):
        text = finding.block.text
        evidence = finding.evidence or {}
        quote = evidence.get("adapted_quote") or finding.original_text
        located = _locate(text, quote) if quote else None
        suggested = usable_suggestion(evidence.get("suggested_correction") or "")
        if located and suggested:
            *located, suggested = replacement_span(text, *located, suggested)
        if located:
            finding.start_offset, finding.end_offset = located
            finding.original_text = text[located[0] : located[1]]
            finding.suggested_text = (
                "" if suggested and misfits(text, *located, suggested) else suggested
            )
        else:
            finding.start_offset = finding.end_offset = None
            finding.suggested_text = ""
        finding.save(
            update_fields=[
                "start_offset",
                "end_offset",
                "original_text",
                "suggested_text",
                "updated_at",
            ]
        )


def audit_context(edition: Edition) -> dict:
    """The audit as it stands for the text as it is now."""

    context = {
        "fidelity_audit_run": None,
        "fidelity_audit_state": "none",
        "fidelity_audit_enabled": bool(settings.OPENAI_API_KEY),
        "fidelity_open_findings": 0,
        "fidelity_findings": [],
        "fidelity_optional": [],
        "fidelity_open_total": 0,
        "fidelity_applicable": 0,
        "fidelity_counts": dict.fromkeys(SEVERITIES, 0),
        # The panel belongs to every adaptation, and to a translation once it was reviewed.
        "fidelity_panel": edition.edition_type == Edition.EditionType.ADAPTATION,
        "fidelity_translation": False,
    }
    if edition.edition_type == Edition.EditionType.MACHINE_TRANSLATION:
        return _translation_review_context(edition, context)
    if edition.edition_type != Edition.EditionType.ADAPTATION:
        return context
    audits = edition.pipeline_runs.filter(processor_version=AUDIT_VERSION, summary__kind="edition")
    latest = audits.first()
    if latest is None:
        return context
    try:
        specs = auditor_specs()
        plan = edition_plan(edition, specs[0])
        current_hash = _audit_hash(specs, plan["chapters"])
    except ValueError:
        context.update(fidelity_audit_run=latest, fidelity_audit_state="stale")
        return context
    # a finished audit of this text stands, whichever version of the auditors made it; failing
    # that, the one today's auditors were asked for and have not finished
    current = standing_audit(edition, specs, plan) or audits.filter(input_hash=current_hash).first()
    run = current or latest
    context["fidelity_audit_run"] = run
    if current is None:
        context["fidelity_audit_state"] = "stale"
        known = run.summary.get("chapter_hashes") or {}
        changed = [c for c in plan["chapters"] if known.get(c["id"]) != c["hash"]]
        context["fidelity_stale_chapters"] = len(changed)
        review = run.summary.get("review") or {}
        per_window = (
            Decimal(review["cost_usd"]) / max(1, run.summary.get("windows") or 1)
            if review.get("cost_usd")
            else Decimal("0")
        )
        context["fidelity_stale_cost"] = str(
            (per_window * sum(c["windows"] for c in changed)).quantize(Decimal("0.01"))
        )
    elif run.status == PipelineRun.Status.SUCCEEDED:
        context["fidelity_audit_state"] = "current"
    elif run.status in (PipelineRun.Status.QUEUED, PipelineRun.Status.RUNNING):
        context["fidelity_audit_state"] = run.status
    else:
        context["fidelity_audit_state"] = "failed"
    _findings_context(edition, run, context)
    context["fidelity_carried"] = len(run.summary.get("carried") or [])
    return context


def _translation_review_context(edition: Edition, context: dict) -> dict:
    """A machine translation's review findings, in the same panel and with the same actions.

    The review is started from the review_translation command on the machine that holds the
    Claude Code login, so the panel offers no button to queue it.
    """

    context["fidelity_audit_enabled"] = False
    run = edition.pipeline_runs.filter(
        processor_version=TRANSLATION_REVIEW_VERSION, summary__kind="edition"
    ).first()
    if run is None or not edition.source_edition_id:
        return context
    context["fidelity_panel"] = True
    context["fidelity_translation"] = True
    context["fidelity_audit_run"] = run
    context["fidelity_audit_state"] = (
        "current"
        if run.status == PipelineRun.Status.SUCCEEDED
        else run.status
        if run.status in (PipelineRun.Status.QUEUED, PipelineRun.Status.RUNNING)
        else "failed"
    )
    _findings_context(edition, run, context)
    context["fidelity_carried"] = 0
    return context


def _findings_context(edition: Edition, run: PipelineRun, context: dict) -> None:
    findings = list(open_findings(edition))
    dismissed = list(
        edition.text_quality_findings.filter(
            status=TextQualityFinding.Status.DISMISSED,
            code__startswith=FINDING_PREFIX,
            input_hash=run.input_hash,
        )
        .select_related("block__chapter")
        .order_by("-confidence", "block__chapter__sequence", "block__sequence")
    )
    originals = dict(
        edition.source_edition.blocks.filter(
            block_id__in={f.stable_block_id for f in [*findings, *dismissed]}
        ).values_list("block_id", "text")
    )
    for finding in [*findings, *dismissed]:
        # Both sides of the change, so the reviewer reads them here, not in the reader.
        finding.source_text = originals.get(finding.stable_block_id, "")
        finding.adapted_text = finding.block.text if finding.block else ""
    # What needs a decision comes first: every serious finding, and every finding more than
    # one model stands behind. The rest, small points one model raised alone, never run out
    # (each reading brings new ones) and are listed apart as optional reading.
    context["fidelity_findings"] = [
        f for f in findings if f.code == FINDING_CODES["material"] or backed(f.evidence)
    ]
    context["fidelity_optional"] = [
        f for f in findings if f.code != FINDING_CODES["material"] and not backed(f.evidence)
    ]
    context["fidelity_open_total"] = len(findings)
    context["fidelity_dismissed"] = dismissed
    context["fidelity_manual"] = sum(not f.writes_a_correction for f in findings)
    context["fidelity_counts"] = {
        severity: sum(f.code == FINDING_CODES[severity] for f in findings)
        for severity in SEVERITIES
    }
    context["fidelity_open_findings"] = context["fidelity_counts"]["material"]
    context["fidelity_applicable"] = sum(f.writes_a_correction for f in findings)


def fidelity_gate(edition: Edition) -> tuple[bool, PipelineRun | None]:
    """Whether the current text has a completed audit with no open material findings."""

    context = audit_context(edition)
    passed = context["fidelity_audit_state"] == "current" and not context["fidelity_open_findings"]
    return passed, context["fidelity_audit_run"]
