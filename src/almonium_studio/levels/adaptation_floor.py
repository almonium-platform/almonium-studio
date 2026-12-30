"""The adaptation floor: found one rung at a time from evidence, never typed in.

A book starts at its original level. Each rung below is tried first as a
probe: pilots on a fixed sample of chapters, each judged blind for difficulty
and audited for fidelity. A passed probe is a green light to spend on the
full edition; a failed probe closes the ladder there. What the work records
as ``adapts_to`` comes only from editions that passed both gates, with the
run ids that justify it, and a rung is retried only under a new generation,
judge or audit version, never by rolling the same judge until it passes.
"""

from __future__ import annotations

import uuid
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from almonium_studio.ai import gateway
from almonium_studio.ai.adaptation import pilot_prompt
from almonium_studio.ai.cli_calls import AllowanceUsedUp, NetworkDown, recorded_error
from almonium_studio.ai.models import by_line
from almonium_studio.catalog.models import (
    Chapter,
    ContentBlock,
    Edition,
    EditionTombstone,
    PipelineRun,
    Work,
)
from almonium_studio.difficulty.chapter_analysis import analysis_context
from almonium_studio.difficulty.chapter_projections import LEVELS
from almonium_studio.jobs import independent, outbox
from almonium_studio.jobs.causes import StillRunning
from almonium_studio.jobs.handover import leave_if_asked
from almonium_studio.levels.adaptation import (
    B1_VERSION,
    MAX_BLOCKS,
    MAX_CHARS,
    VERSION,
    digest,
    generator_seat,
    queue_pilot,
    run_pilot,
    source_snapshot,
    written_by,
    written_by_someone,
)
from almonium_studio.levels.adaptation_quality import (
    ABOVE_CHAPTER_SHARE,
    adaptation_quality,
    adaptation_target,
)
from almonium_studio.levels.fidelity_audit import (
    SEVERITIES,
    audit_context,
    audit_pilot,
    audit_spec,
    auditor_label,
    fidelity_gate,
)
from almonium_studio.levels.pilot_difficulty import (
    assess_pilot,
    holds,
    judge_label,
    judge_readings,
    judge_specs,
    lowest_reading,
)

PROBE_VERSION = "floor-probe-v1"
# A probe asks whether the pipeline can reach a level faithfully, not whether three chapters
# came out flawless. Every material finding of a full edition goes to the editor's queue and
# holds publication there, so one garbled sentence must not close a level; meaning lost
# throughout must. A sampled chapter fails when more than this share of its blocks carries a
# material finding.
MATERIAL_BLOCK_SHARE = Decimal("0.10")


def _faithful(review: dict) -> bool:
    return review["counts"]["material"] <= MATERIAL_BLOCK_SHARE * review.get("blocks", 0)


# How often a chapter the judges read above its target goes back to the adapter with what they
# cited. Without it a few words kept a level closed: Frankenstein's Chapter X read B2 for
# "wretch", "despised", "pleas" and one long sentence, and the adapter was never told.
REVISION_ROUNDS = 1
FEEDBACK_LIMIT = 3800


def level_feedback(assessment: dict, target_level: str) -> str:
    """What the judges cited, as corrections the adapter can act on."""

    words, passages = [], []
    for window in assessment["windows"]:
        for item in window.get("hard_words", []):
            if item["surface"] not in words:
                words.append(item["surface"])
        for item in window.get("evidence", []):
            if item["dimension"] != "content":
                passages.append(f"\u201c{item['quote']}\u201d: {item['explanation']}")
    lines = [
        f"The blind level judges read your previous adaptation of this chapter at "
        f"{assessment['max_level']}, above {target_level}, for its wording. Adapt the chapter "
        "again from the original and change what they cited.",
    ]
    if words:
        lines.append(
            "Do not use these words; use a plainer word, or explain the thing in passing: "
            + ", ".join(words)
            + "."
        )
    if passages:
        lines.append(
            "They cited these passages of that adaptation. Where the note says a passage is "
            "demanding, use shorter sentences and plainer words there; where it says a passage "
            "is accessible, write the rest like it:"
        )
        lines.extend(f"- {passage}" for passage in passages)
    lines.append(
        "Keep every idea, image, allusion and degree of certainty of the original. Do not "
        "shorten the chapter or leave anything out to make it easier."
    )
    return "\n".join(lines)[:FEEDBACK_LIMIT]


class GenerationFailed(ValueError):
    """The adapter did not produce a chapter; judging and auditing never started."""


def judged_pilot(
    source, chapter, level: str, *, provider=None, judge=None, auditor=None, afresh=False
) -> dict:
    """Adapt one chapter, judge it blind, revise it once if it reads too hard, and audit it.

    The audit is of the version that stands, so a chapter that was revised is audited once.
    ``afresh`` has today's writer write it, where the text found is another model's.
    """

    def generate(feedback: str = ""):
        def ask(writer, settled):
            return queue_pilot(
                source.id,
                chapter.id,
                target_level=level,
                dispatch=False,
                editorial_feedback=feedback,
                afresh=afresh,
                writer=writer,
                settled=settled,
            )

        def run(pilot):
            run_pilot(pilot.id, provider=provider)

        try:
            pilot = written_by_someone(ask, run)
        except (StillRunning, AllowanceUsedUp, NetworkDown):
            raise
        except Exception as error:
            detail = recorded_error(error, ValueError)
            raise GenerationFailed(f"generation failed. {detail}") from error
        if pilot.status != PipelineRun.Status.SUCCEEDED:
            raise GenerationFailed(f"generation {pilot.status}. {pilot.error}".strip())
        leave_if_asked()
        return pilot, assess_pilot(pilot.id, provider=judge)

    pilot, assessment = generate()
    first = None
    for _ in range(REVISION_ROUNDS):
        # one judge reading the chapter at the level is enough; it is not written again
        if holds(assessment, level):
            break
        leave_if_asked()
        revised, reassessment = generate(level_feedback(assessment, level))
        # a revision no judge reads easier than the easiest read the first is not an
        # improvement; the first stands
        if LEVELS.index(lowest_reading(reassessment)) < LEVELS.index(lowest_reading(assessment)):
            first = first or {"pilot_id": str(pilot.id), "level": assessment["max_level"]}
            pilot, assessment = revised, reassessment
    # A worker told to finish stops between the writing, the judges' reading, a revision
    # and the audit (jobs/handover.py): each is kept under its text, and the probe started
    # again by another worker finds them and asks only for what is missing.
    leave_if_asked()
    return {
        "pilot": pilot,
        "assessment": assessment,
        "review": audit_pilot(pilot.id, provider=auditor),
        "revised_from": first,
    }


# Highest first; each has a pilot prompt. A2 has never been tested and is not a rung.
PROBE_LEVELS = ("B2", "B1")
SAMPLE_SIZE = 3
# How many more chapters a probe reads when one of its three reads one level above the target
# and nothing else is wrong. A finished book may have a fifth of its chapters one level above
# (``adaptation_quality.ABOVE_CHAPTER_SHARE``), so one chapter in three says too little either
# way: of 43 probes that failed up to 24 December 2026, 24 failed on exactly that, all of them
# B1 with one chapter read B2. With two more the probe asks what the book's gate asks: one
# chapter in five may read a level above.
EXTRA_SAMPLE = 2


# What the ladder says of a failed probe that was asked another way than one is today.
ASKED_OTHERWISE = (
    "That probe was asked another way than one is today; the level stays closed until a "
    "person tries it again."
)


def probe_spec(target_level: str, language: str) -> dict:
    """Everything a verdict depends on; a probe asked another way is another probe.

    A failed one closes its level all the same (``ladder``): what changed since makes a
    new probe possible for a person to order, never one that is bought by itself.
    """

    prompt_version, system_prompt = pilot_prompt(target_level, language)
    judge = judge_specs(language)[0]
    audit = audit_spec()
    seat = generator_seat()
    readings = judge_readings()
    return {
        "target_level": target_level,
        "generation_processor": B1_VERSION if target_level == "B1" else VERSION,
        "generation_model": seat.model,
        # named only when it is not the API: a past probe must still read as it was saved
        **(
            {"generation_provider": seat.provider, "generation_effort": seat.effort}
            if seat.on_plan
            else {}
        ),
        "generation_prompt_version": prompt_version,
        "generation_prompt_hash": digest(system_prompt),
        # a probe that lets the adapter revise is not the probe that judged a first draft
        "revision_rounds": REVISION_ROUNDS,
        "judge_model": judge_label(language),
        "judge_prompt_version": judge["prompt_version"],
        # named only when a judge reads more than once: a past probe must read as saved
        **({"judge_readings": readings} if readings > 1 else {}),
        "audit_model": auditor_label(),
        "audit_prompt_version": audit["prompt_version"],
    }


def _probe_pool(edition: Edition) -> list[Chapter]:
    """The chapters a probe may read: substantive ones that fit the pilot limits."""

    def fits(chapter: Chapter) -> bool:
        blocks = list(chapter.blocks.all())
        # a chapter that is only verse is kept whole by rule and tells the probe nothing
        return (
            any(b.text.strip() for b in blocks if b.block_type not in ContentBlock.PROTECTED_VERSE)
            and len(blocks) <= MAX_BLOCKS
            and sum(len(b.text) for b in blocks) <= MAX_CHARS
        )

    chapters = [
        c for c in edition.chapters.order_by("sequence").prefetch_related("blocks") if fits(c)
    ]
    body = [c for c in chapters if c.analysis_role == Chapter.AnalysisRole.BODY]
    return body or chapters


def probe_sample(edition: Edition) -> list[Chapter]:
    """First, middle and last substantive chapters that fit the pilot limits."""

    pool = _probe_pool(edition)
    if not pool:
        raise ValueError("No chapter fits the pilot limits; split long chapters first.")
    if len(pool) <= SAMPLE_SIZE:
        return pool
    return [pool[0], pool[len(pool) // 2], pool[-1]]


def probe_extra(edition: Edition, read: set[str]) -> list[Chapter]:
    """The chapters a wavering probe reads besides its three: one from each half of the book.

    None where the book has too few chapters for five to be read: there the three are most
    of the book, and one of them above the target is already more than a fifth.
    """

    pool = [c for c in _probe_pool(edition) if str(c.id) not in read]
    if len(pool) < EXTRA_SAMPLE or len(pool) + len(read) < SAMPLE_SIZE + EXTRA_SAMPLE:
        return []
    return [pool[len(pool) // 4], pool[min(len(pool) - 1, 3 * len(pool) // 4)]]


def _above(result: dict, level: str) -> int:
    """How many levels above the target every judge read a sampled chapter; 0 when it holds it.

    A result kept before 25 December 2026 has the stricter judge's level alone.
    """

    judged = result.get("judge_lowest_level") or result["judge_max_level"]
    return max(0, LEVELS.index(judged) - LEVELS.index(level))


def _allowed_above(results: list[dict]) -> int:
    """How many of the sampled chapters may read one level above: the book gate's share."""

    return int(ABOVE_CHAPTER_SHARE * len(results))


def _wavering(results: list[dict], level: str) -> bool:
    """Whether the three chapters leave the level open: one a level above, nothing else."""

    return (
        len(results) == SAMPLE_SIZE
        and all(r["fidelity_ok"] and _above(r, level) <= 1 for r in results)
        and sum(_above(r, level) == 1 for r in results) == 1
    )


@transaction.atomic
def queue_probe(
    source_id,
    target_level: str,
    *,
    dispatch: bool = True,
    again: bool = False,
    afresh: bool = False,
) -> PipelineRun:
    """Queue the probe of a level nobody has tried, or return the one under way.

    ``again`` is a person asking for a level a failed probe closed, where that probe was
    asked another way than a probe is today (``ASKED_OTHERWISE``). It takes every chapter
    and verdict already bought, so after a change of model alone it buys next to nothing
    and says what the first one said. ``afresh`` is a person asking for the level to be
    written by today's writer: a chapter another model wrote is not taken, and the judges
    and the auditor read what is written now (``can_write_afresh``). Nothing passes either
    by itself: a production drops such a level as it drops any the probe refused.
    """

    from almonium_studio.levels.book_adaptation import STANDS_ALONE
    from almonium_studio.levels.tasks import run_floor_probe

    if reason := gateway.unavailable(generator_seat()):
        raise ValueError(reason)
    if target_level not in PROBE_LEVELS:
        raise ValueError("Choose B2 or B1 for a floor probe.")
    source = Edition.objects.select_for_update(no_key=True).select_related("work").get(pk=source_id)
    if source.work.visibility != Work.Visibility.PUBLIC:
        raise ValueError("Floor probes support public catalogue sources only.")
    if source.edition_type == Edition.EditionType.ADAPTATION:
        raise ValueError("Probe from the original edition, not from an adaptation.")
    if not source.supports_parallel_reading:
        # the book could not be written from it, so its probe would be paid for nothing
        raise ValueError(STANDS_ALONE)
    active = source.pipeline_runs.filter(
        processor_version=PROBE_VERSION,
        summary__target_level=target_level,
        status__in=[PipelineRun.Status.QUEUED, PipelineRun.Status.RUNNING],
    ).first()
    if active is not None:
        return active
    rows = ladder(source)
    row = next((r for r in rows if r["level"] == target_level), None)
    if row is None:
        raise ValueError(f"{target_level} is not below this book's level.")
    afresh = afresh and row["can_write_afresh"]
    if not (row["can_probe"] or (again and row["can_retry"]) or afresh):
        raise ValueError(f"{target_level}: {row['note']}")
    spec = probe_spec(target_level, source.language)
    sample = probe_sample(source)
    input_hash = digest(
        [
            spec,
            [digest(source_snapshot(c, target_level=target_level)) for c in sample],
            # a probe of its own beside the one that took the earlier writer's chapters
            *(["afresh"] if afresh else []),
        ]
    )
    run, created = PipelineRun.objects.get_or_create(
        idempotency_key=f"{source.id}:floor-probe:{target_level.lower()}:{input_hash}",
        defaults={
            "edition": source,
            "stage": PipelineRun.Stage.ADAPT,
            "processor_version": PROBE_VERSION,
            "input_hash": input_hash,
            "summary": {
                "target_level": target_level,
                "spec": spec,
                **({"afresh": True} if afresh else {}),
                "chapters": [
                    {"id": str(c.id), "sequence": c.sequence, "title": c.title} for c in sample
                ],
                "results": [],
                "verdict": None,
            },
        },
    )
    if not created and run.status in (PipelineRun.Status.SUCCEEDED, PipelineRun.Status.RUNNING):
        return run
    run.status = PipelineRun.Status.QUEUED
    run.error = ""
    run.finished_at = None
    run.save(update_fields=["status", "error", "finished_at", "updated_at"])
    if dispatch:
        outbox.enqueue(run_floor_probe, str(run.id))
    return run


@independent.reading_pass()
def run_probe(run_id, *, provider=None, judge=None, auditor=None) -> None:
    if not PipelineRun.objects.filter(pk=run_id, status=PipelineRun.Status.QUEUED).update(
        status=PipelineRun.Status.RUNNING, started_at=timezone.now(), progress=1
    ):
        return
    run = PipelineRun.objects.select_related("edition__work").get(pk=run_id)
    source = run.edition
    level = run.summary["target_level"]
    try:
        # a probe queued before a line moved is the same probe
        if by_line(probe_spec(level, source.language)) != by_line(run.summary["spec"]):
            raise ValueError("Generation, judge or audit configuration changed; queue a new probe.")
        results = []
        # the three chapters the probe was queued with; a probe run again starts from them
        entries = [entry for entry in run.summary["chapters"] if not entry.get("extra")]
        pending = independent.Pending()
        for entry in entries:
            leave_if_asked()
            title = entry["title"] or f"chapter {entry['sequence']}"
            chapter = source.chapters.get(pk=entry["id"])
            outcome = None
            try:
                with pending.attempt():
                    outcome = judged_pilot(
                        source,
                        chapter,
                        level,
                        provider=provider,
                        judge=judge,
                        auditor=auditor,
                        afresh=bool(run.summary.get("afresh")),
                    )
            except GenerationFailed as error:
                raise ValueError(f"{title}: {error}") from error
            if outcome is None:
                continue
            pilot, assessment, review = outcome["pilot"], outcome["assessment"], outcome["review"]
            judged = assessment["max_level"]
            results.append(
                {
                    "chapter_id": entry["id"],
                    "sequence": entry["sequence"],
                    "title": entry["title"],
                    "pilot_id": str(pilot.id),
                    "judge_estimate": assessment["cefr_estimate"],
                    "judge_max_level": judged,
                    "judge_lowest_level": lowest_reading(assessment),
                    "difficulty_ok": holds(assessment, level),
                    "material": review["counts"]["material"],
                    "minor": review["counts"]["minor"],
                    "uncertain": review["counts"]["uncertain"],
                    "fidelity_ok": _faithful(review),
                    "cost_usd": str(
                        (pilot.ai_runs.get(pk=pilot.summary["ai_run_id"]).estimated_cost_usd or 0)
                        + Decimal(assessment["cost_usd"])
                        + Decimal(review["cost_usd"])
                    ),
                    **(
                        {"revised_from": outcome["revised_from"]} if outcome["revised_from"] else {}
                    ),
                }
            )
            if len(results) == len(entries) and _wavering(results, level):
                # one chapter of three a level above, and nothing else wrong: two more are
                # read before the level is closed or the whole book is written (EXTRA_SAMPLE)
                entries += [
                    {"id": str(c.id), "sequence": c.sequence, "title": c.title, "extra": True}
                    for c in probe_extra(source, {entry["id"] for entry in entries})
                ]
            run.summary = {**run.summary, "chapters": entries, "results": results}
            run.progress = int(95 * len(results) / len(entries))
            run.save(update_fields=["summary", "progress", "updated_at"])

        pending.finish()
        reasons = _probe_reasons(results, level)
        run.summary = {
            **run.summary,
            "results": results,
            "verdict": "failed" if reasons else "passed",
            "reasons": reasons,
            # the chapters that read a level above within what a book may have
            "tolerated": [] if reasons else [r["sequence"] for r in results if _above(r, level)],
            "cost_usd": str(sum(Decimal(r["cost_usd"]) for r in results)),
        }
        run.status = PipelineRun.Status.SUCCEEDED
        run.progress = 100
        run.finished_at = timezone.now()
        run.save(update_fields=["summary", "status", "progress", "finished_at", "updated_at"])
    except (AllowanceUsedUp, NetworkDown):
        PipelineRun.objects.filter(pk=run_id).update(
            status=PipelineRun.Status.QUEUED, updated_at=timezone.now()
        )
        raise
    except StillRunning:
        # a chapter is another worker's for now: the probe is put back and looks again
        # (jobs/watch.py); what it has read is kept
        raise
    except Exception as error:
        PipelineRun.objects.filter(pk=run_id).update(
            status=PipelineRun.Status.FAILED,
            finished_at=timezone.now(),
            error=recorded_error(error, ValueError),
        )
        raise
    refresh_adaptation_floor(source.work)


def judge_standalone_pilot(pilot_id, *, judge=None, auditor=None) -> None:
    """After a staff pilot generates, judge and audit it without being asked."""

    pilot = PipelineRun.objects.get(pk=pilot_id)
    if pilot.status != PipelineRun.Status.SUCCEEDED or pilot.summary.get(
        "source_edition_id"
    ) != str(pilot.edition_id):
        return
    pending = independent.Pending()
    with pending.attempt():
        assess_pilot(pilot.id, provider=judge)
    with pending.attempt():
        audit_pilot(pilot.id, provider=auditor)
    pending.finish()


# ---------------------------------------------------------------------------
# What a level's evidence says, and the floor that follows from it.


OUTCOME_VERSION = "level-outcome-v1"


def record_unreached(source: Edition, level: str, reason: str, *, production=None) -> PipelineRun:
    """Keep that ``level`` was tried for ``source`` and not reached; its edition stays unpublished.

    The ladder reads this record like a probe's verdict, so no production tries the level
    again and the factory never queues it; a person can purge the record to try once more.
    """

    return PipelineRun.objects.create(
        edition=source,
        stage=PipelineRun.Stage.ADAPT,
        processor_version=OUTCOME_VERSION,
        status=PipelineRun.Status.SUCCEEDED,
        input_hash="",
        idempotency_key=f"{source.id}:not-reached:{level}:{uuid.uuid4().hex}",
        progress=100,
        finished_at=timezone.now(),
        summary={
            "target_level": level,
            "outcome": "not_reached",
            "reasons": [reason],
            "production_id": str(production.id) if production is not None else None,
        },
    )


def edition_gates(edition: Edition) -> dict:
    """Both gates for one adaptation, as they stand for its current text."""

    target = adaptation_target(edition)
    analysis = analysis_context(edition)
    quality = adaptation_quality(edition, analysis)
    difficulty_ok = bool(target) and not quality.get("adaptation_blocker")
    audit_state = audit_context(edition)
    fidelity_ok, audit = fidelity_gate(edition, context=audit_state)
    return {
        "level": target,
        "difficulty_ok": difficulty_ok,
        "difficulty_note": quality.get("adaptation_blocker") or "",
        # chapters one judge reads at the target and another above it; they hold the level
        "difficulty_split": quality.get("adaptation_split_chapters") or [],
        "difficulty_run": analysis.get("chapter_analysis_run"),
        "fidelity_ok": fidelity_ok,
        "fidelity_state": audit_state["fidelity_audit_state"],
        "fidelity_open_findings": audit_state["fidelity_open_findings"],
        "fidelity_run": audit,
        "reached": bool(target) and difficulty_ok and fidelity_ok,
    }


def edition_reached(edition: Edition) -> dict | None:
    if edition.withdrawal_requested_at or not edition.blocks.exists():
        return None
    gates = edition_gates(edition)
    if not gates["reached"]:
        return None
    return {
        "state": "reached",
        "level": gates["level"],
        "edition_id": str(edition.id),
        "edition_slug": edition.slug,
        "edition_status": edition.status,
        "difficulty_run_id": str(gates["difficulty_run"].id) if gates["difficulty_run"] else None,
        "fidelity_run_id": str(gates["fidelity_run"].id),
    }


def _imported_levels(work: Work, adaptations: list[Edition]) -> dict[str, dict]:
    """Keep verdicts that arrived without their edition or its working records.

    A bundle can contain only one branch of the work. Reader copies carry just
    the reached levels. Full copies include the runs and can be checked here.
    """
    previous = work.adaptation_evidence.get("levels") or {}
    if not previous or not work.editions.filter(promoted_from__gt="").exists():
        return {}
    by_id = {str(edition.pk): edition for edition in adaptations}
    kept = {}
    for level, entry in previous.items():
        if entry.get("state") != "reached":
            continue
        pk = entry.get("edition_id")
        edition = by_id.get(pk)
        if edition is None:
            if not pk or not EditionTombstone.objects.filter(edition_id=pk).exists():
                kept[level] = entry
        elif (
            edition.promoted_from
            and not edition.withdrawal_requested_at
            and not edition.sample
            and edition.literary_register != Edition.LiteraryRegister.LIGHTLY_MODERNISED
            and (
                edition.reader_supplements is not None
                or not edition.pipeline_runs.filter(
                    stage__in=[PipelineRun.Stage.CHAPTER_ANALYSIS, PipelineRun.Stage.ADAPT]
                ).exists()
            )
        ):
            kept[level] = entry
    return kept


def refresh_adaptation_floor(work: Work, *, save: bool = True) -> Work:
    """Recompute the floor from current evidence. A preview writes nothing."""

    work = Work.objects.filter(pk=work.pk).first()
    if work is None:
        return work
    adaptations = list(
        work.editions.filter(edition_type=Edition.EditionType.ADAPTATION).select_related(
            "work", "source_edition"
        )
    )
    imported = _imported_levels(work, adaptations)
    levels: dict[str, dict] = {}
    for edition in adaptations:
        if edition.sample:
            continue  # one chapter says nothing about the book (levels/samples.py)
        if edition.literary_register == Edition.LiteraryRegister.LIGHTLY_MODERNISED:
            continue  # A same-level register variant does not establish a lower floor.
        reached = edition_reached(edition)
        if reached is None:
            continue
        level = reached["level"]
        current = levels.get(level)
        if current is None or (
            current["edition_status"] != Edition.Status.PUBLISHED
            and edition.status == Edition.Status.PUBLISHED
        ):
            levels[level] = reached
    for level, entry in imported.items():
        levels.setdefault(level, entry)
    probes = PipelineRun.objects.filter(
        edition__work=work,
        processor_version=PROBE_VERSION,
        status=PipelineRun.Status.SUCCEEDED,
    ).order_by("created_at")
    for probe in probes:
        level = probe.summary["target_level"]
        if levels.get(level, {}).get("state") == "reached":
            continue
        levels[level] = {
            "state": f"probe_{probe.summary['verdict']}",
            "level": level,
            "probe_id": str(probe.id),
            "pilot_ids": [r["pilot_id"] for r in probe.summary.get("results", [])],
            "reasons": probe.summary.get("reasons", []),
            "spec": probe.summary["spec"],
            "recorded_at": probe.finished_at.isoformat() if probe.finished_at else None,
        }
    outcomes = PipelineRun.objects.filter(
        edition__work=work,
        processor_version=OUTCOME_VERSION,
        status=PipelineRun.Status.SUCCEEDED,
    ).order_by("created_at")
    for outcome in outcomes:
        level = outcome.summary["target_level"]
        if levels.get(level, {}).get("state") == "reached":
            continue
        levels[level] = {
            "state": "not_reached",
            "level": level,
            "outcome_id": str(outcome.id),
            "reasons": outcome.summary.get("reasons", []),
            "recorded_at": outcome.finished_at.isoformat() if outcome.finished_at else None,
        }
    reached_levels = [level for level, entry in levels.items() if entry["state"] == "reached"]
    adapts_to = min(reached_levels, key=LEVELS.index) if reached_levels else None
    if work.adapts_to != adapts_to or (work.adaptation_evidence.get("levels") or {}) != levels:
        work.adapts_to = adapts_to
        work.adaptation_evidence = {"levels": levels, "computed_at": timezone.now().isoformat()}
        if save:
            work.save(update_fields=["adapts_to", "adaptation_evidence", "updated_at"])
    return work


def reached_levels(work: Work) -> list[str]:
    """Levels the work has a gate-passing adaptation at, highest first."""

    return sorted(
        (
            level
            for level, entry in (work.adaptation_evidence.get("levels") or {}).items()
            if entry.get("state") == "reached"
        ),
        key=LEVELS.index,
        reverse=True,
    )


def original_level(edition: Edition, analysis: dict | None = None) -> str | None:
    if edition.cefr_level:
        return edition.cefr_level
    if analysis is None:
        analysis = analysis_context(edition)
    book = analysis.get("book_difficulty") or {}
    level = book.get("cefr_estimate")
    return level if level in LEVELS else None


def _written_today(probe: PipelineRun) -> bool:
    """Whether today's writer wrote every chapter a probe read.

    A probe takes a chapter already written whichever model wrote it, so the writer its
    own settings name is not always who wrote what it read (``adaptation.written_by``).
    """

    pilots = [r.get("pilot_id") for r in probe.summary.get("results") or []]
    if not pilots or not all(pilots):
        return False
    answers = [
        run.summary.get("ai_run_id")
        for run in PipelineRun.objects.filter(pk__in=pilots).only("summary")
    ]
    writer = generator_seat().model
    return len(answers) == len(set(pilots)) and all(written_by(a) == writer for a in answers)


def ladder(edition: Edition, analysis: dict | None = None) -> list[dict]:
    """One row per rung below the original, top down, with the single next action."""

    work = edition.work
    original = original_level(edition, analysis)
    evidence = work.adaptation_evidence.get("levels") or {}
    rows: list[dict] = []
    open_rung = True
    for level in PROBE_LEVELS:
        if original in LEVELS and LEVELS.index(level) >= LEVELS.index(original):
            continue
        record = evidence.get(level) or {}
        editions = [
            {"edition": candidate, **edition_gates(candidate)}
            for candidate in work.editions.filter(
                edition_type=Edition.EditionType.ADAPTATION,
                source_edition=edition,
                withdrawal_requested_at__isnull=True,
            ).select_related("work", "source_edition")
            if not candidate.sample and adaptation_target(candidate) == level
        ]
        probe = (
            edition.pipeline_runs.filter(
                processor_version=PROBE_VERSION, summary__target_level=level
            )
            .order_by("-created_at")
            .first()
        )
        asked_today = probe_spec(level, edition.language)
        probe_current = bool(probe) and probe.summary.get("spec") == asked_today
        # asked the same way but for the version of a line's model: it closes its level as it
        # did before the line moved, and is not read as an edition waiting to be judged
        probe_stands = probe_current or (
            bool(probe) and by_line(probe.summary.get("spec")) == by_line(asked_today)
        )
        if record.get("state") == "reached" or any(e["reached"] for e in editions):
            state, note = "reached", "Both gates passed."
        elif record.get("state") == "not_reached":
            state, note = "not_reached", "; ".join(record.get("reasons") or ["Not reached."])
        elif probe and probe.status in (PipelineRun.Status.QUEUED, PipelineRun.Status.RUNNING):
            state, note = "probing", "Probe running."
        elif probe and probe.status == PipelineRun.Status.FAILED:
            state, note = "error", probe.error or "Probe did not finish."
        elif probe and probe.summary.get("verdict") == "passed":
            state, note = "probe_passed", "Probe passed; the full edition is worth generating."
        elif probe and probe.summary.get("verdict") == "failed" and probe_stands:
            state, note = "probe_failed", "; ".join(probe.summary.get("reasons", []))
        elif editions:
            state, note = "generated", "Edition exists; pass its difficulty gate and audit it."
        elif probe and probe.summary.get("verdict") == "failed":
            # A failed probe closes its level whatever has changed since: the writer, a
            # judge, an auditor or a prompt. Until 25 December 2026 such a probe read as
            # "untried", so the next production ordered for the book, or the timer starting
            # a held one again, bought the probe again unasked. A person tries it again by
            # name (``can_retry``, ``queue_probe(again=True)``).
            state = "probe_failed"
            note = "; ".join([*probe.summary.get("reasons", []), ASKED_OTHERWISE])
        elif probe:
            state, note = "untried", "Earlier probe did not come to a verdict."
        else:
            state, note = "untried", "Not tried."
        can_probe = open_rung and state in ("untried", "error")
        can_retry = open_rung and state == "probe_failed" and not probe_current
        # the writer is another model than wrote what the failed probe read: a person may
        # have today's write the level, which is paid for in full
        can_write_afresh = open_rung and state == "probe_failed" and not _written_today(probe)
        if not open_rung and state in ("untried", "error"):
            note = "Reach the level above first."
        rows.append(
            {
                "level": level,
                "state": state,
                "note": note,
                "record": record,
                "editions": editions,
                "probe": probe,
                "probe_current": probe_current,
                "can_probe": can_probe,
                "can_retry": can_retry,
                "can_write_afresh": can_write_afresh,
                "writer": generator_seat().model,
                "can_generate": state == "probe_passed" and not editions,
            }
        )
        open_rung = state in ("reached", "probe_passed")
    return rows


def ladder_context(edition: Edition, analysis: dict | None = None) -> dict:
    from almonium_studio.levels import samples
    from almonium_studio.productions.only_started import only_started, writing_begun

    rows = ladder(edition, analysis)
    for row in rows:
        row["samples"] = samples.samples(edition, row["level"])
    if only_started():
        for row in rows:
            if row["can_generate"] and not writing_begun(edition, row["level"]):
                row["can_generate"] = False
                row["note"] = "Result saved. Full adaptation waits until new work is allowed."
    return {
        "adaptation_ladder": rows,
        "sample_refused": samples.refusal(edition),
        "sample_opens": samples.chosen_title(edition),
        "adaptation_original_level": original_level(edition, analysis),
        "adaptation_floor": edition.work.adapts_to,
        "adaptation_floor_found": any(r["state"] == "probe_failed" for r in rows),
        "adaptation_next_probe": next((r["level"] for r in rows if r["can_probe"]), None),
    }


# ---------------------------------------------------------------------------
# Evidence gathered before probes existed: standalone pilots that were judged
# and audited by hand-run scripts can be grouped into a probe record, as long
# as they are exactly what a probe would run today.


def backfill_probe(source: Edition, target_level: str) -> PipelineRun:
    """Record a probe from existing judged and audited pilots under the current spec."""

    from almonium_studio.levels.fidelity_audit import AUDIT_VERSION
    from almonium_studio.levels.fidelity_audit import PROMPT_NAME as AUDIT_PROMPT

    spec = probe_spec(target_level, source.language)
    # the strictest judge signs a check, and the judges do not all read the same prompt
    judged_with = {judge["prompt_version"] for judge in judge_specs(source.language)}
    pilots: dict[str, PipelineRun] = {}
    for pilot in source.pipeline_runs.filter(
        stage=PipelineRun.Stage.ADAPT,
        processor_version=spec["generation_processor"],
        status=PipelineRun.Status.SUCCEEDED,
        summary__target_level=target_level,
        summary__source_edition_id=str(source.id),
        summary__block_ids=None,
    ).order_by("created_at"):
        generation = pilot.ai_runs.filter(pk=pilot.summary.get("ai_run_id")).first()
        check = pilot.summary.get("difficulty_check") or {}
        if (
            generation is None
            or generation.prompt_template.version != spec["generation_prompt_version"]
            or generation.model_configuration.model != spec["generation_model"]
            or check.get("prompt_version") not in judged_with
            or check.get("model") != judge_label(source.language)
        ):
            continue
        pilots[pilot.summary["chapter_id"]] = pilot  # the latest matching pilot per chapter
    if not pilots:
        raise ValueError(
            f"No {target_level} pilot on this source was generated, judged and configured "
            "the way a probe would be today."
        )
    results = []
    for pilot in pilots.values():
        review = pilot.summary.get("fidelity_audit")
        if review is None:
            audit_run = source.pipeline_runs.filter(
                processor_version=AUDIT_VERSION,
                status=PipelineRun.Status.SUCCEEDED,
                summary__pilot_id=str(pilot.id),
            ).first()
            review = audit_run.summary.get("review") if audit_run else None
        if review is None:
            audit = (
                pilot.ai_runs.filter(prompt_template__name=AUDIT_PROMPT, status="succeeded")
                .order_by("-created_at")
                .first()
            )
            if audit is None:
                raise ValueError(f"Pilot {pilot.id} was never audited for fidelity.")
            issues = audit.response_payload["review"]["issues"]
            review = {
                "counts": {s: sum(i["severity"] == s for i in issues) for s in SEVERITIES},
                "cost_usd": str(audit.estimated_cost_usd or 0),
                "ai_run_ids": [str(audit.id)],
            }
        check = pilot.summary["difficulty_check"]
        chapter = source.chapters.get(pk=pilot.summary["chapter_id"])
        results.append(
            {
                "chapter_id": str(chapter.id),
                "sequence": chapter.sequence,
                "title": chapter.title,
                "pilot_id": str(pilot.id),
                "judge_estimate": check["cefr_estimate"],
                "judge_max_level": check["max_level"],
                "judge_lowest_level": lowest_reading(check),
                "difficulty_ok": holds(check, target_level),
                "material": review["counts"]["material"],
                "minor": review["counts"]["minor"],
                "uncertain": review["counts"]["uncertain"],
                "fidelity_ok": _faithful(review),
                "cost_usd": str(
                    (pilot.ai_runs.get(pk=pilot.summary["ai_run_id"]).estimated_cost_usd or 0)
                    + Decimal(check["cost_usd"])
                    + Decimal(review["cost_usd"])
                ),
            }
        )
    results.sort(key=lambda r: r["sequence"])
    reasons = _probe_reasons(results, target_level)
    run, created = PipelineRun.objects.get_or_create(
        idempotency_key=(
            f"{source.id}:floor-probe:{target_level.lower()}:backfill:"
            f"{digest([spec, [r['pilot_id'] for r in results]])}"
        ),
        defaults={
            "edition": source,
            "stage": PipelineRun.Stage.ADAPT,
            "processor_version": PROBE_VERSION,
            "input_hash": digest([spec, [r["pilot_id"] for r in results]]),
            "status": PipelineRun.Status.SUCCEEDED,
            "progress": 100,
            "started_at": timezone.now(),
            "finished_at": timezone.now(),
            "summary": {
                "target_level": target_level,
                "spec": spec,
                "backfilled": True,
                "chapters": [
                    {"id": r["chapter_id"], "sequence": r["sequence"], "title": r["title"]}
                    for r in results
                ],
                "results": results,
                "verdict": "failed" if reasons else "passed",
                "reasons": reasons,
                "cost_usd": str(sum(Decimal(r["cost_usd"]) for r in results)),
            },
        },
    )
    if created:
        refresh_adaptation_floor(source.work)
    return run


def _probe_reasons(results: list[dict], level: str) -> list[str]:
    """Why the sampled chapters close the level, or nothing when they leave it open.

    Chapters one level above the target are let through up to the share a finished book may
    have (``_allowed_above``): none of three, one of five.
    """

    def name(r):
        return r["title"] or f"chapter {r['sequence']}"

    above = [r for r in results if not r["difficulty_ok"]]
    if len(above) <= _allowed_above(results) and all(_above(r, level) == 1 for r in above):
        above = []
    reasons = [
        f"{name(r)} judged {r.get('judge_lowest_level') or r['judge_max_level']}" for r in above
    ]
    reasons += [
        f"{name(r)}: {r['material']} material fidelity finding(s)"
        for r in results
        if not r["fidelity_ok"]
    ]
    return reasons
