"""The pass that writes what prompts v4.24 and v4.25 ask for into the entries written before: which words are asked about,
what an answer may say, and that a value is written only where two models give the same one."""
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import next_word_pass as pass_  # noqa: E402

BELLO = {"lemma": "bello", "pos": "ADJ", "grammar": {"comparable": True, "note": "before a noun takes article-like forms: bel, bell', bei, begli"},
         "forms": [{"form": "bel", "features": {"Gender": "Masc", "Number": "Sing"}},
                   {"form": "bell'", "features": {"Gender": "Masc,Fem", "Number": "Sing"}},
                   {"form": "begli", "features": {"Gender": "Masc", "Number": "Plur"}, "note": "before a vowel, s + consonant, z; optional in speech"}]}


def copy(lexeme):
    return {**lexeme, "grammar": dict(lexeme.get("grammar") or {}), "forms": [{**f, "features": dict(f["features"])} for f in lexeme.get("forms") or []],
            "spellings": [dict(s) for s in lexeme.get("spellings") or []]}


def test_a_word_is_asked_about_only_where_a_form_may_be_chosen_by_the_next_word():
    shown = pass_.candidate("forms", "it", BELLO)
    assert shown["note"].startswith("before a noun") and [f["form"] for f in shown["forms"]] == ["bel", "bell'", "begli"]
    plain = {"lemma": "alto", "pos": "ADJ", "forms": [{"form": "alta", "features": {"Gender": "Fem", "Number": "Sing"}}]}
    assert pass_.candidate("forms", "it", plain) is None  # an ordinary feminine, no note
    verb = {"lemma": "andare", "pos": "VERB", "forms": [{"form": "vo", "features": {"Person": "1"}, "note": "Tuscan"}]}
    assert pass_.candidate("forms", "it", verb) is None
    done = copy(BELLO)
    done["forms"][0]["features"]["Before"] = "Cons"
    assert pass_.candidate("forms", "it", done) is None  # said already


def test_the_italian_words_asked_about_are_one_syllable_in_a_vowel_and_the_four_longer_ones():
    def word(lemma, ipa, **more):
        return {"lemma": lemma, "pos": "ADP", "pronunciations": [{"variety": "it-IT", "ipa": ipa}], "senses": [{"definition": "x"}], **more}
    assert pass_.candidate("double", "it", word("a", "/ˈa/"))["ipa"] == "/ˈa/"
    assert pass_.candidate("double", "it", word("come", "/ˈko.me/")) is not None
    assert pass_.candidate("double", "it", word("casa", "/ˈka.sa/")) is None
    assert pass_.candidate("double", "it", word("con", "/ˈkon/")) is None
    assert pass_.candidate("double", "it", word("a", "/ˈa/", grammar={"next_start": "Double"})) is None


def test_an_answer_on_forms_is_read_only_where_the_values_and_the_notes_allow_it():
    shown = pass_.candidate("forms", "it", BELLO)
    good = {"forms": [{"i": 0, "before": ["Cons"], "placement": None, "rest": ""},
                      {"i": 2, "before": ["Impure", "Vowel"], "placement": None, "rest": "optional in speech"}], "note_rest": ""}
    assert pass_.read("forms", "it", shown, good) == ({0: ("Cons", None, ""), 2: ("Vowel,Impure", None, "optional in speech")}, "")
    assert pass_.read("forms", "fr", shown, good) is None  # Impure is Italian's
    assert pass_.read("forms", "it", shown, {"forms": [{"i": 9, "before": ["Cons"], "placement": None, "rest": ""}], "note_rest": None}) is None
    assert pass_.read("forms", "it", shown, {"forms": [{"i": 0, "before": ["Cons"], "placement": "Pre", "rest": ""}], "note_rest": None}) is None
    reworded = {"forms": [{"i": 2, "before": ["Vowel"], "placement": None, "rest": "may be left out when speaking"}], "note_rest": None}
    assert pass_.read("forms", "it", shown, reworded) is None  # not the note's own words
    nothing = {"forms": [{"i": 0, "before": [], "placement": None, "rest": ""}], "note_rest": None}
    assert pass_.read("forms", "it", shown, nothing) == ({}, BELLO["grammar"]["note"])


def test_a_form_gets_what_both_models_give_and_keeps_its_note_where_they_leave_different_words():
    shown = pass_.candidate("forms", "it", BELLO)
    first = ({0: ("Cons", None, ""), 1: ("Vowel", None, ""), 2: ("Vowel,Impure", None, "optional in speech")}, "")
    second = ({0: ("Cons", None, ""), 1: ("Vowel", None, ""), 2: ("Vowel,Impure", None, "")}, "")
    lexeme, counts = copy(BELLO), Counter()
    assert pass_.mend("forms", "it", lexeme, shown, first, second, counts) == 3
    assert [f["features"].get("Before") for f in lexeme["forms"]] == ["Cons", "Vowel", "Vowel,Impure"]
    assert lexeme["forms"][2]["note"] == BELLO["forms"][2]["note"]  # the two leave different words
    assert lexeme["grammar"] == {"comparable": True}  # both say the forms now say the note
    lexeme, counts = copy(BELLO), Counter()
    other = ({0: ("Cons", None, ""), 1: ("Cons", None, ""), 2: ("Vowel,Impure", None, "optional in speech")}, "")
    assert pass_.mend("forms", "it", lexeme, shown, first, other, counts) == 2
    assert "Before" not in lexeme["forms"][1]["features"] and lexeme["forms"][2]["note"] == "optional in speech"
    assert lexeme["grammar"]["note"] == BELLO["grammar"]["note"]  # one form was read two ways: the word's note stays


def test_a_spanish_form_taken_before_its_noun_says_placement():
    grande = {"lemma": "grande", "pos": "ADJ", "forms": [{"form": "gran", "features": {"Number": "Sing"}, "note": "before a singular noun"}]}
    shown = pass_.candidate("forms", "es", grande)
    got = pass_.read("forms", "es", shown, {"forms": [{"i": 0, "before": [], "placement": "Pre", "rest": ""}], "note_rest": None})
    lexeme = copy(grande)
    assert pass_.mend("forms", "es", lexeme, shown, got, got, Counter()) == 1
    assert lexeme["forms"] == [{"form": "gran", "features": {"Number": "Sing", "Placement": "Pre"}}]


def test_doubling_is_written_only_where_both_models_say_it():
    a = {"lemma": "a", "pos": "ADP", "grammar": {"note": "x"}}
    assert pass_.mend("double", "it", a, None, True, True, Counter()) == 1 and a["grammar"] == {"note": "x", "next_start": "Double"}
    di = {"lemma": "di", "pos": "ADP"}
    assert pass_.mend("double", "it", di, None, True, False, Counter()) == 0 and "grammar" not in di


def test_a_reformed_spelling_is_one_of_the_word_s_own_and_never_all_of_them():
    oignon = {"lemma": "oignon", "pos": "NOUN", "spellings": [{"text": "oignon"}, {"text": "ognon"}]}
    shown = pass_.candidate("reformed", "fr", oignon)
    assert pass_.read("reformed", "fr", shown, {"reformed": ["ognon"]}) == frozenset({"ognon"})
    assert pass_.read("reformed", "fr", shown, {"reformed": []}) == frozenset()
    assert pass_.read("reformed", "fr", shown, {"reformed": ["onion"]}) is None
    assert pass_.read("reformed", "fr", shown, {"reformed": ["oignon", "ognon"]}) is None
    lexeme, counts = copy(oignon), Counter()
    assert pass_.mend("reformed", "fr", lexeme, shown, frozenset({"ognon"}), frozenset({"ognon"}), counts) == 1
    assert lexeme["spellings"] == [{"text": "oignon"}, {"text": "ognon", "reformed": True}]
    lexeme = copy(oignon)
    assert pass_.mend("reformed", "fr", lexeme, shown, frozenset({"ognon"}), frozenset(), Counter()) == 0 and lexeme["spellings"] == oignon["spellings"]
    assert pass_.candidate("reformed", "fr", lexeme) is not None and pass_.candidate("reformed", "fr", {"lemma": "x", "pos": "NOUN"}) is None


def test_an_example_left_alone_is_no_note():
    tercero = {"lemma": "tercero", "pos": "ADJ", "forms": [{"form": "tercer", "features": {"Gender": "Masc"}, "note": "before a masculine singular noun: el tercer piso"}]}
    shown = pass_.candidate("forms", "es", tercero)
    got = pass_.read("forms", "es", shown, {"forms": [{"i": 0, "before": [], "placement": "Pre", "rest": "el tercer piso"}], "note_rest": None})
    lexeme = copy(tercero)
    assert pass_.mend("forms", "es", lexeme, shown, got, got, Counter()) == 1
    assert lexeme["forms"][0] == {"form": "tercer", "features": {"Gender": "Masc", "Placement": "Pre"}, "note": tercero["forms"][0]["note"]}


def _noun(lemma, ipa, note=None, **grammar):
    return {"lemma": lemma, "pos": "NOUN", "pronunciations": [{"variety": "es-ES", "ipa": ipa}], "senses": [{"definition": "x"}],
            "grammar": {"gender": "Fem", **grammar, **({"note": note} if note else {})}}


def test_the_spanish_nouns_asked_about_are_feminine_and_begin_with_a_stressed_a():
    assert pass_.candidate("el", "es", _noun("agua", "/ˈa.ɡwa/", "takes el and un in the singular: el agua"))["note"].startswith("takes el")
    assert pass_.candidate("el", "es", _noun("hache", "/ˈa.tʃe/")) is not None
    assert pass_.candidate("el", "es", _noun("a", "/a/")) is not None
    assert pass_.candidate("el", "es", _noun("amiga", "/a.ˈmi.ɣa/")) is None  # the a is not stressed
    assert pass_.candidate("el", "es", _noun("agua", "/ˈa.ɡwa/", initial="Vowel")) is None  # said already
    assert pass_.candidate("el", "es", {**_noun("árabe", "/ˈa.ɾa.βe/"), "grammar": {"gender": "Com"}}) is None
    assert pass_.candidate("el", "es", {**_noun("alto", "/ˈal.to/"), "grammar": {"gender": "Masc"}}) is None


def test_a_spanish_noun_gets_the_article_both_models_name_and_loses_only_the_note_both_leave_alike():
    note = "takes el and un in the singular because of the stressed a: el agua fría, las aguas"
    agua = _noun("agua", "/ˈa.ɡwa/", note)
    shown = pass_.candidate("el", "es", agua)
    assert pass_.read("el", "es", shown, {"article": "el", "note_rest": ""}) == ("Vowel", "")
    assert pass_.read("el", "es", shown, {"article": "none", "note_rest": note}) == (None, note)
    area = pass_.candidate("el", "es", _noun("área", "/ˈa.ɾe.a/", "takes el and un in the singular (el área, un área) but stays feminine"))
    assert pass_.read("el", "es", area, {"article": "el", "note_rest": "but stays feminine"}) == ("Vowel", "stays feminine")
    assert pass_.read("el", "es", area, {"article": "el", "note_rest": "stays feminine."}) == ("Vowel", "stays feminine")
    assert pass_.read("el", "es", shown, {"article": "el", "note_rest": "always masculine article"}) == ("Vowel", False)
    counts = Counter()
    assert pass_.mend("el", "es", agua, shown, ("Vowel", ""), ("Vowel", ""), counts) == 1
    assert agua["grammar"] == {"gender": "Fem", "initial": "Vowel"}

    haz = _noun("haz", "/ˈaθ/", "takes el in the singular: el haz, la haz is also found")
    assert pass_.mend("el", "es", haz, pass_.candidate("el", "es", haz), ("Vowel", "la haz is also found"), ("Vowel", ""), counts) == 1
    assert haz["grammar"]["initial"] == "Vowel" and haz["grammar"]["note"].startswith("takes el")  # the two leave different words

    hache = _noun("hache", "/ˈa.tʃe/", "takes the article la despite the stressed initial a: la hache")
    assert pass_.mend("el", "es", hache, pass_.candidate("el", "es", hache), ("Cons", ""), ("Cons", ""), counts) == 1
    assert hache["grammar"] == {"gender": "Fem", "initial": "Cons"}

    alfa = _noun("alfa", "/ˈal.fa/", "takes el and un in the singular: el alfa")
    assert pass_.mend("el", "es", alfa, pass_.candidate("el", "es", alfa), ("Vowel", ""), ("Cons", ""), counts) == 0
    assert "initial" not in alfa["grammar"] and alfa["grammar"]["note"]
    arras = _noun("arras", "/ˈa.ras/")
    assert pass_.mend("el", "es", arras, pass_.candidate("el", "es", arras), (None, None), (None, None), counts) == 0
    assert counts["the two name different articles"] == 1 and counts["neither article can be said"] == 1


def test_a_third_reading_is_set_beside_what_the_entry_says_today():
    done = copy(BELLO)
    done["forms"][0]["features"]["Before"] = "Cons"
    shown = pass_.candidate("forms", "it", BELLO)
    assert pass_.stands("forms", done, shown) == {0: ("Cons", None)}
    assert pass_.said("forms", ({0: ("Cons", None, ""), 2: ("Vowel,Impure", None, "optional in speech")}, None)) == {0: ("Cons", None), 2: ("Vowel,Impure", None)}
    assert pass_.stands("forms", {**done, "forms": done["forms"][:2]}, shown) is None  # not the forms that were shown
    word = {"lemma": "évènement", "pos": "NOUN", "spellings": [{"text": "événement"}, {"text": "évènement", "reformed": True}]}
    assert pass_.stands("reformed", word, {"word": "évènement", "pos": "NOUN"}) == pass_.said("reformed", frozenset({"évènement"})) == {"évènement": True}
    assert pass_.said("double", True) == {"": "Double"} and pass_.said("double", False) == {} and pass_.said("el", ("Vowel", None)) == {"": "Vowel"}
    assert pass_.said("reformed", None) is None  # an answer that cannot be


def test_what_the_sources_settled_is_written_and_taken_out(tmp_path, monkeypatch):
    import json
    monkeypatch.setattr(pass_, "OUT", tmp_path / "out")
    monkeypatch.setattr(pass_, "WORK", tmp_path / "work")
    monkeypatch.setattr(pass_.note_pass, "healthy", lambda lang, path, entry: True)
    folder = tmp_path / "out" / "writer" / "fr"
    folder.mkdir(parents=True)
    (tmp_path / "work" / "reformed").mkdir(parents=True)
    entry = {"lexemes": [{"lemma": "relais", "pos": "NOUN", "spellings": [{"text": "relais"}, {"text": "relai"}]},
                         {"lemma": "rewriter", "pos": "NOUN", "spellings": [{"text": "rewriter"}, {"text": "rewriteur", "reformed": True}]}]}
    (folder / "relais.json").write_text(pass_.in_place.text_of(entry), encoding="utf-8")
    (tmp_path / "work" / "reformed" / "settled.json").write_text(json.dumps([
        {"place": ["writer", "relais", 0], "word": "relais", "of": "relai", "value": True, "why": "the list"},
        {"place": ["writer", "relais", 1], "word": "rewriter", "of": "rewriteur", "value": None, "why": "in no source"},
        {"place": ["writer", "relais", 1], "word": "another", "of": "rewriteur", "value": True, "why": "not this lexeme"}]), encoding="utf-8")
    counts = pass_.settle("reformed")
    assert counts["written"] == 1 and counts["taken out"] == 1 and counts["not the lexeme that was shown"] == 1
    after = json.loads((folder / "relais.json").read_text(encoding="utf-8"))["lexemes"]
    assert after[0]["spellings"][1] == {"text": "relai", "reformed": True} and after[1]["spellings"][1] == {"text": "rewriteur"}


def test_a_spelling_the_entry_does_not_write_is_added_after_the_traditional_one(tmp_path, monkeypatch):
    import json
    monkeypatch.setattr(pass_, "OUT", tmp_path / "out")
    monkeypatch.setattr(pass_, "WORK", tmp_path / "work")
    monkeypatch.setattr(pass_.note_pass, "healthy", lambda lang, path, entry: True)
    folder = tmp_path / "out" / "writer" / "fr"
    folder.mkdir(parents=True)
    (tmp_path / "work" / "reformed").mkdir(parents=True)
    entry = {"lexemes": [{"lemma": "bien-être", "pos": "NOUN", "kind": "multiword", "components": ["bien", "être"], "senses": []},
                         {"lemma": "relais", "pos": "NOUN", "spellings": [{"text": "relais"}, {"text": "relay", "varieties": ["fr-CA"]}]}]}
    (folder / "bien-être.json").write_text(pass_.in_place.text_of(entry), encoding="utf-8")
    (tmp_path / "work" / "reformed" / "settled.json").write_text(json.dumps([
        {"place": ["writer", "bien-être", 0], "word": "bien-être", "of": "bienêtre", "value": True, "add": True, "why": "the list"},
        {"place": ["writer", "bien-être", 1], "word": "relais", "of": "relai", "value": True, "add": True, "why": "the list"},
        {"place": ["writer", "bien-être", 1], "word": "relais", "of": "relé", "value": True, "why": "not written, and not to add"}]), encoding="utf-8")
    counts = pass_.settle("reformed")
    assert counts["written"] == 2 and counts["no such spelling, or one from before a reform"] == 1
    after = json.loads((folder / "bien-être.json").read_text(encoding="utf-8"))["lexemes"]
    assert list(after[0]) == ["lemma", "pos", "kind", "spellings", "components", "senses"]
    assert after[0]["spellings"] == [{"text": "bien-être"}, {"text": "bienêtre", "reformed": True}]
    assert after[1]["spellings"] == [{"text": "relais"}, {"text": "relay", "varieties": ["fr-CA"]}, {"text": "relai", "reformed": True}]
