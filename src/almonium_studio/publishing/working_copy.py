"""Explicit, local file handoff for a book and the answers already bought for it."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import zipfile
from pathlib import Path

from django.db import transaction
from django.db.models import Q

from almonium_studio.catalog import book_lock
from almonium_studio.catalog.models import (
    AIRun,
    AlignmentJudgment,
    Edition,
    ModelConfiguration,
    PipelineRun,
    PromptTemplate,
    Work,
)
from almonium_studio.publishing import promotion, reader_copy

ENTRY = "working-copy.json"
VERSION = 1
MODEL_FIELDS = ("name", "provider", "model", "purpose", "parameters")
PROMPT_FIELDS = ("name", "version", "purpose", "system_prompt", "user_template", "output_schema")
ANSWER_FIELDS = (
    "id",
    "edition_id",
    "pipeline_run_id",
    "model_configuration_id",
    "prompt_template_id",
    "idempotency_key",
    "input_hash",
    "status",
    "request_payload",
    "response_payload",
    "started_at",
    "finished_at",
    "created_at",
    "updated_at",
)
JUDGMENT_FIELDS = (
    "id",
    "identity",
    "processor_version",
    "groups",
    "attempts",
    "ai_run_id",
    "created_at",
    "updated_at",
)


def _assert_idle(ids):
    active_runs = PipelineRun.objects.filter(
        edition_id__in=ids, status__in=(PipelineRun.Status.QUEUED, PipelineRun.Status.RUNNING)
    )
    active_calls = AIRun.objects.filter(
        edition_id__in=ids, status__in=(AIRun.Status.QUEUED, AIRun.Status.SUBMITTED)
    )
    if active_runs.exists() or active_calls.exists():
        raise promotion.PromotionError(
            "Finish the book's queued or running jobs before handing it off."
        )


def _editions(work):
    editions = list(work.editions.select_for_update(no_key=True).order_by("id"))
    by_id = {edition.id: edition for edition in editions}
    if not editions or any(
        edition.source_edition_id and edition.source_edition_id not in by_id for edition in editions
    ):
        raise promotion.PromotionError("A working copy needs the book's complete edition family.")
    for edition in editions:
        reader_copy.can_work(edition)
    return sorted(editions, key=lambda edition: len(promotion.promotion_chain(edition)))


@transaction.atomic
def export_working_copy(slug: str, path: Path) -> int:
    book_lock.take_works(*Work.objects.filter(slug=slug).values_list("pk", flat=True))
    work = (
        Work.objects.select_for_update(no_key=True)
        .filter(slug=slug, visibility=Work.Visibility.PUBLIC)
        .first()
    )
    if work is None:
        raise promotion.PromotionError("Choose a public work to export.")
    editions = _editions(work)
    ids = [edition.id for edition in editions]
    _assert_idle(ids)
    sections = []
    for edition in editions:
        section = promotion._edition_section(edition, working=True)
        section["fingerprint"] = promotion._fingerprint(section)
        sections.append(section)
    manifest = {
        "bundle_schema_version": promotion.BUNDLE_SCHEMA_VERSION,
        "edition_slug": sections[-1]["edition"]["slug"],
        "origin": promotion.origin_label(),
        "editions": sections,
        "works": [promotion._row(work, promotion.WORK_FIELDS, None)],
        "bundle_hash": promotion._fingerprint([section["fingerprint"] for section in sections]),
    }
    answers = list(
        AIRun.objects.filter(edition_id__in=ids, status=AIRun.Status.SUCCEEDED)
        .order_by("id")
        .values(*ANSWER_FIELDS)
    )
    ledger = {
        "version": VERSION,
        "answers": answers,
        "models": list(
            ModelConfiguration.objects.filter(
                id__in={row["model_configuration_id"] for row in answers}
            ).values("id", *MODEL_FIELDS)
        ),
        "prompts": list(
            PromptTemplate.objects.filter(
                id__in={row["prompt_template_id"] for row in answers}
            ).values("id", *PROMPT_FIELDS)
        ),
        "judgments": list(
            AlignmentJudgment.objects.filter(
                ai_run_id__in=[row["id"] for row in answers], groups__isnull=False
            ).values(*JUDGMENT_FIELDS)
        ),
    }
    # Link only a completed file and let the filesystem reject an existing destination.
    with tempfile.NamedTemporaryFile(dir=path.parent) as temporary:
        with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(promotion.MANIFEST_NAME, promotion._canonical(manifest))
            archive.writestr(ENTRY, promotion._canonical(ledger))
            for edition, section in zip(editions, sections, strict=True):
                name = section["edition"]["source_file"]
                if name:
                    with (
                        edition.source_file.open("rb") as source,
                        archive.open(f"sources/{edition.id}/{name}", "w") as member,
                    ):
                        shutil.copyfileobj(source, member)
        temporary.flush()
        os.link(temporary.name, path)
    return len(answers)


def _lookup_rows(model, rows, fields, identity, defaults):
    mapped = {}
    for raw in rows:
        unique = {key: raw[key] for key in identity}
        values = {key: raw[key] for key in fields if key not in identity}
        current, _ = model.objects.get_or_create(**unique, defaults={**values, **defaults})
        if any(getattr(current, key) != value for key, value in values.items()):
            raise promotion.PromotionError(f"The installed {model.__name__} differs for {unique}.")
        mapped[raw["id"]] = current.id
    return mapped


def _import_answers(ledger, editions, run_ids):
    # The code finds its prompts and models by these same names, so a row landed switched off
    # switches the job itself off here: on 22 December 2026 no level could be judged on
    # production after the first hand-off.
    models = _lookup_rows(
        ModelConfiguration, ledger["models"], MODEL_FIELDS, ("name",), {"enabled": True}
    )
    prompts = _lookup_rows(
        PromptTemplate, ledger["prompts"], PROMPT_FIELDS, ("name", "version"), {"active": True}
    )
    new = []
    answer_ids = set()
    for answer in ledger["answers"]:
        raw = promotion._parse(answer)
        if raw["edition_id"] not in editions or raw["status"] != AIRun.Status.SUCCEEDED:
            raise promotion.PromotionError(
                "Every imported answer must be settled and belong to this book."
            )
        if raw["pipeline_run_id"] and raw["pipeline_run_id"] not in run_ids:
            raw["pipeline_run_id"] = None  # a local publication run has no working-copy identity
        try:
            raw["model_configuration_id"] = models[raw["model_configuration_id"]]
            raw["prompt_template_id"] = prompts[raw["prompt_template_id"]]
        except KeyError as error:
            raise promotion.PromotionError(
                "A paid answer is missing its model or prompt."
            ) from error
        identity = Q(pk=raw["id"])
        if raw["idempotency_key"]:
            identity |= Q(idempotency_key=raw["idempotency_key"])
        existing = list(AIRun.objects.select_for_update(no_key=True).filter(identity))
        if existing and (
            len(existing) != 1
            or str(existing[0].id) != raw["id"]
            or existing[0].edition_id != editions[raw["edition_id"]]
            or existing[0].status != AIRun.Status.SUCCEEDED
            or existing[0].request_payload != raw["request_payload"]
            or existing[0].response_payload != raw["response_payload"]
        ):
            raise promotion.PromotionError(
                "An installed AI answer conflicts with this working copy."
            )
        if not existing:
            new.append({**raw, "imported_answer": True})
        answer_ids.add(raw["id"])
    promotion._upsert(AIRun, new, [*ANSWER_FIELDS, "imported_answer"])
    judgments = []
    for row in ledger["judgments"]:
        if row["ai_run_id"] not in answer_ids:
            raise promotion.PromotionError("An alignment judgment is missing its paid answer.")
        existing = AlignmentJudgment.objects.filter(identity=row["identity"]).first()
        if existing is None:
            judgments.append(promotion._parse(row))
        elif existing.groups != row["groups"]:
            raise promotion.PromotionError(
                "An installed alignment judgment conflicts with this copy."
            )
        elif existing.ai_run_id is None:
            existing.ai_run_id = row["ai_run_id"]
            existing.save(update_fields=["ai_run"])
    promotion._upsert(AlignmentJudgment, judgments, list(JUDGMENT_FIELDS))
    return len(new)


def _words_here(edition) -> list:
    return list(
        edition.blocks.order_by("chapter__sequence", "sequence").values_list("block_id", "text")
    )


def _words_in(section) -> list:
    chapters = {row["id"]: row["sequence"] for row in section["chapters"]}
    rows = sorted(section["blocks"], key=lambda row: (chapters[row["chapter_id"]], row["sequence"]))
    return [(row["block_id"], row["text"]) for row in rows]


@transaction.atomic
def import_working_copy(path: Path, *, replace_text: bool = False) -> dict:
    """Restore a book's working archive over the reading copies kept here.

    A reading copy whose words differ from the archive's is not replaced unless
    ``replace_text`` says so: the copy here may be the one that was corrected since, and the
    archive would put the old text back in front of its readers.
    """

    with path.open("rb") as stream:
        manifest, archive = promotion._read_manifest(stream, working=True)
        try:
            ledger = json.loads(archive.read(ENTRY))
        except (ValueError, KeyError) as error:
            raise promotion.PromotionError("The working-copy ledger is invalid.") from error
        if ledger.get("version") != VERSION or len(manifest["works"]) != 1:
            raise promotion.PromotionError("This build cannot read that working-copy archive.")
        work_row = manifest["works"][0]
        book_lock.take_works(work_row["id"])
        list(Work.objects.select_for_update(no_key=True).filter(pk=work_row["id"]))
        sections = {section["edition"]["id"]: section for section in manifest["editions"]}
        if not sections or any(
            section["edition"]["work_id"] != work_row["id"] for section in sections.values()
        ):
            raise promotion.PromotionError("A working archive must contain one book's editions.")
        _assert_idle(sections)
        for edition in (
            Edition.objects.select_for_update(no_key=True).filter(id__in=sections).order_by("id")
        ):
            if edition.reader_supplements is not None:
                if not replace_text and _words_here(edition) != _words_in(
                    sections[str(edition.id)]
                ):
                    raise promotion.PromotionError(
                        f"{edition.slug} reads differently here than in the archive, and the "
                        "import would replace its text. Levels and translations are made from "
                        "the copy here as it is; pass --replace-text only if the archive's "
                        "text is the one to keep."
                    )
                continue
            previous = promotion._edition_section(edition, working=True)
            if promotion.edition_content_fingerprint(
                previous
            ) != promotion.edition_content_fingerprint(sections[str(edition.id)]) and (
                not edition.promoted_from or edition.ai_runs.filter(imported_answer=False).exists()
            ):
                raise promotion.PromotionError(
                    f"{edition.slug} already has independent working data."
                )
        result = promotion.import_bundle(stream, working=True)
        editions = {
            str(value): value
            for value in Edition.objects.filter(pk__in=sections).values_list("pk", flat=True)
        }
        run_ids = {row["id"] for section in sections.values() for row in section["pipeline_runs"]}
        result["answers_imported"] = _import_answers(ledger, editions, run_ids)
    return result
