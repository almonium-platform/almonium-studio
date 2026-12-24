import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import answer_book_gaps as books


def test_missing_expression_wants_only_the_expression_and_polls_without_another_audit(monkeypatch):
    calls = []
    monkeypatch.setattr(
        books.review_v4, "ask_gateway", lambda *_a, **_k: ({"action": "entry", "anchor": ""}, {})
    )
    monkeypatch.setattr(
        books.answer_wanted, "post", lambda *args: calls.append(args[-1]) or {"state": "QUEUED"}
    )
    job = dict(
        key="k",
        awaiting="",
        language="en",
        headword="turn down",
        meaning="refuse",
        context="Turn it down.",
        parts=[[0, 4], [8, 12]],
        candidates=[],
    )
    assert books.answer(job, "local", "secret")["entry_requested"]
    monkeypatch.setattr(books.review_v4, "ask_gateway", lambda *_a, **_k: 1 / 0)
    assert books.answer(dict(job, entry_requested=True), "local", "secret")["state"] == "waiting"
    assert calls == [{"ask": "want", "with": ["en", "turn down"]}] * 2


def test_approved_addition_survives_ingest_and_waits_for_publication(tmp_path, monkeypatch):
    ingest = books.ingest_v4
    monkeypatch.setattr(ingest, "OUT", tmp_path)
    monkeypatch.setattr(ingest, "CLEAN", tmp_path / "clean")
    raw = {
        "headword": "turn down",
        "lexemes": [
            {
                "lemma": "turn down",
                "pos": "VERB",
                "senses": [
                    {
                        "definition": "to reduce the volume",
                        "example": "They turned down the music.",
                        "cefr": "A2",
                    }
                ],
            }
        ],
    }
    written = tmp_path / "w-v4" / "en" / "turn down.json"
    written.parent.mkdir(parents=True)
    written.write_text(json.dumps(raw))
    clean = ingest.clean_entry("en", raw, {}, review=False)
    parent = clean["lexemes"][0]
    anchor = parent["senses"][0]["id"]
    folder = ingest.CLEAN / "en"
    folder.mkdir(parents=True)
    (folder / "turn down.json").write_text(json.dumps(clean))
    verdict = dict(
        action="add",
        anchor=anchor,
        definition="to refuse an offer or request",
        example="She turned down the offer.",
        cefr="B1",
    )
    monkeypatch.setattr(books.review_v4, "ask_gateway", lambda *_a, **_k: (verdict, {}))
    job = dict(
        key="k",
        awaiting="",
        language="en",
        headword="turn down",
        meaning="refuse",
        context="Turn it down.",
        parts=[[0, 4], [8, 12]],
        candidates=[[anchor, "turn down", "VERB", "to reduce the volume", "turn down"]],
    )
    result = books.answer(job, "", "")
    assert result["state"] == "waiting"
    assert result == books.answer(job, "", "")
    # the approved sense is in the word's own file, and ingest reads it there: nothing is added on the clean copy
    assert [s["definition"] for s in json.loads(written.read_text())["lexemes"][0]["senses"]] == ["to reduce the volume", verdict["definition"]]
    rebuilt = ingest.clean_entry("en", json.loads(written.read_text()), {}, clean, review=False)
    assert [s["id"] for s in rebuilt["lexemes"][0]["senses"]] == [anchor, result["sense"]]
    job["awaiting"] = result["sense"]
    assert books.answer(job, "", "")["state"] == "waiting"
    job["candidates"].append(
        [result["sense"], "turn down", "VERB", verdict["definition"], "turn down"]
    )
    assert books.answer(job, "", "") == {"state": "matched", "sense": result["sense"]}


def test_local_book_audit_uses_running_plan_workers(monkeypatch):
    monkeypatch.delenv("ALMONIUM_GATEWAY_URL", raising=False)

    def running(request, *, connection):
        assert connection == ("http://127.0.0.1:8000/api/v1", "secret")
        assert request["purpose"] == "lexicon_book_enrichment"
        assert not request.get("live")
        return {"status": "completed", "text": '{"action":"review","anchor":""}'}

    monkeypatch.setattr(books.review_v4, "ask_running_gateway", running)
    job = dict(
        key="k",
        awaiting="",
        language="en",
        headword="turn",
        meaning="rotate",
        context="Turn it.",
        parts=[[0, 4]],
        candidates=[],
    )
    assert books.answer(job, "", "secret")["state"] == "review"


def test_a_machine_with_two_secrets_shows_each_only_to_its_own_service(monkeypatch):
    sent = []

    class Answer:
        def raise_for_status(self):
            pass

        def json(self):
            return {"job": {"claim": "c", "key": "k"}}

    def post(url, json, headers, timeout):
        sent.append((json["action"], headers["X-Almonium-Studio-Secret"]))
        return Answer()

    def stop(_):
        raise KeyboardInterrupt

    given = []
    monkeypatch.setattr(books.requests, "post", post)
    monkeypatch.setattr(books.time, "sleep", stop)
    monkeypatch.setattr(books, "answer", lambda *args: given.append(args[1:]) or {"state": "review"})
    try:
        books.serve("dictionary", "asker", "studio")
    except KeyboardInterrupt:
        pass
    assert sent == [("take", "studio"), ("finish", "studio")]
    assert given == [("dictionary", "asker", "studio")]
