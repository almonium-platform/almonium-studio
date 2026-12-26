"""One writer of a book's text at a time (catalog/book_lock.py).

The lock itself is PostgreSQL's and the tests run on SQLite, so what is held here is the
rule around it: which book a call names, that every test is watched for text written
without the lock (the fixture in ``conftest.py``), and that the watching finds what it is
there to find.
"""

from __future__ import annotations

import ast
import uuid
from pathlib import Path

import pytest

from almonium_studio.catalog import book_lock
from almonium_studio.catalog.models import Chapter, ContentBlock, Edition, Work

SRC = Path(__file__).resolve().parents[1] / "src"
TEXT = {"ContentBlock", "Chapter", "blocks", "chapters"}


def _book(editions: int = 1) -> list[ContentBlock]:
    work = Work.objects.create(slug=f"w{uuid.uuid4().hex[:8]}", title="Book")
    made = []
    for number in range(editions):
        edition = Edition.objects.create(
            work=work, slug=f"e{number}{uuid.uuid4().hex[:8]}", language="en"
        )
        chapter = Chapter.objects.create(edition=edition, sequence=1)
        made.append(
            ContentBlock.objects.create(
                edition=edition,
                chapter=chapter,
                block_id="c1.b1",
                sequence=1,
                block_type="paragraph",
                text="Hello.",
            )
        )
    return made


def _as_code(body: str):
    """``run`` of this source, as if it stood in a file under ``src``."""

    scope = {}
    exec(compile(body, str(SRC / "almonium_studio" / "made_up.py"), "exec"), scope)
    return scope["run"]


HEAD = (
    "from django.db import transaction\n"
    "from almonium_studio.catalog import book_lock\n"
    "from almonium_studio.catalog.models import ContentBlock, Edition\n"
    "def run(block):\n"
    "    with transaction.atomic():\n"
)
CHANGE = "        ContentBlock.objects.filter(pk=block.pk).update(text='Changed.')\n"
LOCK = "        book_lock.take(block.edition)\n"
OTHER = "        Edition.objects.filter(pk=block.edition_id).update(title='Named')\n"


@pytest.mark.django_db
def test_a_paragraph_changed_without_the_lock_is_found(book_text_is_written_under_the_books_lock):
    found = book_text_is_written_under_the_books_lock
    _as_code(HEAD + CHANGE)(_book()[0])
    assert found == ["book text written without the lock: made_up.py:6 run"]
    found.clear()


@pytest.mark.django_db
def test_a_chapter_removed_without_the_lock_is_found(book_text_is_written_under_the_books_lock):
    found = book_text_is_written_under_the_books_lock
    block = _book()[0]
    block.delete()
    _as_code(HEAD + "        block.chapter.delete()\n")(block)
    assert found == ["book text written without the lock: made_up.py:6 run"]
    found.clear()


@pytest.mark.django_db
def test_a_paragraph_changed_under_the_lock_passes(book_text_is_written_under_the_books_lock):
    _as_code(HEAD + LOCK + CHANGE)(_book()[0])
    assert book_text_is_written_under_the_books_lock == []


@pytest.mark.django_db
def test_the_lock_ends_with_its_transaction(book_text_is_written_under_the_books_lock):
    found = book_text_is_written_under_the_books_lock
    block = _book()[0]
    _as_code(HEAD + LOCK + CHANGE)(block)
    _as_code(HEAD + CHANGE)(block)
    assert found == ["book text written without the lock: made_up.py:6 run"]
    found.clear()


@pytest.mark.django_db
def test_the_lock_asked_for_after_a_write_is_found(book_text_is_written_under_the_books_lock):
    found = book_text_is_written_under_the_books_lock
    _as_code(HEAD + OTHER + LOCK + CHANGE)(_book()[0])
    assert found == ["the lock asked for after a write: made_up.py:7 run"]
    found.clear()


@pytest.mark.django_db
def test_what_a_test_writes_itself_is_not_looked_at(book_text_is_written_under_the_books_lock):
    block = _book()[0]
    ContentBlock.objects.filter(pk=block.pk).update(text="Set by the test.")
    assert book_text_is_written_under_the_books_lock == []


@pytest.mark.django_db
def test_every_edition_of_a_book_names_the_same_lock(monkeypatch):
    asked = []
    monkeypatch.setattr(book_lock, "_take", asked.append)
    first, second = _book(editions=2)
    other = _book()[0]
    book_lock.take(first.edition)
    book_lock.take(second.edition_id)
    book_lock.take(str(first.edition_id), second.edition)
    book_lock.take_works(first.edition.work)
    book_lock.take_works(first.edition.work_id)
    assert len(asked) == 5 and all(keys == asked[0] and len(keys) == 1 for keys in asked)
    book_lock.take(other.edition)
    assert asked[5] != asked[0]


@pytest.mark.django_db
def test_an_edition_that_is_gone_names_no_book(monkeypatch):
    asked = []
    monkeypatch.setattr(book_lock, "_take", asked.append)
    book_lock.take(uuid.uuid4())
    book_lock.take(None)
    assert asked == []


def test_two_books_are_taken_in_one_order_however_they_are_named(monkeypatch):
    asked = []
    monkeypatch.setattr(book_lock, "_take", asked.append)
    one, two = uuid.uuid4(), uuid.uuid4()
    book_lock.take_works(one, two)
    book_lock.take_works(two, one, two)
    assert asked[0] == asked[1] == sorted(asked[0])
    assert len(asked[0]) == 2


def test_a_books_lock_is_the_same_number_in_every_process():
    assert book_lock._key("00000000-0000-0000-0000-000000000001") == book_lock._key(
        uuid.UUID(int=1)
    )
    assert -(2**63) <= book_lock._key(uuid.uuid4()) < 2**63


def _row_locks_before_the_book(source: str) -> list[str]:
    """Functions that lock paragraphs or chapters before, or without, taking the book."""

    late = []
    for function in ast.walk(ast.parse(source)):
        if not isinstance(function, ast.FunctionDef):
            continue
        locks, takes = [], []
        for node in ast.walk(function):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
                continue
            target = node.func.value
            if node.func.attr == "select_for_update":
                named = {
                    getattr(part, "id", None) or getattr(part, "attr", None)
                    for part in ast.walk(target)
                }
                if named & TEXT:
                    locks.append(node.lineno)
            elif isinstance(target, ast.Name) and target.id == "book_lock":
                takes.append(node.lineno)
        if locks and (not takes or min(takes) > min(locks)):
            late.append(function.name)
    return late


def test_whatever_locks_paragraphs_or_chapters_takes_the_book_first():
    """A job that locks the text only to read it whole writes none of it, so the fixture
    does not see it (and SQLite takes no row locks). Held here, on the source."""

    late = [
        f"{path.relative_to(SRC)}: {name}"
        for path in sorted(SRC.rglob("*.py"))
        for name in _row_locks_before_the_book(path.read_text())
    ]
    assert not late, "locks paragraphs or chapters before the book's lock: " + ", ".join(late)


def test_the_finder_finds_a_row_lock_before_the_book():
    lock = "    list(ContentBlock.objects.select_for_update(no_key=True).filter(pk=1))\n"
    take = "    book_lock.take(edition)\n"
    assert _row_locks_before_the_book("def f(edition):\n" + lock) == ["f"]
    assert _row_locks_before_the_book("def f(edition):\n" + lock + take) == ["f"]
    assert _row_locks_before_the_book("def f(edition):\n" + take + lock) == []
    chapters = "    list(edition.chapters.select_for_update(no_key=True))\n"
    assert _row_locks_before_the_book("def f(edition):\n" + chapters) == ["f"]
    runs = "    Run.objects.select_for_update(no_key=True).get(pk=1)\n"
    assert _row_locks_before_the_book("def f(edition):\n" + runs) == []
