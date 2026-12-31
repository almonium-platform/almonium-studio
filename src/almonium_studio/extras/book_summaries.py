"""Produce one approved study guide per published original, off the reader path.

A guide is made from the book's words and from nothing else: its key is the text of each
chapter, in order. A new copy of the same text, a chapter read again, another model or a
block that only changed its alignment leaves the guide as it is.
When the words do change, the approved guide stays up until its successor is approved, as
long as the edition still has the chapters it had; a book cut into other chapters hides the
guide, because its links would open the wrong ones.
The paid identity contains only editorial evidence, schema, prompt and Claude seat.
Moving a reader link can therefore require remapping without buying any new writing.

A published machine translation of the book gets the same guide in its language: the
approved guide of the original translated, checked by an independent reading and repaired
like the original's. Its key is the guide it renders, so it is made again only when that
guide's wording changes, and only the parts that changed are paid again. It is shown while
the original's guide is shown and its own edition keeps its chapters.
"""

import json
import logging
from collections import defaultdict

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.db.models.functions import MD5
from django.utils import timezone

from almonium_studio.ai import book_summary as copy
from almonium_studio.ai import gateway
from almonium_studio.ai.cli_calls import AllowanceUsedUp
from almonium_studio.catalog.models import (
    Chapter,
    ContentBlock,
    Edition,
    EditionArtifact,
    PipelineRun,
    Work,
)
from almonium_studio.difficulty.chapter_analysis import (
    _chapters_with_text,
    chapter_blocks,
    chapter_hash,
)
from almonium_studio.difficulty.chapter_projections import SUMMARY_VERSION
from almonium_studio.extras import recovery
from almonium_studio.jobs import handover, outbox, retry
from almonium_studio.jobs.heartbeat import heartbeat
from almonium_studio.levels.adaptation import digest
from almonium_studio.spending import outside_calls
from almonium_studio.spending.plan_meters import plan_meters

logger = logging.getLogger(__name__)

VERSION = "book-summary-v1"
TRANSLATION = "book-summary-translation-v1"
MAX_REPAIRS = 4
REFUSAL = "Summary refused: "
STAGE = PipelineRun.Stage.BOOK_SUMMARY
KIND = EditionArtifact.Kind.BOOK_SUMMARY
STATUS = PipelineRun.Status
BATCH = 32
# A running job touches its run every minute (`heartbeat`), so one silent this long is dead:
# its worker went with a release. Two hours of waiting stopped every summary on 25 December.
LEASE = recovery.LEASE
# How many summaries are written side by side. The servers do not limit this job (it is a
# conversation with Claude, and the workers open places while jobs wait); the plan does: three
# at once filled 8% of one account's five-hour window in 45 minutes (25 December 2026). So the
# number is set above what two accounts carry, and the plan says when it is enough: an
# account whose window or week is full is not used, and a job it refuses is held for the
# quarter-hour pass. Until that day it was one, started on the quarter hour, and 149 of 194
# originals waited.
AT_ONCE = 12
# The name the dashboard's queues know the summaries by (jobs/queues.py).
BACKLOG = "Book summaries"
# Kept beside the page: the edition's chapters on the day the guide was approved.
CHAPTERS = "editionChapters"
ROUNDS = "rounds"


def originals():
    return (
        Edition.objects.filter(
            work__visibility=Work.Visibility.PUBLIC,
            work__owner_id__isnull=True,
            status=Edition.Status.PUBLISHED,
            edition_type=Edition.EditionType.ORIGINAL,
            withdrawal_requested_at__isnull=True,
        )
        .select_related("work")
        .defer("reader_supplements")
    )


def sound(editions):
    """Those of ``editions`` whose file is the book (``source_check.unsound`` says nothing).

    A new summary or pitch is written only for these. One whose file is not the book is on
    the shelf from before texts waited for their check, and what is written of it would be
    thrown away with the file. What it has already stays up.
    """

    from almonium_studio.catalog.models import QAWarning
    from almonium_studio.sources.source_check import unsound_codes

    return editions.exclude(
        pk__in=QAWarning.objects.filter(code__in=unsound_codes(), resolved_at=None).values(
            "edition_id"
        )
    )


def translations():
    """Our own translations of a public original, one text beside the other."""
    return (
        Edition.objects.filter(
            work__visibility=Work.Visibility.PUBLIC,
            work__owner_id__isnull=True,
            status=Edition.Status.PUBLISHED,
            edition_type=Edition.EditionType.MACHINE_TRANSLATION,
            parallel_role=Edition.ParallelRole.PARALLEL,
            source_edition__in=originals().values("pk"),
            withdrawal_requested_at__isnull=True,
        )
        .select_related("work")
        .defer("reader_supplements")
    )


def is_original(edition):
    return edition.edition_type == Edition.EditionType.ORIGINAL


def seat_name():
    return f"claude-code:{settings.CLAUDE_CODE_MODEL}:medium"


def summaries(*, current_only=True):
    rows = EditionArtifact.objects.filter(
        kind=EditionArtifact.Kind.CHAPTER_SUMMARY,
        processor_version=SUMMARY_VERSION,
        chapter__isnull=False,
    )
    return rows.filter(is_current=True) if current_only else rows


def chapter_lists(editions):
    """Every chapter an edition has, by its place in the book."""
    rows = defaultdict(list)
    for eid, seq in (
        Chapter.objects.filter(edition_id__in=[e.id for e in editions])
        .order_by("edition_id", "sequence")
        .values_list("edition_id", "sequence")
    ):
        rows[eid].append(seq)
    return rows


def stamps(editions):
    """The words a guide is made from, without loading them: each chapter's paragraphs in order.

    The database hashes each paragraph. Ids, titles, the source hash, the recaps and the
    model are left out on purpose: none of them changes what the book says.
    """
    items = {e.id: e for e in editions}
    rows = chapter_lists(items.values())
    words = defaultdict(list)
    for eid, seq, text in (
        ContentBlock.objects.filter(edition_id__in=items)
        .exclude(text__regex=r"^\s*$")
        .order_by("edition_id", "chapter__sequence", "sequence")
        .values_list("edition_id", "chapter__sequence", MD5("text"))
    ):
        words[eid].append((seq, text))
    return {
        eid: (digest([VERSION, e.language, words[eid]]), len(rows[eid]))
        for eid, e in items.items()
        if rows[eid]
    }


def page_of(row):
    return {k: v for k, v in row.payload.items() if k != CHAPTERS}


def approved_guides(editions):
    """The current approved guide of each edition that has one."""
    rows = EditionArtifact.objects.filter(
        kind=KIND, is_current=True, edition__in=editions, pipeline_run__status=STATUS.SUCCEEDED
    )
    return {row.edition_id: row for row in rows}


def keys(editions):
    """What each edition's guide is made from: an original's words, a translation's source guide.

    A translation has a key only while the original's guide is the one for its present words
    and its own edition has every chapter that guide links to. Until then it waits.
    """
    editions = list(editions)
    own = [e for e in editions if is_original(e)]
    rest = [e for e in editions if not is_original(e)]
    known = {e.id for e in own}
    sources = {e.source_edition_id for e in rest} - known
    texts = stamps([*own, *(originals().filter(pk__in=sources) if sources else [])])
    result = {e.id: texts[e.id] for e in own if e.id in texts}
    if rest:
        guides = approved_guides({e.source_edition_id for e in rest})
        lists = chapter_lists(rest)
        for e in rest:
            guide = guides.get(e.source_edition_id)
            if not guide or texts.get(guide.edition_id, (None,))[0] != guide.input_hash:
                continue
            if not {c["sequence"] for c in guide.payload["chapters"]} <= set(lists[e.id]):
                continue
            key = digest([TRANSLATION, e.language, e.title, page_of(guide)])
            result[e.id] = (key, len(lists[e.id]))
    return result


def published(slug=None, language=None):
    """Metadata for discovery, or one checked page. Never return model evidence.

    The index lists each original's guide with the translations of it that can be shown.
    One page is the original's, or with a language the translation in it.
    """
    rows = EditionArtifact.objects.filter(
        Q(edition__in=originals()) | Q(edition__in=translations()),
        kind=KIND,
        is_current=True,
        pipeline_run__status=STATUS.SUCCEEDED,
    )
    rows = rows.filter(edition__work__slug=slug) if slug else rows.defer("payload")
    rows = list(rows.select_related("edition__work").defer("edition__reader_supplements"))
    chapters = chapter_lists(r.edition for r in rows)
    approved = dict(
        EditionArtifact.objects.filter(pk__in=[r.pk for r in rows]).values_list(
            "pk", f"payload__{CHAPTERS}"
        )
    )
    # The links are right for the chapters the guide was approved with, and for no others.
    rows = [r for r in rows if chapters[r.edition_id] and approved[r.pk] == chapters[r.edition_id]]

    def item(row):
        e = row.edition
        return {
            "workSlug": e.work.slug,
            "editionSlug": e.slug,
            "sourceHash": e.source_sha256,
            # the pieces the recaps link to, not the author's chapters
            "chapterCount": len(chapters[row.edition_id]),
            "language": e.language,
        }

    shown = {r.edition_id for r in rows if is_original(r.edition)}
    renderings = defaultdict(dict)
    for row in sorted(rows, key=lambda r: r.edition.slug):
        e = row.edition
        if not is_original(e) and e.source_edition_id in shown:
            renderings[e.source_edition_id].setdefault(e.language, row)
    result = []
    for row in rows:
        if not is_original(row.edition):
            continue
        if language:
            row = renderings[row.edition_id].get(language)
            if row:
                result.append({**item(row), **page_of(row)})
            continue
        entry = item(row)
        if slug:
            entry.update(page_of(row))
        else:
            entry["translations"] = [item(r) for r in renderings[row.edition_id].values()]
        result.append(entry)
    return result


def read_missing(run, language, missing):
    """Only read passages lacking a matching recap. Keep long inputs off the CLI command line."""
    limit = 72000
    batch = []
    size = 0

    def read():
        passages = [{"position": i, "text": text} for i, (_, text) in enumerate(batch)]
        result = ask(run, copy.READ, {"language": language, "passages": passages}, copy.Readings)
        if [r.position for r in result.readings] != list(range(len(batch))):
            raise ValueError("Incomplete passage readings")
        for (destination, _), row in zip(batch, result.readings, strict=True):
            destination.append(row.recap)

    for destination, source in missing:
        while source:
            cut = len(source)
            if cut > limit:
                cut = max(
                    source.rfind("\n", limit // 2, limit), source.rfind(" ", limit // 2, limit)
                )
                if cut < 0:
                    cut = limit
            if batch and (size + cut > limit or len(batch) >= BATCH):
                read()
                batch = []
                size = 0
            batch.append((destination, source[:cut]))
            size += cut
            source = source[cut:]
    if batch:
        read()


def evidence(edition, run):
    by_chapter = {
        (a.chapter_id, a.payload.get("chapter_hash")): a.payload
        for a in summaries(current_only=False)
        .filter(edition=edition, payload__complete=True)
        .order_by("is_current", "created_at")
    }
    chapters, sequences, missing = [], [], []
    for chapter in _chapters_with_text(edition):
        blocks = chapter_blocks(chapter)
        if not blocks:
            continue
        data = by_chapter.get((chapter.id, chapter_hash(edition, chapter, blocks)), {})
        recaps = [s.get("recap", "").strip() for s in data.get("sections", [])]
        text = "\n".join(b["text"] for b in blocks)
        if not recaps or not all(recaps):
            recaps = []
            missing.append((recaps, text))
        chapters.append(
            {
                "position": len(chapters),
                "role": chapter.analysis_role,
                "recaps": recaps,
                "excerpt": text if len(text) <= 500 else text[:250] + " … " + text[-250:],
            }
        )
        sequences.append(chapter.sequence)
    if not chapters:
        raise ValueError("No reading text")
    read_missing(run, edition.language, missing)
    run.summary = {**run.summary, "readFromSource": len(missing)}
    return {
        "title": edition.title,
        "author": edition.work.author,
        "language": edition.language,
        "chapters": chapters,
    }, sequences


def available_accounts(repair_account=None):
    """The Claude accounts a summary may be written on: open, read lately, and not used up.

    No share of the week is kept back (the owner, 25 December 2026): an account he wants
    left alone he pauses.
    """
    return {
        m.account
        for m in plan_meters()
        if m.provider == "claude-code"
        and not m.paused
        and not m.archived
        and not m.is_key
        and not m.stale
        and (m.session_percent or 0) < 100
        and (not repair_account or m.account == repair_account)
        and m.week_percent < 100
        and not m.refused_since
    }


def needs_repair(run):
    """An editorial refusal can resume from its cached verdict until repairs are spent."""
    return (
        run.status == STATUS.FAILED
        and run.error.startswith(REFUSAL)
        and run.error != REFUSAL
        and run.summary.get("repairs", 0) < rounds(run)
    )


def rounds(run):
    """How many repairs a draft may have: ``MAX_REPAIRS``, and as many more each time granted."""
    return run.summary.get(ROUNDS, MAX_REPAIRS)


def dispatch_all_due():
    """Start summaries until ``AT_ONCE`` are being written; the books started."""
    return _start(AT_ONCE)


def dispatch_due(*, edition_slug=None, repair_account=None, more_rounds=False):
    """The next job on the authoritative planner, including crash recovery.

    Nothing starts while ``AT_ONCE`` are under way. A named repair is one job on its own,
    an original or a translation; with ``more_rounds`` a draft whose repairs are spent
    gets ``MAX_REPAIRS`` more, on top of every answer already paid for.
    """
    started = _start(
        1, edition_slug=edition_slug, repair_account=repair_account, more_rounds=more_rounds
    )
    return started[0] if started else None


def _start(most, *, edition_slug=None, repair_account=None, more_rounds=False):
    """Start up to ``most`` jobs in one reading of the books, and say what is left waiting."""
    from almonium_studio.extras.tasks import generate_book_summary

    if (
        not settings.BOOK_SUMMARIES_AUTO
        or "claude-code" not in gateway.plans_here()
        or bool(edition_slug) != bool(repair_account)
        or not (
            available_accounts(repair_account)
            or (not repair_account and gateway.on_keys("book_summary", "claude-code"))
        )
    ):
        return []
    now = timezone.now()
    runs = PipelineRun.objects.filter(stage=STAGE)
    active = runs.filter(status__in=[STATUS.RUNNING, STATUS.QUEUED])
    under_way = active.filter(updated_at__gt=now - LEASE).count()
    free = min(most, (1 if edition_slug else AT_ONCE) - under_way)
    if free <= 0:
        return []
    if edition_slug:
        refused = runs.filter(
            Q(error__startswith=REFUSAL) | Q(summary__feedback__0__isnull=False)
        ).values("edition_id")
        editions = [
            e
            for kind in (originals(), translations())
            for e in kind.filter(slug=edition_slug, pk__in=refused)
        ]
    else:
        from almonium_studio.productions.book_queues import deferred_extras

        held = deferred_extras()
        # A book's guide is finished in its languages before the next book is begun.
        editions = [
            *translations().exclude(source_edition_id__in=held).order_by("-published_at", "slug"),
            *sound(originals().exclude(pk__in=held)).order_by("-published_at", "slug"),
        ]
    stamped = keys(editions)
    # a book being read for what is not its author's has its words changed by that reading
    being_checked = set(
        PipelineRun.objects.filter(
            stage=PipelineRun.Stage.SOURCE_CHECK,
            status__in=[STATUS.QUEUED, STATUS.RUNNING],
            edition__in=[e.id for e in editions if e.id in stamped],
        ).values_list("edition_id", flat=True)
    )
    previous = {
        (r.edition_id, r.input_hash): r
        for r in runs.filter(input_hash__in=[k for k, _ in stamped.values()])
    }
    released = set(
        EditionArtifact.objects.filter(kind=KIND, is_current=True).values_list(
            "edition_id", "input_hash"
        )
    )
    if edition_slug and more_rounds:
        for run in previous.values():
            spent = run.summary.get("repairs", 0)
            if run.status == STATUS.FAILED and run.error.startswith(REFUSAL) and spent:
                run.summary[ROUNDS] = max(rounds(run), spent + MAX_REPAIRS)
                run.save(update_fields=["summary"])
    # Finish drafts already reviewed before starting another book.
    pending = {run.edition_id for run in previous.values() if needs_repair(run)}
    editions.sort(key=lambda e: e.id not in pending)
    started, waiting = [], 0
    for e in editions:
        if e.id not in stamped or e.id in being_checked:
            continue
        key, _ = stamped[e.id]
        version = VERSION if is_original(e) else TRANSLATION
        prior = previous.get((e.id, key))
        if prior and (
            (recovery.refused(prior) and not needs_repair(prior))
            or (prior.status == STATUS.SUCCEEDED and (e.id, key) in released)
        ):
            continue
        if len(started) == free:
            # no place for it in this pass: it waits, and is counted
            written_now = (
                prior
                and prior.status in (STATUS.RUNNING, STATUS.QUEUED)
                and prior.updated_at > now - LEASE
            )
            waiting += not written_now
            continue
        with transaction.atomic():
            run, created = runs.select_for_update(no_key=True).get_or_create(
                idempotency_key=f"{e.id}:{version}:{key}",
                defaults={
                    "edition": e,
                    "input_hash": key,
                    "processor_version": version,
                    "stage": STAGE,
                },
            )
            if (
                not created
                and not needs_repair(run)
                and not (repair_account and run.status == STATUS.CANCELLED)
                and (
                    recovery.refused(run) or run.updated_at > now - LEASE or recovery.scheduled(run)
                )
            ):
                continue
            run.status = STATUS.QUEUED
            if repair_account:
                run.summary["repairAccount"] = repair_account
            else:
                run.summary.pop("repairAccount", None)
            run.save(update_fields=["status", "summary", "updated_at"])
            outbox.enqueue(generate_book_summary, str(run.id))
            started.append(e.slug)
    if not edition_slug:
        from almonium_studio.jobs.queues import record_backlog

        record_backlog(
            BACKLOG, waiting=waiting, under_way=under_way + len(started), at_once=AT_ONCE
        )
    return started


class Held(Exception):
    pass


class Transient(Exception):
    pass


def ask(run, instructions, data, shape):
    seat = gateway.route(seat_name())
    if reason := gateway.unavailable(seat):
        raise Held(reason)
    account = run.summary.get("repairAccount")
    if not account and gateway.on_keys("book_summary", seat.provider):
        # the switch sends summaries to an API key (ai/switch.py): no plan account is asked
        adapter = gateway.provider(seat, job="book_summary")
    else:
        adapter = gateway.provider(
            seat, job="book_summary", claude_plans=available_accounts(account)
        )
    request = {
        "seat": seat_name(),
        "purpose": "book_summary",
        "caller": run.processor_version,
        "instructions": instructions,
        "schema": shape.model_json_schema(),
        "input": json.dumps(data, ensure_ascii=False, sort_keys=True),
    }
    # The explicit account can only buy patches and verdicts on patched copy.
    # Reconstructing the draft and first review must be free even across a source change.
    revision = shape is copy.Repair or (shape is copy.Verdict and run.summary.get("repairs"))
    result = outside_calls.ask(
        request, provider=adapter, pipeline_run=run, cached_only=bool(account and not revision)
    )
    if result["status"] == "held":
        raise Held(result["reason"])
    if result["status"] != "completed":
        raise Transient(result["error"])
    return shape.model_validate_json(result["text"])


def write(run, data, sequences):
    """Long editions split only the chapter writing. Each part is independently cached."""
    chapters = data["chapters"]
    if len(chapters) <= BATCH:
        guide = ask(run, "\n".join((copy.VOICE, copy.OVERVIEW, copy.CHAPTERS)), data, copy.Guide)
    else:
        parts = []
        for i in range(0, len(chapters), BATCH):
            batch = {**data, "chapters": chapters[i : i + BATCH]}
            parts.extend(ask(run, copy.VOICE + "\n" + copy.CHAPTERS, batch, copy.Chapters).chapters)
        overview = ask(run, copy.VOICE + "\n" + copy.OVERVIEW, data, copy.Overview)
        guide = copy.Guide(**overview.model_dump(), chapters=parts)
    return review(run, data, sequences, guide)


def render(run, edition, source):
    """The approved guide in the translation's language, in parts that are each kept."""
    rows = [
        {"position": i, "heading": c["heading"], "recap": c["recap"]}
        for i, c in enumerate(source["chapters"])
    ]
    overview = {k: v for k, v in source.items() if k != "chapters"}
    book = {
        "language": edition.language,
        "from": edition.source_edition.language,
        "title": edition.title,
    }
    parts = []
    for i in range(0, len(rows), BATCH):
        batch = {**book, "chapters": rows[i : i + BATCH]}
        said = ask(run, copy.TRANSLATE + "\n" + copy.TRANSLATE_CHAPTERS, batch, copy.Chapters)
        if [c.position for c in said.chapters] != [r["position"] for r in batch["chapters"]]:
            raise ValueError("Missing, duplicated or reordered chapters")
        if any(c.omit for c in said.chapters):
            raise ValueError("A translated chapter was left out")
        parts.extend(said.chapters)
    said = ask(
        run,
        copy.TRANSLATE + "\n" + copy.TRANSLATE_OVERVIEW,
        {**book, "guide": overview},
        copy.Overview,
    )
    if any(len(getattr(said, k)) != len(overview[k]) for k in ("characters", "themes")):
        raise ValueError("Translated lists differ from the guide's")
    return review(
        run,
        {**book, "source": {**overview, "chapters": rows}},
        [c["sequence"] for c in source["chapters"]],
        copy.Guide(**said.model_dump(), chapters=parts),
        check=copy.TRANSLATION_REVIEW,
        mend=copy.TRANSLATION_REPAIR,
    )


def review(run, data, sequences, guide, check=copy.REVIEW, mend=copy.REPAIR):
    """Replay cached verdicts and patches in order, including after a hold mid-repair."""
    feedback = []
    allowed = rounds(run)
    run.summary.update(repairs=0, feedback=feedback)
    while True:
        page = copy.reader_copy(guide, sequences)
        verdict = ask(run, check, {"evidence": data, "candidate": guide.model_dump()}, copy.Verdict)
        if verdict.approved:
            return page
        feedback.append(verdict.feedback)
        if len(feedback) > allowed or not verdict.feedback:
            raise ValueError(REFUSAL + verdict.feedback)
        if not current(run):
            raise EditionChanged
        patch = ask(
            run,
            mend,
            {"evidence": data, "candidate": copy.repair_input(guide), "feedback": verdict.feedback},
            copy.Repair,
        )
        run.summary["repairs"] = len(feedback)
        guide = copy.corrected(guide, patch)
        if not current(run):
            raise EditionChanged


class EditionChanged(Exception):
    pass


def current(run):
    e = (
        originals().filter(pk=run.edition_id).first()
        or translations().filter(pk=run.edition_id).select_related("source_edition").first()
    )
    if e and keys([e]).get(e.id, (None,))[0] == run.input_hash:
        return e
    return None


@transaction.atomic
def release(run, page):
    Edition.objects.select_for_update(no_key=True).get(pk=run.edition_id)
    if not current(run):
        finish(run, STATUS.CANCELLED, "Edition changed during generation")
        return
    rows = EditionArtifact.objects.filter(edition_id=run.edition_id, kind=KIND)
    rows.filter(is_current=True).update(is_current=False)
    rows.update_or_create(
        edition_id=run.edition_id,
        kind=KIND,
        processor_version=run.processor_version,
        input_hash=run.input_hash,
        defaults={
            "pipeline_run": run,
            "payload": {**page, CHAPTERS: chapter_lists([run.edition])[run.edition_id]},
            "is_current": True,
        },
    )
    run.summary = {
        **run.summary,
        "chapters": len(page["chapters"]),
        "seat": seat_name(),
        "review": "approved",
    }
    run.progress = 100
    finish(run, STATUS.SUCCEEDED)


def finish(run, status, message=""):
    run.status = status
    run.error = message
    run.finished_at = timezone.now()
    run.save()
    logger.info(
        "Book summary %s for %s (repairs=%s, review refusals=%s)",
        status,
        run.edition.slug,
        run.summary.get("repairs", 0),
        len(run.summary.get("feedback", [])),
    )


def generate(run_id):
    if not settings.BOOK_SUMMARIES_AUTO:
        return
    if not PipelineRun.objects.filter(pk=run_id, stage=STAGE, status=STATUS.QUEUED).update(
        status=STATUS.RUNNING,
        started_at=timezone.now(),
        updated_at=timezone.now(),
        finished_at=None,
    ):
        return
    run = PipelineRun.objects.get(pk=run_id)
    run.summary.pop("held", None)
    try:
        _generate(run)
    finally:
        # A summary takes minutes: the next ones start now, not at the quarter hour. One that
        # was held (the plan has no room) starts nothing; the quarter-hour pass tries again.
        if run.status in (STATUS.SUCCEEDED, STATUS.FAILED):
            try:
                dispatch_all_due()
            except Exception:
                logger.exception("Could not queue the next book summary")


def _generate(run):
    try:
        with heartbeat(run.id):
            edition = current(run)
            if not edition:
                finish(run, STATUS.CANCELLED, "Edition changed before generation")
                return
            if is_original(edition):
                page = write(run, *evidence(edition, run))
            else:
                source = approved_guides([edition.source_edition_id])[edition.source_edition_id]
                page = render(run, edition, page_of(source))
            handover.leave_if_asked()
            release(run, page)
    except EditionChanged:
        finish(run, STATUS.CANCELLED, "Edition changed during repair")
    except Held as exc:
        run.started_at = None
        run.summary = {**run.summary, "held": True}
        finish(run, STATUS.CANCELLED, str(exc))
    except Transient as exc:
        attempts = run.summary.get("failures", 0) + 1
        run.summary["failures"] = attempts
        finish(run, STATUS.FAILED if attempts >= 3 else STATUS.CANCELLED, str(exc))
    except ValueError as exc:
        finish(run, STATUS.FAILED, str(exc))
    except Exception as exc:
        if retry.cause(exc) or isinstance(exc, AllowanceUsedUp):
            raise
        finish(run, STATUS.FAILED, type(exc).__name__)
        raise
