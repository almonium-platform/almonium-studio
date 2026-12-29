"""Complete B1/B2 editions: checkpointed generation, atomic materialization, no publication."""

import logging
import time
from dataclasses import dataclass, field

from django.db import transaction
from django.utils import timezone

from almonium_studio.ai import gateway
from almonium_studio.ai.adaptation import ChapterAdaptation, pilot_prompt
from almonium_studio.ai.cli_calls import AllowanceUsedUp
from almonium_studio.ai.models import by_line
from almonium_studio.ai.second_writer import SPLIT_DEPTH, UNWRITTEN
from almonium_studio.catalog import book_lock
from almonium_studio.catalog.models import (
    Chapter,
    ContentBlock,
    Edition,
    PipelineRun,
    QAWarning,
    Work,
)
from almonium_studio.jobs import retry
from almonium_studio.jobs.causes import StillRunning
from almonium_studio.jobs.handover import leave_if_asked
from almonium_studio.jobs.side_by_side import side_by_side
from almonium_studio.levels import adaptation
from almonium_studio.levels.adaptation import (
    MAX_BLOCKS,
    MAX_CHARS,
    TARGET_LEVEL,
    digest,
    generator_seat,
    queue_pilot,
    run_pilot,
    source_snapshot,
    writers,
)
from almonium_studio.productions.only_started import only_started
from almonium_studio.translations.ai_translation import _unique_slug

logger = logging.getLogger(__name__)

VERSION = "b2-book-v1"
MODERNISATION_BOOK_VERSION = "modernisation-book-v1"
BOOK_VERSIONS = (VERSION, "b1-book-v1", MODERNISATION_BOOK_VERSION)
REVIEW_CODE = "adaptation_fidelity_review"
# How often a book being written looks whether its source is still the one it was planned from.
CHECK_SOURCE_SECONDS = 60


# Why no level is written from an edition that is not lined up with its work's original: a
# level keeps each paragraph's place in that line-up, and such an edition has none to keep.
STANDS_ALONE = (
    "This edition is not lined up paragraph by paragraph with the work's original; "
    "a level is written only from one that is."
)


def generation_spec(target_level, language):
    prompt_version, system_prompt = pilot_prompt(target_level, language)
    seat = generator_seat()
    return {
        "processor": (
            MODERNISATION_BOOK_VERSION
            if target_level in {"C1", "C2"}
            else "b1-book-v1"
            if target_level == "B1"
            else VERSION
        ),
        "model": seat.model,
        # named only when it is not the API: a past spec must still read as it was saved
        **({"provider": seat.provider, "effort": seat.effort} if seat.on_plan else {}),
        "prompt_version": prompt_version,
        "prompt_hash": digest(system_prompt),
        "schema_hash": digest(ChapterAdaptation.model_json_schema()),
    }


def book_plan(source, *, chapter_ids=None):
    """What is written from ``source``: every chapter, or only those named (a sample)."""

    if source.work.visibility != Work.Visibility.PUBLIC or source.withdrawal_requested_at:
        raise ValueError("Choose an available public source edition.")
    if not source.supports_parallel_reading:
        raise ValueError(STANDS_ALONE)
    chapters, windows, signature = [], [], []
    count = 0
    chosen = source.chapters.order_by("sequence").prefetch_related("blocks")
    if chapter_ids is not None:
        chosen = chosen.filter(pk__in=chapter_ids)
    for chapter in chosen:
        blocks = sorted(chapter.blocks.all(), key=lambda b: b.sequence)
        chapters.append(
            {
                "id": str(chapter.id),
                "sequence": chapter.sequence,
                "title": chapter.title,
                "role": chapter.analysis_role,
            }
        )
        signature.append(
            [
                chapters[-1],
                [
                    [b.block_id, b.sequence, b.block_type, b.text, str(b.align_group), b.attributes]
                    for b in blocks
                ],
            ]
        )
        chunk, chars = [], 0
        for block in blocks:
            if not block.align_group:
                raise ValueError("Every source block must have a canonical alignment group.")
            if len(block.text) > MAX_CHARS:
                raise ValueError(f"Block {block.block_id} exceeds the generation window limit.")
            if chunk and (chars + len(block.text) > MAX_CHARS or len(chunk) >= MAX_BLOCKS):
                windows.append({"chapter_id": str(chapter.id), "block_ids": chunk})
                chunk, chars = [], 0
            chunk.append(block.block_id)
            chars += len(block.text)
            count += 1
        if chunk:
            windows.append({"chapter_id": str(chapter.id), "block_ids": chunk})
    if not count:
        raise ValueError("The source has no normalized blocks.")
    # No timestamps: sentence enrichment does not invalidate the generation source.
    source_hash = digest(
        [
            source.source_sha256,
            source.language,
            source.title,
            source.author,
            source.work.title,
            signature,
        ]
    )
    return {"chapters": chapters, "windows": windows, "blocks": count, "source_hash": source_hash}


def _plan_as_begun(source, plan):
    """The plan of the same chapters as the source stands now: all of them, or the sample's."""

    return book_plan(source, chapter_ids=plan.get("only"))


def _stranded(source, target_level: str, modernisation: bool, sample: bool = False):
    """An edition this operation began earlier and never finished: written into again.

    A write that failed leaves an edition with no text. The plan may have moved since (a
    title corrected, a chapter's role set), which gives the write a new identity; the edition
    stays the same one, so its paid windows are found under it and no twin is made.
    """

    register = Edition.LiteraryRegister.LIGHTLY_MODERNISED if modernisation else ""
    stranded = source.work.editions.filter(
        edition_type=Edition.EditionType.ADAPTATION,
        source_edition=source,
        literary_register=register,
        status=Edition.Status.FAILED,
        withdrawal_requested_at__isnull=True,
    ).order_by("-created_at")
    for edition in stranded:
        if bool(edition.sample) != sample or edition.blocks.exists():
            continue
        books = edition.pipeline_runs.filter(
            stage=PipelineRun.Stage.ADAPT, summary__target_level=target_level
        ).filter(summary__has_key="plan")
        if books.exists() and not books.filter(status=PipelineRun.Status.SUCCEEDED).exists():
            return edition
    return None


@transaction.atomic
def queue_book(source_id, *, target_level=TARGET_LEVEL, sample=False):
    """Queue the writing of a level: the whole book, or its first chapter (``samples.py``)."""

    book_lock.take(source_id)
    from almonium_studio.levels import samples
    from almonium_studio.levels.tasks import adapt_book

    if reason := gateway.unavailable(generator_seat()):
        raise ValueError(reason)
    source = Edition.objects.select_for_update(no_key=True).select_related("work").get(pk=source_id)
    modernisation = target_level in {"C1", "C2"}
    if modernisation and (
        source.edition_type != Edition.EditionType.ORIGINAL or source.cefr_level != target_level
    ):
        raise ValueError("Modernisation keeps the original's current editorial level.")
    if sample:
        if modernisation:
            raise ValueError("A sample is written at a level below the book's own.")
        if refused := samples.refusal(source):
            raise ValueError(refused)
        only = [str(piece.id) for chapter in samples.opening(source) for piece in chapter]
        plan = {**book_plan(source, chapter_ids=only), "only": only}
        samples.set_aside_others(source, target_level)
    else:
        plan = book_plan(source)
    spec = generation_spec(target_level, source.language)
    input_hash = digest([plan, spec])
    operation = "modernisation" if modernisation else f"{target_level.lower()}-book"
    if sample:
        operation = f"{target_level.lower()}-sample"
    key = f"{source.id}:{operation}:{input_hash}"
    run = PipelineRun.objects.filter(idempotency_key=key).select_related("edition").first()
    if run is None:
        stranded = _stranded(source, target_level, modernisation, sample)
        if stranded is None and not modernisation and only_started():
            raise ValueError(
                "Only work already started is being finished. A probe does not start a full book."
            )
        edition = stranded or Edition.objects.create(
            work=source.work,
            source_edition=source,
            slug=_unique_slug(
                f"{source.slug[:145]}-{target_level.lower()}-modern"
                if modernisation
                else f"{source.slug[:155]}-{target_level.lower()}"
            ),
            # The level is a field on the edition and a chip in every UI; it
            # never rides inside the title.
            title=source.title,
            author=source.author,
            language=source.language,
            edition_type=Edition.EditionType.ADAPTATION,
            literary_register=(
                Edition.LiteraryRegister.LIGHTLY_MODERNISED if modernisation else ""
            ),
            parallel_role=Edition.ParallelRole.PARALLEL,
            status=Edition.Status.QUEUED,
            auto_publish=False,
            sample=True if sample else None,
            # Target is in the run, not passed off as an assessed editorial level.
            cefr_level=None,
        )
        run = PipelineRun.objects.create(
            edition=edition,
            stage=PipelineRun.Stage.ADAPT,
            processor_version=spec["processor"],
            input_hash=input_hash,
            idempotency_key=key,
            summary={
                "plan": plan,
                "spec": spec,
                "target_level": target_level,
                "modernisation": modernisation,
                "completed": 0,
            },
        )
    if run.status in {PipelineRun.Status.SUCCEEDED, PipelineRun.Status.RUNNING}:
        return run
    if run.edition.blocks.exists():
        raise ValueError("This edition already contains text; do not overwrite reviewed content.")
    run.status = PipelineRun.Status.QUEUED
    run.error = ""
    run.finished_at = None
    run.save(update_fields=["status", "error", "finished_at", "updated_at"])
    Edition.objects.filter(pk=run.edition_id).update(status=Edition.Status.QUEUED)
    transaction.on_commit(lambda: adapt_book.delay(str(run.id)))
    return run


# A chapter a passed probe wrote stands when the adapter is another model by the time the
# book is written: it is the text the judges and auditors passed. Who wrote, as against what
# was asked for:
WRITER = ("generation_model", "generation_provider", "generation_effort")


def _generation(spec: dict) -> dict:
    """What a probe's adapter was asked for: the level, the processor and the prompt."""

    return {
        k: v
        for k, v in spec.items()
        if k == "target_level" or (k.startswith("generation_") and k not in WRITER)
    }


def probe_chapters(source, target_level) -> dict[str, dict]:
    """The chapters the level's passed probe wrote, by chapter and block: the book takes them.

    A probe writes three chapters, has them judged and audited, and passes; writing those
    chapters a second time for the book pays for a text that may read differently from the
    one that was checked. A chapter is taken only from the latest passed probe asked with
    today's prompt, whichever model wrote it (until 25 December 2026 only today's model's:
    twelve passed probes on production were waiting to be written again), and only while its
    source text is what the probe adapted.
    """

    from almonium_studio.levels.adaptation_floor import PROBE_VERSION, probe_spec

    probe = (
        source.pipeline_runs.filter(
            processor_version=PROBE_VERSION,
            status=PipelineRun.Status.SUCCEEDED,
            summary__target_level=target_level,
            summary__verdict="passed",
        )
        .order_by("-created_at")
        .first()
    )
    # what the probe wrote depends on the adapter's prompt, not on who judged or audited it: a
    # new judge prompt or auditor seat does not make three written chapters worthless
    if (
        probe is None
        or by_line(_generation(probe.summary["spec"]))
        != by_line(_generation(probe_spec(target_level, source.language)))
        or probe.summary["spec"].get("generation_model") in adaptation.DISCARDED_ADAPTERS
    ):
        return {}
    written = {}
    for result in probe.summary.get("results", []):
        pilot = PipelineRun.objects.filter(pk=result["pilot_id"], edition=source).first()
        chapter = source.chapters.filter(pk=result["chapter_id"]).first()
        if pilot is None or chapter is None:
            continue
        current = digest(source_snapshot(chapter, None, target_level=target_level))
        ai = pilot.ai_runs.filter(pk=pilot.summary.get("ai_run_id")).first()
        if ai is None or pilot.summary.get("source_hash") != current:
            continue
        written[result["chapter_id"]] = {
            block["block_id"]: {**block, "ai_run_id": str(ai.id)}
            for block in ai.response_payload["adaptation"]["blocks"]
        }
    return written


# What a window's run says when the plan CLI was killed at its timeout: the type of the error,
# which is all a run keeps of one that is not about the text (``cli_calls.NoAnswerInTime``).
NO_ANSWER_IN_TIME = "NoAnswerInTime"
# The failures a smaller window or another writer may get round. A window of a hundred
# paragraphs that got no answer in time was asked for whole again at the book's next start, and
# timed out again: the book was held as "started 2 times" with every other window written.
PASSAGE_ERRORS = (*adaptation.PASSAGE_ERRORS, NO_ANSWER_IN_TIME)
HALVES, NEXT_WRITER = "halves", "next writer"


def _way_round(error: str, block_ids, seat: int, seats: int, depth: int) -> str | None:
    """What to do about a passage that failed, or None when nothing is left to try.

    A mangled or late answer is asked over the halves first. A refusal is not asked of the
    same writer again: the next one gets the passage whole, and only when nobody is left are
    the paragraphs that can be written looked for, down to the last one. An answer that
    rewrote what it may not touch is never cut up: each part could pass the limit the whole
    one broke (``RESTORED_PROTECTED``).
    """

    if not error.startswith(PASSAGE_ERRORS):
        return None
    refused = error.startswith(adaptation.REFUSED)
    another = seat + 1 < seats
    if another and error.startswith(adaptation.ANOTHER_WRITER):
        return NEXT_WRITER
    if error.startswith(adaptation.PROTECTED_CHANGED):
        return None
    if len(block_ids or []) > 1 and (refused or depth < SPLIT_DEPTH):
        return HALVES
    return NEXT_WRITER if another else None


def _settled(block_ids, seat: int, seats: int, depth: int) -> tuple[str, ...]:
    """The failures of a passage that is not paid for a second time (``queue_pilot``).

    A passage with another way round is answered by it. A book started again found the
    window failed and bought it whole once more, at every start, before reading the halves it
    already had (until 24 December 2026). One with no way left is asked again.
    """

    return tuple(
        error for error in PASSAGE_ERRORS if _way_round(error, block_ids, seat, seats, depth)
    )


def _as_written(blocks) -> dict:
    return {
        block.block_id: {
            "text": block.text,
            "decision": "kept",
            "reason": "",
            "ai_run_id": None,
        }
        for block in blocks
    }


@dataclass
class Written:
    """What came of one window: its paragraphs, and what the book's run is to say of it."""

    blocks: dict = field(default_factory=dict)
    unwritten: list[str] = field(default_factory=list)
    second_writer: list[str] = field(default_factory=list)
    halved: int = 0


def _write(run, source, chapter, block_ids, provider, *, seat: int = 0, depth: int = 0) -> Written:
    """Have a passage written, one call after another until it is or nothing is left to try.

    A passage its writer could not write is asked over its halves or of the next writer
    (``_way_round``), and one nobody could write goes into ``unwritten`` while the book goes
    on. Anything else that did not finish stops the book with the child's own words, so a
    used-up allowance is named and holds the production without a start.
    """

    written = Written()
    blocks = list(chapter.blocks.filter(block_id__in=block_ids))
    if not any(b.text.strip() for b in blocks):
        written.blocks.update(_as_written(blocks))
        return written
    seats = writers()
    child = queue_pilot(
        source.id,
        chapter.id,
        target_edition_id=run.edition_id,
        target_level=run.summary["target_level"],
        block_ids=block_ids,
        dispatch=False,
        settled=_settled(block_ids, seat, len(seats), depth),
        writer=seats[seat] if seat else None,
    )
    try:
        run_pilot(child.id, provider=provider)
    except Exception as exc:
        if isinstance(exc, AllowanceUsedUp) or retry.cause(exc):
            raise
        # the child recorded its failure on its own run, which is read below
        logger.info("A chapter window did not finish; the book reads its run.", exc_info=True)
    child.refresh_from_db()
    if child.status == PipelineRun.Status.SUCCEEDED:
        ai = child.ai_runs.get(pk=child.summary["ai_run_id"])
        for block in ai.response_payload["adaptation"]["blocks"]:
            written.blocks[block["block_id"]] = {**block, "ai_run_id": str(ai.id)}
        if seat:
            written.second_writer += child.summary["block_ids"]
        return written
    if child.status != PipelineRun.Status.FAILED:
        # another worker's, or a dead one's for a few minutes more (``run_pilot``)
        raise StillRunning("The writing of a chapter")
    error = child.error or ""
    if not error.startswith(PASSAGE_ERRORS):
        raise ValueError(error or "A chapter was not written.")
    way = _way_round(error, block_ids, seat, len(seats), depth)
    if way is None:
        written.unwritten.append(f"{', '.join(block_ids)} ({chapter.title or 'untitled'}): {error}")
        return written
    if way == NEXT_WRITER:
        seat, depth, parts = seat + 1, 0, [block_ids]
    else:
        half = len(block_ids) // 2
        depth, parts = depth + 1, [block_ids[:half], block_ids[half:]]
        written.halved += 1
    for part in parts:
        leave_if_asked()
        answer = _write(run, source, chapter, part, provider, seat=seat, depth=depth)
        written.blocks.update(answer.blocks)
        written.unwritten += answer.unwritten
        written.second_writer += answer.second_writer
        written.halved += answer.halved
    return written


def run_book(run_id, *, provider=None):
    from almonium_studio.levels import samples

    if not PipelineRun.objects.filter(pk=run_id, status=PipelineRun.Status.QUEUED).update(
        status=PipelineRun.Status.RUNNING, started_at=timezone.now(), progress=1
    ):
        return
    run = PipelineRun.objects.select_related("edition__source_edition__work").get(pk=run_id)
    source = run.edition.source_edition
    plan = run.summary["plan"]
    Edition.objects.filter(pk=run.edition_id).update(status=Edition.Status.PROCESSING)
    try:
        # a book begun before its writer's line moved goes on with the line's model of today
        if by_line(generation_spec(run.summary["target_level"], source.language)) != by_line(
            run.summary["spec"]
        ):
            raise ValueError(
                "Generation configuration changed; start a new version from the source."
            )
        windows = plan["windows"]
        chapters = {str(chapter.id): chapter for chapter in source.chapters.all()}
        probed = probe_chapters(source, run.summary["target_level"])
        if not run.edition.sample:
            # a sample's chapter was checked and put right after it was written
            probed.update(samples.written_text(source, run.summary["target_level"]))
        results, reused, todo = {}, set(), []
        for window in windows:
            blocks = list(source.blocks.filter(block_id__in=window["block_ids"]))
            written = probed.get(window["chapter_id"], {})
            if not any(b.text.strip() for b in blocks):
                results.update(_as_written(blocks))
            elif written and all(b.block_id in written for b in blocks if b.text.strip()):
                results.update(_as_written(blocks))
                results.update(
                    {b.block_id: written[b.block_id] for b in blocks if b.block_id in written}
                )
                reused.add(window["chapter_id"])
            else:
                todo.append(window)
        # chapters taken as the probe wrote them, not written again
        run.summary = {**run.summary, "from_probe": sorted(reused)}
        by_window: dict[int, Written] = {}
        checked_at = 0.0

        def write(number: int) -> Written:
            window = todo[number]
            return _write(
                run, source, chapters[window["chapter_id"]], window["block_ids"], provider
            )

        def take(number: int, written: Written) -> None:
            nonlocal checked_at
            by_window[number] = written
            results.update(written.blocks)
            completed = len(windows) - len(todo) + len(by_window)
            run.summary = {**run.summary, "completed": completed}
            if written.second_writer:
                known = run.summary.get("second_writer", [])
                new = [block_id for block_id in written.second_writer if block_id not in known]
                run.summary["second_writer"] = known + new
            if written.halved:
                run.summary["split_windows"] = run.summary.get("split_windows", 0) + written.halved
            run.progress = max(1, int(90 * completed / len(windows)))
            run.save(update_fields=["summary", "progress", "updated_at"])
            # a source changed under the book ends it here, not after every chapter is paid for
            if time.monotonic() - checked_at > CHECK_SOURCE_SECONDS:
                source.refresh_from_db()
                if _plan_as_begun(source, plan)["source_hash"] != plan["source_hash"]:
                    raise ValueError(
                        "Source changed; saved results retained, edition not materialized."
                    )
                checked_at = time.monotonic()

        # A probe's chapters were written by these seats with this prompt: that works.
        side_by_side(write, range(len(todo)), take, proven=bool(reused))
        unwritten = [
            passage for number in sorted(by_window) for passage in by_window[number].unwritten
        ]
        if unwritten:
            raise ValueError(f"{UNWRITTEN} {'; '.join(unwritten)} The rest of the book is written.")
        _materialize(run, results)
    except StillRunning:
        # the book is put back and looks again (jobs/watch.py); every window written is found
        raise
    except Exception as error:
        PipelineRun.objects.filter(pk=run_id).update(
            status=PipelineRun.Status.FAILED, error=str(error)[:1000], finished_at=timezone.now()
        )
        Edition.objects.filter(pk=run.edition_id).exclude(status=Edition.Status.PUBLISHED).update(
            status=Edition.Status.FAILED
        )
        raise


@transaction.atomic
def _materialize(run, results):
    book_lock.take(run.edition)
    from almonium_studio.catalog.content_hashes import _alignment_input_hash
    from almonium_studio.levels.tasks import enrich_adapted_book

    # Source-first lock order matches queue_pilot. Never overwrite source or a prior result.
    source = (
        Edition.objects.select_for_update(no_key=True)
        .select_related("work")
        .get(pk=run.edition.source_edition_id)
    )
    target = Edition.objects.select_for_update(no_key=True).get(pk=run.edition_id)
    plan = run.summary["plan"]
    if _plan_as_begun(source, plan)["source_hash"] != plan["source_hash"]:
        raise ValueError("Source changed before materialization.")
    if (
        target.blocks.exists()
        or target.status == Edition.Status.PUBLISHED
        or target.withdrawal_requested_at
    ):
        raise ValueError("Target changed; refusing to overwrite it.")
    source_blocks = list(
        source.blocks.filter(chapter_id__in=[entry["id"] for entry in plan["chapters"]])
        .select_related("chapter")
        .order_by("chapter__sequence", "sequence")
    )
    if set(results) != {b.block_id for b in source_blocks}:
        raise ValueError(
            "Incomplete output: every source block is required before materialization."
        )
    chapters = {}
    for entry in plan["chapters"]:
        chapters[entry["id"]] = Chapter.objects.create(
            edition=target,
            sequence=entry["sequence"],
            title=entry["title"],
            analysis_role=entry["role"],
        )
    rows = []
    for block in source_blocks:
        adapted = results[block.block_id]
        rows.append(
            ContentBlock(
                edition=target,
                chapter=chapters[str(block.chapter_id)],
                block_id=block.block_id,
                sequence=block.sequence,
                block_type=block.block_type,
                text=adapted["text"],
                align_group=block.align_group,
                source_ref=f"{source.slug}:{block.block_id}",
                attributes={
                    **block.attributes,
                    "adaptation": {
                        "source_revision": plan["source_hash"],
                        "target_level": run.summary["target_level"],
                        "decision": adapted["decision"],
                        "reason": adapted["reason"],
                        "ai_run_id": adapted["ai_run_id"],
                        "prompt_version": run.summary["spec"]["prompt_version"],
                    },
                },
            )
        )
    ContentBlock.objects.bulk_create(rows, batch_size=1000)
    target.source_sha256 = digest([[b.block_id, b.text] for b in rows])
    target.word_count = sum(len(b.text.split()) for b in rows)
    target.status = Edition.Status.REVIEW
    target.auto_publish = False
    target.save(
        update_fields=["source_sha256", "word_count", "status", "auto_publish", "updated_at"]
    )
    alignment_hash = _alignment_input_hash(source, target)
    PipelineRun.objects.create(
        edition=target,
        stage=PipelineRun.Stage.ALIGN,
        processor_version=run.processor_version,
        input_hash=alignment_hash,
        idempotency_key=f"{target.id}:inherited:{alignment_hash}",
        status=PipelineRun.Status.SUCCEEDED,
        progress=100,
        finished_at=timezone.now(),
        summary={"strategy": "inherited_block_groups", "blocks": len(rows)},
    )
    QAWarning.objects.create(
        edition=target,
        pipeline_run=run,
        code=REVIEW_CODE,
        severity=QAWarning.Severity.WARNING,
        message=f"AI {run.summary['target_level']} adaptation: review fidelity, literary voice "
        f"and achieved difficulty. {run.summary['target_level']} is the target, not a verified "
        "level. Source defects may remain. "
        "Inspect chapter change reasons and warnings before accepting this edition.",
    )
    run.status = PipelineRun.Status.SUCCEEDED
    run.progress = 100
    run.finished_at = timezone.now()
    run.summary = {
        **run.summary,
        "blocks": len(rows),
        "kept": sum(b.attributes["adaptation"]["decision"] == "kept" for b in rows),
        "review_required": True,
    }
    run.save()
    transaction.on_commit(lambda: enrich_adapted_book.delay(str(target.id)))
