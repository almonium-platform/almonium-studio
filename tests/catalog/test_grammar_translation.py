import json
from types import SimpleNamespace

import pytest

from almonium_studio.catalog.models import PassageResolution
from almonium_studio.dictionary import grammar_translation as grammar
from almonium_studio.dictionary.passage_resolution import _completed


@pytest.fixture
def passage(db):
    return PassageResolution.objects.create(
        key="a" * 64,
        language="en",
        text="I read. I read.",
        status="completed",
        sentences=[
            {
                "text": "I read.",
                "units": [
                    {
                        "status": "matched",
                        "headword": "read",
                        "grammar": {
                            "label": label,
                            "explanation": "“Read” comes after “I”.",
                            "verbForm": form,
                        },
                    }
                ],
            }
            for label, form in [("Past simple", "past"), ("Present simple", "present")]
        ],
    )


def test_translate_saved_occurrences_only_once_and_keep_examples(client, passage, monkeypatch):
    monkeypatch.setenv("ALMONIUM_STUDIO_PUBLISHER_SECRET", "test")

    def ask(generate=False, target="uk"):
        return client.post(
            "/api/v1/internal/resolve/grammar/",
            {"ref": passage.pk, "target": target, "generate": generate},
            content_type="application/json",
            HTTP_X_ALMONIUM_STUDIO_SECRET="test",
        )

    saved = _completed(passage)
    assert [s["units"][0]["grammar"]["index"] for s in saved["sentences"]] == [0, 1]
    assert saved["sentences"][0]["units"][0]["grammar"]["ref"] == passage.pk
    queued = []

    def queue(data):
        queued.append(data)
        return SimpleNamespace(pk="request")

    monkeypatch.setattr(grammar.outside_calls, "queue", queue)
    answer = {"status": "queued"}
    monkeypatch.setattr(grammar.outside_calls, "answer_of", lambda _: answer)
    assert ask().json() == {"status": "unresolved"}
    assert ask(True, "en").json()["notes"][1]["label"] == "Present simple"
    assert not queued
    assert ask(True).status_code == 202
    assert ask(True).status_code == 202
    assert len(queued) == 1 and "Ukrainian" in queued[0]["instructions"]
    assert json.loads(queued[0]["input"])[1]["explanation"] == "⟦0⟧ comes after ⟦1⟧."
    answer.update(
        status="completed",
        text=json.dumps(
            {
                "notes": [
                    {
                        "index": i,
                        "roles": [],
                        "label": label,
                        "explanation": "Після ⟦1⟧ стоїть ⟦0⟧.",
                    }
                    for i, label in enumerate(["Минулий простий час", "Теперішній простий час"])
                ]
            }
        ),
    )
    ready = ask(True).json()
    assert ready["notes"][0] == {
        "label": "Минулий простий час",
        "explanation": "Після “I” стоїть “Read”.",
    }
    assert ask().json() == ask(True).json() == ready
    assert ask(False, "es").json() == {"status": "unresolved"}
    assert len(queued) == 1
    passage.refresh_from_db()
    assert passage.sentences[0]["units"][0]["grammar"]["verbForm"] == "past"
    assert "ref" not in passage.sentences[0]["units"][0]["grammar"]


@pytest.mark.parametrize("line", ["Changed the word", "⟦0⟧ ⟦0⟧", "⟦2⟧"])
def test_rejects_changed_examples(line):
    with pytest.raises(ValueError):
        grammar._restore(
            json.dumps(
                {"notes": [{"index": 0, "roles": [], "label": "Past", "explanation": line}]}
            ),
            [grammar._mask({"label": "Past", "explanation": "He “read”."})],
        )


def test_english_sentence_punctuation_is_not_doubled_in_saved_translations(passage):
    passage.grammar_translations = {
        "uk": {
            "notes": [
                {"label": "Дієслово", "explanation": "Це форма “read.”."},
                {"label": "Назва", "explanation": "Назву “Dr. Smith” залишаємо без змін."},
            ]
        }
    }
    passage.save()
    notes = grammar.translate(passage.pk, "uk", generate=False)["notes"]
    assert notes[0]["explanation"] == "Це форма “read”."
    assert notes[1]["explanation"] == "Назву “Dr. Smith” залишаємо без змін."


def test_interleaved_sentence_and_unit_notes_keep_their_own_translations(passage):
    passage.sentences[0]["analysis"] = {
        "label": "I did some reading.",
        "explanation": "The reader is “I”.",
        "groups": [{"label": "Subject", "text": "I"}, {"label": "Verb", "text": "read"}],
    }
    result = _completed(passage)["sentences"]
    assert result[0]["analysis"]["index"] == 0
    assert result[0]["analysis"]["ref"] == passage.pk
    assert result[0]["units"][0]["grammar"]["index"] == 1
    assert result[1]["units"][0]["grammar"]["index"] == 2
    source = grammar._mask(result[0]["analysis"])
    assert source["roles"] == ["Subject", "Verb"]
    row = {
        "index": 0,
        "label": "Я читав.",
        "explanation": "Читає ⟦0⟧.",
        "roles": ["Підмет", "Присудок"],
    }
    assert grammar._restore(json.dumps({"notes": [row]}), [source])[0]["roles"] == row["roles"]
    row["roles"].pop()
    with pytest.raises(ValueError):
        grammar._restore(json.dumps({"notes": [row]}), [source])
