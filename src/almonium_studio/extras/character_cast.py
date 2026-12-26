"""Generate, review and release an edition's chapter-aware character cards."""

import re
from collections import defaultdict

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from almonium_studio.ai import character_cast, gateway
from almonium_studio.catalog import book_lock
from almonium_studio.catalog.models import Chapter, Edition, EditionArtifact, PipelineRun, Work
from almonium_studio.levels.adaptation import digest
from almonium_studio.publishing import reader_copy
from almonium_studio.spending import outside_calls

VERSION = "character-cast-v2"
STAGE = PipelineRun.Stage.CHARACTER_CAST
DRAFT = EditionArtifact.Kind.CHARACTER_CAST_DRAFT
RELEASE = EditionArtifact.Kind.CHARACTER_CAST


def edition_blocks(edition, *, lock=False):
    rows = edition.blocks.order_by("chapter__sequence", "sequence")
    if lock:
        rows = rows.select_for_update(of=("self",), no_key=True)
    return list(rows.values_list("chapter__sequence", "sequence", "text"))


def reading_chapters(edition):
    return list(
        edition.chapters.filter(analysis_role=Chapter.AnalysisRole.BODY).order_by("sequence")
    )


def _text_key(chapters, blocks):
    return digest([[(c.sequence, c.title) for c in chapters], blocks])


def _projections(edition, chapters):
    projections = {}
    for row in edition.artifacts.filter(
        kind=EditionArtifact.Kind.CHAPTER_SUMMARY,
        is_current=True,
        payload__complete=True,
        chapter__in=chapters,
    ).order_by("-created_at"):
        projections.setdefault(row.chapter_id, row.payload.get("sections") or [])
    if any(not projections.get(chapter.id) for chapter in chapters):
        raise ValueError("Complete chapter analysis for all reading chapters first.")
    return projections


def _name_candidates(projections, language):
    labels = set()
    for sections in projections.values():
        for section in sections:
            for raw in section.get("characters", []):
                for part in re.split(r"[(),/]", raw):
                    label = " ".join(part.split())
                    has_name_letters = (
                        re.search(r"[A-Z]", label)
                        if language == "en"
                        else any(c.isalpha() for c in label)
                    )
                    if not (2 < len(label) <= 46 and has_name_letters):
                        continue
                    labels.add(label)
                    words = label.split()
                    if len(words) in (2, 3):
                        labels.update(
                            word
                            for word in words
                            if (
                                re.fullmatch(r"[A-Z][a-zA-ZÀ-ž’'-]{3,}", word)
                                if language == "en"
                                else len(word) >= 4 and word[0].isupper()
                            )
                            and word not in {"Miss", "Lady", "Lord", "Captain", "Inspector"}
                        )
    return sorted(labels)


def _excerpts(labels, blocks, chapter_sequences):
    """Find short, verbatim passages for names seen in the saved analysis."""
    excerpts = defaultdict(dict)
    for label in labels:
        pattern = re.compile(r"(?<!\w)" + re.escape(label) + r"(?!\w)", re.I)
        seen = set()
        for chapter, block, text in blocks:
            if chapter not in chapter_sequences or chapter in seen:
                continue
            match = pattern.search(text)
            if match is None:
                continue
            seen.add(chapter)
            start, end = max(0, match.start() - 95), min(len(text), match.end() + 115)
            previous = excerpts[chapter].get(block)
            if previous is None:
                excerpts[chapter][block] = (start, end, text)
            elif start <= previous[1] and end >= previous[0]:
                excerpts[chapter][block] = (min(start, previous[0]), max(end, previous[1]), text)
            if len(seen) == 2:
                break
    return excerpts


def build_request(edition, chapters, blocks):
    if not chapters:
        raise ValueError("This edition has no reading chapters.")
    projections = _projections(edition, chapters)
    excerpts = _excerpts(
        _name_candidates(projections, edition.language), blocks, {c.sequence for c in chapters}
    )
    passages = {}
    formatted = []
    for chapter in chapters:
        sections = projections[chapter.id]
        names = dict.fromkeys(
            name for section in sections for name in section.get("characters", [])
        )
        recaps = " ".join(section.get("recap", "") for section in sections)
        quotes = []
        for block, (start, end, text) in sorted(excerpts[chapter.sequence].items()):
            passage_id = f"p{chapter.sequence}.{block}"
            quote = text[start : min(end, start + character_cast.MAX_QUOTE_LENGTH)]
            if quote.strip():
                passages[passage_id] = {"chapter": chapter.sequence, "quote": quote}
                quotes.append(f"[{passage_id}] {quote}")
        item = f"#{chapter.sequence} {chapter.title}\nNames: {'; '.join(names)}\nRecap: {recaps}"
        if quotes:
            item += "\nSource excerpts:\n" + "\n".join(quotes)
        formatted.append(item)
    instructions = character_cast.SYSTEM_PROMPT
    if edition.language != "en":
        instructions += (
            "\nWrite reminders and descriptive names in the edition's language, "
            f"{edition.language}. Copy attested names from the edition as written.\n"
        )
    return {
        "seat": character_cast.MODEL,
        "purpose": "character_cast",
        "caller": VERSION,
        "instructions": instructions,
        "input": edition.slug + "\n\n" + "\n\n".join(formatted),
        "schema": character_cast.output_schema(),
    }, passages


def get_artifact(edition, kind):
    return edition.artifacts.filter(kind=kind, is_current=True).order_by("-created_at").first()


def _studio_edition(edition_id, *, lock=False):
    query = Edition.objects.filter(work__visibility=Work.Visibility.PUBLIC)
    if lock:
        query = query.select_for_update(of=("self",), no_key=True)
    edition = query.get(pk=edition_id)
    reader_copy.can_work(edition)
    return edition


@transaction.atomic
def queue_cast(edition_id, *, dispatch=True):
    book_lock.take(edition_id)
    from almonium_studio.extras.tasks import generate_character_cast

    blocks = edition_blocks(Edition(pk=edition_id), lock=True)
    edition = _studio_edition(edition_id, lock=True)
    chapters = reading_chapters(edition)
    active = edition.pipeline_runs.filter(
        stage=STAGE, status__in=(PipelineRun.Status.QUEUED, PipelineRun.Status.RUNNING)
    ).first()
    if active and active.status == PipelineRun.Status.RUNNING:
        return active
    request, _ = build_request(edition, chapters, blocks)
    seat = gateway.route(request["seat"])
    if reason := gateway.unavailable(seat):
        raise ValueError(reason)
    request_key = outside_calls.identity(request)
    text_key = _text_key(chapters, blocks)
    run_key = digest([request_key, text_key, VERSION])
    if active and active.input_hash != run_key:
        raise ValueError("A cast generation is already queued for this edition.")
    run, created = edition.pipeline_runs.get_or_create(
        idempotency_key=f"{edition.id}:{VERSION}:{run_key}",
        defaults={
            "stage": STAGE,
            "processor_version": VERSION,
            "input_hash": run_key,
            "summary": {"request_key": request_key, "text_key": text_key},
        },
    )
    if not created:
        if run.status == PipelineRun.Status.RUNNING:
            return run
        if (
            run.status == PipelineRun.Status.SUCCEEDED
            and edition.artifacts.filter(kind=DRAFT, is_current=True, pipeline_run=run).exists()
        ):
            return run
    if not created and run.status != PipelineRun.Status.QUEUED:
        run.status = PipelineRun.Status.QUEUED
        run.error = ""
        run.finished_at = None
        run.save(update_fields=["status", "error", "finished_at", "updated_at"])
    if dispatch:
        transaction.on_commit(
            lambda: generate_character_cast.apply_async(
                args=[str(run.id)], queue=settings.PLAN_QUEUE
            )
        )
    return run


def _draft_payload(result, chapters, passages):
    proposal = character_cast.ProposedCast.model_validate_json(result["text"])
    rows = []
    for card in proposal.cast:
        updates = []
        for update in card.updates:
            evidence = [
                passages.get(passage_id) for passage_id in dict.fromkeys(update.passage_ids)
            ]
            # Keep an unsupported update editable, with approval gated until it has evidence.
            if any(passage is None or passage["chapter"] > update.chapter for passage in evidence):
                evidence = []
            updates.append({**update.model_dump(exclude={"passage_ids"}), "evidence": evidence})
        rows.append({"updates": updates})
    cast = character_cast.Cast.model_validate({"cast": rows})
    _validate_reading_chapters(cast, chapters)
    return cast.model_dump()


def _validate_reading_chapters(cast, chapters):
    sequences = {chapter.sequence for chapter in chapters}
    for card in cast.cast:
        previous = -1
        for update in card.updates:
            if update.chapter not in sequences or update.chapter <= previous:
                raise ValueError(
                    "Each card needs distinct reading chapters in chronological order."
                )
            previous = update.chapter
            if any(not alias.strip() or len(alias) > 120 for alias in update.aliases):
                raise ValueError("Each alias must be between 1 and 120 characters.")


@transaction.atomic
def _finish_draft(run, result, passages):
    book_lock.take(run.edition)
    blocks = edition_blocks(run.edition, lock=True)
    edition = _studio_edition(run.edition_id, lock=True)
    chapters = reading_chapters(edition)
    if _text_key(chapters, blocks) != run.summary["text_key"]:
        raise ValueError("The book changed during generation. Generate a new draft.")
    payload = _draft_payload(result, chapters, passages)
    payload["text_key"] = run.summary["text_key"]
    payload["model"] = result["model"]
    edition.artifacts.filter(kind=DRAFT, is_current=True).exclude(input_hash=run.input_hash).update(
        is_current=False
    )
    draft, created = edition.artifacts.get_or_create(
        kind=DRAFT,
        input_hash=run.input_hash,
        processor_version=VERSION,
        defaults={"payload": payload, "pipeline_run": run},
    )
    if not created and not draft.is_current:
        draft.is_current = True
        draft.save(update_fields=["is_current", "updated_at"])
    run.status = PipelineRun.Status.SUCCEEDED
    run.progress = 100
    run.finished_at = timezone.now()
    run.summary = {**run.summary, "cached": result["cached"], "cost_usd": result["cost_usd"]}
    run.save(update_fields=["status", "progress", "finished_at", "summary", "updated_at"])


def run_cast(run_id):
    runs = PipelineRun.objects.filter(pk=run_id, stage=STAGE)
    now = timezone.now()
    if not runs.filter(status=PipelineRun.Status.QUEUED).update(
        status=PipelineRun.Status.RUNNING, started_at=now, updated_at=now
    ):
        return
    run = runs.select_related("edition").get()
    try:
        edition = _studio_edition(run.edition_id)
        blocks, chapters = edition_blocks(edition), reading_chapters(edition)
        request, passages = build_request(edition, chapters, blocks)
        if (
            _text_key(chapters, blocks) != run.summary["text_key"]
            or outside_calls.identity(request) != run.summary["request_key"]
        ):
            raise ValueError("The book or chapter analysis changed. Generate a new draft.")
        result = outside_calls.ask(request, pipeline_run=run)
        if result["status"] != "completed":
            raise ValueError(result.get("reason") or result.get("error") or "Generation failed.")
        _finish_draft(run, result, passages)
    except Exception as error:
        runs.update(
            status=PipelineRun.Status.FAILED,
            finished_at=timezone.now(),
            error=str(error)[:1000],
            updated_at=timezone.now(),
        )
        if not isinstance(error, ValueError):
            raise


def quote_issues(cast, chapters, blocks):
    by_chapter = defaultdict(list)
    for chapter, _, text in blocks:
        by_chapter[chapter].append(text)
    sequences = {chapter.sequence for chapter in chapters}
    issues = {}
    for card_index, card in enumerate(cast):
        for update_index, update in enumerate(card["updates"]):
            errors = []
            if not update["evidence"]:
                errors.append("Add an exact quote for this update.")
            for quote in update["evidence"]:
                chapter, text = quote["chapter"], quote["quote"]
                if chapter not in sequences or chapter > update["chapter"]:
                    errors.append(f"Chapter {chapter} is outside this update’s reading cutoff.")
                elif not text.strip() or not any(
                    text in paragraph for paragraph in by_chapter[chapter]
                ):
                    errors.append(f"The quote does not match the text in chapter {chapter}.")
            if errors:
                issues[card_index, update_index] = errors
    return issues


def review_issues(edition, draft, chapters):
    return quote_issues(draft.payload["cast"], chapters, edition_blocks(edition))


def reader_rows(rows):
    """Only the reader-facing fields affect translation, never the editor's evidence."""
    return [
        {
            "updates": [
                {k: v for k, v in update.items() if k != "evidence"} for update in card["updates"]
            ]
        }
        for card in rows
    ]


def review_token(draft):
    return digest([str(draft.id), draft.payload])


@transaction.atomic
def review_cast(edition_id, token, *, index=None, replacement=None, publish=False, actor=None):
    book_lock.take(edition_id)
    blocks = edition_blocks(Edition(pk=edition_id), lock=True)
    edition = _studio_edition(edition_id, lock=True)
    chapters = reading_chapters(edition)
    draft = get_artifact(edition, DRAFT)
    if draft is None or token != review_token(draft):
        raise ValueError("The cast draft changed. Reopen it before saving.")
    if draft.payload["text_key"] != _text_key(chapters, blocks):
        raise ValueError("The book changed. Generate a new draft before reviewing it.")
    rows = list(draft.payload["cast"])
    if publish:
        current_release = get_artifact(edition, RELEASE)
        if current_release and current_release.payload.get("draft_token") == token:
            return
        if not rows:
            raise ValueError("Add at least one character to publish the cast.")
        if quote_issues(rows, chapters, blocks):
            raise ValueError("Fix the highlighted source quotes before publishing.")
        released = reader_rows(rows)
        key = digest([draft.payload["text_key"], rows])
        edition.artifacts.filter(kind=RELEASE, is_current=True).exclude(input_hash=key).update(
            is_current=False
        )
        edition.artifacts.update_or_create(
            kind=RELEASE,
            input_hash=key,
            processor_version=VERSION,
            defaults={
                "is_current": True,
                "pipeline_run": draft.pipeline_run,
                "payload": {
                    "cast": released,
                    "approved_by": actor.get_username(),
                    "approved_at": timezone.now().isoformat(),
                    "draft_token": token,
                },
            },
        )
        if not current_release or current_release.payload["cast"] != released:
            from almonium_studio.extras.tasks import queue_published_cast

            transaction.on_commit(
                lambda: queue_published_cast.delay(str(edition.pk), digest(released)), robust=True
            )
        return
    if index is None and replacement is not None:
        rows.append(replacement)
    elif index is not None and 0 <= index < len(rows):
        if replacement is None:
            del rows[index]
        else:
            rows[index] = replacement
    else:
        raise ValueError("Select a character from the current draft.")
    cast = character_cast.Cast.model_validate({"cast": rows})
    _validate_reading_chapters(cast, chapters)
    draft.payload["cast"] = cast.model_dump()["cast"]
    draft.save(update_fields=["payload", "updated_at"])


def visible_cast(rows, through):
    return [
        {"name": update["name"], "aliases": update["aliases"], "reminder": update["reminder"]}
        for card in rows
        if (
            update := next(
                (row for row in reversed(card["updates"]) if row["chapter"] <= through), None
            )
        )
        is not None
    ]


def own_cast(edition):
    """An imported or editorial cast always takes priority over derived cards."""
    if edition.reader_supplements is not None:
        return edition.reader_supplements.get("character_cast")
    release = get_artifact(edition, RELEASE)
    return release.payload["cast"] if release else None


def released_rows(edition):
    if (cast := own_cast(edition)) is not None:
        return cast
    from almonium_studio.translations.reader_translation import translated_cast

    return translated_cast(edition)
