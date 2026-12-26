"""Hold a finished text to one spelling, where it stands.

A level or a translation written before the model's answer was respelled as it came in
(22 December 2026) may write "colour" in one paragraph and "color" in the next, and one
written before the everyday words were held with the spelling (23 December) may write
"color" and "towards". Its words are changed in place with ``text_cleanup.clean``: every
reading, audit, review and link that was paid for is filed again under the new text, and a
change that would cost an edition its status, a level or a chapter description is refused.
No model is asked.

Which English a finished text of ours is held to (``held_to``): a level follows an original
that is one spelling, and where the original spells both ways it follows the English the
book's author wrote. Any other text keeps the spelling it is in, and one that spells both
ways goes where a new one would (``spellings/spelling.py``). A translation that is British all
through stays British: its words are British too, so American spelling alone would only
make it read both ways.

Only what we wrote is touched: a paragraph a level kept as the author wrote it is the
author's, and a name keeps its spelling. An original is respelled in one case, asked for by
name (``printing``): a printing from the other side of the ocean, already made into levels
and translations, is put back into the spelling its author wrote. Its spelling changes and
none of its words, the levels made from it follow, and the edition says that its spelling
was updated (``Edition.spelling_updated``), which the reader is told.

German (23 December 2026) has one spelling to be held to, today's: the same mend puts an
original printed in the spelling from before 1996 into it, by name as a printing is, and
its German levels follow, the author's paragraphs in them as well. A level or a translation
into German whose original is not touched is held to today's spelling by itself.

Every mend can be taken back (``undo``). The clean-up keeps each paragraph as it read before
it was changed, so an edition is given back the words it had before its first mend, letter
for letter, by the same path and with the same checks. The rule changed once already: three
levels of British authors were held to American words on the morning of 23 December 2026.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from django.db import transaction

from almonium_studio.catalog import book_lock
from almonium_studio.catalog.models import Edition, PipelineRun, TextQualityFinding
from almonium_studio.processing import spelling
from almonium_studio.processing.text_edits import Edit, applied
from almonium_studio.sources.text_cleanup import Cleaning, clean, lineage
from almonium_studio.spellings.spelling import authors, measure, other_printing, recorded

REASON = "spelling"
# The reason of a mend taken back: what the clean-up kept before it is spent.
UNDONE = "spelling undone"
OURS = (Edition.EditionType.ADAPTATION, Edition.EditionType.MACHINE_TRANSLATION)
# What an open finding says of the text in the text's own words.
_QUOTES = ("adapted_quote", "suggested_correction")
# What a finding of a text made from an original quotes of the original.
_SOURCE_QUOTE = "source_quote"


@dataclass(frozen=True)
class Mend:
    """One edition's part of a mend: the spelling it goes to and how much of it changes."""

    edition: Edition
    spelling: str
    kept: frozenset[str]
    edits: dict[int, list[Edit]]
    # the paragraphs that are our own writing: held to the side's everyday words as well
    ours: frozenset[int] = frozenset()

    @property
    def words(self) -> int:
        return sum(len(found) for found in self.edits.values())

    def respell(self, text: str, block_pk: int) -> str:
        """Words quoted from one of the edition's paragraphs, as the paragraph now has them."""

        return spelling.respell(text, self.spelling, self.kept, everyday=block_pk in self.ours)


@dataclass(frozen=True)
class Undo(Mend):
    """One edition given back the words it had before its mends; it is held to no spelling."""

    # the changed paragraphs as they stand, for what quotes them
    texts: dict[int, str] = field(default_factory=dict)

    def respell(self, text: str, block_pk: int) -> str:
        """Words quoted from one of the paragraphs, with the words the paragraph gets back."""

        at = self.texts.get(block_pk, "").find(text) if text else -1
        if at < 0:
            return text
        return applied(
            text,
            [
                Edit(start - at, end - at, new)
                for start, end, new in self.edits.get(block_pk, [])
                if at <= start and end <= at + len(text)
            ],
        )


def original_of(edition: Edition) -> Edition:
    seen = set()
    while edition.source_edition_id and edition.pk not in seen:
        seen.add(edition.pk)
        edition = edition.source_edition
    return edition


def ours(only: list[str] | None = None, language: str | None = None) -> list[Edition]:
    """The editions we wrote in a language whose spelling is held: every one of them, the
    ones in one language, or the ones named."""

    editions = Edition.objects.filter(
        language__in=[language] if language else sorted(spelling.LANGUAGES),
        edition_type__in=OURS,
        source_edition__isnull=False,
        withdrawal_requested_at=None,
    ).select_related("work", "source_edition")
    if only:
        editions = editions.filter(slug__in=only)
    return list(editions.order_by("slug"))


def held_to(edition: Edition, following: Mend | None = None) -> str | None:
    """The spelling a finished text of ours is held to; None where it is not ours.

    ``following`` is the mend of its source in the same pass: the source is then what it is
    about to be, not what it was counted as.
    """

    source = edition.source_edition
    if (
        source is None
        or edition.edition_type not in OURS
        or edition.language not in spelling.LANGUAGES
    ):
        return None
    if following is not None:
        return following.spelling
    if edition.language == spelling.GERMAN:
        return spelling.TODAYS
    if source.language == edition.language:
        theirs = (measure(source) or {}).get("spelling")
        if theirs in spelling.SIDES:
            return theirs
        # a source that spells both ways: the English its author wrote, whatever the level
        # is spelled like now
        if wrote := authors(source):
            return wrote
    own = (measure(edition) or {}).get("spelling")
    return own if own in spelling.SIDES else spelling.AMERICAN


def plan(edition: Edition, following: Mend | None = None) -> Mend | None:
    """What holding this edition to its English changes; None where it is not ours.

    A paragraph that came back from the model as it went in is the author's and is left as
    it is, unless the source itself is respelled in this pass (``following``): then it
    changes as the source's paragraph does, in spelling and in nothing else. In German it
    changes in every pass: no German text keeps the spelling from before 1996.
    """

    target = held_to(edition, following)
    if target is None:
        return None
    source = edition.source_edition
    originals = {}
    if source.language == edition.language:
        originals = dict(source.blocks.values_list("block_id", "text"))
    blocks = list(edition.blocks.exclude(text="").order_by("chapter__sequence", "sequence"))
    ours = [
        block for block in blocks if block.text.strip() != originals.get(block.block_id, "").strip()
    ]
    written = frozenset(block.pk for block in ours)
    kept = spelling.names((block.text for block in ours), edition.language) | frozenset(
        (recorded(source) or {}).get("names", [])
    )
    if following is not None:
        kept |= following.kept
    edits = {}
    for block in blocks:
        if block.pk in written:
            found = spelling.edits(block.text, target, kept, everyday=True)
        elif following is not None:
            found = spelling.edits(block.text, target, following.kept)
        elif edition.language == spelling.GERMAN:
            found = spelling.edits(block.text, target, kept)
        else:
            continue
        if found:
            edits[block.pk] = found
    return Mend(edition, target, kept, edits, written)


def plan_printing(original: Edition) -> Mend:
    """An original put back into the spelling its author wrote, or into today's German.

    For a printing from the other side of the ocean: the text must be clearly one spelling
    and its author must have written the other (the import warning, ``other_printing``). An
    English book that spells both ways is what it is. And for a German original, which goes
    to today's spelling: one printed before 1996 carries the same warning, and one that is
    in today's spelling but for a few words may be named as well.
    """

    if original.edition_type != Edition.EditionType.ORIGINAL:
        raise ValueError(f"{original.slug} is not an original.")
    measure(original)
    found = other_printing(original)
    if original.language == spelling.GERMAN:
        # also one that is in today's spelling but for a few words: no German text keeps any
        target = spelling.TODAYS
    elif found is None:
        raise ValueError(
            f"{original.slug} is not clearly spelled the other way than its author wrote."
        )
    else:
        _, target = found
    blocks = list(original.blocks.exclude(text="").order_by("chapter__sequence", "sequence"))
    kept = spelling.names((block.text for block in blocks), original.language)
    edits = {}
    for block in blocks:
        if changed := spelling.edits(block.text, target, kept):
            edits[block.pk] = changed
    return Mend(original, target, kept, edits)


def archived(edition: Edition) -> dict[str, str]:
    """Each paragraph the spelling mends changed, as it read before the first of them.

    The clean-up keeps a paragraph's old text with the run that changed it. A mend that was
    taken back is spent: an undo starts from the mends made after the last one.
    """

    was: dict[str, str] = {}
    kept = edition.pipeline_runs.filter(
        stage=PipelineRun.Stage.INGEST,
        status=PipelineRun.Status.SUCCEEDED,
        summary__reason__in=(REASON, UNDONE),
    ).order_by("created_at")
    for summary in kept.values_list("summary", flat=True):
        if summary["reason"] == UNDONE:
            was = {}
            continue
        for block_id, text in summary.get("blocks_edited", []):
            was.setdefault(block_id, text)
    return was


def plan_undo(edition: Edition) -> Undo:
    """An edition given back the words its mends changed; no edits where there were none."""

    was = archived(edition)
    # the names the paragraphs had before they were mended: they were never respelled
    kept = spelling.names(was.values(), edition.language) if was else frozenset()
    edits, texts = {}, {}
    for block in edition.blocks.filter(block_id__in=list(was)):
        if found := spelling.put_back(block.text, was[block.block_id], kept):
            edits[block.pk], texts[block.pk] = found, block.text
    return Undo(edition, "", frozenset(), edits, texts=texts)


def _undone(editions: list[Edition], original: Edition, family: list[Edition]) -> list[Undo]:
    """The undo of these editions; of the whole book where its original was respelled.

    A level follows a respelled original paragraph for paragraph, so one of the two cannot
    go back without the other.
    """

    if archived(original):
        if original.pk not in {edition.pk for edition in editions}:
            raise ValueError(
                f"The original was respelled and its levels followed: undo {original.slug}."
            )
        editions = [edition for edition in family if edition.language == original.language]
    return [found for edition in editions if (found := plan_undo(edition)).edits]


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
                evidence[key] = mend.respell(evidence[key], finding.block_id)
        finding.evidence = evidence
        finding.original_text = mend.respell(finding.original_text, finding.block_id)
        finding.suggested_text = mend.respell(finding.suggested_text, finding.block_id)
        finding.save(update_fields=["evidence", "original_text", "suggested_text", "updated_at"])
        kept += 1
    return kept


def _keep_source_quotes(printing: Mend, family: list[Edition]) -> None:
    """What the open findings of the book's other editions quote of the original, as the
    original now has it."""

    changed = dict(
        printing.edition.blocks.filter(pk__in=list(printing.edits)).values_list("block_id", "pk")
    )
    for finding in TextQualityFinding.objects.filter(
        edition__in=[edition for edition in family if edition.pk != printing.edition.pk],
        status=TextQualityFinding.Status.OPEN,
        block__block_id__in=list(changed),
    ).select_related("block"):
        quote = (finding.evidence or {}).get(_SOURCE_QUOTE)
        if not quote:
            continue
        respelled = printing.respell(quote, changed[finding.block.block_id])
        if respelled != quote:
            finding.evidence = {**finding.evidence, _SOURCE_QUOTE: respelled}
            finding.save(update_fields=["evidence", "updated_at"])


def _standing(edition: Edition) -> dict:
    """What an edition's gates say of it, for the text as it is."""

    from almonium_studio.levels.adaptation_quality import (
        adaptation_blocker,
        finished,
        judged_as_it_stands,
    )
    from almonium_studio.levels.fidelity_audit import audit_context
    from almonium_studio.publishing.gate import publication_blocker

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


def carried_out(original: Edition, family: list[Edition], edits: dict, reason: str) -> Counter:
    """Change these paragraphs of a book through the clean-up, inside the caller's
    transaction, and refuse the change where an edition of the book would stand otherwise
    after it: status, level, sign-off, audit and whether it can be published.

    Raises ``ValueError`` with the reason; the caller's transaction is then to be given up.
    """

    before = {edition.pk: _standing(edition) for edition in family}
    # the clean-up as a part of the caller's transaction: a preview is taken back there,
    # with the findings, and so is a change that the check below refuses
    counts = clean(original, Cleaning(reason=reason, edits=edits), apply=True)
    for edition in family:
        after = _standing(edition)
        lost = {
            key: (was, after[key]) for key, was in before[edition.pk].items() if was != after[key]
        }
        if lost:
            key, (was, now) = next(iter(lost.items()))
            raise ValueError(f"{edition.slug} would lose its standing ({key}: {was!r} to {now!r}).")
    return counts


def mend(
    editions: list[Edition], *, apply: bool = False, printing: bool = False, undo: bool = False
) -> tuple[list[Mend], Counter]:
    """Hold these editions of one book to their spelling. A preview does all of it and takes
    it back.

    ``printing`` puts the book's original back into the spelling its author wrote, or into
    today's German, first, and every edition we made from it in its language follows;
    ``editions`` then only names the book.
    ``undo`` gives the editions back the words they had before they were mended instead.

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
        book_lock.take(original)
        family = lineage(original)
        first = plan_printing(original) if printing and not undo else None
        if undo:
            mends = _undone(editions, original, family)
            # what the book's other editions quote of an original that goes back
            first = next((one for one in mends if one.edition.pk == original.pk), None)
        else:
            if printing:
                # a translation of the book into another language is not its spelling's
                editions = [one for one in family[1:] if one.language == original.language]
            mends = [first] if first and first.edits else []
            mends += [
                found for edition in editions if (found := plan(edition, first)) and found.edits
            ]
        counts = Counter()
        if not mends:
            return [], counts
        edits = {}
        for one in mends:
            counts["open findings kept"] += _keep_findings(one)
            edits.update(one.edits)
        if first is not None:
            _keep_source_quotes(first, family)
        counts.update(carried_out(original, family, edits, UNDONE if undo else REASON))
        if first is not None:
            # the reader is told of an original we respelled, and no longer of one put back
            Edition.objects.filter(pk=original.pk).update(spelling_updated=not undo)
        if not apply:
            transaction.set_rollback(True)
    if apply:
        # the label, and the import warning of a printing that is one no longer
        for one in mends:
            measure(one.edition)
    return mends, counts
