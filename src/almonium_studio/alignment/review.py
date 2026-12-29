"""A person's decisions on an alignment: accepting, repairing, and filling a gap."""

from __future__ import annotations

import uuid

from django.contrib.auth.models import AbstractBaseUser
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from almonium_studio.catalog import book_lock
from almonium_studio.catalog.models import (
    AlignmentGroupReview,
    BlockAlignment,
    ChapterAlignment,
    ContentBlock,
    Edition,
)
from almonium_studio.jobs import outbox


@transaction.atomic
def review_alignment_group(
    *, edition: Edition, group_id: uuid.UUID, reviewer: AbstractBaseUser, notes: str = ""
) -> AlignmentGroupReview:
    alignments = list(
        BlockAlignment.objects.filter(target_edition=edition, group_id=group_id).select_related(
            "source_block", "target_block"
        )
    )
    if not alignments:
        raise ValueError("This alignment group no longer exists.")
    source_ids = sorted({str(alignment.source_block_id) for alignment in alignments})
    target_ids = sorted({str(alignment.target_block_id) for alignment in alignments})
    review, _ = AlignmentGroupReview.objects.update_or_create(
        target_edition=edition,
        group_id=group_id,
        defaults={
            "reviewer": reviewer,
            "decision": AlignmentGroupReview.Decision.ACCEPTED,
            "source_block_ids": source_ids,
            "target_block_ids": target_ids,
            "notes": notes,
        },
    )
    edition.warnings.filter(
        code="alignment_low_confidence",
        block_id__in=target_ids,
        resolved_at=None,
    ).update(resolved_at=timezone.now(), resolved_by=reviewer)
    return review


@transaction.atomic
def review_alignment_chapter(
    *,
    edition: Edition,
    chapter: int,
    reviewer: AbstractBaseUser,
    notes: str,
) -> int:
    if not notes:
        raise ValueError("Add an audit note before accepting a chapter.")
    group_ids = list(
        BlockAlignment.objects.filter(
            target_edition=edition,
            target_block__chapter__sequence=chapter,
        )
        .values_list("group_id", flat=True)
        .distinct()
    )
    if not group_ids:
        raise ValueError("This chapter has no alignment groups to accept.")
    for group_id in group_ids:
        review_alignment_group(
            edition=edition,
            group_id=group_id,
            reviewer=reviewer,
            notes=notes,
        )
    return len(group_ids)


@transaction.atomic
def confirm_ai_alignment_groups(*, edition: Edition, reviewer: AbstractBaseUser) -> int:
    """Add one staff audit decision to every still-current AI-approved group."""

    current_group_ids = BlockAlignment.objects.filter(target_edition=edition).values_list(
        "group_id", flat=True
    )
    reviews = list(
        AlignmentGroupReview.objects.filter(
            target_edition=edition,
            group_id__in=current_group_ids,
            decision=AlignmentGroupReview.Decision.AI_ACCEPTED,
        )
    )
    now = timezone.now()
    for review in reviews:
        review.decision = AlignmentGroupReview.Decision.ACCEPTED
        review.reviewer = reviewer
        review.notes = f"{review.notes}\nBulk-confirmed from the AI-safe set.".strip()
        review.updated_at = now
    AlignmentGroupReview.objects.bulk_update(
        reviews,
        ["decision", "reviewer", "notes", "updated_at"],
        batch_size=500,
    )
    return len(reviews)


@transaction.atomic
def repair_alignment_group(
    *,
    edition: Edition,
    source_block_ids: list[uuid.UUID],
    target_block_ids: list[uuid.UUID],
    reviewer: AbstractBaseUser,
    notes: str = "",
) -> AlignmentGroupReview:
    source_edition = edition.inferred_alignment_source
    if source_edition is None:
        raise ValueError("This edition has no canonical text to align against.")
    if not source_block_ids or not target_block_ids:
        raise ValueError("Select at least one source block and one target block.")

    source_blocks = list(
        ContentBlock.objects.filter(
            id__in=source_block_ids,
            edition=source_edition,
        ).select_related("chapter")
    )
    target_blocks = list(
        ContentBlock.objects.filter(id__in=target_block_ids, edition=edition).select_related(
            "chapter"
        )
    )
    if len(source_blocks) != len(set(source_block_ids)):
        raise ValueError("One or more selected source blocks are invalid.")
    if len(target_blocks) != len(set(target_block_ids)):
        raise ValueError("One or more selected target blocks are invalid.")
    target_chapters = {block.chapter_id for block in target_blocks}
    if len(target_chapters) != 1:
        raise ValueError("Manual target blocks must belong to one chapter.")
    allowed_source_chapters = set(
        ChapterAlignment.objects.filter(
            target_edition=edition,
            target_chapter_id__in=target_chapters,
        ).values_list("source_chapter_id", flat=True)
    )
    if not allowed_source_chapters:
        target_sequence = target_blocks[0].chapter.sequence
        allowed_source_chapters = set(
            source_edition.chapters.filter(sequence=target_sequence).values_list("id", flat=True)
        )
    if any(block.chapter_id not in allowed_source_chapters for block in source_blocks):
        raise ValueError("Source blocks must belong to chapters mapped to the target chapter.")

    affected_group_ids = (
        BlockAlignment.objects.filter(target_edition=edition)
        .filter(Q(source_block_id__in=source_block_ids) | Q(target_block_id__in=target_block_ids))
        .values_list("group_id", flat=True)
    )
    BlockAlignment.objects.filter(
        target_edition=edition,
        group_id__in=list(affected_group_ids),
    ).delete()

    group_id = uuid.uuid4()
    BlockAlignment.objects.bulk_create(
        [
            BlockAlignment(
                source_edition=source_edition,
                target_edition=edition,
                source_block=source_block,
                target_block=target_block,
                group_id=group_id,
                confidence=1.0,
                strategy="human-reviewed-v1",
            )
            for source_block in source_blocks
            for target_block in target_blocks
        ]
    )
    review = AlignmentGroupReview.objects.create(
        target_edition=edition,
        group_id=group_id,
        reviewer=reviewer,
        decision=AlignmentGroupReview.Decision.REPAIRED,
        source_block_ids=sorted(str(block.id) for block in source_blocks),
        target_block_ids=sorted(str(block.id) for block in target_blocks),
        notes=notes,
    )
    edition.warnings.filter(
        code="alignment_low_confidence",
        block__in=target_blocks,
        resolved_at=None,
    ).update(resolved_at=timezone.now(), resolved_by=reviewer)
    return review


@transaction.atomic
def translate_coverage_gap(
    *,
    edition: Edition,
    source_block_id: uuid.UUID,
    target_chapter_sequence: int,
    translated_text: str,
    editor: AbstractBaseUser,
    notes: str = "",
) -> ContentBlock:
    """Create and align a manually translated target block for a source-only gap."""

    book_lock.take(edition)

    source_edition = edition.inferred_alignment_source
    if source_edition is None:
        raise ValueError("This edition has no canonical text to translate from.")
    translated_text = translated_text.strip()
    if not translated_text:
        raise ValueError("Enter the translated text.")

    source_block = (
        ContentBlock.objects.select_for_update(no_key=True)
        .select_related("chapter")
        .filter(id=source_block_id, edition=source_edition)
        .first()
    )
    if source_block is None:
        raise ValueError("The source block does not belong to the canonical edition.")
    if BlockAlignment.objects.filter(
        target_edition=edition,
        source_block=source_block,
    ).exists():
        raise ValueError("This source block is already aligned and is no longer a coverage gap.")

    target_chapter = edition.chapters.filter(sequence=target_chapter_sequence).first()
    if target_chapter is None:
        raise ValueError("The selected target chapter does not belong to this edition.")
    mapped_source_chapter_ids = set(
        ChapterAlignment.objects.filter(
            target_edition=edition,
            target_chapter=target_chapter,
        ).values_list("source_chapter_id", flat=True)
    )
    if not mapped_source_chapter_ids:
        mapped_source_chapter_ids = set(
            source_edition.chapters.filter(sequence=target_chapter.sequence).values_list(
                "id", flat=True
            )
        )
    if source_block.chapter_id not in mapped_source_chapter_ids:
        raise ValueError("The source block is not mapped to the selected target chapter.")

    target_blocks = list(
        ContentBlock.objects.select_for_update(no_key=True)
        .filter(chapter=target_chapter)
        .order_by("sequence")
    )
    neighboring_alignments = BlockAlignment.objects.filter(
        target_edition=edition,
        source_block__chapter_id=source_block.chapter_id,
        target_block__chapter=target_chapter,
    ).select_related("source_block", "target_block")
    preceding_sequences = [
        alignment.target_block.sequence
        for alignment in neighboring_alignments
        if alignment.source_block.sequence < source_block.sequence
    ]
    following_sequences = [
        alignment.target_block.sequence
        for alignment in neighboring_alignments
        if alignment.source_block.sequence > source_block.sequence
    ]
    if preceding_sequences:
        insertion_sequence = max(preceding_sequences) + 1
    elif following_sequences:
        insertion_sequence = min(following_sequences)
    else:
        insertion_sequence = len(target_blocks) + 1

    blocks_to_shift = [block for block in target_blocks if block.sequence >= insertion_sequence]
    temporary_sequence = max((block.sequence for block in target_blocks), default=0) + 1
    for index, block in enumerate(blocks_to_shift):
        ContentBlock.objects.filter(id=block.id).update(sequence=temporary_sequence + index)
    for block in blocks_to_shift:
        ContentBlock.objects.filter(id=block.id).update(sequence=block.sequence + 1)

    target_block = ContentBlock.objects.create(
        edition=edition,
        chapter=target_chapter,
        block_id=f"manual.{uuid.uuid4().hex}",
        sequence=insertion_sequence,
        block_type=source_block.block_type,
        text=translated_text,
        sentences=[],
        source_ref=f"manual-translation:{source_block.id}",
        attributes={
            "manual_translation": {
                "source_block_id": str(source_block.id),
                "editor_id": str(editor.pk),
            }
        },
    )
    group_id = uuid.uuid4()
    BlockAlignment.objects.create(
        source_edition=source_edition,
        target_edition=edition,
        source_block=source_block,
        target_block=target_block,
        group_id=group_id,
        confidence=1.0,
        strategy="human-translation-v1",
    )
    AlignmentGroupReview.objects.create(
        target_edition=edition,
        group_id=group_id,
        reviewer=editor,
        decision=AlignmentGroupReview.Decision.REPAIRED,
        source_block_ids=[str(source_block.id)],
        target_block_ids=[str(target_block.id)],
        notes=notes or "Manually translated a source-only coverage gap.",
    )
    edition.word_count = sum(
        len(text.split()) for text in edition.blocks.values_list("text", flat=True)
    )
    edition.save(update_fields=["word_count", "updated_at"])

    from almonium_studio.catalog.tasks import split_edition_sentences

    outbox.enqueue(split_edition_sentences, str(edition.id))
    return target_block
