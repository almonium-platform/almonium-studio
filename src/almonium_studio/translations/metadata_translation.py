"""Name and describe a parallel translation in its own language.

A block-for-block translation is read beside its source. Its reading demand is
the source's, and no analysis rubric is ever applied to machine-translated
text; what the edition needs of its own is a title page (title, author, blurb)
and the chapter descriptions its readers see in the contents, translated from
the source's. One small direct run does both. Every call is keyed by what it
translates, so a retry or a repeat run costs nothing, and a chapter description
stays current while the source descriptions are unchanged.
"""

from __future__ import annotations

import json
import logging
import time
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from almonium_studio.ai import gateway
from almonium_studio.ai.cli_calls import AllowanceUsedUp, NetworkDown
from almonium_studio.ai.models import kept_as
from almonium_studio.ai.openai_provider import response_output_text
from almonium_studio.ai.output_language import validate_output_language
from almonium_studio.ai.seats import Seat
from almonium_studio.ai.translation import (
    ACCEPTED_TITLE_OUTPUT_SCHEMA,
    ACCEPTED_TITLE_SYSTEM_PROMPT,
    ACCEPTED_TITLE_USER_TEMPLATE,
    CHAPTER_SUMMARY_OUTPUT_SCHEMA,
    CHAPTER_SUMMARY_SYSTEM_PROMPT,
    CHAPTER_SUMMARY_USER_TEMPLATE,
    PUBLISHED_TITLE_OUTPUT_SCHEMA,
    PUBLISHED_TITLE_SYSTEM_PROMPT,
    PUBLISHED_TITLE_USER_TEMPLATE,
    TITLE_PAGE_OUTPUT_SCHEMA,
    TITLE_PAGE_SYSTEM_PROMPT,
    TITLE_PAGE_USER_TEMPLATE,
    AcceptedTitle,
    ChapterSummaryTranslation,
    PublishedTitle,
    TitlePageTranslation,
)
from almonium_studio.catalog.models import (
    AIRun,
    Edition,
    EditionArtifact,
    ModelConfiguration,
    PipelineRun,
    PromptTemplate,
    QAWarning,
)
from almonium_studio.jobs import outbox
from almonium_studio.levels.adaptation import digest, record_response
from almonium_studio.translations import known_titles
from almonium_studio.translations.ai_translation import (
    _configuration,
    _response_request,
    language_name,
    tier_seat,
)

logger = logging.getLogger(__name__)

VERSION = "metadata-translation-v1"
TITLE_PAGE_PROMPT = ("literary-title-page", 2)
CHAPTER_SUMMARY_PROMPT = ("literary-chapter-summary", 1)
# A question of its own, so it is no part of what a title page is keyed by.
ACCEPTED_TITLE_PROMPT = ("literary-accepted-title", 2)
# Asked only where that answer and the library leave the title unclear.
PUBLISHED_TITLE_PROMPT = ("literary-published-title", 1)
# What the run's summary says when nobody could be asked; the timer asks again.
NOT_ANSWERED = "not answered"
TITLE_PAGE_WARNING = "translation_title_page"
KIND = EditionArtifact.Kind.CHAPTER_SUMMARY_TRANSLATION
# How often one chapter's descriptions are asked for in one run: the first time and, when
# the answer fails its check or the call breaks, once more by itself.
CHAPTER_ATTEMPTS = 2
# How long after a run left chapters without their descriptions, or the title without an
# answer, the timer asks for them again.
RETRY_MISSING_AFTER = timedelta(days=1)
# How long after a run was first made the timer goes on asking. A chapter that still has no
# descriptions a week on is not going to get them from one more call a day; the run's
# warning names it, and queueing the edition's metadata by hand asks again.
RETRY_MISSING_FOR = timedelta(days=7)


def _template(name: str, version: int, system_prompt: str, user_template: str, schema: dict):
    template, _ = PromptTemplate.objects.get_or_create(
        name=name,
        version=version,
        defaults={
            "purpose": "literary_translation",
            "system_prompt": system_prompt,
            "user_template": user_template,
            "output_schema": schema,
            "active": True,
        },
    )
    return template


def _templates() -> tuple[PromptTemplate, PromptTemplate]:
    return (
        _template(
            *TITLE_PAGE_PROMPT,
            TITLE_PAGE_SYSTEM_PROMPT,
            TITLE_PAGE_USER_TEMPLATE,
            TITLE_PAGE_OUTPUT_SCHEMA,
        ),
        _template(
            *CHAPTER_SUMMARY_PROMPT,
            CHAPTER_SUMMARY_SYSTEM_PROMPT,
            CHAPTER_SUMMARY_USER_TEMPLATE,
            CHAPTER_SUMMARY_OUTPUT_SCHEMA,
        ),
    )


def _spec(edition: Edition) -> dict:
    configuration, _ = _configuration("quality")
    return {
        "processor": VERSION,
        # by its line (ai/models.kept_as): a title page stands when the line moves
        "model": kept_as(configuration.model),
        "title_page_prompt": f"{TITLE_PAGE_PROMPT[0]} v{TITLE_PAGE_PROMPT[1]}",
        "chapter_summary_prompt": f"{CHAPTER_SUMMARY_PROMPT[0]} v{CHAPTER_SUMMARY_PROMPT[1]}",
        "target_language": edition.language,
    }


def title_page_inputs(edition: Edition) -> dict:
    source = edition.source_edition
    return {
        "title": source.title,
        "author": source.author,
        "description": source.public_description,
    }


def title_page_hash(edition: Edition) -> str:
    """What the title page was translated from; a change means it must be again."""

    return digest([title_page_inputs(edition), _spec(edition)])


def chapter_inputs(edition: Edition) -> list[dict]:
    """The source's current chapter descriptions, matched to this edition's chapters.

    A generated translation mirrors the source chapter by chapter, so the
    sequence pairs them. The chapter and analysis hashes record where the
    summary came from. They don't affect the text being translated.
    """

    from almonium_studio.publishing.public_chapters import chapter_rows

    own = {chapter.sequence: chapter for chapter in edition.chapters.all()}
    inputs = []
    for row in chapter_rows(edition.source_edition):
        chapter = own.get(row["sequence"])
        if chapter is None or not row["descriptions"]:
            continue
        inputs.append(
            {
                "chapter_id": str(chapter.id),
                "source_chapter_id": row["id"],
                "sequence": row["sequence"],
                "title": chapter.title or row["title"],
                "chapter_hash": row["chapter_hash"],
                "analysis_spec_hash": row["analysis_spec_hash"],
                "descriptions": row["descriptions"],
            }
        )
    return inputs


def _chapter_key(edition: Edition, item: dict, spec: dict) -> str:
    return digest(
        [
            item["source_chapter_id"],
            item["descriptions"],
            spec["model"],
            spec["chapter_summary_prompt"],
            edition.language,
        ]
    )


def translated_summaries(
    edition: Edition, *, include_inactive: bool = False
) -> dict[tuple[str, str], EditionArtifact]:
    """Match the same source chapter and its ordered, spoiler-free descriptions."""

    summaries = edition.artifacts.filter(
        kind=KIND,
        processor_version=VERSION,
        payload__language=edition.language,
        payload__complete=True,
    )
    if not include_inactive:
        summaries = summaries.filter(is_current=True)
    return {
        (
            artifact.payload["source_chapter_id"],
            artifact.payload["source_descriptions_hash"],
        ): artifact
        for artifact in summaries.order_by("is_current", "created_at")
    }


def title_page_current(edition: Edition) -> bool:
    """Whether the edition's name and blurb come from its source's current ones.

    A run writes them as soon as the title page has its own answer and says so in its
    summary, whatever becomes of the chapter descriptions after it. A run from before
    24 December 2026 wrote them last, so it counts once it has succeeded.
    """

    return (
        edition.pipeline_runs.filter(
            stage=PipelineRun.Stage.TRANSLATE_METADATA,
            summary__title_page_hash=title_page_hash(edition),
        )
        .filter(Q(status=PipelineRun.Status.SUCCEEDED) | Q(summary__title_page_written=True))
        .exists()
    )


def _plan(edition: Edition) -> dict:
    return {
        "spec": _spec(edition),
        "title_page": title_page_inputs(edition),
        "title_page_hash": title_page_hash(edition),
        "chapters": chapter_inputs(edition),
    }


def _plan_hash(plan: dict) -> str:
    """A new source analysis can leave every translation input unchanged."""
    return digest(
        [
            plan["title_page_hash"],
            [
                (item["chapter_id"], item["source_chapter_id"], item["descriptions"])
                for item in plan["chapters"]
            ],
        ]
    )


@transaction.atomic
def queue_metadata_translation(edition_id: str, *, dispatch: bool = True) -> PipelineRun:
    from almonium_studio.translations.tasks import translate_edition_metadata

    # Lock only this row: source_edition is nullable, and PostgreSQL refuses
    # FOR UPDATE across the outer join a joined fetch would make.
    edition = Edition.objects.select_for_update(of=("self",), no_key=True).get(pk=edition_id)
    if not edition.is_parallel_translation:
        raise ValueError("Only a parallel translation is named and described from its source.")
    if reason := gateway.unavailable(tier_seat("quality")):
        raise ValueError(reason)
    from almonium_studio.publishing.reader_copy import needs_working_copy
    from almonium_studio.translations.reader_translation import queue_reader_notes

    reader_run = queue_reader_notes(edition, dispatch=dispatch)
    if needs_working_copy(edition):
        if reader_run is None:
            raise ValueError(
                "Reader notes are current. The title and contents require a working copy."
            )
        return reader_run
    plan = _plan(edition)
    input_hash = _plan_hash(plan)
    run, _ = PipelineRun.objects.get_or_create(
        idempotency_key=f"{edition.id}:translate-metadata:{input_hash}",
        defaults={
            "edition": edition,
            "stage": PipelineRun.Stage.TRANSLATE_METADATA,
            "processor_version": VERSION,
            "input_hash": input_hash,
            "summary": {
                "title_page_hash": plan["title_page_hash"],
                "chapters_available": len(plan["chapters"]),
            },
        },
    )
    if run.status == PipelineRun.Status.RUNNING:
        return run
    if run.status == PipelineRun.Status.SUCCEEDED:
        # The source may have reverted to an earlier summary since this run finished.
        current = translated_summaries(edition)
        named = edition.title_settled or run.summary.get("title_check") != NOT_ANSWERED
        if named and all(
            (item["source_chapter_id"], digest(item["descriptions"])) in current
            for item in plan["chapters"]
        ):
            return run
    run.status = PipelineRun.Status.QUEUED
    run.error = ""
    run.finished_at = None
    run.save(update_fields=["status", "error", "finished_at", "updated_at"])
    if dispatch:
        outbox.enqueue(translate_edition_metadata, str(run.id))
    return run


def queue_for_translations_of(source: Edition) -> list[PipelineRun]:
    """Queue the run for every parallel translation of ``source`` that has text.

    Called when the source's chapter analysis completes. Only the chapters
    whose descriptions changed need new translations.
    """

    runs = []
    for edition in source.derived_editions.select_related("source_edition", "work").filter(
        parallel_role=Edition.ParallelRole.PARALLEL,
        status__in=[Edition.Status.REVIEW, Edition.Status.READY, Edition.Status.PUBLISHED],
    ):
        if not edition.is_parallel_translation:
            continue
        try:
            runs.append(queue_metadata_translation(str(edition.id)))
        except ValueError:
            logger.info("Metadata translation not queued for %s", edition.slug, exc_info=True)
    return runs


def retry_unanswered() -> list[PipelineRun]:
    """Ask again for what a finished run left out; the timer's pass.

    That is a chapter's descriptions, or the title the work is known under.

    Only the newest run of an edition, only ``RETRY_MISSING_AFTER`` after it finished, and
    for ``RETRY_MISSING_FOR`` after it was first made.
    The run is queued again as it is: the title page and every chapter that has its
    descriptions are found again, and only what is missing is paid for.

    Only where the library is kept, like ``production.check_translations``.
    """

    if not settings.FACTORY_ENABLED or settings.FACTORY_LIVE_FROM:
        return []
    metadata_runs = PipelineRun.objects.filter(
        stage=PipelineRun.Stage.TRANSLATE_METADATA, processor_version=VERSION
    )
    due = metadata_runs.filter(
        Q(summary__has_key="chapters_failed") | Q(summary__title_check=NOT_ANSWERED),
        status=PipelineRun.Status.SUCCEEDED,
        finished_at__lt=timezone.now() - RETRY_MISSING_AFTER,
        created_at__gte=timezone.now() - RETRY_MISSING_FOR,
        edition__status__in=[
            Edition.Status.REVIEW,
            Edition.Status.READY,
            Edition.Status.PUBLISHED,
        ],
        edition__withdrawal_requested_at=None,
    )
    started = []
    for run in due.order_by("finished_at"):
        newest = metadata_runs.filter(edition_id=run.edition_id).order_by("-created_at").first()
        if newest.pk != run.pk:
            continue
        try:
            started.append(queue_metadata_translation(str(run.edition_id)))
        except ValueError:
            logger.info("Metadata translation not queued for %s", run.edition_id, exc_info=True)
    return started


# The provider has answered a bare, empty 404 to a request it completes a
# moment later. Its own client retries 408/409/429 and 5xx; these are ours.
TRANSIENT_STATUSES = {404, 408, 409, 429, 500, 502, 503, 504}
RETRY_DELAYS = (2, 8)


def _respond(provider, body: dict) -> dict:
    for attempt, delay in enumerate((*RETRY_DELAYS, None)):
        try:
            return provider.respond(body)
        except Exception as error:
            status = getattr(error, "status_code", None)
            if delay is None or status not in TRANSIENT_STATUSES:
                raise
            logger.warning("Provider answered HTTP %s; retry %d", status, attempt + 1)
            time.sleep(delay)
    raise AssertionError("unreachable")


def _check_language(edition, result) -> None:
    """Refuse an answer that is not in the edition's language.

    All of it, read together, must read as the edition's language. The source's language is
    named, as it is for the book's text, so a long description judged on its own is refused
    only when it reads as the source, left untranslated. One the detector takes for a third
    language is let through: without the source named, any long description the detector
    takes for another language, a close neighbour of the edition's among them, fails.
    """

    if isinstance(result, (AcceptedTitle, PublishedTitle)):
        return  # a title is too short to tell a language by, and many keep the original's
    validate_output_language(
        result.descriptions
        if isinstance(result, ChapterSummaryTranslation)
        else [result.description],
        edition.language,
        source_language=edition.source_edition.language,
    )


def _call(edition, run, key, configuration, template, body, model_class, provider):
    """One checkpointed direct call: a finished result is reused, never paid for again."""

    ai_run, created = AIRun.objects.get_or_create(
        idempotency_key=key,
        defaults={
            "edition": edition,
            "pipeline_run": run,
            "model_configuration": configuration,
            "prompt_template": template,
            "input_hash": digest(body),
            "request_payload": {"execution": "direct", "body": body},
        },
    )
    if not created and ai_run.status == AIRun.Status.SUCCEEDED:
        result = model_class.model_validate(ai_run.response_payload["result"])
        _check_language(edition, result)
        return ai_run, result
    ai_run.status = AIRun.Status.SUBMITTED
    ai_run.pipeline_run = run
    ai_run.started_at = timezone.now()
    ai_run.error = ""
    ai_run.save(update_fields=["status", "pipeline_run", "started_at", "error", "updated_at"])
    try:
        response = _respond(provider, body)
        record_response(ai_run.id, response)
        if response.get("status") != "completed":
            raise ValueError("Provider did not complete the request.")
        result = model_class.model_validate_json(response_output_text(response))
        _check_language(edition, result)
    except Exception as error:
        AIRun.objects.filter(pk=ai_run.id).update(
            status=AIRun.Status.FAILED,
            error=_describe(error)[:2000],
            finished_at=timezone.now(),
            updated_at=timezone.now(),
        )
        raise
    ai_run.refresh_from_db()
    AIRun.objects.filter(pk=ai_run.id).update(
        status=AIRun.Status.SUCCEEDED,
        response_payload={**ai_run.response_payload, "result": result.model_dump()},
        finished_at=timezone.now(),
        updated_at=timezone.now(),
    )
    return ai_run, result


def _title_page(edition, run, plan, configuration, template, provider):
    naming = _naming(edition)
    inputs = plan["title_page"]
    body = _response_request(
        configuration.model,
        template.system_prompt.format(**naming),
        template.user_template.format(
            title=inputs["title"],
            author=inputs["author"],
            description=inputs["description"] or "(none)",
            source_language=edition.source_edition.language,
            target_language=edition.language,
        ),
        "title-page",
        schema_name="title_page",
        schema=template.output_schema,
    )["body"]
    key = f"{edition.id}:{plan['title_page_hash']}:title-page"
    return _call(edition, run, key, configuration, template, body, TitlePageTranslation, provider)


def _title_question(edition, run, seat_name, prompt, texts, model_class, provider, *, search=False):
    """One small question about the edition's title, to the seat a setting names.

    ``prompt`` is the prompt's name and version and ``texts`` its system prompt, its question
    and the shape of its answer. The model is shown no title of ours.
    """

    seat = gateway.route(seat_name)
    if reason := gateway.unavailable(seat):
        raise ValueError(reason)
    effort = seat.effort or "medium"
    label = prompt[0].removeprefix("literary-")
    configuration, _ = ModelConfiguration.objects.get_or_create(
        name=f"{label}-{seat.provider}-{seat.model}-{effort}-v1",
        defaults={
            "provider": seat.provider,
            "model": seat.model,
            "purpose": "literary_translation",
            "parameters": {"reasoning_effort": effort},
        },
    )
    template = _template(*prompt, *texts)
    naming = {**_naming(edition), "original_title": edition.source_edition.title}
    body = _response_request(
        seat.model,
        template.system_prompt.format(**naming),
        template.user_template.format(**naming),
        label,
        schema_name=label.replace("-", "_"),
        schema=template.output_schema,
    )["body"]
    body["reasoning"] = {"effort": effort}
    if search:
        body["tools"] = [{"type": "web_search"}]
    # by what is asked and not by who answers: an answer stands when the model changes
    key = f"{edition.id}:{digest([template.version, body['input']])}:{label}"
    return _call(edition, run, key, configuration, template, body, model_class, provider(seat))[1]


def _accepted_title(edition, run, title_page, provider) -> dict:
    """The title published translations of this work bear, asked by itself.

    The model that translates the title page translates the title too, whatever its prompt
    says, so another one is asked what the work is called, is shown no title of ours, and may
    answer that it knows of none. The national library, where there is one, has the last word
    (``known_titles.accepted``). When neither settles it, the title is looked up on the web
    (``_published_title``).

    What was found, for the run's summary; ``title`` is in it only when it is not the one on
    the title page. A plan that does not answer leaves that one: a missing check never holds
    a translation back, and the timer asks again (``retry_unanswered``).
    """

    if edition.title_settled or not settings.ACCEPTED_TITLE_SEAT.strip():
        return {}
    try:
        answer = _title_question(
            edition,
            run,
            settings.ACCEPTED_TITLE_SEAT,
            ACCEPTED_TITLE_PROMPT,
            (
                ACCEPTED_TITLE_SYSTEM_PROMPT,
                ACCEPTED_TITLE_USER_TEMPLATE,
                ACCEPTED_TITLE_OUTPUT_SCHEMA,
            ),
            AcceptedTitle,
            provider,
        )
    except Exception:  # noqa: BLE001 - the title page is in hand, and it is what was paid for
        logger.warning("%s: nobody said what its title is", edition.slug, exc_info=True)
        return {"title_check": NOT_ANSWERED}
    ours, named = title_page.title.strip(), answer.title.strip()
    others = answer.other_titles
    if named and answer.certainty == "unsure":
        named, others = "", [named, *others]
    found = {
        "title_named": answer.title,
        "title_certainty": answer.certainty,
        "titles_compared": answer.other_titles,
    }
    settled = known_titles.accepted(edition.language, title_page.author, ours, named, others)
    if settled is None:
        # the model's answer is kept, so only the library is asked again
        return {**found, "title_check": NOT_ANSWERED}
    title, held = settled
    found["title_records"] = held
    published = None
    if known_titles.unclear(edition.language, held, answer.certainty):
        try:
            published = _published_title(edition, run, provider)
        except Exception:  # noqa: BLE001 - as above; what the model said is kept
            logger.warning("%s: its title was not looked up", edition.slug, exc_info=True)
            return {**found, "title_check": NOT_ANSWERED}
    if published:
        title = published.title.strip()
        found["title_found_in"] = f"{published.edition.strip()} ({published.source.strip()})"[:500]
    if known_titles.same(title, ours):
        known = named or held or published
        return {**found, "title_check": "known" if known else "no published title"}
    if published:
        source = found["title_found_in"]
    elif held:
        source = f"{known_titles.LIBRARIES[edition.language][0]} has {held} under it"
    else:
        model = gateway.route(settings.ACCEPTED_TITLE_SEAT).model
        source = f"{model} is {answer.certainty} of it"
    return {
        **found,
        "title_check": "replaced",
        "title": title.strip()[:500],
        "title_settled": f"The title of the published translations, not “{ours}”: {source}."[:500],
    }


def _published_title(edition, run, provider) -> PublishedTitle | None:
    """The title of a published translation found on the web, None when there is none.

    A title without the page that shows it is a remembered one, and does not count here.
    """

    if not settings.TITLE_SEARCH_SEAT.strip():
        return None
    answer = _title_question(
        edition,
        run,
        settings.TITLE_SEARCH_SEAT,
        PUBLISHED_TITLE_PROMPT,
        (
            PUBLISHED_TITLE_SYSTEM_PROMPT,
            PUBLISHED_TITLE_USER_TEMPLATE,
            PUBLISHED_TITLE_OUTPUT_SCHEMA,
        ),
        PublishedTitle,
        provider,
        search=True,
    )
    shown = answer.title.strip() and answer.source.strip().startswith(("http://", "https://"))
    return answer if shown else None


def _chapter(edition, run, item, spec, configuration, template, provider):
    naming = _naming(edition)
    body = _response_request(
        configuration.model,
        template.system_prompt.format(**naming),
        template.user_template.format(
            chapter_sequence=item["sequence"],
            chapter_title_clause=f" · {item['title']}" if item["title"] else "",
            source_language=edition.source_edition.language,
            target_language=edition.language,
            descriptions=json.dumps(item["descriptions"], ensure_ascii=False, indent=1),
        ),
        f"chapter-{item['sequence']}",
        schema_name="chapter_summary",
        schema=template.output_schema,
    )["body"]
    key = f"{edition.id}:{_chapter_key(edition, item, spec)}:chapter-summary"
    ai_run, result = _call(
        edition, run, key, configuration, template, body, ChapterSummaryTranslation, provider
    )
    if len(result.descriptions) != len(item["descriptions"]) or not all(
        text.strip() for text in result.descriptions
    ):
        AIRun.objects.filter(pk=ai_run.id).update(
            status=AIRun.Status.FAILED, error="Description count changed", updated_at=timezone.now()
        )
        raise ValueError(f"Chapter {item['sequence']}: the description count changed.")
    payload = {
        "complete": True,
        "source_chapter_id": item["source_chapter_id"],
        "chapter_hash": item["chapter_hash"],
        "analysis_spec_hash": item["analysis_spec_hash"],
        "language": edition.language,
        "source_descriptions_hash": digest(item["descriptions"]),
        "descriptions": [text.strip() for text in result.descriptions],
        "ai_run_id": str(ai_run.id),
    }
    artifact, _ = EditionArtifact.objects.get_or_create(
        edition=edition,
        kind=KIND,
        input_hash=digest([item["chapter_id"], payload]),
        processor_version=VERSION,
        defaults={
            "chapter_id": item["chapter_id"],
            "pipeline_run": run,
            "payload": payload,
            # Served once the run has been through every chapter.
            "is_current": False,
        },
    )
    return artifact


def _chapter_asked_twice(edition, run, item, spec, configuration, template, provider):
    """One chapter's descriptions and None, or None and what went wrong.

    A chapter whose answer fails its check, or whose call breaks, is asked once more by
    itself. A plan or a network that refused says nothing about the chapter: it is not
    asked a second time, and the caller stops asking for the chapters after it.
    """

    for _ in range(CHAPTER_ATTEMPTS):
        try:
            return _chapter(edition, run, item, spec, configuration, template, provider), None
        except (AllowanceUsedUp, NetworkDown) as error:
            return None, error
        except Exception as error:  # noqa: BLE001 - whatever broke, the other chapters go on
            failure = error
    return None, failure


def _name_edition(
    run: PipelineRun, edition_id, title_page: TitlePageTranslation, known: dict | None = None
) -> None:
    """Write the translated title, author and blurb, and say in the run that they are in.

    This is done as soon as the title page has its own answer. The chapter descriptions
    are many small calls, and one of them failing must not keep the edition's name back.
    A title and an author somebody settled stay: only the blurb is written again.
    """

    known = known or {}

    with transaction.atomic():
        edition = Edition.objects.select_for_update(no_key=True).get(pk=edition_id)
        if _plan_hash(_plan(edition)) != run.input_hash:
            raise ValueError("The source changed during metadata translation.")
        if not edition.title_settled:
            edition.title = known.get("title") or title_page.title.strip()[:500]
            edition.author = title_page.author.strip()[:300]
            edition.title_settled = known.get("title_settled")
        edition.description = title_page.description.strip()
        edition.save(
            update_fields=["title", "author", "title_settled", "description", "updated_at"]
        )
        edition.warnings.filter(code=TITLE_PAGE_WARNING, resolved_at=None).delete()
        run.summary = {
            **run.summary,
            **{name: known[name] for name in known if name.startswith("title_")},
            **{name: known[name] for name in ("titles_compared",) if name in known},
            "title_page_written": True,
            "title": edition.title,
            "author": edition.author,
            "note": title_page.note,
        }
        run.save(update_fields=["summary", "updated_at"])


def _naming(edition: Edition) -> dict:
    source = edition.source_edition
    year = source.work.publication_year
    return {
        "source_language_name": language_name(source.language),
        "target_language_name": language_name(edition.language),
        "work_title": source.work.title,
        "author": source.author,
        "year_clause": f", published {year}" if year else "",
    }


def _describe(error: Exception) -> str:
    """What went wrong, in words a retry decision can be made from, never book text."""

    if isinstance(error, ValueError):
        return str(error)[:1000]
    response = getattr(error, "response", None)
    if response is not None and getattr(response, "status_code", None):
        detail = getattr(response, "text", "") or ""
        return f"Provider answered HTTP {response.status_code}: {detail[:300]}".strip()
    return f"{type(error).__name__}: {str(error)[:300]}".strip(": ")


def run_metadata_translation(run_id: str, *, provider=None) -> None:
    if not PipelineRun.objects.filter(pk=run_id, status=PipelineRun.Status.QUEUED).update(
        status=PipelineRun.Status.RUNNING, started_at=timezone.now(), progress=1
    ):
        return
    run = PipelineRun.objects.select_related("edition__source_edition__work", "edition__work").get(
        pk=run_id
    )
    edition = run.edition
    try:
        plan = _plan(edition)
        if _plan_hash(plan) != run.input_hash:
            raise ValueError("The source changed; a new run was queued for it.")
        configuration, _ = _configuration("quality")
        # a test's provider answers every question of the run
        title_provider = (
            (lambda _: provider)
            if provider
            else (lambda seat: gateway.provider(seat, job="accepted_title"))
        )
        provider = provider or gateway.SmallCall(
            Seat(configuration.provider, configuration.model), job="translated_metadata"
        )
        title_template, summary_template = _templates()
        _, title_page = _title_page(edition, run, plan, configuration, title_template, provider)
        known = _accepted_title(edition, run, title_page, title_provider)
        _name_edition(run, edition.id, title_page, known)
        # A retry or a reverted summary can reuse a completed translation even
        # when the original AI ledger wasn't copied along with the edition.
        saved = translated_summaries(edition, include_inactive=True)
        artifacts = []
        # the chapters left without descriptions, and the refusal after which no more are asked
        failed = []
        refused = None
        for index, item in enumerate(plan["chapters"], start=1):
            artifact = saved.get((item["source_chapter_id"], digest(item["descriptions"])))
            if artifact is None:
                error = refused
                if error is None:
                    artifact, error = _chapter_asked_twice(
                        edition, run, item, plan["spec"], configuration, summary_template, provider
                    )
                    if isinstance(error, (AllowanceUsedUp, NetworkDown)):
                        refused = error
            if artifact is None:
                failed.append({"sequence": item["sequence"], "error": _describe(error)[:300]})
            else:
                artifacts.append(artifact)
            PipelineRun.objects.filter(pk=run.id).update(
                progress=int(100 * index / (len(plan["chapters"]) + 1))
            )
        with transaction.atomic():
            edition = Edition.objects.select_for_update(no_key=True).get(pk=edition.id)
            if _plan_hash(_plan(edition)) != run.input_hash:
                raise ValueError("The source changed during metadata translation.")
            # A partial source analysis must not retire other chapters. Nor does a chapter
            # that failed: it has no descriptions of its own and keeps nothing of another's.
            selected = [artifact.id for artifact in artifacts]
            edition.artifacts.filter(
                kind=KIND, is_current=True, chapter_id__in=[a.chapter_id for a in artifacts]
            ).exclude(id__in=selected).update(is_current=False)
            edition.artifacts.filter(id__in=selected, is_current=False).update(is_current=True)
            # The run has done what it could: the title page is in, and the chapters that
            # have their descriptions show them. The chapters it names as failed have none;
            # the timer asks for them again (``retry_unanswered``), and so does any
            # later queueing, which finds a succeeded run without all its chapters.
            run.status = PipelineRun.Status.SUCCEEDED
            run.progress = 100
            run.finished_at = timezone.now()
            run.error = ""
            summary = {**run.summary, "chapters": len(artifacts)}
            summary.pop("chapters_failed", None)
            if failed:
                summary["chapters_failed"] = failed
                logger.warning(
                    "%s: %d chapter(s) have no translated descriptions and are asked again "
                    "later: %s",
                    edition.slug,
                    len(failed),
                    failed[0]["error"],
                )
            run.summary = summary
            run.save(
                update_fields=[
                    "status",
                    "progress",
                    "finished_at",
                    "error",
                    "summary",
                    "updated_at",
                ]
            )
    except Exception as error:
        message = _describe(error)
        PipelineRun.objects.filter(pk=run.id).update(
            status=PipelineRun.Status.FAILED,
            error=message,
            finished_at=timezone.now(),
            updated_at=timezone.now(),
        )
        if not title_page_current(edition):
            QAWarning.objects.update_or_create(
                edition=edition,
                code=TITLE_PAGE_WARNING,
                source_ref="title-page",
                resolved_at=None,
                defaults={
                    "severity": QAWarning.Severity.WARNING,
                    "message": (
                        "The title, author and blurb are still in the source language: "
                        f"metadata translation failed ({message[:300]}). Run it again, or set "
                        "them in the metadata form."
                    ),
                },
            )
        raise
