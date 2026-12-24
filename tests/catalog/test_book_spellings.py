"""The spellings of the published books, as the host's nightly word list asks for them."""

import json
from io import StringIO

import pytest
from django.core.management import call_command

from almonium_studio.catalog.management.commands.book_spellings import spellings
from almonium_studio.catalog.models import Chapter, ContentBlock, Edition, Work


def test_a_capital_that_opens_a_sentence_is_told_from_one_inside_it():
    found = spellings(["Harker left. “Dreary Harker!” said he.", "The half-open door"])
    assert found["Harker"] == [2, 1] and found["Dreary"] == [1, 1] and found["The"] == [1, 1]
    assert found["half-open"] == [1, 0] and found["left"] == [1, 0]


def _edition(slug, text, *, work=None, status=Edition.Status.PUBLISHED, visibility="public"):
    work = work or Work.objects.create(
        slug=slug, title=slug, author="A", original_language="en", visibility=visibility
    )
    edition = Edition.objects.create(
        work=work, slug=slug, title=slug, author="A", language="en", status=status
    )
    for sequence, (role, words) in enumerate(
        ((Chapter.AnalysisRole.BODY, text), ("back", "Notes")), 1
    ):
        chapter = Chapter.objects.create(edition=edition, sequence=sequence, analysis_role=role)
        ContentBlock.objects.create(
            edition=edition,
            chapter=chapter,
            block_id=f"p{sequence}",
            sequence=1,
            block_type=ContentBlock.BlockType.PARAGRAPH,
            text=words,
        )
    return work


@pytest.mark.django_db
def test_only_the_story_of_published_public_books_is_counted_and_a_book_counts_once():
    work = _edition("one", "a lamp and a lamp")
    _edition("one-b1", "a lamp", work=work)
    _edition("two", "a lamp")
    _edition("draft", "a candle", status=Edition.Status.DRAFT)
    _edition("mine", "a secret", visibility="private")
    out = StringIO()
    call_command("book_spellings", language="en", stdout=out)
    told = json.loads(out.getvalue())
    assert told["texts"] == 3 and told["words"]["lamp"] == [4, 0, 2]
    assert not {"candle", "secret", "Notes"} & set(told["words"])
