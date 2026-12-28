import re
import sys
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def no_resting_plan_accounts():
    """A plan account that refused in one test must not rest into the next."""

    from almonium_studio.ai import cli_calls

    cli_calls._resting_until.clear()
    yield
    cli_calls._resting_until.clear()


@pytest.fixture(autouse=True)
def no_worker_told_to_finish(request, monkeypatch):
    """A test's job runs in no worker, so none was told to finish; a test says when one is.

    The real question looks for a file (jobs/handover.py), and a job that asks it between
    calls made in threads lets another thread run there: tests that count on the order of
    their fake calls saw another order two runs in three.
    """

    if "flag_files" in request.fixturenames:
        # tests/test_handover.py asks the real question, of a directory of its own
        return
    from almonium_studio.jobs import handover

    monkeypatch.setattr(handover, "asked", lambda: False)


@pytest.fixture(autouse=True)
def pieces_one_after_another():
    """A test's data is in a transaction no other thread sees, and its fake calls are counted
    in order. A test of the threads themselves turns them on."""

    from almonium_studio.jobs import side_by_side

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(side_by_side, "in_threads", lambda: False)
        yield


@pytest.fixture(autouse=True)
def no_library_is_asked(monkeypatch):
    """No test looks a title up in a real library; one about the lookup answers it itself."""

    from almonium_studio.translations import known_titles

    def refuse(*args, **kwargs):
        raise known_titles.requests.ConnectionError("no library in a test")

    monkeypatch.setattr(known_titles.requests, "get", refuse)


@pytest.fixture(autouse=True)
def no_remembered_vectors():
    """Fake embeddings from one test must not answer for the same text in the next."""

    from almonium_studio.processing import sentence_correspondence

    sentence_correspondence._vectors.clear()
    yield
    sentence_correspondence._vectors.clear()


@pytest.fixture(autouse=True)
def no_budget_check_without_a_database(request, monkeypatch):
    """A provider's unit test has no database to read caps from; a database test checks them."""

    if request.node.get_closest_marker("django_db") or {"db", "transactional_db"} & set(
        request.fixturenames
    ):
        return
    from almonium_studio.spending import budgets

    monkeypatch.setattr(budgets, "check", lambda *args, **kwargs: None)


_TESTS = str(Path(__file__).resolve().parent)
_CODE = str(Path(__file__).resolve().parents[1] / "src" / "almonium_studio")
_WRITES = re.compile(r"^\s*(INSERT INTO|UPDATE|DELETE FROM)\s", re.IGNORECASE)
_BOOK_TEXT = re.compile(
    r'^\s*(UPDATE|DELETE FROM)\s+"catalog_(contentblock|chapter)"', re.IGNORECASE
)


def _asked_from_code(*, whole: bool = False) -> str | None:
    """Where in ``src`` a statement was asked for; None when a test or a migration asked.

    ``whole`` gives the calls that led there, the first one first: a lock asked for too
    late is moved up into one of them.
    """

    frame = sys._getframe(1)
    ours = []
    while frame is not None:
        name = frame.f_code.co_filename
        if name.startswith(_TESTS) and name != __file__ or "/migrations/" in name:
            break
        if name.startswith(_CODE) and not name.endswith("book_lock.py"):
            ours.append(f"{name[len(_CODE) + 1 :]}:{frame.f_lineno} {frame.f_code.co_name}")
            if not whole:
                break
        frame = frame.f_back
    return " > ".join(reversed(ours)) or None


@pytest.fixture(autouse=True)
def book_text_is_written_under_the_books_lock(request):
    """Code that changes a paragraph or a chapter holds the book's lock, taken first.

    The tests run on SQLite, where the lock itself is nothing (catalog/book_lock.py), so the
    rule is held here: every statement of a database test is looked at. An UPDATE or DELETE
    of paragraphs or chapters that code under ``src`` asked for, in a transaction that did
    not take the lock, fails the test. So does a lock asked for after that transaction had
    written. What a test writes itself to set its scene is not looked at.

    A transaction is told by its savepoints: the test's own transaction is the outermost,
    the code's is the first savepoint in it. Code a test calls with no transaction of its
    own holds a lock it takes to the end of the test.
    """

    if not (
        request.node.get_closest_marker("django_db")
        or {"db", "transactional_db"} & set(request.fixturenames)
    ):
        yield
        return
    from django.db import connection

    from almonium_studio.catalog import book_lock

    taken: list[tuple] = []
    wrote: set[str] = set()
    faults: list[str] = []

    def held(now: tuple) -> bool:
        return any(now[: len(at)] == at for at in taken)

    def take(keys):
        now = tuple(connection.savepoint_ids)
        if now and now[0] in wrote and not held(now):
            faults.append(f"the lock asked for after a write: {_asked_from_code(whole=True)}")
        taken.append(now)

    def look(execute, sql, params, many, context):
        if _WRITES.match(sql) and (where := _asked_from_code()):
            now = tuple(connection.savepoint_ids)
            if now:
                wrote.add(now[0])
            if _BOOK_TEXT.match(sql) and not held(now):
                faults.append(f"book text written without the lock: {where}")
        return execute(sql, params, many, context)

    real = book_lock._take
    book_lock._take = take
    try:
        with connection.execute_wrapper(look):
            yield faults  # tests/test_book_lock.py reads what was found, and empties it
    finally:
        book_lock._take = real
    if faults:
        pytest.fail("\n".join(sorted(set(faults))))


class _FakeToken:
    def __init__(self, text, idx, pos, lemma, tag):
        self.text, self.idx, self.pos_, self.lemma_, self.tag_ = text, idx, pos, lemma, tag
        self.is_alpha = text.isalpha()


class _FakeSentence:
    def __init__(self, text, start, tokens):
        self.text, self.start_char, self._tokens = text, start, tokens

    def __iter__(self):
        return iter(self._tokens)


class _FakeDocument:
    def __init__(self, sents):
        self.sents = sents


class FakeSentencePipeline:
    """Stands in for a spaCy pipeline: a sentence ends at . ! ?, words are tagged from a table.

    ``tags`` gives a written form (small letters) its part of speech, headword and fine tag; a
    word not in the table is no noun, verb, adjective or adverb. ``read`` counts the texts.
    """

    def __init__(self, tags=None):
        self.tags = tags or {}
        self.read = 0

    def pipe(self, texts, batch_size=64):
        import re

        for text in texts:
            self.read += 1
            sents = []
            for found in re.finditer(r"\S[^.!?]*[.!?]+[”\"’“]*", text):
                tokens = []
                for part in re.finditer(r"\w+|[^\w\s]", found.group()):
                    word = part.group()
                    pos, lemma, tag = self.tags.get(word.lower(), ("X", word.lower(), ""))
                    tokens.append(_FakeToken(word, found.start() + part.start(), pos, lemma, tag))
                sents.append(_FakeSentence(found.group(), found.start(), tokens))
            yield _FakeDocument(sents)


@pytest.fixture
def sentence_pipeline():
    return FakeSentencePipeline


@pytest.fixture(autouse=True)
def no_example_sentences_queued(monkeypatch):
    """A publication in a test must not hand work to whatever broker this machine runs."""

    from almonium_studio.dictionary import tasks as dictionary_tasks

    monkeypatch.setattr(dictionary_tasks.build_book_examples, "delay", lambda *args: None)
