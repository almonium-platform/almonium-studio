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
    monkeypatch.setattr(passage_resolution.resolver, "resolve_window", lambda *_a, **_k: units)
    assert passage_resolution.advance(key) == 0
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
