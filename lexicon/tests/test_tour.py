"""The tour of schema 4: feature detectors, schema-to-tour contract guard, and published JSON fixture.
Run from the repository root:
    scripts/.venv/bin/python -m pytest lexicon/tests -q
"""

import json
import sys
from pathlib import Path

import jsonschema
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import tour_contract  # noqa: E402
import ingest_v4  # noqa: E402
import published_schema  # noqa: E402
import tour  # noqa: E402

SCHEMA = json.loads((Path(__file__).resolve().parents[1] / "entry.schema.v4.json").read_text(encoding="utf-8"))
PUBLISHED_VALID = jsonschema.Draft202012Validator(published_schema.published())

def base_entry(pronunciations):
    return {
        "language": "en",
        "headword": "test",
        "lexemes": [{
            "lemma": "test",
            "pos": "DET",
            "kind": "word",
            "pronunciations": pronunciations,
            "senses": [{"definition": "a simple test definition for the tour", "example": "This is a simple test sentence here.", "cefr": "A1"}],
        }],
    }


def test_v411_pronunciation_features_are_detected():
    the = base_entry([
        {"variety": "en-US", "ipa": "/ˈðiː/"},
        {"variety": "en-US", "ipa": "/ðə/", "context": "weak form before a consonant sound, usual in running speech"},
        {"variety": "en-GB", "ipa": "/ˈðiː/"},
    ])
    got = tour.features("en", the)
    assert "a pronunciation with when it is said" in got
    assert "a weak form, without a stress mark" in got
    assert "two pronunciations in one variety, neither marked" not in got  # the second has context

    # An elided consonant without "weak" in context is a contextual reading, not a weak form
    elided = base_entry([
        {"variety": "fr-FR", "ipa": "/ˈnə/", "spelling": "ne", "context": "before a consonant sound"},
        {"variety": "fr-FR", "ipa": "/n/", "spelling": "n'", "context": "before a vowel sound"},
    ])
    got_elided = tour.features("fr", elided)
    assert "a pronunciation with when it is said" in got_elided
    assert "a weak form, without a stress mark" not in got_elided

    # A marked second reading (note / spelling / context) is not an unmarked dual pronunciation
    marked = base_entry([
        {"variety": "en-GB", "ipa": "/ˈbɑːθ/"},
        {"variety": "en-GB", "ipa": "/ˈbæθ/", "note": "regional", "context": "north of England"},
    ])
    assert "two pronunciations in one variety, neither marked" not in tour.features("en", marked)

    # Two distinct IPAs in the same variety with no note, context, or spelling
    dual = base_entry([
        {"variety": "en-US", "ipa": "/dɪ.ˈɹɛkt/"},
        {"variety": "en-US", "ipa": "/daɪ.ˈɹɛkt/"},
    ])
    got_dual = tour.features("en", dual)
    assert got_dual["two pronunciations in one variety, neither marked"] == "en-US /dɪ.ˈɹɛkt/, /daɪ.ˈɹɛkt/"
    assert "a pronunciation with when it is said" not in got_dual
    assert "a weak form, without a stress mark" not in got_dual


def test_schema_keys_are_accounted_for_by_the_tour():
    defs = SCHEMA["$defs"]
    tour_contract.load()
    assert set(defs["relation"]["properties"]["type"]["enum"]) == set(tour.RELATIONS)


def test_new_inline_schema_field_needs_a_discover_classification():
    schema = {"properties": {"forms": {"items": {"oneOf": [{"properties": {"new": {}}}]}}}}
    policy = {"tested": {}, "internal": {"entry.forms": "example"}, "unsupported": {}}
    with pytest.raises(ValueError, match="entry.forms.new"):
        tour_contract.audit(schema, policy, [])


def test_tested_field_needs_an_api_assertion_and_positive_shared_ui_evidence():
    schema = {"properties": {"word": {}}}
    policy = {"tested": {"entry.word": "one / data.word"}, "internal": {}, "unsupported": {}}
    case = {"word": "one", "api": {"data": {"word": "one"}}, "ui": [["title", "one"]]}
    tour_contract.audit(schema, policy, [case])
    with pytest.raises(ValueError, match="entry.word"):
        tour_contract.audit(schema, policy, [dict(case, api={"data": {"other": "one"}})])
    with pytest.raises(ValueError, match="shared UI"):
        tour_contract.audit(schema, policy, [dict(case, ui=[["title", "!two"]])])
    policy["internal"]["entry.word"] = "conflicting classification"
    with pytest.raises(ValueError, match="Duplicate"):
        tour_contract.audit(schema, policy, [case])


def test_lexicon_tour_doc_covers_all_expected_features():
    text = tour.DOC.read_text(encoding="utf-8")
    assert "No written entry shows these yet" not in text
    missing = [name for name in tour.EXPECTED if f"**{name}**" not in text]
    assert missing == [], f"docs/LEXICON_TOUR.md is missing EXPECTED features: {missing}"


def test_tour_fixture_emits_valid_published_entries(tmp_path, monkeypatch):
    raw = base_entry([
        {"variety": "en-US", "ipa": "/ˈðiː/"},
        {"variety": "en-US", "ipa": "/ðə/", "context": "weak form, usual in running speech"},
        {"variety": "en-GB", "ipa": "/ˈðiː/"},
        {"variety": "en-GB", "ipa": "/ˈðɪ/"},
    ])
    raw["headword"] = "the"
    raw["lexemes"][0]["lemma"] = "the"
    meta = {"writer": "cc-claude-opus-5-5-v4", "model": "claude-opus-5-5", "effort": "high", "prompt_version": "v4.11"}
    monkeypatch.setattr(ingest_v4, "load_raw", lambda lang: {"the": (raw, meta)} if lang == "en" else {})
    monkeypatch.setattr(ingest_v4, "zipf_of", lambda lang: {"the": 7.7})
    monkeypatch.setattr(tour, "DOC", tmp_path / "LEXICON_TOUR.md")
    fixture_path = tmp_path / "tour-fixture.json"
    chosen, everything = tour.write(["en"], fixture=fixture_path)
    assert len(chosen) == 1
    assert {"a pronunciation with when it is said", "a weak form, without a stress mark", "two pronunciations in one variety, neither marked"} <= everything
    entries = json.loads(fixture_path.read_text(encoding="utf-8"))
    assert len(entries) == 1 and entries[0]["headword"] == "the"
    for entry in entries:
        PUBLISHED_VALID.validate(entry)


def test_the_tour_keeps_the_entries_its_document_names(tmp_path, monkeypatch):
    def written(word):
        raw = base_entry([{"variety": "en-US", "ipa": "/ˈtɛst/"}, {"variety": "en-US", "ipa": "/təst/", "context": "weak form, usual in running speech"}])
        raw["headword"] = raw["lexemes"][0]["lemma"] = word
        return raw, {"writer": "cc-claude-opus-5-5-v4", "model": "claude-opus-5-5", "effort": "high", "prompt_version": "v4.11"}

    monkeypatch.setattr(ingest_v4, "load_raw", lambda lang: {word: written(word) for word in ("alpha", "beta")} if lang == "en" else {})
    monkeypatch.setattr(ingest_v4, "zipf_of", lambda lang: {"alpha": 6.0, "beta": 5.0})
    doc = tmp_path / "LEXICON_TOUR.md"
    monkeypatch.setattr(tour, "DOC", doc)
    first, _ = tour.write(["en"])
    assert [row[1] for row in first] == ["alpha"]  # with no document, the more common word
    # someone has checked the features in the apps under "beta": the next tour keeps that word for them
    doc.write_text(doc.read_text(encoding="utf-8").replace("| alpha |", "| beta |"), encoding="utf-8")
    again, _ = tour.write(["en"])
    assert [row[1] for row in again] == ["beta"] and again[0][3] == first[0][3]
    afresh, _ = tour.write(["en"], afresh=True)
    assert [row[1] for row in afresh] == ["alpha"]
