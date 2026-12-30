"""A production walks a level from probe to verdict; the steps it starts are proven elsewhere."""

from datetime import timedelta
from io import StringIO
from types import SimpleNamespace

import pytest
from django.utils import timezone

from almonium_studio.catalog.models import (
    Chapter,
    Edition,
    PipelineRun,
    ProductionTick,
    QAWarning,
    Work,
)
from almonium_studio.productions.only_started import only_started, set_only_started
from almonium_studio.productions.production import VERSION, advance, backed, queue_production
from almonium_studio.publishing.publication import RIGHTS_UNCHECKED, RightsVerdict

pytestmark = pytest.mark.django_db
STUDIO = "almonium_studio"


class World:
    """What the steps a production starts would report, set by each test."""

    def __init__(self, source):
        self.source = source
        self.analysis = {}  # edition id -> projection state
        self.analysis_runs = {}  # edition id -> the analysis run, where one is under way
        self.ladder = {"B2": "untried", "B1": "untried"}
        self.above = []  # chapters the judges read above the target, per reading of the gate
        self.tolerated = []  # of those, the ones the allowance covers, per reading of the gate
        self.long = set()  # chapters too long to be written again whole
        self.dropped = []  # (edition slug, level, reason) of the levels the production dropped
        self.audit = "none"
        self.audit_touched = timezone.now()
        self.findings = []
        self.reached = True
        self.rights = RightsVerdict("FREE", "Free in UA and DE since 1922.", 1922, ["UA", "DE"])
        self.calls = []

    def edition_for(self, level):
        edition = Edition.objects.create(
            work=self.source.work,
            source_edition=self.source,
            slug=f"book-{level.lower()}",
            language="en",
            edition_type=Edition.EditionType.ADAPTATION,
            status=Edition.Status.REVIEW,
        )
        Chapter.objects.create(edition=edition, sequence=1, title="1")
        Chapter.objects.create(edition=edition, sequence=2, title="2")
        return edition


@pytest.fixture
def world(monkeypatch):
    work = Work.objects.create(slug="book", title="A book", author="Author")
    source = Edition.objects.create(
        work=work, slug="book-en", language="en", status=Edition.Status.READY, cefr_level="C1"
    )
    Chapter.objects.create(edition=source, sequence=1, title="1")
    Chapter.objects.create(edition=source, sequence=2, title="2")
    world = World(source)
    world.analysis[str(source.id)] = "complete"

    def patch(name, value):
        monkeypatch.setattr(f"{STUDIO}.{name}", value)

    patch("productions.tasks.produce_edition.delay", lambda run_id: world.calls.append("tick"))
    # the plans' meters are read by starting their programs, five seconds a reading
    patch("ai.codex_provider.codex_meter", lambda **kwargs: None)
    patch("ai.claude_code_provider.claude_meter", lambda **kwargs: None)
    patch("publishing.publication.check_rights", lambda edition: world.rights)
    patch(
        "difficulty.chapter_analysis.analysis_context",
        lambda edition: {
            "projection_state": world.analysis.get(str(edition.id), "pending"),
            "chapter_analysis_run": world.analysis_runs.get(str(edition.id)),
        },
    )

    def queue_analysis(edition_id):
        world.calls.append("analysis")
        world.analysis[str(edition_id)] = "complete"

    patch("difficulty.chapter_analysis.queue_analysis", queue_analysis)
    patch(
        "levels.adaptation_floor.ladder",
        lambda edition: [
            {"level": level, "state": state, "can_probe": state == "untried", "note": "it says"}
            for level, state in world.ladder.items()
        ],
    )

    def queue_probe(source_id, level):
        world.calls.append(f"probe {level}")
        world.ladder[level] = "probe_passed"

    patch("levels.adaptation_floor.queue_probe", queue_probe)

    def queue_book(source_id, *, target_level):
        world.calls.append(f"book {target_level}")
        edition = world.edition_for(target_level)
        return PipelineRun.objects.create(
            edition=edition,
            stage=PipelineRun.Stage.ADAPT,
            processor_version="b2-book-v1",
            input_hash="",
            idempotency_key=f"book-{target_level}",
            status=PipelineRun.Status.SUCCEEDED,
        )

    patch("levels.book_adaptation.queue_book", queue_book)

    def quality(edition, analysis=None):
        above = world.above.pop(0) if world.above else []
        tolerated = world.tolerated.pop(0) if world.tolerated else []
        return {
            "adaptation_target": "B2",
            "adaptation_blocker": "Target not achieved." if above and not tolerated else "",
            "adaptation_above_chapters": above,
            "adaptation_tolerated_chapters": tolerated,
        }

    patch("levels.adaptation_quality.adaptation_quality", quality)
    patch(
        "levels.adaptation_floor.record_unreached",
        lambda source, level, reason, production=None: world.dropped.append((level, reason)),
    )
    patch("levels.adaptation_floor.refresh_adaptation_floor", lambda work: work)
    patch(
        "storage.purge.purge_edition",
        lambda edition, **kwargs: world.calls.append(f"purge {edition.slug}") or edition.delete(),
    )
    patch("levels.adaptation_quality.adaptation_target", lambda edition: "B2")

    def changed(edition, what):
        # a change of text leaves the judges' reading of the edition out of date
        world.calls.append(what)
        world.analysis[str(edition.id)] = "stale"

    patch(
        "levels.adaptation_wording.spot_fix_chapter",
        lambda edition, chapter: (
            changed(edition, f"paragraphs {chapter.sequence}") or {"changed": 1, "skipped": []}
        ),
    )
    patch(
        "levels.adaptation_wording.revise_chapter",
        lambda edition, chapter, verdict: (
            changed(edition, f"chapter {chapter.sequence}") or {"applied": True}
        ),
    )
    patch("levels.adaptation.fits_one_pilot", lambda chapter: chapter.sequence not in world.long)
    patch("levels.adaptation_wording.check_chapter", lambda edition, chapter: {"max_level": "C1"})
    patch(
        "levels.fidelity_audit.audit_context",
        lambda edition: {
            "fidelity_audit_state": world.audit,
            "fidelity_audit_run": SimpleNamespace(
                status=PipelineRun.Status.RUNNING, updated_at=world.audit_touched
            ),
        },
    )

    def queue_audit(edition_id):
        world.calls.append("audit")
        world.audit = "current"

    patch("levels.fidelity_audit.queue_edition_audit", queue_audit)
    patch("levels.fidelity_audit.open_findings", lambda edition: list(world.findings))

    def repair(edition, chapter, findings):
        changed(edition, f"repair {chapter.sequence} {[f.id for f in findings]}")
        world.findings = [f for f in world.findings if f not in findings]
        world.audit = "stale"
        return {"changed": len(findings), "skipped": []}

    patch("levels.adaptation_wording.repair_chapter", repair)

    def apply(*, edition, reviewer, severities, only, carry):
        changed(edition, f"apply {len(only)} carry={carry} by={reviewer}")
        world.findings = [f for f in world.findings if f.id not in only]
        world.audit = "stale"
        return len(only)

    patch("catalog.findings.apply_fidelity_findings", apply)
    patch(
        "levels.adaptation_floor.edition_gates",
        lambda edition: {
            "reached": world.reached,
            "difficulty_note": "",
            "fidelity_ok": world.reached,
            "fidelity_state": world.audit,
            "fidelity_open_findings": 0 if world.reached else 2,
        },
    )
    patch("levels.adaptation_floor.refresh_adaptation_floor", lambda work: work)
    return world


def finding(pk, *, backed_by_both, can_apply=True, code="fidelity_material", block=None):
    evidence = {"raised_by": ["a", "b"] if backed_by_both else ["a"]}
    return SimpleNamespace(
        id=pk,
        can_apply=can_apply,
        writes_a_correction=can_apply,
        suggested_text="better" if can_apply else "",
        evidence=evidence,
        code=code,
        stable_block_id=f"c1.p{pk}",
        block=block or SimpleNamespace(chapter_id=None),
    )


def run_to_the_end(run, limit=60):
    for _ in range(limit):
        if advance(run.id):
            break
    run.refresh_from_db()
    return run


def test_a_level_is_carried_from_its_probe_to_a_signed_off_edition(world):
    run = run_to_the_end(queue_production(world.source.id, ["B2"]))

    assert world.calls == ["probe B2", "book B2", "analysis", "audit"]
    assert run.status == "succeeded"
    assert run.summary["outcomes"]["B2"]["outcome"] == "ready"
    # signed off as the gates stand, with no person recorded
    edition = Edition.objects.get(slug="book-b2")
    assert edition.status == Edition.Status.READY
    decision = edition.review_decisions.get()
    assert decision.reviewer is None and "No person reviewed" in decision.notes


def test_a_free_work_is_produced_with_the_verdict_kept(world):
    run = run_to_the_end(queue_production(world.source.id, ["B2"]))

    assert run.status == "succeeded"
    assert run.summary["rights"]["status"] == "FREE"
    assert run.summary["log"][0]["step"] == "rights"
    assert run.summary["log"][0]["note"] == "Rights: free in UA, DE. Free in UA and DE since 1922."


def test_a_protected_work_is_held_before_anything_is_spent_on_it(world):
    reason = "Under copyright in UA and DE until the end of 2046 (by the catalogue's dates)."
    world.rights = RightsVerdict("PROTECTED", reason, 2047, ["UA", "DE"])
    world.analysis[str(world.source.id)] = "pending"

    run = run_to_the_end(queue_production(world.source.id, ["B2", "B1"], languages=["uk"]))

    assert world.calls == []
    assert run.status == "failed"
    assert run.summary["rights"]["status"] == "PROTECTED"
    assert run.summary["outcomes"] == {
        # a verdict on the book: no circumstance holds it, so nothing starts it again
        "B2": {"outcome": "held", "reasons": [f"Not prepared: {reason}"], "causes": []},
        "B1": {"outcome": "not attempted", "reasons": ["B2 was held: the book is not prepared."]},
        "uk": {"outcome": "not attempted", "reasons": ["B2 was held: the book is not prepared."]},
    }
    assert reason in run.error


@pytest.mark.parametrize(
    ("status", "note"),
    [
        ("UNKNOWN", "Rights unknown, going ahead: No death year for the author."),
        (
            RIGHTS_UNCHECKED,
            "Rights not checked, going ahead (publication is checked again): "
            "No death year for the author.",
        ),
    ],
)
def test_an_unsettled_or_unchecked_verdict_goes_ahead_with_its_reason_logged(world, status, note):
    world.rights = RightsVerdict(status, "No death year for the author.")

    run = run_to_the_end(queue_production(world.source.id, ["B2"]))

    assert run.status == "succeeded"
    assert run.summary["rights"]["status"] == status
    assert run.summary["log"][0]["note"] == note


def test_the_adaptations_own_review_items_are_closed_and_another_kind_holds_the_book(world):
    world.audit = "running"
    run = queue_production(world.source.id, ["B2"])
    assert not advance(run.id)  # the probe is running
    assert not advance(run.id)  # written, read by the judges, and now with the auditors
    world.audit = "current"
    edition = Edition.objects.get(slug="book-b2")
    QAWarning.objects.create(
        edition=edition, code="adaptation_fidelity_review", severity="warning", message="Read it."
    )
    ours = QAWarning.objects.get(edition=edition)

    assert run_to_the_end(run).status == "succeeded"
    ours.refresh_from_db()
    assert ours.resolved_at is not None and ours.resolved_by is None

    other = queue_production(world.source.id, ["B2"])
    world.ladder["B2"] = "generated"
    edition.status = Edition.Status.REVIEW
    edition.save()
    QAWarning.objects.create(
        edition=edition, code="unsupported_markup", severity="warning", message="Look."
    )

    other = run_to_the_end(other)

    assert other.status == "failed"
    assert "another kind are open: unsupported_markup" in other.error


def test_a_failed_probe_is_a_verdict_the_level_and_the_ones_below_are_not_reached(world):
    world.ladder["B2"] = "probe_failed"

    run = run_to_the_end(queue_production(world.source.id, ["B1", "B2"]))

    assert run.summary["levels"] == ["B2", "B1"]  # down the ladder, whatever order was asked
    # nobody is asked to read what the probe showed: the production finishes with its verdict
    assert run.status == "succeeded" and run.error == ""
    assert run.summary["outcomes"]["B2"] == {
        "outcome": "not reached",
        "reasons": ["The B2 probe failed: it says"],
    }
    assert run.summary["outcomes"]["B1"] == {
        "outcome": "not reached",
        "reasons": ["B2, the level above, was not reached."],
    }
    assert "book B2" not in world.calls


def test_a_level_the_ladder_remembers_as_not_reached_is_not_tried_again(world):
    world.ladder["B2"] = "not_reached"

    run = run_to_the_end(queue_production(world.source.id, ["B2"]))

    assert run.status == "succeeded"
    assert run.summary["outcomes"]["B2"]["reasons"] == [
        "B2 was tried before and not reached: it says"
    ]
    assert "probe B2" not in world.calls


def test_a_chapter_above_the_target_has_every_try_then_the_level_is_kept_unpublished(world):
    world.above = [[2]] * 6

    run = run_to_the_end(queue_production(world.source.id, ["B2", "B1"]))

    assert [call for call in world.calls if call.startswith(("paragraphs", "chapter"))] == [
        "paragraphs 2",
        "chapter 2",
        *["paragraphs 2"] * 3,
    ]
    # every change sends the edition back to the judges before anything else looks at it
    assert world.calls.count("analysis") == 6
    # the book does not come down to B2: the ladder remembers it and B1 is not tried
    assert run.status == "succeeded"
    reason = (
        "Chapter(s) 2 still read above B2 after their cited paragraphs were rewritten "
        "(chapter 2 4 time(s) and whole)."
    )
    kept = f"{reason} The text is kept, unpublished: book-b2."
    assert run.summary["outcomes"]["B2"] == {"outcome": "not reached", "reasons": [kept]}
    assert world.dropped == [("B2", reason)]
    # what was paid for stays, out of readers' sight
    edition = Edition.objects.get(slug="book-b2")
    assert edition.status == Edition.Status.REVIEW and edition.chapters.count() == 2
    assert not any(call.startswith("purge") for call in world.calls)
    assert run.summary["outcomes"]["B1"]["outcome"] == "not reached"
    assert "probe B1" not in world.calls


def test_a_few_chapters_one_level_above_are_rewritten_then_labelled_within_the_allowance(world):
    # Dubliners' B1: one chapter of sixteen read B2 by both judges after every rewrite
    world.above = [[2]] * 6
    world.tolerated = [[]] * 5 + [[2]]

    run = run_to_the_end(queue_production(world.source.id, ["B2"]))

    assert [call for call in world.calls if call.startswith(("paragraphs", "chapter"))] == [
        "paragraphs 2",
        "chapter 2",
        *["paragraphs 2"] * 3,
    ]
    assert run.status == "succeeded"
    assert run.summary["outcomes"]["B2"]["outcome"] == "ready"
    notes = [entry["note"] for entry in run.summary["log"]]
    assert any(
        "Chapter(s) 2 read one level above B2" in note and "within the allowance" in note
        for note in notes
    )
    assert world.dropped == []


def test_corrections_both_models_stand_behind_are_written_in_and_the_audit_reads_again(world):
    world.findings = [finding(1, backed_by_both=True), finding(2, backed_by_both=False)]

    run = run_to_the_end(queue_production(world.source.id, ["B2"]))

    assert "apply 1 carry=False by=None" in world.calls
    # the audit was stale after the corrections and ran again; the lone finding stays open
    assert world.calls.count("audit") == 2
    assert [f.id for f in world.findings] == [2]
    assert run.status == "succeeded"


def test_an_edition_whose_gates_do_not_pass_is_held_with_what_stands_in_the_way(world):
    world.reached = False

    run = run_to_the_end(queue_production(world.source.id, ["B2"]))

    assert run.status == "failed"
    assert "2 material finding(s) open that could not be corrected automatically" in run.error
    assert Edition.objects.get(slug="book-b2").status == Edition.Status.REVIEW


def _left_running(edition, version, minutes_ago, **summary):
    """A job still marked running that nothing has touched since its worker stopped."""

    job = PipelineRun.objects.create(
        edition=edition,
        stage=PipelineRun.Stage.ADAPT,
        processor_version=version,
        input_hash="",
        idempotency_key=f"left-{version}",
        status=PipelineRun.Status.RUNNING,
        summary=summary,
    )
    PipelineRun.objects.filter(pk=job.pk).update(
        updated_at=timezone.now() - timedelta(minutes=minutes_ago)
    )
    return job


@pytest.mark.parametrize("minutes_ago, taken_up", [(5, False), (40, True)])
def test_a_probe_its_worker_left_is_started_again_and_counts_nothing(world, minutes_ago, taken_up):
    """A probe marked running is returned as it is by ``queue_probe``, so the step closes it."""

    world.ladder["B2"] = "probing"
    probe = _left_running(world.source, "floor-probe-v1", minutes_ago, target_level="B2")
    run = queue_production(world.source.id, ["B2"])

    assert not advance(run.id)

    probe.refresh_from_db()
    run.refresh_from_db()
    assert (probe.status == "failed" and "Left behind" in probe.error) == taken_up
    assert world.calls.count("probe B2") == taken_up
    assert run.summary["starts"] == {}
    assert run.summary.get("interruptions", {}) == ({"probe B2": 1} if taken_up else {})


def test_a_level_whose_writing_was_left_by_its_worker_is_started_again(world):
    """A writing marked running is returned as it is by ``queue_book``, so the step closes it."""

    world.ladder["B2"] = "probe_passed"
    run = queue_production(world.source.id, ["B2"])
    book = _left_running(world.edition_for("B2"), "b2-book-v1", 40)
    run.summary["books"] = {"B2": str(book.id)}
    run.summary["tracks"]["levels"]["step"] = "write"
    run.save()

    advance(run.id)

    book.refresh_from_db()
    run.refresh_from_db()
    assert book.status == "failed" and "Left behind" in book.error
    assert world.calls.count("book B2") == 1
    assert run.summary["interruptions"] == {"book B2": 1} and "book B2" not in run.summary["starts"]


def test_a_level_with_a_passage_no_writer_would_write_is_held_at_once_and_says_so(world):
    from almonium_studio.levels.book_adaptation import UNWRITTEN
    from almonium_studio.productions import production

    said = f"{UNWRITTEN} c3.p3 (Drittes Kapitel): The writer refused the passage."
    book = PipelineRun.objects.create(
        edition=world.source,
        stage="generate",
        processor_version="book-B2",
        status="failed",
        error=said,
    )
    run = queue_production(world.source.id, levels=("B2",))
    state = {**run.summary, "books": {"B2": str(book.id)}, "starts": {"book B2": 1}}

    with pytest.raises(production.Held, match="No writer could write c3.p3"):
        production._write(run, state, "B2")

    # started again by a person, with nothing counted yet, the level is asked for again
    state["starts"] = {}
    production._write(run, state, "B2")
    assert state["books"]["B2"] != str(book.id)


def test_a_step_nobody_finishes_holds_the_book_instead_of_waiting_for_ever(world):
    world.ladder["B2"] = "probing"
    run = queue_production(world.source.id, ["B2"])
    advance(run.id)
    assert not advance(run.id)
    run.refresh_from_db()
    run.summary["tracks"]["levels"]["since"] = (timezone.now() - timedelta(hours=4)).isoformat()
    run.save()

    assert advance(run.id)
    run.refresh_from_db()
    assert run.status == "failed" and "Nothing finished 'probe'" in run.error
    assert run.summary["outcomes"]["B2"]["causes"] == ["timed_out"]
    assert run.summary["held_for"] == ["timed_out"]


def _answer_filed(world, minutes_ago: int):
    """A model's answer filed for the source that long ago."""

    from almonium_studio.catalog.models import AIRun, ModelConfiguration, PromptTemplate

    answer = AIRun.objects.create(
        edition=world.source,
        model_configuration=ModelConfiguration.objects.get_or_create(
            name="judge", defaults={"provider": "codex", "model": "gpt", "purpose": "judging"}
        )[0],
        prompt_template=PromptTemplate.objects.get_or_create(
            name="judging",
            version=1,
            defaults={"purpose": "judging", "system_prompt": "x", "user_template": "y"},
        )[0],
        status=AIRun.Status.SUCCEEDED,
    )
    AIRun.objects.filter(pk=answer.pk).update(
        updated_at=timezone.now() - timedelta(minutes=minutes_ago)
    )


def test_a_step_that_is_still_being_worked_on_is_waited_for(world):
    """The editors' reading of a long book takes more than three hours on a busy server. It
    was held while they read, and asked about again a day later."""

    world.ladder["B2"] = "probing"
    run = queue_production(world.source.id, ["B2"])
    advance(run.id)
    assert not advance(run.id)
    run.refresh_from_db()
    run.summary["tracks"]["levels"]["since"] = (timezone.now() - timedelta(hours=4)).isoformat()
    run.save()
    _answer_filed(world, minutes_ago=5)

    # an answer came in five minutes ago: the step is over its time and is not held
    assert not advance(run.id)

    # nothing has come in for as long as a step may be silent: nobody is working on it
    from almonium_studio.catalog.models import AIRun

    AIRun.objects.update(updated_at=timezone.now() - timedelta(hours=3, minutes=5))
    assert advance(run.id)
    run.refresh_from_db()
    assert run.status == "failed" and "Nothing finished 'probe' in 3:00:00" in run.error


def test_a_step_that_only_looks_busy_is_not_waited_for_longer_than_a_day(world):
    world.ladder["B2"] = "probing"
    run = queue_production(world.source.id, ["B2"])
    advance(run.id)
    assert not advance(run.id)
    run.refresh_from_db()
    run.summary["tracks"]["levels"]["since"] = (timezone.now() - timedelta(hours=25)).isoformat()
    run.save()
    _answer_filed(world, minutes_ago=5)

    assert advance(run.id)
    run.refresh_from_db()
    assert run.status == "failed" and "Nothing finished 'probe' in 1 day" in run.error


def test_a_reading_is_not_started_again_before_it_would_take_itself_over(translating):
    """The reading takes over a run its worker left after 45 minutes of silence. The
    production called it left after 30 and sent it a task every half minute, each counted as
    a start: two used to hold the language, ten do now."""

    world = translating
    run = queue_production(world.source.id, [], languages=["uk"])
    assert not advance(run.id)  # being written
    edition = world.written("uk")
    reading = PipelineRun.objects.create(
        edition=edition,
        stage=PipelineRun.Stage.TRANSLATE,
        processor_version="translation-review-v3",
        input_hash="h",
        idempotency_key="reading-uk",
        status=PipelineRun.Status.RUNNING,
    )
    PipelineRun.objects.filter(pk=reading.pk).update(
        updated_at=timezone.now() - timedelta(minutes=35)
    )

    for _ in range(12):
        assert not advance(run.id)

    run.refresh_from_db()
    assert "review uk" not in run.summary["starts"]
    assert not run.summary.get("interruptions")

    # silent for longer than the reading itself waits: its worker stopped, and it is started
    PipelineRun.objects.filter(pk=reading.pk).update(
        updated_at=timezone.now() - timedelta(minutes=50)
    )
    assert not advance(run.id)
    run.refresh_from_db()
    assert run.summary["interruptions"] == {"review uk": 1}


def test_a_step_whose_job_waits_for_a_worker_is_given_longer(world):
    """Thirty books under way share a few workers (16 November 2026): a queued job is no stall."""

    world.ladder["B2"] = "probing"
    run = queue_production(world.source.id, ["B2"])
    advance(run.id)
    assert not advance(run.id)
    PipelineRun.objects.create(
        edition=world.source,
        stage=PipelineRun.Stage.ADAPT,
        processor_version="pilot-v1",
        input_hash="",
        idempotency_key="queued-behind-other-books",
        status=PipelineRun.Status.QUEUED,
    )
    run.refresh_from_db()
    run.summary["tracks"]["levels"]["since"] = (timezone.now() - timedelta(hours=4)).isoformat()
    run.save()

    assert not advance(run.id)

    run.refresh_from_db()
    run.summary["tracks"]["levels"]["since"] = (timezone.now() - timedelta(hours=13)).isoformat()
    run.save()
    assert advance(run.id)
    run.refresh_from_db()
    assert run.status == "failed" and "Nothing finished 'probe' in 12:00:00" in run.error


def test_a_call_a_step_makes_itself_and_the_plan_refuses_makes_the_book_wait(world, monkeypatch):
    from almonium_studio.ai.cli_calls import AllowanceUsedUp
    from almonium_studio.productions import production

    calls = []

    def refused(run, state, level):
        calls.append(level)
        raise AllowanceUsedUp("You've hit your 5-hour limit · resets 9pm")

    world.ladder["B2"] = "probing"
    run = queue_production(world.source.id, ["B2"])
    advance(run.id)
    monkeypatch.setitem(production.STEPS, "probe", refused)
    for _ in range(5):
        assert not advance(run.id)

    run.refresh_from_db()
    assert run.status == "running"
    # tried once, then left alone until the wait is over; nothing counted against the book
    assert calls == ["B2"]
    assert not any(key.startswith("error:") for key in run.summary["starts"])
    assert "Allowance used up" in run.summary["log"][-1]["note"]

    run.summary["inline_refusals"]["B2"]["at"] = (timezone.now() - timedelta(hours=1)).isoformat()
    run.save()
    advance(run.id)
    assert calls == ["B2", "B2"]


def test_a_paused_book_starts_nothing_and_goes_on_from_where_it_stood(world):
    from almonium_studio.productions.production import pause_book, resume_book

    world.ladder["B2"] = "probing"
    run = queue_production(world.source.id, ["B2"])
    advance(run.id)
    started = list(world.calls)
    pause_book(world.source.id)

    for _ in range(3):
        assert not advance(run.id)
    assert world.calls == started
    run.refresh_from_db()
    assert "paused_at" in run.summary
    assert run.summary["log"][-1]["note"].startswith("Paused")
    # four hours paused are not four hours of the probe's clock
    hours_ago = (timezone.now() - timedelta(hours=4)).isoformat()
    run.summary["paused_at"] = hours_ago
    run.summary["tracks"]["levels"]["since"] = hours_ago
    run.save()

    resume_book(world.source.id)
    assert not advance(run.id)
    run.refresh_from_db()
    assert run.status == "running" and "paused_at" not in run.summary
    assert any(entry["note"].startswith("Resumed") for entry in run.summary["log"])
    assert not advance(run.id)
    run.refresh_from_db()
    assert run.status == "running" and world.calls == started


def test_a_paused_book_held_by_circumstance_is_not_started_again(world):
    from almonium_studio.productions.production import pause_book, requeue_held

    run = queue_production(world.source.id, ["B2"])
    PipelineRun.objects.filter(pk=run.pk).update(
        status=PipelineRun.Status.FAILED,
        error="Left behind: nothing worked on this job for over 2 hours.",
        finished_at=timezone.now() - timedelta(hours=1),
    )
    pause_book(world.source.id)

    assert requeue_held() == []


def test_a_production_under_way_at_the_release_sums_up_the_hold_it_made_before(world):
    """A target held before holds recorded causes is named at the next tick, so the finished
    production says why it is held and is found by what starts held books again."""

    from almonium_studio.productions.production import held

    run = queue_production(world.source.id, ["B2"], languages=["uk"])
    state = run.summary
    # as the release found it: the translation held, by its sentence alone, the level under way
    state["rights"] = {"status": "FREE"}
    state["outcomes"]["uk"] = {
        "outcome": "held",
        "reasons": ["'review uk' was started 2 times and did not finish."],
    }
    state["tracks"]["languages"]["index"] = 1
    PipelineRun.objects.filter(pk=run.pk).update(summary=state, status="running")

    run = run_to_the_end(run)

    assert run.summary["outcomes"]["B2"]["outcome"] == "ready"
    assert run.summary["outcomes"]["uk"]["causes"] == ["restarted"]
    assert run.status == "failed" and run.summary["held_for"] == ["restarted"]
    PipelineRun.objects.filter(pk=run.pk).update(finished_at=timezone.now() - timedelta(hours=1))
    assert held() == [run]


def test_a_step_that_keeps_breaking_holds_the_book_with_what_it_said(world, monkeypatch):
    def broken(edition):
        raise RuntimeError("the judges are away")

    monkeypatch.setattr(f"{STUDIO}.levels.adaptation_floor.ladder", broken)

    run = run_to_the_end(queue_production(world.source.id, ["B2"]))

    assert run.status == "failed" and "the judges are away" in run.error
    assert sum("trying again" in entry["note"] for entry in run.summary["log"]) == 1
    assert run.summary["held_for"] == ["broken"]


def test_a_step_that_broke_and_then_answered_has_nothing_counted_against_it(world, monkeypatch):
    """Breaks are counted in a row: three of them days apart do not hold a level."""

    from almonium_studio.levels import adaptation_floor

    working = adaptation_floor.ladder
    breaks = iter([True, True, True, False] * 3)

    def now_and_then(edition):
        if next(breaks, False):
            raise RuntimeError("the judges are away")
        return working(edition)

    monkeypatch.setattr(f"{STUDIO}.levels.adaptation_floor.ladder", now_and_then)

    run = run_to_the_end(queue_production(world.source.id, ["B2"]))

    assert run.status == "succeeded", run.error
    assert not any(key.startswith("error:") for key in run.summary["starts"])


def test_a_book_held_on_a_step_that_kept_breaking_is_started_again_when_asked(world):
    from almonium_studio.productions.production import BROKEN_HOLD, VERSION, requeue_held

    PipelineRun.objects.create(
        edition=world.source,
        stage=PipelineRun.Stage.ADAPT,
        processor_version=VERSION,
        status=PipelineRun.Status.FAILED,
        input_hash="",
        idempotency_key="broken:production",
        error=f"B2 held: 'settle' {BROKEN_HOLD}: OperationalError: the database was away",
        finished_at=timezone.now() - timedelta(hours=2),
        summary={
            "levels": ["B2"],
            "languages": [],
            "register": "",
            "sign_off": True,
            "held_for": ["broken"],
        },
    )

    assert requeue_held(allowance_only=True) == [] and requeue_held(interrupted_only=True) == []
    (again,) = requeue_held()
    assert again.edition == world.source and again.summary["starts"] == {}


def test_a_translation_whose_check_kept_breaking_is_not_checked_again_by_the_timer(world):
    from almonium_studio.productions.production import BROKEN_HOLD, VERSION, _answered

    def checked(reason, cause):
        outcome = {"outcome": "held", "reasons": [reason], "causes": [cause]}
        return PipelineRun(
            processor_version=VERSION,
            finished_at=timezone.now() - timedelta(days=3),
            summary={"outcomes": {"uk": outcome}},
        )

    assert _answered(checked(f"'corrections' {BROKEN_HOLD}: KeyError: 'fix'", "broken"), "uk")
    stopped = "'review uk' was started 2 times and did not finish."
    assert not _answered(checked(stopped, "restarted"), "uk")
    # the cause decides, whatever the sentence says
    assert _answered(checked(stopped, "broken"), "uk")


def test_a_held_book_that_cannot_be_started_again_does_not_keep_the_others_held(world, caplog):
    """One book that could not be started stopped the pass at itself."""

    from almonium_studio.productions.production import VERSION, requeue_held

    def held(slug, summary, light=False):
        work = Work.objects.create(slug=f"held-{slug}", title=slug, author="Author")
        edition = Edition.objects.create(work=work, slug=f"held-{slug}-en", language="en")
        PipelineRun.objects.create(
            edition=edition,
            stage=PipelineRun.Stage.ADAPT,
            processor_version=VERSION,
            status=PipelineRun.Status.FAILED,
            input_hash="",
            idempotency_key=f"{slug}:production",
            error="Left behind: nothing worked on this job for over 2 hours.",
            finished_at=timezone.now() - timedelta(hours=2),
            summary={"register": "", "sign_off": True, **summary},
        )
        if light:
            # the source as another Studio sent it: to be read, with no working copy here
            Edition.objects.filter(pk=edition.pk).update(reader_supplements={}, working_copy=False)
        return edition

    # a level is made from a reading copy as from any other source
    held("light", {"levels": ["B2"], "languages": []}, light=True)
    # one that asks for the source's own language cannot be started at all
    held("same", {"levels": [], "languages": ["en"]})
    read_only = held(
        "read", {"levels": [], "languages": ["uk"], "origin": "translation"}, light=True
    )
    translation = Edition.objects.create(
        work=read_only.work,
        source_edition=read_only,
        slug="held-read-uk",
        language="uk",
        edition_type=Edition.EditionType.MACHINE_TRANSLATION,
    )
    translation.blocks.create(
        chapter=Chapter.objects.create(edition=translation, sequence=1, title="1"),
        sequence=1,
        block_id="c1.p1",
        block_type="paragraph",
        text="Текст.",
    )
    run = read_only.pipeline_runs.get()
    run.summary["editions"] = {"uk": str(translation.id)}
    run.save(update_fields=["summary"])
    held("whole", {"levels": ["B2"], "languages": []})

    with caplog.at_level("ERROR"):
        started = requeue_held()

    assert sorted(run.edition.slug for run in started) == [
        "held-light-en",
        "held-read-en",
        "held-whole-en",
    ]
    again = read_only.pipeline_runs.exclude(pk=run.pk).get()
    assert again.summary["origin"] == "translation"
    assert again.summary["editions"] == {"uk": str(translation.id)}
    assert "held-same-en could not be started again" in caplog.text
    assert "another language than the source's" in caplog.text


def _reading_copy(source, chapters):
    """The source as another Studio published it: its text and what its readers are shown."""

    shown = {"chapters": chapters, "provisional_level": False}
    Edition.objects.filter(pk=source.pk).update(reader_supplements=shown, working_copy=False)
    return shown


def test_a_level_is_made_from_a_reading_copy_and_the_copy_stays_as_it_was_published(world):
    shown = _reading_copy(world.source, [{"id": "1", "analysisStatus": "complete"}])
    # nothing here has read the source: a full copy would be sent to the judges first
    world.analysis[str(world.source.id)] = "pending"

    run = run_to_the_end(queue_production(world.source.id, ["B2"]))

    assert world.calls == ["probe B2", "book B2", "analysis", "audit"]
    assert run.status == "succeeded"
    assert run.summary["outcomes"]["B2"]["outcome"] == "ready"
    assert any("reading copy" in row["note"] for row in run.summary["log"])
    world.source.refresh_from_db()
    assert world.source.reader_supplements == shown


def test_a_reading_copy_with_a_chapter_nobody_has_read_still_gives_a_level(world):
    # a preface put back after the book was published, and a chapter corrected since
    shown = _reading_copy(
        world.source,
        [
            {"id": "0", "analysisStatus": "pending"},
            {"id": "1", "analysisStatus": "complete"},
            {"id": "2", "analysisStatus": "stale"},
        ],
    )
    world.analysis[str(world.source.id)] = "pending"

    run = run_to_the_end(queue_production(world.source.id, ["B2"]))

    assert world.calls == ["probe B2", "book B2", "analysis", "audit"]
    assert run.summary["outcomes"]["B2"]["outcome"] == "ready"
    world.source.refresh_from_db()
    assert world.source.reader_supplements == shown


@pytest.mark.parametrize("provisional", [False, True])
def test_a_reading_copy_that_came_without_its_level_holds_the_level(world, provisional):
    shown = _reading_copy(world.source, [{"id": "1", "analysisStatus": "complete"}])
    if provisional:
        # published before anybody judged it: the level it shows is a guess
        shown["provisional_level"] = True
        Edition.objects.filter(pk=world.source.pk).update(reader_supplements=shown)
    else:
        Edition.objects.filter(pk=world.source.pk).update(cefr_level=None)

    run = run_to_the_end(queue_production(world.source.id, ["B2"]))

    assert world.calls == []
    assert run.summary["outcomes"]["B2"]["outcome"] == "held"
    assert "without its level" in run.summary["outcomes"]["B2"]["reasons"][0]


def test_a_level_from_an_edition_that_stands_alone_is_held_before_anything_is_bought(world):
    # a translation somebody else made, taken in by itself: nothing lines it up with the original
    Edition.objects.filter(pk=world.source.pk).update(parallel_role=Edition.ParallelRole.STANDALONE)

    run = run_to_the_end(queue_production(world.source.id, ["B2"]))

    assert world.calls == []
    assert run.summary["outcomes"]["B2"]["outcome"] == "held"
    assert "not lined up paragraph by paragraph" in run.summary["outcomes"]["B2"]["reasons"][0]


def test_a_level_kept_only_for_its_readers_is_taken_as_done_and_the_one_below_is_made(world):
    # B2 was made, judged and published elsewhere; here it is a reading copy
    served = world.edition_for("B2")
    shown = _reading_copy(served, [{"id": "1", "analysisStatus": "complete"}])
    Edition.objects.filter(pk=served.pk).update(status=Edition.Status.PUBLISHED)
    world.ladder["B2"] = "reached"
    world.analysis[str(served.id)] = "pending"

    run = run_to_the_end(queue_production(world.source.id, ["B2", "B1"]))

    assert world.calls == ["probe B1", "book B1", "analysis", "audit"]
    assert run.status == "succeeded"
    assert run.summary["outcomes"]["B2"]["outcome"] == "not needed"
    assert "served as it is" in run.summary["outcomes"]["B2"]["note"]
    assert run.summary["outcomes"]["B1"]["outcome"] == "ready"
    served.refresh_from_db()
    assert served.reader_supplements == shown and served.status == Edition.Status.PUBLISHED


def test_a_reading_copy_of_a_level_that_was_never_published_is_held(world):
    kept = world.edition_for("B2")
    _reading_copy(kept, [{"id": "1", "analysisStatus": "complete"}])
    world.ladder["B2"] = "generated"

    run = run_to_the_end(queue_production(world.source.id, ["B2"]))

    assert world.calls == []
    assert run.summary["outcomes"]["B2"]["outcome"] == "held"
    assert "never published" in run.summary["outcomes"]["B2"]["reasons"][0]


def test_what_only_reads_a_reading_copy_leaves_it_and_what_works_on_it_is_refused(world):
    from almonium_studio.catalog.models import AIRun, ModelConfiguration, PromptTemplate

    shown = _reading_copy(world.source, [{"id": "1", "analysisStatus": "complete"}])
    world.source.refresh_from_db()
    model = ModelConfiguration.objects.create(name="a", provider="codex", model="m", purpose="p")
    prompt = PromptTemplate.objects.create(
        name="a", version=1, purpose="p", system_prompt="s", user_template="u"
    )

    # a probe's pilot and its call are filed under the source they read
    pilot = PipelineRun.objects.create(
        edition=world.source, stage=PipelineRun.Stage.ADAPT, idempotency_key="pilot"
    )
    AIRun.objects.create(
        edition=world.source, pipeline_run=pilot, model_configuration=model, prompt_template=prompt
    )
    world.source.refresh_from_db()
    assert world.source.reader_supplements == shown

    # the copy's own readings cannot be made here, by a run or by a call
    with pytest.raises(ValueError, match="working copy"):
        PipelineRun.objects.create(
            edition=world.source, stage=PipelineRun.Stage.CHAPTER_ANALYSIS, idempotency_key="read"
        )
    with pytest.raises(ValueError, match="working copy"):
        AIRun.objects.create(
            edition=world.source, model_configuration=model, prompt_template=prompt
        )
    # nor can a level that is itself a reading copy be written again
    level = world.edition_for("B2")
    _reading_copy(level, [])
    level.refresh_from_db()
    with pytest.raises(ValueError, match="working copy"):
        PipelineRun.objects.create(
            edition=level, stage=PipelineRun.Stage.ADAPT, idempotency_key="rewrite"
        )


def test_one_production_of_a_source_at_a_time(world):
    first = queue_production(world.source.id, ["B2"])

    assert queue_production(world.source.id, ["B1"]).id == first.id
    with pytest.raises(ValueError, match="Choose the levels"):
        queue_production(world.source.id, ["C1"])


def test_a_finding_is_backed_when_more_than_one_model_stands_behind_it():
    assert backed({"raised_by": ["opus", "sol"]})
    assert backed({"raised_by": ["opus"], "second_opinion": {"material": True}})
    assert not backed({"raised_by": ["opus"], "second_opinion": {"material": False}})
    assert not backed({"raised_by": ["sol"]})
    # a translation review: agreement, unless an adjudicator ruled otherwise
    assert backed({"agreement": "both"}) and backed({"agreement": "confirmed"})
    assert not backed({"agreement": "disputed"})
    assert backed({"agreement": "disputed", "adjudication": {"verdict": "new_fix"}})
    assert not backed({"agreement": "confirmed", "adjudication": {"verdict": "keep"}})


def test_the_source_page_shows_where_a_production_is_and_why_a_level_was_held(client, settings):
    from django.contrib.auth import get_user_model
    from django.urls import reverse

    settings.OPENAI_API_KEY = "fake"
    work = Work.objects.create(slug="shown", title="A book", author="Author")
    source = Edition.objects.create(
        work=work, slug="shown-en", language="en", status=Edition.Status.READY, cefr_level="C1"
    )
    PipelineRun.objects.create(
        edition=source,
        stage=PipelineRun.Stage.ADAPT,
        processor_version="production-v1",
        input_hash="",
        idempotency_key="shown",
        status=PipelineRun.Status.FAILED,
        summary={
            "levels": ["B2", "B1"],
            "step": "probe",
            "outcomes": {
                "B2": {"outcome": "ready", "note": "Both gates passed."},
                "B1": {"outcome": "held", "reasons": ["The B1 probe failed: too much is lost."]},
            },
            "log": [
                {"at": "2026-10-05T21:00:00+00:00", "level": "B1", "step": "probe", "note": "x"}
            ],
            "rights": {
                "status": "UNKNOWN",
                "explanation": "No death year for the author.",
                "countries": ["UA", "DE"],
                "catalog_title": "A Book",
                "catalog_author": "Author",
            },
        },
    )
    client.force_login(get_user_model().objects.create_user("staff", is_staff=True))

    page = client.get(reverse("catalog:edition-detail", args=[source.id])).content.decode()

    assert "Production of B2, B1" in page
    assert "B1 held: The B1 probe failed: too much is lost." in page
    assert (
        "Rights in UA, DE: <strong>unknown</strong> · catalogue: A Book by Author"
        " · No death year for the author."
    ) in page


def test_a_job_a_dead_worker_left_running_is_started_again_not_waited_for(world):
    world.audit = "running"
    world.audit_touched = timezone.now() - timedelta(hours=1)

    run = run_to_the_end(queue_production(world.source.id, ["B2"]))

    assert "audit" in world.calls and run.status == "succeeded"


@pytest.fixture
def translating(world, monkeypatch):
    """A world whose translator and editors finish when the test says so."""

    def create(*, source_edition, target_language, register, tier):
        world.calls.append(f"translation {target_language} {tier}")
        return Edition.objects.create(
            work=source_edition.work,
            source_edition=source_edition,
            slug=f"book-{target_language}",
            language=target_language,
            edition_type=Edition.EditionType.MACHINE_TRANSLATION,
            literary_register=register,
            status=Edition.Status.PROCESSING,
        )

    monkeypatch.setattr(f"{STUDIO}.translations.ai_translation.create_parallel_translation", create)
    monkeypatch.setattr(
        f"{STUDIO}.translations.translation_review.review_plan",
        lambda edition, chapters=None: {"hash": "h"},
    )

    def written(language):
        edition = Edition.objects.get(slug=f"book-{language}")
        chapter = Chapter.objects.create(edition=edition, sequence=1, title="1")
        edition.blocks.create(
            chapter=chapter, sequence=1, block_id="c1.p1", block_type="paragraph", text="Текст."
        )
        edition.status = Edition.Status.REVIEW
        edition.save()
        return edition

    def reviewed(edition):
        PipelineRun.objects.create(
            edition=edition,
            stage=PipelineRun.Stage.TRANSLATE,
            processor_version="translation-review-v3",
            input_hash="h",
            idempotency_key=f"review-{edition.slug}",
            status=PipelineRun.Status.SUCCEEDED,
        )

    world.written, world.reviewed = written, reviewed
    return world


def test_a_language_is_translated_read_by_two_editors_corrected_and_signed_off(translating):
    world = translating
    world.findings = [finding(1, backed_by_both=True), finding(2, backed_by_both=False)]
    run = queue_production(world.source.id, [], languages=["UK", "uk"])
    assert run.summary["languages"] == ["uk"]

    assert not advance(run.id)  # being written
    edition = world.written("uk")
    assert not advance(run.id)  # with the editors
    world.reviewed(edition)
    run = run_to_the_end(run)

    assert world.calls == ["translation uk codex", "apply 1 carry=False by=None"]
    assert run.status == "succeeded" and run.summary["outcomes"]["uk"]["outcome"] == "ready"
    edition.refresh_from_db()
    assert edition.status == Edition.Status.READY
    # what one editor raised and the other refused stays open for a person and holds nothing
    assert [f.id for f in world.findings] == [2]


def test_a_translation_with_a_passage_nobody_would_write_is_held_at_once(translating, monkeypatch):
    from almonium_studio.productions import production

    said = "the checks refused chapter 2: No writer could write c2.p3: the writer refused it"
    monkeypatch.setattr(production, "_refused_chapters", lambda writing: said)
    run = queue_production(translating.source.id, [], languages=["uk"])
    state = {**run.summary, "starts": {"translation uk": 1}}
    with pytest.raises(production.Held, match="No writer could write c2.p3"):
        production._translate(run, state, "uk")

    # started again by a person, with nothing counted yet, it is asked for again
    assert production._translate(run, {**state, "starts": {}}, "uk")[0] == "wait"


def test_another_call_of_the_translation_is_not_taken_for_its_writing(translating):
    """The title is asked about while a long book is still being written: no start is counted."""

    from almonium_studio.catalog.models import AIRun, ModelConfiguration, PromptTemplate
    from almonium_studio.productions import production

    world = translating
    run = queue_production(world.source.id, [], languages=["uk"])
    assert not advance(run.id)  # being written
    edition = Edition.objects.get(slug="book-uk")
    model = ModelConfiguration.objects.create(
        name="translator", provider="codex", model="gpt", purpose="translation"
    )

    def call(name, status):
        return AIRun.objects.create(
            edition=edition,
            model_configuration=model,
            prompt_template=PromptTemplate.objects.create(
                name=name, version=1, purpose="translation", system_prompt="x", user_template="y"
            ),
            input_hash="h",
            idempotency_key=name,
            status=status,
        )

    call("literary-block-translation", AIRun.Status.SUBMITTED)
    call("literary-accepted-title", AIRun.Status.SUCCEEDED)

    run.refresh_from_db()
    state = run.summary
    for _ in range(3):
        assert production._translate(run, state, "uk") == (
            "wait",
            "The translation is being written.",
        )
    assert state["starts"] == {"translation uk": 1}


def test_a_translation_the_checks_refused_is_held_with_the_chapter_and_the_reason(translating):
    """One refused chapter refuses the whole translation; the hold says which and why."""

    from almonium_studio.catalog.models import AIRun, ModelConfiguration, PromptTemplate

    world = translating
    run = queue_production(world.source.id, [], languages=["uk"])
    assert not advance(run.id)  # being written
    AIRun.objects.create(
        edition=Edition.objects.get(slug="book-uk"),
        model_configuration=ModelConfiguration.objects.create(
            name="translator", provider="codex", model="gpt", purpose="translation"
        ),
        prompt_template=PromptTemplate.objects.create(
            name="literary-block-translation",
            version=1,
            purpose="translation",
            system_prompt="x",
            user_template="y",
        ),
        input_hash="h",
        idempotency_key="translation-uk",
        status=AIRun.Status.FAILED,
        response_payload={
            "invalid_outputs": {"chapter-97": "Block c97.p39 was copied in the source language"}
        },
    )

    run = run_to_the_end(run)

    assert run.status == "failed"
    assert "'translation uk' was started 2 times and did not finish" in run.error
    assert run.summary["held_for"] == ["restarted"]
    assert "chapter 97: Block c97.p39 was copied in the source language" in run.error


def test_a_translation_a_full_plan_cut_short_waits_and_is_not_counted(translating):
    """The plan refusing a chapter's call says nothing about the book: the language waits and
    is started again, however often that happens."""

    from almonium_studio.catalog.models import AIRun, ModelConfiguration, PromptTemplate

    world = translating
    run = queue_production(world.source.id, [], languages=["uk"])
    assert not advance(run.id)  # being written
    writing = AIRun.objects.create(
        edition=Edition.objects.get(slug="book-uk"),
        model_configuration=ModelConfiguration.objects.create(
            name="translator", provider="codex", model="gpt", purpose="translation"
        ),
        prompt_template=PromptTemplate.objects.create(
            name="translation",
            version=1,
            purpose="translation",
            system_prompt="x",
            user_template="y",
        ),
        input_hash="h",
        idempotency_key="translation-uk",
        status=AIRun.Status.FAILED,
        error="Allowance used up: You've hit your usage limit",
        finished_at=timezone.now(),
    )

    for _ in range(4):
        assert not advance(run.id)
        run.refresh_from_db()
        assert run.status != "failed"
        assert "Allowance used up" in run.summary["log"][-1]["note"]
        # half an hour on the plan refuses again
        seen = run.summary["refusals"]
        run.summary["refusals"] = {
            key: (timezone.now() - timedelta(hours=1)).isoformat() for key in seen
        }
        run.save(update_fields=["summary"])
        assert not advance(run.id)  # started again
        writing.finished_at = timezone.now()
        writing.save(update_fields=["finished_at", "updated_at"])

    run.refresh_from_db()
    assert run.status != "failed" and run.summary["starts"].get("translation uk", 0) <= 1


def test_a_production_started_again_writes_in_the_corrections_of_a_later_reading(translating):
    """A held production carried ``settled`` for the language; the editors then read the text
    again. Their agreed corrections are written in, not taken for ones already settled."""

    world = translating
    world.findings = [finding(1, backed_by_both=True)]
    run = queue_production(world.source.id, [], languages=["uk"], carried={"settled": {"uk": 1}})
    advance(run.id)
    edition = world.written("uk")
    advance(run.id)
    world.reviewed(edition)

    run = run_to_the_end(run)

    assert "apply 1 carry=False by=None" in world.calls
    assert run.status == "succeeded" and run.summary["outcomes"]["uk"]["outcome"] == "ready"


def _unplaceable_translation_finding(world, monkeypatch, *, fixes, changed=1):
    """A serious agreed finding with no replacement on the Ukrainian translation's chapter 1;
    the rewrite either puts it right (the editors raise nothing more) or does not."""

    def repair(edition, chapter, findings):
        world.calls.append(f"rewrite {chapter.sequence} {[f.id for f in findings]}")
        if fixes:
            world.findings = []
        return {"changed": changed, "skipped": []}

    monkeypatch.setattr(f"{STUDIO}.levels.adaptation_wording.repair_translation_chapter", repair)
    run = queue_production(world.source.id, [], languages=["uk"])
    advance(run.id)
    edition = world.written("uk")
    chapter = edition.chapters.get(sequence=1)
    world.findings = [
        finding(
            7, backed_by_both=True, can_apply=False, block=SimpleNamespace(chapter_id=chapter.id)
        )
    ]
    advance(run.id)
    world.reviewed(edition)
    return run


@pytest.mark.parametrize("changed", [1, 0])
def test_a_finding_no_replacement_can_place_has_its_translated_paragraph_rewritten(
    translating, monkeypatch, changed
):
    """With nothing to change the editors read it again all the same: it was put right before."""

    world = translating
    run = run_to_the_end(
        _unplaceable_translation_finding(world, monkeypatch, fixes=True, changed=changed)
    )

    assert world.calls.count("rewrite 1 [7]") == 1
    assert run.status == "succeeded" and run.summary["outcomes"]["uk"]["outcome"] == "ready"
    assert run.summary["repaired"]["uk"] == ["c1.p7"]


@pytest.mark.parametrize(("changed", "rewrites"), [(1, 5), (0, 2)])
def test_a_translated_paragraph_is_rewritten_again_while_that_changes_something(
    translating, monkeypatch, changed, rewrites
):
    """As a level's is: a rewrite can bring a serious finding of its own."""

    world = translating
    run = run_to_the_end(
        _unplaceable_translation_finding(world, monkeypatch, fixes=False, changed=changed)
    )

    assert world.calls.count("rewrite 1 [7]") == rewrites
    assert run.summary["repaired"]["uk"] == ["c1.p7"] * rewrites
    assert run.status == "failed" and "serious finding(s)" in run.error


def test_a_reading_of_rewritten_chapters_has_its_own_starts(translating, monkeypatch):
    """A first reading that needed both its starts leaves the reading after a rewrite its own."""

    world = translating
    monkeypatch.setattr(
        f"{STUDIO}.translations.translation_review.review_plan",
        lambda edition, chapters=None: {"hash": "again" if chapters else "h"},
    )
    run = _unplaceable_translation_finding(world, monkeypatch, fixes=True)
    edition = Edition.objects.get(slug="book-uk")
    edition.blocks.create(
        chapter=edition.chapters.get(sequence=1),
        sequence=7,
        block_id="c1.p7",
        block_type="paragraph",
        text="Переписаний абзац.",
    )
    run.refresh_from_db()
    run.summary["starts"]["review uk"] = 2
    run.save(update_fields=["summary"])

    for _ in range(10):
        assert not advance(run.id)
        run.refresh_from_db()
        if "review uk after 1 rewritten" in run.summary["starts"]:
            break

    assert run.status != "failed"
    assert run.summary["starts"]["review uk after 1 rewritten"] == 1
    PipelineRun.objects.create(
        edition=edition,
        stage=PipelineRun.Stage.TRANSLATE,
        processor_version="translation-review-v3",
        input_hash="again",
        idempotency_key="review-book-uk-again",
        status=PipelineRun.Status.SUCCEEDED,
    )
    run = run_to_the_end(run)
    assert run.status == "succeeded" and run.summary["outcomes"]["uk"]["outcome"] == "ready"


def test_a_serious_finding_both_editors_stand_behind_that_cannot_be_placed_holds_it(translating):
    world = translating
    world.findings = [finding(1, backed_by_both=True, can_apply=False)]
    run = queue_production(world.source.id, [], languages=["uk"])
    advance(run.id)
    edition = world.written("uk")
    advance(run.id)
    world.reviewed(edition)

    run = run_to_the_end(run)

    assert run.status == "failed"
    assert "1 serious finding(s) both editors stand behind could not be corrected" in run.error
    edition.refresh_from_db()
    assert edition.status == Edition.Status.REVIEW


def test_a_level_not_reached_does_not_stop_the_translations(translating):
    world = translating
    world.ladder["B2"] = "probe_failed"
    run = queue_production(world.source.id, ["B2", "B1"], languages=["uk"])
    advance(run.id)
    edition = world.written("uk")
    advance(run.id)
    world.reviewed(edition)

    run = run_to_the_end(run)

    outcomes = {target: o["outcome"] for target, o in run.summary["outcomes"].items()}
    assert outcomes == {"B2": "not reached", "B1": "not reached", "uk": "ready"}
    assert run.status == "succeeded" and run.error == ""


def test_a_level_the_book_already_reads_at_is_not_needed_and_the_rung_below_is_made(world):
    del world.ladder["B2"]  # the book itself is B2: its ladder starts at B1

    run = run_to_the_end(queue_production(world.source.id, ["B2", "B1"]))

    outcomes = {target: o["outcome"] for target, o in run.summary["outcomes"].items()}
    assert outcomes == {"B2": "not needed", "B1": "ready"}
    assert run.status == "succeeded" and "book B1" in world.calls


def test_a_source_the_judges_are_part_way_through_is_waited_for_not_started_again(world):
    source = str(world.source.id)
    # the reading shows "partial" while the judges work; the run is what says they are working
    world.analysis[source] = "partial"
    world.analysis_runs[source] = SimpleNamespace(status="running", updated_at=timezone.now())
    run = queue_production(world.source.id, ["B2"])

    for _ in range(5):
        assert not advance(run.id)

    assert "analysis" not in world.calls
    world.analysis[source] = "complete"
    assert run_to_the_end(run).status == "succeeded"


def test_a_serious_agreed_finding_with_no_replacement_has_its_paragraph_rewritten(world):
    world.audit = "running"
    run = queue_production(world.source.id, ["B2"])
    advance(run.id)  # the probe is running
    advance(run.id)  # written, read, and now with the auditors
    chapter = Chapter.objects.get(edition__slug="book-b2", sequence=1)
    world.audit = "current"
    world.findings = [
        finding(
            7, backed_by_both=True, can_apply=False, block=SimpleNamespace(chapter_id=chapter.id)
        )
    ]
    run = run_to_the_end(run)

    assert any(call.startswith("repair") for call in world.calls)
    assert run.status == "succeeded"
    assert run.summary["repaired"]["B2"] == ["c1.p7"]
    assert chapter.edition.block_revisions.count() == 0  # the fake wrote nothing itself


def settled_with(world, findings, **carried):
    """The book's audit finds ``findings(chapter)``, and the production goes on to its end."""

    world.audit = "running"
    run = queue_production(world.source.id, ["B2"], carried=carried or None)
    advance(run.id)  # the probe is running
    advance(run.id)  # written, read, and now with the auditors
    chapter = Chapter.objects.get(edition__slug="book-b2", sequence=1)
    world.audit = "current"
    world.findings = findings(SimpleNamespace(chapter_id=chapter.id))
    return run_to_the_end(run)


def test_one_round_writes_in_corrections_and_rewrites_the_other_paragraphs(world):
    """The Great Gatsby's B1 used all its rounds on corrections and was held on 37 paragraphs
    nobody had rewritten."""

    run = settled_with(
        world,
        lambda block: [
            finding(1, backed_by_both=True, block=block),
            finding(2, backed_by_both=True, can_apply=False, block=block),
            finding(3, backed_by_both=False, can_apply=False, block=block),
        ],
    )

    done = [call for call in world.calls if call.startswith(("apply", "repair"))]
    assert done == ["apply 1 carry=False by=None", "repair 1 [2]"]
    # one round for both, read again once
    assert run.summary["settled"]["B2"] == 1
    assert run.summary["repaired"]["B2"] == ["c1.p2"]
    assert run.status == "succeeded"


@pytest.mark.parametrize(("comes_back", "rewrites", "status"), [(2, 3, "succeeded"), (99, 5, None)])
def test_a_rewrite_that_brings_a_new_serious_finding_is_put_right_too(
    world, monkeypatch, comes_back, rewrites, status
):
    """The Great Gatsby's B1 was held on one paragraph with three of its five rounds unused:
    its one rewrite had put right one finding and brought another."""

    from almonium_studio.levels import adaptation_wording

    repair, tries = adaptation_wording.repair_chapter, []

    def brings_another(edition, chapter, findings):
        tries.append([f.id for f in findings])
        outcome = repair(edition, chapter, findings)
        if len(tries) <= comes_back:
            world.findings = [
                finding(2, backed_by_both=True, can_apply=False, block=findings[0].block)
            ]
        return outcome

    monkeypatch.setattr(adaptation_wording, "repair_chapter", brings_another)
    run = settled_with(
        world, lambda block: [finding(2, backed_by_both=True, can_apply=False, block=block)]
    )

    # as often as there are rounds, and no more
    assert tries == [[2]] * rewrites
    assert run.summary["settled"]["B2"] == rewrites
    assert run.summary["repaired"]["B2"] == ["c1.p2"]
    if status:
        assert run.status == status


def test_a_rewrite_that_changes_nothing_ends_the_rounds(world, monkeypatch):
    from almonium_studio.levels import adaptation_wording

    tries = []

    def changes_nothing(edition, chapter, findings):
        tries.append(chapter.sequence)
        return {"changed": 0, "skipped": []}

    monkeypatch.setattr(adaptation_wording, "repair_chapter", changes_nothing)
    settled_with(
        world, lambda block: [finding(2, backed_by_both=True, can_apply=False, block=block)]
    )

    assert tries == [1]


def test_the_last_round_still_rewrites_what_is_serious_beside_a_correction(world):
    from almonium_studio.productions.production import SETTLE_ROUNDS

    settled_with(
        world,
        lambda block: [
            finding(1, backed_by_both=True, block=block),
            finding(2, backed_by_both=True, can_apply=False, block=block),
        ],
        settled={"B2": SETTLE_ROUNDS - 1},
    )

    assert "repair 1 [2]" in world.calls


def test_a_rewrite_that_breaks_after_the_corrections_are_in_is_made_again(world, monkeypatch):
    from almonium_studio.levels import adaptation_wording

    repair, tries = adaptation_wording.repair_chapter, []

    def breaks_once(edition, chapter, findings):
        tries.append(chapter.sequence)
        if len(tries) == 1:
            raise TimeoutError("the CLI gave no answer in time")
        return repair(edition, chapter, findings)

    monkeypatch.setattr(adaptation_wording, "repair_chapter", breaks_once)
    run = settled_with(
        world,
        lambda block: [
            finding(1, backed_by_both=True, block=block),
            finding(2, backed_by_both=True, can_apply=False, block=block),
        ],
    )

    assert [c for c in world.calls if c.startswith("apply")] == ["apply 1 carry=False by=None"]
    assert tries == [1, 1] and run.summary["repaired"]["B2"] == ["c1.p2"]
    assert run.status == "succeeded"


def test_corrections_that_change_nothing_do_not_hold_the_book_or_use_a_round(world, monkeypatch):
    # Os Maias B2, 25 December 2026: an agreed correction that repeated the paragraph's own
    # words broke the step three times and held the book. What changes nothing writes nothing,
    # and the paragraph is then put right as a finding without a replacement is.
    monkeypatch.setattr(
        "almonium_studio.catalog.findings.apply_fidelity_findings",
        lambda *, edition, reviewer, severities, only, carry: 0,
    )

    run = settled_with(world, lambda block: [finding(1, backed_by_both=True, block=block)])

    assert run.status == "succeeded"
    assert [call for call in world.calls if call.startswith("repair")] == ["repair 1 [1]"]
    assert run.summary["settled"]["B2"] == 1 and run.summary["repaired"]["B2"] == ["c1.p1"]


def test_a_minor_finding_both_stand_behind_that_cannot_be_written_in_is_rewritten_too(world):
    run = settled_with(
        world,
        lambda block: [
            finding(1, backed_by_both=True, can_apply=False, code="fidelity_minor", block=block),
            finding(2, backed_by_both=True, can_apply=False, block=block),
            # one auditor's word, and a doubt, are left alone
            finding(3, backed_by_both=False, can_apply=False, code="fidelity_minor", block=block),
            finding(
                4, backed_by_both=True, can_apply=False, code="fidelity_uncertain", block=block
            ),
        ],
    )

    assert [call for call in world.calls if call.startswith("repair")] == ["repair 1 [2, 1]"]
    assert run.status == "succeeded"
    # kept apart: a paragraph rewritten for a detail may still be rewritten for its meaning
    assert run.summary["repaired"]["B2"] == ["c1.p2"]
    assert run.summary["polished"]["B2"] == ["c1.p1"]


def test_a_paragraph_rewritten_for_a_detail_can_still_be_rewritten_for_its_meaning(world):
    carried = {"polished": {"B2": ["c1.p1", "c1.p2"]}, "repaired": {"B2": ["c1.p3"]}}
    run = settled_with(
        world,
        lambda block: [
            finding(1, backed_by_both=True, can_apply=False, block=block),
            finding(2, backed_by_both=True, can_apply=False, code="fidelity_minor", block=block),
            finding(3, backed_by_both=True, can_apply=False, code="fidelity_minor", block=block),
        ],
        **carried,
    )

    assert [call for call in world.calls if call.startswith("repair")] == ["repair 1 [1]"]
    assert run.summary["repaired"]["B2"] == ["c1.p3", "c1.p1"]


@pytest.mark.parametrize(("serious", "repairs"), [(False, []), (True, ["repair 1 [2, 1]"])])
def test_minor_findings_alone_do_not_use_the_last_round(world, serious, repairs):
    from almonium_studio.productions.production import SETTLE_ROUNDS

    settled_with(
        world,
        lambda block: [
            finding(1, backed_by_both=True, can_apply=False, code="fidelity_minor", block=block),
            *([finding(2, backed_by_both=True, can_apply=False, block=block)] if serious else []),
        ],
        settled={"B2": SETTLE_ROUNDS - 1},
    )

    assert [call for call in world.calls if call.startswith("repair")] == repairs


def test_a_translation_is_made_beside_the_levels_not_after_them(translating):
    world = translating
    world.ladder["B2"] = "probing"
    run = queue_production(world.source.id, ["B2"], languages=["uk"])

    assert not advance(run.id)

    run.refresh_from_db()
    tracks = run.summary["tracks"]
    assert tracks["levels"]["step"] == "probe" and tracks["languages"]["step"] == "translate"
    assert world.calls == ["translation uk codex"]
    assert "uk" in run.summary["editions"]
    # the step that only waited is not asked again while the other track catches up
    assert run.summary["starts"] == {"translation uk": 1}


def test_productions_held_by_circumstance_are_started_again_and_the_rest_left_alone(world):
    from almonium_studio.productions.production import VERSION, requeue_held

    def held(slug, error, causes, minutes_ago=90):
        work = Work.objects.create(slug=f"held-{slug}", title=slug, author="Author")
        source = Edition.objects.create(work=work, slug=f"held-{slug}-en", language="en")
        state = {"levels": ["B2", "B1"], "languages": [], "register": "", "sign_off": True}
        if causes is not None:
            # a production that came to its own end says why it is held
            state["held_for"] = causes
        return PipelineRun.objects.create(
            edition=source,
            stage=PipelineRun.Stage.ADAPT,
            processor_version=VERSION,
            status=PipelineRun.Status.FAILED,
            input_hash="",
            idempotency_key=f"{slug}:production",
            error=error,
            finished_at=timezone.now() - timedelta(minutes=minutes_ago),
            summary=state,
        )

    counter = "B2 held: 'book B2' was started 2 times and did not finish."
    held("counter", counter, ["restarted"])
    allowance = held("allowance", "B2 held: The plan answered nothing.", ["allowance"])
    # one the janitor closed has only its error, as any job has
    held("left", "Left behind: nothing worked on this job for over 2 hours.", None)
    fresh = held("fresh", "B2 held: The plan answered nothing.", ["allowance"], minutes_ago=5)
    # a verdict on the book, though its sentence quotes the words of a circumstance
    book = held("book", "B1 held: the note said 'Allowance used up' and 'was started'.", [])

    only_allowance = requeue_held(allowance_only=True)
    assert [run.edition for run in only_allowance] == [allowance.edition]

    every = requeue_held()
    # the allowance hold's source now has a production under way, so it is not started twice
    assert sorted(run.edition.slug for run in every) == ["held-counter-en", "held-left-en"]
    assert all(run.summary["levels"] == ["B2", "B1"] for run in every)
    for untouched in (fresh, book):
        assert untouched.edition.pipeline_runs.filter(processor_version=VERSION).count() == 1


def test_a_level_written_by_a_production_that_died_is_adopted_not_written_again(world):
    """A killed production leaves its edition in review; the next one judges that edition."""

    from almonium_studio.catalog.models import ContentBlock

    world.ladder["B2"] = "probe_passed"
    written = world.edition_for("B2")
    PipelineRun.objects.create(
        edition=written,
        stage=PipelineRun.Stage.ADAPT,
        processor_version="b2-book-v1",
        input_hash="",
        idempotency_key="earlier-book-B2",
        status=PipelineRun.Status.SUCCEEDED,
        summary={"target_level": "B2"},
    )
    chapter = written.chapters.first()
    ContentBlock.objects.create(
        edition=written,
        chapter=chapter,
        block_id="p1",
        sequence=1,
        block_type="paragraph",
        text="Once.",
    )

    run = run_to_the_end(queue_production(world.source.id, ["B2"]))

    assert run.status == "succeeded"
    assert run.summary["editions"]["B2"] == str(written.id)
    assert "book B2" not in world.calls
    assert any("written already" in entry["note"] for entry in run.summary["log"])


def test_a_rewrite_that_breaks_is_not_a_try_and_never_drops_the_book(world, monkeypatch):
    """Two broken calls used to count as both tries and purge a written adaptation."""

    world.ladder["B2"] = "probe_passed"
    world.above = [[2], [2], [2], [2], [], []]
    attempts = []

    def spot_fix(edition, chapter):
        attempts.append("spot")
        if len(attempts) < 3:
            raise TimeoutError("the CLI gave no answer in time")
        world.analysis[str(edition.id)] = "stale"
        return {"changed": 1, "skipped": []}

    monkeypatch.setattr(f"{STUDIO}.levels.adaptation_wording.spot_fix_chapter", spot_fix)

    run = run_to_the_end(queue_production(world.source.id, ["B2"]))

    assert attempts == ["spot", "spot", "spot"]
    assert run.summary["mended"]["B2"]["2"] == ["paragraphs", "chapter"]
    assert not [call for call in world.calls if call.startswith("purge")]
    assert world.dropped == []
    assert run.status == "succeeded"


def test_a_revision_that_never_came_back_is_not_the_adapters_answer(world, monkeypatch):
    world.ladder["B2"] = "probe_passed"
    world.above = [[2], [2], [2], [2], [], []]
    outcomes = iter(
        [
            {"applied": False, "reason": "generation failed", "pilot_id": "p1"},
            {"applied": False, "reason": "generation failed", "pilot_id": "p1"},
            {"applied": True},
        ]
    )

    def revise(edition, chapter, verdict):
        outcome = next(outcomes)
        if outcome["applied"]:
            world.analysis[str(edition.id)] = "stale"
        return outcome

    monkeypatch.setattr(f"{STUDIO}.levels.adaptation_wording.revise_chapter", revise)

    run = run_to_the_end(queue_production(world.source.id, ["B2"]))

    assert run.summary["mended"]["B2"]["2"] == ["paragraphs", "chapter"]
    assert world.dropped == []
    assert run.status == "succeeded"


def _rewrites(world):
    return [call for call in world.calls if call.startswith(("paragraphs", "chapter"))]


def test_a_chapter_too_long_to_rewrite_whole_has_its_paragraphs_rewritten_in_more_rounds(world):
    """Hemsöborna's B1 was dropped as "rewritten whole", a try its long chapters never had."""

    world.ladder["B2"] = "probe_passed"
    world.long = {2}
    world.above = [[2], [2], [2], []]

    run = run_to_the_end(queue_production(world.source.id, ["B2"]))

    assert _rewrites(world) == ["paragraphs 2"] * 3
    # every round is read by the judges before the next
    assert world.calls.count("analysis") == 4
    assert run.status == "succeeded" and world.dropped == []
    assert run.summary["outcomes"]["B2"]["outcome"] == "ready"


def test_the_rounds_of_a_long_chapter_end_at_the_limit_and_the_reason_says_what_was_done(world):
    world.ladder["B2"] = "probe_passed"
    world.long = {2}
    world.above = [[2]] * 5

    run = run_to_the_end(queue_production(world.source.id, ["B2"]))

    assert _rewrites(world) == ["paragraphs 2"] * 4
    assert run.status == "succeeded"
    ((level, reason),) = world.dropped
    assert level == "B2"
    assert "(chapter 2 4 time(s))" in reason and "whole" not in reason


def test_a_long_chapter_does_not_take_the_whole_chapter_try_from_the_others(world):
    world.ladder["B2"] = "probe_passed"
    world.long = {1}
    world.above = [[1, 2]] * 10
    world.tolerated = [[]] * 9 + [[1, 2]]

    run = run_to_the_end(queue_production(world.source.id, ["B2"]))

    assert _rewrites(world) == [
        *["paragraphs 1"] * 4,
        *["paragraphs 2", "chapter 2"],
        *["paragraphs 2"] * 3,
    ]
    assert run.summary["outcomes"]["B2"]["outcome"] == "ready"
    assert any(
        "rewritten (chapter 1 4 time(s), chapter 2 4 time(s) and whole)" in e["note"]
        for e in run.summary["log"]
    )


def test_a_short_chapter_comes_down_in_a_round_after_its_rewrite_whole(world):
    """La Dame aux camélias: six short chapters were given up with no such round."""

    world.ladder["B2"] = "probe_passed"
    world.above = [[2], [2], [2], []]

    run = run_to_the_end(queue_production(world.source.id, ["B2"]))

    assert _rewrites(world) == ["paragraphs 2", "chapter 2", "paragraphs 2"]
    assert run.summary["outcomes"]["B2"]["outcome"] == "ready"
    assert world.dropped == []


def test_a_round_that_changes_nothing_is_not_asked_again(world, monkeypatch):
    world.ladder["B2"] = "probe_passed"
    world.above = [[2]] * 3
    asked = []
    monkeypatch.setattr(
        f"{STUDIO}.levels.adaptation_wording.spot_fix_chapter",
        lambda edition, chapter: asked.append(chapter.sequence) or {"changed": 0, "skipped": []},
    )
    monkeypatch.setattr(
        f"{STUDIO}.levels.adaptation_wording.revise_chapter",
        lambda edition, chapter, verdict: {
            "applied": False,
            "reason": "the revision was read at C1",
            "pilot_id": "p1",
        },
    )

    run = run_to_the_end(queue_production(world.source.id, ["B2"]))

    assert asked == [2]
    assert run.summary["outcomes"]["B2"]["outcome"] == "not reached"


@pytest.mark.parametrize("long", [{2}, set()])
def test_rounds_a_chapter_was_denied_are_made_when_the_book_is_taken_up_again(world, long):
    """An older record ends at "chapter": for a long one a try that was never made, for a
    short one the last it was given then."""

    world.ladder["B2"] = "probe_passed"
    world.long = long
    world.above = [[2], []]
    run = queue_production(world.source.id, ["B2"])
    run.summary["mended"] = {"B2": {"2": ["paragraphs", "chapter"]}}
    run.save()

    run = run_to_the_end(run)

    assert _rewrites(world) == ["paragraphs 2"]
    assert run.summary["outcomes"]["B2"]["outcome"] == "ready"


def test_a_chapter_nobody_was_asked_to_rewrite_holds_the_book_instead_of_dropping_it(
    world, monkeypatch
):
    world.ladder["B2"] = "probe_passed"
    world.above = [[2]] * 6
    monkeypatch.setattr(
        f"{STUDIO}.levels.adaptation_wording.revise_chapter",
        lambda edition, chapter, verdict: {"applied": False, "reason": "no key"},
    )

    run = run_to_the_end(queue_production(world.source.id, ["B2"]))

    assert run.status == "failed"
    assert "Chapter 2 cannot be rewritten whole" in run.error and "no key" in run.error
    assert world.dropped == []
    assert Edition.objects.filter(slug="book-b2").exists()


def test_a_production_started_again_keeps_what_the_held_one_rewrote(world):
    from almonium_studio.productions.production import VERSION, requeue_held

    held = PipelineRun.objects.create(
        edition=world.source,
        stage=PipelineRun.Stage.ADAPT,
        processor_version=VERSION,
        status=PipelineRun.Status.FAILED,
        input_hash="",
        idempotency_key="held:production",
        error="B2 held: Nothing finished 'audit' in 3:00:00: The auditors are reading.",
        finished_at=timezone.now() - timedelta(hours=2),
        summary={
            "held_for": ["timed_out"],
            "levels": ["B2"],
            "languages": [],
            "register": "",
            "sign_off": True,
            "mended": {"B2": {"2": ["paragraphs", "chapter"]}},
            "repaired": {"B2": [1, 2]},
            "polished": {"B2": [3]},
            "settled": {"B2": 2},
        },
    )

    (again,) = requeue_held()

    assert again.id != held.id
    assert again.summary["mended"] == {"B2": {"2": ["paragraphs", "chapter"]}}
    assert again.summary["repaired"] == {"B2": [1, 2]}
    assert again.summary["polished"] == {"B2": [3]}
    assert again.summary["settled"] == {"B2": 2}


def test_the_dashboard_counts_the_held_books_and_its_button_starts_them_again(world, client):
    from django.contrib.auth import get_user_model
    from django.urls import reverse

    from almonium_studio.productions.production import VERSION, held

    work = Work.objects.create(slug="held-button", title="Held", author="Author")
    source = Edition.objects.create(work=work, slug="held-button-en", language="en")
    PipelineRun.objects.create(
        edition=source,
        stage=PipelineRun.Stage.ADAPT,
        processor_version=VERSION,
        status=PipelineRun.Status.FAILED,
        input_hash="",
        idempotency_key="button:production",
        error="B2 held: Allowance used up: Codex returned no answer.",
        finished_at=timezone.now() - timedelta(minutes=90),
        summary={
            "levels": ["B2"],
            "languages": [],
            "register": "",
            "sign_off": True,
            "held_for": ["allowance"],
        },
    )
    assert [run.edition for run in held()] == [source]
    client.force_login(get_user_model().objects.create_user("staff", password="x", is_staff=True))

    page = client.get(reverse("catalog:dashboard")).content.decode()
    assert "· 1 held" in page and "Start 1 held book again · AI" in page

    client.post(reverse("catalog:factory-switch"), {"action": "start-held"})
    # the book has a production under way now, so nothing is left to start
    assert held() == []
    assert "held book again" not in client.get(reverse("catalog:dashboard")).content.decode()


# Finish only what is started (productions/only_started.py): nothing new is begun, what is begun is
# finished.


def test_no_production_is_started_from_nothing_but_a_held_one_is_taken_up(world):
    set_only_started(True, by="owner")
    assert only_started()

    with pytest.raises(ValueError, match="Only work already started"):
        queue_production(world.source.id, ["B2"])
    assert not PipelineRun.objects.filter(processor_version=VERSION).exists()

    # a held production started again carries what it had, so it is not new work
    run = queue_production(world.source.id, ["B2"], carried={"settled": {}})
    assert run.summary["levels"] == ["B2"]


def test_a_language_nothing_has_begun_is_not_started_and_does_not_fail_the_book(translating):
    world = translating
    run = queue_production(world.source.id, [], languages=["uk", "fr"])
    assert not advance(run.id)  # the Ukrainian translation is begun
    set_only_started(True, by="owner")

    edition = world.written("uk")
    advance(run.id)
    world.reviewed(edition)
    run = run_to_the_end(run)

    assert world.calls == ["translation uk codex"]
    assert run.status == "succeeded"
    assert run.summary["outcomes"]["uk"]["outcome"] == "ready"
    assert run.summary["outcomes"]["fr"]["outcome"] == "not started"
    assert not Edition.objects.filter(language="fr").exists()


def test_a_language_stopped_part_way_before_is_finished(translating):
    world = translating
    # a translation an earlier production began and left failed is work started
    Edition.objects.create(
        work=world.source.work,
        source_edition=world.source,
        slug="book-fr-old",
        language="fr",
        edition_type=Edition.EditionType.MACHINE_TRANSLATION,
        status=Edition.Status.FAILED,
    )
    run = queue_production(world.source.id, [], languages=["fr"])
    set_only_started(True, by="owner")

    advance(run.id)

    assert world.calls == ["translation fr codex"]
    run.refresh_from_db()
    assert "fr" not in run.summary["outcomes"]


@pytest.mark.parametrize("level", ["B1", "B2"])
def test_finishing_a_probe_keeps_the_verdict_without_starting_a_book(world, level):
    from almonium_studio.productions.book_queues import Goal, unfinished_sources

    run = queue_production(world.source.id, [level])
    assert not advance(run.id)
    assert world.calls == [f"probe {level}"]
    set_only_started(True, by="owner")
    world.ladder[level] = "probing"
    assert not advance(run.id)
    world.ladder[level] = "probe_passed"
    run_to_the_end(run)

    assert run.status == "succeeded"
    assert run.summary["outcomes"][level]["outcome"] == "not started"
    assert "probe passed" in run.summary["outcomes"][level]["reasons"][0]
    assert world.calls == [f"probe {level}"]
    assert not world.source.derived_editions.exists()
    assert unfinished_sources(Goal.STARTED) == []
    assert unfinished_sources(Goal.ADAPTATIONS) == [world.source.pk]

    set_only_started(False)
    run_to_the_end(queue_production(world.source.id, [level]))
    assert world.calls.count(f"probe {level}") == 1
    assert world.calls.count(f"book {level}") == 1


def test_finish_only_keeps_a_failed_probe_verdict(world):
    run = queue_production(world.source.id, ["B1"])
    advance(run.id)
    set_only_started(True)
    world.ladder["B1"] = "probe_failed"
    run_to_the_end(run)
    assert run.summary["outcomes"]["B1"]["outcome"] == "not reached"
    assert world.calls == ["probe B1"]


def test_switch_after_probe_before_first_write_still_stops_a_new_book(world):
    run = queue_production(world.source.id, ["B1"])
    run.summary["tracks"]["levels"]["step"] = "write"
    run.summary["starts"]["probe B1"] = 1
    run.save()
    set_only_started(True)
    run_to_the_end(run)
    assert run.summary["outcomes"]["B1"]["outcome"] == "not started"
    assert "book B1" not in world.calls


def test_the_level_below_one_finished_is_not_begun(world):
    run = queue_production(world.source.id, ["B2", "B1"])
    advance(run.id)  # probe
    advance(run.id)  # the full writing has now started
    assert "book B2" in world.calls
    set_only_started(True, by="owner")

    run = run_to_the_end(run)

    assert "probe B1" not in world.calls and "book B1" not in world.calls
    assert run.summary["outcomes"]["B2"]["outcome"] == "ready"
    assert run.summary["outcomes"]["B1"]["outcome"] == "not started"
    assert run.status == "succeeded"


def test_finishing_only_the_factory_starts_no_book_and_says_why(settings):
    from almonium_studio.productions import factory

    settings.FACTORY_ENABLED = True
    factory.set_running(True)
    set_only_started(True, by="owner")

    result = factory.tick()

    assert result["started"] is None
    assert "Only work already started" in result["reason"]


def test_finishing_only_is_switched_on_and_off_on_the_dashboard(client, settings):
    from django.contrib.auth import get_user_model
    from django.urls import reverse

    client.force_login(get_user_model().objects.create_user("staff", password="x", is_staff=True))
    client.post(reverse("catalog:factory-switch"), {"action": "only-started"})
    assert only_started()
    settings.FACTORY_ENABLED = True
    page = client.get(reverse("catalog:dashboard")).content.decode()
    assert "Finishing started work only" in page and "Allow new work" in page

    client.post(reverse("catalog:factory-switch"), {"action": "everything"})
    assert not only_started()


def test_one_tick_moves_a_production_at_a_time_and_a_dead_workers_claim_ends(world):
    import uuid

    from almonium_studio.catalog.models import ProductionTick
    from almonium_studio.productions.production import TICK_CLAIM, _one_tick

    run = queue_production(world.source.id, ["B2"])
    with _one_tick(run.id) as ours:
        assert ours
        # a second tick beside the first is refused, and so starts nothing
        with _one_tick(run.id) as second:
            assert not second
        assert not advance(run.id)
        assert world.calls == []
    # the claim goes with the tick
    assert not ProductionTick.objects.exists()

    # a worker that died left its claim: it stands for a few minutes and then it is over
    ProductionTick.objects.create(
        run=run, token=uuid.uuid4(), expires_at=timezone.now() + TICK_CLAIM
    )
    assert not advance(run.id)
    assert world.calls == []
    ProductionTick.objects.update(expires_at=timezone.now() - timedelta(seconds=1))

    assert run_to_the_end(run).status == "succeeded"
    assert not ProductionTick.objects.exists()


def test_a_job_cut_off_by_a_worker_that_stopped_is_started_again_without_using_a_start(
    world, monkeypatch
):
    from almonium_studio.productions.production import INTERRUPTIONS

    source = str(world.source.id)
    world.analysis[source] = "partial"
    # the reading's worker was killed by a release: the run says running and nobody touches it
    world.analysis_runs[source] = SimpleNamespace(
        status="running", updated_at=timezone.now() - timedelta(hours=1), error=""
    )
    monkeypatch.setattr(
        f"{STUDIO}.difficulty.chapter_analysis.queue_analysis",
        lambda edition_id: world.calls.append("analysis"),
    )
    run = queue_production(world.source.id, ["B2"])

    for _ in range(INTERRUPTIONS):
        assert not advance(run.id)

    run.refresh_from_db()
    # every one of them started the reading again, and none was counted against the book
    assert world.calls == ["analysis"] * INTERRUPTIONS
    assert "source analysis" not in run.summary["starts"]
    assert run.summary["interruptions"] == {"source analysis": INTERRUPTIONS}

    # the janitor closing the job says the same thing; a job that kills its own worker ends
    world.analysis_runs[source] = SimpleNamespace(
        status="failed", updated_at=timezone.now(), error="Left behind: nothing worked on this."
    )
    run = run_to_the_end(run)
    assert run.status == "failed"
    assert f"was started again {INTERRUPTIONS} times after its worker stopped" in run.error
    # left for a person's "start held", not for the timer that starts interrupted books again
    assert run.summary["held_for"] == ["restarted"]


def test_a_job_that_failed_by_itself_still_uses_a_start(world, monkeypatch):
    source = str(world.source.id)
    world.analysis[source] = "partial"
    world.analysis_runs[source] = SimpleNamespace(
        status="failed", updated_at=timezone.now(), error="Chapter 9 window 2/2: refused."
    )
    monkeypatch.setattr(
        f"{STUDIO}.difficulty.chapter_analysis.queue_analysis",
        lambda edition_id: world.calls.append("analysis"),
    )

    run = run_to_the_end(queue_production(world.source.id, ["B2"]))

    assert world.calls == ["analysis", "analysis"]
    assert "'source analysis' was started 2 times and did not finish." in run.error
    assert "interruptions" not in run.summary


def test_a_judges_reading_running_elsewhere_is_waited_for_and_counts_nothing(world, monkeypatch):
    from almonium_studio.difficulty.chapter_analysis import ReadingBusy

    busy = [True] * 5

    def ladder(edition):
        if busy and busy.pop():
            raise ReadingBusy("Assessment already running; inspect its ledger before retrying.")
        return [{"level": "B2", "state": "untried", "can_probe": True, "note": ""}]

    monkeypatch.setattr(f"{STUDIO}.levels.adaptation_floor.ladder", ladder)
    run = queue_production(world.source.id, ["B2"])

    for _ in range(5):
        assert not advance(run.id)
    run.refresh_from_db()

    assert run.summary["starts"] == {}
    assert "running elsewhere" in run.summary["log"][-1]["note"]


def test_a_production_left_behind_goes_on_by_itself_a_few_times_and_an_old_one_does_not(world):
    from almonium_studio.jobs.causes import left_behind
    from almonium_studio.productions.production import INTERRUPTIONS, VERSION, requeue_held

    def left(slug, *, hours_ago=1.0, resumed=0, error="", held_for=None):
        work = Work.objects.create(slug=f"left-{slug}", title=slug, author="Author")
        source = Edition.objects.create(work=work, slug=f"left-{slug}-en", language="en")
        state = {"levels": ["B2"], "languages": [], "resumed": resumed}
        if held_for is not None:
            state["held_for"] = held_for
        return PipelineRun.objects.create(
            edition=source,
            stage=PipelineRun.Stage.ADAPT,
            processor_version=VERSION,
            status=PipelineRun.Status.FAILED,
            input_hash="",
            idempotency_key=f"{slug}:production",
            # the janitor's words, as it writes them
            error=error or left_behind("2 hours"),
            finished_at=timezone.now() - timedelta(hours=hours_ago),
            summary=state,
        )

    left("today")
    left("weeks", hours_ago=24 * 21)
    left("often", resumed=INTERRUPTIONS)
    left(
        "counter",
        error="B2 held: 'book B2' was started 2 times and did not finish.",
        held_for=["restarted"],
    )

    started = requeue_held(interrupted_only=True)

    assert [run.edition.slug for run in started] == ["left-today-en"]
    assert started[0].summary["resumed"] == 1 and started[0].summary["levels"] == ["B2"]
    # asked again a quarter of an hour later, the one under way is not started twice
    assert requeue_held(interrupted_only=True) == []


def test_a_long_book_is_started_only_on_the_owners_yes(world, settings):
    settings.LONG_BOOK_WORDS = 120_000
    Edition.objects.filter(pk=world.source.pk).update(word_count=211_819)

    with pytest.raises(ValueError, match=r"211,819 words, over the limit of 120,000"):
        queue_production(world.source.id, ["B2"])
    assert not world.source.pipeline_runs.exists()

    # work already started is finished whatever the length: a held production started again
    # and a written translation sent to its editors both carry something
    again = queue_production(world.source.id, ["B2"], carried={})
    assert again.summary["levels"] == ["B2"]
    PipelineRun.objects.filter(pk=again.pk).update(status=PipelineRun.Status.FAILED)

    run = queue_production(world.source.id, ["B2"], long_book=True)
    assert run.pk != again.pk and run.summary["levels"] == ["B2"]


def test_a_book_at_the_limit_is_started_like_any_other(world, settings):
    settings.LONG_BOOK_WORDS = 120_000
    Edition.objects.filter(pk=world.source.pk).update(word_count=120_000)

    assert queue_production(world.source.id, ["B2"]).summary["levels"] == ["B2"]


def test_the_page_of_a_long_book_asks_for_the_yes_and_the_form_carries_it(
    client, settings, monkeypatch
):
    from django.contrib.auth import get_user_model
    from django.core.management import CommandError, call_command
    from django.urls import reverse

    settings.OPENAI_API_KEY = "fake"
    settings.LONG_BOOK_WORDS = 120_000
    monkeypatch.setattr(f"{STUDIO}.productions.tasks.produce_edition.delay", lambda run_id: None)
    work = Work.objects.create(slug="long", title="Os Maias", author="Eça de Queirós")
    source = Edition.objects.create(
        work=work,
        slug="long-pt",
        title="Os Maias",
        language="pt",
        status=Edition.Status.READY,
        cefr_level="C1",
        word_count=211_819,
    )
    short = Edition.objects.create(
        work=Work.objects.create(slug="short", title="Iracema", author="José de Alencar"),
        slug="short-pt",
        language="pt",
        status=Edition.Status.READY,
        cefr_level="C1",
        word_count=28_665,
    )
    client.force_login(get_user_model().objects.create_user("staff", is_staff=True))

    page = client.get(reverse("catalog:edition-detail", args=[source.id])).content.decode()
    assert 'name="long_book" required' in page
    assert "<strong>211,819 words</strong> (the limit is 120,000)" in page
    other = client.get(reverse("catalog:edition-detail", args=[short.id])).content.decode()
    assert 'name="long_book"' not in other

    url = reverse("catalog:queue-production", args=[source.id])
    client.post(url, {"levels": ["B2"], "confirm": "on"})
    assert not source.pipeline_runs.exists()
    client.post(url, {"levels": ["B2"], "confirm": "on", "long_book": "on"})
    assert source.pipeline_runs.get().summary["levels"] == ["B2"]

    source.pipeline_runs.all().delete()
    with pytest.raises(CommandError, match="only on the owner's yes"):
        call_command("produce", "long-pt", levels="B2")
    call_command("produce", "long-pt", levels="B2", long_book=True)
    assert source.pipeline_runs.get().summary["levels"] == ["B2"]


def test_a_book_marked_no_more_spending_is_refused_until_the_mark_is_taken_off(world):
    from almonium_studio.catalog import book_worth

    book_worth.mark(world.source.work, score=1, note="An overnight batch", no_spending=True)

    with pytest.raises(ValueError, match=r"no more spending.*An overnight batch"):
        queue_production(world.source.id, ["B2"])
    assert not world.source.pipeline_runs.exists()

    book_worth.mark(world.source.work, no_spending=False)
    assert queue_production(world.source.id, ["B2"]).summary["levels"] == ["B2"]


def test_a_level_left_out_is_passed_over_and_the_rest_of_the_book_is_made(world):
    from almonium_studio.productions.production import leave_out

    run = queue_production(world.source.id, ["B2", "B1"])
    advance(run.id)
    leave_out(world.source.id, ["b1"])
    run = run_to_the_end(run)

    outcomes = {target: o["outcome"] for target, o in run.summary["outcomes"].items()}
    assert outcomes == {"B2": "ready", "B1": "not needed"}
    assert run.summary["outcomes"]["B1"]["note"] == "Left out by the owner."
    assert run.status == "succeeded"
    assert not any(call.endswith("B1") for call in world.calls)
    notes = [entry["note"] for entry in run.summary["log"] if entry["level"] == "B1"]
    assert notes == [
        "Left out by the owner. It will not be started.",
        "NOT NEEDED: Left out by the owner.",
    ]


def test_the_first_level_left_out_before_anything_ran_leaves_the_one_below_its_source_reading(
    world,
):
    from almonium_studio.productions.production import leave_out

    world.analysis[str(world.source.id)] = "pending"
    run = queue_production(world.source.id, ["B2", "B1"])
    leave_out(world.source.id, ["B2"])
    run = run_to_the_end(run)

    outcomes = {target: o["outcome"] for target, o in run.summary["outcomes"].items()}
    assert outcomes == {"B2": "not needed", "B1": "ready"}
    # the source is read before the level below is probed
    assert world.calls.index("analysis") < world.calls.index("probe B1")
    assert "probe B2" not in world.calls


def test_a_level_left_out_stays_left_out_when_a_held_production_is_started_again(world):
    from almonium_studio.productions.production import leave_out

    first = queue_production(world.source.id, ["B2", "B1"])
    leave_out(world.source.id, ["B1"])
    first.refresh_from_db()
    PipelineRun.objects.filter(pk=first.pk).update(status=PipelineRun.Status.FAILED)

    again = queue_production(world.source.id, ["B2", "B1"], carried=first.summary)
    again = run_to_the_end(again)

    assert again.summary["outcomes"]["B1"]["outcome"] == "not needed"
    assert "book B2" in world.calls and "book B1" not in world.calls


def test_what_has_begun_or_is_not_made_cannot_be_left_out(world):
    from almonium_studio.productions.production import leave_out

    with pytest.raises(ValueError, match="No production of this book is under way"):
        leave_out(world.source.id, ["B1"])

    run = queue_production(world.source.id, ["B2", "B1"])
    advance(run.id)
    assert "probe B2" in world.calls
    with pytest.raises(ValueError, match="B2 has begun: what is begun is finished"):
        leave_out(world.source.id, ["B2"])
    with pytest.raises(ValueError, match="does not make fr: it makes B2, B1"):
        leave_out(world.source.id, ["fr"])
    run.refresh_from_db()
    assert not run.summary.get("left_out")

    # an edition of the level exists: its text is paid for already
    world.edition_for("B1")
    Edition.objects.filter(slug="book-b1").update(cefr_level="B1")
    with pytest.raises(ValueError, match="B1 has begun"):
        leave_out(world.source.id, ["B1"])


def test_nothing_is_left_out_beside_a_tick_that_holds_the_production(world, monkeypatch):
    import uuid

    from django.core.management import CommandError, call_command

    from almonium_studio.catalog.management.commands import produce
    from almonium_studio.productions.production import ProductionBusy, _claim_tick, leave_out

    run = queue_production(world.source.id, ["B2", "B1"])
    assert _claim_tick(run.id, uuid.uuid4())
    with pytest.raises(ProductionBusy):
        leave_out(world.source.id, ["B1"])
    run.refresh_from_db()
    assert not run.summary["left_out"]

    waits = []
    monkeypatch.setattr(produce.time, "sleep", waits.append)
    with pytest.raises(CommandError, match="ask again later"):
        call_command("produce", "book-en", leave_out="B1")
    assert len(waits) == 20

    ProductionTick.objects.filter(run_id=run.id).delete()
    out = StringIO()
    call_command("produce", "book-en", leave_out="B1", stdout=out)
    assert "leaves out B1" in out.getvalue()
    with pytest.raises(CommandError, match="does not make C2"):
        call_command("produce", "book-en", leave_out="C2")


def test_a_database_that_refuses_for_a_moment_does_not_hold_the_book(world, monkeypatch):
    from django.db import OperationalError

    from almonium_studio.productions.production import BROKEN

    refusals = [True] * (BROKEN + 2)

    def ladder(edition):
        if refusals and refusals.pop():
            raise OperationalError("deadlock detected\nDETAIL: two processes")
        return [{"level": "B2", "state": "untried", "can_probe": True, "note": ""}]

    monkeypatch.setattr(f"{STUDIO}.levels.adaptation_floor.ladder", ladder)
    run = queue_production(world.source.id, ["B2"])

    for _ in range(BROKEN + 2):
        assert not advance(run.id)
    run.refresh_from_db()
    assert "The database did not answer" in run.summary["log"][-1]["note"]
    advance(run.id)
    run.refresh_from_db()
    # it answered, so nothing is counted any more
    assert not [key for key in run.summary["starts"] if key.startswith("database:")]


def test_a_step_the_database_always_refuses_holds_the_book_at_last(world, monkeypatch):
    from django.db import OperationalError

    def ladder(edition):
        raise OperationalError("deadlock detected\nDETAIL: two processes")

    monkeypatch.setattr(f"{STUDIO}.levels.adaptation_floor.ladder", ladder)

    run = run_to_the_end(queue_production(world.source.id, ["B2"]))

    assert run.summary["held_for"] == ["broken"]
    assert "kept breaking: deadlock detected" in run.error and "DETAIL" not in run.error


def test_a_parked_probe_stops_its_clock_but_never_the_requested_translation(translating):
    from almonium_studio.jobs import waiting
    from almonium_studio.levels.adaptation_floor import PROBE_VERSION
    from almonium_studio.levels.tasks import run_floor_probe

    world = translating
    run = queue_production(world.source.pk, ["B2"], languages=["uk"])
    probe = PipelineRun.objects.create(
        edition=world.source,
        stage="adapt",
        processor_version=PROBE_VERSION,
        summary={"target_level": "B2"},
        idempotency_key="parked",
    )
    waiting.later(run_floor_probe.name, [str(probe.pk)], seconds=60, plan="claude-code")
    PipelineRun.objects.create(
        edition=world.source,
        stage="book_summary",
        status="failed",
        error="Allowance used up: Claude",
        idempotency_key="other",
    )
    assert not advance(run.id)
    run.refresh_from_db()
    assert world.calls == ["translation uk codex"]
    assert any("waiting for claude-code" in entry["note"] for entry in run.summary["log"])
    assert "probe B2" not in run.summary["starts"]


def test_a_language_waiting_for_an_editor_yields_to_the_next_requested_language(translating):
    from almonium_studio.jobs import waiting
    from almonium_studio.translations.tasks import review_edition_translation

    world = translating
    run = queue_production(world.source.pk, [], languages=["uk", "fr"])
    assert not advance(run.pk)
    edition = world.written("uk")
    assert not advance(run.pk)
    wait = waiting.later(
        review_edition_translation.name, [str(edition.pk), None], seconds=60, plan="claude-code"
    )
    for _ in range(2):
        assert not advance(run.pk)
    assert world.calls == ["translation uk codex", "translation fr codex"]
    wait.delete()
    world.reviewed(edition)
    world.reviewed(world.written("fr"))
    assert run_to_the_end(run).status == "succeeded"
