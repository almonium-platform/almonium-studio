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



# prompt v4.29: a form's own register, and the Dutch noun that stays singular after a number


def test_a_form_has_one_register_and_only_the_four_languages_give_it():
    read = form_note_pass.read
    assert read("ru", "в разговорной речи", said([("Style", "Coll")])) == ({"Style": "Coll"}, None, "")
    assert read("nl", "verbogen vorm voor een zelfstandig naamwoord, informeel", said([("Style", "Coll")], rest="verbogen vorm voor een zelfstandig naamwoord")) \
        == ({"Style": "Coll"}, None, "verbogen vorm voor een zelfstandig naamwoord")
    assert read("pl", "forma książkowa", said([("Style", "Form"), ("Style", "Arch")])) is None  # one register
    assert read("pl", "forma książkowa", said([("Style", "Poet")])) is None  # not a value
    noun = {"pos": "NOUN"}
    soup = {"form": "бульону", "features": {"Case": "Par", "Number": "Sing"}, "note": "разговорное"}
    assert form_note_pass.mend(noun, soup, {"Style": "Coll"}, None, "") and soup == {"form": "бульону", "features": {"Case": "Par", "Number": "Sing", "Style": "Coll"}}
    dated = {"form": "сыны", "features": {"Case": "Nom", "Number": "Plur", "Style": "Arch"}, "note": "высокий стиль"}
    assert not form_note_pass.mend(noun, dated, {"Style": "Form"}, None, "") and dated["features"]["Style"] == "Arch"  # it has one


def test_the_singular_a_dutch_noun_keeps_after_a_number_is_said_in_its_grammar():
    def noun(form, **more):
        return {"lemma": "ampère", "pos": "NOUN", "grammar": {"gender": "Masc"}, "forms": [form, {"form": "ampères", "features": {"Number": "Plur"}}],
                "senses": [{"definition": "a"}, {"definition": "b"}], **more}
    listed = {"form": "ampère", "features": {"Number": "Plur"}, "note": "na een getal"}
    unit = noun(listed)
    assert form_note_pass.mend(unit, listed, {"Number": "Count"}, None, "", "nl")
    assert unit["grammar"] == {"gender": "Masc", "after_number": "Sing"} and listed.get("gone") is True  # the caller takes the form out
    money = {"form": "ampère", "features": {"Number": "Count"}, "note": "na een getal, voor een geldbedrag", "senses": [2]}
    coin = noun(money)
    assert form_note_pass.mend(coin, money, {"Number": "Count"}, None, "voor een geldbedrag", "nl")
    assert coin["senses"][1]["grammar"] == {"after_number": "Sing"} and "after_number" not in coin["grammar"]
    assert money == {"form": "ampère", "features": {"Number": "Count"}, "note": "voor een geldbedrag", "senses": [2]}  # what is left stays on the form
    pieces = {"form": "stuks", "features": {"Number": "Plur"}, "note": "na een getal"}
    piece = {**noun(pieces), "lemma": "stuk"}
    assert form_note_pass.mend(piece, pieces, {"Number": "Count"}, None, "", "nl")
    assert pieces == {"form": "stuks", "features": {"Number": "Count"}} and "after_number" not in piece["grammar"]  # a form of its own
    only = {"form": "ampère", "features": {"Number": "Plur"}, "note": "na een getal"}
    plural = noun(only, grammar={"number": "Plur"})
    assert not form_note_pass.mend(plural, only, {"Number": "Count"}, None, "", "nl") and "gone" not in only


def test_a_form_with_nothing_left_to_say_is_taken_out_of_the_file(tmp_path, monkeypatch):
    note = "na een getal"
    word = {"language": "nl", "headword": "ampère", "lexemes": [{"lemma": "ampère", "pos": "NOUN", "kind": "word", "senses": [], "forms": [
        {"form": "ampère", "features": {"Number": "Plur"}, "note": note}, {"form": "ampères", "features": {"Number": "Plur"}, "note": note}]}]}
    path = tmp_path / "out" / "w-v4" / "nl" / "ampère.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(word, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    monkeypatch.setattr(form_note_pass.in_place, "shaped", lambda lang, entry: (entry, {}))
    count = said([("Number", "Count")])
    work(tmp_path, monkeypatch, "nl", [{"note": note, "examples": [], "places": [["w-v4", "ampère", 0, 0], ["w-v4", "ampère", 0, 1]]}], [count], [count])
    counts = form_note_pass.apply()
    lexeme = json.loads(path.read_text(encoding="utf-8"))["lexemes"][0]
    assert lexeme["grammar"] == {"after_number": "Sing"} and lexeme["forms"] == [{"form": "ampères", "features": {"Number": "Count"}}]
    assert counts["forms given a feature"] == 2 and form_note_pass.apply()["files changed"] == 0  # a second run changes nothing


# 25 December 2026: a numeral's forms for men, and a form the 2019 orthography allows


def test_a_numerals_form_takes_the_plural_gender_without_a_number():
    numeral, men = {"pos": "NUM"}, "z rzeczownikami oznaczającymi mężczyzn lub grupy, w których są mężczyźni"
    forty = {"form": "czterdziestu", "features": {"Case": "Nom,Acc", "Gender": "Masc", "NumType": "Card"}, "note": men}
    assert form_note_pass.mend(numeral, forty, {"Gender": "Vir"}, None, "")
    assert forty == {"form": "czterdziestu", "features": {"Case": "Nom,Acc", "Gender": "Vir", "NumType": "Card"}}
    two = {"form": "dwóch", "features": {"Case": "Acc"}, "note": men}
    assert form_note_pass.mend(numeral, two, {"Gender": "Vir"}, None, "") and two["features"] == {"Case": "Acc", "Gender": "Vir"}
    rest = "ze wszystkimi rzeczownikami oprócz nazw mężczyzn"
    many = {"form": "tyle", "features": {"Case": "Nom,Acc"}, "note": rest}
    assert form_note_pass.mend(numeral, many, {"Gender": "Nvir"}, None, "") and many["features"] == {"Case": "Nom,Acc", "Gender": "Nvir"}
    # dwa and dwie say which gender they go with: that stays
    for gender in ("Masc,Neut", "Fem", "Masc"):
        other = {"form": "dwa", "features": {"Case": "Nom,Acc", "Gender": gender}, "note": rest}
        assert not form_note_pass.mend(numeral, other, {"Gender": "Nvir"}, None, "") and other["features"]["Gender"] == gender
    women = {"form": "dwie", "features": {"Case": "Nom,Acc", "Gender": "Fem"}, "note": men}
    assert not form_note_pass.mend(numeral, women, {"Gender": "Vir"}, None, "")  # a feminine form is not the one for men
    # another part of speech still needs its plural
    adjective = {"form": "dobry", "features": {"Case": "Nom"}, "note": men}
    assert not form_note_pass.mend({"pos": "ADJ"}, adjective, {"Gender": "Vir"}, None, "")
    single = {"form": "jednego", "features": {"Case": "Acc", "Number": "Sing"}, "note": men}
    assert not form_note_pass.mend(numeral, single, {"Gender": "Vir"}, None, "")  # a numeral's form that names a number is judged by it


def test_a_form_the_2019_orthography_allows_says_so_as_a_feature():
    reformed = form_note_pass.reformed
    form = {"form": "радости", "features": {"Case": "Gen", "Number": "Sing"}, "note": "допускається правописом 2019 року", "frequency": "sometimes"}
    assert reformed("uk", form)
    assert form == {"form": "радости", "features": {"Case": "Gen", "Number": "Sing", "Reformed": "Yes"}, "frequency": "sometimes"}
    assert not reformed("uk", form)  # a second run changes nothing
    more = {"form": "вільности", "features": {"Case": "Gen"}, "note": "варіант, дозволений новою редакцією правопису; рідко в усному мовленні"}
    assert reformed("uk", more) and more == {"form": "вільности", "features": {"Case": "Gen", "Reformed": "Yes"}, "note": "рідко в усному мовленні"}
    plain = {"form": "гласности", "features": {"Case": "Gen"}, "note": "менш уживаний варіант родового відмінка"}
    assert not reformed("uk", plain) and "Reformed" not in plain["features"]  # the note does not name the reform
    russian = {"form": "x", "features": {}, "note": "после реформы 2019 года"}
    assert not reformed("ru", russian) and russian["note"] == "после реформы 2019 года"  # Ukrainian only
    assert not reformed("uk", {"form": "x", "features": {}})


def test_an_abbreviation_at_the_end_of_what_is_left_keeps_its_stop():
    read = form_note_pass.read
    note = "второй вариант мн. ч., в разговорной речи"
    assert read("ru", note, said([("Style", "Coll")], rest="второй вариант мн. ч.")) == ({"Style": "Coll"}, None, "второй вариант мн. ч.")
    note = "jako podmiot, o mężczyznach: rzeczownik w dopełniaczu, czasownik w lp."
    assert read("pl", note, said([("Gender", "Vir")], rest="jako podmiot: rzeczownik w dopełniaczu, czasownik w lp."))[2].endswith("w lp.")
    assert read("ru", "разговорное, наряду с супа.", said([("Style", "Coll")], rest="наряду с супа."))[2] == "наряду с супа"  # a sentence's stop goes
