"""A chapter left inside another begins at its heading again, and a lost heading is put back."""

import json

import pytest
from django.core.management import CommandError, call_command

from almonium_studio.alignment.parallel_content import inherited_pairs, pair_hash
from almonium_studio.catalog.models import AIRun, ContentBlock, Edition, EditionArtifact
from almonium_studio.levels.adaptation_quality import adaptation_blocker
from almonium_studio.publishing.public_chapters import chapter_outline, public_chapters
from almonium_studio.sources.text_cleanup import Cleaning, clean
from tests.catalog.test_chapter_cut import book  # noqa: F401
from tests.catalog.test_panel_analysis import edition  # noqa: F401
from tests.catalog.test_text_cleanup import (  # noqa: F401
    family,
    sentences_without_the_language_library,
)

pytestmark = pytest.mark.django_db
INSIDE = "c2.p2"  # the second block of the third chapter, a heading here


@pytest.fixture
def swallowed(family):  # noqa: F811
    ContentBlock.objects.filter(edition__in=family, block_id=INSIDE).update(block_type="heading")
    return family


@pytest.fixture
def asked(monkeypatch):
    calls = []
    monkeypatch.setattr(
        "almonium_studio.difficulty.chapter_analysis.queue_analysis",
        lambda pk: calls.append(("read", pk)),
    )
    monkeypatch.setattr(
        "almonium_studio.translations.translation_cefr.queue",
        lambda pk: calls.append(("level", pk)),
    )
    return calls


def _stored(one):
    return list(
        one.blocks.order_by("chapter__sequence", "sequence").values_list(
            "chapter__sequence", "chapter__title", "sequence", "block_id", "text"
        )
    )


def test_a_rehearsal_changes_nothing(swallowed, asked):
    before = [_stored(one) for one in swallowed]

    counts = clean(swallowed[0], Cleaning(reason="x", splits=[INSIDE]))

    assert counts["chapters begun at their heading"] == 1
    assert [_stored(one) for one in swallowed] == before and asked == []


def test_the_chapter_begins_at_its_heading_in_every_edition_and_the_rest_stands(
    swallowed, asked, django_capture_on_commit_callbacks
):
    original, level, translation = swallowed
    before = {one.pk: public_chapters(one) for one in swallowed}
    words = [[(row[3], row[4]) for row in _stored(one)] for one in swallowed]
    paid, passed = AIRun.objects.count(), adaptation_blocker(level) == ""

    with django_capture_on_commit_callbacks(execute=False):
        clean(original, Cleaning(reason="x", splits=[INSIDE]), apply=True)

    assert AIRun.objects.count() == paid
    assert [[(row[3], row[4]) for row in _stored(one)] for one in swallowed] == words
    for one in swallowed:
        rows, was = public_chapters(one), before[one.pk]
        assert [row["sequence"] for row in rows] == [0, 1, 2, 3, 4, 5]
        assert rows[:2] == was[:2]
        # everything after the cut keeps its reading, one number further on
        assert rows[4:] == [{**row, "sequence": row["sequence"] + 1} for row in was[3:]]
        assert rows[3]["title"] == one.blocks.get(block_id=INSIDE).text
        assert rows[3]["cefrEstimate"] is None and rows[3]["descriptions"] == []
        # the reading of the two chapters together is not passed off as the first one's
        assert one.is_parallel_translation or rows[2]["analysisStatus"] != "complete"
    assert chapter_outline(translation) == [[0], [1], [2], [3], [4], [5]]
    # the level holds the words it was passed for
    assert (adaptation_blocker(Edition.objects.get(pk=level.pk)) == "") == passed


def test_the_sentence_links_go_with_their_paragraphs(swallowed, asked):
    original, _, translation = swallowed
    count = EditionArtifact.objects.filter(kind="sentence_alignment").count()

    clean(original, Cleaning(reason="x", splits=[INSIDE]), apply=True)

    assert EditionArtifact.objects.filter(kind="sentence_alignment").count() == count
    for first, second in inherited_pairs(original, translation):
        link = EditionArtifact.objects.get(
            edition=original, kind="sentence_alignment", input_hash=pair_hash(first, second)
        )
        assert link.chapter_id == first.chapter_id


def test_only_what_changed_is_read_again(
    swallowed, asked, monkeypatch, django_capture_on_commit_callbacks
):
    monkeypatch.setattr("almonium_studio.sources.text_cleanup._follow_up", lambda *_: None)
    original, level, translation = swallowed
    EditionArtifact.objects.create(
        edition=translation,
        kind="difficulty",
        processor_version="translation-cefr-v1",
        input_hash="1" * 64,
        payload={"chapters": {str(n): {"cefr_estimate": f"B{1 + n % 2}"} for n in range(5)}},
    )
    with django_capture_on_commit_callbacks(execute=True):
        clean(original, Cleaning(reason="x", splits=[INSIDE]), apply=True)

    assert sorted(asked) == sorted(
        [("read", str(original.pk)), ("read", str(level.pk)), ("level", str(translation.pk))]
    )
    # the old level is shown under the new numbers until the new one is there
    assert [row["cefrEstimate"] for row in public_chapters(translation)] == [
        "B1",
        "B2",
        "B1",
        None,
        "B2",
        "B1",
    ]


def test_a_lost_heading_is_put_back_and_names_the_chapter(family, asked, tmp_path):  # noqa: F811
    original, level, translation = family
    for one in family:
        one.chapters.filter(sequence=3).update(title="")
    given = {
        "c3.p1": {
            original.slug: ["CAPÍTULO I", "EL MOLINO"],
            level.slug: ["CAPÍTULO I", "EL MOLINO"],
            translation.slug: ["CHAPTER ONE", "THE MILL"],
        }
    }
    path = tmp_path / "headings.json"
    path.write_text(json.dumps(given), encoding="utf-8")
    before = {one.pk: public_chapters(one) for one in family}

    call_command("restore_chapters", original.slug, headings=str(path), apply=True)

    for one in family:
        chapter = one.chapters.get(sequence=3)
        opening = list(chapter.blocks.order_by("sequence").values_list("text", "block_type"))[:2]
        lines = given["c3.p1"][one.slug]
        assert opening == [(line, "heading") for line in lines] and chapter.title == lines[0]
        # nothing said of any chapter is lost by it
        assert [{**row, "title": ""} for row in public_chapters(one)] == [
            {**row, "title": ""} for row in before[one.pk]
        ]
    groups = {one.blocks.get(chapter__sequence=3, sequence=1).align_group for one in family}
    assert len(groups) == 1


def test_what_cannot_be_cut_is_refused(swallowed, tmp_path):
    original = swallowed[0]
    with pytest.raises(ValueError, match="no heading c2.p1"):
        clean(original, Cleaning(reason="x", splits=["c2.p1"]))
    ContentBlock.objects.filter(edition__in=swallowed, block_id="c3.p1").update(
        block_type="heading"
    )
    with pytest.raises(ValueError, match="begins its chapter already"):
        clean(original, Cleaning(reason="x", splits=["c3.p1"]))
    path = tmp_path / "headings.json"
    path.write_text(json.dumps({"c3.p1": {original.slug: ["I"]}}), encoding="utf-8")
    with pytest.raises(CommandError, match="same headings in each"):
        call_command("restore_chapters", original.slug, headings=str(path))
