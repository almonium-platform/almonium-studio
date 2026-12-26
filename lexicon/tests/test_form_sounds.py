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


def test_what_is_no_such_verb_or_no_such_form_has_nothing():
    for lemma, first in [("porre", "póngo"), ("abitare", "abito"), ("abitare", "àbita"), ("lavarsi", "làvo"), ("abitare", "?"),
                         ("piovere", "3:piòve")]:
        assert italian_present(lemma, first) == [], (lemma, first)


def test_an_italian_verb_is_given_its_present_from_the_first_person_it_lists():
    own = verb("telefonare", forms=[{"form": "telefono", "features": dict(FIRST), "reading": "telèfono"}])
    assert form_sounds.settle("it", own) == 5
    assert [f["reading"] for f in own["forms"]] == ["telèfono", "telèfoni", "telèfona", "telèfonano", "telèfoni", "telèfonino"]
    assert form_sounds.settle("it", own) == 0  # nothing a second time
    # two verbs of one spelling: each has its own
    leave = verb("ripartire", forms=[{"form": "riparto", "features": dict(FIRST), "reading": "ripàrto"}])
    divide = verb("ripartire", forms=[{"form": "ripartisco", "features": dict(FIRST), "reading": "ripartìsco"}])
    form_sounds.settle("it", leave), form_sounds.settle("it", divide)
    assert leave["forms"][3]["reading"] == "ripàrtono" and divide["forms"][3]["reading"] == "ripartìscono"
    # a verb that lists no first person, or lists it without its stress, is given nothing: no file holds one for it
    assert form_sounds.settle("it", verb("abitare")) == 0
    assert form_sounds.settle("it", verb("abitare", forms=[{"form": "abito", "features": dict(FIRST)}])) == 0
    # a verb that has only the third person lists its forms itself
    rain = verb("piovere", forms=[{"form": "piove", "features": dict(THIRD), "reading": "piòve"}])
    assert form_sounds.settle("it", rain) == 0 and len(rain["forms"]) == 1
    # an irregular verb lists its own forms, a noun has none, another language has no such rule
    first = {"form": "abito", "features": dict(FIRST), "reading": "àbito"}
    assert form_sounds.settle("it", verb("abitare", grammar={"irregular": True}, forms=[dict(first)])) == 0
    assert form_sounds.settle("it", {**verb("abitare", forms=[dict(first)]), "pos": "NOUN"}) == 0
    assert form_sounds.settle("es", verb("abitare", forms=[dict(first)])) == 0
    assert form_sounds.settle("fr", verb("couver", "fr")) == 0


def test_a_form_the_entry_lists_keeps_what_it_says():
    held = verb("abitare", forms=[{"form": "abito", "features": dict(FIRST), "reading": "àbito"},
                                  {"form": "abiti", "features": dict(SECOND)},
                                  {"form": "abitano", "features": dict(THEY), "reading": "abitàno"}])
    assert form_sounds.settle("it", held) == 4  # three new forms, and the reading the second lacked
    by_form = {(f["form"], f["features"]["Mood"], f["features"]["Number"]): f.get("reading") for f in held["forms"]}
    assert by_form[("abiti", "Ind", "Sing")] == "àbiti"
    assert by_form[("abitano", "Ind", "Plur")] == "abitàno"  # the entry's own is not overwritten


def test_no_table_of_words_stands_beside_the_scripts():
    """A fact about a word is in the word's entry. Six tables and a word list stood here until 23 December 2026,
    and were written into the entries they filled; a new one would be a second place to keep in step."""
    here = Path(form_sounds.__file__).resolve().parent
    assert sorted(path.name for path in here.glob("*.tsv")) == []


def test_a_form_that_carries_its_stressed_spelling_carries_no_transcription():
    lexeme = {"lemma": "рука", "pronunciations": [{"variety": "uk-UA", "ipa": "/ru.ˈkɑ/", "reading": "рука́"}], "forms": [
        {"form": "руки", "reading": "руки́", "ipa": {"uk-UA": "/ru.ˈkɪ/"}},      # its reading says it
        {"form": "рук", "ipa": {"uk-UA": "/ˈruk/"}},                             # one syllable: no stress to mark
        {"form": "руку", "ipa": {"uk-UA": "/ˈru.ku/"}},                          # nothing else says its stress: kept
        {"form": "руці", "reading": "руці́"}]}
    assert form_sounds.unneeded(lexeme) == 2
    assert [("ipa" in form) for form in lexeme["forms"]] == [False, False, True, False]
    assert lexeme["pronunciations"][0]["ipa"] == "/ru.ˈkɑ/" and form_sounds.unneeded(lexeme) == 0
