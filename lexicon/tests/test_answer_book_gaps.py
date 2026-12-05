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
    clean = ingest.clean_entry("en", raw, {}, settle=False, review=False)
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
    rebuilt = ingest.clean_entry("en", raw, {}, clean, settle=False, review=False)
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
