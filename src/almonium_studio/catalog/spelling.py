"""Which spelling an English edition is written in, and holding our own writing to one.

Decided with the owner on 22 December 2026:

- A text we take in (an original, a human translation) is never respelled. It
  is measured and says what it is: American, British or mixed. Mixed is a
  label of its own there, because some books are: the 1925 New York Gatsby
  writes ``color`` and ``centre``.
- A text we write (a level, an abridgement, a machine translation) is held to
  one spelling: the one its source is written in, and American where the
  source is in another language or is mixed. Mixed is a fault there, so such
  an edition tells Almonium nothing until it is one spelling.
- The words a model wrote are respelled as its answer is taken in, before
  anything reads them: the judges, the audits and every hash see the text the
  reader will. A block the model handed back unchanged is the author's and is
  left alone. Text already stored is not touched here, because every paid
  reading of it is found again by its words.
"""

from __future__ import annotations

import hashlib
import json

from django.db import transaction

from almonium_studio.catalog.models import Edition, EditionArtifact, QAWarning
from almonium_studio.processing import spelling

SPELLING_SCHEMA_VERSION = 1
NOTE_CODE = "spelling"
TAKEN_IN = frozenset({Edition.EditionType.ORIGINAL, Edition.EditionType.HUMAN_TRANSLATION})
NAMES = {spelling.AMERICAN: "American", spelling.BRITISH: "British", spelling.MIXED: "Mixed"}


def _rows(edition: Edition) -> list[tuple[str, str]]:
    return list(
        edition.blocks.exclude(text="")
        .order_by("chapter__sequence", "sequence")
        .values_list("block_id", "text")
    )


def measure(edition: Edition) -> dict | None:
    """Count the edition's British and American spellings; None where there is nothing to count.

    Local work with no model call, kept by the text it was counted on and the table it was
    counted with, so the same text is counted once.
    """

    if edition.language != spelling.LANGUAGE:
        return None
    rows = _rows(edition)
    if not rows:
        return None
    input_hash = hashlib.sha256(json.dumps(rows, ensure_ascii=False).encode()).hexdigest()
    results = edition.artifacts.filter(kind=EditionArtifact.Kind.SPELLING)
    found = results.filter(input_hash=input_hash, processor_version=spelling.version()).first()
    with transaction.atomic():
        if not (found and found.is_current):
            results.filter(is_current=True).update(is_current=False)
            if found:
                found.is_current = True
                found.save(update_fields=["is_current", "updated_at"])
            else:
                found = EditionArtifact.objects.create(
                    edition=edition,
                    kind=EditionArtifact.Kind.SPELLING,
                    schema_version=SPELLING_SCHEMA_VERSION,
                    input_hash=input_hash,
                    processor_version=spelling.version(),
                    payload=spelling.evidence(text for _, text in rows).payload(),
                )
        _note(edition, found.payload)
    return found.payload


def _note(edition: Edition, payload: dict) -> None:
    """Say on the edition's page what a text we took in is spelled like, where an importer looks."""

    notes = edition.warnings.filter(code=NOTE_CODE)
    if edition.edition_type not in TAKEN_IN:
        notes.delete()
        return
    counts = f"{payload['british']} British spellings, {payload['american']} American"
    label = payload["spelling"]
    if not label:
        message = f"Spelling: too few words to say ({counts})."
    elif label == spelling.MIXED:
        words = payload["american_words"] + payload["british_words"]
        examples = ", ".join(word for word, _ in sorted(words, key=lambda pair: -pair[1])[:8])
        message = f"Spelling: mixed ({counts}; {examples})."
    else:
        message = f"Spelling: {NAMES[label]} ({counts})."
    # a re-ingest clears the edition's notes and keeps its count, so the note is put back
    if list(notes.values_list("message", flat=True)) == [message]:
        return
    notes.delete()
    QAWarning.objects.create(
        edition=edition, code=NOTE_CODE, severity=QAWarning.Severity.INFO, message=message
    )


def recorded(edition: Edition) -> dict | None:
    """The count of the text as it stands, or None when it has not been counted."""

    return (
        edition.artifacts.filter(kind=EditionArtifact.Kind.SPELLING, is_current=True)
        .values_list("payload", flat=True)
        .first()
    )


def published_spelling(edition: Edition) -> str | None:
    """What Almonium is told: American, British, mixed for a text we took in, else nothing."""

    payload = recorded(edition)
    label = (payload or {}).get("spelling")
    if not label or (label == spelling.MIXED and edition.edition_type not in TAKEN_IN):
        return None
    return label


def written_in(source: Edition, language: str) -> str | None:
    """The spelling a text we write from ``source`` is held to; None for another language."""

    if language != spelling.LANGUAGE:
        return None
    label = (measure(source) or {}).get("spelling")
    return label if label in spelling.SIDES else spelling.AMERICAN


def respell_written(blocks, originals: dict[str, str], source: Edition, language: str) -> int:
    """Hold what a model wrote from ``source`` to its spelling; the number of blocks changed.

    ``blocks`` carry ``block_id`` and ``text``; ``originals`` is the source text by block. A
    block that came back as it went in is not ours to respell.
    """

    target = written_in(source, language)
    if target is None:
        return 0
    ours = [
        block for block in blocks if block.text.strip() != originals.get(block.block_id, "").strip()
    ]
    kept = spelling.names(block.text for block in ours) | frozenset(
        (recorded(source) or {}).get("names", [])
    )
    changed = 0
    for block in ours:
        respelled = spelling.respell(block.text, target, kept)
        if respelled != block.text:
            block.text = respelled
            changed += 1
    return changed
