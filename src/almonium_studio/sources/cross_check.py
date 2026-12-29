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
middle of a sentence is a misprint. A longer stretch the models let stand is still listed
(``longer``), since a sentence that is gone leaves nothing ungrammatical behind.

The check is optional: most books outside English and French have no second copy (26 December
2026: 1 of 45 Russian originals). Such a book goes on as it is and its run says it was not
cross-checked. The corrections are made by themselves only while the book is coming in: nothing
is made from it and it is on no shelf. Of any other book the check only lists what it found;
``manage.py cross_check --apply`` then corrects the original, and names what was made from it.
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
from almonium_studio.catalog import book_lock
from almonium_studio.catalog.models import (
    ContentBlock,
    Edition,
    PipelineRun,
    QAWarning,
    SourceDownload,
    Work,
)
from almonium_studio.jobs import outbox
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
# How many places one call shows, and how many of a book are shown at all: a badly scanned copy
# in an older spelling differs in a thousand (Dom Casmurro). The likeliest are shown first.
PLACES_PER_CALL = 60
MAX_PLACES = 420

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


class Held(Exception):
    """A plan cannot be asked now; the name of the plan to wait for."""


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

    work = check_rights(edition).catalog_work_id
    if not work:
        return []
    base = os.environ["ALMONIUM_API_URL"].rstrip("/")
    with urlopen(f"{base}/public/catalog/works/{work}/sources", timeout=20) as response:
        listed = json.load(response)
    own = SourceDownload.objects.filter(edition=edition).values_list("source_page_url", flat=True)
    seen, found = set(own), []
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


def _read(copy: dict, language: str) -> str:
    """The text of another copy, read by the same import as our books."""

    from almonium_studio.ingest.source import ingest_source
    from almonium_studio.sources.source_download import download

    fetched = download(copy["url"], copy["kind"])
    try:
        book = ingest_source(fetched.path, edition_slug="copy", work_slug="copy", language=language)
    finally:
        fetched.path.unlink(missing_ok=True)
    return "\n".join(block.text for block in book.blocks if block.text)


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


def _likeliest(places: list, blocks: list[tuple[str, str]]) -> list:
    """At most ``MAX_PLACES``: two editions first, then a word we have once against one we know."""

    if len(places) <= MAX_PLACES:
        return places
    from collections import Counter

    known = Counter(word.folded for word in text_compare.words(blocks))

    def rank(place):
        ours = [text_compare.fold(word) for word in place.ours.split()]
        theirs = [text_compare.fold(word) for word in place.theirs.split()]
        return (
            place.editions > 1,
            bool(theirs) and all(known[word] for word in theirs),
            bool(ours) and min(known[word] for word in ours) <= 1,
        )

    chosen = set(sorted(places, key=rank, reverse=True)[:MAX_PLACES])
    return [place for place in places if place in chosen]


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


def _verdicts(run: PipelineRun, places: list) -> list[list[dict]]:
    """What each model says of each place. An answer already paid for is found again."""

    from almonium_studio.spending import outside_calls
    from almonium_studio.spending.plan_health import plan_of_seat

    said: list[list[dict]] = [[] for _ in places]
    for start in range(0, len(places), PLACES_PER_CALL):
        shown = places[start : start + PLACES_PER_CALL]
        # a run that says nothing for half an hour is taken for dead
        run.progress = 100 * start // len(places)
        run.save(update_fields=["progress", "updated_at"])
        for seat in _seats():
            answer = outside_calls.ask(
                {
                    "seat": seat,
                    "purpose": "cross_check",
                    "caller": "cross-check",
                    "instructions": RULES,
                    "input": _question(run.edition, shown, start + 1),
                    "schema": SCHEMA,
                },
                pipeline_run=run,
            )
            if answer["status"] == "held":
                raise Held(plan_of_seat(gateway.route(seat)))
            if answer["status"] != "completed":
                raise RuntimeError(answer.get("error") or "The cross-check got no answer.")
            by_id = {row["id"]: row for row in json.loads(answer["text"])["verdicts"]}
            for number in range(len(shown)):
                row = by_id.get(start + number + 1)
                if row:
                    said[start + number].append({**row, "seat": seat})
    return said


def _finding(place, said: list[dict]) -> dict | None:
    """A place at least one model calls a misprint, and whether that is enough to correct it."""

    against = [row for row in said if row["verdict"] == "misprint"]
    if not against:
        return None
    # only a wording another copy has goes in; the model gives it our spelling and its commas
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
        blocks, _texts(edition, copies), {copy["page"] for copy in copies if copy["kind"] in KIN}
    )
    for copy in copies:
        copy.pop("url")
        for beside in used:
            if beside.name == copy["page"]:
                copy |= {"edition": beside.edition, "differences": len(beside.differences)}
    judged = _likeliest(places, blocks)
    try:
        said = _verdicts(run, judged)
    except Held as held:
        return str(held)
    findings = [found for found in map(_finding, judged, said) if found]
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


def edits(edition: Edition, findings: list[dict]) -> dict:
    """The corrections as edits of the original's paragraphs, each where its words still stand."""

    named = {row["block"] for row in findings}
    held = {block.block_id: block for block in edition.blocks.filter(block_id__in=named)}
    found: dict = {}
    for row in findings:
        block = held.get(row["block"])
        start, end = row["start"], row["start"] + len(row["ours"])
        if (
            block is None
            or block.text[start:end] != row["ours"]
            or not block.text[:start].endswith(row["before"])
            or not block.text[end:].startswith(row["after"])
        ):
            continue
        new = row["read"]
        if not row["ours"]:
            # a word joined to the next one by its own last character needs no space: "t-", "l'"
            new += "" if new.endswith(("-", "'", "’")) else " "
        elif not new and block.text[end : end + 1] == " ":
            end += 1
        found.setdefault(block.pk, []).append(Edit(start, end, new))
    return {pk: sorted(rows) for pk, rows in found.items()}


@transaction.atomic
def apply(run: PipelineRun, *, but: PipelineRun | None = None) -> int:
    """Correct the original's words. What was made from it is not touched here."""

    edition = Edition.objects.select_related("work").get(pk=run.edition_id)
    wanted = [row for row in run.summary["findings"] if row["correct"]]
    changes = edits(edition, wanted)
    if changes:
        clean(edition, Cleaning(reason="misprint", edits=changes), apply=True, but=but)
    count = sum(map(len, changes.values()))
    run.summary = {**run.summary, "corrected": count}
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
