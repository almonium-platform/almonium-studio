import json
from uuid import uuid4

import pytest

from almonium_studio.catalog.models import LexiconGap, PassageResolution
from almonium_studio.dictionary import book_enrichment, book_gap_rechecks, passage_resolution
from almonium_studio.dictionary import tasks as dictionary_tasks


@pytest.mark.django_db
@pytest.mark.parametrize("language", ["en", "fi"])
def test_passage_resolves_and_enriches_without_a_book(
    client, monkeypatch, language, django_capture_on_commit_callbacks
):
    path = "/api/v1/internal/resolve/"
    text = "Turn it down."
    payload = {"language": language, "text": text}
    options = dict(content_type="application/json", HTTP_X_ALMONIUM_STUDIO_SECRET="test")
    monkeypatch.setenv("ALMONIUM_STUDIO_PUBLISHER_SECRET", "test")
    assert client.post(path, payload, content_type="application/json").status_code == 403
    assert client.post(path, {**payload, "language": "xx"}, **options).status_code == 400
    cached = path + "cached/"
    assert client.post(cached, payload, **options).json() == {"status": "unresolved"}
    assert not PassageResolution.objects.exists()
    jobs = []
    monkeypatch.setattr(dictionary_tasks.resolve_passage, "delay", jobs.append)
    with django_capture_on_commit_callbacks(execute=True):
        assert client.post(path, payload, **options).status_code == 202
        assert client.post(path, payload, **options).status_code == 202
    assert client.post(cached, payload, **options).json() == {"status": "unresolved"}
    (key,) = jobs
    units = [
        {
            "headword": "turn down",
            "parts": [[0, 4], [8, 12]],
            "status": "missing_entry",
            "meaning": "refuse",
        },
        {"headword": "it", "parts": [[5, 7]], "status": "missing_sense", "meaning": "the offer"},
    ]
    monkeypatch.setattr(
        passage_resolution.resolver,
        "windows",
        lambda *_: iter(
            [
                (
                    [{"text": text, "tokens": [(1, "Turn"), (2, "it"), (3, "down")]}],
                    [("Turn", 0, 4), ("it", 5, 7), ("down", 8, 12)],
                )
            ]
        ),
    )

    def resolve(*args, analysis_by_start, **kwargs):
        analysis_by_start[1] = {
            "label": "An instruction",
            "explanation": "The subject is understood.",
            "groups": [{"label": "Verb", "text": "Turn … down"}],
        }
        return units

    monkeypatch.setattr(passage_resolution.resolver, "resolve_window", resolve)
    assert passage_resolution.advance(key) is None
    assert passage_resolution.advance(key) is None
    assert PassageResolution.objects.get().gaps.count() == LexiconGap.objects.count() == 2
    gap = LexiconGap.objects.get(headword="turn down")
    assert list(book_enrichment.samples(gap)) == [(text, units[0])]
    chosen = str(uuid4())
    monkeypatch.setattr(
        passage_resolution.sense_candidates,
        "lookup",
        lambda *_a, **_kw: {"turn down": [(chosen, "turn down", "VERB", "to refuse")]},
    )
    if language == "en":
        job = book_enrichment.take()
        assert job["headword"] == "turn down"
        assert book_enrichment.finish(
            dict(key=job["key"], claim=job["claim"], state="matched", sense=chosen)
        )
    else:
        assert book_enrichment.take() is None
        monkeypatch.setattr(
            passage_resolution.book_senses,
            "queued_answer",
            lambda *_: json.dumps({"sense": chosen}),
        )
        book_gap_rechecks.run()
    result = client.post(path, payload, **options)
    assert client.post(cached, payload, **options).json() == result.json()
    assert result.status_code == 200
    resolved, missing = result.json()["sentences"][0]["units"]
    assert resolved == {
        "headword": "turn down",
        "parts": [[0, 4], [8, 12]],
        "status": "matched",
        "senseId": chosen,
        "definition": "to refuse",
    }
    assert missing["status"] == "missing_sense"


@pytest.mark.django_db
def test_reader_poll_resumes_only_its_due_passage_once(
    monkeypatch, django_capture_on_commit_callbacks, settings
):
    from almonium_studio.config.celery import app
    from almonium_studio.jobs import waiting

    name = dictionary_tasks.resolve_passage.name
    assert settings.CELERY_TASK_ROUTES[name]["queue"] == settings.LIVE_QUEUE
    sent = []
    monkeypatch.setattr(app, "send_task", lambda task, **kwargs: sent.append((task, kwargs)))
    text = "I sat on the river bank opposite the bank where I keep my money."
    key = passage_resolution._key("en", text)
    passage_resolution.submit("en", text)
    waiting.later(name, ["another"], seconds=0)
    waiting.later(name, [key], seconds=60)
    with django_capture_on_commit_callbacks(execute=True):
        assert passage_resolution.submit("en", text) == {"status": "pending"}
    assert not sent
    waiting.later(name, [key], seconds=0, tries=2)
    assert passage_resolution.cached("en", text) == {"status": "unresolved"}
    assert not sent
    with django_capture_on_commit_callbacks(execute=True):
        for _ in range(2):
            assert passage_resolution.submit("en", text) == {"status": "pending"}
    assert sent == [(name, {"args": [key], "retries": 2})]
    assert waiting.send_due() == 1
    assert sent[-1][1]["args"] == ["another"]


@pytest.mark.django_db
def test_poll_reads_pending_without_locking_the_workers_row(
    django_capture_on_commit_callbacks, monkeypatch
):
    from django.db.models import QuerySet
    from django.utils import timezone

    sent = []
    monkeypatch.setattr(dictionary_tasks.resolve_passage, "delay", sent.append)
    text = "I sat on the river bank opposite the bank where I keep my money"
    key = passage_resolution._key("en", text)
    PassageResolution.objects.create(key=key, language="en", text=text)

    with monkeypatch.context() as patch:

        def no_lock(*args, **kwargs):
            pytest.fail("A status read must not wait for the worker's transaction")

        patch.setattr(QuerySet, "select_for_update", no_lock)
        assert passage_resolution.submit("en", text) == {"status": "pending"}
    PassageResolution.objects.filter(pk=key).update(
        updated_at=timezone.now() - timezone.timedelta(minutes=6)
    )
    with django_capture_on_commit_callbacks(execute=True):
        for _ in range(2):
            assert passage_resolution.submit("en", text) == {"status": "pending"}
    assert sent == [key]


@pytest.mark.django_db
def test_a_long_passage_checkpoints_between_windows_and_publishes_with_the_last(monkeypatch):
    text = "One. Two."
    job = PassageResolution.objects.create(key="passage", language="en", text=text)
    windows = [
        ([{"text": "One.", "tokens": [(1, "One")]}], [("One", 0, 3)]),
        ([{"text": "Two.", "tokens": [(1, "Two")]}], [("Two", 5, 8)]),
    ]
    seen = []
    monkeypatch.setattr(passage_resolution.resolver, "windows", lambda *_: iter(windows))

    def resolve(language, sentences, tokens, **kwargs):
        seen.append(sentences[0]["text"])
        kwargs["analysis_by_start"][1] = {"label": sentences[0]["text"]}
        return []

    monkeypatch.setattr(passage_resolution.resolver, "resolve_window", resolve)
    assert passage_resolution.advance(job.pk) == 0
    job.refresh_from_db()
    assert job.status == "pending"
    assert job.window == 1
    assert passage_resolution.advance(job.pk) is None
    job.refresh_from_db()
    assert job.status == "completed"
    assert seen == ["One.", "Two."]
    assert [s["start"] for s in job.sentences] == [0, 5]
    assert [s["analysis"]["label"] for s in job.sentences] == seen


@pytest.mark.django_db
def test_whole_text_returns_exact_definitions_in_one_read_only_batch(client, monkeypatch):
    text = "river bank or bank"
    job = PassageResolution.objects.create(
        key=passage_resolution._key("en", text),
        language="en",
        text=text,
        status="completed",
        sentences=[
            {
                "text": text,
                "units": [
                    {
                        "parts": [[0, 5], [6, 10]],
                        "headword": "river bank",
                        "senseId": "shore",
                        "status": "matched",
                    },
                    {"parts": [[11, 13]], "headword": "or", "status": "uncertain"},
                    {
                        "parts": [[14, 18]],
                        "headword": "bank",
                        "senseId": "finance",
                        "status": "matched",
                    },
                ],
            }
        ],
    )
    monkeypatch.setenv("ALMONIUM_STUDIO_PUBLISHER_SECRET", "test")
    calls = []

    def lookup(language, words, *, timeout):
        calls.append((language, words, timeout))
        return {
            "bank": [("wrong", "bank", "NOUN", "a row"), ("finance", "bank", "NOUN", "a lender")],
            "river bank": [("shore", "riverbank", "NOUN", "land beside a river")],
        }

    monkeypatch.setattr(passage_resolution.sense_candidates, "lookup", lookup)

    def read(path, **extra):
        response = client.post(
            "/api/v1/internal/resolve/" + path,
            {"language": "en", "text": text, **extra},
            content_type="application/json",
            HTTP_X_ALMONIUM_STUDIO_SECRET="test",
        )
        assert response.status_code == 200
        return response.json()["sentences"][0]["units"]

    expected = ["land beside a river", None, "a lender"]
    for path in ("cached/", ""):
        assert [unit.get("definition") for unit in read(path)] == expected
    assert read("cached/", entry="bank", wordStart=14) == job.sentences[0]["units"]
    assert calls == [("en", ["bank", "river bank"], 1.5)] * 2

    def away(*args, **kwargs):
        raise passage_resolution.sense_candidates.DictionaryAway("offline")

    monkeypatch.setattr(passage_resolution.sense_candidates, "lookup", away)
    assert read("cached/") == job.sentences[0]["units"]
