"""Every chapter a reader is shown has a name, whatever the import left it without."""

from __future__ import annotations

import pytest

from almonium_studio.catalog.models import Chapter, ContentBlock, Edition, Work
from almonium_studio.languages import LANGUAGE_CODES
from almonium_studio.publishing.chapter_names import (
    CHAPTER,
    NOTES,
    names_for,
    without_the_name_twice,
)

pytestmark = pytest.mark.django_db
FRONT, BODY, BACK = Chapter.AnalysisRole.FRONT, Chapter.AnalysisRole.BODY, Chapter.AnalysisRole.BACK


def _book(chapters, *, language="de", title="Effi Briest"):
    """(title, role, [(block type, text, attributes)]) for each chapter."""

    work = Work.objects.create(slug=f"book-{language}", title=title, author="Author")
    edition = Edition.objects.create(
        work=work, slug=f"book-{language}", title=title, language=language, status="published"
    )
    for sequence, (name, role, blocks) in enumerate(chapters):
        chapter = Chapter.objects.create(
            edition=edition, sequence=sequence, title=name, analysis_role=role
        )
        for position, (kind, text, attributes) in enumerate(blocks, 1):
            ContentBlock.objects.create(
                edition=edition,
                chapter=chapter,
                block_id=f"c{sequence}.p{position}",
                sequence=position,
                block_type=kind,
                text=text,
                attributes=attributes,
            )
    return edition


def _prose(**attributes):
    return [("paragraph", "Es war einmal.", attributes)]


def test_every_language_a_book_can_be_in_has_its_words() -> None:
    assert set(CHAPTER) == set(NOTES) == set(LANGUAGE_CODES)
    assert all("{n}" in name for name in CHAPTER.values())


def test_an_unnamed_chapter_is_numbered_among_the_story_in_the_book_s_language():
    edition = _book(
        [
            ("", FRONT, _prose()),
            ("Erstes Kapitel", BODY, _prose()),
            ("", BODY, _prose()),
            ("", BACK, _prose()),
        ]
    )

    # the title page by the book's title, the second chapter of the story, the notes
    assert names_for(edition) == {0: "Effi Briest", 2: "Kapitel 2", 3: "Anmerkungen"}


def test_a_book_whose_chapters_all_have_titles_asks_for_nothing(django_assert_num_queries):
    edition = _book([("I", BODY, _prose()), ("II", BODY, _prose())])

    with django_assert_num_queries(1):
        assert names_for(edition) == {}


def test_a_book_that_is_one_text_is_called_by_its_title_and_its_later_parts_by_nothing():
    """Der Sandmann, cut by size into parts: the first is the book, the rest say "part 2 of 3"."""

    edition = _book([("", BODY, _prose()) for _ in range(3)], title="Der Sandmann")
    edition.chapters.filter(sequence__gt=0).update(continues=True)

    assert names_for(edition) == {0: "Der Sandmann"}


def test_a_part_label_the_import_kept_as_a_heading_names_its_chapter():
    edition = _book(
        [
            ("I", BODY, _prose()),
            ("", BODY, [("heading", "Zweiter Teil", {"part": True}), *_prose()]),
        ]
    )

    assert names_for(edition) == {1: "Zweiter Teil"}


def test_the_public_chapters_and_the_page_say_the_name(client):
    _book([("One", BODY, _prose()), ("", BODY, _prose())], language="en", title="A Book")

    chapters = client.get("/api/v1/public/editions/book-en/chapters/").json()
    blocks = client.get("/api/v1/public/editions/book-en/blocks/").json()

    assert [row["title"] for row in chapters] == ["One", "Chapter 2"]
    assert [row["chapter_title"] for row in blocks] == ["One", "Chapter 2"]
    # nothing is stored: the title is part of what the chapter's readings are filed under
    assert list(Chapter.objects.order_by("sequence").values_list("title", flat=True)) == ["One", ""]


def test_opening_lines_that_spell_the_title_are_not_said_again() -> None:
    def row(kind, text, title, chapter=0):
        return {"chapter": chapter, "chapter_title": title, "block_type": kind, "text": text}

    title = "CHAPTER II. THE GARDEN."
    page = [
        row("paragraph", "CHAPTER II.", title),
        row("paragraph", "THE GARDEN.", title),
        row("paragraph", "I should see the garden far better.", title),
        # one heading that is the title is the page's own to print once
        row("heading", "III", "III", 1),
        row("paragraph", "III", "III", 1),
        # an opening line that only begins like the title is the story
        row("paragraph", "Chapter", "Chapter 3", 2),
        row("paragraph", "and verse.", "Chapter 3", 2),
    ]

    assert [r["text"] for r in without_the_name_twice(page)] == [
        "I should see the garden far better.",
        "III",
        "III",
        "Chapter",
        "and verse.",
    ]
