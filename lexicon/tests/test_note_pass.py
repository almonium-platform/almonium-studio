"""The model pass over the notes: what an answer may say, and what is written into an entry."""
import copy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import note_pass  # noqa: E402


def entry(lang, lemma, pos, note, senses=None, **grammar):
    return {"language": lang, "headword": lemma, "lexemes": [{
        "lemma": lemma, "pos": pos, "kind": "word", "grammar": {**grammar, "note": note},
        "pronunciations": [{"variety": {"en": "en-US", "es": "es-ES", "de": "de-DE", "fr": "fr-FR", "it": "it-IT"}[lang], "ipa": "/ˈa/"}],
        "senses": senses or [{"definition": "a thing of some kind or other", "example": "This is a thing of that kind.", "cefr": "B1"}]}]}


def item(e, clause, holder=0):
    return {"writer": "w", "headword": e["headword"], "lexeme": 0, "holder": holder, "lemma": e["lexemes"][0]["lemma"], "clause": clause}


def said(fields=(), rest="", respelling=()):
    return {"fields": [{"key": k, "value": v, "level": level} for k, v, level in fields], "respelling": list(respelling), "rest": rest}


def test_an_answer_is_read_into_the_entrys_own_values():
    got = note_pass.read({}, said([("number", "Plur", "mainly"), ("used_in", "Polarity=Neg,Mood=Int", "often"), ("sentence_place", "End,Start", "plain"),
                                   ("comparable", "false", "plain")], "even for one bar"))
    assert got == ([("number", "Plur", "mainly"), ("used_in", [{"Polarity": "Neg"}, {"Mood": "Int"}], "often"),
                    ("sentence_place", ["Start", "End"], None), ("comparable", False, None)], "even for one bar")
    for wrong in [("number", "Dual", "plain"), ("used_in", "Tense=Past", "plain"), ("comparable", "true", "plain"), ("loan", "en", "often"),
                  ("gender_also", "Masc,Masc", "plain"), ("valency", "Tr", "plain")]:
        assert note_pass.read({}, said([wrong])) is None


def test_a_clause_becomes_its_fields_and_what_is_left():
    bar = entry("en", "handlebar", "NOUN", "usually plural, even for one bar; made of steel", countability="Count")
    mended = note_pass.mend("en", bar, item(bar, "usually plural, even for one bar"), [("number", "Plur", "mainly")], "even for one bar")
    assert mended["lexemes"][0]["grammar"] == {"countability": "Count", "note": "even for one bar; made of steel", "number": "Plur", "mainly": ["number"]}
    town = entry("de", "Neumarkt", "PROPN", "used without an article", gender="Neut")
    mended = note_pass.mend("de", town, item(town, "used without an article"), [("article", "No", None)], "")
    assert mended["lexemes"][0]["grammar"] == {"gender": "Neut", "article": "No"}
    get = entry("es", "conseguir", "VERB", "gu > g before a and o")
    mended = note_pass.mend("es", get, item(get, "gu > g before a and o"), [("respelling", {"change": "gu", "to": "g", "before": ["a", "o"]}, None)], "")
    assert mended["lexemes"][0]["grammar"] == {"respelling": [{"change": "gu", "to": "g", "before": ["a", "o"]}]}


def test_a_sense_note_fills_the_senses_grammar_and_a_respelling_the_words():
    senses = [{"definition": "a thing of some kind or other", "example": "This is a thing of that kind.", "cefr": "B1",
               "grammar": {"note": "often passive; c becomes qu before e: toqué"}}]
    touch = entry("es", "tocar", "VERB", "common", senses=senses)
    mended = note_pass.mend("es", touch, item(touch, "often passive", holder=1), [("used_in", [{"Voice": "Pass"}], "often")], "")
    mended = note_pass.mend("es", mended, item(touch, "c becomes qu before e: toqué", holder=1),
                            [("respelling", {"change": "c", "to": "qu", "before": ["e"], "examples": ["toqué"]}, None)], "")
    assert mended["lexemes"][0]["senses"][0]["grammar"] == {"used_in": [{"Voice": "Pass"}], "often": ["used_in"]}
    assert mended["lexemes"][0]["grammar"] == {"note": "common", "respelling": [{"change": "c", "to": "qu", "before": ["e"], "examples": ["toqué"]}]}


def test_what_cannot_be_so_changes_nothing():
    noun = entry("de", "Event", "NOUN", "also masculine; rarely plural", gender="Neut", number="Sing")
    cases = [
        (noun, "also masculine", [("gender_also", ["Neut"], None)], ""),  # the gender it has
        (noun, "rarely plural", [("number", "Plur", "sometimes")], ""),  # the grammar says singular
        (noun, "also masculine", [("gender_also", ["Masc"], None)], "in Switzerland"),  # not the clause's words
        (noun, "also feminine", [("gender_also", ["Fem"], None)], ""),  # no such clause in the note
        (noun, "also masculine", [("copula", "estar", None)], ""),  # not a key of a German noun
        (noun, "also masculine", [("gender_also", ["Masc"], None), ("comparable", False, None)], ""),  # one refused field refuses all
        (noun, "also masculine", [("respelling", {"change": "x", "to": "y"}, None)], ""),  # letters that are not in the word
    ]
    for e, clause, fields, rest in cases:
        before = copy.deepcopy(e)
        assert note_pass.mend("de", e, item(e, clause), fields, rest) is None and e == before
    loaned = entry("en", "weekend", "NOUN", "an English word")
    assert note_pass.mend("en", loaned, item(loaned, "an English word"), [("loan", "en", None)], "") is None
    reflexive = entry("es", "irse", "VERB", "also used reflexively", valency="Refl")
    assert note_pass.mend("es", reflexive, item(reflexive, "also used reflexively"), [("reflexive", True, "sometimes")], "") is None


def test_a_clause_the_grammar_says_already_goes_and_adds_nothing():
    tire = entry("it", "affaticare", "VERB", "pronominal form affaticarsi, meaning to get tired", valency="Refl")
    mended = note_pass.mend("it", tire, item(tire, "pronominal form affaticarsi, meaning to get tired"), [("reflexive", True, None)], "meaning to get tired")
    assert mended["lexemes"][0]["grammar"] == {"valency": "Refl", "note": "meaning to get tired"}


def test_a_respelling_keeps_the_examples_that_show_it():
    roll = entry("es", "rodar", "VERB", "o to ue when stressed: ruedo, rodamos")
    change = {"change": "o", "to": "ue", "when": "stressed", "examples": ["ruedo", "rodamos"]}
    mended = note_pass.mend("es", roll, item(roll, "o to ue when stressed: ruedo, rodamos"), [("respelling", change, None)], "")
    assert mended["lexemes"][0]["grammar"] == {"respelling": [{"change": "o", "to": "ue", "when": "stressed", "examples": ["ruedo"]}]}
    bore = entry("fr", "ennuyer", "VERB", "y becomes i before a silent e: j'ennuie")
    change = {"change": "y", "to": "i", "before": ["e"], "when": "silent", "examples": ["j'ennuie"]}
    mended = note_pass.mend("fr", bore, item(bore, "y becomes i before a silent e: j'ennuie"), [("respelling", change, None)], "")
    assert mended["lexemes"][0]["grammar"]["respelling"] == [change]
    none = {"change": "o", "to": "ue", "examples": ["rodamos"]}
    assert note_pass.mend("es", roll, item(roll, "o to ue when stressed: ruedo, rodamos"), [("respelling", none, None)], "") is None


def test_only_a_clause_a_key_could_say_is_asked_about():
    for clause in ["usually plural, even for one bar", "gu > g before a and o", "town name, used without an article", "often at the start of a clause",
                   "an unadapted French word", "usually with estar"]:
        assert note_pass.TRIGGERS.search(clause)
    for clause in ["mostly of plants or hair", "used of clothing", "also called Lumasaba or Gisu", "mainly in science fiction"]:
        assert not note_pass.TRIGGERS.search(clause)


def test_two_answers_agree_when_their_fields_do():
    a = ([("number", "Plur", "mainly")], "even for one bar")
    assert note_pass.same(a, ([("number", "Plur", "mainly")], "for one bar"))
    assert not note_pass.same(a, ([("number", "Plur", "often")], "even for one bar")) and not note_pass.same(a, None)


def test_where_two_answers_differ_only_what_both_give_is_kept():
    first = ([("placement", "Post", "often"), ("position", "Attr", "often")], "")
    assert note_pass.shared(first, ([("placement", "Post", "often")], "")) == [("placement", "Post", "often")]
    assert note_pass.shared(first, ([("placement", "Post", None)], "")) == [] and note_pass.shared(first, None) == []
    formal = entry("es", "de etiqueta", "ADJ", "follows the noun or a verb such as ser, ir or vestir")
    clause = item(formal, "follows the noun or a verb such as ser, ir or vestir")
    mended = note_pass.mend("es", formal, clause, [("placement", "Post", None)], clause["clause"])
    assert mended["lexemes"][0]["grammar"] == {"note": "follows the noun or a verb such as ser, ir or vestir", "placement": "Post"}
    assert note_pass.there(mended, clause) and not note_pass.there(mended, item(formal, "another clause"))


def test_a_noun_that_follows_another_and_a_pronouns_verb_have_their_keys():
    spy = entry("es", "espía", "NOUN", "also used after a noun: un avión espía", gender="Com")
    mended = note_pass.mend("es", spy, item(spy, "also used after a noun: un avión espía"), [("placement", "Post", "sometimes")], "")
    assert mended["lexemes"][0]["grammar"] == {"gender": "Com", "placement": "Post", "sometimes": ["placement"]}
    each = entry("en", "everyone", "PRON", "takes a singular verb")
    assert note_pass.mend("en", each, item(each, "takes a singular verb"), [("agreement", "Sing", None)], "")["lexemes"][0]["grammar"] == {"agreement": "Sing"}
    assert note_pass.mend("en", each, item(each, "takes a singular verb"), [("placement", "Post", None)], "") is None  # English has no such side
