"""Generate a parallel edition by translating a canonical edition block for block.

This is the alignment backbone. Because the model echoes each stable block id,
every generated block inherits the canonical ``align_group`` of its source, so a
parallel edition is aligned by construction: no embedding pass, no adjudication,
and no review queue. Inferred alignment (``ai_alignment``) remains available for
the exceptional case of two independently imported texts.
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections import Counter
from datetime import timedelta
from decimal import Decimal
from typing import Any

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from almonium_studio.ai import gateway
from almonium_studio.ai.cli_calls import AllowanceUsedUp, NetworkDown
from almonium_studio.ai.output_language import (
    reads_as,
    set_in_capitals,
    validate_output_language,
)
from almonium_studio.ai.seats import Seat
from almonium_studio.ai.second_writer import SPLIT_DEPTH, UNWRITTEN, note_in_place, with_second
from almonium_studio.ai.translation import (
    TRANSLATION_OUTPUT_SCHEMA,
    TRANSLATION_SYSTEM_PROMPT,
    TRANSLATION_USER_TEMPLATE,
    ChapterTranslation,
    TranslatedBlock,
    render_source_block,
    straight_apostrophes,
)
from almonium_studio.catalog.front_matter import source_role
from almonium_studio.catalog.models import (
    AIRun,
    Chapter,
    ContentBlock,
    Edition,
    ModelConfiguration,
    PromptTemplate,
    QAWarning,
)
from almonium_studio.ingest import mark_rows
from almonium_studio.jobs import handover
from almonium_studio.jobs.side_by_side import side_by_side
from almonium_studio.languages import LANGUAGES
from almonium_studio.spellings.spelling import respell_written, writer_note

PROMPT_NAME = "literary-block-translation"
PROMPT_VERSION = 1
# What a passage its writer refused is said to have failed of.
DECLINED = "the writer refused it"


class LeftOut(ValueError):
    """An answer sound in everything but the paragraphs it holds a note in place of
    (``second_writer.note_in_place``): those are another writer's, and the rest stands."""

    def __init__(self, block_ids: list[str]):
        super().__init__(f"Blocks hold a note in place of their translation: {block_ids}")
        self.block_ids = block_ids


# Characters of prose from which a passage's language is checked by itself.
LANGUAGE_TOLD_AT = 400
# The line of the user prompt the paragraphs stand under (``TRANSLATION_USER_TEMPLATE``).
SOURCE_BLOCKS_HEADING = "SOURCE BLOCKS"

LOW_CONFIDENCE_WARNING = "translation_low_confidence"
LENGTH_RATIO_WARNING = "translation_length_ratio"
STRUCTURE_WARNING = "translation_structure"

BLOCK_CONFIDENCE_FLOOR = 0.70
CHAPTER_LENGTH_MIN_RATIO = 0.60
CHAPTER_LENGTH_MAX_RATIO = 1.60

# Tiers deliberately exclude gpt-5.6-sol: on a blind chapter comparison it chose
# anachronistic register ("bougie" for a period candle), repeated an adverb the
# source did not repeat, and emitted more output tokens than either alternative.
TRANSLATION_MODEL_PRICING = {
    "draft": {"input": "0.20", "cached_input": "0.02", "output": "1.20"},
    "quality": {"input": "2.00", "cached_input": "0.20", "output": "12.00"},
}

# A tier names who translates. "quality" and "draft" name a model (the stronger and the
# cheaper), which ai/gateway.py runs on the owner's plan where this environment has one and on
# the API elsewhere; the API's Batch service is used only on the API. "subscription", "codex"
# and "antigravity" name a plan and its model outright, for the owner's machine. Only the model
# tiers are offered to the product's API and priced in TRANSLATION_MODEL_PRICING.
SUBSCRIPTION_TIER = "subscription"
CODEX_TIER = "codex"
ANTIGRAVITY_TIER = "antigravity"
PLAN_TIERS = {
    SUBSCRIPTION_TIER: {"provider": "claude-code", "model_setting": "CLAUDE_CODE_MODEL"},
    CODEX_TIER: {"provider": "codex", "model_setting": "CODEX_TRANSLATION_MODEL"},
    ANTIGRAVITY_TIER: {
        "provider": "antigravity",
        "model_setting": "ANTIGRAVITY_TRANSLATION_MODEL",
    },
}


def tier_seat(tier: str) -> Seat:
    """Who translates for a tier here."""

    if tier in PLAN_TIERS:
        plan = PLAN_TIERS[tier]
        return Seat(plan["provider"], getattr(settings, plan["model_setting"]))
    if tier == "draft":
        return gateway.route(settings.OPENAI_TRANSLATION_DRAFT_MODEL)
    if tier == "quality":
        return gateway.route(settings.OPENAI_TRANSLATION_QUALITY_MODEL)
    raise ValueError(f"Unknown translation tier: {tier}")


logger = logging.getLogger(__name__)

LANGUAGE_NAMES = {language.code: language.name for language in LANGUAGES}

REGISTER_CHOICES = Edition.LiteraryRegister.choices


# A direct translation call silent this long was left by a worker that died.
DIRECT_RUN_STALL = timedelta(minutes=45)


def language_name(code: str) -> str:
    return LANGUAGE_NAMES.get(code, code)


def _configuration(tier: str) -> tuple[ModelConfiguration, PromptTemplate]:
    seat = tier_seat(tier)
    model = seat.model
    # the names past runs were saved under: a plan tier's, and a model tier's on the API
    if tier == ANTIGRAVITY_TIER:
        # this plan serves several models that translate, and a run keeps the one it began on
        name = f"{seat.provider}-translation-{model}-v1"
    elif tier in PLAN_TIERS:
        name = f"{seat.provider}-translation-v1"
    elif seat.provider == "openai":
        name = f"openai-translation-{tier}-v1"
    else:
        name = f"{seat.provider}-translation-{tier}-v1"
    configuration, _ = ModelConfiguration.objects.get_or_create(
        name=name,
        defaults={
            "provider": seat.provider,
            "model": model,
            "purpose": "literary_translation",
            "parameters": {
                "reasoning_effort": "medium",
                "batch_discount": 0.5 if gateway.batches(seat) else 0,
                **(
                    {"pricing_per_million": TRANSLATION_MODEL_PRICING[tier]}
                    if seat.provider == "openai"
                    else {}
                ),
            },
        },
    )
    if configuration.model != model:
        # The row keeps the model its runs were written with. Until 24 December 2026 it was
        # given the tier's new model, and every translation written before read as written
        # by it: November's, by gpt-6.1-sol, as by gpt-6.2-astra.
        configuration = _writer_configuration(seat.provider, model, configuration)
    prompt, _ = PromptTemplate.objects.get_or_create(
        name=PROMPT_NAME,
        version=PROMPT_VERSION,
        defaults={
            "purpose": "literary_translation",
            "system_prompt": TRANSLATION_SYSTEM_PROMPT,
            "user_template": TRANSLATION_USER_TEMPLATE,
            "output_schema": TRANSLATION_OUTPUT_SCHEMA,
            "active": True,
        },
    )
    return configuration, prompt


def _writer_configuration(
    provider: str, model: str, like: ModelConfiguration
) -> ModelConfiguration:
    """The row of the translations ``model`` wrote, where that is not the row's own model."""

    if (like.provider, like.model) == (provider, model):
        return like
    configuration, _ = ModelConfiguration.objects.get_or_create(
        name=f"{provider}-translation-{model}-v1"[:120],
        defaults={
            "provider": provider,
            "model": model,
            "purpose": like.purpose,
            "parameters": like.parameters,
        },
    )
    return configuration


def _unique_slug(base: str) -> str:
    slug = base
    suffix = 2
    while Edition.objects.filter(slug=slug).exists():
        slug = f"{base}-{suffix}"
        suffix += 1
    return slug


@transaction.atomic
def create_parallel_translation(
    *,
    source_edition: Edition,
    target_language: str,
    register: str,
    tier: str,
) -> Edition:
    """Create the empty parallel edition that a translation batch will fill."""

    if not source_edition.is_canonical:
        raise ValueError("Only a canonical edition can seed a parallel translation")
    if target_language == source_edition.language:
        raise ValueError("The target language must differ from the source language")
    if not source_edition.blocks.exists():
        raise ValueError("The canonical edition has no normalized blocks yet")
    if tier not in TRANSLATION_MODEL_PRICING and tier not in PLAN_TIERS:
        raise ValueError(f"Unknown translation tier: {tier}")
    if register not in {value for value, _ in REGISTER_CHOICES}:
        raise ValueError(f"Unknown register: {register}")

    work = source_edition.work
    edition = Edition.objects.create(
        slug=_unique_slug(f"{work.slug}-{target_language}-parallel"),
        work=work,
        source_edition=source_edition,
        title=source_edition.work.title,
        author=source_edition.author,
        language=target_language,
        edition_type=Edition.EditionType.MACHINE_TRANSLATION,
        parallel_role=Edition.ParallelRole.PARALLEL,
        literary_register=register,
        status=Edition.Status.PROCESSING,
    )
    return edition


def _response_request(
    model: str,
    system_prompt: str,
    user_prompt: str,
    custom_id: str,
    *,
    schema_name: str = "chapter_translation",
    schema: dict[str, Any] = TRANSLATION_OUTPUT_SCHEMA,
) -> dict[str, Any]:
    return {
        "custom_id": custom_id,
        "method": "POST",
        "url": "/v1/responses",
        "body": {
            "model": model,
            "instructions": system_prompt,
            "input": user_prompt,
            "reasoning": {"effort": "medium"},
            "text": {
                "format": {
                    "type": "json_schema",
                    "name": schema_name,
                    "strict": True,
                    "schema": schema,
                }
            },
            "store": False,
        },
    }


def _register_of(edition: Edition) -> str:
    if edition.literary_register not in Edition.LiteraryRegister.values:
        raise ValueError("Choose a literary register before starting or retrying translation.")
    return edition.literary_register


# A chapter a model translated stands when the translation is carried on by another model:
# what was asked is the same, and the chapter names who wrote it (``written_by``). Until
# 25 December 2026 the model's name was part of what a chapter was found by, so a translation
# started again under another model was written again from its first chapter. A model whose
# chapters are not to be kept is named here, and only then are they written again.
DISCARDED_TRANSLATORS: frozenset[str] = frozenset()


def _chapter_request(prompt_version: int, system_prompt: str, rows) -> str:
    """What was asked for one chapter, whichever run asks it, whichever model it asks and
    whatever the chapter is numbered or called: the paragraphs as they stand, and the prompt
    with all that is written into it (the work, the register, the two languages, the writer's
    note)."""

    asked = [prompt_version, system_prompt, [render_source_block(row) for row in rows]]
    return hashlib.sha256(json.dumps(asked, ensure_ascii=False).encode()).hexdigest()


def _shown_to_the_translator(rows) -> list:
    """A chapter's blocks without its rows of marks (``ingest/mark_rows.py``).

    ``* * *`` or a row of dashes has no words to translate, so the model is not shown it and
    the row is copied into the translation as it stands (``_copy_mark_rows``). The chapter is
    still found by all of its blocks (``_chapter_request``, the manifest's ``block_ids``): a
    chapter paid for when the rows were sent is the same chapter, and is not asked again.
    """

    return [row for row in rows if not mark_rows.kind_of(row.block_type, row.text)] or list(rows)


def _copy_mark_rows(
    translation: ChapterTranslation, expected: list[str], source_edition: Edition
) -> None:
    """Put the rows of marks the translator was not shown into its answer, where the source
    has them. An answer that holds them already, from before 25 December 2026, is left as it
    came, and so is one that lacks anything else: the check that follows refuses it."""

    returned = {block.block_id for block in translation.blocks}
    missing = [block_id for block_id in expected if block_id not in returned]
    if not missing:
        return
    marks = {
        block_id: text
        for block_id, block_type, text in source_edition.blocks.filter(
            block_id__in=missing
        ).values_list("block_id", "block_type", "text")
        if mark_rows.kind_of(block_type, text)
    }
    if not marks:
        return
    answered = iter(translation.blocks)
    blocks = []
    for block_id in expected:
        if block_id in marks:
            blocks.append(
                TranslatedBlock(
                    block_id=block_id,
                    text=marks[block_id],
                    sentence_count_changed=False,
                    confidence=1,
                    note="",
                )
            )
        elif (block := next(answered, None)) is not None:
            blocks.append(block)
    translation.blocks = [*blocks, *answered]


def _chapters_to_translate(source: Edition) -> list[tuple[Chapter, list[ContentBlock]]]:
    """The source's chapters that hold words, each with its blocks: one request apiece."""

    asked = []
    for chapter in source.chapters.order_by("sequence"):
        rows = list(chapter.blocks.exclude(text="").order_by("sequence"))
        if rows:
            asked.append((chapter, rows))
    return asked


def _system_prompt(prompt_template: PromptTemplate, edition: Edition, register: str) -> str:
    source = edition.source_edition
    year = source.work.publication_year
    system_prompt = prompt_template.system_prompt.format(
        source_language_name=language_name(source.language),
        target_language_name=language_name(edition.language),
        work_title=source.work.title,
        author=source.author,
        year_clause=f", published {year}" if year else "",
        register=register,
    )
    if note := writer_note(source, edition.language):
        # which English, German or Portuguese to write; no part of the saved prompt
        system_prompt += "\n\n" + note
    return system_prompt


def _manifest_entry(
    chapter: Chapter,
    rows: list[ContentBlock],
    prompt_template: PromptTemplate,
    system_prompt: str,
) -> dict[str, Any]:
    return {
        "source_chapter_id": str(chapter.id),
        "chapter_sequence": chapter.sequence,
        "chapter_title": chapter.title,
        "block_ids": [block.block_id for block in rows],
        "source_chars": sum(len(block.text) for block in rows),
        "request": _chapter_request(prompt_template.version, system_prompt, rows),
    }


def _prepare_translation_run(
    edition_id: str, *, tier: str
) -> AIRun | tuple[AIRun, list[dict[str, Any]]]:
    """Build one request per source chapter and the AIRun that records them.

    Returns a finished AIRun when an identical run already succeeded or is in
    flight, otherwise the run plus the requests to execute.
    """

    edition = Edition.objects.select_related("source_edition", "work").get(id=edition_id)
    source = edition.source_edition
    if source is None:
        raise ValueError("A parallel edition requires a canonical source edition")
    if edition.parallel_role != Edition.ParallelRole.PARALLEL:
        raise ValueError("Only a parallel edition can be filled by translation")

    chapters = _chapters_to_translate(source)
    if not chapters:
        raise ValueError("The canonical edition has no translatable blocks")

    register = _register_of(edition)
    configuration, prompt_template = _configuration(tier)
    digest_payload = {
        "source_sha256": source.source_sha256,
        "model": configuration.model,
        "prompt_version": prompt_template.version,
        "register": register,
        "target_language": edition.language,
        "blocks": [
            [block.block_id, block.updated_at.isoformat()] for _, rows in chapters for block in rows
        ],
    }
    input_hash = hashlib.sha256(json.dumps(digest_payload, sort_keys=True).encode()).hexdigest()
    idempotency_key = f"{edition.id}:{input_hash}:openai-translate:{tier}:v{PROMPT_VERSION}"
    ai_run, created = AIRun.objects.get_or_create(
        idempotency_key=idempotency_key,
        defaults={
            "edition": edition,
            "model_configuration": configuration,
            "prompt_template": prompt_template,
            "input_hash": input_hash,
        },
    )
    if not created and ai_run.status == AIRun.Status.SUCCEEDED:
        return ai_run
    # A Batch run has work in flight at the provider worth protecting. A direct run that is
    # "submitted" is being made by another worker right now, unless nothing has touched it for
    # longer than a chapter takes: only then was its worker lost and may it be made again.
    if not created and ai_run.status == AIRun.Status.SUBMITTED:
        direct = (ai_run.request_payload or {}).get("execution") == "direct"
        if not direct or ai_run.updated_at > timezone.now() - DIRECT_RUN_STALL:
            return ai_run

    system_prompt = _system_prompt(prompt_template, edition, register)
    requests = []
    manifest = {}
    for chapter, rows in chapters:
        custom_id = f"chapter-{chapter.sequence}"
        user_prompt = prompt_template.user_template.format(
            chapter_sequence=chapter.sequence,
            chapter_title_clause=f" · {chapter.title}" if chapter.title else "",
            source_language=source.language,
            target_language=edition.language,
            source_blocks="\n".join(
                render_source_block(block) for block in _shown_to_the_translator(rows)
            ),
        )
        requests.append(
            _response_request(configuration.model, system_prompt, user_prompt, custom_id)
        )
        manifest[custom_id] = _manifest_entry(chapter, rows, prompt_template, system_prompt)

    ai_run.status = AIRun.Status.QUEUED
    ai_run.started_at = timezone.now()
    ai_run.error = ""
    ai_run.request_payload = {
        "tier": tier,
        "register": register,
        "request_count": len(requests),
        "manifest": manifest,
    }
    ai_run.save(update_fields=["status", "started_at", "error", "request_payload", "updated_at"])
    return ai_run, requests


def submit_translation_batch(edition_id: str, *, tier: str = "quality") -> AIRun:
    """Submit the translation through the Batch API (cheapest, up to 24 hours)."""

    if not gateway.batches(tier_seat(tier)):
        raise ValueError("Only the API has a Batch service; translate this tier directly.")
    prepared = _prepare_translation_run(edition_id, tier=tier)
    if isinstance(prepared, AIRun):
        return prepared
    ai_run, requests = prepared
    edition = ai_run.edition
    try:
        batch = gateway.batch().submit(
            requests,
            metadata={
                "edition_id": str(edition.id),
                "ai_run_id": str(ai_run.id),
                "purpose": "translation",
            },
        )
    except Exception as error:
        ai_run.status = AIRun.Status.FAILED
        ai_run.error = str(error)[:10000]
        ai_run.finished_at = timezone.now()
        ai_run.save(update_fields=["status", "error", "finished_at", "updated_at"])
        raise
    ai_run.status = AIRun.Status.SUBMITTED
    ai_run.provider_request_id = batch.id
    ai_run.request_payload = {**ai_run.request_payload, "execution": "batch"}
    ai_run.response_payload = {"batch_status": batch.status, "input_file_id": batch.input_file_id}
    ai_run.save(
        update_fields=[
            "status",
            "provider_request_id",
            "request_payload",
            "response_payload",
            "updated_at",
        ]
    )
    return ai_run


def _output_text(body: dict[str, Any]) -> str:
    for item in body.get("output", []):
        if item.get("type") != "message":
            continue
        for content in item.get("content", []):
            if content.get("type") == "output_text":
                return content["text"]
    raise ValueError("OpenAI response contained no output text")


def _validate_chapter(
    translation: ChapterTranslation,
    chapter_manifest: dict[str, Any],
    *,
    source_edition: Edition | None = None,
    target_language: str | None = None,
) -> None:
    expected = chapter_manifest["block_ids"]
    if source_edition is not None:
        _copy_mark_rows(translation, expected, source_edition)
    returned = [block.block_id for block in translation.blocks]
    if returned != expected:
        missing = sorted(set(expected) - set(returned))
        extra = sorted(set(returned) - set(expected))
        if missing or extra:
            raise ValueError(
                f"Translated blocks do not match the source: missing={missing} extra={extra}"
            )
        raise ValueError("Translated blocks must preserve the source block order")
    empty = [block.block_id for block in translation.blocks if not block.text.strip()]
    if empty:
        raise ValueError(f"Translated blocks must not be empty: {empty}")
    if source_edition is None:
        return
    source = {
        block.block_id: block for block in source_edition.blocks.filter(block_id__in=expected)
    }
    if target_language is not None:
        # A title page, dedication or notes page is names, places and dates that read the
        # same in every language: Der Schimmelreiter's and Pinocchio's publisher lines came
        # back unchanged and were refused as copied, and Marianela's title page read as Latin
        # at 0.998. The matter around the story keeps only the structural checks.
        role = (
            source_edition.chapters.filter(sequence=chapter_manifest["chapter_sequence"])
            .values_list("analysis_role", flat=True)
            .first()
        )
        story = role in (None, Chapter.AnalysisRole.BODY)
        prose = []
        for block in translation.blocks:
            original = source[block.block_id]
            if original.block_type in {
                ContentBlock.BlockType.HEADING,
                ContentBlock.BlockType.SEPARATOR,
            }:
                continue
            # a block set in capitals is a name or a label, the same in both languages; a block
            # not written in the source language (Byron's epigraphs in Le Rouge et le Noir, an
            # Italian aria in Quincas Borba, an English poem quoted in Jenny, Saknussemm's
            # runes) is carried over as it stands: 9 of 13 books held on 2 December 2026
            # had been refused for that, in every language they were translated into
            if (
                story
                and sum(char.isalpha() for char in block.text) >= 40
                and block.text.strip() == original.text.strip()
                and not set_in_capitals(block.text)
                and reads_as(original.text, source_edition.language)
            ):
                raise ValueError(f"Block {block.block_id} was copied in the source language")
            prose.append(block.text)
        # A chapter made of a single short caption cannot be identified reliably.
        if story and sum(char.isalpha() for text in prose for char in text) >= 40:
            validate_output_language(
                prose, target_language, source_language=source_edition.language
            )
    # last, so that an answer refused for this is one with nothing else against it
    left_out = [
        block.block_id
        for block in translation.blocks
        if note_in_place(block.text, source[block.block_id].text)
    ]
    if left_out:
        raise LeftOut(left_out)


def _estimated_cost(
    seat: Seat,
    tier: str,
    input_tokens: int,
    cached_input_tokens: int,
    output_tokens: int,
    *,
    discounted: bool,
) -> Decimal:
    return gateway.cost(
        seat,
        input_tokens=input_tokens,
        cached_input_tokens=cached_input_tokens,
        output_tokens=output_tokens,
        api_table=TRANSLATION_MODEL_PRICING.get(tier),
        batch=discounted,
    )


def _materialize_chapter(
    edition: Edition,
    translation: ChapterTranslation,
    chapter_manifest: dict[str, Any],
    *,
    model: str,
    models: dict[str, str] | None = None,
    ai_run: AIRun | None = None,
) -> dict[str, Any]:
    """Persist one translated chapter, inheriting canonical block groups. ``models`` names
    the writer of each block another model than the chapter's wrote."""

    source_blocks = {
        block.block_id: block
        for block in ContentBlock.objects.filter(
            edition=edition.source_edition,
            block_id__in=chapter_manifest["block_ids"],
        )
    }
    for block in translation.blocks:
        block.text = straight_apostrophes(block.text)
    # Our English is held to one spelling as it is written down, before anything is computed
    # from it; a block carried over as the source has it (a quoted English poem) is not ours.
    respell_written(
        translation.blocks,
        {block_id: block.text for block_id, block in source_blocks.items()},
        edition.source_edition,
        edition.language,
    )
    translated_chars = sum(len(block.text) for block in translation.blocks)
    source_chars = chapter_manifest["source_chars"] or 1
    ratio = translated_chars / source_chars

    heading = next(
        (
            block
            for block in translation.blocks
            if source_blocks[block.block_id].block_type == ContentBlock.BlockType.HEADING
        ),
        None,
    )
    chapter = Chapter.objects.create(
        edition=edition,
        sequence=chapter_manifest["chapter_sequence"],
        title=(heading.text if heading else chapter_manifest["chapter_title"])[:500],
        analysis_role=source_role(edition, chapter_manifest["chapter_sequence"]),
    )
    rows = []
    for translated in translation.blocks:
        source_block = source_blocks[translated.block_id]
        rows.append(
            ContentBlock(
                edition=edition,
                chapter=chapter,
                block_id=source_block.block_id,
                sequence=source_block.sequence,
                block_type=source_block.block_type,
                text=translated.text,
                # The canonical group is the whole point: a parallel edition is
                # aligned by construction, not by inference.
                align_group=source_block.align_group,
                source_ref=f"{edition.source_edition.slug}:{source_block.block_id}",
                attributes={
                    "translation": {
                        **(
                            {
                                "ai_run_id": str(ai_run.id),
                                "prompt_version": ai_run.prompt_template.version,
                            }
                            if ai_run
                            else {}
                        ),
                        "model": (models or {}).get(translated.block_id, model),
                        "confidence": translated.confidence,
                        "sentence_count_changed": translated.sentence_count_changed,
                        **({"note": translated.note} if translated.note.strip() else {}),
                    }
                },
            )
        )
    ContentBlock.objects.bulk_create(rows, batch_size=1000)
    return {
        "chapter_sequence": chapter_manifest["chapter_sequence"],
        "length_ratio": round(ratio, 3),
        "low_confidence_block_ids": [
            block.block_id
            for block in translation.blocks
            if block.confidence < BLOCK_CONFIDENCE_FLOOR
        ],
        "sentence_count_changed": sum(
            1 for block in translation.blocks if block.sentence_count_changed
        ),
        "translated_chars": translated_chars,
        "word_count": sum(len(block.text.split()) for block in translation.blocks),
    }


def _content_hash(edition: Edition) -> str:
    """Hash the materialized text the way adapted editions are hashed.

    A generated edition has no uploaded file, so its ``source_sha256`` is the
    digest of its own blocks: publication and every derived artifact key on it.
    """

    rows = [[block.block_id, block.text] for block in edition.blocks.all()]
    return hashlib.sha256(json.dumps(rows, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _record_chapter_warnings(edition: Edition, summary: dict[str, Any]) -> int:
    """Emit reviewable QA for one translated chapter; return actionable count."""

    actionable = 0
    sequence = summary["chapter_sequence"]
    ratio = summary["length_ratio"]
    if not CHAPTER_LENGTH_MIN_RATIO <= ratio <= CHAPTER_LENGTH_MAX_RATIO:
        QAWarning.objects.update_or_create(
            edition=edition,
            code=LENGTH_RATIO_WARNING,
            source_ref=f"chapter:{sequence}",
            resolved_at=None,
            defaults={
                "severity": QAWarning.Severity.WARNING,
                "message": (
                    f"Chapter {sequence} translated to {ratio:.0%} of the source length, "
                    f"outside the {CHAPTER_LENGTH_MIN_RATIO:.0%}-{CHAPTER_LENGTH_MAX_RATIO:.0%} "
                    "band. Check for truncation or runaway generation."
                ),
            },
        )
        actionable += 1
    low_confidence = summary["low_confidence_block_ids"]
    if low_confidence:
        QAWarning.objects.update_or_create(
            edition=edition,
            code=LOW_CONFIDENCE_WARNING,
            source_ref=f"chapter:{sequence}",
            resolved_at=None,
            defaults={
                "severity": QAWarning.Severity.WARNING,
                "message": (
                    f"Chapter {sequence} has {len(low_confidence)} block(s) the translator "
                    f"reported below {BLOCK_CONFIDENCE_FLOOR:.0%} confidence: "
                    f"{', '.join(low_confidence[:10])}"
                ),
            },
        )
        actionable += 1
    if summary["sentence_count_changed"]:
        QAWarning.objects.update_or_create(
            edition=edition,
            code=LOW_CONFIDENCE_WARNING,
            source_ref=f"chapter:{sequence}:sentences",
            resolved_at=None,
            defaults={
                "severity": QAWarning.Severity.INFO,
                "message": (
                    f"Chapter {sequence}: {summary['sentence_count_changed']} block(s) changed "
                    "sentence count. Sentence-level pairing inside those blocks is approximate."
                ),
            },
        )
    return actionable


def _count(ai_run: AIRun, lines, *, discounted: bool) -> None:
    """Add what these answers cost to the run, each at the price of the model that gave it.
    The caller saves ``USAGE_FIELDS``."""

    by_writer: dict[Seat, list] = {}
    own = ai_run.model_configuration
    for line in lines:
        writer = line.get("written_by") or {"provider": own.provider, "model": own.model}
        by_writer.setdefault(Seat(writer["provider"], writer["model"]), []).append(line)
    for seat, theirs in by_writer.items():
        _count_one_writer(ai_run, seat, theirs, discounted=discounted)


def _count_one_writer(ai_run: AIRun, seat: Seat, lines, *, discounted: bool) -> None:
    input_tokens = cached_tokens = output_tokens = reasoning_tokens = 0
    for line in lines:
        usage = ((line.get("response") or {}).get("body") or {}).get("usage") or {}
        input_tokens += usage.get("input_tokens", 0)
        output_tokens += usage.get("output_tokens", 0)
        cached_tokens += (usage.get("input_tokens_details") or {}).get("cached_tokens", 0)
        reasoning_tokens += (usage.get("output_tokens_details") or {}).get("reasoning_tokens", 0)
    ai_run.add_attempt_usage(
        input_tokens=input_tokens,
        cached_input_tokens=cached_tokens,
        output_tokens=output_tokens,
        reasoning_tokens=reasoning_tokens,
        estimated_cost_usd=_estimated_cost(
            seat,
            ai_run.request_payload["tier"],
            input_tokens,
            cached_tokens,
            output_tokens,
            discounted=discounted,
        ),
    )


def _leave_to_the_next_worker(ai_run: AIRun) -> None:
    """Give up an attempt whose worker was told to finish, with the chapters it has.

    The run is not ended, so nothing is counted yet and its chapters keep their tokens, as
    those of an attempt whose worker stopped do. It goes back to "queued": the job sent to
    another worker takes it at once and not after ``DIRECT_RUN_STALL``, and the production
    sees a translation that is being written and counts no start.
    """

    AIRun.objects.filter(id=ai_run.id, status=AIRun.Status.SUBMITTED).update(
        status=AIRun.Status.QUEUED, updated_at=timezone.now()
    )


def _wait_for_the_plan(ai_run: AIRun, refusal: Exception) -> None:
    """End an attempt a plan or the network cut short, with the refusal's own words.

    The run is failed as any attempt that reached its end: the chapters it has are counted
    now and kept without their tokens, so the next start asks only for the rest. Its error is
    what the plan said ("Allowance used up ...", "Network unreachable ..."), which is how a
    production knows to wait and count nothing against the book (``production._refusal``).
    No chapter is named as refused and the edition is not failed: nothing was wrong with it.
    """

    with transaction.atomic():
        run = (
            AIRun.objects.select_for_update(no_key=True)
            .select_related("model_configuration")
            .get(id=ai_run.id)
        )
        lines = (run.response_payload or {}).get("direct_lines") or {}
        passages = (run.response_payload or {}).get("passages") or {}
        _count(run, [*lines.values(), *passages.values()], discounted=False)
        run.status = AIRun.Status.FAILED
        run.error = str(refusal)[:10000]
        run.finished_at = timezone.now()
        run.response_payload = {
            **run.response_payload,
            "direct_lines": {custom_id: _without_usage(line) for custom_id, line in lines.items()},
            "passages": {key: _without_usage(line) for key, line in passages.items()},
        }
        run.save(
            update_fields=[
                "status",
                "error",
                *AIRun.USAGE_FIELDS,
                "response_payload",
                "finished_at",
                "updated_at",
            ]
        )


def complete_translation_batch(
    ai_run: AIRun, output_lines: list[dict[str, Any]], *, discounted: bool = True
) -> dict[str, Any]:
    with transaction.atomic():
        locked_run = (
            AIRun.objects.select_for_update(no_key=True)
            .select_related("model_configuration")
            .get(id=ai_run.id)
        )
        if locked_run.status == AIRun.Status.SUCCEEDED:
            return locked_run.response_payload.get("summary", {})
        summary, failure = _complete_translation_batch_locked(
            locked_run, output_lines, discounted=discounted
        )
    # Raise only after the transaction committed, so the recorded failure and its
    # token accounting survive; raising inside would roll both back.
    if failure:
        raise ValueError(failure)
    return summary


def _complete_translation_batch_locked(
    ai_run: AIRun, output_lines: list[dict[str, Any]], *, discounted: bool = True
) -> tuple[dict[str, Any], str]:
    manifest = ai_run.request_payload["manifest"]
    model = ai_run.model_configuration.model
    edition = Edition.objects.select_related("source_edition", "work").get(id=ai_run.edition_id)

    validated: dict[str, ChapterTranslation] = {}
    # a chapter taken from another run names the model that wrote it (``_paid_before``)
    writers: dict[str, str] = {}
    block_writers: dict[str, dict[str, str]] = {}
    invalid: dict[str, str] = {}
    seen: set[str] = set()

    for line in output_lines:
        custom_id = line["custom_id"]
        if custom_id not in manifest:
            raise ValueError(f"Unknown Batch custom_id: {custom_id}")
        if custom_id in seen:
            raise ValueError(f"Duplicate Batch custom_id: {custom_id}")
        seen.add(custom_id)
        response = line.get("response") or {}
        body = response.get("body") or {}
        try:
            if line.get("unwritten"):
                raise ValueError(line["unwritten"])
            if response.get("status_code") != 200:
                raise ValueError(f"Batch request failed with HTTP {response.get('status_code')}")
            translation = ChapterTranslation.model_validate_json(_output_text(body))
            _validate_chapter(
                translation,
                manifest[custom_id],
                source_edition=edition.source_edition,
                target_language=edition.language,
            )
        except ValueError as error:
            invalid[custom_id] = str(error)[:2000]
            continue
        validated[custom_id] = translation
        writers[custom_id] = (line.get("written_by") or {}).get("model") or model
        # the paragraphs of the chapter its first writer wrote (``_by_the_second_writer``)
        first = line.get("kept_from_first") or {}
        theirs = (first.get("written_by") or {}).get("model") or model
        block_writers[custom_id] = dict.fromkeys(first.get("block_ids") or [], theirs)

    for custom_id in sorted(set(manifest) - seen):
        invalid[custom_id] = "Batch output omitted this request"

    passages = (ai_run.response_payload or {}).get("passages") or {}
    _count(ai_run, [*output_lines, *passages.values()], discounted=discounted)
    ai_run.finished_at = timezone.now()

    # A partially translated book is not a book. Refuse to materialize one.
    if invalid:
        ai_run.status = AIRun.Status.FAILED
        ai_run.error = json.dumps(invalid, ensure_ascii=False)[:10000]
        ai_run.response_payload = {**ai_run.response_payload, "invalid_outputs": invalid}
        # The chapters kept for the next attempt have been counted now, and are kept without
        # their tokens: a kept chapter carries tokens only until they are added to the run.
        if kept := ai_run.response_payload.get("direct_lines"):
            ai_run.response_payload["direct_lines"] = {
                custom_id: _without_usage(line) for custom_id, line in kept.items()
            }
        if passages:
            ai_run.response_payload["passages"] = {
                key: _without_usage(line) for key, line in passages.items()
            }
        ai_run.save(
            update_fields=[
                "status",
                "error",
                "input_tokens",
                "cached_input_tokens",
                "output_tokens",
                "reasoning_tokens",
                "estimated_cost_usd",
                "response_payload",
                "finished_at",
                "updated_at",
            ]
        )
        Edition.objects.filter(id=edition.id).update(
            status=Edition.Status.FAILED, updated_at=timezone.now()
        )
        return {}, f"{len(invalid)} chapter translation(s) were unusable"

    chapter_summaries = []
    with transaction.atomic():
        edition.chapters.all().delete()
        edition.warnings.filter(
            code__in=[LOW_CONFIDENCE_WARNING, LENGTH_RATIO_WARNING, STRUCTURE_WARNING]
        ).delete()
        for custom_id in sorted(validated, key=lambda key: manifest[key]["chapter_sequence"]):
            chapter_summaries.append(
                _materialize_chapter(
                    edition,
                    validated[custom_id],
                    manifest[custom_id],
                    model=writers[custom_id],
                    models=block_writers[custom_id],
                    ai_run=ai_run,
                )
            )
        actionable = sum(_record_chapter_warnings(edition, item) for item in chapter_summaries)
        edition.source_sha256 = _content_hash(edition)
        edition.word_count = sum(item["word_count"] for item in chapter_summaries)
        # written is not checked: the editors' reading and its corrections make it ready
        # (production.check_translation), as the gates do for a level
        edition.status = Edition.Status.REVIEW
        edition.save(update_fields=["source_sha256", "word_count", "status", "updated_at"])
        # The text is in its language; now its name, blurb and contents follow.
        # Its reading level is judged once the corrections are in (production._corrections).
        transaction.on_commit(lambda: _queue_metadata_translation(edition.id))

    summary = {
        "chapters": len(chapter_summaries),
        "blocks": sum(len(item["low_confidence_block_ids"]) for item in chapter_summaries),
        "actionable_warnings": actionable,
        "word_count": edition.word_count,
        "chapter_summaries": chapter_summaries,
    }
    ai_run.status = AIRun.Status.SUCCEEDED
    ai_run.response_payload = {
        **ai_run.response_payload,
        "batch_status": "completed",
        "summary": summary,
    }
    ai_run.save(
        update_fields=[
            "status",
            "input_tokens",
            "cached_input_tokens",
            "output_tokens",
            "reasoning_tokens",
            "estimated_cost_usd",
            "response_payload",
            "finished_at",
            "updated_at",
        ]
    )
    return summary, ""


def _queue_metadata_translation(edition_id) -> None:
    from almonium_studio.translations.metadata_translation import queue_metadata_translation

    try:
        queue_metadata_translation(str(edition_id))
    except ValueError:
        # Recorded on the edition as a review item when the run itself fails;
        # here it only means there is no key or nothing to translate from.
        logger.info("Metadata translation not queued for %s", edition_id, exc_info=True)


def last_translation_tier(edition: Edition) -> str:
    """Recover the tier a previous translation attempt used, for retries."""

    run = (
        AIRun.objects.filter(
            edition=edition,
            prompt_template__name=PROMPT_NAME,
        )
        .order_by("-created_at")
        .first()
    )
    tier = (run.request_payload or {}).get("tier") if run else None
    return tier if tier in TRANSLATION_MODEL_PRICING else "quality"


def last_translation_mode(edition: Edition) -> str:
    """Recover how a previous attempt was executed, for retries."""

    run = (
        AIRun.objects.filter(edition=edition, prompt_template__name=PROMPT_NAME)
        .order_by("-created_at")
        .first()
    )
    execution = (run.request_payload or {}).get("execution") if run else None
    return "batch" if execution == "batch" else "direct"


def run_translation_inline(edition_id: str, *, tier: str = "quality", provider=None) -> AIRun:
    """Translate without the Batch API, using direct calls.

    Same requests, same validation, same QA gates. It forfeits the 50% Batch
    discount but finishes in minutes and does not depend on the Batch service.
    A plan tier runs the same requests through the Claude Code or the Codex CLI.
    """

    prepared = _prepare_translation_run(edition_id, tier=tier)
    if isinstance(prepared, AIRun):
        return prepared
    ai_run, requests = prepared
    manifest = ai_run.request_payload["manifest"]
    edition = Edition.objects.select_related("source_edition").get(id=ai_run.edition_id)
    # Chapters an earlier attempt at this same translation got back usable are kept: a
    # translation that failed on one chapter, or whose worker died, is not paid for twice.
    # An attempt that reached its end counted its tokens then and took them off the chapters
    # it kept; one that did not reach its end counted nothing, and its chapters still carry
    # theirs. Until 24 December 2026 this asked whether the run had failed, after preparing
    # the run had already marked it queued, so every restart added the whole book's tokens
    # again: Buddenbrooks stood in the ledger at eleven times what was paid.
    kept = {
        custom_id: line
        for custom_id, line in ((ai_run.response_payload or {}).get("direct_lines") or {}).items()
        if custom_id in manifest and _usable(line, manifest, edition)
    }
    # and so are the chapters another run of this translation was paid for: a run is named by
    # the whole source, so one page cleaned out of a book used to cost every chapter again
    kept.update(_paid_before(ai_run, manifest, edition, set(manifest) - set(kept)))

    ai_run.status = AIRun.Status.SUBMITTED
    ai_run.provider_request_id = f"direct:{ai_run.id}"
    ai_run.request_payload = {**ai_run.request_payload, "execution": "direct"}
    # what was asked past a chapter its writer would not write (``_by_the_second_writer``)
    passages = dict((ai_run.response_payload or {}).get("passages") or {})
    ai_run.response_payload = {
        "batch_status": "direct",
        "direct_lines": kept,
        "passages": passages,
    }
    ai_run.save(
        update_fields=[
            "status",
            "provider_request_id",
            "request_payload",
            "response_payload",
            "updated_at",
        ]
    )

    # a retry resumes on the provider the run began on, so its spending stays on one ledger
    seat = Seat(ai_run.model_configuration.provider, ai_run.model_configuration.model)
    seats = with_second(seat)
    second = seats[1] if len(seats) > 1 else None

    # a chapter this writer has given up on is the second writer's, in this attempt and the next
    def given_up(custom_id: str) -> bool:
        return second is not None and _first_key(manifest[custom_id]) in passages

    callers = {
        each: provider or gateway.provider(each, job="literary_translation") for each in seats
    }
    todo = [
        request
        for request in requests
        if request["custom_id"] not in kept and not given_up(request["custom_id"])
    ]
    lines = dict(kept)

    def keep(line: dict[str, Any]) -> None:
        lines[line["custom_id"]] = line
        ai_run.response_payload = {**ai_run.response_payload, "direct_lines": lines}
        ai_run.save(update_fields=["response_payload", "updated_at"])

    def keep_passage(key: str, line: dict[str, Any]) -> None:
        passages[key] = line
        ai_run.response_payload = {**ai_run.response_payload, "passages": passages}
        ai_run.save(update_fields=["response_payload", "updated_at"])

    # A plan that refused, or a network that is down, is no answer about a chapter: the calls
    # still in flight are waited for and kept, no further one is made (``side_by_side``), and
    # the run waits.
    # Until 24 December 2026 it was written down as a chapter that failed with "HTTP 502",
    # which refused the translation and counted a start against the book: 42 of November's
    # 77 refused translations. A worker told to finish at a release (jobs/handover.py) does
    # the same: the chapters in flight are waited for and kept, no further one is asked for,
    # and the translation is left to the worker the job is sent to, which asks only for the
    # rest.
    def ask(request: dict[str, Any], writer: Seat = seat) -> dict[str, Any]:
        return gateway.direct_line(callers[writer], request)

    def keep_again(_, line: dict[str, Any]) -> None:
        keep(_with_usage_of(line, lines[line["custom_id"]]))

    # Threads only make provider calls; every database write happens on this thread, and
    # each chapter is saved as it arrives.
    try:
        side_by_side(ask, todo, lambda _, line: keep(line))
        # One unusable chapter fails the whole translation. A chapter that came back unusable
        # is asked for once more by itself, unless the writer declined it and there is another.
        again = [
            r
            for r in todo
            if not _usable(lines[r["custom_id"]], manifest, edition)
            and not (second and _declined(lines[r["custom_id"]], manifest, edition))
        ]
        side_by_side(ask, again, keep_again, proven=True)
        if second:
            for request in requests:
                custom_id = request["custom_id"]
                if custom_id in lines and not _usable(lines[custom_id], manifest, edition):
                    # out of the chapters and in among the passages, where it is still counted
                    keep_passage(_first_key(manifest[custom_id]), lines.pop(custom_id))
            _by_the_second_writer(
                [request for request in requests if request["custom_id"] not in lines],
                manifest,
                edition,
                second,
                passages,
                first_writer=seat,
                ask=lambda request: ask(request, second),
                keep=keep,
                keep_passage=keep_passage,
            )
    except (AllowanceUsedUp, NetworkDown) as refusal:
        _wait_for_the_plan(ai_run, refusal)
        raise
    except handover.HandedOver:
        _leave_to_the_next_worker(ai_run)
        raise
    complete_translation_batch(
        ai_run, [lines[request["custom_id"]] for request in requests], discounted=False
    )
    # the chapters are the edition's blocks now; their copies here have done their work
    done = AIRun.objects.select_related("model_configuration").get(id=ai_run.id)
    if done.status == AIRun.Status.SUCCEEDED and "direct_lines" in (done.response_payload or {}):
        done.response_payload = {
            key: value
            for key, value in done.response_payload.items()
            if key not in ("direct_lines", "passages")
        }
        # the run is the translation's record of who wrote it: where most chapters came from
        # another model's run, it names that model, and each block names its own
        own = done.model_configuration
        written = Counter(
            (
                (_most_by(line) or {}).get("provider") or own.provider,
                (_most_by(line) or {}).get("model") or own.model,
            )
            for line in lines.values()
        )
        provider_name, model = written.most_common(1)[0][0]
        done.model_configuration = _writer_configuration(provider_name, model, own)
        done.save(update_fields=["response_payload", "model_configuration", "updated_at"])
    return ai_run


def _most_by(line: dict[str, Any]) -> dict[str, Any] | None:
    """Who wrote the chapter: its first writer still, where the second wrote only the
    paragraphs the first had left a note in place of."""

    return (line.get("kept_from_first") or {}).get("written_by") or line.get("written_by")


def _first_key(entry: dict[str, Any]) -> str:
    """Where the first writer's unusable answer about a chapter is kept."""

    return f"{entry['request'][:16]}:first"


def _declined(line: dict[str, Any], manifest: dict[str, Any], edition: Edition) -> bool:
    """Whether the writer refused the chapter, rather than answering it badly.

    GPT sent back the headings of Die Verwandlung's three chapters and nothing else, each with
    a note that a content filter had stopped it. It is told by that shape, since the note comes
    in any language: no prose, and a reason given. An answer outside the form is one too, and
    so is one that holds a note where a paragraph belongs (``second_writer.note_in_place``).
    """

    response = line.get("response") or {}
    if response.get("status_code") != 200:
        return False
    try:
        blocks = ChapterTranslation.model_validate_json(_output_text(response["body"])).blocks
    except ValueError:
        return True
    originals = dict(
        edition.source_edition.blocks.filter(block_id__in=manifest[line["custom_id"]]["block_ids"])
        .exclude(block_type__in=[ContentBlock.BlockType.HEADING, ContentBlock.BlockType.SEPARATOR])
        .values_list("block_id", "text")
    )
    if any(note_in_place(b.text, originals[b.block_id]) for b in blocks if b.block_id in originals):
        return True
    if not originals or any(b.text.strip() for b in blocks if b.block_id in originals):
        return False
    return any(block.note.strip() for block in blocks)


def _written_but_for_notes(
    line: dict[str, Any] | None, entry: dict[str, Any], edition: Edition
) -> tuple[dict[str, dict], list[str]] | None:
    """What the first writer wrote of a chapter and the paragraphs it left a note in place of,
    where that is all there is against its answer. Otherwise None: the chapter is written anew.
    """

    response = (line or {}).get("response") or {}
    if response.get("status_code") != 200:
        return None
    try:
        answer = ChapterTranslation.model_validate_json(_output_text(response["body"]))
        _validate_chapter(
            answer, entry, source_edition=edition.source_edition, target_language=edition.language
        )
    except LeftOut as left:
        stands = {b.block_id: b.model_dump() for b in answer.blocks}
        return {b: stands[b] for b in stands if b not in left.block_ids}, left.block_ids
    except ValueError:
        return None
    return None


def _by_the_second_writer(
    requests: list[dict[str, Any]],
    manifest: dict[str, Any],
    edition: Edition,
    writer: Seat,
    passages: dict[str, Any],
    *,
    first_writer: Seat,
    ask,
    keep,
    keep_passage,
) -> None:
    """Have the chapters the first writer would not or could not write written by the other.

    Each is asked for whole, and where that fails over its halves: down to the paragraph when
    the writer declines, ``SPLIT_DEPTH`` times when the answer is mangled or late. Every answer
    is kept as it arrives, so a translation started again asks only for what it lacks. A
    chapter with a passage nobody would write is kept as unwritten, and names it.

    A chapter the first writer wrote but for a note in place of some paragraphs keeps what it
    wrote: only those paragraphs are asked for, each run of them as one passage.
    """

    by_id = {request["custom_id"]: request for request in requests}
    rows = {
        custom_id: {
            row.block_id: row
            for row in edition.source_edition.blocks.filter(
                block_id__in=manifest[custom_id]["block_ids"]
            )
        }
        for custom_id in by_id
    }
    said = {"provider": writer.provider, "model": writer.model}
    written: dict[str, dict[str, dict]] = {custom_id: {} for custom_id in by_id}
    unwritten: dict[str, list[str]] = {}

    def key(custom_id: str, block_ids: list[str]) -> str:
        name = f"{writer.provider}:{writer.model}:{block_ids[0]}:{len(block_ids)}"
        return f"{manifest[custom_id]['request'][:16]}:{name}"

    def entry(custom_id: str, block_ids: list[str]) -> dict[str, Any]:
        return {**manifest[custom_id], "block_ids": block_ids}

    def failure(custom_id: str, block_ids: list[str], line: dict[str, Any]) -> str | None:
        """Why the passage is not written, or None with its paragraphs taken."""

        response = line.get("response") or {}
        if response.get("status_code") != 200:
            return str((response.get("body") or {}).get("error") or "no answer")
        if _declined(line, {custom_id: entry(custom_id, block_ids)}, edition):
            return DECLINED
        try:
            answer = ChapterTranslation.model_validate_json(_output_text(response["body"]))
            # the language of a line or two cannot be told; the whole chapter's is, at the end
            chars = sum(len(rows[custom_id][block_id].text) for block_id in block_ids)
            whole = block_ids == manifest[custom_id]["block_ids"]
            _validate_chapter(
                answer,
                entry(custom_id, block_ids),
                source_edition=edition.source_edition,
                target_language=edition.language if whole or chars >= LANGUAGE_TOLD_AT else None,
            )
        except ValueError as error:
            return str(error)
        written[custom_id].update({block.block_id: block.model_dump() for block in answer.blocks})
        return None

    def splits(block_ids: list[str], depth: int, why: str) -> bool:
        return len(block_ids) > 1 and (why == DECLINED or depth < SPLIT_DEPTH)

    def to_ask(custom_id: str, block_ids: list[str], depth: int) -> bool:
        """A failed answer with halves is answered through them; one with none is asked for
        again by the next start."""

        known = passages.get(key(custom_id, block_ids))
        why = known and failure(custom_id, block_ids, known)
        return known is None or bool(why and not splits(block_ids, depth, why))

    def ask_passage(passage: tuple[str, list[str], int]) -> dict[str, Any]:
        custom_id, block_ids, _ = passage
        passage_rows = [rows[custom_id][block_id] for block_id in block_ids]
        return ask(_passage_request(by_id[custom_id], passage_rows, writer))

    def take(passage: tuple[str, list[str], int], line: dict[str, Any]) -> None:
        name = key(*passage[:2])
        if name in passages:
            line = _with_usage_of(line, passages[name])
        keep_passage(name, {**line, "written_by": said})

    pending: list[tuple[str, list[str], int]] = []
    kept_from_first: dict[str, dict[str, Any]] = {}
    for custom_id in by_id:
        block_ids = manifest[custom_id]["block_ids"]
        first = passages.get(_first_key(manifest[custom_id]))
        stands = _written_but_for_notes(first, manifest[custom_id], edition)
        if stands is None:
            pending.append((custom_id, block_ids, 0))
            continue
        written[custom_id].update(stands[0])
        kept_from_first[custom_id] = {
            "block_ids": [b for b in block_ids if b in stands[0]],
            "written_by": (first or {}).get("written_by")
            or {"provider": first_writer.provider, "model": first_writer.model},
        }
        run: list[str] = []
        for block_id in block_ids:
            if block_id in stands[1]:
                run.append(block_id)
            elif run:
                pending.append((custom_id, run, 0))
                run = []
        if run:
            pending.append((custom_id, run, 0))
    while pending:
        # a plan that refuses ends the attempt here, and the caller makes the translation wait
        side_by_side(ask_passage, [p for p in pending if to_ask(*p)], take)
        following = []
        for custom_id, block_ids, depth in pending:
            why = failure(custom_id, block_ids, passages[key(custom_id, block_ids)])
            if why is None:
                continue
            if splits(block_ids, depth, why):
                half = len(block_ids) // 2
                following += [
                    (custom_id, block_ids[:half], depth + 1),
                    (custom_id, block_ids[half:], depth + 1),
                ]
            else:
                unwritten.setdefault(custom_id, []).append(f"{', '.join(block_ids)}: {why}")
        pending = following

    for custom_id in by_id:
        line = {"custom_id": custom_id, "written_by": said}
        if custom_id in kept_from_first:
            line["kept_from_first"] = kept_from_first[custom_id]
        if custom_id not in unwritten:
            answer = {"blocks": [written[custom_id][b] for b in manifest[custom_id]["block_ids"]]}
            content = [{"type": "output_text", "text": json.dumps(answer, ensure_ascii=False)}]
            # its tokens are on its passages
            body = {"output": [{"type": "message", "content": content}], "usage": {}}
            line["response"] = {"status_code": 200, "body": body}
        else:
            line["unwritten"] = f"{UNWRITTEN} {'; '.join(unwritten[custom_id])}"
        keep(line)


def _passage_request(
    request: dict[str, Any], rows: list[ContentBlock], writer: Seat
) -> dict[str, Any]:
    """The chapter's request for some of its paragraphs, to another writer."""

    body = request["body"]
    before, _, _ = body["input"].partition(SOURCE_BLOCKS_HEADING)
    blocks = "\n".join(render_source_block(row) for row in _shown_to_the_translator(rows))
    asked = f"{before}{SOURCE_BLOCKS_HEADING}\n{blocks}\n"
    return {**request, "body": {**body, "model": writer.model, "input": asked}}


def _paid_before(
    ai_run: AIRun, manifest: dict[str, Any], edition: Edition, wanted: set[str]
) -> dict[str, dict[str, Any]]:
    """The chapters this run still needs that an earlier run of the translation has an answer
    for, found by what was asked and not by which run asked it.

    A chapter is the same request while its paragraphs and the prompt are the same
    (``_chapter_request``), whichever model was asked; its number and title may have changed,
    and the answer is checked as any other before it is taken and names the model that wrote
    it. A model in ``DISCARDED_TRANSLATORS`` is the exception: its chapters are left. A run
    that reached its end has counted its chapters, and they are taken without their tokens;
    one that stopped part way never did, so its chapters bring their tokens along and leave
    none behind. A run another worker is writing at this moment is left alone.
    """

    ours = {manifest[custom_id].get("request"): custom_id for custom_id in wanted}
    ours.pop(None, None)
    if not ours:
        return {}
    found: dict[str, dict[str, Any]] = {}
    earlier = (
        AIRun.objects.filter(edition=edition, prompt_template=ai_run.prompt_template)
        .exclude(pk=ai_run.pk)
        .exclude(status=AIRun.Status.SUCCEEDED)
        .select_related("model_configuration")
        .order_by("-created_at")
    )
    for run in earlier:
        lines = (run.response_payload or {}).get("direct_lines") or {}
        theirs = (run.request_payload or {}).get("manifest") or {}
        counted = run.status == AIRun.Status.FAILED
        if not lines or (not counted and run.updated_at > timezone.now() - DIRECT_RUN_STALL):
            continue
        taken = {}
        for their_id, line in lines.items():
            custom_id = ours.get((theirs.get(their_id) or {}).get("request"))
            if custom_id is None or custom_id in found:
                continue
            answer = {**(_without_usage(line) if counted else line), "custom_id": custom_id}
            if run.model_configuration_id != ai_run.model_configuration_id:
                # a chapter that run took from one before it keeps the name it came with
                answer.setdefault(
                    "written_by",
                    {
                        "provider": run.model_configuration.provider,
                        "model": run.model_configuration.model,
                    },
                )
            if answer.get("written_by", {}).get("model") in DISCARDED_TRANSLATORS:
                continue
            if _usable(answer, manifest, edition):
                found[custom_id] = answer
                taken[their_id] = _without_usage(line)
        if taken and not counted:
            run.response_payload = {**run.response_payload, "direct_lines": {**lines, **taken}}
            run.save(update_fields=["response_payload", "updated_at"])
    return found


def _without_usage(line: dict[str, Any]) -> dict[str, Any]:
    """A kept answer whose tokens an earlier attempt already counted."""

    response = line.get("response") or {}
    body = {**(response.get("body") or {}), "usage": {}}
    return {**line, "response": {**response, "body": body}}


def _usable(line: dict[str, Any], manifest: dict[str, Any], edition: Edition) -> bool:
    """Whether a chapter's answer would pass when the translation is completed."""

    response = line.get("response") or {}
    if response.get("status_code") != 200:
        return False
    try:
        translation = ChapterTranslation.model_validate_json(_output_text(response["body"]))
        _validate_chapter(
            translation,
            manifest[line["custom_id"]],
            source_edition=edition.source_edition,
            target_language=edition.language,
        )
    except ValueError:
        return False
    return True


def _with_usage_of(line: dict[str, Any], first: dict[str, Any]) -> dict[str, Any]:
    """The second answer, carrying the tokens of the first as well: both were paid for."""

    spent = ((first.get("response") or {}).get("body") or {}).get("usage") or {}
    body = (line.get("response") or {}).get("body") or {}
    usage = body.setdefault("usage", {})
    for key in ("input_tokens", "output_tokens"):
        usage[key] = usage.get(key, 0) + spent.get(key, 0)
    for group, key in (
        ("input_tokens_details", "cached_tokens"),
        ("output_tokens_details", "reasoning_tokens"),
    ):
        usage.setdefault(group, {})
        usage[group][key] = (usage[group].get(key) or 0) + ((spent.get(group) or {}).get(key) or 0)
    return line
