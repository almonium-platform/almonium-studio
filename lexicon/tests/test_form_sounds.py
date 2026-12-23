"""The forms whose sound the headword does not give, listed with their sound (form_sounds.py)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import form_sounds  # noqa: E402
from form_sounds import FIRST, SECOND, SUB_SING, SUB_THEY, THEY, THIRD, italian_present  # noqa: E402


def readings(lemma, first):
    return [reading for _, _, reading in italian_present(lemma, first)]


def verb(lemma, lang="it", **more):
    variety = {"it": "it-IT", "fr": "fr-FR"}[lang]
    return {"lemma": lemma, "pos": "VERB", "kind": "word", "grammar": {"irregular": False},
            "pronunciations": [{"variety": variety, "ipa": "/a/"}], "senses": [{"definition": "to do a thing"}], **more}


def test_the_present_is_built_on_the_stem_as_the_first_person_stresses_it():
    """Where the stress falls is the verb's own; the endings and their spelling are every regular verb's."""
    assert readings("abitare", "àbito") == ["àbito", "àbiti", "àbita", "àbitano", "àbiti", "àbitino"]
    assert readings("invitare", "invìto") == ["invìto", "invìti", "invìta", "invìtano", "invìti", "invìtino"]
    # a hard c or g is kept before i with an h
    assert readings("dimenticare", "diméntico") == ["diméntico", "diméntichi", "diméntica", "diménticano", "diméntichi", "diméntichino"]
    assert readings("pagare", "pàgo")[1] == "pàghi" and readings("pagare", "pàgo")[5] == "pàghino"
    # an i that is spelling or a glide is not written twice; a stressed one is
    assert readings("studiare", "stùdio") == ["stùdio", "stùdi", "stùdia", "stùdiano", "stùdi", "stùdino"]
    assert readings("mangiare", "màngio")[1] == "màngi" and readings("mangiare", "màngio")[5] == "màngino"
    assert readings("inviare", "invìo") == ["invìo", "invìi", "invìa", "invìano", "invìi", "invìino"]
    # the second and third conjugations, with and without -isc-
    assert readings("temere", "témo") == ["témo", "témi", "téme", "témono", "téma", "témano"]
    assert readings("dormire", "dòrmo") == ["dòrmo", "dòrmi", "dòrme", "dòrmono", "dòrma", "dòrmano"]
    assert readings("finire", "finìsco") == ["finìsco", "finìsci", "finìsce", "finìscono", "finìsca", "finìscano"]
    assert readings("cucire", "cùcio") == ["cùcio", "cùci", "cùce", "cùciono", "cùcia", "cùciano"]
    cells = [features for _, features, _ in italian_present("abitare", "àbito")]
    assert cells == [FIRST, SECOND, THIRD, THEY, SUB_SING, SUB_THEY]
    assert [form for form, _, _ in italian_present("abitare", "àbito")][:4] == ["abito", "abiti", "abita", "abitano"]


def test_a_verb_with_no_first_person_has_its_third_and_what_is_no_such_verb_has_nothing():
    assert readings("piovere", "3:piòve") == ["piòve", "piòvono", "piòva", "piòvano"]
    assert readings("nevicare", "3:névica") == ["névica", "névicano", "névichi", "névichino"]
    for lemma, first in [("porre", "póngo"), ("abitare", "abito"), ("abitare", "àbita"), ("lavarsi", "làvo"), ("abitare", "?")]:
        assert italian_present(lemma, first) == [], (lemma, first)


def test_an_italian_verb_is_given_its_present_from_the_file_and_from_its_own_first_person(monkeypatch):
    monkeypatch.setitem(form_sounds.PRESENT, "it", {("abitare", None): "àbito", ("ripartire", 1): "ripàrto", ("ripartire", 2): "ripartìsco"})
    abitare = verb("abitare")
    assert form_sounds.settle("it", abitare, 1) == 6
    assert [(f["form"], f["reading"]) for f in abitare["forms"]][3] == ("abitano", "àbitano")
    assert form_sounds.settle("it", abitare, 1) == 0  # nothing a second time
    # two verbs of one spelling: each has its own
    leave, divide = verb("ripartire"), verb("ripartire")
    form_sounds.settle("it", leave, 1), form_sounds.settle("it", divide, 2)
    assert leave["forms"][0]["reading"] == "ripàrto" and divide["forms"][0]["reading"] == "ripartìsco"
    # a verb written from v4.15 lists its first person, and the others are built from it
    own = verb("telefonare", forms=[{"form": "telefono", "features": dict(FIRST), "reading": "telèfono"}])
    assert form_sounds.settle("it", own, 1) == 5
    assert [f["reading"] for f in own["forms"]] == ["telèfono", "telèfoni", "telèfona", "telèfonano", "telèfoni", "telèfonino"]
    # the entry's own first person is the one used where the file holds another, and the difference is counted
    monkeypatch.setitem(form_sounds.PRESENT["it"], ("telefonare", None), "telefóno")
    again = verb("telefonare", forms=[{"form": "telefono", "features": dict(FIRST), "reading": "telèfono"}])
    assert form_sounds.overtaken("it", again, 1) and not form_sounds.overtaken("it", verb("abitare"), 1)
    form_sounds.settle("it", again, 1)
    assert [f["reading"] for f in again["forms"]][3] == "telèfonano"
    # an irregular verb lists its own forms, a noun has none, another language has no such rule
    assert form_sounds.settle("it", verb("abitare", grammar={"irregular": True}), 1) == 0
    assert form_sounds.settle("it", {**verb("abitare"), "pos": "NOUN"}, 1) == 0
    assert form_sounds.settle("es", verb("abitare"), 1) == 0


def test_a_form_the_entry_lists_keeps_what_it_says(monkeypatch):
    monkeypatch.setitem(form_sounds.PRESENT, "it", {("abitare", None): "àbito"})
    held = verb("abitare", forms=[{"form": "abito", "features": dict(FIRST)},
                                  {"form": "abitano", "features": dict(THEY), "reading": "abitàno"}])
    assert form_sounds.settle("it", held, 1) == 5  # four new forms, and the reading the first lacked
    by_form = {(f["form"], f["features"]["Mood"], f["features"]["Number"]): f.get("reading") for f in held["forms"]}
    assert by_form[("abito", "Ind", "Sing")] == "àbito"
    assert by_form[("abitano", "Ind", "Plur")] == "abitàno"  # the entry's own is not overwritten


def test_a_french_form_written_like_another_word_is_listed_with_its_sound(monkeypatch):
    they = {"Mood": "Ind,Sub", "Tense": "Pres", "Person": "3", "Number": "Plur", "VerbForm": "Fin"}
    monkeypatch.setitem(form_sounds.FORMS, "fr", {("couver", "VERB"): [
        {"homograph": None, "form": "couvent", "features": they, "variety": "fr-FR", "ipa": "/ˈkuv/", "reading": None}]})
    couver = verb("couver", "fr")
    assert form_sounds.settle("fr", couver, 1) == 1
    assert couver["forms"] == [{"form": "couvent", "features": they, "ipa": {"fr-FR": "/ˈkuv/"}}]
    # not on the noun, and not in a variety the lexeme does not have
    assert form_sounds.settle("fr", {**verb("couver", "fr"), "pos": "NOUN"}, 1) == 0
    belgian = verb("couver", "fr")
    belgian["pronunciations"][0]["variety"] = "fr-BE"
    assert form_sounds.settle("fr", belgian, 1) == 0


def test_the_files_hold_what_the_rules_can_use():
    """Every row of the Italian file builds its forms, and every French row is a whole transcription."""
    for (lemma, _), first in form_sounds.PRESENT["it"].items():
        assert italian_present(lemma, first), (lemma, first)
    for rows in form_sounds.FORMS["fr"].values():
        for row in rows:
            assert row["variety"] == "fr-FR" and row["ipa"].startswith("/") and row["ipa"].endswith("/") and "ˈ" in row["ipa"], row
            assert {"Mood", "Tense", "Person", "Number", "VerbForm"} <= set(row["features"]), row
