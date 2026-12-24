"""The pass that keeps every written entry in today's shape, in its own file."""
import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import in_place  # noqa: E402
import ingest_v4  # noqa: E402


def entry(lang, lemma, pos, **more):
    lexeme = {"lemma": lemma, "pos": pos, "kind": "word",
              "pronunciations": [{"variety": {"en": "en-US", "it": "it-IT", "fr": "fr-FR"}[lang], "ipa": "/ˈa/"}],
              "senses": [{"definition": "a thing of some kind or other", "example": "This is a thing of that kind.", "cefr": "B1"}], **more}
    return {"language": lang, "headword": lemma, "lexemes": [lexeme]}


def test_what_a_rule_did_at_every_ingest_stands_in_the_entry():
    bar = entry("en", "handlebar", "NOUN", grammar={"countability": "Count", "note": "usually plural"},
                spellings=[{"spelling": "handle-bar"}])
    new, done = in_place.shaped("en", bar)
    lexeme = new["lexemes"][0]
    assert lexeme["spellings"] == [{"text": "handle-bar"}]
    assert lexeme["grammar"]["number"] == "Plur" and lexeme["grammar"]["mainly"] == ["number"] and "note" not in lexeme["grammar"]
    assert done["note_clauses_read_into_fields"] == 1
    assert bar["lexemes"][0]["grammar"] == {"countability": "Count", "note": "usually plural"}  # the entry given is not touched


def test_a_second_run_changes_nothing_and_ingest_finds_nothing_left_to_do():
    bar = entry("en", "handlebar", "NOUN", grammar={"countability": "Count", "note": "usually plural"})
    new, _ = in_place.shaped("en", bar)
    again, done = in_place.shaped("en", new)
    assert again == new and not done
    clean = ingest_v4.clean_entry("en", copy.deepcopy(new), {"writer": "w"}, additions=[], review=False)
    assert not [name for name in ingest_v4.REPORTED if name in clean]


def test_the_entry_the_dictionary_is_sent_is_the_same_before_and_after():
    bar = entry("en", "handlebar", "NOUN", grammar={"countability": "Count", "note": "usually plural; made of steel"})
    new, _ = in_place.shaped("en", bar)
    assert in_place.served("en", bar, {"writer": "w"}, None) == in_place.served("en", new, {"writer": "w"}, None)


def test_the_file_knows_no_identifiers_and_keeps_its_senses_in_order():
    word = entry("en", "thing", "NOUN", forms=[{"form": "things", "features": {"Number": "Plur"}, "senses": [1]}])
    word["lexemes"][0]["senses"].append({"definition": "another thing altogether", "example": "It is another thing.", "cefr": "B2"})
    new, _ = in_place.shaped("en", word)
    assert all("id" not in sense for sense in new["lexemes"][0]["senses"])
    assert [sense["definition"] for sense in new["lexemes"][0]["senses"]] == ["a thing of some kind or other", "another thing altogether"]
    assert new["lexemes"][0]["forms"][0] == {"form": "things", "features": {"Number": "Plur"}, "senses": [1]}
    assert json.loads(in_place.text_of(new)) == new and in_place.text_of(new).endswith("}\n")
