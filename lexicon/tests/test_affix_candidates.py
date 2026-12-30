import json
import sys
from pathlib import Path

import jsonschema
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import affix_candidates as candidates
import affix_screen as screen
import affixes
import formation_plans as plans
import ingest_v4
import prompting
import published_schema

REL = dict(type="agent_noun_of", lemma="teach", pos="VERB", affix="-er")


def test_writer_candidate_stays_private(tmp_path):
    assert '"affix":"-er"' in prompting.system_prompt("en")
    schema = prompting.writer_schema()["$defs"]["relation"]
    jsonschema.validate(REL, schema)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(dict(REL, affix="er"), schema)
    assert "affix" not in published_schema.published()["$defs"]["relation"]["properties"]
    word = dict(
        lemma="teacher",
        pos="NOUN",
        kind="word",
        relations=[REL],
        senses=[dict(definition="someone who teaches", example="She is a teacher.", cefr="A1")],
        pronunciations=[dict(variety="en-US", ipa="/ˈtiːtʃər/")],
    )
    raw = ingest_v4.identified("en", dict(language="en", headword="teacher", lexemes=[word]))
    clean = ingest_v4.clean_entry("en", raw, dict(writer="test", prompt_version="v4.36"))
    assert "affix" not in clean["lexemes"][0]["relations"][0]
    folder = tmp_path / "lexicon-s4/en"
    path = tmp_path / "test/en/teacher.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(raw))
    assert list(candidates.writer_hints(folder, path, clean, clean["lexemes"])) == [REL]


def test_spelling_is_only_a_proposal():
    en = [g for g in affixes.read("affixes.json") if g["language"] == "en"]
    shapes, _ = candidates.index("en", en)
    vocab = {w: {w} for w in ["stand", "butt", "teach", "happy"]}

    def scan(w, *relations):
        return candidates.candidates("en", w, relations, vocab, shapes)

    assert scan("understand")["stand", "under-"] == "spelling"
    assert scan("butter")["butt", "-er"] == "spelling"
    assert scan("teacher", REL)["teach", "-er"] == "writer"
    assert (
        scan("happiness", dict(type="abstract_noun_of", lemma="happy"))["happy", "-ness"]
        == "relation"
    )
    assert scan("teacher", dict(REL, affix="-invented"))["teach", "-er"] == "relation"


def test_only_independent_yeses_count():
    for a in (True, False):
        for b in (True, False):
            assert (screen.verdict(a, b) == "approved") == (a and b)
    row = ("en", "teacher", "teach", "-er", "writer")
    with pytest.raises(ValueError):
        screen.batches([row, row])
    job = screen.batches([row])[0]
    assert job["payload"]["entries"] == [["1", "teacher", "teach", "-er"]]
    assert (
        plans.request_for("astra", "screen", job["payload"])["input"]
        == plans.request_for("opus", "screen", job["payload"])["input"]
    )


def test_approved_export_requires_complete_reviews_and_two_true_values(tmp_path):
    import csv

    rows = [("en", name, "test", "-er", "relation") for name in ["one", "two", "three"]]
    yes = {"approved": True}
    no = {"approved": False}
    first = {"1": yes, "2": no, "3": yes}
    with pytest.raises(ValueError):
        screen.write_review(tmp_path, rows, first, {"1": yes})
    screen.write_review(tmp_path, rows, first, {"1": yes, "2": yes, "3": no})
    with (tmp_path / "approved.csv").open() as f:
        assert list(csv.reader(f)) == [list(candidates.FIELDS), list(rows[0])]


def test_publication_proposes_only_real_relations_and_keeps_change_detection(monkeypatch, tmp_path):
    import publish_entries

    monkeypatch.setattr(publish_entries, "CLEAN", tmp_path / "lexicon-s4")
    word = dict(
        id="x",
        kind="word",
        lemma="unkind",
        pos="ADJ",
        senses=[{}],
        relations=[dict(type="derived_from", lemma="kind", pos="ADJ")],
    )
    entry = dict(language="en", headword="unkind", lexemes=[word])
    pub = dict(entry=entry, meta={}, writer="w", zipf=3)
    before = publish_entries.fingerprint(pub)
    assert publish_entries.with_formations(pub)["meta"]["formation_candidates"] == [
        {"base": "kind", "form": "un-"}
    ]
    assert publish_entries.fingerprint(pub) == before
    word["relations"] = []
    assert publish_entries.with_formations(pub)["meta"]["formation_candidates"] == []


def test_review_prompt_matches_the_pilot():
    from almonium_studio.dictionary import formations

    payload = screen.batches([["en", "unkind", "kind", "un-", "relation"]])[0]["payload"]
    request = formations.review_request(
        dict(language="en", reviewer="opus", entries=[dict(word="unkind", base="kind", form="un-")])
    )
    assert {**request, "caller": "formation_pass"} == plans.request_for("opus", "screen", payload)


def test_private_hint_reaches_the_review_even_after_target_resolution(tmp_path):
    folder = tmp_path / "lexicon-s4" / "en"
    relation = dict(type="abstract_noun_of", lemma="clear", pos="ADJ")
    word = dict(
        id="word1",
        kind="word",
        lemma="clarity",
        pos="NOUN",
        senses=[{}],
        relations=[dict(relation, target=dict(id="base", homograph=1))],
    )
    entry = dict(
        headword="clarity",
        language="en",
        lexemes=[word],
        source=dict(writer="writer", prompt_version="v4.36"),
    )
    assert candidates.proposals(folder, entry) == []
    raw = tmp_path / "writer" / "en" / "clarity.json"
    raw.parent.mkdir(parents=True)
    raw.write_text(
        json.dumps(dict(entry, lexemes=[dict(word, relations=[dict(relation, affix="-ity")])]))
    )
    assert candidates.proposals(folder, entry) == [{"base": "clear", "form": "-ity"}]
