"""Hold a finished text of ours to one spelling, where it stands.

A level or a translation written before the model's answer was respelled as it came in
(22 December 2026) may write "colour" in one paragraph and "color" in the next. Its words
are changed in place with ``text_cleanup.clean``: every reading, audit, review and link that
was paid for is filed again under the new text, and a change that would cost an edition its
status, a level or a chapter description is refused. No model is asked.

Only what we wrote is touched. An original is never respelled, a paragraph a level kept as
the author wrote it is the author's, and a name keeps its spelling (``catalog/spelling.py``).
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from django.db import transaction

from almonium_studio.catalog.models import Edition, TextQualityFinding
from almonium_studio.catalog.spelling import measure, recorded, written_in
from almonium_studio.catalog.text_cleanup import Cleaning, clean, lineage
from almonium_studio.processing import spelling
from almonium_studio.processing.text_edits import Edit

REASON = "spelling"
OURS = (Edition.EditionType.ADAPTATION, Edition.EditionType.MACHINE_TRANSLATION)
# What an open finding says of the text in the text's own words.
_QUOTES = ("adapted_quote", "suggested_correction")


@dataclass(frozen=True)
class Mend:
    """One edition's part of a mend: the spelling it goes to and how much of it changes."""

    edition: Edition
    spelling: str
    kept: frozenset[str]
    edits: dict[int, list[Edit]]

    @property
    def words(self) -> int:
        return sum(len(found) for found in self.edits.values())


def original_of(edition: Edition) -> Edition:
    seen = set()
    while edition.source_edition_id and edition.pk not in seen:
        seen.add(edition.pk)
        edition = edition.source_edition
    return edition


def mixed(only: list[str] | None = None) -> list[Edition]:
    """The editions of ours that spell both ways, by the count of the text as it is."""

    editions = Edition.objects.filter(
        language=spelling.LANGUAGE,
        edition_type__in=OURS,
        source_edition__isnull=False,
        withdrawal_requested_at=None,
    ).select_related("work", "source_edition")
    if only:
        editions = editions.filter(slug__in=only)
    return [
        edition
        for edition in editions.order_by("slug")
        if (measure(edition) or {}).get("spelling") == spelling.MIXED
    ]


def plan(edition: Edition) -> Mend | None:
    """What respelling this edition changes; None where it is not ours to respell."""

    source = edition.source_edition
    if source is None or edition.edition_type not in OURS:
        return None
    target = written_in(source, edition.language)
    if target is None:
        return None
    originals = {}
    if source.language == edition.language:
        originals = dict(source.blocks.values_list("block_id", "text"))
    # as when the text was written: a paragraph that came back as it went in is the author's
    ours = [
        block
        for block in edition.blocks.exclude(text="").order_by("chapter__sequence", "sequence")
        if block.text.strip() != originals.get(block.block_id, "").strip()
    ]
    kept = spelling.names(block.text for block in ours) | frozenset(
        (recorded(source) or {}).get("names", [])
    )
    edits = {}
    for block in ours:
        if found := spelling.edits(block.text, target, kept):
            edits[block.pk] = found
    return Mend(edition, target, kept, edits)


def _keep_findings(mend: Mend) -> int:
    """Respell what the open findings of the changed paragraphs quote, so that they stay.

    A finding whose quoted words are no longer in the text is retired by the clean-up, which
    is right for words that were taken out and wrong for a word that was only respelled.
    """

    kept = 0
    for finding in mend.edition.text_quality_findings.filter(
        status=TextQualityFinding.Status.OPEN, block_id__in=list(mend.edits)
    ):
        evidence = dict(finding.evidence or {})
        for key in _QUOTES:
            if evidence.get(key):
                evidence[key] = spelling.respell(evidence[key], mend.spelling, mend.kept)
        finding.evidence = evidence
        finding.original_text = spelling.respell(finding.original_text, mend.spelling, mend.kept)
        finding.suggested_text = spelling.respell(finding.suggested_text, mend.spelling, mend.kept)
        finding.save(update_fields=["evidence", "original_text", "suggested_text", "updated_at"])
        kept += 1
    return kept


def _standing(edition: Edition) -> dict:
    """What an edition's gates say of it, for the text as it is."""

    from almonium_studio.catalog.adaptation_quality import (
        adaptation_blocker,
        finished,
        judged_as_it_stands,
    )
    from almonium_studio.catalog.fidelity_audit import audit_context
    from almonium_studio.catalog.tasks import publication_blocker

    edition = Edition.objects.select_related("work", "source_edition").get(pk=edition.pk)
    audit = audit_context(edition)
    said = {
        "status": edition.status,
        "publication": publication_blocker(edition),
        "audit": audit["fidelity_audit_state"],
        "open findings": audit["fidelity_open_findings"],
    }
    if edition.edition_type == Edition.EditionType.ADAPTATION:
        said |= {
            "level": adaptation_blocker(edition),
            "finished": finished(edition),
            "judged as it stands": judged_as_it_stands(edition),
        }
    return said


def mend(editions: list[Edition], *, apply: bool = False) -> tuple[list[Mend], Counter]:
    """Respell these editions of one book. A preview does all of it and takes it back.

    Raises ``ValueError`` with the reason where the book cannot be changed without a loss;
    nothing has been changed then. The clean-up refuses what would cost a published edition
    anything; on top of that, every edition of the book must stand after the mend exactly as
    it stood before it: status, level, sign-off, audit and whether it can be published.
    """

    originals = {original_of(edition).pk for edition in editions}
    if len(originals) != 1:
        raise ValueError("One book at a time: these editions are of different originals.")
    original = original_of(editions[0])
    with transaction.atomic():
        mends = [found for edition in editions if (found := plan(edition)) and found.edits]
        counts = Counter()
        if not mends:
            return [], counts
        family = lineage(original)
        before = {edition.pk: _standing(edition) for edition in family}
        edits = {}
        for one in mends:
            counts["open findings kept"] += _keep_findings(one)
            edits.update(one.edits)
        # the clean-up as a part of this transaction: a preview is taken back here, with
        # the findings, and so is a mend that the check below refuses
        counts.update(clean(original, Cleaning(reason=REASON, edits=edits), apply=True))
        for edition in family:
            after = _standing(edition)
            lost = {
                key: (was, after[key])
                for key, was in before[edition.pk].items()
                if was != after[key]
            }
            if lost:
                key, (was, now) = next(iter(lost.items()))
                raise ValueError(
                    f"{edition.slug} would lose its standing ({key}: {was!r} to {now!r})."
                )
        if not apply:
            transaction.set_rollback(True)
    return mends, counts
