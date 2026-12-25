"""Which paragraph and sentence of one edition answers which of another."""

from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models

from almonium_studio.catalog.models.base import TimestampedModel
from almonium_studio.catalog.models.library import Chapter, ContentBlock, Edition
from almonium_studio.catalog.models.runs import AIRun


class BlockAlignment(TimestampedModel):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    source_edition = models.ForeignKey(
        Edition,
        related_name="source_alignments",
        on_delete=models.CASCADE,
    )
    target_edition = models.ForeignKey(
        Edition,
        related_name="target_alignments",
        on_delete=models.CASCADE,
    )
    source_block = models.ForeignKey(
        ContentBlock,
        related_name="outgoing_alignments",
        on_delete=models.CASCADE,
    )
    target_block = models.ForeignKey(
        ContentBlock,
        related_name="incoming_alignments",
        on_delete=models.CASCADE,
    )
    group_id = models.UUIDField(default=uuid.uuid4, editable=False)
    confidence = models.FloatField()
    strategy = models.CharField(max_length=80)

    class Meta:
        ordering = ["target_edition", "target_block__sequence"]
        constraints = [
            models.UniqueConstraint(
                fields=["source_edition", "target_edition", "source_block", "target_block"],
                name="catalog_alignment_block_pair_unique",
            )
        ]
        indexes = [models.Index(fields=["source_edition", "target_edition", "confidence"])]


class ChapterAlignment(TimestampedModel):
    """A persisted many-to-many chapter correspondence group."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    source_edition = models.ForeignKey(
        Edition,
        related_name="source_chapter_alignments",
        on_delete=models.CASCADE,
    )
    target_edition = models.ForeignKey(
        Edition,
        related_name="target_chapter_alignments",
        on_delete=models.CASCADE,
    )
    source_chapter = models.ForeignKey(
        Chapter,
        related_name="outgoing_alignments",
        on_delete=models.CASCADE,
    )
    target_chapter = models.ForeignKey(
        Chapter,
        related_name="incoming_alignments",
        on_delete=models.CASCADE,
    )
    group_id = models.UUIDField(default=uuid.uuid4, editable=False)
    confidence = models.FloatField()
    strategy = models.CharField(max_length=80)

    class Meta:
        ordering = ["target_edition", "target_chapter__sequence", "source_chapter__sequence"]
        constraints = [
            models.UniqueConstraint(
                fields=[
                    "source_edition",
                    "target_edition",
                    "source_chapter",
                    "target_chapter",
                ],
                name="catalog_alignment_chapter_pair_unique",
            )
        ]
        indexes = [models.Index(fields=["source_edition", "target_edition", "confidence"])]


class AlignmentGroupReview(TimestampedModel):
    class Decision(models.TextChoices):
        ACCEPTED = "accepted", "Accepted"
        REPAIRED = "repaired", "Manually repaired"
        AI_ACCEPTED = "ai_accepted", "AI accepted"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    target_edition = models.ForeignKey(
        Edition,
        related_name="alignment_group_reviews",
        on_delete=models.CASCADE,
    )
    group_id = models.UUIDField()
    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="alignment_group_reviews",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    decision = models.CharField(max_length=20, choices=Decision.choices)
    source_block_ids = models.JSONField(default=list)
    target_block_ids = models.JSONField(default=list)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["target_edition", "group_id"],
                name="catalog_alignment_review_edition_group_unique",
            )
        ]


class ReaderAlignmentRevision(models.Model):
    """Changes to an edition's alignment inputs and evidence, including bulk writes."""

    edition_id = models.UUIDField(primary_key=True)
    revision = models.PositiveBigIntegerField(default=0)


class ReaderAlignmentPair(models.Model):
    """The revisions used by the reader's chapter records for an unordered edition pair."""

    # The previous slot can still delete editions before it knows these tables.
    first = models.ForeignKey(
        Edition, on_delete=models.CASCADE, related_name="+", db_constraint=False
    )
    second = models.ForeignKey(
        Edition, on_delete=models.CASCADE, related_name="+", db_constraint=False
    )
    selector = models.CharField(max_length=64)
    first_revision = models.PositiveBigIntegerField()
    second_revision = models.PositiveBigIntegerField()
    # False: at these revisions the two cannot be read side by side. Kept so that nothing reads
    # both books again to learn it. The database fills it for a slot that does not know it.
    complete = models.BooleanField(db_default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["first", "second"], name="reader_alignment_pair_once"),
            models.CheckConstraint(
                condition=models.Q(first__lt=models.F("second")), name="reader_alignment_pair_order"
            ),
        ]


class ReaderAlignmentChapter(models.Model):
    """Selected paragraph mappings for a chapter of the pair's first edition."""

    pair = models.ForeignKey(ReaderAlignmentPair, on_delete=models.CASCADE, related_name="chapters")
    chapter = models.ForeignKey(
        Chapter, on_delete=models.CASCADE, related_name="+", db_constraint=False
    )
    rows = models.JSONField(default=dict)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["pair", "chapter"], name="reader_alignment_chapter_once"
            ),
        ]


class AlignmentJudgment(TimestampedModel):
    """A model's grouping of one stretch offline sentence alignment left unconfirmed.

    Bought once and found again by ``identity``: a hash of the adjudication version, the
    model, the two languages and the stretch's own clauses, never of a block, an edition or
    a run (alignment/sentence_adjudication.py). ``groups`` holds clause indexes only, no book
    text; it is null while no usable answer has been given, and ``attempts`` counts the
    times the stretch was asked, so a stretch the model cannot answer is not asked forever.
    Part of the AI ledger: it stays in the environment that paid for it, and the artifacts
    made from it travel.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    identity = models.CharField(max_length=64, unique=True)
    processor_version = models.CharField(max_length=80)
    groups = models.JSONField(null=True, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    ai_run = models.ForeignKey(
        AIRun,
        related_name="alignment_judgments",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ["-created_at"]
