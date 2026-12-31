"""One checked pitch for every public work: a line for the shelf and a paragraph for its page.

A reader who has never heard of a book needs a reason to open it. The description every
edition has is neutral on purpose and in the book's language; the pitch says what the book
is about and why it is worth reading, in the interface's language, so that it can be read
by somebody who cannot read the book yet.

It is written from the work's own facts (title, author, language, year, description) and
what the writer knows of the book, never from the text: one small call a work, so every book
on the shelf gets one, text-only arrivals too. A second model then looks up every statement
about the world outside the story on the web (Codex, or another Claude model than the writer
when the Codex plan does not answer), and a pitch it does not pass
is corrected by the writer and checked again, ``MAX_REPAIRS`` times at most. A work ends
with an approved pitch or a refusal that says why; nothing waits for a person, and a work
without a pitch shows its description as before.

The key is which book it is (title, author, language, year), the language written in and
the prompt version; a description reworded later leaves the pitch as it is. Every call is
found again by its content (``outside_calls.ask``), so a job stopped half way pays for
nothing twice. An approved pitch is sent to Almonium, which keeps it by work, and to its
mirrors; the one kept there stays until a newer one is approved.
"""

import json
import logging

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from almonium_studio.ai import book_pitch as copy
from almonium_studio.ai import gateway
from almonium_studio.ai.cli_calls import AllowanceUsedUp
from almonium_studio.catalog.models import Edition, EditionArtifact, PipelineRun
from almonium_studio.extras import recovery
from almonium_studio.jobs import handover, outbox, retry
from almonium_studio.jobs.heartbeat import heartbeat
from almonium_studio.levels.adaptation import digest
from almonium_studio.spending import outside_calls, plan_health

logger = logging.getLogger(__name__)

VERSION = "book-pitch-v1"
# The interface is English only. Another interface language is another pitch a work.
LANGUAGE = "en"
MAX_REPAIRS = 2
MORE_ROUNDS = 2
REFUSAL = "Pitch refused: "
STAGE = PipelineRun.Stage.BOOK_PITCH
KIND = EditionArtifact.Kind.BOOK_PITCH
STATUS = PipelineRun.Status
# A running job touches its run every minute (`heartbeat`), so one silent this long is dead.
LEASE = recovery.LEASE
# How many are written side by side. A pitch is a small call to the writer and one to a
# checker that searches the web, and one more of each for every correction; six at once is
# far below what the plans carry, and the plans say when it is enough (a closed plan starts
# nothing, a refused job is held for the quarter-hour pass).
AT_ONCE = 6
# The name the dashboard's queues know the pitches by (jobs/queues.py).
BACKLOG = "Book pitches"
PATH = "/internal/books/pitches"


def writer():
    return settings.BOOK_PITCH_WRITER or f"claude-code:{settings.CLAUDE_CODE_MODEL}:medium"


def checker():
    """The checker to ask now: the first whose plan is signed in here and answers, or None.

    Each of them looks the claims up on the web and none is the writer's model, so which one
    answers does not change what a pitch has to pass. A plan that refuses is passed over
    without being asked (the meters and the other jobs find out when it answers again); only
    when every checker's plan refuses is one job sent to look.
    """

    here = [
        (written, plan_health.plan_of_seat(seat))
        for written in settings.BOOK_PITCH_CHECKERS
        if not gateway.unavailable(seat := gateway.route(written.removesuffix(":search")))
    ]
    for written, plan in here:
        if plan_health.is_open(plan):
            return written
    for written, plan in here:
        if plan_health.take_trial(plan):
            return written
    return None


def books():
    """The published original each public work is pitched from, one a work.

    A work the owner closed to paid work (``no_spending``) gets one too: the book is on the
    shelf whatever else is made for it, and a pitch is what gets it opened.
    """

    from almonium_studio.extras.book_summaries import originals

    first = {}
    for edition in originals().order_by("-published_at", "slug"):
        first.setdefault(edition.work_id, edition)
    return list(first.values())


def facts(work):
    """What a pitch is made from: what the catalogue says of the work, and nothing of its text."""

    return {
        "title": work.title,
        "author": work.author,
        "language": work.original_language,
        "year": work.publication_year,
        "description": work.description,
    }


def key(work):
    """What a pitch stands for: which book it is. A description that is written or reworded
    later does not make the pitch stale, so it is shown to the writer and is not in the key."""

    return digest(
        [VERSION, LANGUAGE, work.title, work.author, work.original_language, work.publication_year]
    )


def approved(works=None):
    """The current approved pitch of each work that has one, by work id."""

    rows = EditionArtifact.objects.filter(
        kind=KIND, is_current=True, pipeline_run__status=STATUS.SUCCEEDED
    )
    if works is not None:
        rows = rows.filter(edition__work__in=works)
    return {row.edition.work_id: row for row in rows.select_related("edition__work")}


def dispatch_all_due():
    """Start pitches until ``AT_ONCE`` are being written; the works started."""

    from almonium_studio.extras.tasks import write_book_pitch

    seat = gateway.route(writer())
    if (
        not settings.BOOK_PITCHES_AUTO
        or gateway.unavailable(seat)
        # a plan that refuses starts nothing here until it answers
        or not plan_health.go_on(plan_health.plan_of_seat(seat))
        or not checker()
    ):
        return []
    now = timezone.now()
    runs = PipelineRun.objects.filter(stage=STAGE)
    under_way = runs.filter(
        status__in=[STATUS.RUNNING, STATUS.QUEUED], updated_at__gt=now - LEASE
    ).count()
    free = AT_ONCE - under_way
    if free <= 0:
        return []
    # one whose file is not the book is not pitched: the pitch would go with the file
    from almonium_studio.productions.book_queues import deferred_extras
    from almonium_studio.sources import source_check

    held = deferred_extras()
    editions = [e for e in books() if e.pk not in held and not source_check.unsound(e)]
    names = {e.id: f"{e.work_id}:{VERSION}:{key(e.work)}" for e in editions}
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
        written_now = (
            prior
            and prior.status in (STATUS.RUNNING, STATUS.QUEUED)
            and prior.updated_at > now - LEASE
        )
        if len(started) == free:
            # no place for it in this pass: it waits, and is counted
            waiting += not written_now
            continue
        with transaction.atomic():
            run, created = runs.select_for_update(no_key=True).get_or_create(
                idempotency_key=name,
                defaults={
                    "edition": e,
                    "input_hash": stamp,
                    "processor_version": VERSION,
                    "stage": STAGE,
                },
            )
            # one that was held (a plan had no room) is left for a pass after its lease
            if not created and (
                recovery.refused(run) or run.updated_at > now - LEASE or recovery.scheduled(run)
            ):
                continue
            run.edition = e
            run.status = STATUS.QUEUED
            run.save(update_fields=["edition", "status", "updated_at"])
            outbox.enqueue(write_book_pitch, str(run.id))
            started.append(e.work.slug)
    from almonium_studio.jobs.queues import record_backlog

    record_backlog(BACKLOG, waiting=waiting, under_way=under_way + len(started), at_once=AT_ONCE)
    return started


def again(work_slug):
    """Give one refused pitch ``MORE_ROUNDS`` more corrections; its work, or None.

    Its drafts and verdicts are found again by their content, so only the further rounds are
    paid for. A work with no refused pitch, or one the catalogue has since changed, starts
    nothing.
    """

    from almonium_studio.extras.tasks import write_book_pitch

    for e in books():
        if e.work.slug != work_slug:
            continue
        with transaction.atomic():
            run = (
                PipelineRun.objects.select_for_update(no_key=True)
                .filter(
                    stage=STAGE,
                    idempotency_key=f"{e.work_id}:{VERSION}:{key(e.work)}",
                    status=STATUS.FAILED,
                    error__startswith=REFUSAL,
                )
                .first()
            )
            if not run:
                return None
            run.summary["more_rounds"] = run.summary.get("more_rounds", 0) + MORE_ROUNDS
            run.status, run.error = STATUS.QUEUED, ""
            run.save(update_fields=["status", "error", "summary", "updated_at"])
            outbox.enqueue(write_book_pitch, str(run.id))
        return work_slug
    return None


class Held(Exception):
    pass


class Transient(Exception):
    pass


def ask(run, seat, purpose, instructions, data, shape):
    request = {
        "seat": seat,
        "purpose": purpose,
        "caller": VERSION,
        "instructions": instructions,
        "schema": shape.model_json_schema(),
        "input": json.dumps(data, ensure_ascii=False, sort_keys=True),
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


def write(run, book):
    """The draft the checker passed, corrected on the way as often as ``MAX_REPAIRS``.

    Every answer is found again by its content, so a job taken up after a hold replays the
    drafts and verdicts it has and pays only for the next one.
    """

    feedback = []
    run.summary.update(repairs=0, feedback=feedback, checked=[])
    draft = ask(run, writer(), "book_pitch", copy.WRITE, book, copy.Draft)
    while True:
        if not draft.enough:
            raise ValueError(REFUSAL + "the writer does not know the book well enough")
        if wrong := copy.problems(draft):
            said = " ".join(wrong)
        else:
            by = checker()
            if not by:
                raise Held("No checker's plan answers")
            verdict = ask(
                run,
                by,
                "book_pitch_check",
                copy.CHECK,
                {"book": book, "candidate": draft.model_dump(exclude={"enough"})},
                copy.Verdict,
            )
            run.summary.update(checker=by, checked=[row.model_dump() for row in verdict.checked])
            if verdict.approved:
                return draft
            said = verdict.feedback
        feedback.append(said)
        if len(feedback) > MAX_REPAIRS + run.summary.get("more_rounds", 0) or not said:
            raise ValueError(REFUSAL + said)
        corrected = ask(
            run,
            writer(),
            "book_pitch",
            copy.REWRITE,
            {**book, "candidate": draft.model_dump(exclude={"enough"}), "feedback": said},
            copy.Draft,
        )
        if corrected == draft:
            raise ValueError(REFUSAL + "the correction changed nothing. " + said)
        run.summary["repairs"] = len(feedback)
        draft = corrected


def current(run):
    """The run's edition, while it is still the book its work is pitched from and says the same."""

    for edition in books():
        if edition.id == run.edition_id:
            from almonium_studio.sources import source_check

            if key(edition.work) == run.input_hash and not source_check.unsound(edition):
                return edition
            return None
    return None


def told(edition, pitch):
    """What Almonium is sent for a work."""

    return {
        "workSlug": edition.work.slug,
        "language": pitch["language"],
        "hook": pitch["hook"],
        "whyRead": pitch["whyRead"],
    }


def tell(edition, pitch):
    """Send a work's pitch to Almonium and its mirrors; raise on failure to deliver it."""

    from almonium_studio.publishing.publication import (
        PublicationError,
        _signed_post,
        announce_to_mirrors,
    )

    failure = "Almonium did not take the pitch"
    payload = told(edition, pitch)
    try:
        _signed_post(PATH, payload, failure=failure, method="PUT")
    except PublicationError as error:
        if retry.cause(error):
            raise
        raise ValueError(str(error)) from error
    announce_to_mirrors(PATH, payload, failure=failure, method="PUT")


def send_all(*, main):
    """Send every approved pitch again: to the mirrors, with ``main`` to Almonium too.

    For an Almonium that was emptied and filled again; (works sent, works that failed).
    """

    from almonium_studio.publishing.publication import (
        PublicationError,
        _signed_post,
        announce_to_mirrors,
    )

    failure = "Almonium did not take the pitch"
    sent, failed = 0, []
    for row in approved().values():
        payload = told(row.edition, row.payload)
        try:
            if main:
                _signed_post(PATH, payload, failure=failure, method="PUT")
                failures = announce_to_mirrors(PATH, payload, failure=failure, method="PUT")
            else:
                failures = announce_to_mirrors(PATH, payload, failure=failure, method="PUT")
        except PublicationError as error:
            failures = {"main": str(error)}
        if failures:
            failed.append(row.edition.work.slug)
        else:
            sent += 1
    return sent, failed


@transaction.atomic
def release(run, edition, payload):
    Edition.objects.select_for_update(no_key=True).get(pk=run.edition_id)
    if not current(run):
        finish(run, STATUS.CANCELLED, "The book changed while its pitch was written")
        return
    rows = EditionArtifact.objects.filter(kind=KIND)
    rows.filter(edition__work_id=edition.work_id, is_current=True).update(is_current=False)
    rows.update_or_create(
        edition_id=run.edition_id,
        kind=KIND,
        processor_version=VERSION,
        input_hash=run.input_hash,
        defaults={
            "pipeline_run": run,
            "payload": payload,
            "is_current": True,
        },
    )
    run.summary = {**run.summary, "review": "approved"}
    run.summary.pop("pending_publication", None)
    run.progress = 100
    finish(run, STATUS.SUCCEEDED)


def finish(run, status, message=""):
    run.status = status
    run.error = message
    run.finished_at = timezone.now()
    run.save()
    logger.info(
        "Book pitch %s for %s (repairs=%s)%s",
        status,
        run.edition.work.slug,
        run.summary.get("repairs", 0),
        f": {message[:300]}" if message else "",
    )


def generate(run_id):
    if not settings.BOOK_PITCHES_AUTO:
        return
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
        # A pitch takes a minute or two: the next start now, not at the quarter hour. One that
        # was held (a plan has no room) starts nothing; the quarter-hour pass tries again.
        if run.status in (STATUS.SUCCEEDED, STATUS.FAILED):
            try:
                dispatch_all_due()
            except Exception:
                logger.exception("Could not queue the next book pitch")


def _generate(run):
    try:
        with heartbeat(run.id):
            edition = current(run)
            if not edition:
                finish(run, STATUS.CANCELLED, "The book changed before its pitch was written")
                return
            payload = run.summary.get("pending_publication")
            if payload is None:
                draft = write(run, facts(edition.work))
                payload = {"language": LANGUAGE, "hook": draft.hook, "whyRead": draft.why}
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
