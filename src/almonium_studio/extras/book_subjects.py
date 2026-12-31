"""What every public work is about, once, in the codes of a published subject list.

A reader chooses a book by what kind it is, what it turns on, where and when it is set. The
shelf can only be filtered by that if every book says it in the same words, and the words
have to be fixed before the books are asked: a list we made up and added to later would mean
asking about every book again. So the words are Thema's (EDItEUR's subject list, which the
book trade describes books by, version 1.7), loaded unchanged from its publisher's file
(``load_subject_list``, ``catalog.SubjectHeading``), and each work is asked about once
against the whole of the list a work of literature can be described by: every genre of
fiction, the themes and the features of fiction, poetry, plays and the rest of literature,
children's books, every place and every time, the interests and the styles. A filter the
shelf gets later reads codes the books already have.

The writer is given what the catalogue says of the work and, where the book has one, our own
summary of it and its themes, and answers with codes by field (``ai/book_subjects.py``). A
code the list does not have, or that may not stand in its field, is thrown away without
asking anybody. A second model on another plan, which may search the web, then judges every
code by itself; a code it strikes is dropped. When it leaves the work without a kind, or
names something no code covers, the writer answers once more with what the checker said and
the answer is checked again (``MAX_REPAIRS``). A work ends with codes or a refusal that says
why; nothing waits for a person.

The key is which book it is (title, author, language, year), the list and the prompt
version. Every call is found again by its content (``outside_calls.ask``), so a job stopped
half way pays for nothing twice. The codes are sent to Almonium, which keeps them by work
and puts them on every shelf row, and to its mirrors.
"""

import json
import logging

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from almonium_studio.ai import book_subjects as copy
from almonium_studio.ai import gateway
from almonium_studio.ai.cli_calls import AllowanceUsedUp
from almonium_studio.catalog.models import Edition, EditionArtifact, PipelineRun, SubjectHeading
from almonium_studio.extras import recovery
from almonium_studio.extras.book_pitches import Held, Transient, books, checker
from almonium_studio.jobs import handover, outbox, retry
from almonium_studio.jobs.heartbeat import heartbeat
from almonium_studio.levels.adaptation import digest
from almonium_studio.spending import outside_calls, plan_health

logger = logging.getLogger(__name__)

VERSION = "book-subjects-v1"
# The list the codes come from and its version, as Almonium is told it.
SCHEME = "thema-1.7"
MAX_REPAIRS = 1
REFUSAL = "Subjects refused: "
STAGE = PipelineRun.Stage.BOOK_SUBJECTS
KIND = EditionArtifact.Kind.BOOK_SUBJECTS
STATUS = PipelineRun.Status
# A running job touches its run every minute (`heartbeat`), so one silent this long is dead.
LEASE = recovery.LEASE
# How many works are asked about side by side: a call to the writer and one to a checker
# that may search the web, and at most one more of each. The plans say when it is enough.
AT_ONCE = 6
# The name the dashboard's queues know them by (jobs/queues.py).
BACKLOG = "Book subjects"
PATH = "/internal/books/subjects"


def writer():
    return settings.BOOK_SUBJECTS_WRITER or f"claude-code:{settings.CLAUDE_CODE_MODEL}:medium"


def headings():
    """The list as it was loaded, in the order of its codes; empty where it was not."""

    return list(SubjectHeading.objects.filter(scheme=SCHEME).order_by("code"))


def summary_of(edition):
    """Our own short account of the book and the themes found in it, where it has a guide."""

    from almonium_studio.extras.book_summaries import approved_guides

    guide = approved_guides([edition]).get(edition.id)
    if not guide:
        return {}
    themes = [note.get("label", "") for note in guide.payload.get("themes") or []]
    return {
        "summary": guide.payload.get("quick") or guide.payload.get("nutshell") or "",
        "themes_found": [label for label in themes if label],
    }


def facts(edition):
    """What the codes are given from: the catalogue's facts of the work and our summary."""

    work = edition.work
    return {
        "title": work.title,
        "author": work.author,
        "language": work.original_language,
        "year": work.publication_year,
        "description": work.description,
        **summary_of(edition),
    }


def key(work):
    """What the codes stand for: which book it is, and the list they are from. A description
    or a summary written later does not make them stale."""

    return digest(
        [VERSION, SCHEME, work.title, work.author, work.original_language, work.publication_year]
    )


def approved_rows():
    """Current descriptions whose publication succeeded."""

    return EditionArtifact.objects.filter(
        kind=KIND, is_current=True, pipeline_run__status=STATUS.SUCCEEDED
    )


def approved(works=None):
    """The current codes of each work that has them, by work id."""

    rows = approved_rows()
    if works is not None:
        rows = rows.filter(edition__work__in=works)
    return {row.edition.work_id: row for row in rows.select_related("edition__work")}


def _name(edition):
    return f"{edition.work_id}:{VERSION}:{key(edition.work)}"


def _queue(run):
    from almonium_studio.extras.tasks import describe_book_subjects

    run.status = STATUS.QUEUED
    run.save(update_fields=["status", "updated_at"])
    outbox.enqueue(describe_book_subjects, str(run.id))


def dispatch_all_due():
    """Start works until ``AT_ONCE`` are being asked about; the works started."""

    seat = gateway.route(writer())
    if (
        not settings.BOOK_SUBJECTS_AUTO
        or gateway.unavailable(seat)
        # a plan that refuses starts nothing here until it answers
        or not plan_health.go_on(plan_health.plan_of_seat(seat))
        or not checker()
    ):
        return []
    if not SubjectHeading.objects.filter(scheme=SCHEME).exists():
        logger.error("The subject list %s is not loaded; no book is described", SCHEME)
        return []
    now = timezone.now()
    runs = PipelineRun.objects.filter(stage=STAGE)
    under_way = runs.filter(
        status__in=[STATUS.RUNNING, STATUS.QUEUED], updated_at__gt=now - LEASE
    ).count()
    free = AT_ONCE - under_way
    if free <= 0:
        return []
    # one whose file is not the book is not described: what is said would go with the file
    from almonium_studio.productions.book_queues import deferred_extras
    from almonium_studio.sources import source_check

    held = deferred_extras()
    editions = [e for e in books() if e.pk not in held and not source_check.unsound(e)]
    names = {e.id: _name(e) for e in editions}
    previous = {r.idempotency_key: r for r in runs.filter(idempotency_key__in=names.values())}
    released = {(work_id, row.input_hash) for work_id, row in approved().items()}
    started, waiting = [], 0
    for e in editions:
        name = names[e.id]
        stamp = name.rsplit(":", 1)[1]
        prior = previous.get(name)
        if prior and (
            recovery.refused(prior)
            or (prior.status == STATUS.SUCCEEDED and (e.work_id, stamp) in released)
        ):
            continue
        asked_now = (
            prior
            and prior.status in (STATUS.RUNNING, STATUS.QUEUED)
            and prior.updated_at > now - LEASE
        )
        if len(started) == free:
            # no place for it in this pass: it waits, and is counted
            waiting += not asked_now
            continue
        if _start(e, now):
            started.append(e.work.slug)
    from almonium_studio.jobs.queues import record_backlog

    record_backlog(BACKLOG, waiting=waiting, under_way=under_way + len(started), at_once=AT_ONCE)
    return started


def _start(edition, now):
    """Queue the edition's work unless it is being asked about or was refused; whether it was."""

    name = _name(edition)
    with transaction.atomic():
        run, created = (
            PipelineRun.objects.filter(stage=STAGE)
            .select_for_update(no_key=True)
            .get_or_create(
                idempotency_key=name,
                defaults={
                    "edition": edition,
                    "input_hash": name.rsplit(":", 1)[1],
                    "processor_version": VERSION,
                    "stage": STAGE,
                },
            )
        )
        # one that was held (a plan had no room) is left for a pass after its lease
        if not created and (
            recovery.refused(run) or run.updated_at > now - LEASE or recovery.scheduled(run)
        ):
            return False
        if run.edition_id != edition.id:
            run.edition = edition
            run.save(update_fields=["edition"])
        _queue(run)
    return True


def by_name(work_slugs, *, again=False):
    """Queue the named works now, whether or not the pass runs here; (queued, not queued).

    For a trial of a few books before the pass is switched on, and for a refused work whose
    catalogue facts were put right. A work that has its codes, or is being asked about, is
    left; a refused one is asked again and reads the answers it has.

    With ``again`` a work that has its codes is asked about too: for the works a change of
    the rules is meant for, named one by one. Its codes stay on the shelf until the new ones
    take their place, and where the rules did not change the answers it has are read again
    and nothing is paid.
    """

    wanted = set(work_slugs)
    if not SubjectHeading.objects.filter(scheme=SCHEME).exists():
        return [], sorted(wanted)
    now = timezone.now()
    released = {(work_id, row.input_hash) for work_id, row in approved().items()}
    queued = []
    for e in books():
        if e.work.slug not in wanted or (not again and (e.work_id, key(e.work)) in released):
            continue
        name = _name(e)
        with transaction.atomic():
            run, created = (
                PipelineRun.objects.filter(stage=STAGE)
                .select_for_update(no_key=True)
                .get_or_create(
                    idempotency_key=name,
                    defaults={
                        "edition": e,
                        "input_hash": name.rsplit(":", 1)[1],
                        "processor_version": VERSION,
                        "stage": STAGE,
                    },
                )
            )
            if (
                not created
                and run.status in (STATUS.RUNNING, STATUS.QUEUED)
                and run.updated_at > now - LEASE
            ):
                continue
            run.error = ""
            run.save(update_fields=["error"])
            _queue(run)
        queued.append(e.work.slug)
    return queued, sorted(wanted - set(queued))


def ask(run, seat, purpose, instructions, data, shape, *, cached=False):
    request = {
        "seat": seat,
        "purpose": purpose,
        "caller": VERSION,
        "instructions": instructions,
        "schema": shape.model_json_schema(),
        "input": json.dumps(data, ensure_ascii=False, sort_keys=True),
        # the writer's instructions hold the lists, the same for every book
        **({"prompt_cache": True} if cached else {}),
    }
    try:
        result = outside_calls.ask(request, pipeline_run=run)
    except outside_calls.Refused as refused:
        raise Held(str(refused)) from refused
    if result["status"] == "held":
        raise Held(result["reason"])
    if result["status"] != "completed":
        raise Transient(result["error"])
    return shape.model_validate_json(result["text"])


def shown(fields, listed):
    """The codes as the checker is shown them: each with its heading, the list's note and
    what it is given as."""

    names = {
        "kind": "the kind of book",
        "themes": "a theme the story turns on",
        "features": "a feature of how it is written",
        "places": "a place the story is set in",
        "periods": "a time the story is set in",
        "interests": "an interest",
        "styles": "a style or movement",
    }
    return [
        {
            "code": code,
            "heading": listed[code].heading,
            **({"note": listed[code].notes} if listed[code].notes else {}),
            "as": names[field],
        }
        for field in copy.FIELDS
        for code in fields[field]
    ]


def broader(struck, fields, listed):
    """The codes above each struck place or time in the list, the nearest first.

    The writer drops a city that was struck as too narrow, and the country went with it; here
    the steps up are named for it. The top of a list ("Europe" stays, the bare "1" does not)
    is left out.
    """

    above = {}
    for row in struck:
        code = row["code"]
        if code not in fields["places"] and code not in fields["periods"]:
            continue
        steps, parent = [], listed[code].parent
        while parent in listed and len(parent) > 1:
            steps.append({"code": parent, "heading": listed[parent].heading})
            parent = listed[parent].parent
        if steps:
            above[code] = steps
    return above


def describe(run, book):
    """The work's codes by field, as the checker left them.

    Every answer is found again by its content, so a job taken up after a hold replays the
    answers it has and pays only for the next one.
    """

    listed = {heading.code: heading for heading in headings()}
    if not listed:
        raise Held(f"The subject list {SCHEME} is not loaded")
    parents = {code: heading.parent for code, heading in listed.items()}
    rules = copy.instructions(list(listed.values()))
    struck_all, repairs = [], 0
    run.summary.update(repairs=0, struck=struck_all, thrown=[], missing=[])
    tags = ask(run, writer(), "book_subjects", rules, book, copy.Tags, cached=True)
    while True:
        if not tags.known:
            raise ValueError(REFUSAL + "the writer does not know the book well enough")
        fields, thrown = copy.kept(tags, parents)
        run.summary["thrown"] = sorted({*run.summary["thrown"], *thrown})
        if not fields["kind"]:
            raise ValueError(REFUSAL + "the writer gave no kind of book the list has")
        by = checker()
        if not by:
            raise Held("No checker's plan answers")
        review = ask(
            run,
            by,
            "book_subjects_check",
            copy.CHECK,
            {"book": book, "codes": shown(fields, listed)},
            copy.Review,
        )
        verdicts = {row.code: row for row in review.checked}
        # a code the checker said nothing of was not checked, and is not kept
        struck = [
            {"code": code, "why": verdicts[code].why if code in verdicts else "Not checked."}
            for code in copy.codes_of(fields)
            if code not in verdicts or not verdicts[code].holds
        ]
        gone = {row["code"] for row in struck}
        left = {field: [c for c in codes if c not in gone] for field, codes in fields.items()}
        # one struck in both rounds is written down once
        struck_all.extend(row for row in struck if row not in struck_all)
        missing = [phrase for phrase in review.missing if phrase][:3]
        run.summary.update(checker=by, missing=missing)
        # every place, or every time, struck: where or when the story is set would be lost
        unset = any(fields[field] and not left[field] for field in ("places", "periods"))
        if repairs == MAX_REPAIRS or (left["kind"] and not missing and not unset):
            if not left["kind"]:
                raise ValueError(
                    REFUSAL
                    + "no kind of book passed the check. "
                    + " ".join(f"{row['code']}: {row['why']}" for row in struck)
                )
            return left
        repairs += 1
        run.summary["repairs"] = repairs
        tags = ask(
            run,
            writer(),
            "book_subjects",
            rules + copy.REWRITE,
            {
                **book,
                "candidate": fields,
                "struck": struck,
                "missing": missing,
                "broader": broader(struck, fields, listed),
            },
            copy.Tags,
            cached=True,
        )


def current(run):
    """The run's edition, while it is still the book its work is described from, unchanged."""

    for edition in books():
        if edition.id == run.edition_id:
            from almonium_studio.sources import source_check

            if key(edition.work) == run.input_hash and not source_check.unsound(edition):
                return edition
            return None
    return None


def told(edition, payload):
    """What Almonium is sent for a work."""

    return {"workSlug": edition.work.slug, "scheme": payload["scheme"], "codes": payload["codes"]}


def tell(edition, payload):
    """Send a work's codes to Almonium and its mirrors; raise on failure to deliver them."""

    from almonium_studio.publishing.publication import (
        PublicationError,
        _signed_post,
        announce_to_mirrors,
    )

    failure = "Almonium did not take the subjects"
    body = told(edition, payload)
    try:
        _signed_post(PATH, body, failure=failure, method="PUT")
    except PublicationError as error:
        if retry.cause(error):
            raise
        raise ValueError(str(error)) from error
    announce_to_mirrors(PATH, body, failure=failure, method="PUT")


def send_all(*, main):
    """Send every work's codes again: to the mirrors, with ``main`` to Almonium too.

    For an Almonium that was emptied and filled again; (works sent, works that failed).
    """

    from almonium_studio.publishing.publication import (
        PublicationError,
        _signed_post,
        announce_to_mirrors,
    )

    failure = "Almonium did not take the subjects"
    sent, failed = 0, []
    for row in approved().values():
        body = told(row.edition, row.payload)
        try:
            if main:
                _signed_post(PATH, body, failure=failure, method="PUT")
            failures = announce_to_mirrors(PATH, body, failure=failure, method="PUT")
        except PublicationError as error:
            failures = {"main": str(error)}
        if failures:
            failed.append(row.edition.work.slug)
        else:
            sent += 1
    return sent, failed


def payload_of(fields):
    return {"scheme": SCHEME, "codes": copy.codes_of(fields), "fields": fields}


@transaction.atomic
def release(run, edition, payload):
    Edition.objects.select_for_update(no_key=True).get(pk=run.edition_id)
    if not current(run):
        finish(run, STATUS.CANCELLED, "The book changed while it was described")
        return
    rows = EditionArtifact.objects.filter(kind=KIND)
    rows.filter(edition__work_id=edition.work_id, is_current=True).update(is_current=False)
    rows.update_or_create(
        edition_id=run.edition_id,
        kind=KIND,
        processor_version=VERSION,
        input_hash=run.input_hash,
        defaults={"pipeline_run": run, "payload": payload, "is_current": True},
    )
    run.summary = {**run.summary, "review": "checked"}
    run.summary.pop("pending_publication", None)
    run.progress = 100
    finish(run, STATUS.SUCCEEDED)


def finish(run, status, message=""):
    run.status = status
    run.error = message
    run.finished_at = timezone.now()
    run.save()
    logger.info(
        "Book subjects %s for %s (struck=%s)%s",
        status,
        run.edition.work.slug,
        len(run.summary.get("struck", [])),
        f": {message[:300]}" if message else "",
    )


def generate(run_id):
    """Ask about one queued work. A work queued by name is asked about where the pass is off."""

    if not PipelineRun.objects.filter(pk=run_id, stage=STAGE, status=STATUS.QUEUED).update(
        status=STATUS.RUNNING,
        started_at=timezone.now(),
        updated_at=timezone.now(),
        finished_at=None,
    ):
        return
    run = PipelineRun.objects.select_related("edition__work").get(pk=run_id)
    run.summary.pop("held", None)
    try:
        _generate(run)
    finally:
        # The next start now, not at the quarter hour. One that was held (a plan has no
        # room) starts nothing; the quarter-hour pass tries again.
        if run.status in (STATUS.SUCCEEDED, STATUS.FAILED):
            try:
                dispatch_all_due()
            except Exception:
                logger.exception("Could not queue the next book's subjects")


def _generate(run):
    try:
        with heartbeat(run.id):
            edition = current(run)
            if not edition:
                finish(run, STATUS.CANCELLED, "The book changed before it was described")
                return
            payload = run.summary.get("pending_publication")
            if payload is None:
                payload = payload_of(describe(run, facts(edition)))
                run.summary.update(pending_publication=payload, writer=writer())
                run.save(update_fields=["summary", "updated_at"])
            handover.leave_if_asked()
            if not current(run):
                finish(run, STATUS.CANCELLED, "The book changed before publication")
                return
            tell(edition, payload)
            release(run, edition, payload)
    except Held as held:
        run.started_at = None
        run.summary = {**run.summary, "held": True}
        finish(run, STATUS.CANCELLED, str(held))
    except Transient as broken:
        attempts = run.summary.get("failures", 0) + 1
        run.summary["failures"] = attempts
        finish(run, STATUS.FAILED if attempts >= 3 else STATUS.CANCELLED, str(broken))
    except ValueError as refused:
        finish(run, STATUS.FAILED, str(refused))
    except Exception as error:
        if retry.cause(error) or isinstance(error, AllowanceUsedUp):
            raise
        finish(run, STATUS.FAILED, type(error).__name__)
        raise
