"""Resolve a published chapter in resumable windows on Studio's existing queues."""

import hashlib
import json

from django.db import transaction
from django.utils import timezone

from almonium_studio.catalog.models import Chapter, Edition, EditionArtifact, PipelineRun, Work
from almonium_studio.dictionary import sense_candidates
from almonium_studio.jobs import outbox
from almonium_studio.languages import normalize_language_code
from almonium_studio.processing import book_senses as resolver
from almonium_studio.processing.sense_instructions import instructions
from almonium_studio.spending import outside_calls

STAGE = PipelineRun.Stage.BOOK_SENSES
KIND = EditionArtifact.Kind.BOOK_SENSES


def eligible(edition):
    return (
        edition.status == Edition.Status.PUBLISHED
        and edition.reader_supplements is None
        and edition.work.visibility == Work.Visibility.PUBLIC
        and edition.work.owner_id is None
        and edition.edition_type in (Edition.EditionType.ORIGINAL, Edition.EditionType.ADAPTATION)
    )


def blocks(chapter):
    return list(chapter.blocks.order_by("sequence").values_list("block_id", "text"))


def fingerprint(chapter, content):
    data = [
        resolver.VERSION,
        resolver.MODEL,
        resolver.DISCOVER,
        resolver.SELECT,
        instructions(chapter.edition.language),
        chapter.sequence,
        content,
    ]
    return hashlib.sha256(json.dumps(data, ensure_ascii=False).encode()).hexdigest()


def reader_maps(edition, chapter=None):
    """Carry only confirmed word ranges and their source fingerprints in a reader copy."""
    if edition.reader_supplements is not None:
        maps = edition.reader_supplements.get("book_senses", {})
        if chapter is not None:
            key = str(chapter.id)
            return {key: maps[key]} if key in maps else {}
        return maps
    artifacts = edition.artifacts.filter(kind=KIND, is_current=True, chapter__isnull=False)
    if chapter is not None:
        artifacts = artifacts.filter(chapter=chapter)
    return {
        str(chapter_id): {
            "fingerprint": digest,
            "blocks": {
                block: [
                    {"parts": unit["parts"], "senseId": unit["senseId"]}
                    for unit in units
                    if unit.get("status") == "matched"
                ]
                for block, units in payload.get("blocks", {}).items()
            },
        }
        for chapter_id, digest, payload in artifacts.values_list(
            "chapter_id", "input_hash", "payload"
        )
    }


def reader_spans(edition, chapter=None):
    """Only confirmed occurrences in the exact text the resolver read, in code-point order."""
    from collections import defaultdict
    from uuid import UUID

    maps = reader_maps(edition, chapter)
    if not maps:
        return {}
    content = defaultdict(list)
    for chapter_id, block_id, text in (
        edition.blocks.filter(chapter_id__in=maps.keys())
        .order_by("sequence")
        .values_list("chapter_id", "block_id", "text")
    ):
        content[chapter_id].append((block_id, text))
    result = {}
    chapters = [chapter] if chapter else edition.chapters.filter(id__in=maps.keys())
    for mapped_chapter in chapters:
        mapping = maps[str(mapped_chapter.id)]
        rows = content[mapped_chapter.id]
        if mapping["fingerprint"] != fingerprint(mapped_chapter, rows):
            continue
        for block_id, text in rows:
            spans = []
            separated = 0
            for unit in mapping["blocks"].get(block_id, []):
                try:
                    key = str(UUID(unit["senseId"]))
                except (KeyError, ValueError, TypeError, AttributeError):
                    continue
                parts = []
                for start, end in unit["parts"]:
                    if not 0 <= start < end <= len(text):
                        parts.clear()
                        break
                    if parts and text[parts[-1][1] : start].strip() == "" and start >= parts[-1][1]:
                        parts[-1][1] = end
                    else:
                        parts.append([start, end])
                # An expression other words come between ("turned the job down") is several
                # ranges. They share a number within the paragraph, so the reader can light
                # them together: the sense alone cannot say which "the" goes with which.
                shared = {}
                if len(parts) > 1:
                    separated += 1
                    shared = {"unit": separated}
                spans.extend(
                    {"start": start, "end": end, "senseId": key, **shared} for start, end in parts
                )
            if spans:
                result[block_id] = sorted(spans, key=lambda span: span["start"])
    return result


def queue_edition(edition, sequence=None):
    from almonium_studio.dictionary.book_enrichment import enqueue
    from almonium_studio.dictionary.tasks import resolve_book_chapter

    if not eligible(edition):
        return 0
    chapters = edition.chapters.all()
    if sequence is not None:
        chapters = chapters.filter(sequence=sequence)
    count = 0
    for chapter in chapters:
        digest = fingerprint(chapter, blocks(chapter))
        with transaction.atomic():
            artifact = (
                chapter.artifacts.select_for_update(no_key=True)
                .filter(kind=KIND, input_hash=digest, is_current=True)
                .first()
            )
            if artifact:
                enqueue(artifact)
                continue
            state = {
                "chapter": str(chapter.pk),
                "block": 0,
                "window": 0,
                "answers": {},
                "blocks": {},
            }
            run, created = PipelineRun.objects.select_for_update(no_key=True).get_or_create(
                idempotency_key=f"{edition.pk}:{chapter.pk}:senses:{digest}",
                defaults=dict(
                    edition=edition,
                    stage=STAGE,
                    input_hash=digest,
                    processor_version=resolver.VERSION,
                    summary=state,
                ),
            )
            if not created and run.status in (
                PipelineRun.Status.RUNNING,
                PipelineRun.Status.QUEUED,
            ):
                # The factory tick recovers lost broker deliveries without starting a second chain.
                continue
            if run.status in (PipelineRun.Status.CANCELLED, PipelineRun.Status.SUCCEEDED):
                run.summary = state
            if run.status == PipelineRun.Status.FAILED:
                run.summary["answers"] = {}
            run.status = PipelineRun.Status.QUEUED
            run.error = ""
            run.finished_at = None
            run.save(update_fields=["status", "summary", "error", "finished_at", "updated_at"])
            outbox.enqueue(resolve_book_chapter, str(run.pk))
            count += 1
    return count


def recover_due():
    """Recover a chapter whose message never arrived or whose worker stopped mid-window."""
    from almonium_studio.dictionary.tasks import resolve_book_chapter

    stale = timezone.now() - timezone.timedelta(minutes=15)
    runs = PipelineRun.objects.filter(
        stage=STAGE,
        status__in=[PipelineRun.Status.QUEUED, PipelineRun.Status.RUNNING],
        updated_at__lt=stale,
    )
    for pk in list(runs.values_list("pk", flat=True)[:100]):
        if runs.filter(pk=pk).update(updated_at=timezone.now()):
            resolve_book_chapter.delay(str(pk))


class Waiting(Exception):
    def __init__(self, seconds):
        self.seconds = seconds


def queued_answer(request, answers):
    digest = outside_calls.identity(request)
    if digest in answers:
        answer = outside_calls.answer_of(answers[digest])
        if answer:
            status = answer["status"]
            if status == "completed":
                return answer["text"]
            if status == "failed":
                raise ValueError(answer.get("error") or "Resolver model call failed")
            if status == "held":
                del answers[digest]
                raise Waiting(300)
            raise Waiting(20)
    answers[digest] = str(outside_calls.queue(request).pk)
    raise Waiting(15)


@transaction.atomic
def advance(run_id):
    # No provider call runs under this lock. A redelivery adopts the outstanding gateway
    # request and the saved cursor; two workers cannot append the same window twice.
    run = PipelineRun.objects.select_for_update(no_key=True).filter(pk=run_id, stage=STAGE).first()
    if not run or run.status not in (PipelineRun.Status.QUEUED, PipelineRun.Status.RUNNING):
        return None
    state = run.summary
    chapter = Chapter.objects.select_related("edition__work").filter(pk=state["chapter"]).first()
    content = blocks(chapter) if chapter else []
    if (
        not chapter
        or not eligible(chapter.edition)
        or fingerprint(chapter, content) != run.input_hash
    ):
        run.status = PipelineRun.Status.CANCELLED
        run.finished_at = timezone.now()
        run.save(update_fields=["status", "finished_at", "updated_at"])
        return None
    run.status = PipelineRun.Status.RUNNING
    run.started_at = run.started_at or timezone.now()
    language = normalize_language_code(chapter.edition.language)
    delay = 0
    if state["block"] < len(content):
        block_id, text = content[state["block"]]
        try:
            for index, (sentences, tokens) in enumerate(resolver.windows(text, language)):
                if index < state["window"]:
                    continue
                rows = resolver.resolve_window(
                    language,
                    sentences,
                    tokens,
                    ask=lambda request: queued_answer(request, state["answers"]),
                    lookup=sense_candidates.lookup,
                )
                state["blocks"].setdefault(block_id, []).extend(rows)
                state["window"] += 1
                state["answers"] = {}
                break
            else:
                state["block"] += 1
                state["window"] = 0
        except Waiting as waiting:
            delay = waiting.seconds
        except (ValueError, outside_calls.Refused) as exc:
            run.status = PipelineRun.Status.FAILED
            run.error = str(exc)[:2000]
            run.finished_at = timezone.now()
            delay = None
        run.progress = int(100 * state["block"] / len(content))
    else:
        # Text edits take the edition lock as well. Check again after acquiring it so a
        # revision committed during this task can never receive the previous text's map.
        edition = (
            Edition.objects.select_for_update(no_key=True)
            .select_related("work")
            .get(pk=run.edition_id)
        )
        chapter.edition = edition
        if eligible(edition) and fingerprint(chapter, blocks(chapter)) == run.input_hash:
            chapter.artifacts.filter(kind=KIND, is_current=True).update(is_current=False)
            from almonium_studio.dictionary.book_enrichment import enqueue

            artifact, _ = EditionArtifact.objects.update_or_create(
                edition=edition,
                kind=KIND,
                input_hash=run.input_hash,
                processor_version=resolver.VERSION,
                defaults={
                    "chapter": chapter,
                    "pipeline_run": run,
                    "is_current": True,
                    "payload": {
                        "language": language,
                        "model": resolver.MODEL,
                        "blocks": state["blocks"],
                    },
                },
            )
            enqueue(artifact)
            run.status = PipelineRun.Status.SUCCEEDED
            run.progress = 100
        else:
            run.status = PipelineRun.Status.CANCELLED
        run.summary = {"chapter": str(chapter.pk)}
        run.finished_at = timezone.now()
        delay = None
    run.save(
        update_fields=[
            "status",
            "progress",
            "summary",
            "error",
            "started_at",
            "finished_at",
            "updated_at",
        ]
    )
    return delay
