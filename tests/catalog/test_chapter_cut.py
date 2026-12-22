"""A school edition's English matter leaves the original and its levels; the story stays read."""

from uuid import UUID, uuid4

import pytest
from django.core.management import CommandError, call_command
from django.db import transaction

from almonium_studio.catalog import promotion
from almonium_studio.catalog.adaptation_quality import adaptation_blocker, judged_as_it_stands
from almonium_studio.catalog.chapter_analysis import analyze_chapters, queue_analysis
from almonium_studio.catalog.chapter_cut import cut_chapters
from almonium_studio.catalog.models import (
    AIRun,
    Chapter,
    ContentBlock,
    Edition,
    EditionArtifact,
    PipelineRun,
    TextQualityFinding,
)
from almonium_studio.catalog.offline_sentence_alignment import _digest, processor_version
from almonium_studio.catalog.parallel_content import inherited_pairs, pair_hash
from almonium_studio.catalog.public_chapters import public_chapters
from almonium_studio.processing.sentence_correspondence import VERSION
from tests.catalog.test_panel_analysis import ByChapter, Judges, edition  # noqa: F401

pytestmark = pytest.mark.django_db

MODEL = "sentence-transformers/LaBSE"
# title, blocks; chapters 1 and 4 are the editor's, and the dedication's first line hangs off 1
CHAPTERS = (
    ("El sombrero", ["Ere, el sombrero."]),
    ("INTRODUCTION", ["Ere the author was born in Guadix.", "AL SEÑOR"]),
    ("D. JOSÉ", ["Ere, D. José.", "Dedico esta obra."]),
    ("I", ["Ere, de cuándo sucedió la cosa.", "Fin."]),
    ("VOCABULARY", ["Ere, chusco, m., joker."]),
)


@pytest.fixture
def book(edition, settings, monkeypatch):  # noqa: F811
    """An original and its B1, read by the judges of their day, the paragraphs linked."""

    for task in ("align_edition_sentences", "analyze_edition_lexicon"):
        monkeypatch.setattr(f"almonium_studio.catalog.tasks.{task}.delay", lambda _: None)
    settings.DIFFICULTY_READINGS = 1
    edition.chapters.all().delete()
    level = Edition.objects.create(
        work=edition.work,
        slug="judged-en-b1",
        language="en",
        edition_type=Edition.EditionType.ADAPTATION,
        source_edition=edition,
        source_sha256="b" * 64,
        status=Edition.Status.PUBLISHED,
    )
    Edition.objects.filter(pk=edition.pk).update(status=Edition.Status.PUBLISHED)
    edition.refresh_from_db()
    groups = {}
    for which, one in enumerate((edition, level), 1):
        for number, (title, texts) in enumerate(CHAPTERS):
            # ids run against the order of the chapters: an import writes rows by id
            chapter = Chapter.objects.create(
                id=UUID(int=which * 1000 - number), edition=one, sequence=number, title=title
            )
            for place, text in enumerate(texts, 1):
                name = f"c{number}.p{place}"
                ContentBlock.objects.create(
                    edition=one,
                    chapter=chapter,
                    block_id=name,
                    sequence=place,
                    block_type="paragraph",
                    text=text,
                    sentences=[{"id": f"{name}.s1", "start": 0, "end": len(text)}],
                    align_group=groups.setdefault(name, uuid4()),
                )
    level.blocks.update(attributes={"adaptation": {"target_level": "B1"}})
    # the editor's two chapters are what makes the original read C1
    judges = ByChapter({"claude-opus-5-5": set(), "gpt-6.1-sol": set()})
    analyze_chapters(str(queue_analysis(str(level.pk)).pk), provider=judges)
    analyze_chapters(
        str(queue_analysis(str(edition.pk)).pk),
        provider=Judges({"claude-opus-5-5": "B2", "gpt-6.1-sol": "B2"}),
    )
    rows = inherited_pairs(edition, level)
    links = PipelineRun.objects.create(
        edition=edition,
        stage="align",
        status="succeeded",
        idempotency_key="links",
        input_hash=_digest(rows),
        processor_version=processor_version(MODEL),
        summary={"secondary_id": str(level.pk), "model": MODEL, "method": VERSION},
    )
    for left, right in rows:
        EditionArtifact.objects.create(
            edition=edition,
            chapter=left.chapter,
            kind="sentence_alignment",
            input_hash=pair_hash(left, right),
            processor_version=links.processor_version,
            pipeline_run=links,
            payload={"groups": [{"primary": [0], "secondary": [0], "certain": True}]},
        )
    # other judges read books today
    settings.DIFFICULTY_JUDGES = "claude-code:claude-opus-5-6,codex:gpt-6.2-sol"
    return edition, level


def _contents(one):
    return [
        (chapter.sequence, chapter.title, [block.text for block in chapter.blocks.all()])
        for chapter in one.chapters.prefetch_related("blocks")
    ]


def test_the_chapters_leave_both_editions_and_the_rest_keeps_its_readings_and_links(book):
    original, level = book
    finding = TextQualityFinding.objects.create(
        edition=level,
        block=level.blocks.get(block_id="c4.p1"),
        code="test",
        message="An English gloss.",
        original_text="joker",
        confidence=0.9,
    )
    paid = AIRun.objects.count()
    # a translation that failed before its first paragraph holds nothing to cut
    Edition.objects.create(
        work=original.work,
        slug="judged-uk-parallel",
        language="uk",
        edition_type=Edition.EditionType.MACHINE_TRANSLATION,
        parallel_role=Edition.ParallelRole.PARALLEL,
        source_edition=original,
        status=Edition.Status.FAILED,
    )
    said = {row["title"]: row["descriptions"] for row in public_chapters(level)}

    cut_chapters(original, {1, 4}, keep=["c1.p2"], apply=True)

    for one in book:
        one.refresh_from_db()
        assert _contents(one) == [
            (0, "El sombrero", ["Ere, el sombrero."]),
            (1, "D. JOSÉ", ["AL SEÑOR", "Ere, D. José.", "Dedico esta obra."]),
            (2, "I", ["Ere, de cuándo sucedió la cosa.", "Fin."]),
        ]
        assert one.word_count == 18
        assert judged_as_it_stands(one)
        assert [row["analysisStatus"] for row in public_chapters(one)] == ["complete"] * 3
        archived = one.pipeline_runs.get(summary__has_key="chapters_cut").summary
        assert [chapter["title"] for chapter in archived["chapters_cut"]] == [
            "INTRODUCTION",
            "VOCABULARY",
        ]
        assert archived["chapters_cut"][1]["blocks"] == [
            ["c4.p1", "paragraph", "Ere, chusco, m., joker."]
        ]
        # the book's summary speaks of the chapters that are left
        summary = one.artifacts.get(kind="difficulty", chapter=None, is_current=True).payload
        assert (summary["chapters_total"], summary["complete"]) == (3, True)
    assert adaptation_blocker(level) == ""
    assert all(row["descriptions"] == said[row["title"]] for row in public_chapters(level))
    assert AIRun.objects.count() == paid
    finding.refresh_from_db()
    assert finding.status == TextQualityFinding.Status.SUPERSEDED

    # the links of the paragraphs that stay are the ones the new pass will find
    rows = inherited_pairs(original, level)
    kept = original.artifacts.filter(kind="sentence_alignment", is_current=True)
    assert len(rows) == 6
    assert set(kept.values_list("input_hash", flat=True)) == {
        pair_hash(*pair) for pair in rows if pair[0].block_id != "c1.p2"
    }
    queued = original.pipeline_runs.get(stage="align", status="queued")
    assert queued.input_hash == _digest(rows)
    assert queued.summary["local_only"]


def test_a_second_cut_still_finds_the_readings(book):
    original, level = book
    cut_chapters(original, {4}, apply=True)
    PipelineRun.objects.filter(status="queued").update(status="succeeded")

    assert cut_chapters(original, {1}, apply=True)["analyses carried"] == 2
    assert judged_as_it_stands(original) and judged_as_it_stands(level)


def test_a_preview_changes_nothing(book, capsys):
    before = [_contents(one) for one in book]
    runs = PipelineRun.objects.count()

    call_command("cut_chapters", "judged-en", "1", "4-4", keep=["c1.p2"])

    assert "blocks cut: 4" in capsys.readouterr().out
    assert [_contents(one) for one in book] == before
    assert PipelineRun.objects.count() == runs


def test_an_edition_that_does_not_mirror_the_original_stops_the_cut(book):
    original, level = book
    level.blocks.filter(block_id="c4.p1").update(block_id="other")

    with pytest.raises(CommandError, match="judged-en-b1 does not mirror"):
        call_command("cut_chapters", "judged-en", "4", apply=True)

    assert original.chapters.count() == len(CHAPTERS)


def test_every_chapter_or_an_unknown_one_is_refused(book):
    for wanted in ({0, 1, 2, 3, 4}, {9}, set()):
        with pytest.raises(ValueError, match="no such chapters"):
            cut_chapters(book[0], wanted, apply=True)


def test_the_shorter_book_lands_over_the_longer_copy(book):
    """Renumbered chapters take places other rows still hold when the bundle arrives."""

    original, level = book
    with transaction.atomic():
        cut_chapters(original, {1, 4}, keep=["c1.p2"], apply=True)
        PipelineRun.objects.filter(status="queued").delete()
        expected = [_contents(one) for one in book]
        archive = promotion.export_bundle(level, reader=True)
        transaction.set_rollback(True)
    assert original.chapters.count() == len(CHAPTERS)

    promotion.import_bundle(archive)

    assert [_contents(Edition.objects.get(pk=one.pk)) for one in book] == expected
    landed = public_chapters(Edition.objects.get(pk=level.pk))
    assert [row["analysisStatus"] for row in landed] == ["complete"] * 3


def test_a_cut_under_a_translation_is_refused(book):
    original, level = book
    translation = Edition.objects.create(
        work=original.work,
        slug="judged-uk-parallel",
        language="uk",
        edition_type=Edition.EditionType.MACHINE_TRANSLATION,
        parallel_role=Edition.ParallelRole.PARALLEL,
        source_edition=original,
    )
    chapter = Chapter.objects.create(edition=translation, sequence=0)
    ContentBlock.objects.create(
        edition=translation, chapter=chapter, block_id="c0.p1", sequence=1, text="Капелюх."
    )

    with pytest.raises(ValueError, match="under a translation"):
        cut_chapters(original, {4}, apply=True)
