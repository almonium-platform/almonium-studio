"""Changing a paragraph of a finished text: the revision is kept and what read it runs again."""

from __future__ import annotations

import logging
import uuid

from django.conf import settings
from django.contrib.auth.models import AbstractBaseUser
from django.db import transaction

from almonium_studio.catalog import book_lock
from almonium_studio.catalog.models import (
    ContentBlock,
    ContentBlockRevision,
    Edition,
    EditionArtifact,
    PipelineRun,
    TextQualityFinding,
    Work,
)

logger = logging.getLogger(__name__)

# Seconds from a change of the text to the refresh of the whole book after it. A level's wording
# pass changes hundreds of paragraphs one by one: on 26 December 2026 each queued a refresh of
# its own, and a novel's, a minute long, filled every worker with copies of the same job.
REFRESH_AFTER = 60


def _record_block_revision(
    *,
    edition: Edition,
    block: ContentBlock,
    revised_text: str,
    editor: AbstractBaseUser,
    notes: str = "",
) -> ContentBlockRevision:
    revised_text = revised_text.strip()
    if not revised_text and block.block_type not in {
        ContentBlock.BlockType.IMAGE,
        ContentBlock.BlockType.SEPARATOR,
    }:
        raise ValueError("Text blocks cannot be empty.")
    if revised_text == block.text:
        raise ValueError("The revised text is unchanged.")

    revision = ContentBlockRevision.objects.create(
        edition=edition,
        block=block,
        stable_block_id=block.block_id,
        editor=editor,
        previous_text=block.text,
        revised_text=revised_text,
        notes=notes,
    )
    block.text = revised_text
    block.sentences = []
    block.save(update_fields=["text", "sentences", "updated_at"])
    return revision


def _finish_text_revision(edition: Edition, changed_block_ids: set[uuid.UUID]) -> None:
    edition.word_count = sum(
        len(text.split()) for text in edition.blocks.values_list("text", flat=True)
    )
    edition.save(update_fields=["word_count", "updated_at"])
    # Translated descriptions depend on source analysis. Reader notes check their
    # own passages on read so an unrelated correction leaves the rest available.
    edition.artifacts.filter(is_current=True).exclude(
        kind__in=(
            EditionArtifact.Kind.CHAPTER_SUMMARY_TRANSLATION,
            EditionArtifact.Kind.READER_TRANSLATION,
        )
    ).update(is_current=False)
    # Fidelity findings on a changed block are placed again by their own path,
    # not dropped: the one an editor applied should not silence its neighbours.
    edition.text_quality_findings.filter(
        status=TextQualityFinding.Status.OPEN,
        block_id__in=changed_block_ids,
    ).exclude(code__startswith="fidelity_").update(status=TextQualityFinding.Status.SUPERSEDED)

    from almonium_studio.catalog.tasks import refresh_edition_after_revision
    from almonium_studio.jobs import waiting

    transaction.on_commit(
        lambda: waiting.once(
            refresh_edition_after_revision.name, [str(edition.id)], seconds=REFRESH_AFTER
        )
    )
    if edition.is_parallel_translation:
        from almonium_studio.translations.translation_cefr import queue

        transaction.on_commit(lambda: queue(edition.pk), robust=True)
    else:
        _requeue_analysis_after_commit(edition)


@transaction.atomic
def revise_block_text(
    *,
    edition: Edition,
    block_id: uuid.UUID,
    revised_text: str,
    editor: AbstractBaseUser,
    notes: str = "",
) -> ContentBlockRevision:
    book_lock.take(edition)
    block = (
        ContentBlock.objects.select_for_update(no_key=True)
        .filter(id=block_id, edition=edition)
        .first()
    )
    if block is None:
        raise ValueError("The target block does not belong to this edition.")
    revision = _record_block_revision(
        edition=edition,
        block=block,
        revised_text=revised_text,
        editor=editor,
        notes=notes,
    )
    _finish_text_revision(edition, {block.id})
    return revision


@transaction.atomic
def revise_by_hand(*, edition: Edition, block_id: uuid.UUID, **revision) -> ContentBlockRevision:
    """A person's own wording of a paragraph; in a translation both editors then read it.

    The production that corrects a translation sends its rewritten chapters to the editors
    itself. Nothing did that for a paragraph typed on the page: a serious finding on it stayed
    open, and the timer took the finding for one a production had already answered.
    Only the changed paragraph is paid for (``translation_review.read_by_both``).
    """

    from almonium_studio.translations.tasks import review_edition_translation
    from almonium_studio.translations.translation_gate import read_since_written

    revised = revise_block_text(edition=edition, block_id=block_id, **revision)
    if (
        edition.edition_type == Edition.EditionType.MACHINE_TRANSLATION
        and edition.reader_supplements is None
        and read_since_written(edition)
    ):
        chapter = revised.block.chapter.sequence
        transaction.on_commit(lambda: review_edition_translation.delay(str(edition.id), [chapter]))
    return revised


@transaction.atomic
def remove_block(
    *,
    edition: Edition,
    block_id: uuid.UUID,
    editor: AbstractBaseUser,
    notes: str = "",
) -> ContentBlockRevision:
    """Take a block out of the edition; the revision keeps its text for the audit trail.

    Findings on the block are superseded rather than left pointing at nothing,
    and a chapter emptied by the removal goes with it, so the reader never
    lands on a blank page.
    """

    book_lock.take(edition)

    block = (
        ContentBlock.objects.select_for_update(no_key=True)
        .select_related("chapter")
        .filter(id=block_id, edition=edition)
        .first()
    )
    if block is None:
        raise ValueError("The target block does not belong to this edition.")
    revision = ContentBlockRevision.objects.create(
        edition=edition,
        stable_block_id=block.block_id,
        editor=editor,
        previous_text=block.text,
        revised_text="",
        notes=notes or f"Removed block {block.block_id}.",
    )
    edition.text_quality_findings.filter(status=TextQualityFinding.Status.OPEN, block=block).update(
        status=TextQualityFinding.Status.SUPERSEDED
    )
    chapter = block.chapter
    block.delete()
    if not chapter.blocks.exists():
        chapter.delete()
    _finish_text_revision(edition, set())
    return revision


def _requeue_analysis_after_commit(edition: Edition) -> None:
    """Text just changed: keep the difficulty verdict if the change is a phrase, re-judge if not.

    Every text revision ends here, whether an editor typed it or applied a
    finding. Only an edition that has been judged before is touched: a fix
    never starts the first paid analysis of a book, and a private work has no analysis to refresh.
    Parallel translations refresh separately. When a window changed by
    more than a phrase, the re-read reuses every validated window whose text
    did not move, so only the changed chapters are billed.

    The audit is not re-run here either. Its own suggestions carry it
    forward; a hand edit leaves it stale and the page says what a re-read
    would cost.
    """

    if (
        edition.work.visibility != Work.Visibility.PUBLIC
        or edition.is_parallel_translation
        or not edition.pipeline_runs.filter(stage=PipelineRun.Stage.CHAPTER_ANALYSIS).exists()
    ):
        return

    def refresh() -> None:
        from almonium_studio.difficulty.chapter_analysis import (
            carry_analysis_forward,
            queue_analysis,
        )

        # The judges keep their reading of a chapter over a phrase too; where they are the
        # analysis, the run queued below then reads only the chapters that changed by more.
        if settings.DIFFICULTY_JUDGES or edition.edition_type == Edition.EditionType.ADAPTATION:
            from almonium_studio.levels.adaptation_wording import carry_wording_forward

            carry_wording_forward(edition)
        try:
            if carry_analysis_forward(edition) is None:
                queue_analysis(str(edition.id))
        except ValueError as error:
            logger.warning("Could not refresh chapter analysis for %s: %s", edition.id, error)

    transaction.on_commit(refresh)
