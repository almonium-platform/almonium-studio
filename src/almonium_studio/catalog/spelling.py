"""Which spelling an English edition is written in, and holding our own writing to one.

Decided with the owner on 22 and 23 December 2026:

- A text we take in (an original, a human translation) is measured and says
  what it is: American, British or mixed. Mixed is a label of its own there,
  because some books are: the 1925 New York Gatsby writes ``color`` and
  ``centre``. It is not respelled, with one exception the owner asks for book
  by book (below).
- A text we write (a level, an abridgement, a machine translation) is held to
  one spelling: the one its source is written in. Where the source spells both
  ways it is the English the book's author wrote (the work's
  ``original_variety``), so a level of Bleak House is British and a level of
  Ethan Frome American; and it is American where nobody knows that, and where
  the source is in another language. (American for every mixed source on 22
  December; the author's English since the 23rd.) Mixed is a fault there, so
  such an edition tells Almonium nothing until it is one spelling.
- Spelling is not the whole of it. A model that writes ``colour`` writes
  ``towards`` and ``whilst`` as well, so what we write is held to the side's
  everyday words with its spelling (``processing/spelling.py``,
  ``everyday_en.tsv``). Those words are never counted into a label and never
  changed in a text we took in.
- The words a model wrote are respelled as its answer is taken in, before
  anything reads them: the judges, the audits and every hash see the text the
  reader will. A block the model handed back unchanged is the author's and is
  left alone. Text already stored is not touched here, because every paid
  reading of it is found again by its words; ``spelling_mend`` changes it
  where it stands.
- An original that is spelled one way where its author wrote the other (the
  work's ``original_variety``) is a printing from the other side of the ocean.
  That is a review item on the edition, there from the moment it is imported:
  look for another source before levels are made from this one. A new import
  waits in review for it, as it does for any other import warning; a book that
  is already ready or published keeps its place. An editor who keeps the text
  resolves the item once. Where levels and translations were already made from
  such a printing, the owner may have it put back into its author's spelling
  where it stands instead of importing it again (``spelling_mend``).
- That is today's spelling of the author's side and not the letters of the
  first edition: the owner wants the text improved, not reconstructed. The
  reader is told. An original we respelled says so (``Edition.spelling_updated``),
  Almonium is sent ``spellingUpdated``, and the book's page says in one line
  that the spelling was updated and no words were changed.
"""

from __future__ import annotations

import hashlib
import json

from django.db import IntegrityError, transaction

from almonium_studio.catalog.models import Edition, EditionArtifact, QAWarning
from almonium_studio.processing import spelling

SPELLING_SCHEMA_VERSION = 1
NOTE_CODE = "spelling"
TAKEN_IN = frozenset({Edition.EditionType.ORIGINAL, Edition.EditionType.HUMAN_TRANSLATION})
NAMES = {spelling.AMERICAN: "American", spelling.BRITISH: "British", spelling.MIXED: "Mixed"}
SOURCE_CODE = "spelling_source"
# The spelling an author of each English wrote; Canada writes both ("colour", "tire"), so a
# Canadian book expects neither.
WRITES = {
    "en-US": spelling.AMERICAN,
    "en-GB": spelling.BRITISH,
    "en-IE": spelling.BRITISH,
    "en-AU": spelling.BRITISH,
    "en-NZ": spelling.BRITISH,
    "en-ZA": spelling.BRITISH,
    "en-IN": spelling.BRITISH,
}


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
    found = _counted(results, input_hash)
    try:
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
    except IntegrityError:
        # Two steps counted the same text at the same moment: a mend counts an edition as
        # soon as it has changed it, and so does the lexical job the change queued. The
        # count that was kept first is this one.
        found = _counted(results, input_hash)
        if found is None:
            raise
    with transaction.atomic():
        _note(edition, found.payload)
        check_source(edition, found.payload)
    return found.payload


def _counted(results, input_hash: str) -> EditionArtifact | None:
    """The count of this very text with this table, where it was made already."""

    return results.filter(input_hash=input_hash, processor_version=spelling.version()).first()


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


def expected(edition: Edition) -> str | None:
    """The spelling the author's own text had, where Studio knows it; None for anything but
    an English original."""

    if (
        edition.edition_type != Edition.EditionType.ORIGINAL
        or edition.language != spelling.LANGUAGE
    ):
        return None
    return authors(edition)


def other_printing(edition: Edition, payload: dict | None = None) -> tuple[str, str] | None:
    """How an original is spelled and how its author wrote, where the two are clearly not
    the same; None for a text that is mixed, too short to say, or as it was written."""

    payload = payload if payload is not None else recorded(edition)
    label = (payload or {}).get("spelling")
    wanted = expected(edition)
    if not wanted or label not in spelling.SIDES or label == wanted:
        return None
    return label, wanted


def check_source(edition: Edition, payload: dict | None = None) -> None:
    """Open a review item on an original that is spelled the other way than it was written.

    Called when the spelling is counted and when the work's variety is learnt, whichever
    comes last. A text that is mixed, or too short to say, raises nothing: the note says
    what it is. The item names no counts, so a corrected typo does not ask an editor who
    already answered to answer again.
    """

    found = other_printing(edition, payload)
    items = edition.warnings.filter(code=SOURCE_CODE)
    if found is None:
        items.filter(resolved_at=None).delete()
        return
    label, wanted = found
    message = (
        f"This text is spelled the {NAMES[label]} way, but its author wrote "
        f"{NAMES[wanted]} English ({edition.work.original_variety}): it is probably a "
        f"{NAMES[label]} printing. Look for {_a(NAMES[wanted])} source before levels are "
        "made from it, or resolve this item to keep the text."
    )
    # open already, or answered by an editor
    if items.filter(message=message).exists():
        return
    items.filter(resolved_at=None).delete()
    QAWarning.objects.create(
        edition=edition, code=SOURCE_CODE, severity=QAWarning.Severity.WARNING, message=message
    )


def learn_variety(edition: Edition):
    """Ask what English the edition's work was written in, where nobody has said, and hold
    the text against the answer. The paid run, or None where nothing was asked."""

    from almonium_studio.catalog import original_variety

    if edition.language != spelling.LANGUAGE or not original_variety.wanted(edition):
        return None
    run = original_variety.ask(edition)
    check_source(edition)
    return run


def _a(name: str) -> str:
    return f"an {name}" if name[0] in "AEIOU" else f"a {name}"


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


def spelling_updated(edition: Edition) -> bool:
    """Whether Almonium is told that we changed this original's spelling: it is one we put
    back into its author's English, and it is still one spelling."""

    return (
        bool(edition.spelling_updated)
        and edition.edition_type == Edition.EditionType.ORIGINAL
        and (recorded(edition) or {}).get("spelling") in spelling.SIDES
    )


def authors(edition: Edition) -> str | None:
    """The spelling the author of the edition's book wrote, where Studio knows it."""

    return WRITES.get(edition.work.original_variety)


def written_in(source: Edition, language: str) -> str | None:
    """The spelling a text we write from ``source`` is held to; None for another language.

    The source's own where it is one spelling. Where it spells both ways, or is too short to
    say, the English its author wrote; American where nobody knows, and for a source in
    another language.
    """

    if language != spelling.LANGUAGE:
        return None
    label = (measure(source) or {}).get("spelling")
    if label in spelling.SIDES:
        return label
    return authors(source) or spelling.AMERICAN


def respell_written(blocks, originals: dict[str, str], source: Edition, language: str) -> int:
    """Hold what a model wrote from ``source`` to its spelling and that side's everyday words;
    the number of blocks changed.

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
        respelled = spelling.respell(block.text, target, kept, everyday=True)
        if respelled != block.text:
            block.text = respelled
            changed += 1
    return changed
