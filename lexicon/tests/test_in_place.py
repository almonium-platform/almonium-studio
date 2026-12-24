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


def test_the_word_placeholder_a_writer_left_for_a_note_or_a_reason_is_taken_out_of_the_file():
    word = entry("en", "placeholder", "NOUN",
                 forms=[{"form": "placeholders", "features": {"Number": "Plur"}, "note": "PLACEHOLDER"}],
                 relations=[{"type": "confusable", "lemma": "placeholder", "pos": "NOUN", "why": "placeholder"},
                            {"type": "synonym", "lemma": "stand-in", "pos": "NOUN", "why": "a placeholder is a stand-in"}])
    new, done = in_place.shaped("en", word)
    lexeme = new["lexemes"][0]
    assert lexeme["lemma"] == "placeholder" and lexeme["forms"] == [{"form": "placeholders", "features": {"Number": "Plur"}}]
    assert lexeme["relations"] == [{"type": "synonym", "lemma": "stand-in", "pos": "NOUN", "why": "a placeholder is a stand-in"}]
    assert done["stand_ins_removed"] == 2 and in_place.shaped("en", new)[1] == {}
    alone = entry("en", "thing", "NOUN", relations=[{"type": "confusable", "lemma": "thing", "pos": "NOUN", "why": "placeholder"}])
    assert "relations" not in in_place.shaped("en", alone)[0]["lexemes"][0]


def test_the_rules_run_on_an_entry_that_holds_its_ids_and_leave_them_as_they_were():
    bar = entry("en", "handlebar", "NOUN", grammar={"countability": "Count", "note": "usually plural"})
    named = ingest_v4.identified("en", bar)
    new, done = in_place.shaped("en", named)
    assert done["note_clauses_read_into_fields"] == 1 and new["lexemes"][0]["grammar"]["number"] == "Plur"
    assert (new["lexemes"][0]["id"], new["lexemes"][0]["senses"][0]["id"]) == (named["lexemes"][0]["id"], named["lexemes"][0]["senses"][0]["id"])
    assert list(new["lexemes"][0]["senses"][0])[0] == "id"
    # the same entry, whichever came first: the rules or the identifiers
    assert new == ingest_v4.identified("en", in_place.shaped("en", bar)[0])
    assert in_place.shaped("en", new) == (new, {})


def test_a_second_run_changes_nothing():
    bar = entry("en", "handlebar", "NOUN", grammar={"countability": "Count", "note": "usually plural"})
    new, _ = in_place.shaped("en", bar)
    again, done = in_place.shaped("en", new)
    assert again == new and not done


def test_the_step_that_derives_the_clean_entry_runs_no_rule():
    """The file is the entry: what is served is what the file holds, and an entry not in today's shape is not
    mended on its way out (the owner, 24 December 2026: "no permanently broken entries that are only displayed
    correctly because we have some rule")."""
    bar = entry("en", "handlebar", "NOUN", grammar={"countability": "Count", "note": "usually plural; made of steel"})
    clean = ingest_v4.clean_entry("en", copy.deepcopy(bar), {"writer": "w"}, review=False)
    assert clean["lexemes"][0]["grammar"] == bar["lexemes"][0]["grammar"]  # as written: nothing read out of the note
    new, _ = in_place.shaped("en", bar)
    clean = ingest_v4.clean_entry("en", copy.deepcopy(new), {"writer": "w"}, review=False)
    assert clean["lexemes"][0]["grammar"] == new["lexemes"][0]["grammar"] == {"countability": "Count", "number": "Plur", "mainly": ["number"], "note": "made of steel"}
    assert set(clean) == {"schema", "language", "headword", "lexemes", "source"}  # and no count of work a rule did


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
    assert set(clean) == {"schema", "language", "headword", "lexemes", "source"}  # the clean copy carries no count of a rule's work
    assert counts["clauses of a note read into a field (a form, a gender, a number, how the word is used, a spelling, a link)"] == 1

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
