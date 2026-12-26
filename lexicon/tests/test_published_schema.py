"""What the dictionary service is sent: the writers' schema with what ingest adds. Run from the repository root:
    scripts/.venv/bin/python -m pytest lexicon/tests -q
"""

import json
import sys
from pathlib import Path

import jsonschema
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ingest_v4  # noqa: E402
from as_ingested import published  # noqa: E402
import prompting  # noqa: E402
import published_schema  # noqa: E402

VALID = jsonschema.Draft202012Validator(published_schema.published())
META = {"writer": "cc-claude-opus-5-5-v4", "model": "claude-opus-5-5", "effort": "high", "prompt_version": prompting.PROMPT_VERSION}


# The service's two files live in its repository, checked out beside this one; without it there is nothing to compare.
beside = pytest.mark.skipif(not published_schema.PUBLISHED.exists(), reason="almonium-lexicon is not checked out beside this repository")


@beside
def test_the_services_copy_is_the_one_derived_from_the_writers_schema():
    # stale after a change to entry.schema.v4.json: run lexicon/published_schema.py
    assert published_schema.PUBLISHED.read_text(encoding="utf-8") == published_schema.text()


def test_what_ingest_makes_of_a_written_entry_is_valid():
    for version in ("v4", "v4.2", "v4.7", "v4.8", "v4.9"):
        raw = json.loads(prompting.schema_example_v4(version))
        clean = ingest_v4.clean_entry("en", raw, META, aliases=("leads",))
        VALID.validate(clean)
        assert all(sense["id"] for lexeme in clean["lexemes"] for sense in lexeme["senses"])
    for lang in ("de", "fr", "es", "it", "pt", "ru"):
        for raw in json.loads(prompting.gold_path(lang, prompting.PROMPT_VERSION).read_text(encoding="utf-8")):
            VALID.validate(ingest_v4.clean_entry(lang, raw, META))


def test_a_rewrite_with_a_retired_sense_and_a_reject_are_valid():
    raw = json.loads(prompting.schema_example_v4(prompting.PROMPT_VERSION))
    first = ingest_v4.clean_entry("en", raw, META)
    lexeme = next(lx for lx in raw["lexemes"] if len(lx["senses"]) > 1)
    lexeme["senses"].pop()
    again = ingest_v4.clean_entry("en", raw, META, previous=first)
    assert any(lx.get("retired") for lx in again["lexemes"])
    VALID.validate(again)
    VALID.validate(ingest_v4.clean_entry("en", {"language": "en", "headword": "leads", "lexemes": [], "reject": "inflected form of lead"}, META))


def test_ingest_normalizes_writer_component_fields_and_single_style():
    raw = {"language": "en", "headword": "sundown", "lexemes": [{
        "lemma": "sundown", "pos": "NOUN", "kind": "word",
        "pronunciations": [{"variety": "en-US", "ipa": "/ˈsʌn.daʊn/"}],
        "components": [{"text": "sun", "lemma": "sun", "inflection": "fixed"},
                       {"text": "down", "lemma": "down", "role": "fixed"}],
        "senses": [{"definition": "the time when the sun goes below the horizon",
                    "example": "We came home at sundown.", "cefr": "B2",
                    "labels": {"style": "literary"}}],
    }]}
    clean = published("en", raw, META)
    VALID.validate(clean)
    lexeme = clean["lexemes"][0]
    assert lexeme["components"] == [{"text": "sun", "lemma": "sun", "inflects": "fixed"},
                                    {"text": "down", "lemma": "down", "inflects": "fixed"}]
    assert lexeme["senses"][0]["labels"]["style"] == ["literary"]
    assert raw["lexemes"][0]["components"][0]["inflection"] == "fixed"


def test_ingest_normalizes_alternate_spelling_and_coordinating_conjunction_keys():
    raw = {"language": "en", "headword": "or", "lexemes": [{
        "lemma": "or", "pos": "CCONJ", "kind": "word",
        "pronunciations": [{"variety": "en-GB", "ipa": "/ɔː/"}],
        "spellings": [{"text": "or"}, {"form": "OR"}],
        "senses": [{"definition": "used to give a choice",
                    "example": "Would you like tea or coffee?", "cefr": "A1"}],
    }]}
    clean = published("en", raw, META)
    VALID.validate(clean)
    lexeme = clean["lexemes"][0]
    assert lexeme["pos"] == "CONJ"
    assert lexeme["spellings"] == [{"text": "or"}, {"text": "OR"}]


def test_an_entry_as_a_writer_returned_it_is_not_what_is_published():
    raw = json.loads(prompting.schema_example_v4(prompting.PROMPT_VERSION))
    assert not VALID.is_valid(raw)  # no ids: the backend keys a sense by the id ingest gives it


def test_no_sense_is_published_with_the_evidence_pipelines_from():
    assert "from" not in published_schema.published()["$defs"]["sense"]["properties"]


def test_the_schema_offered_for_download_says_nothing_of_how_an_entry_was_made():
    public = published_schema.public()
    assert not {"source", "dropped", "retired_lexemes"} & set(public["properties"])
    assert "source" not in public["required"] and public["additionalProperties"] is False
    text = published_schema.public_text()
    for word in ("Wiktionary", "evidence", "writer", "prompt", "ingest", "scripts/"):
        assert word not in text, word
    # an entry as the pipeline keeps it still fits its own schema, and its content alone fits the public one
    entry = {"language": "es", "headword": "x", "schema": "4", "lexemes": []}
    jsonschema.Draft202012Validator(public).validate(entry)


@beside
def test_the_services_download_is_the_one_derived_from_the_writers_schema():
    # stale after a change to the schema: run lexicon/published_schema.py
    assert published_schema.PUBLIC.read_text(encoding="utf-8") == published_schema.public_text()


@beside
def test_the_services_copy_of_what_tells_a_learner_how_a_word_is_said_is_the_writers_table():
    # stale after a change to prompting.PRONUNCIATION_GUIDE: run lexicon/published_schema.py
    assert published_schema.GUIDE.read_text(encoding="utf-8") == published_schema.guide_text()
