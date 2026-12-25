"""Background jobs that align one edition's paragraphs and sentences with another's."""

from __future__ import annotations

import uuid
from typing import NamedTuple

from celery import shared_task
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from almonium_studio import __version__
from almonium_studio.catalog.content_hashes import _alignment_input_hash
from almonium_studio.catalog.models import (
    AIRun,
    AlignmentGroupReview,
    BlockAlignment,
    ChapterAlignment,
    ContentBlock,
    Edition,
    PipelineRun,
    QAWarning,
)
from almonium_studio.catalog.tasks import split_edition_sentences
from almonium_studio.processing.nlp import (
    AlignmentCandidate,
    aggregate_embeddings,
    align_embeddings,
    embed_texts,
)


@shared_task(
    name="almonium_studio.catalog.tasks.align_edition_sentences", bind=True, acks_late=True
)
def align_edition_sentences(self, run_id):
    from almonium_studio.alignment.offline_sentence_alignment import run_alignment
    from almonium_studio.jobs.watch import watched

    # The broker gives the message out again when the worker holding it was stopped by a
    # release: that one takes the run over at once. Where no message comes back the clock
    # sends the job again, and it takes over a run that fell silent (jobs/watch.py).
    given_again = bool((self.request.delivery_info or {}).get("redelivered"))
    with watched(self, [run_id], run_id, take=not given_again) as ours:
        return run_alignment(run_id, taken_over=given_again) if ours else None


# How long a pass waits that was held for another reason than its plan: the owner's monthly cap
# or the network (a row the clock sends, jobs/waiting.py).
HELD_AGAIN_SECONDS = 1800


@shared_task(
    name="almonium_studio.catalog.tasks.adjudicate_sentence_alignment",
    bind=True,
    acks_late=True,
    max_retries=96,
)
def adjudicate_sentence_alignment(self, run_id):
    """A model reads what the offline aligner left unconfirmed in one edition pair.

    A plan that refuses holds the pass until the plan answers (``jobs/waiting.hold``), and each
    try asks only what is not yet paid for.
    """

    from almonium_studio.alignment.sentence_adjudication import adjudicate_run, waits_for
    from almonium_studio.jobs import waiting
    from almonium_studio.jobs.watch import watched

    # sent again if its worker stops under it (jobs/watch.py): it asks only what is not paid
    with watched(self, [run_id]):
        tally = adjudicate_run(run_id)
    if tally is not None and tally.held:
        waiting.hold(self, [run_id], plan=waits_for(), seconds=HELD_AGAIN_SECONDS)
        return None
    return None if tally is None else {"answered": tally.answered, "written": tally.written}


@shared_task(
    name="almonium_studio.catalog.tasks.adjudicate_joined_alignment",
    bind=True,
    acks_late=True,
    max_retries=96,
)
def adjudicate_joined_alignment(self, edition_id, other_id):
    """A model reads the unconfirmed stretches of two editions read through their original.

    Asked for from the alignment page; held and tried again like the pass above, and each
    try asks only what is not yet paid for.
    """

    from almonium_studio.alignment.sentence_adjudication import adjudicate_joined, waits_for
    from almonium_studio.jobs import waiting
    from almonium_studio.jobs.watch import watched

    editions = {str(e.id): e for e in Edition.objects.filter(pk__in=[edition_id, other_id])}
    if len(editions) != 2:
        return None
    with watched(self, [edition_id, other_id]):
        tally = adjudicate_joined(editions[str(edition_id)], editions[str(other_id)])
    if tally.held:
        waiting.hold(self, [edition_id, other_id], plan=waits_for(), seconds=HELD_AGAIN_SECONDS)
        return None
    return {"answered": tally.answered, "written": tally.written}


ALIGNMENT_CANDIDATE_MIN_CONFIDENCE = 0.45


CHAPTER_ALIGNMENT_MIN_CONFIDENCE = 0.32


ALIGNMENT_REVIEW_CONFIDENCE = 0.72


ALIGNMENT_MIN_COVERAGE = 0.90


ALIGNMENT_WARNING_CODES = {
    "alignment_ai_uncertain",
    "alignment_chapter_low_confidence",
    "alignment_incomplete",
    "alignment_low_confidence",
}


ALIGNMENT_PROCESSOR_VERSION = f"{__version__}:hierarchical-v1"


class SettledAlignment(NamedTuple):
    """Groups a reviewer or the adjudicator settled, restored on every rebuild.

    A review is keyed by the block ids it covers, which survive text edits
    and rebuilds; the group id is kept so the review row stays attached.
    """

    rows: list[BlockAlignment]
    source_indices: set[int]
    target_indices: set[int]
    dropped_reviews: int


def _settled_alignment(
    edition: Edition,
    source_edition: Edition,
    source_blocks: list[ContentBlock],
    target_blocks: list[ContentBlock],
) -> SettledAlignment:
    source_index = {str(block.id): index for index, block in enumerate(source_blocks)}
    target_index = {str(block.id): index for index, block in enumerate(target_blocks)}
    current = {}
    for row in BlockAlignment.objects.filter(target_edition=edition):
        current.setdefault(row.group_id, (row.confidence, row.strategy))
    rows: list[BlockAlignment] = []
    settled_source: set[int] = set()
    settled_target: set[int] = set()
    dropped = 0
    for review in AlignmentGroupReview.objects.filter(target_edition=edition):
        source_ids = [str(block_id) for block_id in review.source_block_ids]
        target_ids = [str(block_id) for block_id in review.target_block_ids]
        blocks_exist = (
            source_ids
            and target_ids
            and all(block_id in source_index for block_id in source_ids)
            and all(block_id in target_index for block_id in target_ids)
        )
        overlaps = blocks_exist and (
            any(source_index[i] in settled_source for i in source_ids)
            or any(target_index[i] in settled_target for i in target_ids)
        )
        if not blocks_exist or overlaps:
            # The text it judged is gone, or a later review superseded it.
            review.delete()
            dropped += 1
            continue
        confidence, strategy = current.get(review.group_id, (1.0, "review-restored-v1"))
        for source_id in source_ids:
            settled_source.add(source_index[source_id])
            for target_id in target_ids:
                settled_target.add(target_index[target_id])
                rows.append(
                    BlockAlignment(
                        source_edition=source_edition,
                        target_edition=edition,
                        source_block=source_blocks[source_index[source_id]],
                        target_block=target_blocks[target_index[target_id]],
                        group_id=review.group_id,
                        confidence=confidence,
                        strategy=strategy,
                    )
                )
    return SettledAlignment(rows, settled_source, settled_target, dropped)


@shared_task(name="almonium_studio.catalog.tasks.align_edition_to_source", acks_late=True)
def align_edition_to_source(edition_id: str) -> None:
    """Infer which blocks of a standalone edition correspond to the canonical text.

    Built on demand for an independently imported text, never on ingest or
    after a revision. A canonical or parallel edition is aligned by
    construction and is refused here, so every caller can funnel through.

    A rebuild recomputes only what nobody has settled: every group a
    reviewer or the adjudicator accepted is restored from the block ids on
    its review, and the embeddings decide the rest.
    """

    edition = Edition.objects.select_related("work").get(id=edition_id)
    source_edition = edition.inferred_alignment_source
    if source_edition is None:
        raise ValueError(
            "Inferred alignment needs a standalone edition and a canonical edition of "
            "the same work to measure it against"
        )
    if not source_edition.blocks.exists():
        raise ValueError("The canonical edition has no normalized blocks to align")
    split_edition_sentences.run(str(source_edition.id))
    split_edition_sentences.run(edition_id)

    input_hash = _alignment_input_hash(source_edition, edition)
    run, _ = PipelineRun.objects.get_or_create(
        idempotency_key=f"{edition.id}:{input_hash}:align:{ALIGNMENT_PROCESSOR_VERSION}",
        defaults={
            "edition": edition,
            "stage": PipelineRun.Stage.ALIGN,
            "processor_version": ALIGNMENT_PROCESSOR_VERSION,
            "input_hash": input_hash,
        },
    )
    if run.status == PipelineRun.Status.SUCCEEDED:
        return

    run.status = PipelineRun.Status.RUNNING
    run.started_at = timezone.now()
    run.progress = 5
    run.error = ""
    run.save(update_fields=["status", "started_at", "progress", "error", "updated_at"])
    try:
        source_blocks = list(source_edition.blocks.select_related("chapter").exclude(text=""))
        target_blocks = list(edition.blocks.select_related("chapter").exclude(text=""))
        source_vectors = (
            embed_texts([block.text for block in source_blocks]) if source_blocks else []
        )
        run.progress = 35
        run.save(update_fields=["progress", "updated_at"])
        target_vectors = (
            embed_texts([block.text for block in target_blocks]) if target_blocks else []
        )
        run.progress = 65
        run.save(update_fields=["progress", "updated_at"])
        source_by_chapter: dict[int, list[int]] = {}
        target_by_chapter: dict[int, list[int]] = {}
        for index, block in enumerate(source_blocks):
            source_by_chapter.setdefault(block.chapter.sequence, []).append(index)
        for index, block in enumerate(target_blocks):
            target_by_chapter.setdefault(block.chapter.sequence, []).append(index)
        source_chapter_numbers = sorted(source_by_chapter)
        target_chapter_numbers = sorted(target_by_chapter)
        source_chapter_groups = [source_by_chapter[number] for number in source_chapter_numbers]
        target_chapter_groups = [target_by_chapter[number] for number in target_chapter_numbers]
        chapter_alignment_candidates = align_embeddings(
            aggregate_embeddings(source_vectors, source_chapter_groups),
            aggregate_embeddings(target_vectors, target_chapter_groups),
            source_lengths=[
                sum(len(source_blocks[index].text) for index in indices)
                for indices in source_chapter_groups
            ],
            target_lengths=[
                sum(len(target_blocks[index].text) for index in indices)
                for indices in target_chapter_groups
            ],
            minimum_confidence=CHAPTER_ALIGNMENT_MIN_CONFIDENCE,
            skip_penalty=0.08,
        )
        run.progress = 75
        run.save(update_fields=["progress", "updated_at"])
        candidates: list[AlignmentCandidate] = []
        block_candidates_by_chapter_group: list[
            tuple[AlignmentCandidate, list[AlignmentCandidate]]
        ] = []
        for chapter_candidate in chapter_alignment_candidates:
            source_indices = [
                block_index
                for chapter_index in chapter_candidate.source_indices
                for block_index in source_chapter_groups[chapter_index]
            ]
            target_indices = [
                block_index
                for chapter_index in chapter_candidate.target_indices
                for block_index in target_chapter_groups[chapter_index]
            ]
            local_candidates = align_embeddings(
                [source_vectors[index] for index in source_indices],
                [target_vectors[index] for index in target_indices],
                source_lengths=[len(source_blocks[index].text) for index in source_indices],
                target_lengths=[len(target_blocks[index].text) for index in target_indices],
                minimum_confidence=ALIGNMENT_CANDIDATE_MIN_CONFIDENCE,
            )
            global_candidates = [
                AlignmentCandidate(
                    source_indices=tuple(
                        source_indices[index] for index in candidate.source_indices
                    ),
                    target_indices=tuple(
                        target_indices[index] for index in candidate.target_indices
                    ),
                    confidence=candidate.confidence,
                )
                for candidate in local_candidates
            ]
            candidates.extend(global_candidates)
            block_candidates_by_chapter_group.append((chapter_candidate, global_candidates))
        settled = _settled_alignment(edition, source_edition, source_blocks, target_blocks)
        candidates = [
            candidate
            for candidate in candidates
            if settled.source_indices.isdisjoint(candidate.source_indices)
            and settled.target_indices.isdisjoint(candidate.target_indices)
        ]
        matched_source_indices = settled.source_indices | {
            index for candidate in candidates for index in candidate.source_indices
        }
        matched_target_indices = settled.target_indices | {
            index for candidate in candidates for index in candidate.target_indices
        }
        source_coverage = len(matched_source_indices) / len(source_blocks) if source_blocks else 0.0
        target_coverage = len(matched_target_indices) / len(target_blocks) if target_blocks else 0.0
        low_confidence = [
            candidate
            for candidate in candidates
            if candidate.confidence < ALIGNMENT_REVIEW_CONFIDENCE
        ]
        with transaction.atomic():
            run.progress = 85
            run.save(update_fields=["progress", "updated_at"])
            BlockAlignment.objects.filter(target_edition=edition).delete()
            ChapterAlignment.objects.filter(target_edition=edition).delete()
            edition.warnings.filter(code__in=ALIGNMENT_WARNING_CODES).delete()
            chapter_alignment_rows = []
            chapter_mapping_summary = []
            for chapter_candidate, _ in block_candidates_by_chapter_group:
                group_id = uuid.uuid4()
                mapped_source_numbers = [
                    source_chapter_numbers[index] for index in chapter_candidate.source_indices
                ]
                mapped_target_numbers = [
                    target_chapter_numbers[index] for index in chapter_candidate.target_indices
                ]
                chapter_mapping_summary.append(
                    {
                        "source_chapters": mapped_source_numbers,
                        "target_chapters": mapped_target_numbers,
                        "confidence": chapter_candidate.confidence,
                    }
                )
                for source_number in mapped_source_numbers:
                    for target_number in mapped_target_numbers:
                        chapter_alignment_rows.append(
                            ChapterAlignment(
                                source_edition=source_edition,
                                target_edition=edition,
                                source_chapter=source_blocks[
                                    source_by_chapter[source_number][0]
                                ].chapter,
                                target_chapter=target_blocks[
                                    target_by_chapter[target_number][0]
                                ].chapter,
                                group_id=group_id,
                                confidence=chapter_candidate.confidence,
                                strategy="multilingual-embedding-monotonic-chapters-v1",
                            )
                        )
            ChapterAlignment.objects.bulk_create(chapter_alignment_rows, batch_size=500)
            alignment_rows = list(settled.rows)
            for candidate in candidates:
                group_id = uuid.uuid4()
                for source_index in candidate.source_indices:
                    for target_index in candidate.target_indices:
                        alignment_rows.append(
                            BlockAlignment(
                                source_edition=source_edition,
                                target_edition=edition,
                                source_block=source_blocks[source_index],
                                target_block=target_blocks[target_index],
                                group_id=group_id,
                                confidence=candidate.confidence,
                                strategy="multilingual-embedding-monotonic-v2",
                            )
                        )
            BlockAlignment.objects.bulk_create(alignment_rows, batch_size=1000)
            warnings = [
                QAWarning(
                    edition=edition,
                    pipeline_run=run,
                    block=target_blocks[candidate.target_index],
                    code="alignment_low_confidence",
                    severity=QAWarning.Severity.WARNING,
                    message=(
                        "Automatic alignment confidence is "
                        f"{candidate.confidence:.1%}; review this alignment group."
                    ),
                    source_ref=target_blocks[candidate.target_index].source_ref,
                )
                for candidate in low_confidence
            ]
            warnings.extend(
                QAWarning(
                    edition=edition,
                    pipeline_run=run,
                    code="alignment_chapter_low_confidence",
                    severity=QAWarning.Severity.WARNING,
                    message=(
                        "Chapter correspondence confidence is "
                        f"{chapter_candidate.confidence:.1%} for source chapters "
                        + ", ".join(
                            str(source_chapter_numbers[index])
                            for index in chapter_candidate.source_indices
                        )
                        + " "
                        "and target chapters "
                        + ", ".join(
                            str(target_chapter_numbers[index])
                            for index in chapter_candidate.target_indices
                        )
                        + "."
                    ),
                )
                for chapter_candidate in chapter_alignment_candidates
                if chapter_candidate.confidence < ALIGNMENT_REVIEW_CONFIDENCE
            )
            if source_coverage < ALIGNMENT_MIN_COVERAGE or target_coverage < ALIGNMENT_MIN_COVERAGE:
                warnings.append(
                    QAWarning(
                        edition=edition,
                        pipeline_run=run,
                        code="alignment_incomplete",
                        severity=QAWarning.Severity.WARNING,
                        message=(
                            f"Automatic alignment covered {source_coverage:.1%} of source blocks "
                            f"and {target_coverage:.1%} of target blocks."
                        ),
                    )
                )
            QAWarning.objects.bulk_create(warnings, batch_size=1000)
        run.status = PipelineRun.Status.SUCCEEDED
        run.progress = 100
        run.finished_at = timezone.now()
        run.confidence = (
            sum(candidate.confidence for candidate in candidates) / len(candidates)
            if candidates
            else 0.0
        )
        run.summary = {
            "source_blocks": len(source_blocks),
            "target_blocks": len(target_blocks),
            "settled_groups": len({row.group_id for row in settled.rows}),
            "dropped_reviews": settled.dropped_reviews,
            "chapter_groups": len(chapter_alignment_candidates),
            "chapter_mappings": chapter_mapping_summary,
            "alignment_groups": len(candidates),
            "alignment_rows": len(alignment_rows),
            "source_coverage": source_coverage,
            "target_coverage": target_coverage,
            "low_confidence_groups": len(low_confidence),
            "embedding_model": settings.NLP_EMBEDDING_MODEL,
        }
        run.save(
            update_fields=[
                "status",
                "progress",
                "finished_at",
                "confidence",
                "summary",
                "updated_at",
            ]
        )
    except Exception as error:
        run.status = PipelineRun.Status.FAILED
        run.finished_at = timezone.now()
        run.error = str(error)[:10000]
        run.save(update_fields=["status", "finished_at", "error", "updated_at"])
        raise


@shared_task(name="almonium_studio.catalog.tasks.prepare_ai_alignment", acks_late=True)
def prepare_ai_alignment(edition_id: str) -> str:
    """Refresh hierarchical candidates and submit autonomous AI review."""

    from almonium_studio.alignment.ai_alignment import submit_alignment_batch

    align_edition_to_source.run(edition_id)
    ai_run = submit_alignment_batch(edition_id, tier="primary")
    _follow_alignment(ai_run)
    return str(ai_run.id)


def _follow_alignment(ai_run) -> None:
    """What follows an adjudication run: its Batch polled, or its doubtful groups escalated.

    A run on a plan answered directly and is finished when it returns; one in the Batch
    service is polled until it is.
    """

    from almonium_studio.alignment.ai_alignment import submit_alignment_batch
    from almonium_studio.jobs import waiting

    if ai_run.status == AIRun.Status.SUBMITTED:
        if (ai_run.request_payload or {}).get("execution", "batch") == "batch":
            waiting.later(
                poll_ai_alignment_batch.name,
                [str(ai_run.id)],
                seconds=settings.OPENAI_BATCH_POLL_SECONDS,
            )
        return
    uncertain = (ai_run.response_payload or {}).get("uncertain_chapter_group_ids") or []
    if (
        ai_run.status == AIRun.Status.SUCCEEDED
        and ai_run.request_payload.get("tier") == "primary"
        and uncertain
    ):
        _follow_alignment(
            submit_alignment_batch(str(ai_run.edition_id), tier="escalation", group_ids=uncertain)
        )


@shared_task(
    name="almonium_studio.catalog.tasks.poll_ai_alignment_batch",
    bind=True,
    acks_late=True,
    max_retries=1500,
)
def poll_ai_alignment_batch(self, ai_run_id: str) -> None:
    from almonium_studio.ai import gateway
    from almonium_studio.alignment.ai_alignment import complete_alignment_batch
    from almonium_studio.catalog.models import AIRun
    from almonium_studio.jobs import waiting

    ai_run = AIRun.objects.select_related("model_configuration").get(id=ai_run_id)
    if ai_run.status in {AIRun.Status.SUCCEEDED, AIRun.Status.FAILED}:
        return
    try:
        provider = gateway.batch()
        batch = provider.retrieve(ai_run.provider_request_id)
        ai_run.response_payload = {
            **ai_run.response_payload,
            "batch_status": batch.status,
            "request_counts": batch.request_counts.model_dump() if batch.request_counts else {},
        }
        ai_run.save(update_fields=["response_payload", "updated_at"])
        if batch.status == "completed":
            complete_alignment_batch(ai_run, provider.output_lines(batch.output_file_id))
            ai_run.refresh_from_db()
            _follow_alignment(ai_run)
            return
        if batch.status in {"failed", "expired", "cancelled"}:
            raise RuntimeError(f"OpenAI Batch ended with status {batch.status}")
    except Exception as error:
        if getattr(error, "status_code", None) in {429, 500, 502, 503, 504}:
            waiting.run_again(
                self, [ai_run_id], seconds=settings.OPENAI_BATCH_POLL_SECONDS, cause=error
            )
            return
        ai_run.status = AIRun.Status.FAILED
        ai_run.error = str(error)[:10000]
        ai_run.finished_at = timezone.now()
        ai_run.save(update_fields=["status", "error", "finished_at", "updated_at"])
        raise
    waiting.run_again(self, [ai_run_id], seconds=settings.OPENAI_BATCH_POLL_SECONDS)
