"""Produce one approved study guide per published original, off the reader path.

A guide is made from the book's words and from nothing else: its key is the text of each
chapter, in order. A new copy of the same text, a chapter read again, another model or a
block that only changed its alignment leaves the guide as it is.
When the words do change, the approved guide stays up until its successor is approved, as
long as the edition still has the chapters it had; a book cut into other chapters hides the
guide, because its links would open the wrong ones.
The paid identity contains only editorial evidence, schema, prompt and Claude seat.
Moving a reader link can therefore require remapping without buying any new writing.
"""

import json
import logging
from collections import defaultdict
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.db.models.functions import MD5
from django.utils import timezone

from almonium_studio.ai import book_summary as copy
from almonium_studio.ai import gateway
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
from almonium_studio.jobs.heartbeat import heartbeat
from almonium_studio.levels.adaptation import digest
from almonium_studio.spending import outside_calls
from almonium_studio.spending.plan_meters import plan_meters

logger = logging.getLogger(__name__)

VERSION = "book-summary-v1"
MAX_REPAIRS = 2
REFUSAL = "Summary refused: "
STAGE = PipelineRun.Stage.BOOK_SUMMARY
KIND = EditionArtifact.Kind.BOOK_SUMMARY
STATUS = PipelineRun.Status
BATCH = 32
LEASE = timedelta(hours=2)
# Kept beside the page: the edition's chapters on the day the guide was approved.
CHAPTERS = "editionChapters"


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


def published(slug=None):
    """Metadata for discovery, or one checked page. Never return model evidence."""
    rows = EditionArtifact.objects.filter(
        kind=KIND, is_current=True, edition__in=originals(), pipeline_run__status=STATUS.SUCCEEDED
    )
    rows = rows.filter(edition__work__slug=slug) if slug else rows.defer("payload")
    rows = list(rows.select_related("edition__work").defer("edition__reader_supplements"))
    chapters = chapter_lists(r.edition for r in rows)
    approved = dict(
        EditionArtifact.objects.filter(pk__in=[r.pk for r in rows]).values_list(
            "pk", f"payload__{CHAPTERS}"
        )
    )
    result = []
    for row in rows:
        # The links are right for the chapters the guide was approved with, and for no others.
        if not chapters[row.edition_id] or approved[row.pk] != chapters[row.edition_id]:
            continue
        e = row.edition
        item = {
            "workSlug": e.work.slug,
            "editionSlug": e.slug,
            "sourceHash": e.source_sha256,
            "chapterCount": len(chapters[row.edition_id]),
            "language": e.language,
        }
        if slug:
            item.update({k: v for k, v in row.payload.items() if k != CHAPTERS})
        result.append(item)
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
    # An operator can spend the reserve on repairs of one already reviewed draft.
    reserve = 0 if repair_account else settings.FACTORY_RESERVE_PERCENT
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
        and 100 - m.week_percent > reserve
    }


def needs_repair(run):
    """An editorial refusal can resume from its cached verdict until repairs are spent."""
    return (
        run.status == STATUS.FAILED
        and run.error.startswith(REFUSAL)
        and run.error != REFUSAL
        and run.summary.get("repairs", 0) < MAX_REPAIRS
    )


def dispatch_due(*, edition_slug=None, repair_account=None):
    """One outstanding job on the authoritative planner, including crash recovery."""
    from almonium_studio.extras.tasks import generate_book_summary

    if (
        not settings.BOOK_SUMMARIES_AUTO
        or "claude-code" not in gateway.plans_here()
        or bool(edition_slug) != bool(repair_account)
        or not available_accounts(repair_account)
    ):
        return None
    now = timezone.now()
    runs = PipelineRun.objects.filter(stage=STAGE)
    active = runs.filter(status__in=[STATUS.RUNNING, STATUS.QUEUED])
    if active.filter(updated_at__gt=now - LEASE).exists():
        return None
    eligible = originals()
    if edition_slug:
        refused = runs.filter(
            Q(error__startswith=REFUSAL) | Q(summary__feedback__0__isnull=False)
        ).values("edition_id")
        eligible = eligible.filter(slug=edition_slug, pk__in=refused)
    editions = list(eligible.order_by("-published_at", "slug"))
    keys = stamps(editions)
    previous = {
        (r.edition_id, r.input_hash): r
        for r in runs.filter(input_hash__in=[k for k, _ in keys.values()])
    }
    released = set(
        EditionArtifact.objects.filter(kind=KIND, is_current=True).values_list(
            "edition_id", "input_hash"
        )
    )
    # Finish drafts already reviewed before starting another book.
    pending = {run.edition_id for run in previous.values() if needs_repair(run)}
    editions.sort(key=lambda e: e.id not in pending)
    for e in editions:
        if e.id not in keys:
            continue
        key, _ = keys[e.id]
        prior = previous.get((e.id, key))
        if prior and (
            (prior.status == STATUS.FAILED and not needs_repair(prior))
            or (prior.status == STATUS.SUCCEEDED and (e.id, key) in released)
        ):
            continue
        with transaction.atomic():
            run, created = runs.select_for_update().get_or_create(
                idempotency_key=f"{e.id}:{VERSION}:{key}",
                defaults={
                    "edition": e,
                    "input_hash": key,
                    "processor_version": VERSION,
                    "stage": STAGE,
                },
            )
            if (
                not created
                and not needs_repair(run)
                and not (repair_account and run.status == STATUS.CANCELLED)
                and (run.status == STATUS.FAILED or run.updated_at > now - LEASE)
            ):
                continue
            run.status = STATUS.QUEUED
            if repair_account:
                run.summary["repairAccount"] = repair_account
            else:
                run.summary.pop("repairAccount", None)
            run.save(update_fields=["status", "summary", "updated_at"])
            transaction.on_commit(lambda key=str(run.id): generate_book_summary.delay(key))
            return e.slug
    return None


class Held(Exception):
    pass


class Transient(Exception):
    pass


def ask(run, instructions, data, shape):
    seat = gateway.route(seat_name())
    if reason := gateway.unavailable(seat):
        raise Held(reason)
    account = run.summary.get("repairAccount")
    adapter = gateway.provider(seat, claude_plans=available_accounts(account))
    request = {
        "seat": seat_name(),
        "purpose": "book_summary",
        "caller": VERSION,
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


def review(run, data, sequences, guide):
    """Replay cached verdicts and patches in order, including after a hold mid-repair."""
    feedback = []
    run.summary.update(repairs=0, feedback=feedback)
    while True:
        page = copy.reader_copy(guide, sequences)
        verdict = ask(
            run, copy.REVIEW, {"evidence": data, "candidate": guide.model_dump()}, copy.Verdict
        )
        if verdict.approved:
            return page
        feedback.append(verdict.feedback)
        if len(feedback) > MAX_REPAIRS or not verdict.feedback:
            raise ValueError(REFUSAL + verdict.feedback)
        if not current(run):
            raise EditionChanged
        patch = ask(
            run,
            copy.REPAIR,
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
    e = originals().filter(pk=run.edition_id).first()
    if e and stamps([e]).get(e.id, (None,))[0] == run.input_hash:
        return e
    return None


@transaction.atomic
def release(run, page):
    Edition.objects.select_for_update().get(pk=run.edition_id)
    if not current(run):
        finish(run, STATUS.CANCELLED, "Edition changed during generation")
        return
    rows = EditionArtifact.objects.filter(edition_id=run.edition_id, kind=KIND)
    rows.filter(is_current=True).update(is_current=False)
    rows.update_or_create(
        edition_id=run.edition_id,
        kind=KIND,
        processor_version=VERSION,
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
        with heartbeat(run.id):
            edition = current(run)
            if not edition:
                finish(run, STATUS.CANCELLED, "Edition changed before generation")
                return
            page = write(run, *evidence(edition, run))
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
        finish(run, STATUS.FAILED, type(exc).__name__)
        raise
