"""Where judges are configured they are the chapter analysis: one judge of levels."""

import json
from datetime import timedelta

import pytest
from django.utils import timezone

from almonium_studio.catalog.models import (
    Chapter,
    ContentBlock,
    Edition,
    PipelineRun,
    Work,
)
from almonium_studio.difficulty.chapter_analysis import (
    analysis_context,
    analyze_chapters,
    edition_spec,
    queue_analysis,
)
from almonium_studio.jobs import handover

pytestmark = pytest.mark.django_db

JUDGES = "claude-code:claude-opus-5-5,codex:gpt-6.1-sol"


@pytest.fixture
def edition(settings, monkeypatch):
    settings.OPENAI_API_KEY = ""
    settings.DIFFICULTY_JUDGES = JUDGES
    settings.DIFFICULTY_READINGS = 3
    for task in (
        "difficulty.tasks.analyze_edition_chapters",
        "difficulty.tasks.project_chapter_analysis",
    ):
        monkeypatch.setattr(f"almonium_studio.{task}.delay", lambda _: None)
    work = Work.objects.create(slug="judged", title="A book", author="Author")
    edition = Edition.objects.create(
        work=work,
        slug="judged-en",
        language="en",
        source_sha256="a" * 64,
        status=Edition.Status.READY,
    )
    for sequence in (1, 2):
        chapter = Chapter.objects.create(edition=edition, sequence=sequence, title=f"{sequence}")
        ContentBlock.objects.create(
            edition=edition,
            chapter=chapter,
            sequence=1,
            block_id=f"c{sequence}.p1",
            block_type="paragraph",
            text="Ere dawn, the traveler considered the journey.",
        )
    return edition


class Judges:
    """Each model answers every window with its own level, and signs its description."""

    def __init__(self, levels):
        self.levels = levels
        self.bodies = []

    def respond(self, body):
        self.bodies.append(body)
        block = json.loads(body["input"])["blocks"][0]["block_id"]
        result = {
            "cefr_estimate": self.levels[body["model"]],
            "confidence": 0.75,
            "archaism_score": 0.3,
            "modernisation_would_help": False,
            "evidence": [
                {
                    "block_id": block,
                    "quote": "Ere",
                    "dimension": "archaism",
                    "explanation": "An obsolete conjunction.",
                }
            ],
            "spoiler_free_description": f"A traveler considers a journey, says {body['model']}.",
            "recap": "The traveler reflects before dawn.",
            "hard_words": [],
            "themes": ["Travel"],
            "characters": ["The traveler"],
            "setting": "Before dawn",
            "content_flags": [],
        }
        return {
            "status": "completed",
            "usage": {"input_tokens": 1000, "output_tokens": 100},
            "output": [
                {
                    "type": "message",
                    "content": [{"type": "output_text", "text": json.dumps(result)}],
                }
            ],
        }


def test_the_judges_read_an_original_once_each_by_the_whole_rubric_and_theirs_is_its_level(
    edition,
):
    judges = Judges({"claude-opus-5-5": "B2", "gpt-6.1-sol": "C1"})

    run = queue_analysis(str(edition.id))
    analyze_chapters(str(run.id), provider=judges)

    # two chapters, two judges, one reading each; nobody is told to rate the wording alone
    assert sorted(body["model"] for body in judges.bodies) == [
        "claude-opus-5-5",
        "claude-opus-5-5",
        "gpt-6.1-sol",
        "gpt-6.1-sol",
    ]
    assert not any("WORDING ONLY" in body["instructions"] for body in judges.bodies)
    run.refresh_from_db()
    assert run.status == "succeeded"
    assert run.summary["spec"]["model"] == "claude-opus-5-5 + gpt-6.1-sol"
    context = analysis_context(edition)
    assert context["projection_state"] == "complete"
    # the strictest judge decides the level, and its reading describes the chapter
    for row in context["chapter_projections"]:
        assert row["difficulty"]["max_level"] == "C1"
        assert row["difficulty"]["judges"] == [
            {"model": "claude-opus-5-5", "level": "B2", "readings": ["B2"]},
            {"model": "gpt-6.1-sol", "level": "C1", "readings": ["C1"]},
        ]
        assert "says gpt-6.1-sol" in row["summary"]["sections"][0]["spoiler_free_description"]
    edition.refresh_from_db()
    assert (edition.cefr_level, edition.cefr_level_source) == ("C1", Edition.LevelSource.ANALYSIS)
    # and that is the level a reader is shown on a chapter of an original
    from almonium_studio.publishing.public_chapters import chapter_rows

    assert {row["cefrEstimate"] for row in chapter_rows(edition)} == {"C1"}
    # the text as it stands is read once: asking again costs nothing
    analyze_chapters(str(queue_analysis(str(edition.id)).id), provider=judges)
    assert len(judges.bodies) == 4


def test_the_judges_read_an_adaptation_for_its_wording_and_are_not_asked_twice(
    edition,
):
    from almonium_studio.levels.adaptation_wording import check_edition

    edition.edition_type = Edition.EditionType.ADAPTATION
    edition.save()
    edition.blocks.update(attributes={"adaptation": {"target_level": "B1"}})
    judges = Judges({"claude-opus-5-5": "B1", "gpt-6.1-sol": "B1"})

    # the level check reads first, as the command and the mending steps do; the judges'
    # first readings agree on both chapters, so neither reads a second time
    check_edition(edition, provider=judges)
    assert len(judges.bodies) == 2 * 2
    assert all("WORDING ONLY" in body["instructions"] for body in judges.bodies)

    run = queue_analysis(str(edition.id))
    assert run.summary["spec"]["readings"] == 3
    analyze_chapters(str(run.id), provider=judges)

    # the analysis is those same readings: no chapter is read again
    assert len(judges.bodies) == 4
    context = analysis_context(edition)
    assert context["projection_state"] == "complete"
    assert [row["difficulty"]["max_level"] for row in context["chapter_projections"]] == [
        "B1",
        "B1",
    ]


def test_without_judges_the_single_model_is_the_analysis(edition, settings):
    settings.DIFFICULTY_JUDGES = ""

    spec = edition_spec(edition)

    assert "panel" not in spec and spec["provider"] == "openai"


def test_a_reading_left_running_by_a_worker_that_died_is_taken_up_again(edition):
    from almonium_studio.levels.adaptation_wording import judge_verdicts

    chapter = edition.chapters.get(sequence=1)

    class Dies(Judges):
        def respond(self, body):
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        judge_verdicts(edition, chapter, provider=Dies({}))
    reading = PipelineRun.objects.get(processor_version="adaptation-wording-v1")
    PipelineRun.objects.filter(pk=reading.pk).update(status=PipelineRun.Status.RUNNING)
    judges = Judges({"claude-opus-5-5": "B2", "gpt-6.1-sol": "B2"})

    # a reading someone is still making is left alone
    with pytest.raises(ValueError, match="already running"):
        judge_verdicts(edition, chapter, provider=judges)
    # a reading is marked alive every minute while its judge works, so one silent for longer
    # than five was left by a worker that died
    PipelineRun.objects.filter(pk=reading.pk).update(
        updated_at=timezone.now() - timedelta(minutes=6)
    )

    assert [v["max_level"] for v in judge_verdicts(edition, chapter, provider=judges)] == [
        "B2",
        "B2",
    ]


def test_the_estimate_counts_every_judge_and_every_reading_of_what_is_unread(edition):
    from almonium_studio.spending.estimates import chapter_analysis

    before = chapter_analysis(edition)
    assert before.usd > 0 and "2 chapters for claude-opus-5-5 + gpt-6.1-sol" in before.note

    judges = Judges({"claude-opus-5-5": "B2", "gpt-6.1-sol": "B2"})
    analyze_chapters(str(queue_analysis(str(edition.id)).id), provider=judges)

    after = chapter_analysis(edition)
    assert after.usd == 0 and "reused" in after.note


def test_a_verdict_read_in_other_windows_than_the_chapter_has_today_does_not_fail_the_book(
    edition,
):
    """Three published levels could not be assessed on 25 December 2026: in each, the verdict
    one chapter stood on had been read in two windows, and the chapter is one window today."""

    from almonium_studio.levels.adaptation_wording import WORDING_VERSION, check_edition

    edition.edition_type = Edition.EditionType.ADAPTATION
    edition.save()
    edition.blocks.update(attributes={"adaptation": {"target_level": "B1"}})
    judges = Judges({"claude-opus-5-5": "B1", "gpt-6.1-sol": "B1"})
    check_edition(edition, provider=judges)
    first = edition.chapters.order_by("sequence").first()
    for verdict in edition.pipeline_runs.filter(
        processor_version=WORDING_VERSION, summary__chapter_id=str(first.id)
    ):
        assessment = verdict.summary["assessment"]
        verdict.summary = {
            **verdict.summary,
            "assessment": {
                **assessment,
                "windows": assessment["windows"] * 2,
                "ai_run_ids": assessment["ai_run_ids"] * 2,
            },
        }
        # kept for this text by a small edit, as on production: found by the chapter and its
        # words, not under the name a reading of these very windows has
        verdict.idempotency_key += ":carried"
        verdict.save(update_fields=["summary", "idempotency_key"])

    run = queue_analysis(str(edition.id))
    analyze_chapters(str(run.id), provider=judges)

    run.refresh_from_db()
    assert run.status == "succeeded"
    assert analysis_context(edition)["projection_state"] == "complete"
    # that chapter alone is read in today's windows; the other chapter's verdicts stand
    # (here its one window is found again under its own name, so nothing is bought)
    assert len(judges.bodies) == 4


def _adaptation_of(edition, chapters: int):
    edition.edition_type = Edition.EditionType.ADAPTATION
    edition.save()
    for sequence in range(3, chapters + 1):
        chapter = Chapter.objects.create(edition=edition, sequence=sequence, title=f"{sequence}")
        ContentBlock.objects.create(
            edition=edition,
            chapter=chapter,
            sequence=1,
            block_id=f"c{sequence}.p1",
            block_type="paragraph",
            text="Ere dawn, the traveler considered the journey.",
        )
    edition.blocks.update(attributes={"adaptation": {"target_level": "B1"}})


class ByChapter(Judges):
    """A judge reads the chapters named for it one level higher."""

    def __init__(self, harder: dict[str, set[int]]):
        super().__init__({})
        self.harder = harder

    def respond(self, body):
        sequence = json.loads(body["input"])["chapter_sequence"]
        self.levels = {body["model"]: "B2" if sequence in self.harder[body["model"]] else "B1"}
        return super().respond(body)


def test_a_chapter_one_judge_reads_at_the_target_holds_it(edition, settings):
    from almonium_studio.difficulty.difficulty_panel import difficulty_panel
    from almonium_studio.levels.adaptation_quality import adaptation_quality

    settings.DIFFICULTY_READINGS = 1
    _adaptation_of(edition, 10)
    # one judge reads chapter 10 a level above the target, the other reads it at the target
    judges = ByChapter({"claude-opus-5-5": set(), "gpt-6.1-sol": {10}})
    analyze_chapters(str(queue_analysis(str(edition.id)).id), provider=judges)

    analysis = analysis_context(edition)
    quality = adaptation_quality(edition, analysis)

    assert quality["adaptation_blocker"] == ""
    assert quality["adaptation_split_chapters"] == [10]
    assert quality["adaptation_above_chapters"] == []
    # the page shows the level the book was written for, which one judge read the chapter
    # at, and so does the reader's list of chapters
    row = difficulty_panel({**analysis, **quality})["rows"][-1]
    assert (row["level"], row["above"], row["within_target"]) == ("B1", False, True)
    from almonium_studio.publishing.public_chapters import chapter_rows

    assert chapter_rows(edition)[-1]["cefrEstimate"] == "B1"
    # nothing stored changed: the analysis keeps the stricter judge's reading
    assert analysis["chapter_projections"][-1]["difficulty"]["cefr_estimate"] == "B2"


def test_one_chapter_both_judges_read_above_the_target_is_above_but_within_the_allowance(
    edition, settings
):
    from almonium_studio.levels.adaptation_quality import adaptation_quality

    settings.DIFFICULTY_READINGS = 1
    _adaptation_of(edition, 10)
    judges = ByChapter({"claude-opus-5-5": {10}, "gpt-6.1-sol": {10}})
    analyze_chapters(str(queue_analysis(str(edition.id)).id), provider=judges)

    quality = adaptation_quality(edition)

    # the adapter still gets its tries at chapter 10 (production); the gate does not hold on it
    assert quality["adaptation_above_chapters"] == [10]
    assert quality["adaptation_tolerated_chapters"] == [10]
    assert quality["adaptation_blocker"] == ""


def test_a_new_judge_does_not_hold_back_a_published_text_that_did_not_change(edition, settings):
    from almonium_studio.levels.adaptation_quality import adaptation_blocker

    settings.DIFFICULTY_READINGS = 1
    _adaptation_of(edition, 3)
    judges = Judges({"claude-opus-5-5": "B1", "gpt-6.1-sol": "B1"})
    analyze_chapters(str(queue_analysis(str(edition.id)).id), provider=judges)
    edition.refresh_from_db()
    assert adaptation_blocker(edition) == ""

    settings.DIFFICULTY_JUDGES = "claude-code:claude-opus-5-6,codex:gpt-6.2-sol"

    # a book on its way out still waits for the judges of the day
    assert "current difficulty" in adaptation_blocker(edition)
    edition.status = Edition.Status.PUBLISHED
    edition.save()
    assert adaptation_blocker(edition) == ""

    # a changed text is a new text, published or not
    edition.blocks.filter(block_id="c3.p1").update(text="Another sentence altogether.")
    assert "current difficulty" in adaptation_blocker(edition)


def test_a_new_judge_does_not_hold_back_a_signed_off_text_that_did_not_change(edition, settings):
    from almonium_studio.catalog.models import EditionArtifact, ReviewDecision
    from almonium_studio.levels.adaptation_quality import adaptation_blocker

    settings.DIFFICULTY_READINGS = 1
    _adaptation_of(edition, 3)
    judges = Judges({"claude-opus-5-5": "B1", "gpt-6.1-sol": "B1"})
    analyze_chapters(str(queue_analysis(str(edition.id)).id), provider=judges)
    edition.refresh_from_db()
    edition.status = Edition.Status.READY
    edition.save()
    decision = ReviewDecision.objects.create(edition=edition)
    settings.DIFFICULTY_JUDGES = "claude-code:claude-opus-5-6,codex:gpt-6.2-sol"

    assert adaptation_blocker(edition) == ""

    # back in review, the sign-off is not in force
    edition.status = Edition.Status.REVIEW
    assert "current difficulty" in adaptation_blocker(edition)
    edition.status = Edition.Status.READY

    # a reading made after the sign-off was never signed off
    first = decision.created_at
    ReviewDecision.objects.update(created_at=first - timedelta(days=1))
    assert "current difficulty" in adaptation_blocker(edition)
    ReviewDecision.objects.update(created_at=first)

    # a reading that a clean-up filed under the new text is the reading it was carried from
    carried = edition.artifacts.filter(kind="difficulty", chapter__isnull=False).first()
    carried.payload = {**carried.payload, "wrapper_cleanup": {"reason": "spelling"}}
    carried.save(update_fields=["payload"])
    EditionArtifact.objects.filter(pk=carried.pk).update(created_at=first + timedelta(days=1))
    assert adaptation_blocker(edition) == ""
    EditionArtifact.objects.filter(pk=carried.pk).update(created_at=first - timedelta(days=1))

    # nor was a text changed after it
    edition.blocks.filter(block_id="c3.p1").update(text="Another sentence altogether.")
    assert "current difficulty" in adaptation_blocker(edition)


def test_more_chapters_above_the_target_than_the_allowance_hold_the_book(edition, settings):
    from almonium_studio.levels.adaptation_quality import adaptation_quality

    settings.DIFFICULTY_READINGS = 1
    _adaptation_of(edition, 10)
    judges = ByChapter({"claude-opus-5-5": {8, 9, 10}, "gpt-6.1-sol": {8, 9, 10}})
    analyze_chapters(str(queue_analysis(str(edition.id)).id), provider=judges)

    quality = adaptation_quality(edition)

    assert quality["adaptation_above_chapters"] == [8, 9, 10]
    assert quality["adaptation_tolerated_chapters"] == []
    assert "Target B1 not achieved" in quality["adaptation_blocker"]


@pytest.mark.parametrize(
    "target, stored, judges, shown",
    [
        # one judge at the book's level: the chapter is shown there
        ("B1", "B2", ["B1", "B2"], "B1"),
        # a chapter of a B2 book one judge reads lower is still a chapter of a B2 book
        ("B2", "B2", ["B1", "B2"], "B2"),
        ("B1", "B1", ["A2", "B1"], "B1"),
        # every judge above the level: the nearer reading
        ("B1", "C1", ["B2", "C1"], "B2"),
        # every judge below it: as stored, never raised
        ("B1", "A2", ["A2", "A2"], "A2"),
        ("B2", "B1", ["B1", "B2"], "B1"),
        # an analysis that names no judges has one reading
        ("B1", "B2", [], "B2"),
        # an original has no target and is shown as stored
        (None, "C1", ["B2", "C1"], "C1"),
    ],
)
def test_a_chapter_is_shown_as_near_its_books_level_as_the_readings_come(
    target, stored, judges, shown
):
    from almonium_studio.difficulty.chapter_projections import shown_level

    difficulty = {
        "cefr_estimate": stored,
        "judges": [{"model": "judge", "level": level} for level in judges],
    }

    assert shown_level(difficulty, target=target) == shown


def test_however_many_chapters_one_judge_alone_reads_above_the_target_the_book_holds_it(
    edition, settings
):
    from almonium_studio.levels.adaptation_quality import adaptation_quality

    settings.DIFFICULTY_READINGS = 1
    _adaptation_of(edition, 10)
    # until 25 December 2026 more than one such chapter in ten held the book
    judges = ByChapter({"claude-opus-5-5": set(), "gpt-6.1-sol": {5, 6, 7, 8, 9, 10}})
    analyze_chapters(str(queue_analysis(str(edition.id)).id), provider=judges)

    quality = adaptation_quality(edition)

    assert quality["adaptation_blocker"] == ""
    assert quality["adaptation_above_chapters"] == []
    assert quality["adaptation_split_chapters"] == [5, 6, 7, 8, 9, 10]


def test_chapters_every_judge_reads_above_the_target_still_hold_the_book(edition, settings):
    from almonium_studio.levels.adaptation_quality import adaptation_quality

    settings.DIFFICULTY_READINGS = 1
    _adaptation_of(edition, 10)
    # chapters 8 to 10 are above for both; chapter 7 for one of them alone
    judges = ByChapter({"claude-opus-5-5": {8, 9, 10}, "gpt-6.1-sol": {7, 8, 9, 10}})
    analyze_chapters(str(queue_analysis(str(edition.id)).id), provider=judges)

    quality = adaptation_quality(edition)

    assert quality["adaptation_above_chapters"] == [8, 9, 10]
    assert quality["adaptation_split_chapters"] == [7]
    assert "Target B1 not achieved: 3 chapter(s)" in quality["adaptation_blocker"]
    # a chapter both judges read above the level is shown above it
    from almonium_studio.publishing.public_chapters import chapter_rows

    assert [row["cefrEstimate"] for row in chapter_rows(edition)[6:]] == ["B1", "B2", "B2", "B2"]


def test_a_cancelled_analysis_is_not_started_again_by_its_old_message(edition):
    judges = Judges({"claude-opus-5-5": "B2", "gpt-6.1-sol": "B2"})
    run = queue_analysis(str(edition.id))
    PipelineRun.objects.filter(pk=run.pk).update(status=PipelineRun.Status.CANCELLED)

    analyze_chapters(str(run.id), provider=judges)

    assert judges.bodies == []
    # asked for again, it is queued and read
    analyze_chapters(str(queue_analysis(str(edition.id)).id), provider=judges)
    assert len(judges.bodies) == 4


def test_a_chapter_the_judges_disagree_about_is_read_three_times_by_each(edition, settings):
    from almonium_studio.levels.adaptation_wording import check_chapter, wording_judges

    _adaptation_of(edition, 2)
    judges = ByChapter({"claude-opus-5-5": set(), "gpt-6.1-sol": {2}})

    for chapter in edition.chapters.order_by("sequence"):
        check_chapter(edition, chapter, provider=judges)

    # chapter 1: one reading each. Chapter 2: the first readings differ, so each judge reads
    # twice more, and its first reading is not paid for again.
    assert len(judges.bodies) == 2 + 2 + 4
    read = wording_judges(edition)
    assert sorted(read.values()) == [
        [("claude-opus-5-5", "B1"), ("gpt-6.1-sol", "B1")],
        [("claude-opus-5-5", "B1"), ("gpt-6.1-sol", "B2")],
    ]
    # asked again, nobody reads anything
    for chapter in edition.chapters.order_by("sequence"):
        check_chapter(edition, chapter, provider=judges)
    assert len(judges.bodies) == 8


def test_a_price_change_does_not_make_the_judges_read_again(edition, monkeypatch):
    """The price table changed five times in October 2026; each time every chapter was re-read."""

    from almonium_studio.levels import pilot_difficulty

    judges = Judges({"claude-opus-5-5": "B2", "gpt-6.1-sol": "C1"})
    analyze_chapters(str(queue_analysis(str(edition.id)).id), provider=judges)
    read = len(judges.bodies)

    monkeypatch.setattr(
        pilot_difficulty,
        "seat_prices",
        lambda provider, model: {"input": "99", "cached_input": "9", "output": "999"},
    )
    again = queue_analysis(str(edition.id))
    analyze_chapters(str(again.id), provider=judges)

    assert len(judges.bodies) == read
    assert analysis_context(edition)["projection_state"] == "complete"


def test_a_reading_ordered_before_a_price_change_is_filed_when_it_ends(edition, monkeypatch):
    """The plans' shares changed on 25 December 2026 with two books' readings under way: they
    ended well, were never filed, and the books were held as never read."""

    from almonium_studio.levels import pilot_difficulty

    run = queue_analysis(str(edition.id))
    monkeypatch.setattr(
        pilot_difficulty,
        "seat_prices",
        lambda provider, model: {"input": "99", "cached_input": "9", "output": "999"},
    )
    judges = Judges({"claude-opus-5-5": "B2", "gpt-6.1-sol": "C1"})
    analyze_chapters(str(run.id), provider=judges)

    assert analysis_context(edition)["projection_state"] == "complete"


NEWER = "claude-code:claude-opus-5-6,codex:gpt-6.2-sol"


@pytest.mark.parametrize("adaptation", [False, True])
def test_the_judges_next_versions_do_not_read_what_the_earlier_ones_read(
    edition, settings, adaptation
):
    """Opus 5.5 became 5.6 and GPT 6.1 sol became 6.2 sol on 22 December 2026, and every
    chapter the earlier versions had read counted as unread."""

    if adaptation:
        _adaptation_of(edition, 2)
    earlier = Judges({"claude-opus-5-5": "B1", "gpt-6.1-sol": "B1"})
    analyze_chapters(str(queue_analysis(str(edition.id)).id), provider=earlier)
    assert earlier.bodies

    settings.DIFFICULTY_JUDGES = NEWER
    newer = Judges({"claude-opus-5-6": "C2", "gpt-6.2-sol": "C2"})
    again = queue_analysis(str(edition.id))
    analyze_chapters(str(again.id), provider=newer)

    assert newer.bodies == []
    again.refresh_from_db()
    assert again.status == "succeeded"
    context = analysis_context(edition)
    assert context["projection_state"] == "complete"
    # the answers that stand say who gave them
    for row in context["chapter_projections"]:
        assert row["difficulty"]["max_level"] == "B1"
        assert [judge["model"] for judge in row["difficulty"]["judges"]] == [
            "claude-opus-5-5",
            "gpt-6.1-sol",
        ]


def test_after_the_judges_move_on_a_changed_paragraph_is_all_the_new_ones_read(edition, settings):
    from almonium_studio.levels.adaptation_wording import check_chapter

    chapter = _long_chapter(edition)
    earlier = Judges({"claude-opus-5-5": "B1", "gpt-6.1-sol": "B1"})
    check_chapter(edition, chapter, provider=earlier)
    assert len(earlier.bodies) == 3 * 2

    settings.DIFFICULTY_JUDGES = NEWER
    _correct_the_fourth_paragraph(chapter)
    newer = Judges({"claude-opus-5-6": "B1", "gpt-6.2-sol": "B1"})
    verdict = check_chapter(edition, chapter, provider=newer)

    # the second window of three, once by each; the other two are the earlier versions' answers
    assert _asked(newer, 0) == sorted(
        (model, ["c3.p3", "c3.p4"]) for model in ("claude-opus-5-6", "gpt-6.2-sol")
    )
    assert verdict["max_level"] == "B1" and len(verdict["windows"]) == 3


def test_a_model_named_as_discarded_is_read_again_and_only_that_one(edition, settings, monkeypatch):
    from almonium_studio.levels import pilot_difficulty

    earlier = Judges({"claude-opus-5-5": "B2", "gpt-6.1-sol": "C1"})
    analyze_chapters(str(queue_analysis(str(edition.id)).id), provider=earlier)

    settings.DIFFICULTY_JUDGES = NEWER
    monkeypatch.setattr(pilot_difficulty, "DISCARDED_JUDGE_MODELS", frozenset({"gpt-6.1-sol"}))
    newer = Judges({"claude-opus-5-6": "B2", "gpt-6.2-sol": "B2"})
    analyze_chapters(str(queue_analysis(str(edition.id)).id), provider=newer)

    # two chapters, read by the judge whose earlier answers were discarded; Claude's stand
    assert [body["model"] for body in newer.bodies] == ["gpt-6.2-sol"] * 2
    for row in analysis_context(edition)["chapter_projections"]:
        assert row["difficulty"]["judges"] == [
            {"model": "claude-opus-5-5", "level": "B2", "readings": ["B2"]},
            {"model": "gpt-6.2-sol", "level": "B2", "readings": ["B2"]},
        ]


def test_another_way_of_asking_is_another_question_whoever_answers(edition, settings):
    from almonium_studio.levels.pilot_difficulty import judge_specs, stands_for

    claude, gpt = judge_specs("en", wording=False)
    settings.DIFFICULTY_JUDGES = NEWER
    newer_claude, newer_gpt = judge_specs("en", wording=False)

    assert stands_for(claude, newer_claude) and stands_for(gpt, newer_gpt)
    # one judge's answer is never the other's
    assert not stands_for(claude, newer_gpt) and not stands_for(gpt, newer_claude)
    # the wording alone is not the whole rubric
    assert not stands_for(judge_specs("en", wording=True)[0], newer_claude)
    assert not stands_for(None, newer_claude)


def _marks(edition) -> list:
    from almonium_studio.publishing.public_chapters import chapter_rows

    edition.refresh_from_db()
    return [(row["analysisStatus"], row["cefrEstimate"]) for row in chapter_rows(edition)]


def _something_else_about_the_book_changes(edition):
    """The book is brought in again, a preface is put in front and the chapters are renamed."""

    Edition.objects.filter(pk=edition.pk).update(source_sha256="b" * 64)
    for chapter in edition.chapters.order_by("-sequence"):
        Chapter.objects.filter(pk=chapter.pk).update(
            sequence=chapter.sequence + 1, title=f"Chapter {chapter.sequence}"
        )


def test_a_chapter_is_out_of_date_only_when_its_own_words_change(edition):
    from almonium_studio.levels.adaptation_quality import judged_as_it_stands

    judges = Judges({"claude-opus-5-5": "B2", "gpt-6.1-sol": "C1"})
    analyze_chapters(str(queue_analysis(str(edition.id)).id), provider=judges)
    assert _marks(edition) == [("complete", "C1")] * 2

    _something_else_about_the_book_changes(edition)

    # the book's assessment is to be run again, and every chapter's level is still its own
    assert analysis_context(edition)["projection_state"] == "stale"
    assert _marks(edition) == [("complete", "C1")] * 2
    assert judged_as_it_stands(edition)

    edition.blocks.filter(block_id="c2.p1").update(text="Another sentence altogether.")

    # the chapter that reads differently keeps what was said of it, marked as out of date
    assert _marks(edition) == [("complete", "C1"), ("stale", "C1")]
    assert not judged_as_it_stands(edition)


@pytest.mark.parametrize("answers_here", [True, False])
def test_a_level_stored_before_its_words_were_kept_is_told_them(edition, answers_here):
    from almonium_studio.catalog.models import AIRun
    from almonium_studio.difficulty.chapter_projections import fill_words

    judges = Judges({"claude-opus-5-5": "B2", "gpt-6.1-sol": "C1"})
    analyze_chapters(str(queue_analysis(str(edition.id)).id), provider=judges)
    for artifact in edition.artifacts.filter(chapter__isnull=False):
        artifact.payload.pop("words_hash")
        artifact.save()
    if not answers_here:
        # a copy kept for readers brings the levels and the verdicts, not the answers
        AIRun.objects.filter(edition=edition).delete()
    _something_else_about_the_book_changes(edition)
    edition.blocks.filter(block_id="c2.p1").update(text="Another sentence altogether.")
    # as it was until 25 December 2026: the whole book out of date
    assert _marks(edition) == [("stale", "C1")] * 2

    counts = fill_words(edition)

    # the words are those the judges were sent, or those both judges' verdicts are for: one
    # chapter still has them, one does not
    other = "other words" if answers_here else "readings not here"
    assert counts == {"same words, marked out of date": 1, other: 1}
    assert _marks(edition) == [("complete", "C1"), ("stale", "C1")]
    assert judges.bodies and len(judges.bodies) == 4
    again = {"said already": 2} if answers_here else {"said already": 1, other: 1}
    assert fill_words(edition) == again


def test_readings_kept_under_the_old_price_bearing_identity_still_stand(edition):
    """What the judges read before prices left the identity is not read again after it."""

    from almonium_studio.difficulty.chapter_analysis import _hash, spec_identity

    judges = Judges({"claude-opus-5-5": "B2", "gpt-6.1-sol": "C1"})
    first = queue_analysis(str(edition.id))
    analyze_chapters(str(first.id), provider=judges)
    read = len(judges.bodies)
    # move every reading and the analysis itself back to the keys the old code used
    for run in PipelineRun.objects.filter(edition=edition).exclude(pk=first.pk):
        summary = run.summary
        seed = summary["text_hash"]
        spec = summary["spec"]
        blocks = None
        key, _, _ = run.idempotency_key.rpartition(":")
        from almonium_studio.difficulty.chapter_analysis import chapter_blocks

        chapter = edition.chapters.get(pk=summary["chapter_id"])
        blocks = chapter_blocks(chapter)
        count = summary.get("readings")
        legacy = _hash([seed, spec, blocks]) if count == 1 else _hash([seed, spec, blocks, count])
        run.idempotency_key = f"{key}:{legacy}"
        run.save(update_fields=["idempotency_key"])
    # the old analysis itself is gone (its plan hash carried the prices too)
    first.delete()
    assert analysis_context(edition)["projection_state"] == "pending"

    again = queue_analysis(str(edition.id))
    analyze_chapters(str(again.id), provider=judges)

    assert len(judges.bodies) == read
    assert analysis_context(edition)["projection_state"] == "complete"
    assert spec_identity(edition_spec(edition)["panel"][0]).get("pricing_per_million") is None


def test_a_stale_books_contents_read_its_text_once(edition):
    """The contents of a long book took two seconds: its text was loaded and decoded twice."""

    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    from almonium_studio.publishing.public_chapters import chapter_rows

    judges = Judges({"claude-opus-5-5": "B2", "gpt-6.1-sol": "B2"})
    analyze_chapters(str(queue_analysis(str(edition.id)).id), provider=judges)
    ContentBlock.objects.filter(edition=edition, block_id="c1.p1").update(text="Before dawn.")

    with CaptureQueriesContext(connection) as queries:
        rows = chapter_rows(edition)

    assert [(row["analysisStatus"], row["cefrEstimate"]) for row in rows] == [
        ("stale", "B2"),
        ("complete", "B2"),
    ]
    reads = [q["sql"] for q in queries if 'FROM "catalog_contentblock"' in q["sql"]]
    assert len(reads) == 1
    assert '"attributes"' not in reads[0] and '"sentences"' not in reads[0]


def _under_the_stricter_note(monkeypatch):
    """GPT reads as it did before it had a note of its own."""

    from almonium_studio.ai.chapter_analysis import WORDING_NOTE
    from almonium_studio.levels import pilot_difficulty

    with_note = pilot_difficulty._with_note
    monkeypatch.setattr(
        pilot_difficulty,
        "_with_note",
        lambda rubric, note, language: with_note(rubric, WORDING_NOTE, language),
    )


def test_gpt_reads_an_adaptation_with_a_note_of_its_own(edition):
    from almonium_studio.levels.pilot_difficulty import judge_specs, stricter_wording

    for language, versions in (("en", [5, 7]), ("de", [6, 8])):
        claude, gpt = judge_specs(language)
        assert [claude["prompt_version"], gpt["prompt_version"]] == versions
        assert "HOW OFTEN" in gpt["system_prompt"]
        assert "Raise it only for words" not in gpt["system_prompt"]
        assert "HOW OFTEN" not in claude["system_prompt"]
        # what GPT read with before is Claude's note, and Claude's own never changed
        assert stricter_wording(gpt)["system_prompt"] == claude["system_prompt"]
        assert stricter_wording(gpt)["prompt_version"] == claude["prompt_version"]
        assert stricter_wording(claude) is None
    # an original is read by the whole rubric, by both alike
    assert {spec["prompt_version"] for spec in judge_specs("en", wording=False)} == {3}


def test_gpts_new_note_asks_only_for_the_chapters_its_old_one_put_above_the_target(
    edition, monkeypatch
):
    from almonium_studio.levels.adaptation_wording import (
        carry_wording_forward,
        check_edition,
        wording_judges,
    )

    _adaptation_of(edition, 2)
    first, second = edition.chapters.order_by("sequence")
    before = ByChapter({"claude-opus-5-5": set(), "gpt-6.1-sol": {2}})
    with monkeypatch.context() as past:
        _under_the_stricter_note(past)
        check_edition(edition, provider=before)
        assert dict(wording_judges(edition)[str(second.id)])["gpt-6.1-sol"] == "B2"

    # chapter 1 held the level and stands as it was read; chapter 2 is open again
    assert set(wording_judges(edition)) == {str(first.id)}

    now = ByChapter({"claude-opus-5-5": set(), "gpt-6.1-sol": set()})
    check_edition(edition, provider=now)
    assert [body["model"] for body in now.bodies] == ["gpt-6.1-sol"]
    assert "HOW OFTEN" in now.bodies[0]["instructions"]
    assert wording_judges(edition) == {
        str(chapter.id): [("claude-opus-5-5", "B1"), ("gpt-6.1-sol", "B1")]
        for chapter in (first, second)
    }

    # the reading it made void does not keep the chapter from being carried over a small edit
    block = second.blocks.get()
    ContentBlock.objects.filter(pk=block.pk).update(text=block.text + "\n")
    assert [kept["sequence"] for kept in carry_wording_forward(edition)] == [2]
    check_edition(edition, provider=now)
    assert len(now.bodies) == 1


def test_a_judge_who_answers_in_another_language_is_asked_once_more(edition):
    spanish = (
        "Un viajero considera el camino antes del amanecer y piensa en todo lo que ha dejado "
        "atrás, en la casa de su padre y en los años que no volverán."
    )

    class Slips(Judges):
        def respond(self, body):
            answer = super().respond(body)
            if len(self.bodies) == 1:
                result = json.loads(answer["output"][0]["content"][0]["text"])
                result["spoiler_free_description"] = result["recap"] = spanish
                answer["output"][0]["content"][0]["text"] = json.dumps(result)
            return answer

    judges = Slips({"claude-opus-5-5": "B2", "gpt-6.1-sol": "B2"})

    run = queue_analysis(str(edition.id))
    analyze_chapters(str(run.id), provider=judges)

    run.refresh_from_db()
    assert run.status == "succeeded"
    # two chapters by two judges, and the one answer that was not in English asked for again
    assert len(judges.bodies) == 5
    refused = edition.ai_runs.get(status="failed")
    assert "did not validate as en" in refused.error
    assert refused.response_payload["rejected_analysis"]["recap"] == spanish


def _long_chapter(edition):
    """A third chapter of six long paragraphs, which the judges read in three windows of two."""

    chapter = Chapter.objects.create(edition=edition, sequence=3, title="3")
    for number in range(1, 7):
        ContentBlock.objects.create(
            edition=edition,
            chapter=chapter,
            sequence=number,
            block_id=f"c3.p{number}",
            block_type="paragraph",
            text=f"Ere dawn, traveler {number} considered the journey. " * 190,
        )
    _adaptation_of(edition, 2)
    return chapter


def _correct_the_fourth_paragraph(chapter):
    """Change a word in the fourth paragraph, which is in the second window of three."""

    block = chapter.blocks.get(block_id="c3.p4")
    ContentBlock.objects.filter(pk=block.pk).update(
        text=block.text.replace("considered", "weighed")
    )


def _asked(judges, since: int) -> list:
    """Who was asked since then, and about which paragraphs."""

    return sorted(
        (body["model"], [block["block_id"] for block in json.loads(body["input"])["blocks"]])
        for body in judges.bodies[since:]
    )


def _the_second_window(readings: int) -> list:
    return sorted(
        [(model, ["c3.p3", "c3.p4"]) for model in ("claude-opus-5-5", "gpt-6.1-sol")] * readings
    )


@pytest.mark.parametrize(("gpt", "readings"), [("B1", 1), ("B2", 3)])
def test_after_one_paragraph_changes_each_judge_reads_only_the_window_it_is_in(
    edition, gpt, readings
):
    """A corrected paragraph had both judges read every window of its chapter again."""

    from almonium_studio.levels.adaptation_wording import check_chapter

    chapter = _long_chapter(edition)
    judges = Judges({"claude-opus-5-5": "B1", "gpt-6.1-sol": gpt})
    check_chapter(edition, chapter, provider=judges)
    # three windows and two judges; where their first readings differ, each reads twice more
    read = len(judges.bodies)
    assert read == 3 * 2 * readings

    _correct_the_fourth_paragraph(chapter)
    verdict = check_chapter(edition, chapter, provider=judges)

    assert _asked(judges, read) == _the_second_window(readings)
    # the chapter's verdict is still made of all three windows
    assert verdict["max_level"] == gpt and len(verdict["windows"]) == 3
    # and the text as it stands now is not read again
    check_chapter(edition, chapter, provider=judges)
    assert len(judges.bodies) == read + 2 * readings


def test_a_price_change_does_not_make_the_judges_read_an_unchanged_window_again(
    edition, monkeypatch
):
    from almonium_studio.levels import pilot_difficulty
    from almonium_studio.levels.adaptation_wording import check_chapter

    chapter = _long_chapter(edition)
    judges = Judges({"claude-opus-5-5": "B1", "gpt-6.1-sol": "B1"})
    check_chapter(edition, chapter, provider=judges)
    read = len(judges.bodies)

    monkeypatch.setattr(
        pilot_difficulty,
        "seat_prices",
        lambda provider, model: {"input": "99", "cached_input": "9", "output": "999"},
    )
    _correct_the_fourth_paragraph(chapter)
    check_chapter(edition, chapter, provider=judges)

    assert _asked(judges, read) == _the_second_window(1)


def _file_as_before(chapter):
    """Move a chapter's readings to where they were filed until 24 December 2026.

    Each window's reading was filed under the whole chapter's text: the first reading under
    the text's single-reading name, a later one under the name of all the readings asked for
    and its own number. The judges' first readings are made by a run that asks for one, and
    the two more by a run that asks for three, in order.
    """

    from almonium_studio.catalog.models import AIRun
    from almonium_studio.difficulty.chapter_analysis import _hash, chapter_blocks, spec_identity
    from almonium_studio.levels.adaptation_wording import text_hash

    blocks = chapter_blocks(chapter)
    seed = text_hash(blocks)
    moved = 0
    for run in PipelineRun.objects.filter(
        processor_version="adaptation-wording-v1", summary__chapter_id=str(chapter.id)
    ):
        asked = spec_identity(run.summary["spec"])
        count = run.summary["readings"]
        first = _hash([seed, asked, blocks])
        identity = first if count == 1 else _hash([seed, asked, blocks, count])
        for place, made in enumerate(run.ai_runs.order_by("created_at")):
            data = made.request_payload["window"]
            reading = 1 if count == 1 else 2 + place // data["window_count"]
            key = [first, data] if reading == 1 else [identity, data, reading]
            AIRun.objects.filter(pk=made.pk).update(input_hash=_hash(key))
            moved += 1
    return moved


def test_readings_filed_under_the_whole_chapter_stand_when_another_window_changes(edition):
    """Every reading made before 24 December 2026 is filed that way, and none is paid twice."""

    from almonium_studio.levels.adaptation_wording import check_chapter

    chapter = _long_chapter(edition)
    # the judges differ, so each window has a first, a second and a third reading by each
    judges = Judges({"claude-opus-5-5": "B1", "gpt-6.1-sol": "B2"})
    check_chapter(edition, chapter, provider=judges)
    read = len(judges.bodies)
    assert _file_as_before(chapter) == read == 18

    _correct_the_fourth_paragraph(chapter)
    verdict = check_chapter(edition, chapter, provider=judges)

    assert _asked(judges, read) == _the_second_window(3)
    assert verdict["max_level"] == "B2"
    # each judge's verdict is made of nine different readings: no reading stands in for another
    for judge in PipelineRun.objects.filter(
        processor_version="adaptation-wording-v1",
        summary__chapter_id=str(chapter.id),
        summary__readings=3,
    ).order_by("-created_at")[:2]:
        assert len(set(judge.summary["assessment"]["ai_run_ids"])) == 9


def test_a_reading_that_broke_off_before_the_windows_had_names_of_their_own_is_taken_up(edition):
    """A reading in hand when the release went out finds its windows under their old names."""

    from almonium_studio.levels.adaptation_wording import check_chapter

    chapter = _long_chapter(edition)
    judges = Judges({"claude-opus-5-5": "B1", "gpt-6.1-sol": "B2"})
    check_chapter(edition, chapter, provider=judges)
    read = len(judges.bodies)
    assert _file_as_before(chapter) == read
    # the runs broke off before they had an assessment; what they had read is in the ledger
    for run in PipelineRun.objects.filter(processor_version="adaptation-wording-v1"):
        run.status = PipelineRun.Status.FAILED
        run.summary = {key: value for key, value in run.summary.items() if key != "assessment"}
        run.save(update_fields=["status", "summary"])

    verdict = check_chapter(edition, chapter, provider=judges)

    assert len(judges.bodies) == read
    assert verdict["max_level"] == "B2"


def test_a_worker_told_to_finish_leaves_the_chapters_it_has_not_begun_to_the_next(
    edition, monkeypatch
):
    first = Judges({"claude-opus-5-5": "B2", "gpt-6.1-sol": "C1"})
    # the worker is told to finish while the judges read the first chapter
    monkeypatch.setattr(handover, "asked", lambda: bool(first.bodies))
    run = queue_analysis(str(edition.id))

    with pytest.raises(handover.HandedOver):
        analyze_chapters(str(run.id), provider=first)

    # both judges finished the chapter in hand; the second chapter was not begun
    assert len(first.bodies) == 2
    run.refresh_from_db()
    # the run is given up at once, not when its lease runs out, and it did not fail
    assert run.status == PipelineRun.Status.QUEUED and not run.error

    monkeypatch.setattr(handover, "asked", lambda: False)
    second = Judges({"claude-opus-5-5": "B2", "gpt-6.1-sol": "C1"})
    analyze_chapters(str(run.id), provider=second)

    # the worker the job was sent to reads the chapter that was left, and only that
    assert len(second.bodies) == 2
    run.refresh_from_db()
    assert run.status == PipelineRun.Status.SUCCEEDED
