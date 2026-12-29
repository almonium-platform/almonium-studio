"""What is done with a finding in a text: applied, dismissed, reopened."""

from __future__ import annotations

import uuid

from django.contrib.auth.models import AbstractBaseUser
from django.db import transaction
from django.utils import timezone

from almonium_studio.ai.second_writer import note_in_place
from almonium_studio.catalog import book_lock
from almonium_studio.catalog.models import (
    ContentBlock,
    ContentBlockRevision,
    Edition,
    TextQualityFinding,
)
from almonium_studio.catalog.text_revisions import (
    _finish_text_revision,
    _record_block_revision,
    revise_block_text,
)

BULK_DETACHED_INITIAL_MIN_CONFIDENCE = 0.9


@transaction.atomic
def apply_text_quality_finding(
    *,
    edition: Edition,
    finding_id: uuid.UUID,
    replacement: str,
    reviewer: AbstractBaseUser,
    notes: str = "",
) -> ContentBlockRevision:
    book_lock.take(edition)
    finding = (
        TextQualityFinding.objects.select_for_update(of=("self",), no_key=True)
        .select_related("block")
        .filter(id=finding_id, edition=edition)
        .first()
    )
    if finding is None:
        raise ValueError("This source-text finding does not belong to the edition.")
    if finding.status != TextQualityFinding.Status.OPEN:
        raise ValueError("This source-text finding is no longer open.")
    if finding.block is None or finding.start_offset is None or finding.end_offset is None:
        raise ValueError("This finding requires manual block inspection rather than inline repair.")
    current = finding.block.text[finding.start_offset : finding.end_offset]
    if current != finding.original_text:
        raise ValueError("The block changed after this finding was generated; run source QA again.")
    verbatim = replacement.strip() == (finding.suggested_text or "").strip()
    revised_text = (
        finding.block.text[: finding.start_offset]
        + replacement
        + finding.block.text[finding.end_offset :]
    )
    revision = revise_block_text(
        edition=edition,
        block_id=finding.block_id,
        revised_text=revised_text,
        editor=reviewer,
        notes=notes or f"Applied source-QA finding {finding.code}.",
    )
    finding.status = TextQualityFinding.Status.APPLIED
    finding.suggested_text = replacement
    finding.reviewed_by = reviewer
    finding.reviewed_at = timezone.now()
    finding.save(
        update_fields=[
            "status",
            "suggested_text",
            "reviewed_by",
            "reviewed_at",
            "updated_at",
        ]
    )
    _after_fidelity_decision(edition, finding, verbatim=verbatim)
    return revision


def _after_fidelity_decision(
    edition: Edition, finding: TextQualityFinding, *, verbatim: bool = False
) -> None:
    """Applying or dismissing a fidelity finding can change whether the level is reached."""

    if not finding.code.startswith("fidelity_"):
        return
    from almonium_studio.levels.adaptation_floor import refresh_adaptation_floor
    from almonium_studio.levels.fidelity_audit import (
        carry_audit_forward,
        relocate_fidelity_findings,
    )

    if finding.status == TextQualityFinding.Status.APPLIED:
        relocate_fidelity_findings(edition, [finding.block_id])
        if verbatim:
            carry_audit_forward(edition, [finding])
    refresh_adaptation_floor(edition.work)


def _fidelity_findings(edition: Edition, severities: list[str]):
    return (
        TextQualityFinding.objects.select_for_update(of=("self",), no_key=True)
        .select_related("block")
        .filter(
            edition=edition,
            status=TextQualityFinding.Status.OPEN,
            code__in=[f"fidelity_{severity}" for severity in severities],
        )
        .order_by("stable_block_id", "-start_offset")
    )


@transaction.atomic
def apply_fidelity_findings(
    *,
    edition: Edition,
    reviewer: AbstractBaseUser | None,
    severities: list[str],
    only: set[uuid.UUID] | None = None,
    carry: bool = True,
) -> int:
    """Apply every open fidelity suggestion that can be placed in its block, one revision per block.

    Findings in one block are applied from the end of the block backwards so
    earlier offsets stay true; two that overlap are left open for a hand edit.
    ``only`` narrows them to the findings named. With ``carry`` the audit is
    kept current over its own words, as an editor's bulk apply does; without
    it the changed chapters are left for the auditors to read again, which is
    what a book nobody reads needs.
    """

    book_lock.take(edition)

    findings = [
        finding
        for finding in _fidelity_findings(edition, severities)
        if finding.writes_a_correction and (only is None or finding.id in only)
    ]
    if not findings:
        raise ValueError("There is no fidelity suggestion that can be applied as it stands.")
    by_block: dict = {}
    for finding in findings:
        by_block.setdefault(finding.block_id, []).append(finding)
    blocks = {
        block.id: block
        for block in ContentBlock.objects.select_for_update(no_key=True).filter(
            edition=edition, id__in=list(by_block)
        )
    }
    originals = (
        dict(
            edition.source_edition.blocks.filter(
                block_id__in=[block.block_id for block in blocks.values()]
            ).values_list("block_id", "text")
        )
        if edition.source_edition_id
        else {}
    )
    reviewed_at = timezone.now()
    applied = 0
    changed_blocks = set()
    for block_id, group in by_block.items():
        block = blocks[block_id]
        text = block.text
        cursor = len(text)
        notes, written = [], []
        for finding in group:  # highest offset first
            if finding.end_offset > cursor:
                continue  # overlaps one already applied; stays open
            if text[finding.start_offset : finding.end_offset] != finding.original_text:
                raise ValueError("The text changed after this audit; audit it again.")
            text = (
                text[: finding.start_offset] + finding.suggested_text + text[finding.end_offset :]
            )
            cursor = finding.start_offset
            notes.append(f"{finding.original_text!r} → {finding.suggested_text!r}")
            written.append(finding)
        if not notes or text.strip() == block.text:
            continue  # the paragraph would read as it does: nothing is written, they stay open
        if note_in_place(text, originals.get(block.block_id, block.text)):
            # O Cortiço in Spanish, 24 December 2026: the suggestion for a paragraph the
            # translator had refused was "[Pasaje omitido en esta edición.]", and it was
            # written in. A paragraph is never corrected into a line about itself.
            continue
        for finding in written:
            finding.status = TextQualityFinding.Status.APPLIED
            finding.reviewed_by = reviewer
            finding.reviewed_at = reviewed_at
            finding.save(update_fields=["status", "reviewed_by", "reviewed_at", "updated_at"])
            applied += 1
        changed_blocks.add(block_id)
        _record_block_revision(
            edition=edition,
            block=block,
            revised_text=text,
            editor=reviewer,
            notes="Applied fidelity audit suggestions: " + "; ".join(reversed(notes)),
        )
    if not changed_blocks:
        return 0
    _finish_text_revision(edition, changed_blocks)
    from almonium_studio.levels.adaptation_floor import refresh_adaptation_floor
    from almonium_studio.levels.fidelity_audit import (
        carry_audit_forward,
        relocate_fidelity_findings,
    )

    relocate_fidelity_findings(edition, list(changed_blocks))
    if carry:
        carry_audit_forward(
            edition, [f for group in by_block.values() for f in group if f.status == "applied"]
        )
    refresh_adaptation_floor(edition.work)
    return applied


@transaction.atomic
def dismiss_fidelity_findings(
    *, edition: Edition, reviewer: AbstractBaseUser, severities: list[str]
) -> int:
    """Record that the adapted wording keeps the author's meaning for every open finding named."""

    findings = list(_fidelity_findings(edition, severities))
    if not findings:
        raise ValueError("There is no open fidelity finding to dismiss.")
    reviewed_at = timezone.now()
    for finding in findings:
        finding.status = TextQualityFinding.Status.DISMISSED
        finding.reviewed_by = reviewer
        finding.reviewed_at = reviewed_at
        finding.save(update_fields=["status", "reviewed_by", "reviewed_at", "updated_at"])
    from almonium_studio.levels.adaptation_floor import refresh_adaptation_floor

    refresh_adaptation_floor(edition.work)
    return len(findings)


@transaction.atomic
def apply_high_confidence_detached_initials(
    *, edition: Edition, reviewer: AbstractBaseUser
) -> list[ContentBlockRevision]:
    book_lock.take(edition)
    findings = list(
        TextQualityFinding.objects.select_for_update(of=("self",), no_key=True)
        .filter(
            edition=edition,
            status=TextQualityFinding.Status.OPEN,
            code="detached_initial",
            confidence__gte=BULK_DETACHED_INITIAL_MIN_CONFIDENCE,
            block__isnull=False,
            start_offset__isnull=False,
            end_offset__isnull=False,
        )
        .order_by("stable_block_id")
    )
    if not findings:
        raise ValueError("There are no high-confidence detached initials to approve.")

    block_ids = [finding.block_id for finding in findings]
    if len(block_ids) != len(set(block_ids)):
        raise ValueError("Multiple detached-initial findings target the same block; rescan first.")
    blocks = {
        block.id: block
        for block in ContentBlock.objects.select_for_update(no_key=True).filter(
            edition=edition,
            id__in=block_ids,
        )
    }
    for finding in findings:
        block = blocks.get(finding.block_id)
        if block is None:
            raise ValueError("A detached-initial finding no longer has a current block.")
        current = block.text[finding.start_offset : finding.end_offset]
        if current != finding.original_text:
            raise ValueError("The text changed after this scan; run source QA again.")
        if not finding.suggested_text:
            raise ValueError("A detached-initial finding has no proposed replacement.")

    reviewed_at = timezone.now()
    revisions = []
    for finding in findings:
        block = blocks[finding.block_id]
        revised_text = (
            block.text[: finding.start_offset]
            + finding.suggested_text
            + block.text[finding.end_offset :]
        )
        revisions.append(
            _record_block_revision(
                edition=edition,
                block=block,
                revised_text=revised_text,
                editor=reviewer,
                notes=(
                    "Bulk-approved high-confidence detached initial "
                    f"{finding.original_text!r} → {finding.suggested_text!r}."
                ),
            )
        )
        finding.status = TextQualityFinding.Status.APPLIED
        finding.reviewed_by = reviewer
        finding.reviewed_at = reviewed_at
        finding.save(update_fields=["status", "reviewed_by", "reviewed_at", "updated_at"])

    _finish_text_revision(edition, set(block_ids))
    return revisions


@transaction.atomic
def dismiss_text_quality_finding(
    *, edition: Edition, finding_id: uuid.UUID, reviewer: AbstractBaseUser
) -> TextQualityFinding:
    finding = (
        TextQualityFinding.objects.select_for_update(no_key=True)
        .filter(
            id=finding_id,
            edition=edition,
        )
        .first()
    )
    if finding is None:
        raise ValueError("This source-text finding does not belong to the edition.")
    if finding.status == TextQualityFinding.Status.OPEN:
        finding.status = TextQualityFinding.Status.DISMISSED
        finding.reviewed_by = reviewer
        finding.reviewed_at = timezone.now()
        finding.save(update_fields=["status", "reviewed_by", "reviewed_at", "updated_at"])
        _after_fidelity_decision(edition, finding)
    return finding


@transaction.atomic
def reopen_text_quality_finding(
    *, edition: Edition, finding_id: uuid.UUID, reviewer: AbstractBaseUser
) -> TextQualityFinding:
    """A dismissal is a decision, not a deletion: it can be taken back while the text stands."""

    finding = (
        TextQualityFinding.objects.select_for_update(no_key=True)
        .select_related("block")
        .filter(id=finding_id, edition=edition)
        .first()
    )
    if finding is None:
        raise ValueError("This finding does not belong to the edition.")
    if finding.status != TextQualityFinding.Status.DISMISSED:
        raise ValueError("Only a dismissed finding can be reopened.")
    if finding.block is None or (
        finding.start_offset is not None
        and finding.block.text[finding.start_offset : finding.end_offset] != finding.original_text
    ):
        raise ValueError("The block changed since this finding was made; audit again instead.")
    finding.status = TextQualityFinding.Status.OPEN
    finding.reviewed_by = reviewer
    finding.reviewed_at = timezone.now()
    finding.save(update_fields=["status", "reviewed_by", "reviewed_at", "updated_at"])
    _after_fidelity_decision(edition, finding)
    return finding


@transaction.atomic
def apply_finding_with_block_text(
    *,
    edition: Edition,
    finding_id: uuid.UUID,
    revised_text: str,
    reviewer: AbstractBaseUser,
    notes: str = "",
) -> ContentBlockRevision:
    """Close a finding whose span could not be placed by rewriting its block by hand."""

    book_lock.take(edition)

    finding = (
        TextQualityFinding.objects.select_for_update(of=("self",), no_key=True)
        .select_related("block")
        .filter(id=finding_id, edition=edition)
        .first()
    )
    if finding is None:
        raise ValueError("This finding does not belong to the edition.")
    if finding.status != TextQualityFinding.Status.OPEN or finding.block is None:
        raise ValueError("This finding is no longer open.")
    revision = revise_block_text(
        edition=edition,
        block_id=finding.block_id,
        revised_text=revised_text,
        editor=reviewer,
        notes=notes or f"Hand edit closing {finding.code} finding on {finding.stable_block_id}.",
    )
    finding.status = TextQualityFinding.Status.APPLIED
    finding.reviewed_by = reviewer
    finding.reviewed_at = timezone.now()
    finding.save(update_fields=["status", "reviewed_by", "reviewed_at", "updated_at"])
    _after_fidelity_decision(edition, finding, verbatim=False)
    return revision
