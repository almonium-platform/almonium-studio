import json
from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.urls import reverse

from almonium_studio.catalog import book_worth
from almonium_studio.catalog.models import Edition, Work

pytestmark = pytest.mark.django_db


def book(slug, **kwargs):
    work = Work.objects.create(title=slug.title(), slug=slug, author="Writer")
    return Edition.objects.create(work=work, slug=f"{slug}-en", language="en", **kwargs)


def test_a_mark_writes_what_is_named_and_leaves_the_rest():
    work = book("marner").work

    book_worth.mark(work, tags=["accident", "school"], score=2, note="  An overnight batch ")
    book_worth.mark(work, second_score=3, no_spending=True)

    work.refresh_from_db()
    # the reasons keep the order of the list they are chosen from
    assert work.shelf_tags == ["school", "accident"]
    assert (work.shelf_score, work.shelf_second_score) == (2, 3)
    assert work.shelf_note == "An overnight batch" and work.no_spending

    book_worth.mark(work, score=0)
    assert Work.objects.get(pk=work.pk).shelf_score is None

    with pytest.raises(ValueError, match="Unknown reason: thriller"):
        book_worth.mark(work, tags=["thriller"])
    with pytest.raises(ValueError, match="from 1 to 5"):
        book_worth.mark(work, score=6)


def test_the_list_is_loaded_whole_or_not_at_all(tmp_path):
    book("marner"), book("carmilla", word_count=28_103)
    marks = tmp_path / "marks.json"
    marks.write_text(
        json.dumps(
            [
                {"slug": "carmilla", "score": 4, "second": 5, "tags": ["short", "horror"],
                 "note": "The vampire before Dracula", "hold": False},
                {"slug": "nobody", "score": 1},
            ]
        )
    )  # fmt: skip
    with pytest.raises(CommandError, match="No public book is called nobody"):
        call_command("book_worth", "load", str(marks))
    assert Work.objects.get(slug="carmilla").shelf_score is None

    marks.write_text(json.dumps(json.loads(marks.read_text())[:1]))
    call_command("book_worth", "load", str(marks))

    out = StringIO()
    call_command("book_worth", "list", stdout=out)
    listed = {row["slug"]: row for row in json.loads(out.getvalue())}
    assert listed["carmilla"]["score"] == 4 and listed["carmilla"]["second"] == 5
    assert listed["carmilla"]["words"] == 28_103 and listed["carmilla"]["tags"] == [
        "short",
        "horror",
    ]
    assert listed["marner"]["score"] is None


def test_the_page_shows_the_marks_and_saves_a_change(admin_client, client):
    weak, good = book("marner"), book("carmilla")
    book_worth.mark(weak.work, score=1, tags=["accident"], no_spending=True)
    book_worth.mark(good.work, score=4, tags=["horror"])

    assert client.get(reverse("catalog:book-worth")).status_code == 302
    page = admin_client.get(reverse("catalog:book-worth")).content.decode()
    assert page.index("Marner") < page.index("Carmilla")  # the weakest first
    assert "Came by accident" in page and "1 marked" in page
    only = admin_client.get(reverse("catalog:book-worth"), {"tag": "horror"}).content.decode()
    assert "Carmilla" in only and "Marner" not in only

    response = admin_client.post(
        reverse("catalog:book-worth-mark", args=[weak.work.pk]),
        {"score": "3", "tags": ["school"], "note": "Read in English schools", "query": "sort=best"},
    )
    assert response.status_code == 302 and "sort=best" in response.url
    weak.work.refresh_from_db()
    assert (weak.work.shelf_score, weak.work.shelf_tags) == (3, ["school"])
    assert weak.work.shelf_note == "Read in English schools" and not weak.work.no_spending

    detail = admin_client.get(reverse("catalog:edition-detail", args=[good.pk])).content.decode()
    assert "no more spending" not in detail


def test_a_level_nobody_confirmed_is_counted_and_never_shown_as_a_question_mark():
    original = book("marner")
    for level in ("B1", None):
        Edition.objects.create(
            work=original.work,
            slug=f"marner-en-{level}",
            language="en",
            edition_type="adaptation",
            cefr_level=level,
        )

    (row,) = book_worth.rows()

    assert (row["levels"], row["unconfirmed"]) == (["B1"], 1)
