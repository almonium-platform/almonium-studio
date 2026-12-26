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
