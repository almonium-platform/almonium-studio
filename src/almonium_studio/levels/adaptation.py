"""Bounded, staff-only B1/B2 chapter pilots. Never mutates or publishes an edition."""

import difflib
import hashlib
import json
import re
import uuid

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from pydantic import ValidationError

from almonium_studio.ai import gateway
from almonium_studio.ai.adaptation import (
    ChapterAdaptation,
    pilot_prompt,
)
from almonium_studio.ai.cli_calls import AllowanceUsedUp, NetworkDown, recorded_error
from almonium_studio.ai.openai_provider import response_output_text
from almonium_studio.ai.output_language import validate_rewritten_language
from almonium_studio.ai.seats import Seat
from almonium_studio.ai.second_writer import note_in_place, with_second
from almonium_studio.catalog import book_lock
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
from almonium_studio.jobs import outbox
from almonium_studio.jobs.causes import StillRunning
from almonium_studio.jobs.heartbeat import heartbeat
from almonium_studio.jobs.watch import take_back
from almonium_studio.spellings.spelling import respell_written, writer_note
from almonium_studio.translations.ai_translation import (
    TRANSLATION_MODEL_PRICING,
)

# Full-book generation retains its B2 default and immutable identity.
TARGET_LEVEL = "B2"
VERSION = "b2-chapter-pilot-v1"
PROMPT_NAME = "literary-b2-adaptation-pilot"
B1_VERSION = "b1-chapter-pilot-v1"
MODERNISATION_VERSION = "modernisation-chapter-pilot-v1"
PILOT_VERSIONS = (VERSION, B1_VERSION, MODERNISATION_VERSION)
MAX_CHARS = 40000
MAX_BLOCKS = 100


def generator_seat() -> Seat:
    """Who writes adaptations here: the configured seat, or the quality model wherever it runs."""

    if settings.ADAPTATION_GENERATOR:
        return gateway.route(settings.ADAPTATION_GENERATOR)
    return gateway.route(settings.OPENAI_TRANSLATION_QUALITY_MODEL)


def writers() -> list[Seat]:
    """Who may write a passage: the adapter, and the model asked where the adapter will not."""

    return with_second(generator_seat())


def written_by_someone(ask, run):
    """The pilot of the first writer that does not refuse it (``ANOTHER_WRITER``).

    ``ask(writer, settled)`` queues the pilot and ``run(pilot)`` runs a queued one. For what is
    written whole or not at all (a probe's chapter, a revision); a book goes further and asks
    for the parts of a passage (``book_adaptation._collect``).
    """

    seats = writers()
    for place, seat in enumerate(seats):
        last = place + 1 == len(seats)
        pilot = ask(None if place == 0 else seat, () if last else ANOTHER_WRITER)
        # one counted as running is run too: ``run_pilot`` takes it from a worker that stopped,
        # and says so where the worker lives
        if pilot.status in (PipelineRun.Status.QUEUED, PipelineRun.Status.RUNNING):
            try:
                run(pilot)
            except ValueError as error:
                if last or not str(error).startswith(ANOTHER_WRITER):
                    raise
        pilot.refresh_from_db()
        if last or not (
            pilot.status == PipelineRun.Status.FAILED and pilot.error.startswith(ANOTHER_WRITER)
        ):
            return pilot


def fits_one_pilot(chapter) -> bool:
    """Whether a chapter of the source is short enough to be written again whole, in one call."""

    texts = list(chapter.blocks.values_list("text", flat=True))
    return len(texts) <= MAX_BLOCKS and sum(map(len, texts)) <= MAX_CHARS


def source_snapshot(chapter, block_ids=None, *, target_level=TARGET_LEVEL):
    edition = chapter.edition
    pilot_prompt(target_level, edition.language)
    if edition.work.visibility != Work.Visibility.PUBLIC:
        raise ValueError("Adaptation pilots currently support public catalogue sources only.")
    if edition.withdrawal_requested_at:
        raise ValueError("This edition is being withdrawn.")
    blocks = [
        {
            "block_id": b.block_id,
            "type": b.block_type,
            "text": b.text,
            "align_group": str(b.align_group) if b.align_group else None,
        }
        for b in chapter.blocks.order_by("sequence")
        if block_ids is None or b.block_id in block_ids
    ]
    if not blocks or not any(b["text"].strip() for b in blocks):
        raise ValueError("The chapter has no text.")
    if len(blocks) > MAX_BLOCKS or sum(len(b["text"]) for b in blocks) > MAX_CHARS:
        raise ValueError("Pilot limit: 100 blocks / 40,000 characters. Choose a smaller chapter.")
    return {
        "chapter_id": str(chapter.id),
        "chapter_title": chapter.title,
        "language": edition.language,
        "work": edition.work.title,
        "author": edition.author,
        "source_sha256": edition.source_sha256,
        "target_level": target_level,
        "blocks": blocks,
    }


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


@transaction.atomic
def queue_pilot(
    edition_id,
    chapter_id,
    *,
    target_edition_id=None,
    target_level=TARGET_LEVEL,
    block_ids=None,
    dispatch=True,
    editorial_feedback="",
    settled=(),
    afresh=False,
    writer=None,
):
    """Queue the adaptation of a chapter, or of the paragraphs named, and return its run.

    A run that failed is asked again, and paid for again unless its answer still stands.
    ``afresh`` is a person asking for today's writer's own text (``queue_probe``): an answer
    another model wrote is not taken, one today's model wrote still is, and the run is one
    of its own beside the run that took the earlier model's answer.
    ``settled`` names the first words of the failures the caller has another way round (a
    book asks a window the adapter mangled, or that got no answer in time, over its halves):
    a run that failed so is returned as it failed, and nothing is bought.
    ``writer`` is the seat that writes instead of the adapter (``writers``).
    """

    book_lock.take(edition_id)

    from almonium_studio.levels.tasks import adapt_chapter_pilot

    modernisation = target_level in {"C1", "C2"}
    processor_version = (
        MODERNISATION_VERSION if modernisation else B1_VERSION if target_level == "B1" else VERSION
    )
    prompt_name = (
        "literary-modernisation-pilot"
        if modernisation
        else "literary-b1-adaptation-pilot"
        if target_level == "B1"
        else PROMPT_NAME
    )
    seat = writer or generator_seat()
    if seat.provider == "openai" and not settings.OPENAI_API_KEY:
        raise ValueError("Configure an OpenAI key to generate a pilot.")
    editorial_feedback = editorial_feedback.strip()
    if len(editorial_feedback) > 4000:
        raise ValueError("Editorial feedback is limited to 4,000 characters.")
    edition = (
        Edition.objects.select_for_update(no_key=True).select_related("work").get(pk=edition_id)
    )
    if modernisation and (
        edition.edition_type != Edition.EditionType.ORIGINAL or edition.cefr_level != target_level
    ):
        raise ValueError("Modernisation must keep the original edition's assessed level.")
    prompt_version, system_prompt = pilot_prompt(target_level, edition.language)
    chapter = Chapter.objects.get(pk=chapter_id, edition=edition)
    source = source_snapshot(chapter, block_ids, target_level=target_level)
    owner = edition
    if target_edition_id is not None:
        owner = Edition.objects.select_for_update(no_key=True).get(
            pk=target_edition_id,
            source_edition=edition,
            work=edition.work,
            edition_type=Edition.EditionType.ADAPTATION,
        )
        if not owner.pipeline_runs.filter(
            stage=PipelineRun.Stage.ADAPT,
            processor_version=(
                "modernisation-book-v1" if modernisation else f"{target_level.lower()}-book-v1"
            ),
            summary__target_level=target_level,
        ).exists():
            raise ValueError("The target edition must have a matching book generation target.")
        if owner.status == Edition.Status.PUBLISHED or owner.withdrawal_requested_at:
            raise ValueError("Cannot generate into a published or withdrawing edition.")
    model = seat.model
    effort = seat.effort or ("high" if target_level == "B1" else "medium")
    # The API's model at the level's own effort keeps the names its past runs were saved
    # under; any other seat is a different writer and gets a configuration of its own.
    signature = model if seat == Seat("openai", model) else f"{seat.provider}:{model}:{effort}"
    configuration, _ = ModelConfiguration.objects.get_or_create(
        name=(
            f"adaptation-b1-{digest(signature)[:16]}-high-v1"
            if target_level == "B1"
            else f"modernisation-pilot-{digest(signature)[:16]}-v1"
            if modernisation
            else f"adaptation-pilot-{digest(signature)[:16]}-v1"
        ),
        defaults={
            "provider": seat.provider,
            "model": model,
            "purpose": "level_adaptation",
            "parameters": {
                "reasoning_effort": effort,
                **(
                    {}
                    if seat.on_plan
                    else {"pricing_per_million": TRANSLATION_MODEL_PRICING["quality"]}
                ),
            },
        },
    )
    schema = ChapterAdaptation.model_json_schema()
    prompt, _ = PromptTemplate.objects.get_or_create(
        name=prompt_name,
        version=prompt_version,
        defaults={
            "purpose": "level_adaptation",
            "system_prompt": system_prompt,
            "user_template": "{source_json}",
            "output_schema": schema,
            "active": True,
        },
    )
    if prompt.system_prompt != system_prompt or prompt.output_schema != schema:
        # The saved version is what past runs were hashed against; an edit must be a new version.
        raise ValueError(
            f"Prompt v{prompt_version} is already saved with different text or schema. "
            "Bump PROMPT_VERSION instead of editing a saved prompt."
        )
    body = {
        "model": configuration.model,
        "instructions": prompt.system_prompt,
        "input": json.dumps(source, ensure_ascii=False),
        "reasoning": {"effort": effort},
        "max_output_tokens": 20000,
        "store": False,
        "text": {
            "format": {
                "type": "json_schema",
                "name": "chapter_adaptation",
                "strict": True,
                "schema": prompt.output_schema,
            }
        },
    }
    if editorial_feedback:
        body["instructions"] += (
            "\nEDITORIAL CORRECTIONS FROM THE REVIEWER\n"
            "Apply these corrections without weakening fidelity or the "
            f"{target_level} reading target. "
            "Generate from the supplied original, not from a previous adaptation.\n"
            + editorial_feedback
        )
    if note := writer_note(edition, edition.language):
        # which English, German or Portuguese to write: the book's, not the prompt's
        body["instructions"] += "\n" + note
    input_hash = digest(
        {
            "request": body,
            "processor": processor_version,
            "prompt": prompt.version,
            # only where asked for, so every run made before keeps the name it has
            **({"afresh": True} if afresh else {}),
        }
    )
    run, created = PipelineRun.objects.get_or_create(
        idempotency_key=f"{owner.id}:adapt-pilot:{input_hash}",
        defaults={
            "edition": owner,
            "stage": PipelineRun.Stage.ADAPT,
            "processor_version": processor_version,
            "input_hash": input_hash,
            "summary": {
                "chapter_id": str(chapter.id),
                "chapter_title": chapter.title,
                "target_level": target_level,
                "modernisation": modernisation,
                "source_hash": digest(source),
                "source_edition_id": str(edition.id),
                "block_ids": block_ids,
                "editorial_feedback": editorial_feedback,
                **({"afresh": True} if afresh else {}),
            },
        },
    )
    if not created and run.status != PipelineRun.Status.FAILED:
        return run
    if not created and settled and (run.error or "").startswith(tuple(settled)):
        return run
    previous = run.ai_runs.order_by("-created_at").first()
    reusable = _answers(previous, source)
    identity = text_identity(
        source,
        processor_version=processor_version,
        prompt_version=prompt.version,
        feedback=editorial_feedback,
    )
    # the same text at the same level, answered already for another edition of this source
    # (a twin, a probe, a staff pilot): its answer is taken, and nothing is bought again
    paid = (
        None
        if reusable
        else _paid_answer(
            edition,
            identity,
            source,
            processor_version,
            prompt_name=prompt_name,
            writer=model if afresh else None,
        )
    )
    ai = (
        previous
        if reusable
        else AIRun.objects.create(
            edition=owner,
            pipeline_run=run,
            model_configuration=configuration,
            prompt_template=prompt,
            input_hash=input_hash,
            idempotency_key=f"{run.id}:{uuid.uuid4()}",
            request_payload={
                "body": body,
                "source": source,
                "processor_version": processor_version,
                "text_hash": identity,
                **({"reused_from": str(paid.id)} if paid else {}),
            },
            response_payload=(
                {"raw": paid.response_payload["raw"], "reused_from": str(paid.id)} if paid else {}
            ),
        )
    )
    run.status = PipelineRun.Status.QUEUED
    run.error = ""
    run.finished_at = None
    run.summary = {**run.summary, "ai_run_id": str(ai.id)}
    run.save()
    if dispatch:
        outbox.enqueue(adapt_chapter_pilot, str(run.id))
    return run


def text_identity(
    source: dict, *, processor_version: str, prompt_version: str, feedback: str
) -> str:
    """What an adaptation's answer depends on: the text, the level and the prompt.

    Not the chapter's title, the work's title or author, or the source file's digest, which
    the request also carries: a corrected title does not change how a paragraph reads.
    """

    return digest(
        {
            "blocks": [[b["block_id"], b["type"], b["text"]] for b in source["blocks"]],
            "level": source["target_level"],
            "language": source["language"],
            "processor": processor_version,
            "prompt": prompt_version,
            "feedback": feedback,
        }
    )


def _answers(ai, source: dict) -> bool:
    """Whether this AI run holds a complete answer that is valid for ``source`` as it stands."""

    if ai is None or (ai.response_payload.get("raw") or {}).get("status") != "completed":
        return False
    try:
        result = ChapterAdaptation.model_validate_json(
            response_output_text(ai.response_payload["raw"])
        )
        validate_result(result, source)
        validate_language(result, source)
    except ValueError:
        return False
    return True


# A text an adapter wrote stands when the adapter is another model by now: it is found by the
# text, the level and the prompt, never by who wrote it. A model whose texts are not to be
# taken again is named here, and only then are they written again.
DISCARDED_ADAPTERS: frozenset[str] = frozenset()


def written_by(ai_id) -> str | None:
    """The model that wrote an answer: the run's own, or the one whose answer it took."""

    model = None
    for _ in range(8):
        row = (
            AIRun.objects.filter(pk=ai_id)
            .values_list("model_configuration__model", "request_payload__reused_from")
            .first()
        )
        if row is None:
            break
        model, ai_id = row
        if not ai_id:
            break
    return model


def _paid_answer(
    source_edition,
    identity: str,
    source: dict,
    processor_version: str,
    *,
    prompt_name: str,
    writer=None,
):
    """A paid answer to the same text at the same level under this source, or None.

    Looked for among the source's own pilots and probes and every adaptation made from it,
    whichever model wrote it (``DISCARDED_ADAPTERS`` apart). Answers recorded before the text
    identity was kept are compared by their text. ``writer`` names the one model whose
    answers are taken, for a text a person asked to have written afresh (``queue_pilot``).

    The source's editions and the prompt's versions are named as lists of ids, so the
    database opens the stored requests of this book's adaptations and of nothing else.
    Asked as "the call's edition, or that edition's source" it could use neither index, and
    read the stored request of every call of every book: nine seconds and three processors
    for each passage about to be written (production, 26 December 2026). ``prompt_name`` is
    the one prompt that writes under ``processor_version``.
    """

    family = [
        source_edition.id,
        *Edition.objects.filter(source_edition=source_edition).values_list("id", flat=True),
    ]
    prompts = list(PromptTemplate.objects.filter(name=prompt_name).values_list("id", flat=True))
    paid = (
        AIRun.objects.filter(
            edition_id__in=family,
            prompt_template_id__in=prompts,
            status=AIRun.Status.SUCCEEDED,
        )
        .filter(request_payload__processor_version=processor_version)
        .exclude(model_configuration__model__in=DISCARDED_ADAPTERS)
    )
    same_text = paid.filter(request_payload__text_hash=identity).order_by("-created_at")
    for ai in same_text if writer else same_text[:3]:
        if writer and written_by(ai.id) != writer:
            continue
        if _answers(ai, source):
            return ai
    legacy = paid.filter(
        request_payload__text_hash__isnull=True,
        request_payload__source__target_level=source["target_level"],
    ).select_related("prompt_template", "pipeline_run")
    for ai in legacy.order_by("-created_at").iterator():
        run = ai.pipeline_run
        same = text_identity(
            ai.request_payload["source"],
            processor_version=processor_version,
            prompt_version=ai.prompt_template.version,
            feedback=(run.summary.get("editorial_feedback", "") if run else ""),
        )
        if same == identity and writer in (None, written_by(ai.id)) and _answers(ai, source):
            return ai
    return None


# How many blocks the adapter may not touch (headings, verse, empty blocks) are put back as
# the source has them when it touched them all the same, in one window. What such a block
# must say is known, so the rest of a window of up to a hundred paragraphs is not thrown away
# for it. An answer that touched more has not kept to its task, and is refused as before.
RESTORED_PROTECTED = 3
# What a window's run says first when the adapter lost or reordered block ids. A book asks such
# a window again over its halves, and knows it by these words (``book_adaptation.PASSAGE_ERRORS``).
BLOCK_ID_ERROR = "Adaptation must preserve all source block IDs"
# What it says when the answer holds none of the passage's prose and says why: the model
# declined it. It is told by the answer's shape, since the reason comes in any language.
REFUSED = "The writer refused the passage"
EMPTY = "Empty adapted block"
PROTECTED_CHANGED = "Protected block changed"
UNREADABLE = "The answer does not have the form that was asked for"
OTHER_LANGUAGE = "Generated prose did not validate as"
# The failures that are about this passage and this answer, not about a plan, the network or
# the code: a smaller passage or another writer may do better (``book_adaptation._collect``).
PASSAGE_ERRORS = (
    REFUSED,
    BLOCK_ID_ERROR,
    EMPTY,
    PROTECTED_CHANGED,
    UNREADABLE,
    OTHER_LANGUAGE,
)
# Those the same writer is not asked about again while there is another. A model that declines
# also answers in words outside the form, or with no paragraph at all, which reads as
# ``UNREADABLE``.
ANOTHER_WRITER = (REFUSED, UNREADABLE, PROTECTED_CHANGED)


def _refused(result, source) -> bool:
    prose = {
        block["block_id"]
        for block in source["blocks"]
        if block["text"].strip()
        and block["type"] != "heading"
        and block["type"] not in ContentBlock.PROTECTED_VERSE
    }
    # a note where a paragraph belongs is the same refusal, of that paragraph
    originals = {block["block_id"]: block["text"] for block in source["blocks"]}
    if any(
        note_in_place(b.text, originals[b.block_id]) for b in result.blocks if b.block_id in prose
    ):
        return True
    if not prose or any(b.text.strip() for b in result.blocks if b.block_id in prose):
        return False
    # an answer that is only cut short gives no reason, and is asked over its halves
    reasons = [*result.review_notes, *(b.reason for b in result.blocks if b.block_id in prose)]
    return any(reason.strip() for reason in reasons)


def validate_result(result, source):
    if _refused(result, source):
        raise ValueError(f"{REFUSED}.")
    if [b.block_id for b in result.blocks] != [b["block_id"] for b in source["blocks"]]:
        raise ValueError(f"{BLOCK_ID_ERROR} and their order.")
    warnings = list(result.review_notes)
    restored = 0
    for block, original in zip(result.blocks, source["blocks"], strict=True):
        protected = (
            not original["text"].strip()
            or original["type"] == "heading"
            or original["type"] in ContentBlock.PROTECTED_VERSE
        )
        if protected and block.text != original["text"]:
            restored += 1
            if restored > RESTORED_PROTECTED:
                raise ValueError(f"{PROTECTED_CHANGED}: {block.block_id}")
            block.text = original["text"]
            warnings.append(
                f"{block.block_id}: the adapter changed a block it may not touch; "
                "the source's text was put back."
            )
        unchanged = block.text == original["text"]
        if (block.decision == "kept") != unchanged:
            warnings.append(
                f"{block.block_id}: corrected model keep/adapt label from exact text comparison."
            )
        block.decision = "kept" if unchanged else "adapted"
        if original["text"].strip() and not block.text.strip():
            raise ValueError(f"{EMPTY}: {block.block_id}")
        if not unchanged and not block.reason.strip():
            warnings.append(
                f"{block.block_id}: model omitted the change reason; inspect this edit."
            )
        if not unchanged and _letters(block.text) == _letters(original["text"]):
            warnings.append(
                f"{block.block_id}: only punctuation, spacing or case changed; gratuitous edit."
            )
        if unchanged:
            block.reason = ""
        ratio = len(block.text) / max(1, len(original["text"]))
        if not unchanged and not 0.65 <= ratio <= 1.5:
            warnings.append(
                f"{block.block_id}: length ratio {ratio:.2f}; check for loss or additions."
            )
    return warnings


def validate_language(result, source):
    """Changed text only: kept blocks are the source, whatever language its quotations use."""
    validate_rewritten_language(
        [
            block.text
            for block, original in zip(result.blocks, source["blocks"], strict=True)
            if block.text != original["text"]
        ],
        source["language"],
    )


def run_pilot(run_id, *, provider=None):
    """Write the chapter or the paragraphs a pilot was queued for; ``StillRunning`` where
    another worker writes them now.

    The claim keeps two deliveries from paying twice. While it is written the run says it
    lives, so one that fell silent has lost its worker and is taken up again
    (``watch.take_back``), a few times at most. Until 26 December 2026 it stayed "running"
    until the two-hour sweep, and the book it belongs to failed on it at every start.
    """

    take_back(run_id)
    claimed = PipelineRun.objects.filter(pk=run_id, status=PipelineRun.Status.QUEUED).update(
        status=PipelineRun.Status.RUNNING,
        started_at=timezone.now(),
        updated_at=timezone.now(),
        progress=10,
    )
    if not claimed:
        if PipelineRun.objects.filter(pk=run_id, status=PipelineRun.Status.RUNNING).exists():
            raise StillRunning("The writing of a chapter")
        return
    with heartbeat(run_id):
        _write_pilot(run_id, provider)


def _write_pilot(run_id, provider) -> None:
    run = PipelineRun.objects.get(pk=run_id)
    ai = AIRun.objects.get(pk=run.summary["ai_run_id"])
    source = ai.request_payload["source"]
    source_edition_id = run.summary.get("source_edition_id", run.edition_id)
    block_ids = run.summary.get("block_ids")
    try:
        chapter = Chapter.objects.select_related("edition__work").get(
            pk=source["chapter_id"], edition_id=source_edition_id
        )
        if (
            digest(source_snapshot(chapter, block_ids, target_level=source["target_level"]))
            != run.summary["source_hash"]
        ):
            raise ValueError("Source changed before generation. Queue a new pilot.")
        ai.status = AIRun.Status.SUBMITTED
        ai.started_at = timezone.now()
        ai.save(update_fields=["status", "started_at", "updated_at"])
        response = ai.response_payload.get("raw")
        if response is None:
            configuration = ai.model_configuration
            response = (
                provider
                or gateway.provider(
                    Seat(configuration.provider, configuration.model), job="level_adaptation"
                )
            ).respond(ai.request_payload["body"])
            record_response(ai.id, response)
        ai.refresh_from_db()
        if not ai.edition_id:
            raise ValueError("Source removed during generation.")
        if response.get("status") != "completed":
            raise ValueError(
                "Provider did not complete the chapter; partial output is not accepted."
            )
        try:
            result = ChapterAdaptation.model_validate_json(response_output_text(response))
        except ValidationError:
            raise ValueError(f"{UNREADABLE}.") from None
        # The model's words in the spelling of the book they adapt, before the keep-or-adapt
        # comparison and before a judge or an audit reads them: a block the model only
        # respelled comes out kept. The paid answer stays as it was given.
        respelled = respell_written(
            result.blocks,
            {block["block_id"]: block["text"] for block in source["blocks"]},
            chapter.edition,
            source["language"],
        )
        warnings = validate_result(result, source)
        validate_language(result, source)
        with transaction.atomic():
            book_lock.take(run.edition_id)
            Edition.objects.select_for_update(no_key=True).get(pk=run.edition_id)
            chapter = Chapter.objects.select_related("edition__work").get(
                pk=source["chapter_id"], edition_id=source_edition_id
            )
            if (
                digest(source_snapshot(chapter, block_ids, target_level=source["target_level"]))
                != run.summary["source_hash"]
            ):
                raise ValueError(
                    "Source changed during generation. Result retained only in AI history."
                )
            ai = AIRun.objects.select_for_update(no_key=True).get(pk=ai.id)
            ai.response_payload = {
                **ai.response_payload,
                "adaptation": result.model_dump(),
                "warnings": warnings,
                **({"respelled_blocks": respelled} if respelled else {}),
            }
            ai.status = AIRun.Status.SUCCEEDED
            ai.error = ""
            ai.finished_at = timezone.now()
            ai.save(
                update_fields=["response_payload", "status", "error", "finished_at", "updated_at"]
            )
            run.status = PipelineRun.Status.SUCCEEDED
            run.progress = 100
            run.finished_at = timezone.now()
            run.summary = {
                **run.summary,
                "kept": sum(b.decision == "kept" for b in result.blocks),
                "blocks": len(result.blocks),
                "review_required": True,
            }
            run.save()
    except Exception as error:
        from almonium_studio.spending.spend import record_failed_call

        record_failed_call(
            ai.id,
            error,
            provider=ai.model_configuration.provider,
            model=ai.model_configuration.model,
        )
        # Never save stale in-memory payloads here: removal must stay scrubbed.
        AIRun.objects.filter(pk=ai.id).update(
            status=AIRun.Status.FAILED,
            error=recorded_error(error, ValueError),
            finished_at=timezone.now(),
        )
        PipelineRun.objects.filter(pk=run_id).update(
            status=PipelineRun.Status.FAILED,
            # a used-up allowance is the plan's state, named so the production can tell it
            # from a failure of the book; other errors may carry book text and are typed only
            error=(
                str(error)[:1000]
                if isinstance(error, (ValueError, AllowanceUsedUp, NetworkDown))
                else type(error).__name__
            ),
            finished_at=timezone.now(),
        )
        raise


def record_response(ai_id, response):
    usage = response.get("usage") or {}
    inputs = usage.get("input_tokens", 0)
    cached = (usage.get("input_tokens_details") or {}).get("cached_tokens", 0)
    outputs = usage.get("output_tokens", 0)
    # Lock the ledger, not the network call. Purge may have scrubbed it in flight.
    with transaction.atomic():
        ai = (
            AIRun.objects.select_related("model_configuration")
            .select_for_update(of=("self",), no_key=True)
            .get(pk=ai_id)
        )
        configuration = ai.model_configuration
        if response.get(gateway.SERVED_BY_API) and configuration.provider != "openai":
            # a small call the plan refused went to the API: its dollars are the API's
            configuration = ai.model_configuration = gateway.api_configuration(configuration)
            ai.save(update_fields=["model_configuration", "updated_at"])
        ai.add_attempt_usage(
            input_tokens=inputs,
            cached_input_tokens=cached,
            output_tokens=outputs,
            reasoning_tokens=(usage.get("output_tokens_details") or {}).get("reasoning_tokens", 0),
            # a plan call costs the share of the plan it used; an API call the quality table
            estimated_cost_usd=gateway.cost(
                Seat(configuration.provider, configuration.model),
                input_tokens=inputs,
                cached_input_tokens=cached,
                output_tokens=outputs,
                api_table=TRANSLATION_MODEL_PRICING["quality"],
                response=response,
            ),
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


def _letters(text):
    return re.sub(r"[\W_]+", "", text).casefold()


def word_diff(original, adapted):
    """Word-level diff as (source segments, target segments) of {op, text} for the review page."""
    a = _DIFF_TOKEN.findall(original)
    b = _DIFF_TOKEN.findall(adapted)
    source, target = [], []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if i2 > i1:
            _append_segment(source, "equal" if op == "equal" else "delete", "".join(a[i1:i2]))
        if j2 > j1:
            _append_segment(target, "equal" if op == "equal" else "insert", "".join(b[j1:j2]))
    return source, target


def change_diff(before, after, *, context=120):
    """One word-level diff of a correction, as {op, text} segments in reading order.

    A correction usually touches a few words of a long paragraph, so a stretch of unchanged
    text longer than twice ``context`` is cut to what surrounds the change.
    """
    a = _DIFF_TOKEN.findall(before)
    b = _DIFF_TOKEN.findall(after)
    segments = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal":
            _append_segment(segments, "equal", "".join(a[i1:i2]))
            continue
        if i2 > i1:
            _append_segment(segments, "delete", "".join(a[i1:i2]))
        if j2 > j1:
            _append_segment(segments, "insert", "".join(b[j1:j2]))
    last = len(segments) - 1
    for index, segment in enumerate(segments):
        text = segment["text"]
        if segment["op"] != "equal" or len(text) <= 2 * context:
            continue
        head = "" if index == 0 else text[:context].rsplit(None, 1)[0] + " "
        tail = "" if index == last else " " + text[-context:].split(None, 1)[-1]
        segment["text"] = f"{head}…{tail}"
    return segments


# Words keep inner apostrophes and hyphens; each punctuation mark is its own token,
# so "mystery;" against "mystery" marks only the semicolon.
_DIFF_TOKEN = re.compile(r"\s+|\w+(?:['’-]\w+)*|[^\w\s]")


def _append_segment(segments, op, text):
    if segments and segments[-1]["op"] == op:
        segments[-1]["text"] += text
    else:
        segments.append({"op": op, "text": text})


def pilot_context(run):
    ai = run.ai_runs.order_by("-created_at").first()
    source = ai.request_payload["source"] if ai else {}
    result = ai.response_payload.get("adaptation", {}) if ai else {}
    chapter = (
        Chapter.objects.select_related("edition__work")
        .filter(
            pk=run.summary["chapter_id"],
            edition_id=run.summary.get("source_edition_id", run.edition_id),
        )
        .first()
    )
    try:
        stale = (
            not chapter
            or digest(
                source_snapshot(
                    chapter,
                    run.summary.get("block_ids"),
                    target_level=source.get("target_level", TARGET_LEVEL),
                )
            )
            != run.summary["source_hash"]
        )
    except ValueError:
        stale = True
    rows = []
    for original, adapted in zip(source.get("blocks", []), result.get("blocks", []), strict=False):
        source_segments, target_segments = word_diff(original["text"], adapted["text"])
        rows.append(
            {
                "source": original,
                "target": adapted,
                "source_segments": source_segments,
                "target_segments": target_segments,
            }
        )
    return {"run": run, "ai": ai, "stale": stale, "rows": rows}
