"""Closing an edition's review, and settling the warnings its checks raised."""

from __future__ import annotations

import uuid

from django.contrib.auth.models import AbstractBaseUser
from django.db import transaction
from django.utils import timezone

from almonium_studio.catalog.models import Edition, QAWarning, ReviewDecision


@transaction.atomic
def complete_review(
    *, edition: Edition, reviewer: AbstractBaseUser, notes: str = ""
) -> ReviewDecision:
    """Record a review decision and let an edition proceed to the ready state."""

    if edition.status != Edition.Status.REVIEW:
        raise ValueError("Only editions awaiting review can be completed.")

    from almonium_studio.levels.adaptation_quality import adaptation_quality
    from almonium_studio.translations.translation_gate import translation_blocker

    quality = adaptation_quality(edition)
    if blocker := quality.get("adaptation_blocker") or translation_blocker(edition):
        raise ValueError(blocker)

    unresolved_warnings = edition.warnings.exclude(severity=QAWarning.Severity.INFO).filter(
        resolved_at=None
    )
    if unresolved_warnings.exists():
        raise ValueError("Resolve every review item before completing review.")

    actionable_warning_count = edition.warnings.exclude(severity=QAWarning.Severity.INFO).count()
    decision = ReviewDecision.objects.create(
        edition=edition,
        reviewer=reviewer,
        notes=notes,
        source_sha256=edition.source_sha256,
        actionable_warning_count=actionable_warning_count,
    )
    edition.status = Edition.Status.READY
    update_fields = ["status", "updated_at"]
    # The gate just proved every chapter sits at or below the generation
    # target on a current assessment, so a passing review is the editorial
    # statement that the text is at that level. Only a label an editor never
    # set is filled in; an explicit choice stays.
    if quality.get("adaptation_target") and not edition.cefr_level:
        edition.cefr_level = quality["adaptation_target"]
        edition.cefr_level_source = Edition.LevelSource.TARGET
        update_fields += ["cefr_level", "cefr_level_source"]
    edition.save(update_fields=update_fields)
    if quality.get("adaptation_target"):
        from almonium_studio.levels.adaptation_floor import refresh_adaptation_floor

        refresh_adaptation_floor(edition.work)
    return decision


@transaction.atomic
def resolve_review_warning(
    *, edition: Edition, warning_id: uuid.UUID, reviewer: AbstractBaseUser
) -> QAWarning:
    warning = edition.warnings.select_for_update(no_key=True).filter(id=warning_id).first()
    if warning is None:
        raise ValueError("This review item does not belong to the edition.")
    from almonium_studio.levels.adaptation_quality import (
        DIFFICULTY_WARNING,
        adaptation_blocker,
    )

    if warning.code == DIFFICULTY_WARNING and (blocker := adaptation_blocker(edition)):
        raise ValueError(blocker)
    if warning.resolved_at is None:
        warning.resolved_at = timezone.now()
        warning.resolved_by = reviewer
        warning.save(update_fields=["resolved_at", "resolved_by", "updated_at"])
    return warning


@transaction.atomic
def resolve_review_warnings(*, edition: Edition, code: str, reviewer: AbstractBaseUser) -> int:
    """Resolve every open review item of one code; the count resolved.

    The difficulty gate keeps its own rule: its item clears only by a passing
    reassessment, never by hand.
    """

    from almonium_studio.levels.adaptation_quality import (
        DIFFICULTY_WARNING,
        adaptation_blocker,
    )

    if not code:
        raise ValueError("Say which kind of review item to resolve.")
    if code == DIFFICULTY_WARNING and (blocker := adaptation_blocker(edition)):
        raise ValueError(blocker)
    return (
        edition.warnings.select_for_update(no_key=True)
        .filter(code=code, resolved_at=None)
        .exclude(severity=QAWarning.Severity.INFO)
        .update(resolved_at=timezone.now(), resolved_by=reviewer, updated_at=timezone.now())
    )
