"""The pass that reads the notes on forms into features: what an answer may say, and which forms can take it."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import form_note_pass  # noqa: E402


def said(features=(), frequency=None, rest=""):
    return {"features": [{"key": key, "value": value} for key, value in features], "frequency": frequency, "rest": rest}


def test_an_answer_is_read_only_where_the_language_and_the_key_allow_it():
    read = form_note_pass.read
    assert read("pl", "only of groups that include men", said([("Gender", "Vir")])) == ({"Gender": "Vir"}, None, "")
    assert read("ru", "after в and на", said([("Case", "Loc2")], rest="after в and на")) == ({"Case": "Loc2"}, None, "after в and на")
    assert read("ru", "less common variant", said(frequency="sometimes")) == ({}, "sometimes", "")
    assert read("ru", "informal variant", said(rest="informal variant")) == ({}, None, "informal variant")
    assert read("ru", "only of groups that include men", said([("Gender", "Vir")])) is None  # Polish only
    assert read("pl", "short form", said([("Variant", "Vir")])) is None  # not a value of the key
    assert read("ru", "short form, mostly of being ill", said([("Variant", "Short")], rest="mostly when one is ill")) is None  # not the note's words


def test_a_form_takes_a_feature_only_where_what_it_says_already_allows_it():
    adjective, noun = {"pos": "ADJ"}, {"pos": "NOUN"}
    plural = {"form": "dobrzy", "features": {"Number": "Plur", "Case": "Nom"}, "note": "only of groups that include men"}
    assert form_note_pass.mend(adjective, plural, {"Gender": "Vir"}, None, "")
    assert plural == {"form": "dobrzy", "features": {"Number": "Plur", "Case": "Nom", "Gender": "Vir"}}
    singular = {"form": "dobry", "features": {"Number": "Sing", "Case": "Nom"}, "note": "only of groups that include men"}
    assert not form_note_pass.mend(adjective, singular, {"Gender": "Vir"}, None, "") and "Gender" not in singular["features"]
    wood = {"form": "лесу́", "features": {"Number": "Sing", "Case": "Loc"}, "note": "after в"}
    assert form_note_pass.mend(noun, wood, {"Case": "Loc2"}, None, "after в")
    assert wood == {"form": "лесу́", "features": {"Number": "Sing", "Case": "Loc2"}, "note": "after в"}
    tea = {"form": "ча́ю", "features": {"Number": "Sing", "Case": "Dat"}, "note": "for an amount of it"}
    assert not form_note_pass.mend(noun, tea, {"Case": "Par"}, None, "")  # a dative is not a second genitive
    hour = {"form": "часа́", "features": {"Number": "Sing", "Case": "Gen"}, "note": "after numbers"}
    assert form_note_pass.mend(noun, hour, {"Number": "Count"}, None, "") and hour["features"] == {"Number": "Count", "Case": "Gen"}
    rare = {"form": "профессоры", "features": {"Number": "Plur", "Case": "Nom"}, "note": "less common variant", "frequency": "often"}
    assert not form_note_pass.mend(noun, rare, {}, "sometimes", "")  # the form says otherwise


def work(tmp_path, monkeypatch, lang, items, first, second):
    monkeypatch.setattr(form_note_pass, "WORK", tmp_path / "work")
    monkeypatch.setattr(form_note_pass, "OUT", tmp_path / "out")
    monkeypatch.setattr(form_note_pass.note_pass, "healthy", lambda lang, path, entry: True)
    for folder, answers in (("batches", None), ("first", first), ("second", second)):
        (tmp_path / "work" / folder).mkdir(parents=True)
        content = {"lang": lang, "items": items} if answers is None else {"answer": {"items": [{"n": n, **a} for n, a in enumerate(answers, 1)]}}
        (tmp_path / "work" / folder / f"{lang}-0000.json").write_text(json.dumps(content), encoding="utf-8")


def test_what_both_models_read_the_same_is_written_into_every_form_that_carries_the_note(tmp_path, monkeypatch):
    def entry(lemma, forms):
        return {"language": "pl", "headword": lemma, "lexemes": [{"lemma": lemma, "pos": "ADJ", "kind": "word", "forms": forms, "senses": []}]}
    men, others, odd = "only of groups that include men", "with all other plural nouns", "in fixed phrases"
    good = entry("dobry", [{"form": "dobrzy", "features": {"Number": "Plur", "Case": "Nom"}, "note": men},
                            {"form": "dobre", "features": {"Number": "Plur", "Case": "Nom"}, "note": others}])
    old = entry("stary", [{"form": "starzy", "features": {"Number": "Plur", "Case": "Nom"}, "note": men},
                           {"form": "stara", "features": {"Number": "Sing", "Case": "Nom"}, "note": men},
                           {"form": "staro", "features": {}, "note": odd}])
    for word in (good, old):
        path = tmp_path / "out" / "w-v4" / "pl" / f"{word['headword']}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(word, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    items = [{"note": men, "examples": [], "places": [["w-v4", "dobry", 0, 0], ["w-v4", "stary", 0, 0], ["w-v4", "stary", 0, 1]]},
             {"note": others, "examples": [], "places": [["w-v4", "dobry", 0, 1]]}, {"note": odd, "examples": [], "places": [["w-v4", "stary", 0, 2]]}]
    work(tmp_path, monkeypatch, "pl", items,
         [said([("Gender", "Vir")]), said([("Gender", "Nvir")]), said([("Variant", "Short")])],
         [said([("Gender", "Vir")]), said([("Gender", "Vir")]), said(rest=odd)])
    counts = form_note_pass.apply()
    assert counts["forms given a feature"] == 2 and counts["refused: the form cannot take it"] == 1 and counts["the second model reads it otherwise"] == 2
    forms = {word: json.loads((tmp_path / "out" / "w-v4" / "pl" / f"{word}.json").read_text(encoding="utf-8"))["lexemes"][0]["forms"] for word in ("dobry", "stary")}
    assert forms["dobry"][0] == {"form": "dobrzy", "features": {"Number": "Plur", "Case": "Nom", "Gender": "Vir"}}
    assert forms["dobry"][1]["note"] == others and "Gender" not in forms["dobry"][1]["features"]  # the two models differ
    assert forms["stary"][0]["features"]["Gender"] == "Vir" and forms["stary"][1]["note"] == men and forms["stary"][2]["note"] == odd


def test_half_a_sentence_left_over_is_no_note_and_the_note_stays_whole(tmp_path, monkeypatch):
    note = "only with masculine personal nouns, which stand in the genitive"
    word = {"language": "pl", "headword": "trzy", "lexemes": [{"lemma": "trzy", "pos": "NUM", "kind": "word", "senses": [], "forms": [
        {"form": "trzech", "features": {"Number": "Plur", "Case": "Nom"}, "note": note}]}]}
    path = tmp_path / "out" / "w-v4" / "pl" / "trzy.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(word, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    left = said([("Gender", "Vir")], rest="which stand in the genitive")
    work(tmp_path, monkeypatch, "pl", [{"note": note, "examples": [], "places": [["w-v4", "trzy", 0, 0]]}], [left], [left])
    counts = form_note_pass.apply()
    form = json.loads(path.read_text(encoding="utf-8"))["lexemes"][0]["forms"][0]
    assert form["features"]["Gender"] == "Vir" and form["note"] == note
    assert counts["what is left does not stand alone: the note stays whole"] == 1

