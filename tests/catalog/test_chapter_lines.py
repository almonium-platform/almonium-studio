"""A book stored in pieces is cut at its chapter lines for good, and what is filed by
paragraph stands."""

from __future__ import annotations

import pytest

from almonium_studio.alignment.parallel_content import pair_hash
from almonium_studio.api import reading
from almonium_studio.catalog.content_hashes import _edition_content_hash
from almonium_studio.catalog.models import (
    Chapter,
    ContentBlock,
    Edition,
    EditionArtifact,
    PipelineRun,
    Work,
)
from almonium_studio.levels.adaptation_quality import adaptation_blocker
from almonium_studio.publishing.served_chapters import served_chapters
from almonium_studio.sources.chapter_lines import recut_at_lines
from almonium_studio.translations.translation_review import REVIEW_VERSION, review_plan
from tests.catalog.test_served_chapters import ENGLISH, PIECES, _edition, _stored

pytestmark = pytest.mark.django_db
LINKS = EditionArtifact.Kind.SENTENCE_ALIGNMENT


@pytest.fixture
def original():
    work = Work.objects.create(slug="effi-briest", title="Effi Briest", author="Theodor Fontane")
    return _edition(work, "effi-briest-de-original", "de", PIECES)


@pytest.fixture
def translation(original):
    pieces = [[ENGLISH.get(text, "It was a long day. " * 9) for text in piece] for piece in PIECES]
    return _edition(
        original.work,
        "effi-briest-en-parallel",
        "en",
        pieces,
        source=original,
        kind="machine_translation",
    )


def _page(edition):
    return [
        (r["chapter"], r["chapter_title"], r["block_id"], r["text"])
        for r in reading.blocks(edition)
    ]


def _list(edition):
    return [(r["id"], r["sequence"], r["title"]) for r in reading.chapters(edition)]


def test_a_rehearsal_does_it_and_takes_it_back(original, translation):
    before = _stored(original), _stored(translation)

    counts = recut_at_lines(original)

    assert counts["editions"] == 2 and counts["pieces"] == 6 and counts["chapters"] == 6
    assert (_stored(original), _stored(translation)) == before


def test_the_chapters_are_stored_as_they_were_handed_out_and_no_paragraph_moves(
    original, translation
):
    pages = _page(original), _page(translation)
    lists = _list(original), _list(translation)
    words = _edition_content_hash(original), _edition_content_hash(translation)
    stamps = dict(ContentBlock.objects.values_list("pk", "updated_at"))

    recut_at_lines(original, apply=True)

    assert [(c.sequence, c.title) for c in original.chapters.order_by("sequence")] == [
        (0, "Erstes Kapitel"),
        (1, "Zweites Kapitel"),
        (2, "Drittes Kapitel"),
    ]
    assert list(translation.chapters.order_by("sequence").values_list("title", flat=True)) == [
        "Chapter One",
        "Chapter Two",
        "Chapter Three",
    ]
    # the book is cut as it is stored now, and reads exactly as it was handed out
    assert served_chapters(original) is None and served_chapters(translation) is None
    assert (_page(original), _page(translation)) == pages
    assert (_list(original), _list(translation)) == lists
    # the same words in the same order, and no paragraph was touched
    assert (_edition_content_hash(original), _edition_content_hash(translation)) == words
    assert dict(ContentBlock.objects.values_list("pk", "updated_at")) == stamps
    assert [
        list(chapter.blocks.order_by("sequence").values_list("sequence", flat=True))
        for chapter in original.chapters.order_by("sequence")
    ] == [[1, 2, 3], [1, 2, 3, 4, 5], [1, 2, 3]]


def test_a_sentence_link_goes_with_its_paragraph(original, translation):
    first = original.blocks.select_related("edition").get(block_id="c0.p5")
    second = translation.blocks.select_related("edition").get(block_id="c0.p5")
    piece = original.chapters.get(sequence=0)
    link = EditionArtifact.objects.create(
        edition=original,
        chapter=piece,
        kind=LINKS,
        input_hash=pair_hash(first, second),
        processor_version="offline",
        payload={"groups": []},
    )
    older = EditionArtifact.objects.create(
        edition=original,
        chapter=piece,
        kind=LINKS,
        input_hash="0" * 64,
        processor_version="offline",
        payload={"groups": []},
        is_current=False,
    )
    said = EditionArtifact.objects.create(
        edition=original,
        chapter=piece,
        kind=EditionArtifact.Kind.CHAPTER_SUMMARY,
        input_hash="1" * 64,
        processor_version="chapter-summary-v1",
        payload={"complete": True},
    )

    counts = recut_at_lines(original, apply=True)

    chapters = dict(original.chapters.values_list("sequence", "pk"))
    link.refresh_from_db()
    older.refresh_from_db()
    # c0.p5 is in the second chapter; the older link goes where most of its piece went
    assert link.chapter_id == chapters[1] and older.chapter_id == chapters[0]
    assert counts["sentence links kept"] == 1 and counts["older sentence links kept"] == 1
    # what was said of a piece is not said of a chapter: set aside, and kept in the run
    assert not EditionArtifact.objects.filter(pk=said.pk).exists()
    run = original.pipeline_runs.get(summary__recut="chapter-lines")
    assert run.summary["pieces"][0]["said"] == [
        {"kind": "chapter_summary", "payload": {"complete": True}}
    ]
    assert [piece["blocks"] for piece in run.summary["pieces"]][0] == [
        f"c0.p{n}" for n in range(1, 6)
    ]


def test_a_finished_review_stands_for_the_same_paragraphs(original, translation):
    stamp = review_plan(translation)["hash"]
    run = PipelineRun.objects.create(
        edition=translation,
        stage=PipelineRun.Stage.ADAPT,
        processor_version=REVIEW_VERSION,
        status=PipelineRun.Status.SUCCEEDED,
        input_hash=stamp,
        idempotency_key=f"{translation.pk}:{stamp}:review",
        summary={},
    )

    counts = recut_at_lines(original, apply=True)

    run.refresh_from_db()
    assert run.input_hash == review_plan(translation)["hash"] != stamp
    assert counts["reviews and audits carried"] == 1 and counts["finished checks standing"] == 1


def test_a_book_with_chapters_of_its_own_or_a_job_under_way_is_left(original):
    PipelineRun.objects.create(
        edition=original,
        stage=PipelineRun.Stage.LEXICAL,
        processor_version="x",
        status=PipelineRun.Status.RUNNING,
        input_hash="2" * 64,
        idempotency_key="busy",
    )
    with pytest.raises(ValueError, match="queued or running"):
        recut_at_lines(original, apply=True)
    PipelineRun.objects.all().delete()
    Chapter.objects.filter(edition=original, sequence=0).update(title="Vorwort")
    with pytest.raises(ValueError, match="chapters of its own"):
        recut_at_lines(original, apply=True)


@pytest.fixture
def level(original):
    edition = _edition(
        original.work,
        "effi-briest-de-original-b2",
        "de",
        PIECES,
        source=original,
        kind="adaptation",
    )
    Edition.objects.filter(pk=edition.pk).update(parallel_role="canonical")
    for block in edition.blocks.all():
        block.attributes = {"adaptation": {"target_level": "B2"}}
        block.save(update_fields=["attributes"])
    return edition


def _cut_record(edition, *, passed):
    return PipelineRun.objects.create(
        edition=edition,
        stage=PipelineRun.Stage.INGEST,
        processor_version="x",
        status=PipelineRun.Status.SUCCEEDED,
        input_hash="3" * 64,
        idempotency_key=f"{edition.pk}:chapter-lines:{passed}",
        summary={
            "recut": "chapter-lines",
            "level_passed": passed,
            "content": _edition_content_hash(edition),
        },
    )


def test_a_level_that_had_passed_stays_passed_until_a_word_of_it_changes(level):
    # its new chapters have no level yet, which holds any other level back
    assert "current difficulty estimates are required" in adaptation_blocker(level)

    record = _cut_record(level, passed=False)
    assert adaptation_blocker(level)

    record.delete()
    _cut_record(level, passed=True)
    assert adaptation_blocker(level) == ""

    block = level.blocks.get(block_id="c0.p2")
    block.text = "Es war ein kurzer Tag."
    block.save(update_fields=["text"])
    assert "current difficulty estimates are required" in adaptation_blocker(level)


def test_the_cut_writes_down_whether_the_level_had_passed_and_for_which_words(original, level):
    recut_at_lines(original, apply=True)

    run = level.pipeline_runs.get(summary__recut="chapter-lines")
    # this one had never been read by the judges
    assert run.summary["level_passed"] is False
    assert run.summary["content"] == _edition_content_hash(level)


def test_what_is_a_chapters_own_is_asked_again_for_the_chapters_there_are_now(
    original, translation, monkeypatch, settings, django_capture_on_commit_callbacks
):
    from almonium_studio.translations import translation_cefr

    EditionArtifact.objects.create(
        edition=original,
        chapter=original.chapters.get(sequence=0),
        kind=EditionArtifact.Kind.DIFFICULTY,
        input_hash="4" * 64,
        processor_version="chapter-difficulty-v1",
        payload={"complete": True},
    )
    by_piece = EditionArtifact.objects.create(
        edition=translation,
        kind=EditionArtifact.Kind.DIFFICULTY,
        input_hash="5" * 64,
        processor_version=translation_cefr.VERSION,
        payload={"chapters": {"0": {"cefr_estimate": "B2"}}},
    )
    settings.OPENAI_API_KEY = "test-key"
    asked = []
    # only the sending is caught: other modules hold these functions by name
    monkeypatch.setattr(
        "almonium_studio.difficulty.tasks.analyze_edition_chapters.delay",
        lambda pk: asked.append(("read", PipelineRun.objects.get(pk=pk).edition_id)),
    )
    monkeypatch.setattr(translation_cefr, "queue", lambda pk: asked.append(("level", pk)))
    monkeypatch.setattr(
        "almonium_studio.catalog.tasks.analyze_edition_lexicon.delay", lambda pk: None
    )

    rehearsed = recut_at_lines(original)
    assert asked == [] and translation_cefr.current(translation) == by_piece

    with django_capture_on_commit_callbacks(execute=True):
        counts = recut_at_lines(original, apply=True)

    assert asked == [("level", str(translation.pk)), ("read", original.pk)] or asked == [
        ("read", original.pk),
        ("level", str(translation.pk)),
    ]
    # a level filed by the pieces' numbers would be shown on other chapters
    assert translation_cefr.current(translation) is None
    assert EditionArtifact.objects.filter(pk=by_piece.pk, is_current=False).exists()
    assert counts["editions whose chapters are read again"] == 1
    assert counts["translation levels asked again"] == 1
    assert {k: v for k, v in rehearsed.items() if "local" not in k} == {
        k: v for k, v in counts.items() if "local" not in k
    }
