"""Worker-side, bounded blind assessment of a saved adaptation pilot."""

import json
import threading
from contextlib import contextmanager
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.db import connection
from django.db.models import Q
from django.utils import timezone

from almonium_studio.ai import gateway
from almonium_studio.ai.chapter_analysis import (
    FREQUENCY_NOTE,
    FREQUENCY_PROMPT_VERSION,
    LOCALIZED_FREQUENCY_PROMPT_VERSION,
    LOCALIZED_WORDING_PROMPT_VERSION,
    WORDING_NOTE,
    WORDING_PROMPT_VERSION,
    ChapterAnalysis,
)
from almonium_studio.ai.cli_calls import AllowanceUsedUp, NetworkDown
from almonium_studio.ai.output_language import validate_analysis_language
from almonium_studio.ai.pricing import has_price, seat_prices
from almonium_studio.ai.seats import Seat
from almonium_studio.catalog.models import AIRun, PipelineRun
from almonium_studio.difficulty.chapter_analysis import (
    CitationRejected,
    LanguageRejected,
    ReadingBusy,
    _attempt,
    _configuration,
    _hash,
    analysis_spec,
    judged_blocks,
    snapshot,
    spec_identity,
    window_parts,
)
from almonium_studio.difficulty.chapter_projections import LEVELS, percentile
from almonium_studio.jobs.causes import ALREADY_RUNNING
from almonium_studio.levels.adaptation import PILOT_VERSIONS

# A reading is marked as alive every minute while its judge works (``_kept_alive``), so one
# nobody has marked for this long was left by a worker that died, and is taken up again. It is
# shorter than the ten minutes a whole reading of a book waits before another worker may take
# it over (chapter_analysis.LEASE_DURATION), so that worker finds every chapter free. Until
# 24 December 2026 a reading was not marked and counted as abandoned after 45 minutes: a worker
# killed by a release left two chapters "running", the reading of Os Maias was taken up twice
# within that time, failed twice on them, and the book was held.
ALIVE_EVERY_SECONDS = 60
ABANDONED = timedelta(minutes=5)

# The name a window's reading is filed under since 24 December 2026 (``window_hash``). Until
# then it was filed under the whole chapter's text, so one corrected paragraph had both judges
# read every window of the chapter again, those that had not changed and had passed among them.
WINDOW_READING = "window-reading-v1"


# The models whose answers no longer count, by name. It is empty, and a name is put here only
# by a decision that a model judged wrongly: an answer is paid for once and stands for as long
# as its text and the way the judge was asked are what they were. Until 25 December 2026 the
# model's name was part of what an answer was found by, so moving the judges to their next
# versions (Opus 5.5 to 5.6, GPT 6.1 sol to 6.2 sol, 22 December) left 20,753 answers on
# production unfound: 1,408 of the 2,217 chapters of its 88 originals kept for readers, and 443
# of the 815 of its 34 levels, had both judges' answers for the text as it read and would have
# been read again. Where both generations had read the same text the chapter's level was the
# same in 74 of 82 originals and 126 of 138 levels, and one level apart in the rest.
DISCARDED_JUDGE_MODELS: frozenset[str] = frozenset()


def stands_for(read: dict | None, asked: dict) -> bool:
    """Whether an answer made as ``read`` is the answer of the judge now asked as ``asked``.

    The judge is who answers (the provider) and how it is told to read: the prompt, its
    version, the windows. The model is the version of the judge that was in the seat that day,
    and an earlier one's answer stands, unless its name is in ``DISCARDED_JUDGE_MODELS``.
    """

    if not isinstance(read, dict):
        return False
    read, asked = spec_identity(read), spec_identity(asked)
    if read.get("model") in DISCARDED_JUDGE_MODELS:
        return False
    return {**read, "model": None} == {**asked, "model": None}


def judge_specs(language: str, *, wording: bool = True) -> list[dict]:
    """The blind judges of a text, each as the analysis spec it reads with.

    They read with the chapter-analysis rubric. The judges of an adaptation, and of a pilot
    of one, are told to rate the wording alone (``wording``), GPT with a note of its own
    (``FREQUENCY_NOTE``); the judges of an original read by the whole rubric. With no seats
    configured the judge is the chapter-analysis model.
    """

    rubric = base = analysis_spec(language)
    if wording:
        base = _with_note(rubric, WORDING_NOTE, language)
    if not settings.DIFFICULTY_JUDGES:
        return [base]
    specs = []
    for setting in settings.DIFFICULTY_JUDGES.split(","):
        seat = gateway.route(setting)
        if not has_price(seat.model):
            raise ValueError(f"No price is known for {seat.model}; add it to ai/pricing.py")
        judged = (
            _with_note(rubric, FREQUENCY_NOTE, language)
            if wording and seat.model.startswith("gpt-")
            else base
        )
        specs.append(
            {
                **judged,
                "provider": seat.provider,
                "model": seat.model,
                "pricing_per_million": seat_prices(seat.provider, seat.model),
                "reasoning_effort": seat.effort or base["reasoning_effort"],
            }
        )
    return specs


def _with_note(rubric: dict, note: str, language: str) -> dict:
    versions = {
        WORDING_NOTE: (WORDING_PROMPT_VERSION, LOCALIZED_WORDING_PROMPT_VERSION),
        FREQUENCY_NOTE: (FREQUENCY_PROMPT_VERSION, LOCALIZED_FREQUENCY_PROMPT_VERSION),
    }[note]
    return {
        **rubric,
        "prompt_version": versions[0] if language == "en" else versions[1],
        "system_prompt": rubric["system_prompt"] + note,
    }


def stricter_wording(spec: dict) -> dict | None:
    """The same judge under the note GPT read with before ``FREQUENCY_NOTE``, None for others."""

    if not spec["system_prompt"].endswith(FREQUENCY_NOTE):
        return None
    english = spec["prompt_version"] == FREQUENCY_PROMPT_VERSION
    return {
        **spec,
        "prompt_version": WORDING_PROMPT_VERSION if english else LOCALIZED_WORDING_PROMPT_VERSION,
        "system_prompt": spec["system_prompt"].removesuffix(FREQUENCY_NOTE) + WORDING_NOTE,
    }


def judge_readings(*, wording: bool = True) -> int:
    """How often each judge reads a text.

    A judge's single reading wavers at a level's boundary, and every chapter of an adaptation
    has to hold its level, so its judges read ``DIFFICULTY_READINGS`` times. An original's
    level is a label drawn from all its chapters, where a wavering reading is one vote among
    thirty: its judges read once.
    """

    return max(1, settings.DIFFICULTY_READINGS) if settings.DIFFICULTY_JUDGES and wording else 1


def agreed(verdicts: list[dict]) -> bool:
    """Whether more than one judge read the text and all of them at the same level."""

    return len(verdicts) > 1 and len({verdict["max_level"] for verdict in verdicts}) == 1


def lowest_reading(assessment: dict) -> str:
    """The lowest level any judge read a text at; one judge's own assessment has one level."""

    judges = [judge["level"] for judge in assessment.get("judges") or []]
    return min(judges or [assessment["max_level"]], key=LEVELS.index)


def holds(assessment: dict, target: str) -> bool:
    """Whether a text holds its target: one judge reading it at the target, or below, is enough.

    Until 25 December 2026 every judge had to (the strictest decided). The judges are two
    opinions, and one of them alone closed levels the other had passed: Sense and Sensibility's
    B1 was given up after 1,098 calls with 39 of its 50 chapters read B1 by both and the other
    11 read B1 by Claude and B2 by GPT, all three times by ten of them, for sentence shapes
    Claude names too and calls B1. Seventeen of the 39 level trials closed for their level were
    closed on chapters one judge had read at the target. Of 81 chapters on production one judge
    held and the other did not, the two were one level apart in every one.

    The level kept with a text (``max_level``) is still the stricter judge's: this decides
    whether the text passes. What a reader is shown on a chapter of a level is its target
    where the readings reach it (``chapter_projections.shown_level``).
    """

    return LEVELS.index(lowest_reading(assessment)) <= LEVELS.index(target)


def panel_readings(read, specs: list[dict], readings: int, standing=None) -> list[dict]:
    """Each judge's verdict on a text, read no more often than the judges need to agree.

    Every judge reads once. Where their first readings give the same level that is the
    verdict; only where they differ does each read ``readings`` times and its middle reading
    count. Of 48 texts both judges read three times, their first readings agreed on 37, one
    judge never gave two different levels, and stopping at an agreeing first reading would
    have changed one verdict, by a level the adaptation gate already allows a disputed
    chapter. ``read(spec, count)`` reads; ``standing(count)`` gives the verdicts already
    made with ``count`` readings, None where a judge has made none.
    """

    def verdicts(count: int) -> list[dict]:
        have = standing(count) if standing else [None] * len(specs)
        return [made or read(spec, count) for spec, made in zip(specs, have, strict=True)]

    full = standing(readings) if standing else None
    if full and all(full):
        return full
    if readings > 1 and len(specs) > 1:
        first = verdicts(1)
        if agreed(first):
            return first
    return verdicts(readings)


def decisive_runs(verdicts: list[dict]) -> list[str]:
    """The readings that stand for a chapter: the strictest judge's, one AI run per window.

    A judge's verdict lists every run it made, reading by reading; the reading that stands is
    the first whose highest window is the judge's level, as ``judge_text`` kept it.
    """

    decisive = max(verdicts, key=lambda verdict: LEVELS.index(verdict["max_level"]))
    windows = len(decisive["windows"])
    reading = decisive.get("readings", [decisive["max_level"]]).index(decisive["max_level"])
    return decisive["ai_run_ids"][reading * windows : (reading + 1) * windows]


def judge_label(language: str) -> str:
    """The judges by name, as an assessment and a probe record who judged."""

    return " + ".join(spec["model"] for spec in judge_specs(language))


def _middle(levels: list[str]) -> str:
    """The middle reading; of an even number, the higher of the two in the middle."""

    return sorted(levels, key=LEVELS.index)[len(levels) // 2]


@contextmanager
def _kept_alive(run: PipelineRun):
    """Mark a reading as alive every minute while its judge works on it.

    One call can take minutes, and nothing else touches the reading between calls; without the
    mark a slow judge and a dead worker look the same for as long as the slowest call may take.
    """

    done = threading.Event()

    def beat():
        try:
            while not done.wait(ALIVE_EVERY_SECONDS):
                PipelineRun.objects.filter(pk=run.pk, status=PipelineRun.Status.RUNNING).update(
                    updated_at=timezone.now()
                )
        finally:
            # the thread opened its own database connection
            connection.close()

    thread = threading.Thread(target=beat, daemon=True)
    thread.start()
    try:
        yield
    finally:
        done.set()
        thread.join()


def _read(run, window, spec, configuration, prompt, provider, reader_facing=False) -> AIRun:
    """One reading of one window. A rejected answer is asked for once more.

    A judge is rejected when it cites words that are not in the text, or when what it wrote
    for readers is not in the book's language. A panel makes many calls for one book, and one
    bad answer should cost a call, not the whole assessment: on 24 December 2026 a judge
    answered one window of Os Maias with the letter "x" in every field, and the reading of
    51 chapters failed for it.
    """

    try:
        return _attempt(
            run, window, spec, configuration, prompt, provider, reader_facing=reader_facing
        )
    except (CitationRejected, LanguageRejected):
        # only these are asked for again here; a broken call was already tried twice on its
        # way up, and a used-up allowance would refuse the same way
        return _attempt(
            run, window, spec, configuration, prompt, provider, reader_facing=reader_facing
        )


def windows_of(blocks: list[dict], window_bytes: int) -> list[list[dict]]:
    """The blocks in the windows a judge reads them in."""

    return window_parts(blocks, window_bytes)


def window_hash(asked: dict, data: dict, reading: int) -> str:
    """What one reading of one window is filed under: what the judge was asked, and no more.

    A judge is sent one window alone and never the chapter around it, so its answer depends on
    who it is and how it was told to read (``asked``, the spec without its prices), on the
    window's own paragraphs, on the language, and on whether it was told the window is a part
    of something longer (``partial``, which the prompt tells it to mind). The chapter's number,
    the window's place and the number of windows are sent too, but the prompt gives the judge
    nothing to do with them, so they are left out: a window whose paragraphs did not change is
    found again when another part of the chapter did, even when the windows are counted anew.
    A paragraph that grows or shrinks can move where the following windows are cut; those are
    other paragraphs, and are read.

    A later reading is a new call, not the first one's answer, so it carries its number. The
    second reading is the second however many are asked for.
    """

    request = [WINDOW_READING, asked, data["language"], data["partial"], data["blocks"]]
    return _hash(request if reading == 1 else [*request, reading])


def _stored(edition, window: dict, reader_facing: bool) -> AIRun | None:
    """A finished reading of this window already in the ledger, None where there is none.

    It is looked for under the window's own name and under the one it had until 24 December
    2026. Either name says who read and how, so the judge's configuration row, which is another
    one after every price change, is not asked about.

    It is looked for under the edition and under the one it was adapted from: a pilot is judged
    on the source edition, and the chapter written from it is the same text read by the same
    judges. A pilot's judge was not held to the book's language, since nobody reads its prose,
    so a reading from the other edition is used for readers only when its prose passes.
    """

    editions = [edition.id]
    if edition.source_edition_id:
        editions.append(edition.source_edition_id)
    for found in AIRun.objects.filter(
        edition_id__in=editions,
        input_hash__in=[window["hash"], window["legacy_hash"]],
        status=AIRun.Status.SUCCEEDED,
    ).order_by("created_at", "id"):
        if reader_facing and found.edition_id != edition.id:
            try:
                validate_analysis_language(
                    ChapterAnalysis.model_validate_json(
                        json.dumps(found.response_payload.get("analysis"))
                    ),
                    edition.language,
                )
            except ValueError:
                # in another language, or not an analysis as one is kept today: not for readers
                continue
        return found
    return None


def _read_before(key: str, edition, asked: dict) -> dict[str, AIRun]:
    """This judge's finished readings of the earlier texts kept under ``key``, by ``window_hash``.

    The judge's, whichever model was in its seat (``stands_for``): a window an earlier model
    read is found here under the name today's model would file it under.

    A reading made before 24 December 2026 is filed under the whole chapter's text as it was
    then, a name nobody can work out again once a paragraph has changed. Its own request is
    kept with it, so it is found by that: each finished assessment lists its readings in order,
    reading by reading and window by window, which says which reading of a window each one is.
    A reading whose run never finished is in no such list; it is found only under its old name,
    while the chapter's text is what it was.
    """

    numbered: dict[str, int] = {}
    for run in PipelineRun.objects.filter(
        idempotency_key__startswith=f"{key}:",
        edition=edition,
        status=PipelineRun.Status.SUCCEEDED,
    ).order_by("created_at"):
        assessment = run.summary.get("assessment") or {}
        windows = len(assessment.get("windows") or [])
        if not windows or not stands_for(run.summary.get("spec"), asked):
            continue
        for place, run_id in enumerate(assessment.get("ai_run_ids") or []):
            numbered.setdefault(run_id, place // windows + 1)
    found: dict[str, AIRun] = {}
    for made in AIRun.objects.filter(
        id__in=list(numbered), edition=edition, status=AIRun.Status.SUCCEEDED
    ).order_by("created_at", "id"):
        data = made.request_payload.get("window") or {}
        if {"language", "partial", "blocks"} <= data.keys():
            found.setdefault(window_hash(asked, data, numbered[str(made.id)]), made)
    return found


def judge_text(
    *,
    edition,
    key: str,
    seed,
    summary: dict,
    chapter_sequence: int,
    blocks: list[dict],
    spec: dict,
    readings: int,
    provider,
    processor_version: str = "pilot-difficulty-v1",
    reader_facing: bool = False,
) -> dict:
    """One judge's assessment of a text: every window read ``readings`` times.

    ``key`` and ``seed`` name what is judged, a pilot or a chapter of an edition; the run is
    kept under the edition, and a text already judged by this judge is not read again. Nor is
    a window of it: each window's reading is filed under that window's own text
    (``window_hash``), so after a paragraph changes only the windows it is in are asked for.
    ``reader_facing`` holds the judge's prose to the edition's language: a chapter's
    description and recap are shown to readers, a pilot's are not.
    """

    parts = windows_of(blocks, spec["window_bytes"])
    if not parts:
        raise ValueError("No text to assess.")
    plan = snapshot(edition, spec)
    asked = spec_identity(spec)
    # A single reading keeps the identity past assessments were saved under.
    first = _hash([seed, asked, blocks])
    identity = first if readings == 1 else _hash([seed, asked, blocks, readings])
    # readings made while prices were part of the identity stand, at the prices of their day
    legacy = _hash([seed, spec, blocks]) if readings == 1 else _hash([seed, spec, blocks, readings])
    standing = PipelineRun.objects.filter(
        idempotency_key=f"{key}:{legacy}", status=PipelineRun.Status.SUCCEEDED
    ).first()
    if standing is not None:
        return standing.summary["assessment"]
    run, _ = PipelineRun.objects.get_or_create(
        idempotency_key=f"{key}:{identity}",
        defaults={
            "edition": edition,
            "stage": PipelineRun.Stage.ADAPT,
            "processor_version": processor_version,
            "input_hash": plan["hash"],
            "summary": {**summary, "spec": spec},
        },
    )
    if run.status == PipelineRun.Status.SUCCEEDED:
        return run.summary["assessment"]
    # A run that failed or was cancelled starts again against the edition as it stands now:
    # other chapters may have changed since, and its text is the same or it would not be found.
    # So does one left running by a worker that died: nothing has touched it for longer than
    # a reading takes.
    abandoned = Q(status=PipelineRun.Status.RUNNING, updated_at__lt=timezone.now() - ABANDONED)
    if not PipelineRun.objects.filter(
        Q(status__in=[PipelineRun.Status.QUEUED, PipelineRun.Status.FAILED]) | abandoned,
        pk=run.id,
    ).update(
        status=PipelineRun.Status.RUNNING,
        started_at=timezone.now(),
        updated_at=timezone.now(),
        error="",
        input_hash=plan["hash"],
    ):
        raise ReadingBusy(f"Assessment {ALREADY_RUNNING}; inspect its ledger before retrying.")
    run.refresh_from_db()
    try:
        with _kept_alive(run):
            return _judged(
                run,
                edition,
                key,
                spec,
                parts,
                first,
                identity,
                readings,
                chapter_sequence,
                provider,
                reader_facing,
            )
    except Exception as error:
        PipelineRun.objects.filter(pk=run.id).update(
            status=PipelineRun.Status.FAILED,
            finished_at=timezone.now(),
            error=(
                str(error)[:1000]
                if isinstance(error, (AllowanceUsedUp, NetworkDown))
                else "Pilot assessment failed; inspect AI ledger."
            ),
        )
        raise


def _judged(
    run: PipelineRun,
    edition,
    key: str,
    spec: dict,
    parts: list[list[dict]],
    first: str,
    identity: str,
    readings: int,
    chapter_sequence: int,
    provider,
    reader_facing: bool,
) -> dict:
    """The readings themselves, and the assessment they add up to, kept on the run.

    ``first`` and ``identity`` are the whole text's names, one reading and all of them: what a
    window's reading was filed under until 24 December 2026, and is still looked for under.
    """

    configuration, prompt = _configuration(spec)
    if provider is None and spec["provider"] != "openai":
        provider = gateway.provider(Seat(spec["provider"], spec["model"]))
    asked = spec_identity(spec)
    before = None
    taken = []
    for reading in range(1, readings + 1):
        results = []
        for index, part in enumerate(parts, 1):
            data = {
                "language": edition.language,
                "chapter_sequence": chapter_sequence,
                "window": index,
                "window_count": len(parts),
                "partial": len(parts) > 1,
                "blocks": part,
            }
            # A later reading is a new call, not the first one's cached answer. The first
            # is the judge's single reading of this text where it has made one: a judge
            # asked to read three times after disagreeing reads twice more.
            window = {
                "hash": window_hash(asked, data, reading),
                "legacy_hash": _hash([first, data] if reading == 1 else [identity, data, reading]),
                "data": data,
            }
            found = _stored(edition, window, reader_facing)
            if found is None:
                # only now, with a call about to be paid for, are the earlier texts looked at
                if before is None:
                    before = _read_before(key, edition, asked)
                found = before.get(window["hash"])
            results.append(
                found or _read(run, window, spec, configuration, prompt, provider, reader_facing)
            )
        levels = [r.response_payload["analysis"]["cefr_estimate"] for r in results]
        taken.append({"results": results, "max_level": max(levels, key=LEVELS.index)})
    level = _middle([reading["max_level"] for reading in taken])
    # the reading that stands for the judge: the first whose highest window is its level
    kept = next(reading for reading in taken if reading["max_level"] == level)["results"]
    runs = [r for reading in taken for r in reading["results"]]
    assessment = {
        "prompt_version": spec["prompt_version"],
        "model": spec["model"],
        "cefr_estimate": percentile(
            [r.response_payload["analysis"]["cefr_estimate"] for r in kept],
            [sum(len(b["text"].split()) for b in p) for p in parts],
        ),
        "max_level": level,
        "ai_run_ids": [str(r.id) for r in runs],
        "windows": [r.response_payload["analysis"] for r in kept],
        "cost_usd": str(sum(r.estimated_cost_usd or 0 for r in runs)),
        **({"readings": [reading["max_level"] for reading in taken]} if readings > 1 else {}),
    }
    run.summary = {**run.summary, "assessment": assessment}
    run.status = PipelineRun.Status.SUCCEEDED
    run.finished_at = timezone.now()
    run.save(update_fields=["summary", "status", "finished_at", "updated_at"])
    return assessment


def assess_pilot(pilot_id, *, provider=None):
    """Judge a pilot's text blind; the highest of the judges' levels is kept as the pilot's.

    Whether the pilot holds a target is asked of ``holds``: one judge at the target is enough.

    ``provider`` stands in for every judge's own, for tests.
    """

    pilot = PipelineRun.objects.select_related("edition__work").get(pk=pilot_id)
    if pilot.processor_version not in PILOT_VERSIONS or pilot.status != "succeeded":
        raise ValueError("A completed chapter pilot is required.")
    generation = AIRun.objects.get(pk=pilot.summary["ai_run_id"], edition=pilot.edition)
    specs = judge_specs(pilot.edition.language)
    source = generation.request_payload["source"]
    if pilot.summary.get("source_edition_id") != str(pilot.edition_id):
        raise ValueError("Assess standalone pilots, not full-book generation chunks.")
    from almonium_studio.levels.adaptation import digest, source_snapshot

    chapter = pilot.edition.chapters.get(pk=source["chapter_id"])
    if (
        digest(
            source_snapshot(
                chapter, pilot.summary.get("block_ids"), target_level=source["target_level"]
            )
        )
        != pilot.summary["source_hash"]
    ):
        raise ValueError("Pilot source changed; generate a current pilot first.")
    adapted = {b["block_id"]: b for b in generation.response_payload["adaptation"]["blocks"]}
    # No target, author, work title, generation prompt or judge's previous answer is supplied,
    # and the protected verse is left out, as it is from an adaptation's chapters.
    blocks = judged_blocks(
        [
            {"block_id": b["block_id"], "type": b["type"], "text": adapted[b["block_id"]]["text"]}
            for b in source["blocks"]
            if adapted[b["block_id"]]["text"].strip()
        ],
        adaptation=True,
    )
    if not blocks:
        raise ValueError("No pilot text to assess.")
    readings = judge_readings()
    verdicts = panel_readings(
        lambda spec, count: judge_text(
            edition=pilot.edition,
            key=f"{pilot.id}:pilot-difficulty",
            seed=generation.input_hash,
            summary={"pilot_id": str(pilot.id)},
            chapter_sequence=chapter.sequence,
            blocks=blocks,
            spec=spec,
            readings=count,
            provider=provider,
        ),
        specs,
        readings,
    )
    assessment = panel_verdict(verdicts, pilot.edition.language, readings)
    pilot.summary = {**pilot.summary, "difficulty_check": assessment}
    pilot.save(update_fields=["summary", "updated_at"])
    return assessment


def panel_verdict(verdicts: list[dict], language: str, readings: int) -> dict:
    """The panel's assessment: the strictest judge's level and windows, and every judge's level.

    Its level is the label a text carries; whether the text holds a target is ``holds``.
    """

    decisive = max(verdicts, key=lambda verdict: LEVELS.index(verdict["max_level"]))
    return {
        "prompt_version": decisive["prompt_version"],
        "model": judge_label(language),
        "cefr_estimate": decisive["cefr_estimate"],
        "max_level": decisive["max_level"],
        "ai_run_ids": [run_id for verdict in verdicts for run_id in verdict["ai_run_ids"]],
        "windows": decisive["windows"],
        "cost_usd": str(sum((Decimal(verdict["cost_usd"]) for verdict in verdicts), Decimal(0)))
        if len(verdicts) > 1
        else decisive["cost_usd"],
        **(
            {
                "judges": [
                    {
                        "model": verdict["model"],
                        "level": verdict["max_level"],
                        "readings": verdict.get("readings", [verdict["max_level"]]),
                    }
                    for verdict in verdicts
                ]
            }
            if len(verdicts) > 1 or readings > 1
            else {}
        ),
    }
