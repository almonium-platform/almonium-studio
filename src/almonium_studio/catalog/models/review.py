"""What a check or a reader found in a text, and what was decided about it."""

from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models

from almonium_studio.catalog.models.base import TimestampedModel
from almonium_studio.catalog.models.library import Chapter, ContentBlock, Edition
from almonium_studio.catalog.models.runs import EditionArtifact, PipelineRun


class GlossNote(TimestampedModel):
    """An editorial explanation anchored to an exact version of one prose block."""

    class Scope(models.TextChoices):
        REFERENCE = "REFERENCE", "Reference · translate"
        LANGUAGE = "LANGUAGE", "Language · keep on source"
        MIXED = "MIXED", "Mixed · check in context"

    scope = models.CharField(
        max_length=10, choices=Scope.choices, blank=True, default="", db_default=""
    )

    class Status(models.TextChoices):
        DRAFT = "draft", "Needs review"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    edition = models.ForeignKey(Edition, related_name="glosses", on_delete=models.CASCADE)
    chapter = models.ForeignKey(Chapter, related_name="glosses", on_delete=models.CASCADE)
    block = models.ForeignKey(ContentBlock, related_name="glosses", on_delete=models.CASCADE)
    pipeline_run = models.ForeignKey(
        PipelineRun, related_name="glosses", on_delete=models.SET_NULL, null=True, blank=True
    )
    source_text_hash = models.CharField(max_length=64)
    start_offset = models.PositiveIntegerField()
    end_offset = models.PositiveIntegerField()
    quote = models.TextField()
    body = models.TextField()
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="reviewed_glosses",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["chapter__sequence", "block__sequence", "start_offset", "created_at"]
        indexes = [models.Index(fields=["edition", "status", "chapter"])]


class TextQualityFinding(TimestampedModel):
    """One reviewable source-text anomaly; it never mutates text autonomously."""

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        APPLIED = "applied", "Correction applied"
        DISMISSED = "dismissed", "Dismissed"
        SUPERSEDED = "superseded", "Superseded by a text revision"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    edition = models.ForeignKey(
        Edition,
        related_name="text_quality_findings",
        on_delete=models.CASCADE,
    )
    pipeline_run = models.ForeignKey(
        PipelineRun,
        related_name="text_quality_findings",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    artifact = models.ForeignKey(
        EditionArtifact,
        related_name="text_quality_findings",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    block = models.ForeignKey(
        ContentBlock,
        related_name="text_quality_findings",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    stable_block_id = models.CharField(max_length=80, blank=True)
    input_hash = models.CharField(max_length=64)
    fingerprint = models.CharField(max_length=64)
    code = models.CharField(max_length=100)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN)
    start_offset = models.PositiveIntegerField(null=True, blank=True)
    end_offset = models.PositiveIntegerField(null=True, blank=True)
    original_text = models.TextField(blank=True)
    suggested_text = models.TextField(blank=True)
    confidence = models.FloatField()
    message = models.TextField()
    evidence = models.JSONField(default=dict, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="reviewed_text_quality_findings",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)

    @property
    def can_apply(self) -> bool:
        return (
            self.status == self.Status.OPEN
            and self.block_id is not None
            and self.start_offset is not None
            and self.end_offset is not None
        )

    @property
    def writes_a_correction(self) -> bool:
        """Whether the finding can be written into its block as it stands: its words are
        placed and it names other words to put there.

        A suggestion that repeats the words it was made about names no replacement. On
        25 December 2026 one such finding among 1,464 held the B2 of Os Maias: writing it in
        changed nothing, which a revision refuses, and the refusal took the correction beside
        it along. It is treated as every finding without a replacement is.
        """

        suggested = (self.suggested_text or "").strip()
        return (
            self.can_apply and bool(suggested) and suggested != (self.original_text or "").strip()
        )

    class Meta:
        ordering = ["status", "-confidence", "created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["edition", "input_hash", "fingerprint"],
                name="catalog_text_finding_input_fingerprint_unique",
            )
        ]
        indexes = [
            models.Index(
                fields=["edition", "status", "created_at"],
                name="catalog_text_ed_status_idx",
            )
        ]


class QAWarning(TimestampedModel):
    class Severity(models.TextChoices):
        INFO = "info", "Info"
        WARNING = "warning", "Warning"
        ERROR = "error", "Error"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    edition = models.ForeignKey(Edition, related_name="warnings", on_delete=models.CASCADE)
    pipeline_run = models.ForeignKey(
        PipelineRun,
        related_name="warnings",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
    )
    block = models.ForeignKey(
        ContentBlock,
        related_name="warnings",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    code = models.CharField(max_length=100)
    severity = models.CharField(max_length=10, choices=Severity.choices, default=Severity.WARNING)
    message = models.TextField()
    source_ref = models.CharField(max_length=1000, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="resolved_book_warnings",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ["resolved_at", "-created_at"]
        indexes = [models.Index(fields=["edition", "resolved_at"])]


class ReviewDecision(TimestampedModel):
    """An operator's decision that an imported edition is ready to proceed.

    Decisions are tied to the source hash so a later re-import cannot appear to
    have been reviewed merely because an earlier version was approved.
    """

    class Decision(models.TextChoices):
        COMPLETE = "complete", "Review completed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    edition = models.ForeignKey(Edition, related_name="review_decisions", on_delete=models.CASCADE)
    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="book_review_decisions",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    decision = models.CharField(max_length=20, choices=Decision.choices, default=Decision.COMPLETE)
    notes = models.TextField(blank=True)
    source_sha256 = models.CharField(max_length=64, blank=True)
    actionable_warning_count = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-created_at"]


class UserErrorReport(TimestampedModel):
    class Status(models.TextChoices):
        OPEN = "open", "Open"
        RESOLVED = "resolved", "Resolved"
        DISMISSED = "dismissed", "Dismissed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    edition = models.ForeignKey(Edition, related_name="error_reports", on_delete=models.CASCADE)
    block = models.ForeignKey(
        ContentBlock,
        related_name="error_reports",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    reporter_user_id = models.UUIDField(null=True, blank=True)
    message = models.TextField()
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN)

    class Meta:
        ordering = ["status", "-created_at"]
