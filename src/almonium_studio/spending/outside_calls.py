"""A model call made for work that lives outside this processor, through the same gateway.

The dictionary's review loop is ``lexicon/review_v4.py``. It
used to call the plans' command lines itself, so its calls passed no monthly cap, ignored an
account the owner had paused and left nothing in the ledger. It now hands each request to
``manage.py ask`` (one JSON object in, one out; the contract is in that command), and this
module answers it like any step here: a seat routed by ``ai/gateway``, the provider's cap
checked first, the call recorded as an ``AIRun``.

A request is bought once and found again by its content: the seat, the instructions, the
input, the shape of the answer, whether the web may be searched and, for a request that shows
the model pictures, what is in those files (never where they lie). The caller's ``salt`` is
for a caller that means to ask the same thing again (a measure of how answers vary). The
purpose and the caller's name are labels and move nothing. A refused allowance or cap buys
nothing and records nothing: the caller holds and asks again. A call that failed after it used
tokens is recorded failed with what it used, and is asked again when the caller asks.

The ledger keeps the answer (it is what the content buys) and not the request: the caller
keeps its own, and a writer's rules are fifteen thousand tokens sent with every word.
"""

from __future__ import annotations

import hashlib
import json
import logging
import uuid
from pathlib import Path
from typing import Any

from django.conf import settings
from django.db import DatabaseError, transaction
from django.utils import timezone
from kombu.exceptions import OperationalError

from almonium_studio.ai import gateway, live, tiers
from almonium_studio.ai.claude_code_provider import ClaudeCodeProvider
from almonium_studio.ai.cli_calls import (
    AllowanceUsedUp,
    CallFailed,
    NetworkDown,
    NoAnswerInTime,
    spent_by,
)
from almonium_studio.ai.codex_provider import CodexProvider
from almonium_studio.ai.live_drafts import PREVIEW_FIELDS, ordered_schema
from almonium_studio.ai.models import kept_as
from almonium_studio.ai.seats import Seat
from almonium_studio.catalog.models import (
    AIRun,
    ModelConfiguration,
    PromptTemplate,
    PurchaseReceipt,
)

VERSION = 1
PROMPT_NAME = "outside-call"
TEXT = {"type": "text"}
# a request may show the model a few pictures; only Claude Code can be handed a file to look at
MAX_IMAGES = 8
MAX_IMAGE_BYTES = 5_000_000


class Refused(ValueError):
    """The request cannot be asked as written; nothing was paid."""


def _seat_and_search(written: str) -> tuple[Seat, bool]:
    """A seat as the gateway writes it, with ``:search`` after it or not."""

    written = (written or "").strip()
    search = written.endswith(":search")
    return gateway.route(written.removesuffix(":search")), search


def identity(request: dict[str, Any]) -> str:
    # Pending learner requests have no seat yet. Purchases below always identify the actual seat.
    if "tier" in request and "seat" not in request:
        return hashlib.sha256(json.dumps(request, sort_keys=True).encode()).hexdigest()
    seat, search = _seat_and_search(request["seat"])
    content = {
        "version": VERSION,
        # the model by its line (ai/models.kept_as): the line's next model finds this answer
        "seat": [seat.provider, kept_as(seat.model), seat.effort or "medium"],
        "search": search,
        "instructions": request.get("instructions") or "",
        "input": request["input"],
        "schema": request.get("schema"),
        "salt": request.get("salt") or "",
        # absent for a request without pictures, so every identity bought before stays found
        **({"images": _image_digests(request["images"])} if request.get("images") else {}),
    }
    return hashlib.sha256(
        json.dumps(content, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()


def _image_digests(images: list[str]) -> list[str]:
    return [hashlib.sha256(Path(image).read_bytes()).hexdigest() for image in images]


def _images(request: dict[str, Any], seat: Seat) -> list[str]:
    """The pictures a request shows the model, as absolute paths; ``Refused`` if it cannot."""

    images = request.get("images")
    if images is None:
        return []
    if not isinstance(images, list) or not all(isinstance(image, str) for image in images):
        raise Refused("A request's images are a list of file paths")
    if not images:
        return []
    if seat.provider != "claude-code":
        raise Refused("Only a claude-code seat is shown images here")
    if len(images) > MAX_IMAGES:
        raise Refused(f"A request shows at most {MAX_IMAGES} images")
    for image in images:
        path = Path(image)
        if not path.is_absolute() or not path.is_file():
            raise Refused(f"An image is an absolute path to a file: {image[:200]}")
        if path.stat().st_size > MAX_IMAGE_BYTES:
            raise Refused(f"An image is at most {MAX_IMAGE_BYTES} bytes: {image[:200]}")
    return images


def _body(request: dict[str, Any], seat: Seat, search: bool) -> dict[str, Any]:
    schema = request.get("schema")
    return {
        "model": seat.model,
        "instructions": request.get("instructions") or "",
        "input": request["input"],
        "reasoning": {"effort": seat.effort or "medium"},
        "store": False,
        **({"learner_text": True} if request.get("tier") else {}),
        "text": {
            "format": (
                {"type": "json_schema", "name": "answer", "strict": True, "schema": schema}
                if schema
                else TEXT
            )
        },
        **({"tools": [{"type": "web_search"}]} if search else {}),
        **({"images": request["images"]} if request.get("images") else {}),
        # a caller that sends the same long instructions with every request (an entry writer's
        # rules, fifteen thousand tokens a word) has the provider keep them cached
        **({"prompt_cache": True} if request.get("prompt_cache") else {}),
    }


def _records(seat: Seat, purpose: str) -> tuple[ModelConfiguration, PromptTemplate]:
    configuration, _ = ModelConfiguration.objects.get_or_create(
        name=f"{purpose}-{seat.provider}-{seat.model}"[:120],
        defaults={"provider": seat.provider, "model": seat.model, "purpose": purpose},
    )
    prompt, _ = PromptTemplate.objects.get_or_create(
        name=PROMPT_NAME,
        version=VERSION,
        defaults={
            "purpose": "outside_call",
            "system_prompt": "The caller's own; each request carries its instructions.",
            "user_template": "{input}",
            "output_schema": {},
            "active": True,
        },
    )
    return configuration, prompt


def _usage(spent: dict[str, Any]) -> dict[str, int]:
    usage = spent.get("usage") or {}
    return {
        "input_tokens": usage.get("input_tokens") or 0,
        "cached_input_tokens": (usage.get("input_tokens_details") or {}).get("cached_tokens") or 0,
        "output_tokens": usage.get("output_tokens") or 0,
        "reasoning_tokens": (usage.get("output_tokens_details") or {}).get("reasoning_tokens") or 0,
    }


def _record(
    request, seat, digest, spent, *, text="", error="", started, pipeline_run=None
) -> AIRun:
    purpose = str(request["purpose"])[:50]
    configuration, prompt = _records(seat, purpose)
    usage = _usage(spent)
    run = AIRun(
        edition_id=pipeline_run.edition_id if pipeline_run else None,
        pipeline_run=pipeline_run,
        model_configuration=configuration,
        prompt_template=prompt,
        input_hash=digest,
        status=AIRun.Status.FAILED if error else AIRun.Status.SUCCEEDED,
        provider_request_id=str(spent.get("id") or "")[:255],
        request_payload={
            "caller": str(request.get("caller") or "")[:120],
            "seat": request["seat"],
            "bytes": len(request["input"].encode("utf-8")),
        },
        response_payload={"text": text} if text else {},
        error=error[:2000],
        started_at=started,
        finished_at=timezone.now(),
    )
    run.add_attempt_usage(
        **usage,
        estimated_cost_usd=gateway.cost(
            seat,
            input_tokens=usage["input_tokens"],
            cached_input_tokens=usage["cached_input_tokens"],
            output_tokens=usage["output_tokens"],
            response=spent,
        ),
        plan_account=spent.get("plan_account", ""),
    )
    run.save()
    return run


def _said(run: AIRun, *, cached: bool) -> dict[str, Any]:
    return {
        "status": "completed",
        "text": run.response_payload["text"],
        "cached": cached,
        "provider": run.model_configuration.provider,
        "model": run.model_configuration.model,
        "plan_account": run.plan_account,
        "usage": {
            "input_tokens": run.input_tokens,
            "cached_input_tokens": run.cached_input_tokens,
            "output_tokens": run.output_tokens,
            "reasoning_tokens": run.reasoning_tokens,
        },
        # nothing is paid for an answer found again
        "cost_usd": 0.0 if cached else float(run.estimated_cost_usd or 0),
    }


def ask(
    request: dict[str, Any],
    *,
    provider=None,
    started_call=None,
    preview=None,
    pipeline_run=None,
    cached_only=False,
    reroute_on_refusal=False,
) -> dict[str, Any]:
    """The answer to one request from outside: found by its content, else bought and recorded.

    ``{"status": "completed", "text": …}``, ``{"status": "held", "reason": …}`` when a cap, a
    pause or a plan's wall refused (nothing paid, ask again later), or ``{"status": "failed",
    "error": …}``. ``Refused`` when the request itself is wrong.
    """

    for name in ("seat", "purpose", "input"):
        if not isinstance(request.get(name), str) or not request[name].strip():
            raise Refused(f"A request names its {name}")
    try:
        seat, search = _seat_and_search(request["seat"])
    except ValueError as error:
        raise Refused(str(error)) from error
    if search and seat.provider not in ("codex", "claude-code"):
        raise Refused("Only a codex or a claude-code seat searches the web here")
    if not request.get("schema") and seat.provider != "codex":
        raise Refused(f"A {seat.provider} seat answers in a JSON schema; the request has none")
    if not cached_only and (reason := gateway.unavailable(seat)):
        raise Refused(reason)
    _images(request, seat)

    digest = identity(request)
    from almonium_studio.jobs.delivery import Pause, current
    from almonium_studio.spending.claims import claim

    if found := _cached(digest):
        return found
    missing = {"status": "held", "reason": "No saved answer for the current input"}
    if cached_only and not PurchaseReceipt.objects.filter(pk=digest, answer__isnull=False).exists():
        return missing
    attempt = uuid.uuid4()
    with claim(digest, owner=attempt) as acquired:
        # A different caller could have finished after the first cache read.
        if found := _cached(digest):
            return found
        if cached_only and (
            not acquired
            or not PurchaseReceipt.objects.filter(pk=digest, answer__isnull=False).exists()
        ):
            return missing
        if not acquired:
            if current.get() and started_call is None:
                raise Pause(60, reason="paid_call")
            return {"status": "held", "reason": "Another worker is answering this request"}
        from almonium_studio.ai.protected import already_claimed

        token = already_claimed.set(True)
        try:
            return _purchase(
                request,
                seat,
                search,
                digest,
                provider,
                started_call,
                preview,
                pipeline_run,
                attempt,
                reroute_on_refusal,
            )
        finally:
            already_claimed.reset(token)


def _cached(digest):
    found = (
        AIRun.objects.filter(
            input_hash=digest,
            status=AIRun.Status.SUCCEEDED,
            prompt_template__name=PROMPT_NAME,
        )
        .select_related("model_configuration")
        .first()
    )
    if found is not None and found.response_payload.get("text"):
        return _said(found, cached=True)
    return None


def _purchase(
    request,
    seat,
    search,
    digest,
    provider,
    started_call,
    preview,
    pipeline_run,
    attempt,
    reroute_on_refusal,
):
    from almonium_studio.jobs import handover, retry
    from almonium_studio.jobs.delivery import current
    from almonium_studio.spending import receipts

    # An outside caller gets its own held response. Inside a book job keep the
    # typed cause until the worker can record the wait against the right run.
    managed = current.get() is not None and started_call is None
    if managed:
        handover.leave_if_asked()

    started = timezone.now()

    def send():
        if request.get("caller") == "formation_review":
            adapter = gateway.provider(seat, job="lexicon_entry", subscriptions_only=True)
        elif request.get("purpose") == "lexicon_classification":
            adapter = gateway.provider(seat, job="lexicon_classification", subscriptions_only=True)
        else:
            adapter = provider or gateway.provider(seat, job=str(request["purpose"])[:50])
        if started_call is not None:
            started_call()
        body = _body(request, seat, search)
        if (
            preview
            and request.get("tier")
            and request["purpose"] in PREVIEW_FIELDS
            and isinstance(adapter, (CodexProvider, ClaudeCodeProvider))
        ):
            shape = body["text"]["format"]
            shape["schema"] = ordered_schema(shape["schema"], request["purpose"])
            return adapter.respond(body, preview=preview)
        if (
            preview is not None
            and isinstance(adapter, ClaudeCodeProvider)
            and request["purpose"] == "lexicon_entry"
        ):
            return adapter.respond(body, preview=preview)
        return adapter.respond(body)

    try:
        response = receipts.buy(digest, attempt, seat.provider, "outside", send)
    except (AllowanceUsedUp, NetworkDown) as held:
        if reroute_on_refusal or request.get("tier"):
            if spent := spent_by(held):
                _record(
                    request,
                    seat,
                    digest,
                    spent,
                    error=type(held).__name__,
                    started=started,
                    pipeline_run=pipeline_run,
                )
            elif reroute_on_refusal and (
                isinstance(held, AllowanceUsedUp) or getattr(held, "circuit_open", False)
            ):
                # A definite refusal before dispatch is safe to try elsewhere.
                return {"status": "refused"}
            if request.get("tier"):
                return {"status": "unavailable"}
        if managed:
            raise
        return {"status": "held", "reason": str(held)[:500]}
    except Exception as error:
        spent = spent_by(error) or {}
        if spent:
            # paid for though it cannot be used: the ledger says so, and the next ask buys again
            _record(
                request,
                seat,
                digest,
                spent,
                error=str(error),
                started=started,
                pipeline_run=pipeline_run,
            )
        if request.get("tier") and isinstance(error, (CallFailed, OSError)):
            if (
                isinstance(error, CallFailed)
                and not isinstance(error, NoAnswerInTime)
                and not spent
            ):
                return {"status": "line_failed"}
            return {"status": "unavailable"}
        if managed and not spent and retry.cause(error):
            raise
        return {"status": "failed", "error": str(error)[:500]}
    if job := current.get():
        job.check_owner()
    text = response["output"][0]["content"][0]["text"]
    # An interrupted ledger write rolls back both changes. The next caller
    # adopts the saved answer even if this delivery never comes back.
    with transaction.atomic():
        receipts.check_claim(digest, attempt)
        saved = PurchaseReceipt.objects.select_for_update(no_key=True).get(pk=digest)
        run = _record(
            request,
            seat,
            digest,
            response,
            text=text,
            started=saved.started_at,
            pipeline_run=pipeline_run,
        )
        saved.delete()
        return _said(run, cached=saved.attempt != attempt)


KEEP_ANSWERED = timezone.timedelta(days=1)


def queue(request: dict[str, Any]):
    """Hand a request to the plan workers; its answer is read with ``answer_of``.

    The caller is a script that asks for every word of a list: starting this processor for
    each word took seventeen seconds before the model was asked at all (3 December 2026). A
    plan worker is running already.
    """

    from almonium_studio.catalog.models import OutsideRequest

    if isinstance(request, dict) and "tier" in request:
        live.choices(request)  # reject a mixed request before it reaches a worker
        active_key = identity(request)
        urgent = True
    else:
        if not isinstance(request, dict) or not request.get("seat") or "input" not in request:
            raise Refused("A request is one JSON object with a seat and an input")
        urgent = bool(request.get("live"))
        _seat_and_search(request["seat"])
        # Image paths belong to the worker's filesystem.
        active_key = uuid.uuid4().hex if request.get("images") else identity(request)
    row, created = OutsideRequest.objects.get_or_create(
        active_key=active_key,
        status=OutsideRequest.Status.QUEUED,
        defaults={
            "request": {k: v for k, v in request.items() if k != "live"},
            "live": urgent,
            "redispatch_at": timezone.now(),
        },
    )
    promoted = (
        urgent
        and not row.live
        and OutsideRequest.objects.filter(pk=row.pk, claim__isnull=True, status="queued").update(
            live=True, redispatch_at=timezone.now()
        )
    )
    if created or promoted:
        transaction.on_commit(lambda: dispatch_due(row.id))
    return row


def dispatch_due(request_id):
    """Lease the handoff before sending. A missed or ambiguous send becomes eligible again."""
    from almonium_studio.catalog.models import OutsideRequest
    from almonium_studio.spending.tasks import answer_outside_request

    now = timezone.now()
    row = OutsideRequest.objects.filter(pk=request_id, status="queued", redispatch_at__lte=now)
    next_send = now + timezone.timedelta(minutes=3)
    if not row.update(redispatch_at=next_send, claim=None, answer={}):
        return
    pending = OutsideRequest.objects.filter(pk=request_id, status="queued", redispatch_at=next_send)
    live = pending.values_list("live", flat=True).first()
    if live is None:
        return
    try:
        if live:
            answer_outside_request.apply_async(
                args=[str(request_id)],
                queue=settings.LIVE_ASK_QUEUE,
                time_limit=180,
                soft_time_limit=175,
            )
        else:
            answer_outside_request.delay(str(request_id))
    except (OperationalError, OSError):
        logging.getLogger(__name__).exception("Could not dispatch outside request %s", request_id)
        pending.filter(claim__isnull=True).update(redispatch_at=now + timezone.timedelta(seconds=5))


def recover_due():
    """The planner also relays outstanding rows when their caller has disappeared."""
    from almonium_studio.catalog.models import OutsideRequest

    ids = (
        OutsideRequest.objects.filter(status="queued", redispatch_at__lte=timezone.now())
        .order_by("redispatch_at")
        .values_list("pk", flat=True)[:100]
    )
    for request_id in list(ids):
        dispatch_due(request_id)


def _saved_answer(by_hash, *, pipeline_run=None):
    saved = (
        AIRun.objects.filter(
            input_hash__in=by_hash, status=AIRun.Status.SUCCEEDED, prompt_template__name=PROMPT_NAME
        )
        .select_related("model_configuration")
        .first()
    )
    if saved and saved.response_payload.get("text"):
        return _said(saved, cached=True)
    receipt = PurchaseReceipt.objects.filter(pk__in=by_hash, answer__isnull=False).first()
    if receipt:
        return ask(by_hash[receipt.pk], cached_only=True, pipeline_run=pipeline_run)


def ask_for_job(request, *, pipeline_run):
    """Ask one interchangeable model on the regular worker, keeping its actual purchase.

    A tier shares a claim across all its models. The individual purchases keep their old
    identities, so a completed answer (including a receipt awaiting adoption) wins over
    today's preference. An unresolved charge stays with the same seat.
    """
    from almonium_studio.spending.claims import claim

    lines = tiers.lines(request["seat"])
    if len(lines) == 1:
        return ask(request, pipeline_run=pipeline_run)
    candidates = {line: {**request, "seat": line} for line in lines}
    by_hash = {identity(candidate): candidate for candidate in candidates.values()}
    held = {"status": "held", "reason": "No available model at this tier"}
    if not candidates:
        return held
    key = hashlib.sha256("".join(sorted(by_hash)).encode()).hexdigest()
    with claim(key) as acquired:
        if not acquired:
            return {"status": "held", "reason": "Another worker is answering this request"}
        if saved := _saved_answer(by_hash, pipeline_run=pipeline_run):
            return saved
        pending = PurchaseReceipt.objects.filter(pk__in=by_hash).first()
        for line, seat in tiers.ranked([lines], request["purpose"]):
            candidate = candidates[line]
            if pending and identity(candidate) != pending.pk:
                continue
            response = ask(
                candidate,
                pipeline_run=pipeline_run,
                provider=gateway.provider(seat, job=request["purpose"], respect_meters=True),
                reroute_on_refusal=True,
            )
            if response["status"] != "refused":
                return response
    return held


def _answer_live(row, started_call, preview=None):
    """Coalesce by question at admission. Recover purchases by actual seat before routing."""
    request = row.request
    candidates = {
        written: {
            **request,
            "seat": written,
            "salt": [request["purpose"], request["tier"], request["salt"]],
        }
        for written in live.choices(request)
    }
    by_hash = {identity(candidate): candidate for candidate in candidates.values()}
    if saved := _saved_answer(by_hash):
        return saved

    # A passage can have 100 units and a large sense inventory. Leave room for another
    # provider within the live worker's 175 s soft limit, even after a queue delay.
    passage = request["purpose"] == "discover_resolution"
    deadline = (
        timezone.now() + timezone.timedelta(seconds=150)
        if passage
        else row.created_at + live.MAX_WAIT
    )
    # Allow a streamed coach to finish the tone rewrites after the corrections are visible.
    call_limit = {"discover_resolution": 65, "fluency_feedback": 20}.get(request["purpose"], 12)
    refused = set()
    # Try a different provider before a second line on the one that just failed.
    choices = list(live.ranked(request))
    while choices:
        written, seat = choices.pop(0)
        if seat.provider in refused:
            continue
        remaining = (deadline - timezone.now()).total_seconds()
        if remaining < 2:
            break
        adapter = gateway.provider(
            seat, job=request["purpose"], live_timeout=min(call_limit, remaining)
        )
        result = ask(
            candidates[written], provider=adapter, started_call=started_call, preview=preview
        )
        if result["status"] == "line_failed":
            choices.sort(key=lambda pair: pair[1].provider == seat.provider)
            continue
        if result["status"] != "unavailable":
            return result
        # The adapter has already tried the open accounts. Fable has a separate allowance.
        if not written.startswith("claude-code:fable:"):
            refused.add(seat.provider)
    return {"status": "held", "reason": "No live provider available"}


def answer_queued(request_id: str, time_limit=None) -> None:
    """Answer one queued request on this worker and keep what was said for the caller."""

    from almonium_studio.catalog.models import OutsideRequest

    claim = uuid.uuid4()
    # The lease extends beyond the worker's enforced task time limit.
    deadline = timezone.now() + timezone.timedelta(
        seconds=(time_limit or settings.CELERY_TASK_TIME_LIMIT) + 60
    )
    rows = OutsideRequest.objects.filter(pk=request_id, status=OutsideRequest.Status.QUEUED)
    if not rows.filter(claim__isnull=True).update(claim=claim, redispatch_at=deadline):
        return
    row = rows.get(claim=claim)
    active = rows.filter(claim=claim)

    def report_draft(snapshot):
        try:
            active.update(answer={"phase": "GENERATING", "draft": snapshot})
        except DatabaseError:  # A failed preview write cannot lose a paid answer.
            logging.getLogger(__name__).warning("Could not update a live draft", exc_info=True)

    try:

        def started():
            active.update(answer={"phase": "GENERATING"})

        if "tier" in row.request:
            said = _answer_live(
                row, started, report_draft if row.request["purpose"] in PREVIEW_FIELDS else None
            )
        else:
            said = ask(
                row.request,
                started_call=started,
                **(
                    {"preview": report_draft}
                    if row.live and row.request.get("purpose") == "lexicon_entry"
                    else {}
                ),
            )
    except Refused as refused:
        said = {"status": "failed", "error": str(refused)}
    except Exception as error:  # noqa: BLE001 - the caller is waiting on this row, whatever broke
        said = {"status": "failed", "error": f"{type(error).__name__}: {str(error)[:300]}"}
    active.update(
        status=said.get("status") or OutsideRequest.Status.FAILED,
        answer=said,
        request={},
        active_key=None,
        claim=None,
        redispatch_at=None,
        updated_at=timezone.now(),
    )
    OutsideRequest.objects.exclude(status=OutsideRequest.Status.QUEUED).filter(
        updated_at__lt=timezone.now() - KEEP_ANSWERED
    ).delete()


def answer_of(request_id: str) -> dict[str, Any] | None:
    """What a queued request was answered, ``{"status": "queued"}`` until then; None if unknown."""

    from almonium_studio.catalog.models import OutsideRequest

    row = OutsideRequest.objects.filter(id=request_id).first()
    if row is None:
        return None
    if row.status == OutsideRequest.Status.QUEUED:
        if row.redispatch_at and row.redispatch_at <= timezone.now():
            dispatch_due(row.id)
        return {"status": "queued", **(row.answer if row.claim else {})}
    return row.answer
