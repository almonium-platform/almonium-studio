import hashlib
import hmac
import json

import pytest

from almonium_studio.catalog.models import Chapter, ContentBlock, Edition, Work
from almonium_studio.dictionary import book_senses as jobs
from almonium_studio.languages import LANGUAGE_CODES
from almonium_studio.processing import book_senses as resolver
from almonium_studio.processing.sense_instructions import GUIDANCE, instructions


def test_every_book_language_has_its_own_instructions():
    assert GUIDANCE.keys() == LANGUAGE_CODES
    assert len(set(GUIDANCE.values())) == len(LANGUAGE_CODES)
    assert "aufstehen" in instructions("de-DE")
    assert "离合词" in instructions("zh")
    assert "suru" in instructions("jpn")


def german_window():
    words = [("steht", 0, 5), ("früh", 6, 10), ("auf", 11, 14)]
    return [{"text": "steht früh auf", "tokens": [(1, "steht"), (2, "früh"), (3, "auf")]}], words


def units():
    return {
        "units": [
            {
                "parts": [1, 3],
                "kind": "lexical",
                "headword": "aufstehen",
                "meaning": "das Bett verlassen",
            },
            {"parts": [2], "kind": "lexical", "headword": "früh", "meaning": "bei Tagesbeginn"},
        ]
    }


@pytest.mark.parametrize(
    ("bank", "choices", "expected"),
    [
        ({"stehen": [("other", "stehen", "VERB", "stehen")]}, [], "missing_entry"),
        ({"aufstehen": [("chosen", "aufstehen", "VERB", "das Bett verlassen")]}, [1], "matched"),
        ({"aufstehen": [("other", "aufstehen", "VERB", "sich erheben")]}, [0], "missing_sense"),
    ],
)
def test_separable_verb_keeps_only_its_own_parts_and_senses(bank, choices, expected):
    def ask(request):
        assert "aufstehen" in request["instructions"]
        return json.dumps(
            units() if request["schema"] == resolver.UNIT_SCHEMA else {"choices": choices}
        )

    results = resolver.resolve_window(
        "de", *german_window(), ask=ask, lookup=lambda lang, words: bank
    )
    assert results[0]["parts"] == [(0, 5), (11, 14)]
    assert results[0]["status"] == expected
    if expected == "matched":
        assert results[0]["senseId"] == "chosen"
    else:
        assert results[0]["meaning"] == "das Bett verlassen"


def test_partial_model_output_cannot_be_published():
    with pytest.raises(ValueError, match="after correction"):
        resolver.resolve_window(
            "de", *german_window(), ask=lambda r: '{"units":[]}', lookup=lambda *_: {}
        )


@pytest.mark.django_db
@pytest.mark.parametrize(
    "edition_type", [Edition.EditionType.ORIGINAL, Edition.EditionType.ADAPTATION]
)
def test_manual_request_queues_current_chapter_map_and_adopts_gateway_request(
    monkeypatch, django_capture_on_commit_callbacks, edition_type
):
    from almonium_studio.dictionary import tasks as dictionary_tasks

    work = Work.objects.create(slug="test", original_language="de")
    edition = Edition.objects.create(
        work=work,
        slug="test-de",
        language="de",
        edition_type=edition_type,
        status=Edition.Status.PUBLISHED,
    )
    chapter = Chapter.objects.create(edition=edition, sequence=1)
    block = ContentBlock.objects.create(
        edition=edition, chapter=chapter, block_id="p", sequence=1, text="steht früh auf"
    )
    dispatched = []
    monkeypatch.setattr(dictionary_tasks.resolve_book_chapter, "delay", dispatched.append)
    with django_capture_on_commit_callbacks(execute=True):
        jobs.queue_edition(edition)
    run = edition.pipeline_runs.get()
    assert dispatched == [str(run.pk)]
    from types import SimpleNamespace

    requests = []
    monkeypatch.setattr(
        jobs.outside_calls, "queue", lambda req: requests.append(req) or SimpleNamespace(pk="one")
    )
    monkeypatch.setattr(
        jobs.outside_calls,
        "answer_of",
        lambda _: {"status": "completed", "text": json.dumps(units())},
    )
    monkeypatch.setattr(resolver, "windows", lambda *_: iter([german_window()]))
    monkeypatch.setattr(jobs.sense_candidates, "lookup", lambda *_: {})
    assert jobs.advance(run.pk) == 15
    while jobs.advance(run.pk) is not None:
        pass
    assert len(requests) == 1
    artifact = chapter.artifacts.get(is_current=True)
    assert artifact.payload["blocks"]["p"][0]["parts"] == [[0, 5], [11, 14]]
    from uuid import uuid4

    from almonium_studio.catalog.models import LexiconGap
    from almonium_studio.dictionary import book_enrichment

    assert jobs.queue_edition(edition) == 0
    assert LexiconGap.objects.count() == 2
    chosen = str(uuid4())
    monkeypatch.setattr(jobs.sense_candidates, "lookup", lambda *_a, **_k: {})
    claim = book_enrichment.take()
    assert claim["headword"] == "aufstehen"
    assert claim["parts"] == [[0, 5], [11, 14]]
    result = dict(key=claim["key"], claim=claim["claim"], state="matched", sense=chosen)
    assert not book_enrichment.finish({**result, "claim": str(uuid4())})
    with pytest.raises(ValueError, match="not been published"):
        book_enrichment.finish(result)
    monkeypatch.setattr(jobs.sense_candidates, "lookup", lambda *_: {"aufstehen": [(chosen,)]})
    assert book_enrichment.finish(result)
    assert not book_enrichment.finish(result)
    artifact.refresh_from_db()
    assert artifact.payload["blocks"]["p"][0]["senseId"] == chosen
    assert artifact.payload["blocks"]["p"][1]["status"] == "missing_entry"
    assert jobs.reader_spans(edition) == {
        "p": [
            {"start": 0, "end": 5, "senseId": chosen, "unit": 1},
            {"start": 11, "end": 14, "senseId": chosen, "unit": 1},
        ]
    }
    from almonium_studio.publishing.reader_copy import supplements

    expected = jobs.reader_spans(edition)
    edition.reader_supplements = supplements(edition)
    assert jobs.reader_spans(edition, chapter) == expected
    assert "headword" not in str(edition.reader_supplements["book_senses"])
    edition.reader_supplements = None
    block.text = "anders"
    block.save()
    assert jobs.reader_spans(edition) == {}
    jobs.queue_edition(edition)
    changed = edition.pipeline_runs.exclude(pk=run.pk).get()
    block.text = "wieder anders"
    block.save()
    assert jobs.advance(changed.pk) is None
    changed.refresh_from_db()
    assert changed.status == "cancelled"
    work.visibility = Work.Visibility.PRIVATE
    work.save()
    assert jobs.queue_edition(edition) == 0


@pytest.mark.parametrize(
    ("language", "sentence", "words", "parts", "headword"),
    [
        ("ja", "電話をかけた。", ["電話", "を", "かけ", "た"], [1, 2, 3], "電話をかける"),
        ("en", "Turn it down.", ["Turn", "it", "down"], [1, 3], "turn down"),
        ("de", "Eine Haustür.", ["Eine", "Haustür"], [2], "Haustür"),
    ],
)
def test_gaps_preserve_source_offsets_with_or_without_spaces(
    language, sentence, words, parts, headword
):
    tokens = []
    end = 0
    for word in words:
        start = sentence.index(word, end)
        end = start + len(word)
        tokens.append((word, start, end))
    prompt_input = [{"text": sentence, "tokens": list(enumerate(words, 1))}]
    identified = [{"parts": parts, "headword": headword, "meaning": "test", "kind": "lexical"}]
    identified.extend(
        {"parts": [i], "headword": word, "meaning": "", "kind": "skip"}
        for i, word in enumerate(words, 1)
        if i not in parts
    )
    results = resolver.resolve_window(
        language,
        prompt_input,
        tokens,
        ask=lambda _: json.dumps({"units": identified}),
        lookup=lambda *_: {},
    )
    gap = next(row for row in results if row["status"] == "missing_entry")
    assert [sentence[a:b] for a, b in gap["parts"]] == [words[i - 1] for i in parts]
    assert gap["headword"] == headword


def test_language_without_spacy_class_uses_multilingual_tokenizer(monkeypatch, settings):
    import sys
    from types import SimpleNamespace

    from almonium_studio.processing import nlp

    def blank(code):
        if code == "mt":
            raise ImportError("No spaCy language class for mt")
        assert code == "xx"
        return SimpleNamespace(add_pipe=lambda name: None)

    monkeypatch.setitem(sys.modules, "spacy", SimpleNamespace(blank=blank))
    settings.NLP_SPACY_MODELS = {}
    assert nlp._spacy_pipeline.__wrapped__("mt") is not None


@pytest.mark.django_db
def test_writer_endpoint_requires_studio_secret(client, monkeypatch):
    monkeypatch.setenv("ALMONIUM_STUDIO_PUBLISHER_SECRET", "enrichment-test")
    path = "/api/v1/internal/book-enrichment/"
    assert client.post(path, {"action": "take"}, content_type="application/json").status_code == 403
    response = client.post(
        path,
        {"action": "take"},
        content_type="application/json",
        HTTP_X_ALMONIUM_STUDIO_SECRET="enrichment-test",
    )
    assert response.json() == {"job": None}


def test_a_studio_told_where_the_dictionary_is_asks_it_and_not_a_database(settings, monkeypatch):
    settings.LEXICON_URL = "https://lexicon.example.test/v1"
    settings.LEXICON_SECRET = "asker"
    asked = []

    class Answer:
        def __init__(self, words):
            self.words = words

        status_code = 200

        def raise_for_status(self):
            pass

        def json(self):
            row = {"sense": "s1", "lemma": "Haus", "pos": "NOUN", "definition": "A building."}
            return {"candidates": [{"word": w, "headword": "Haus", **row} for w in self.words]}

    def post(url, data, headers, timeout):
        assert url == "https://lexicon.example.test/v1/internal/lexicon/sense-candidates"
        stamp = headers["X-Almonium-Studio-Timestamp"].encode()
        expected = hmac.new(b"asker", stamp + b"." + data, hashlib.sha256).hexdigest()
        assert headers["X-Almonium-Studio-Signature"] == expected
        asked.append(json.loads(data)["words"])
        return Answer(asked[-1])

    monkeypatch.setattr(jobs.sense_candidates.requests, "post", post)
    words = [f"w{n}" for n in range(501)]

    found = jobs.sense_candidates.lookup("de", words, with_headword=True)

    assert [len(batch) for batch in asked] == [500, 1]
    assert found["w500"] == [("s1", "Haus", "NOUN", "A building.", "Haus")]
    assert jobs.sense_candidates.lookup("de", ["haus"])["haus"] == [
        ("s1", "Haus", "NOUN", "A building.")
    ]


def test_a_dictionary_that_is_away_is_waited_out_and_a_refusal_is_not(settings, monkeypatch):
    import requests

    from almonium_studio.dictionary.sense_candidates import DictionaryAway

    settings.LEXICON_URL = "https://lexicon.example.test/v1"
    settings.LEXICON_SECRET = "asker"

    def unreachable(*args, **kwargs):
        raise requests.ConnectionError("connection refused")

    monkeypatch.setattr(jobs.sense_candidates.requests, "post", unreachable)
    with pytest.raises(DictionaryAway):
        jobs.sense_candidates.lookup("de", ["haus"])

    class Answer:
        def __init__(self, status):
            self.status_code = status

        def raise_for_status(self):
            raise requests.HTTPError(f"{self.status_code}")

    monkeypatch.setattr(jobs.sense_candidates.requests, "post", lambda *a, **k: Answer(502))
    with pytest.raises(DictionaryAway):
        jobs.sense_candidates.lookup("de", ["haus"])

    # a wrong key is not a passing state: waiting would never end
    monkeypatch.setattr(jobs.sense_candidates.requests, "post", lambda *a, **k: Answer(401))
    with pytest.raises(requests.HTTPError):
        jobs.sense_candidates.lookup("de", ["haus"])


@pytest.mark.django_db
def test_a_chapter_waits_for_the_dictionary_and_is_not_failed(monkeypatch):

    from almonium_studio.dictionary import tasks as dictionary_tasks
    from almonium_studio.dictionary.sense_candidates import DictionaryAway

    def away(run_id):
        raise DictionaryAway("The dictionary answered 502.")

    monkeypatch.setattr(jobs, "advance", away)
    from celery.exceptions import Ignore

    from almonium_studio.catalog.models import WaitingJob

    job = dictionary_tasks.resolve_book_chapter
    job.push_request(id="dictionary", called_directly=False, retries=500)
    try:
        with pytest.raises(Ignore):
            job("00000000-0000-0000-0000-000000000000")
    finally:
        job.pop_request()
    assert WaitingJob.objects.get().tries == 500
