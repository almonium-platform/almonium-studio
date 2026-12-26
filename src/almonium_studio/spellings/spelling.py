"""Which spelling an edition is written in, and holding our own writing to one.

English, decided with the owner on 22 and 23 December 2026:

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

German, decided with the owner on 23 December 2026 ("update to modern de"): every German
text is in today's spelling, the one in use since the reform of 1996. The public-domain
texts we take in are printed in the spelling from before it (``daß``, ``mußte``), and a
level made from one mixed the two: the model wrote ``dass`` and kept the author's ``daß``
where it kept his sentence.

- A German original that is not in today's spelling is a review item from the moment it
  is imported, like a printing from the other side of the ocean: it is put into today's
  spelling where it stands (``spelling_mend``, by name) before levels are made from it,
  and then says that its spelling was updated, as an English one does.
- What we write in German is held to today's spelling as the model's answer is taken in,
  the paragraphs it kept as well: there the author's spelling is not kept, because the
  original's is not either.
- Only spelling changes (``processing/spelling.py`` says what counts as that): no word and
  no word form of the author's is touched, and a word the table has not seen is left as it
  is printed and named in the edition's note.

Portuguese, decided with the owner on 23 December 2026 ("brazilian"): what we write in
Portuguese is Brazilian, and a level follows its author, so a level of Eça de Queirós is
European. Brazil and Portugal differ in grammar and in words more than in letters ("está
fazendo", "está a fazer"), so nothing respells one into the other.

- A Portuguese original says which Portuguese its author wrote (the work's
  ``original_variety``); its text is not counted, because a novel of the nineteenth century
  says "está a fazer" in Brazil too.
- A text we wrote is counted by that turn of phrase and says Brazilian or European where it
  is clearly one. One that is clearly not what it was to be written in is a review item
  (``WRITTEN_CODE``); ``manage.py rewrite_variety`` puts it right where it stands, asking a
  model paragraph by paragraph.
- A level counts only what it wrote itself (the owner, 23 December 2026): a turn its author
  has in the same paragraph is his, as all eight European ones of O Cortiço B2 were. A
  level that wrote too little of its own to be counted says its author's Portuguese, as its
  original does, unless what it did write goes the other way (``follows``).

Every writer is told which form of the language to write (``writer_note``): one line added
to the request of a level or a translation as it is sent, the way a reviewer's corrections
are. It is not part of the saved prompt, so the prompt's version stays what it was and
nothing that waits is written again: a passed probe keeps its chapters, and a chapter
already paid for is found by its text and level as before.
"""

from __future__ import annotations

import hashlib
import json

from django.db import IntegrityError, transaction

from almonium_studio.catalog import counts_ahead
from almonium_studio.catalog.models import Edition, EditionArtifact, QAWarning
from almonium_studio.processing import spelling

SPELLING_SCHEMA_VERSION = 1
NOTE_CODE = "spelling"
TAKEN_IN = frozenset({Edition.EditionType.ORIGINAL, Edition.EditionType.HUMAN_TRANSLATION})
NAMES = {
    spelling.AMERICAN: "American",
    spelling.BRITISH: "British",
    spelling.MIXED: "Mixed",
    spelling.TODAYS: "today's German",
    spelling.BEFORE_1996: "German before 1996",
    spelling.BRAZILIAN: "Brazilian Portuguese",
    spelling.EUROPEAN: "European Portuguese",
}
# How a note says how many words of each spelling a text has.
_COUNTED = {
    spelling.BRITISH: "British spellings",
    spelling.AMERICAN: "American",
    spelling.TODAYS: "words as they are spelled today",
    spelling.BEFORE_1996: "as they were spelled before 1996",
    spelling.BRAZILIAN: "times the Brazilian way (está fazendo)",
    spelling.EUROPEAN: "the European way (está a fazer)",
}
# The languages whose works are asked which form of the language their author wrote.
ASKED = frozenset({spelling.ENGLISH, spelling.PORTUGUESE})
SOURCE_CODE = "spelling_source"
# A text of ours that is clearly not in the form of its language it was to be written in.
WRITTEN_CODE = "spelling_written"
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
    "pt-BR": spelling.BRAZILIAN,
    "pt-PT": spelling.EUROPEAN,
}
# What a writer is told, by the form of the language its text is to be in.
WRITER_NOTES = {
    spelling.AMERICAN: "Write American English, in spelling and in words: color, center, toward.",
    spelling.BRITISH: "Write British English, in spelling and in words: colour, centre, towards.",
    spelling.TODAYS: (
        "Write German in today's spelling, the one in use since the reform of 1996: dass, "
        "muss, jedes Mal, heute Abend."
    ),
    spelling.BRAZILIAN: (
        "Write Brazilian Portuguese, in grammar, words and spelling: está fazendo and not "
        "está a fazer; você, trem, ônibus, fato."
    ),
    spelling.EUROPEAN: (
        "Write European Portuguese, as it is written in Portugal, in grammar, words and "
        "spelling: está a fazer and not está fazendo; comboio, autocarro, facto."
    ),
}


def _rows(edition: Edition) -> list[tuple[str, str]]:
    return list(
        edition.blocks.exclude(text="")
        .order_by("chapter__sequence", "sequence")
        .values_list("block_id", "text")
    )


def measure(edition: Edition) -> dict | None:
    """Count the words of each spelling the edition's language has; None where there is
    nothing to count.

    Local work with no model call, kept by the text it was counted on and the table it was
    counted with, so the same text is counted once.
    """

    if not counted_at_all(edition):
        return None
    rows = _rows(edition)
    if not rows:
        return None
    theirs = _theirs(edition, rows)
    # a level's count is of its text beside its author's
    counted = rows if theirs is None else [rows, theirs]
    input_hash = hashlib.sha256(json.dumps(counted, ensure_ascii=False).encode()).hexdigest()
    results = edition.artifacts.filter(kind=EditionArtifact.Kind.SPELLING)
    version = spelling.version(edition.language)
    found = _counted(results, input_hash, version)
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
                        processor_version=version,
                        payload=count(edition, rows, theirs).payload(),
                    )
    except IntegrityError:
        # Two steps counted the same text at the same moment: a mend counts an edition as
        # soon as it has changed it, and so does the lexical job the change queued. The
        # count that was kept first is this one.
        found = _counted(results, input_hash, version)
        if found is None:
            raise
    with transaction.atomic():
        _note(edition, found.payload)
        check_source(edition, found.payload)
        check_written(edition, found.payload)
    return found.payload


def _level_of(edition: Edition) -> Edition | None:
    """The text a level was made from, where that is a text we took in and the language is
    one that is only told apart (a Portuguese level of a Portuguese book); None for any
    other edition."""

    source = edition.source_edition
    if (
        source is None
        or edition.edition_type in TAKEN_IN
        or edition.language not in spelling.TOLD_APART
        or source.language != edition.language
        or source.edition_type not in TAKEN_IN
    ):
        return None
    return source


def _theirs(edition: Edition, rows: list[tuple[str, str]]) -> list[str] | None:
    """What the author wrote in each paragraph of such a level; None for any other text.

    A level keeps its source's paragraph numbers, and what stands in the source is not our
    writing, whatever it reads as.
    """

    source = _level_of(edition)
    if source is None:
        return None
    wrote = dict(source.blocks.values_list("block_id", "text"))
    return [wrote.get(block_id, "") for block_id, _ in rows]


def count(
    edition: Edition,
    rows: list[tuple[str, str]] | None = None,
    theirs: list[str] | None = None,
) -> spelling.Evidence:
    """The count of the edition's text as it stands: in a Portuguese level, of what the level
    wrote itself."""

    rows = _rows(edition) if rows is None else rows
    theirs = _theirs(edition, rows) if theirs is None else theirs
    return spelling.evidence((text for _, text in rows), edition.language, theirs=theirs)


def counted_at_all(edition: Edition) -> bool:
    """Whether this text's spelling or variety is counted: any text in a language with a
    table, and a text we wrote in one that is only told apart. A Portuguese original says
    what its author wrote instead (``published_spelling``)."""

    if edition.language in spelling.LANGUAGES:
        return True
    return edition.language in spelling.TOLD_APART and edition.edition_type not in TAKEN_IN


def _counted(results, input_hash: str, version: str) -> EditionArtifact | None:
    """The count of this very text with this table, where it was made already."""

    return results.filter(input_hash=input_hash, processor_version=version).first()


def counts(payload: dict) -> str:
    """How many words of each spelling a count found, in words."""

    said = ", ".join(f"{count} {_COUNTED[label]}" for label, count in payload["counts"].items())
    if his := payload.get("authors"):
        # a level: the turns its author has in the same paragraphs
        said += f"; the author's own, not counted: {' and '.join(map(str, his.values()))}"
    return said


def _note(edition: Edition, payload: dict) -> None:
    """Say on the edition's page what a text we took in is spelled like, where an importer looks."""

    notes = edition.warnings.filter(code=NOTE_CODE)
    if edition.edition_type not in TAKEN_IN:
        notes.delete()
        return
    counted = counts(payload)
    label = payload["spelling"]
    if not label:
        message = f"Spelling: too few words to say ({counted})."
    elif label == spelling.MIXED:
        words = [pair for found in payload["words"].values() for pair in found]
        examples = ", ".join(word for word, _ in sorted(words, key=lambda pair: -pair[1])[:8])
        message = f"Spelling: mixed ({counted}; {examples})."
    else:
        message = f"Spelling: {NAMES[label]} ({counted})."
    if unseen := payload.get("unseen"):
        # the next German book brings words the table was not made from
        message += (
            " Words with ß that the spelling table has not seen and that are left as they"
            f" are: {', '.join(word for word, _ in unseen)}."
        )
    # a re-ingest clears the edition's notes and keeps its count, so the note is put back
    if list(notes.values_list("message", flat=True)) == [message]:
        return
    notes.delete()
    QAWarning.objects.create(
        edition=edition, code=NOTE_CODE, severity=QAWarning.Severity.INFO, message=message
    )


def expected(edition: Edition) -> str | None:
    """The spelling an original is to have, where Studio knows it; None for anything else.

    An English original: the spelling its author's own text had. A German one: today's.
    """

    if edition.edition_type != Edition.EditionType.ORIGINAL:
        return None
    if edition.language == spelling.GERMAN:
        return spelling.TODAYS
    return authors(edition) if edition.language == spelling.ENGLISH else None


def other_printing(edition: Edition, payload: dict | None = None) -> tuple[str, str] | None:
    """How an original is spelled and how it is to be, where the two are clearly not the
    same; None for a text that is too short to say or as it is to be.

    An English book that spells both ways is what it is, and None as well. A German one that
    does is half in the spelling from before 1996, and no author wrote it so.
    """

    payload = payload if payload is not None else recorded(edition)
    label = (payload or {}).get("spelling")
    wanted = expected(edition)
    if not wanted or not label or label == wanted:
        return None
    if label == spelling.MIXED and edition.language != spelling.GERMAN:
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
    if edition.language == spelling.GERMAN:
        message = (
            "This text is in the German spelling from before 1996. Put it into today's "
            "spelling before levels are made from it (manage.py mend_spelling --original "
            f"{edition.slug} --apply), or resolve this item to keep the text."
        )
    else:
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


def check_written(edition: Edition, payload: dict | None = None) -> None:
    """Open a review item on a text of ours that is clearly in the other form of its language
    than it was to be written in.

    Only where nothing respells one form into the other (Portuguese): an English or German
    text of ours is held to its spelling as it is taken in, and mended where it stands.
    """

    items = edition.warnings.filter(code=WRITTEN_CODE)
    source = edition.source_edition
    wanted = label = None
    if (
        source is not None
        and edition.language in spelling.TOLD_APART
        and edition.edition_type not in TAKEN_IN
    ):
        payload = payload if payload is not None else recorded(edition)
        label = (payload or {}).get("spelling")
        wanted = written_in(source, edition.language)
    if not wanted or label not in spelling.TOLD_APART.get(edition.language, {}) or label == wanted:
        items.filter(resolved_at=None).delete()
        return
    message = (
        f"This text reads as {NAMES[label]} ({counts(payload)}), and it was to be written in "
        f"{NAMES[wanted]}. Put it into {NAMES[wanted]} where it stands (manage.py "
        f"rewrite_variety --only {edition.slug} --apply), or resolve this item to keep the text."
    )
    # open already, or answered by an editor
    if items.filter(message=message).exists():
        return
    items.filter(resolved_at=None).delete()
    QAWarning.objects.create(
        edition=edition, code=WRITTEN_CODE, severity=QAWarning.Severity.WARNING, message=message
    )


def learn_variety(edition: Edition):
    """Ask what English or Portuguese the edition's work was written in, where nobody has
    said, and hold the text against the answer. The paid run, or None where nothing was
    asked."""

    from almonium_studio.spellings import original_variety

    if edition.language not in ASKED or not original_variety.wanted(edition):
        return None
    run = original_variety.ask(edition)
    check_source(edition)
    return run


def _a(name: str) -> str:
    return f"an {name}" if name[0] in "AEIOU" else f"a {name}"


def recorded(edition: Edition) -> dict | None:
    """The count of the text as it stands, or None when it has not been counted."""

    ahead = counts_ahead.read(edition)
    if ahead is not None:
        return ahead.spelling
    return (
        edition.artifacts.filter(kind=EditionArtifact.Kind.SPELLING, is_current=True)
        .values_list("payload", flat=True)
        .first()
    )


def follows(edition: Edition, payload: dict | None) -> str | None:
    """The Portuguese of its author, for a level that wrote too little of its own to be
    counted; None for any other text, and for one whose own writing goes the other way.

    A level of a Portuguese original is its author's sentences and ours. His tell nothing of
    us, so only the level's own turns of phrase are counted (``_theirs``), and most levels
    have few: O Cortiço B2 has eight. Such a level says what its original says, the
    Portuguese its author wrote, as long as ``CLEAR_SHARE`` of what it did write is that
    Portuguese too (the owner, 23 December 2026: "count only what the level wrote itself").
    """

    source = _level_of(edition)
    if source is None or payload is None or payload.get("spelling"):
        return None
    his = written_in(source, edition.language)
    own = payload["counts"]
    if his in own and own[his] >= spelling.CLEAR_SHARE * sum(own.values()):
        return his
    return None


def stands_in(edition: Edition, payload: dict | None = None) -> str:
    """What a counted text stands in: what its count says, and for a level that wrote too
    little of its own, its author's Portuguese (``follows``). Empty where nothing is said."""

    payload = recorded(edition) if payload is None else payload
    return (payload or {}).get("spelling") or follows(edition, payload) or ""


def published_spelling(edition: Edition) -> str | None:
    """What Almonium is told: the spelling the text is in, else nothing.

    Mixed is told of an English text we took in, where it is a fact about the book. It says
    British and American to a reader, so it is never told of a German or Portuguese text.
    """

    if edition.language in spelling.TOLD_APART and edition.edition_type in TAKEN_IN:
        # a Portuguese text we took in is not counted: an original is what its author
        # wrote, and of a translation somebody else made nothing is known
        original = edition.edition_type == Edition.EditionType.ORIGINAL
        return authors(edition) if original else None
    label = stands_in(edition)
    if not label:
        return None
    if label == spelling.MIXED and (
        edition.edition_type not in TAKEN_IN or edition.language != spelling.ENGLISH
    ):
        return None
    return label


def spelling_updated(edition: Edition) -> bool:
    """Whether Almonium is told that we changed this original's spelling: it is one we put
    back into its author's English or into today's German, and it is still one spelling."""

    return (
        bool(edition.spelling_updated)
        and edition.edition_type == Edition.EditionType.ORIGINAL
        and (recorded(edition) or {}).get("spelling") in spelling.SIDES
    )


def authors(edition: Edition, language: str = "") -> str | None:
    """The form of ``language`` (the edition's own, unless said) that the author of the
    edition's book wrote, where Studio knows it. None for a book written in another
    language: Machado de Assis wrote no English."""

    label = WRITES.get(edition.work.original_variety)
    return label if label in spelling.forms(language or edition.language) else None


def written_in(source: Edition, language: str) -> str | None:
    """The form of ``language`` a text we write from ``source`` is to be in; None where
    nothing is decided.

    German: today's spelling. English: the source's own where it is one spelling. Where it
    spells both ways, or is too short to say, the English its author wrote; American where
    nobody knows, and for a source in another language. Portuguese: a translation is
    Brazilian; a level follows the Portuguese its author wrote, where Studio knows it, and
    nothing is said where it does not.
    """

    if language == spelling.GERMAN:
        return spelling.TODAYS
    if language == spelling.PORTUGUESE:
        if source.language != language:
            return spelling.BRAZILIAN
        if source.edition_type in TAKEN_IN:
            return published_spelling(source)
        # made from a text of ours: what that one is in, and Brazilian where it does not say
        return published_spelling(source) or spelling.BRAZILIAN
    if language != spelling.ENGLISH:
        return None
    label = (measure(source) or {}).get("spelling")
    if label in spelling.SIDES:
        return label
    return authors(source, language) or spelling.AMERICAN


def writer_note(source: Edition, language: str) -> str:
    """The line that tells a level or translation writer which form of ``language`` to write
    from ``source``; empty where nothing is decided.

    It is added to the request as it is sent and is no part of the saved prompt, so no
    prompt version changes with it and nothing written before it is asked for again.
    """

    note = WRITER_NOTES.get(written_in(source, language))
    return f"FORM OF THE LANGUAGE\n{note}" if note else ""


def respell_written(blocks, originals: dict[str, str], source: Edition, language: str) -> int:
    """Hold what a model wrote from ``source`` to its spelling and that side's everyday words;
    the number of blocks changed.

    ``blocks`` carry ``block_id`` and ``text``; ``originals`` is the source text by block. An
    English block that came back as it went in is not ours to respell. A German one is
    respelled with the rest: every German text is in today's spelling.
    """

    target = written_in(source, language)
    # nothing respells one Portuguese into the other: the writer is told which to write
    if target not in spelling.SIDES:
        return 0
    ours = [
        block
        for block in blocks
        if language == spelling.GERMAN
        or block.text.strip() != originals.get(block.block_id, "").strip()
    ]
    kept = spelling.names((block.text for block in ours), language) | frozenset(
        (recorded(source) or {}).get("names", [])
    )
    changed = 0
    for block in ours:
        respelled = spelling.respell(block.text, target, kept, everyday=True)
        if respelled != block.text:
            block.text = respelled
            changed += 1
    return changed
