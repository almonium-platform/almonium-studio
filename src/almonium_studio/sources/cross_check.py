"""Lay a new book beside other copies of it, and correct the misprints they show.

A clean source is no proof of a clean text. Der Prozess came from a faithful copy of the 1925
first edition with 25 of its misprints, and all of them were levelled and translated; Gutenberg's
Le Blé en herbe has scanning errors a reader stumbles on ("fauteuils de bols" for "bois").

The catalogue knows where else a book's original can be had. Those copies are fetched, compared
word by word (``text_compare``), and two models are shown each place where the others read
another word. A place is corrected when

- copies of two editions agree against ours, and one model calls ours a misprint; or
- there is one other edition only, and both models call it one.

What goes in is always a wording another copy has, never a model's own. Words the others have
and ours lacks are places like any other, up to forty of them: a line the file lost in the
middle of a sentence is a misprint. A stretch of more than six such words is asked about on
its own (``LOST_RULES``): asked whether ours is a misprint, both models called nearly every
one a variant, since a sentence that is gone leaves nothing ungrammatical behind; asked
whether the words are lost, a caption or heading, or another edition's, both found all 16
stretches that had been put back by hand and 17 more in the 565 of 260 books (30 December
2026). One both call lost goes in as the copy prints it, where it is plain prose inside a
paragraph; speech, with quotation marks to open and close, and a line at the head of a
paragraph are listed (``longer``) with what the models said.

The check is optional: most books outside English and French have no second copy (26 December
2026: 1 of 45 Russian originals). Such a book goes on as it is and its run says it was not
cross-checked. The corrections are made by themselves only while the book is coming in: nothing
is made from it and it is on no shelf. Of any other book the check only lists what it found;
``manage.py cross_check --apply`` then corrects the original and, where the same words stand in
them, the levels made from it (``correct``), and names its translations.

Every place is shown to the models. Until 30 December 2026 only the 420 likeliest of a book
were, and fourteen published books had more (O Cortiço 1,657): the rest was looked at by
nobody. A call costs a third of a cent.
"""

from __future__ import annotations

import json
import logging
import os
import uuid
from datetime import timedelta
from urllib.error import URLError
from urllib.request import urlopen

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from almonium_studio.ai import gateway
from almonium_studio.ai.cli_calls import AllowanceUsedUp
from almonium_studio.catalog import book_lock
from almonium_studio.catalog.models import (
    ContentBlock,
    Edition,
    PipelineRun,
    QAWarning,
    SourceDownload,
    Work,
)
from almonium_studio.jobs import independent, outbox
from almonium_studio.processing.text_edits import Edit
from almonium_studio.sources import text_compare
from almonium_studio.sources.text_cleanup import Cleaning, clean, lineage

logger = logging.getLogger(__name__)

VERSION = "cross-check-v1"
ACTIVE = (PipelineRun.Status.QUEUED, PipelineRun.Status.RUNNING)
STALL = timedelta(minutes=30)
ARRIVING = timedelta(days=1)
MISSING_CODE = "passage_other_copies_have"
# Where a copy may come from. Standard Ebooks begins with Gutenberg's text and corrects it against
# a scan: it finds misprints, but the two agreeing is one edition's word, not two.
KIN = (SourceDownload.Kind.GUTENBERG, SourceDownload.Kind.STANDARD_EBOOKS)
LIBRARIES = (
    SourceDownload.Kind.STANDARD_EBOOKS,
    SourceDownload.Kind.GUTENBERG,
    SourceDownload.Kind.WIKISOURCE,
    SourceDownload.Kind.WOLNE_LEKTURY,
    SourceDownload.Kind.ELTEC,
    SourceDownload.Kind.UKRLIB,
    SourceDownload.Kind.ILIBRARY,
)
MAX_COPIES = 4
# How many places one call shows.
PLACES_PER_CALL = 60
STRETCHES_PER_CALL = 50
# How much of our paragraph is shown on each side of a stretch the others have.
AROUND = (300, 220)
# A stretch with one of these is speech or more than one paragraph: its marks open and close
# around words we have, so it is not put in as printed.
NOT_PLAIN = frozenset('"“”„«»\n')
# How much of a paragraph stands on each side of a correction that is looked for in a level.
LEVEL_CONTEXT = 14

RULES = """You are a textual editor. A digital copy of a public-domain book is about to be read \
by people learning its language. Below are places where our copy (A, marked ⟦ ⟧ in its sentence) \
and other copies of the same book (B) read differently. An empty A means that B has words there \
which ours lacks; an empty B, that ours has words the others lack. For each place decide:

- "misprint": A is an error of printing, scanning or typing: it is ungrammatical, a wrong word, \
or makes no sense where it stands, so a reader would stumble or be misled, and B is what was \
meant.
- "variant": A is correct and makes sense, and B is only another wording, word order, spelling, \
inflection, accent or punctuation. An old or regional spelling is a variant, and so are dialect \
and a character's faulty speech. When A can stand, it is a variant, even if B is better. When B \
is the damaged one, it is a variant too.
- "unsure".

Be strict: call it a misprint only if A cannot reasonably stand in a book of its time. Judge \
from the sentences shown; use no tools or files. An inserted or removed word may belong to a \
change of word order shown in a neighbouring place.

In "read" give the words that belong in ⟦ ⟧: for a misprint those of B, spelled and capitalised \
as our copy spells and with the punctuation that belongs between them, otherwise those of A. Keep \
"why" under ten words. Answer for every place."""

LOST_RULES = """You are a textual editor. Our digital copy (A) of a public-domain book has \
been compared with other copies of the same book (B). At each place below, B has a stretch of \
words that A lacks. A's own words at that place are inside ⟦ ⟧ in its sentence; an empty ⟦⟧ \
means A has nothing there. Decide what B's stretch is:

- "lost": words of the author's running text that our copy has lost in typing or scanning: a \
clause, a sentence or a line dropped from inside a sentence or from between two sentences of \
the paragraph. Signs: A reads broken, abrupt or illogical without them; a reply or a step of \
the narration is missing; or the missing words begin or end with the same words as their \
neighbours in A, so that a typist's eye could skip from one to the other.
- "apparatus": not the author's running text at this place: a heading, a running title, a line \
of the contents, the caption of an illustration (it often repeats words of the text nearby), a \
footnote, an editor's or transcriber's note, a line printed twice.
- "edition": the wording of another edition: A reads complete and natural as it stands, and B \
expands, rewrites or reorders it.
- "unsure".

Judge from what is shown; use no tools or files. Keep "why" under twelve words. Answer for \
every place."""

LOST_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["verdicts"],
    "properties": {
        "verdicts": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["id", "verdict", "why"],
                "properties": {
                    "id": {"type": "integer"},
                    "verdict": {
                        "type": "string",
                        "enum": ["lost", "apparatus", "edition", "unsure"],
                    },
                    "why": {"type": "string"},
                },
            },
        }
    },
}

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["verdicts"],
    "properties": {
        "verdicts": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["id", "verdict", "read", "why"],
                "properties": {
                    "id": {"type": "integer"},
                    "verdict": {"type": "string", "enum": ["misprint", "variant", "unsure"]},
                    "read": {"type": "string"},
                    "why": {"type": "string"},
                },
            },
        }
    },
}


class Held(AllowanceUsedUp):
    """The outside call already knows the plan and model scope it needs."""

    def __init__(self, plan):
        super().__init__(plan)
        self.waiting_plans = (plan,)


def _seats() -> list[str]:
    return [seat.strip() for seat in settings.CROSS_CHECK_SEATS.split(",") if seat.strip()]


def applies(edition: Edition) -> bool:
    """Whether the check is for this edition, and this environment can make it."""

    if (
        edition.edition_type != Edition.EditionType.ORIGINAL
        or edition.source_edition_id
        or edition.work.visibility != Work.Visibility.PUBLIC
        or not os.environ.get("ALMONIUM_API_URL")
        or len(_seats()) < 2
    ):
        return False
    routed = [gateway.route(seat) for seat in _seats()]
    return all(seat.on_plan and not gateway.unavailable(seat) for seat in routed)


def is_fresh(edition: Edition) -> bool:
    """Whether the book is still coming in: nothing is made from it, and it is on no shelf.

    A book a reader asked for is shelved as it arrives, minutes before this check, so one
    imported within a day (``ARRIVING``) counts as coming in though it is published.
    """

    on_shelf = edition.published_at and edition.created_at < timezone.now() - ARRIVING
    return not on_shelf and len(lineage(edition)) == 1


def latest(edition: Edition) -> PipelineRun | None:
    """The check of the edition's text as it stands; a clean-up moves the check along."""

    from almonium_studio.catalog.content_hashes import _edition_content_hash

    return edition.pipeline_runs.filter(
        stage=PipelineRun.Stage.CROSS_CHECK, input_hash=_edition_content_hash(edition)
    ).first()


def queue_check(edition: Edition, *, report: bool = False) -> PipelineRun:
    """Queue the check, once per text; one that failed or went quiet starts over.

    With ``report`` it says what it found and changes nothing, however new the book is.
    """

    from almonium_studio.catalog.content_hashes import _edition_content_hash
    from almonium_studio.sources.tasks import cross_check_text

    digest = _edition_content_hash(edition)
    with transaction.atomic():
        run, created = PipelineRun.objects.get_or_create(
            idempotency_key=f"{edition.pk}:{digest}:cross-check:{VERSION}",
            defaults={
                "edition": edition,
                "stage": PipelineRun.Stage.CROSS_CHECK,
                "processor_version": VERSION,
                "input_hash": digest,
                "summary": {"report": report},
            },
        )
        if not created:
            if run.status in ACTIVE and run.updated_at > timezone.now() - STALL:
                return run
            run.status, run.error = PipelineRun.Status.QUEUED, ""
            run.summary = {"report": report}
            run.save(update_fields=["status", "error", "summary", "updated_at"])
        outbox.enqueue(cross_check_text, str(run.pk))
    return run


def queue_after(source_run: PipelineRun) -> None:
    """After a fresh book's source check. A book is never lost over this one."""

    edition = Edition.objects.select_related("work").get(pk=source_run.edition_id)
    try:
        if applies(edition) and is_fresh(edition) and latest(edition) is None:
            queue_check(edition)
    except Exception:
        logger.exception("Could not queue the cross-check of edition %s", edition.pk)


def copies_known(edition: Edition) -> list[dict]:
    """Where else the catalogue says the book's original can be had, other than our own file."""

    from almonium_studio.publishing.publication import check_rights

    own = SourceDownload.objects.filter(edition=edition).values_list("source_page_url", flat=True)
    seen, found = set(own), []
    # a copy somebody found for this book comes before what the catalogue lists
    for copy in edition.work.other_copies.all():
        if copy.page_url not in seen:
            seen.add(copy.page_url)
            found.append(
                {
                    "kind": copy.kind,
                    "page": copy.page_url,
                    "url": copy.download_url,
                    "further": copy.further,
                    "text": copy.text,
                }
            )
    work = check_rights(edition).catalog_work_id
    listed = []
    if work:
        base = os.environ["ALMONIUM_API_URL"].rstrip("/")
        with urlopen(f"{base}/public/catalog/works/{work}/sources", timeout=20) as response:
            listed = json.load(response)
    for row in listed:
        kind, page = str(row.get("kind")).lower(), row.get("pageUrl")
        if (
            kind in LIBRARIES
            and row.get("language") == edition.language
            and not row.get("translation")
            and row.get("downloadUrl")
            and page not in seen
        ):
            seen.add(page)
            found.append({"kind": kind, "page": page, "url": row["downloadUrl"]})
    return found[:MAX_COPIES]


def _own_edition(edition: Edition) -> set[str]:
    """The copies an earlier comparison found to be of our own edition. They stay so.

    Every word corrected in ours is one more difference from the file it came from. After
    seventy corrections the first edition of Wuthering Heights, which is our text, differed
    from ours enough to count as another edition, and where it read as we do the place was
    taken for the third copy's own variant: 524 of 525 places were shown to nobody when the
    book was compared again (30 December 2026).
    """

    earlier = edition.pipeline_runs.filter(
        stage=PipelineRun.Stage.CROSS_CHECK, status=PipelineRun.Status.SUCCEEDED
    ).values_list("summary", flat=True)
    return {
        copy["page"]
        for summary in earlier
        for copy in summary.get("copies", [])
        if copy.get("edition") == 0 and "differences" in copy
    }


def _read(copy: dict, language: str) -> str:
    """The text of another copy, read by the same import as our books."""

    from almonium_studio.ingest.source import ingest_source
    from almonium_studio.sources.source_download import download

    if copy.get("text"):
        return copy["text"]  # its words are kept with the book: nothing is fetched
    lines = []
    # a copy somebody found may be kept on several pages: they are read one after another
    further = copy.get("further") or []
    for url in (copy["url"], *further):
        fetched = download(url, copy["kind"], piece=bool(further))
        try:
            book = ingest_source(
                fetched.path, edition_slug="copy", work_slug="copy", language=language
            )
        finally:
            fetched.path.unlink(missing_ok=True)
        lines += [block.text for block in book.blocks if block.text]
    return "\n".join(lines)


def _texts(edition: Edition, copies: list[dict]) -> dict[str, str]:
    texts = {}
    for copy in copies:
        try:
            texts[copy["page"]] = _read(copy, edition.language)
        except Exception as error:  # a copy that cannot be had or read is one copy fewer
            copy["problem"] = str(error)[:300]
            logger.info("%s: no copy from %s: %s", edition.slug, copy["page"], error)
    return texts


def _blocks(edition: Edition) -> list[tuple[str, str]]:
    return list(
        edition.blocks.exclude(
            block_type__in=(ContentBlock.BlockType.IMAGE, ContentBlock.BlockType.SEPARATOR)
        )
        .order_by("chapter__sequence", "sequence")
        .values_list("block_id", "text")
    )


def _question(edition: Edition, places: list, first: int) -> str:
    lines = [
        f"BOOK: {edition.title} — {edition.author} — language: {edition.language} — "
        f"first published: {edition.work.publication_year or 'unknown'}",
        "",
        "PLACES",
    ]
    for number, place in enumerate(places, first):
        sentence = f"{place.before}⟦{place.ours}⟧{place.after}".replace("\n", " ")
        lines += [f"{number}. {sentence}", f"   A: “{place.ours}”  B: “{place.theirs}”"]
    return "\n".join(lines)


def _is_stretch(place) -> bool:
    return len(text_compare.WORD.findall(place.theirs)) > text_compare.MAX_WORDS


def _stretches(edition: Edition, places: list, first: int, blocks: dict) -> str:
    """The stretches the others have, each in more of our paragraph than a word needs."""

    lines = [
        f"BOOK: {edition.title} — {edition.author} — language: {edition.language} — "
        f"first published: {edition.work.publication_year or 'unknown'}",
        "",
        "PLACES",
    ]
    for number, place in enumerate(places, first):
        text, kind = blocks[place.block]
        shown = (
            f"{text[max(0, place.start - AROUND[0]) : place.start]}⟦{place.ours}⟧"
            f"{text[place.end : place.end + AROUND[1]]}"
        ).replace("\n", " ")
        theirs = place.theirs.replace("\n", " ")
        lines += [f"{number}. ({kind}) {shown}", f"   A: “{place.ours}”  B: “{theirs}”"]
    return "\n".join(lines)


def read_panel(run, caller, rules, question, schema):
    """Ask each source reader separately. Only a full panel can change the text."""
    from almonium_studio.spending import outside_calls
    from almonium_studio.spending.plan_health import plan_of_seat

    def read(seat):
        answer = outside_calls.ask(
            {
                "seat": seat,
                "purpose": "cross_check",
                "caller": caller,
                "instructions": rules,
                "input": question,
                "schema": schema,
            },
            pipeline_run=run,
        )
        if answer["status"] == "held":
            raise Held(plan_of_seat(gateway.route(seat)))
        if answer["status"] != "completed":
            raise RuntimeError(answer.get("error") or f"The {caller} got no answer.")
        return seat, {row["id"]: row for row in json.loads(answer["text"])["verdicts"]}

    return independent.panel(_seats(), read)


@independent.reading_pass()
def _verdicts(run: PipelineRun, places: list) -> list[list[dict]]:
    """What each model says of each place. An answer already paid for is found again.

    A word is asked about as a misprint; a stretch the others have, whether it is lost.
    """

    edition = run.edition
    blocks = {
        block: (text, kind)
        for block, text, kind in edition.blocks.values_list("block_id", "text", "block_type")
    }
    pending = independent.Pending()
    said: list[list[dict]] = [[] for _ in places]
    words = [number for number, place in enumerate(places) if not _is_stretch(place)]
    stretches = [number for number, place in enumerate(places) if _is_stretch(place)]
    asked = 0
    for numbers, size, rules, schema in (
        (words, PLACES_PER_CALL, RULES, SCHEMA),
        (stretches, STRETCHES_PER_CALL, LOST_RULES, LOST_SCHEMA),
    ):
        for start in range(0, len(numbers), size):
            shown = [places[number] for number in numbers[start : start + size]]
            # a run that says nothing for half an hour is taken for dead
            run.progress = 100 * asked // len(places)
            run.save(update_fields=["progress", "updated_at"])
            asked += len(shown)
            question = (
                _question(edition, shown, start + 1)
                if rules is RULES
                else _stretches(edition, shown, start + 1, blocks)
            )

            with pending.attempt():
                readings = read_panel(run, "cross-check", rules, question, schema)
                for seat, by_id in readings:
                    for place, number in enumerate(numbers[start : start + size], start + 1):
                        if row := by_id.get(place):
                            said[number].append({**row, "seat": seat})
    pending.finish()
    return said


def _as_printed(place, kind: str) -> str | None:
    """A lost stretch as the copy prints it, where it can go in so: plain prose of one
    paragraph, after words of ours. Speech and a line at a paragraph's head are for a person.
    """

    stretch = place.stretch
    plain = stretch and not NOT_PLAIN & set(stretch) and not stretch.startswith(("—", "–"))
    inside = not place.ours and place.before.strip() and kind == "paragraph"
    return stretch if plain and inside else None


def _finding(place, said: list[dict], kind: str = "paragraph") -> dict | None:
    """A place at least one model calls a misprint or lost words, and whether that is enough
    to correct it."""

    against = [row for row in said if row["verdict"] in ("misprint", "lost")]
    if not against:
        return None
    if any(row["verdict"] == "lost" for row in against):
        read = _as_printed(place, kind)
    else:
        # only a wording another copy has goes in; the model gives it our spelling and commas
        theirs = [text_compare.fold(word) for word in text_compare.WORD.findall(place.theirs)]
        read = next(
            (
                row["read"].strip()
                for row in against
                if [text_compare.fold(word) for word in text_compare.WORD.findall(row["read"])]
                == theirs
            ),
            None,
        )
    enough = len(against) >= (1 if place.editions > 1 else 2)
    return {
        "block": place.block,
        "start": place.start,
        "ours": place.ours,
        "read": place.theirs if read is None else read,
        "before": place.before[-60:],
        "after": place.after[:40],
        "editions": place.editions,
        "models": len(against),
        "why": against[0]["why"][:200],
        # words of two paragraphs of the copy are no reading of one place of ours
        "correct": enough and read is not None and "\n" not in place.theirs,
    }


def check(run: PipelineRun) -> str:
    """Compare, judge and, for a fresh book, correct. Returns the plan it must wait for, if any."""

    edition = run.edition
    try:
        copies = copies_known(edition)
    except (URLError, TimeoutError, ValueError) as error:
        logger.warning("%s: the catalogue's copies could not be listed: %s", edition.slug, error)
        copies = []
    blocks = _blocks(edition)
    places, used = text_compare.places(
        blocks,
        _texts(edition, copies),
        {copy["page"] for copy in copies if copy["kind"] in KIN},
        _own_edition(edition),
    )
    for copy in copies:
        copy.pop("url")
        copy.pop("further", None)
        copy.pop("text", None)
        for beside in used:
            if beside.name == copy["page"]:
                copy |= {"edition": beside.edition, "differences": len(beside.differences)}
    judged = places
    try:
        said = _verdicts(run, judged)
    except Held as held:
        return "|".join(held.waiting_plans)
    kinds = dict(edition.blocks.values_list("block_id", "block_type"))
    findings = [
        found
        for place, rows in zip(judged, said, strict=True)
        if (found := _finding(place, rows, kinds.get(place.block, "")))
    ]
    gaps = text_compare.missing(used, text_compare.words(blocks))
    report = run.summary.get("report", False)
    run.summary = {
        "report": report,
        # a copy of our own edition repeats its misprints: it checks nothing
        "checked": any(copy.edition for copy in used),
        "copies": copies,
        "places": len(places),
        "judged": len(judged),
        "findings": findings,
        "longer": [
            {
                "block": place.block,
                "ours": place.ours,
                "theirs": place.theirs,
                "before": place.before[-60:],
                "after": place.after[:40],
                "editions": place.editions,
                "verdicts": [row["verdict"] for row in rows],
            }
            for place, rows in zip(judged, said, strict=True)
            if len(text_compare.WORD.findall(place.theirs)) > text_compare.MAX_WORDS
        ],
        "missing": [{"after": block, "text": text[:600]} for block, text in gaps],
    }
    with transaction.atomic():
        book_lock.take(edition)
        run.save(update_fields=["summary", "updated_at"])
        if is_fresh(edition) and not report:
            apply(run, but=run)
            _tell_missing(run, gaps)
        _done(run)
    return ""


def _done(run: PipelineRun) -> None:
    from almonium_studio.catalog.content_hashes import _edition_content_hash

    run.status, run.progress, run.finished_at = PipelineRun.Status.SUCCEEDED, 100, timezone.now()
    run.input_hash = _edition_content_hash(Edition.objects.get(pk=run.edition_id))
    run.idempotency_key = f"{run.edition_id}:{run.input_hash}:cross-check:{uuid.uuid4().hex[:8]}"
    run.save()


def standing(edition: Edition, findings: list[dict]) -> list[tuple[ContentBlock, dict]]:
    """The findings whose words still stand in the original as the comparison saw them."""

    named = {row["block"] for row in findings}
    held = {block.block_id: block for block in edition.blocks.filter(block_id__in=named)}
    found = []
    for row in findings:
        block = held.get(row["block"])
        start, end = row["start"], row["start"] + len(row["ours"])
        if (
            block is not None
            and block.text[start:end] == row["ours"]
            and block.text[:start].endswith(row["before"])
            and block.text[end:].startswith(row["after"])
        ):
            found.append((block, row))
    return found


def _made(edition: Edition, findings: list[dict]) -> list[tuple[ContentBlock, dict, Edit]]:
    """The findings that are corrected, each with the edit of the original's paragraph.

    A finding whose words no longer stand is not among them, nor a removal that would leave a
    stray mark (``_without``), nor a place two findings read two ways (``_apart``).
    """

    found: dict = {}
    for block, row in standing(edition, findings):
        start, end = row["start"], row["start"] + len(row["ours"])
        new = row["read"]
        if not row["ours"]:
            # a word joined to the next one by its own last character needs no space: "t-", "l'"
            new += "" if new.endswith(("-", "'", "’")) else " "
        elif not new:
            end = _without(block.text, start, end)
            if end is None:
                continue
        found.setdefault(block.pk, []).append((block, row, Edit(start, end, new)))
    made = []
    for rows in found.values():
        apart = set(_apart([edit for _, _, edit in rows]))
        for block, row, edit in rows:
            if edit in apart:
                # the same correction found in two copies is made once
                apart.discard(edit)
                made.append((block, row, edit))
    return made


def edits(edition: Edition, findings: list[dict]) -> dict:
    """The corrections as edits of the original's paragraphs, each where its words still stand."""

    found: dict = {}
    for block, _, edit in _made(edition, findings):
        found.setdefault(block.pk, []).append(edit)
    return {pk: sorted(rows) for pk, rows in found.items()}


def _apart(rows: list[Edit]) -> list[Edit]:
    """The edits of one paragraph that meet no other.

    Two copies can read one place two ways: in *Robinson Crusoe* one lacked "of that" where the
    other read "that" as "them", both findings were agreed, and on 31 December 2026 the two
    together failed every correction of the book ("Edits overlap"). Which copy is right is a
    reader's call, so neither is made and the rest of the book is corrected. The same edit
    found twice counts once.
    """

    rows = sorted(set(rows))
    return [
        edit
        for edit in rows
        if not any(
            other is not edit
            and (edit.start == other.start or (edit.start < other.end and other.start < edit.end))
            for other in rows
        )
    ]


def _without(text: str, start: int, end: int) -> int | None:
    """Where the removal of a word ends: with the space after it.

    A word that stands between a space and a mark ("havia duvidar; duvidar; toda", the first
    one) cannot be taken out by itself: "havia ; duvidar" is what *O Alienista* read for half
    an hour on 30 December 2026. Which of the two marks goes with it is a reader's call, so
    such a place is left as it is (``None``).
    """

    if text[end : end + 1] == " ":
        return end + 1
    if text[end : end + 1] in tuple(";:,.!?…") and text[start - 1 : start] == " ":
        return None
    return end


def _near(text: str, tail: bool) -> str:
    """About ``LEVEL_CONTEXT`` characters next to a place, begun or ended at a word."""

    if tail:
        cut = text[-LEVEL_CONTEXT:]
        return cut[cut.find(" ") + 1 :] if " " in cut and len(text) > LEVEL_CONTEXT else cut
    cut = text[:LEVEL_CONTEXT]
    return cut[: cut.rfind(" ")] if " " in cut and len(text) > LEVEL_CONTEXT else cut


def _level_edit(text: str, row: dict) -> Edit | None:
    """The correction in a level's paragraph, where the original's words stand in it once.

    A lost stretch is not put into a level: a level says the passage in its own words, and
    the few letters either side of the place do not tell whether it already has it. On
    30 December 2026 two levels of *Little Women*, where the stretch had been put back by hand
    in the level's wording, were given the original's sentence as well.
    """

    if not row["ours"] and len(row["read"].split()) > text_compare.MAX_WORDS:
        return None
    before, after = _near(row["before"], True), _near(row["after"], False)
    if len(before.strip()) < 4 or len(after.strip()) < 4:
        return None
    old = before + row["ours"] + after
    if text.count(old) != 1:
        return None
    read = row["read"]
    if not row["ours"]:
        read += "" if read.endswith(("-", "'", "’")) else " "
        if before + read + after in text:
            return None
    start = text.index(old) + len(before)
    end = start + len(row["ours"])
    if not read:
        end = _without(text, start, end)
        if end is None:
            return None
    return Edit(start, end, read)


def correct(
    edition: Edition, findings: list[dict], *, reason: str = "misprint", but=None
) -> tuple[int, int]:
    """Put these corrections into the original, and into what was made from it in its language.

    A level keeps most of the original's sentences, and the misprint with them: it is corrected
    there where the same words stand once (``_level_edit``), and only where the original itself
    is corrected now: a place the original no longer has as the comparison saw it was mended
    since, and its levels with it. A translation is not touched; its
    writer read the word in its sentence and mostly wrote what was meant. Of a finished book
    every edition must stand afterwards as it stood (``spelling_mend.carried_out``), or
    nothing is changed and ``ValueError`` says why. Returns how many places were corrected in
    the original and in the levels.
    """

    from almonium_studio.spellings.spelling_mend import carried_out

    live = [row for _, row, _ in _made(edition, findings)]
    changes = edits(edition, live)
    count = sum(map(len, changes.values()))
    if not count:
        return 0, 0
    family = lineage(edition)
    if len(family) == 1:
        clean(edition, Cleaning(reason=reason, edits=changes), apply=True, but=but)
        return count, 0
    in_levels = 0
    for made in family[1:]:
        if made.language != edition.language:
            continue
        held = {
            block.block_id: block
            for block in made.blocks.filter(block_id__in={row["block"] for row in live})
        }
        for row in live:
            block = held.get(row["block"])
            edit = block and _level_edit(block.text, row)
            if edit and not any(
                edit.start < other.end and other.start < edit.end
                for other in changes.get(block.pk, [])
            ):
                changes.setdefault(block.pk, []).append(edit)
                in_levels += 1
    with transaction.atomic():
        carried_out(edition, family, {pk: sorted(rows) for pk, rows in changes.items()}, reason)
    return count, in_levels


@transaction.atomic
def apply(run: PipelineRun, *, but: PipelineRun | None = None) -> int:
    """Correct the words two sources agree on, in the original and in its levels."""

    edition = Edition.objects.select_related("work").get(pk=run.edition_id)
    wanted = [row for row in run.summary["findings"] if row["correct"]]
    count, in_levels = correct(edition, wanted, but=but)
    run.summary = {**run.summary, "corrected": count, "corrected_in_levels": in_levels}
    run.save(update_fields=["summary", "updated_at"])
    return count


def _tell_missing(run: PipelineRun, gaps: list[tuple[str, str]]) -> None:
    """Two other editions have a passage we have not: nothing is made until someone looks."""

    edition = run.edition
    edition.warnings.filter(code=MISSING_CODE, resolved_at=None).delete()
    for block_id, text in gaps:
        QAWarning.objects.create(
            edition=edition,
            pipeline_run=run,
            block=edition.blocks.filter(block_id=block_id).first(),
            code=MISSING_CODE,
            severity=QAWarning.Severity.WARNING,
            message=(
                f"Two other editions have {len(text.split())} words after {block_id} that this "
                f"book lacks: “{text[:300]}…”"
            ),
        )
    if gaps:
        logger.error("%s lacks %s passage(s) two other editions have.", edition.slug, len(gaps))
        Edition.objects.filter(pk=edition.pk, status=Edition.Status.READY).update(
            status=Edition.Status.REVIEW
        )


def open_question(edition: Edition) -> str:
    items = edition.warnings.filter(code=MISSING_CODE, resolved_at=None)
    return " ".join(items.values_list("message", flat=True))
