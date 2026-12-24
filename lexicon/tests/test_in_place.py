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


def test_a_decision_of_the_second_look_is_set_in_the_entry_itself_counting_only_the_lexemes_ingest_keeps():
    zeta = entry("en", "zeta", "NOUN", grammar={"gender": "Masc"})
    zeta["lexemes"].insert(0, {**copy.deepcopy(zeta["lexemes"][0]), "lemma": "another word"})  # not the headword's: ingest drops it
    decision = {"fact": "gender", "lexeme": 0, "was": "Masc", "now": "Fem", "verdict": "keep"}
    new = in_place.current("en", zeta, decisions=[decision])
    assert [lexeme["grammar"]["gender"] for lexeme in new["lexemes"]] == ["Masc", "Fem"]
    assert in_place.current("en", new, decisions=[decision]) is None  # set once, the decision finds nothing to do


def test_ingest_writes_what_the_rules_change_into_the_written_file_before_it_derives_the_entry(tmp_path, monkeypatch):
    monkeypatch.setattr(ingest_v4, "OUT", tmp_path)
    monkeypatch.setattr(ingest_v4, "CLEAN", tmp_path / "lexicon-s4")
    monkeypatch.setattr(ingest_v4, "HERE", tmp_path)
    monkeypatch.setattr(ingest_v4, "_settled", {})
    monkeypatch.setattr(ingest_v4, "_reviewed", {})
    (tmp_path / "headwords").mkdir()
    folder = tmp_path / "cc-claude-opus-5-5-v4" / "en"
    folder.mkdir(parents=True)
    bar = entry("en", "handlebar", "NOUN", grammar={"countability": "Count", "note": "usually plural"})
    (folder / "handlebar.json").write_text(json.dumps(bar), encoding="utf-8")
    (folder / "handlebar.meta.json").write_text(json.dumps({"model": "claude-opus-5-5", "prompt_version": "v4"}), encoding="utf-8")

    counts, _, _ = ingest_v4.ingest("en")

    in_file = json.loads((folder / "handlebar.json").read_text(encoding="utf-8"))
    assert in_file["lexemes"][0]["grammar"] == {"countability": "Count", "number": "Plur", "mainly": ["number"]}
    assert counts["written entries brought to today's shape in their own files"] == 1
    clean = json.loads((tmp_path / "lexicon-s4" / "en" / "handlebar.json").read_text(encoding="utf-8"))
    assert clean["lexemes"][0]["grammar"]["number"] == "Plur"
    assert not [name for name in ingest_v4.REPORTED if name in clean]  # nothing was left for a rule to do on the clean copy

    # the next run finds the file as it left it: nothing is derived again and nothing is written
    counts, _, _ = ingest_v4.ingest("en")
    assert counts["unchanged, not derived again"] == 1 and not counts["written entries brought to today's shape in their own files"]


def test_a_sense_an_editor_approved_from_our_books_is_put_in_the_lexeme_that_holds_its_anchor():
    word = entry("en", "minute", "NOUN")
    word["lexemes"].append({**copy.deepcopy(word["lexemes"][0]),
                            "senses": [{"definition": "a written record of a meeting", "example": "She took the minutes.", "cefr": "B2"}]})
    clean = {"lexemes": [{"id": "L1", "lemma": "minute", "pos": "NOUN", "senses": [{"id": "S1", "definition": "A thing of some kind  or other"}]},
                         {"id": "L2", "lemma": "minute", "pos": "NOUN", "senses": [{"id": "S2", "definition": "a written record of a meeting"}]}]}
    added = {"definition": "a very short moment, said loosely", "example": "Wait a minute, I am coming.", "cefr": "A2"}
    record = {"lexeme": "L2", "anchor": "S2", "sense": added}

    left = []
    new = in_place.current("en", word, additions=[record], clean=clean, left=left)
    assert [len(lexeme["senses"]) for lexeme in new["lexemes"]] == [1, 2] and new["lexemes"][1]["senses"][1] == added and not left
    assert in_place.current("en", new, additions=[record], clean=clean) is None  # in the file, it is not put in twice

    # with no clean copy that names the lexeme, or two lexemes it could be and no anchor to tell them apart, it is left and said
    assert in_place.current("en", word, additions=[record], clean=None, left=left) is None and left == [record]
    assert in_place.current("en", word, additions=[{**record, "anchor": "gone"}], clean=clean, left=left) is None and len(left) == 2


def test_the_editor_writes_an_approved_sense_into_the_words_own_file(tmp_path, monkeypatch):
    monkeypatch.setattr(ingest_v4, "OUT", tmp_path)
    folder = tmp_path / "cc-claude-opus-5-5-v4" / "en"
    folder.mkdir(parents=True)
    word = entry("en", "minute", "NOUN")
    (folder / "minute.json").write_text(in_place.text_of(word), encoding="utf-8")
    clean = {"lexemes": [{"id": "L1", "lemma": "minute", "pos": "NOUN", "senses": [{"id": "S1", "definition": "a thing of some kind or other"}]}]}
    added = {"definition": "a very short moment, said loosely", "example": "Wait a minute, I am coming.", "cefr": "A2"}

    path = in_place.add_sense("en", "minute", {"lexeme": "L1", "anchor": "S1", "sense": added}, clean)

    assert path == folder / "minute.json" and json.loads(path.read_text(encoding="utf-8"))["lexemes"][0]["senses"][1] == added
    assert in_place.add_sense("en", "minute", {"lexeme": "L9", "anchor": "S1", "sense": added}, clean) is None  # no such lexeme
    assert in_place.add_sense("en", "absent", {"lexeme": "L1", "anchor": "S1", "sense": added}, clean) is None  # no such file
