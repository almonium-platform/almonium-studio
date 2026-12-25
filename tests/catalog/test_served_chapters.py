"""A book whose import found no chapter is handed out in the chapters its text names."""

from __future__ import annotations

import uuid

import pytest

from almonium_studio.api import reading
from almonium_studio.catalog.models import Chapter, ContentBlock, Edition, Work
from almonium_studio.publishing.served_chapters import (
    chapter_count,
    served_chapters,
    served_for,
    served_places,
)

pytestmark = pytest.mark.django_db
BODY = Chapter.AnalysisRole.BODY
LONG = "Es war ein langer Tag, und niemand im Haus wusste, was der Abend bringen würde. " * 3

# Three pieces cut by size; the book's three chapters begin at p1, p4 and p9.
PIECES = [
    ["Erstes Kapitel", LONG, LONG, "Zweites Kapitel", LONG],
    [LONG, LONG, LONG],
    ["Drittes Kapitel", LONG, LONG],
]
ENGLISH = {
    "Erstes Kapitel": "Chapter One",
    "Zweites Kapitel": "Chapter Two",
    "Drittes Kapitel": "Chapter Three",
}


def _edition(work, slug, language, pieces, *, source=None, titles=None, kind="original"):
    edition = Edition.objects.create(
        work=work,
        slug=slug,
        title="Effi Briest",
        language=language,
        status="published",
        source_edition=source,
        edition_type=kind,
        parallel_role="parallel" if source else "canonical",
    )
    number = 0
    for sequence, texts in enumerate(pieces):
        chapter = Chapter.objects.create(
            edition=edition,
            sequence=sequence,
            title=(titles or {}).get(sequence, ""),
            analysis_role=BODY,
        )
        for position, text in enumerate(texts, 1):
            number += 1
            ContentBlock.objects.create(
                edition=edition,
                chapter=chapter,
                block_id=f"c0.p{number}",
                sequence=position,
                block_type="paragraph",
                text=text,
                align_group=uuid.uuid5(uuid.NAMESPACE_URL, f"{work.slug}:{number}"),
                sentences=[{"start": 0, "end": len(text)}],
            )
    return edition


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


def _stored(edition):
    return [
        (chapter.sequence, chapter.title, block.block_id, block.sequence, block.text)
        for chapter in edition.chapters.order_by("sequence")
        for block in chapter.blocks.order_by("sequence")
    ]


def test_the_book_is_handed_out_in_the_chapters_its_lines_name(original):
    before = _stored(original)

    cut = served_chapters(original)

    assert [(c.sequence, c.title, c.stored) for c in cut.chapters] == [
        (0, "Erstes Kapitel", 0),
        (1, "Zweites Kapitel", 0),
        (2, "Drittes Kapitel", 2),
    ]
    # the second chapter goes on through the whole of the second piece
    assert [cut.of_block[f"c0.p{n}"] for n in range(1, 12)] == [0, 0, 0, 1, 1, 1, 1, 1, 2, 2, 2]
    assert chapter_count(original) == 3
    # nothing stored is touched: the pieces are what everything paid for is filed under
    assert _stored(original) == before


def test_the_page_says_each_chapter_s_name_once(original):
    rows = reading.blocks(original)

    assert [(row["chapter"], row["chapter_title"], row["block_id"]) for row in rows] == [
        (0, "Erstes Kapitel", "c0.p2"),
        (0, "Erstes Kapitel", "c0.p3"),
        (1, "Zweites Kapitel", "c0.p5"),
        (1, "Zweites Kapitel", "c0.p6"),
        (1, "Zweites Kapitel", "c0.p7"),
        (1, "Zweites Kapitel", "c0.p8"),
        (2, "Drittes Kapitel", "c0.p10"),
        (2, "Drittes Kapitel", "c0.p11"),
    ]


def test_the_chapter_list_names_them_and_calls_none_a_part(original):
    rows = reading.chapters(original)

    assert [(row["sequence"], row["title"], row["part"]) for row in rows] == [
        (0, "Erstes Kapitel", None),
        (1, "Zweites Kapitel", None),
        (2, "Drittes Kapitel", None),
    ]
    assert len({row["id"] for row in rows}) == 3
    assert rows == reading.chapters(original)  # the same ids every time


def test_a_translation_is_cut_at_the_same_paragraphs_and_named_in_its_own_words(
    original, translation
):
    cut = served_chapters(translation)

    assert [c.title for c in cut.chapters] == ["Chapter One", "Chapter Two", "Chapter Three"]
    assert cut.of_block == served_chapters(original).of_block
    assert set(served_for([original, translation])) == {original.id, translation.id}


def test_what_is_kept_by_piece_goes_to_the_chapter_that_holds_most_of_it(original):
    cut = served_chapters(original)
    stored = [
        {
            "sequence": sequence,
            "analysisStatus": "complete",
            "cefrEstimate": level,
            "descriptions": [f"piece {sequence}"],
        }
        for sequence, level in enumerate(["C1", "B2", "C2"])
    ]

    rows = cut.rows(stored)

    # the first piece is mostly the first chapter, the second wholly the second chapter's
    assert [row["descriptions"] for row in rows] == [["piece 0"], ["piece 1"], ["piece 2"]]
    assert [row["cefrEstimate"] for row in rows] == ["C1", "B2", "C2"]
    assert cut.most_of() == {0: 0, 1: 1, 2: 2}


def test_a_guide_links_each_recap_once_to_a_chapter_a_reader_is_given():
    work = Work.objects.create(slug="tod", title="Der Tod in Venedig", author="Thomas Mann")
    edition = _edition(
        work,
        "tod-de-original",
        "de",
        [["Erstes Kapitel", LONG], [LONG, LONG], [LONG, "Zweites Kapitel", LONG, LONG]],
    )
    cut = served_chapters(edition)
    recaps = [{"sequence": n, "heading": f"H{n}", "recap": f"R{n}."} for n in range(3)]

    # the first two pieces are the first chapter's: their recaps are read as one
    assert cut.guide_chapters(recaps) == [
        {"sequence": 0, "heading": "H0 · H1", "recap": "R0. R1."},
        {"sequence": 1, "heading": "H2", "recap": "R2."},
    ]


def test_the_cast_is_what_was_met_in_the_pieces_wholly_read(original):
    cut = served_chapters(original)

    # the second chapter begins in the first piece: nothing is wholly read before it
    assert cut.stored_at() == {0: 0, 1: 0, 2: 2}
    assert [cut.stored_through(n) for n in range(3)] == [-1, 1, 2]


def test_a_chapter_s_words_are_those_that_stand_in_it(original, monkeypatch):
    def words(edition, chapter):
        block = {0: "c0.p5", 1: "c0.p6", 2: "c0.p10"}[chapter.sequence]
        return {
            "chapterId": str(chapter.id),
            "chapterSequence": chapter.sequence,
            "status": "ready",
            "words": [
                {"lemma": f"wort{chapter.sequence}", "blockId": block},
                {"lemma": "anfang", "blockId": "c0.p2"},
            ],
        }

    monkeypatch.setattr("almonium_studio.dictionary.public_vocabulary.public_vocabulary", words)

    answer = reading.vocabulary(original, "1")

    assert answer["chapterSequence"] == 1
    assert answer["chapterId"] == served_chapters(original).by_sequence[1].id
    # "anfang" stands in the first chapter, though the piece it is kept under reaches here
    assert [word["lemma"] for word in answer["words"]] == ["wort0", "wort1"]


def test_a_single_paragraph_is_placed_without_reading_the_book(
    original, translation, django_assert_max_num_queries
):
    with django_assert_max_num_queries(9):
        places = served_places(
            [(original.id, "c0.p2"), (original.id, "c0.p7"), (translation.id, "c0.p10")]
        )

    assert places == {
        (original.id, "c0.p2"): 0,
        (original.id, "c0.p7"): 1,
        (translation.id, "c0.p10"): 2,
    }


def test_rows_of_two_editions_side_by_side_are_cut_as_the_first_is(original):
    cut = served_chapters(original)
    rows = [
        {"chapter": 0, "chapter_title": "", "primary_block_id": "c0.p3", "front": True},
        {"chapter": 0, "chapter_title": "", "block_type": "separator"},
        {"chapter": 0, "chapter_title": "", "primary_block_id": "c0.p4"},
    ]

    cut.blocks(rows)

    assert [(row["chapter"], row["chapter_title"]) for row in rows] == [
        (0, "Erstes Kapitel"),
        (0, "Erstes Kapitel"),
        (1, "Zweites Kapitel"),
    ]
    assert "front" not in rows[0]


def test_what_stands_before_the_first_chapter_is_the_book_s_title_page():
    work = Work.objects.create(slug="vor", title="Effi Briest", author="Theodor Fontane")
    edition = _edition(
        work,
        "vor-de-original",
        "de",
        [["Theodor Fontane", "Erstes Kapitel", LONG], ["Zweites Kapitel", LONG]],
    )

    cut = served_chapters(edition)

    assert [(c.sequence, c.title, c.front) for c in cut.chapters] == [
        (0, "Effi Briest", True),
        (1, "Erstes Kapitel", False),
        (2, "Zweites Kapitel", False),
    ]


def test_a_book_with_a_chapter_of_its_own_or_one_such_line_is_left_as_it_is_stored():
    work = Work.objects.create(slug="named", title="Named", author="Author")
    named = _edition(work, "named-de-original", "de", PIECES, titles={0: "Vorwort"})
    other = Work.objects.create(slug="one-line", title="One Line", author="Author")
    one_line = _edition(other, "one-line-de-original", "de", [["Erstes Buch", LONG], [LONG, LONG]])

    assert served_chapters(named) is None
    assert served_chapters(one_line) is None
    assert served_for([named, one_line]) == {}
    assert chapter_count(one_line) == 2
    assert [row["chapter"] for row in reading.blocks(one_line)] == [0, 0, 1, 1]


def test_a_name_found_later_for_a_stored_chapter_ends_the_cut(original):
    Chapter.objects.filter(edition=original, sequence=1).update(found_title="Ein Name")

    assert served_chapters(original) is None


def test_the_public_routes_speak_in_the_chapters_a_reader_is_given(client, original, translation):
    slug, other = original.slug, translation.slug

    assert client.get("/api/v1/public/editions/chapter-sequences/").json() == {
        slug: [0, 1, 2],
        other: [0, 1, 2],
    }
    titles = [
        row["title"] for row in client.get(f"/api/v1/public/editions/{other}/chapters/").json()
    ]
    assert titles == ["Chapter One", "Chapter Two", "Chapter Three"]
    assert client.get(f"/api/v1/public/editions/{slug}/characters/", {"through": 2}).json() == []
    assert (
        client.get(f"/api/v1/public/editions/{slug}/characters/", {"through": 3}).status_code == 404
    )
    words = client.get(f"/api/v1/public/editions/{slug}/chapters/2/vocabulary/").json()
    assert words["chapterSequence"] == 2
    assert client.get(f"/api/v1/public/editions/{slug}/chapters/3/vocabulary/").status_code == 404


def test_two_editions_side_by_side_are_read_in_the_same_chapters(client, original, translation):
    rows = client.get(
        f"/api/v1/public/editions/{original.slug}/parallel/{translation.slug}/"
    ).json()["blocks"]

    assert [
        (row["chapter"], row["chapter_title"])
        for row in rows
        if row["primary_block_id"] in ("c0.p3", "c0.p8", "c0.p11")
    ] == [
        (0, "Erstes Kapitel"),
        (1, "Zweites Kapitel"),
        (2, "Drittes Kapitel"),
    ]
