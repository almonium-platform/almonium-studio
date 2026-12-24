"""The model pass over the notes: what an answer may say, and what is written into an entry."""
import copy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import note_pass  # noqa: E402


def entry(lang, lemma, pos, note, senses=None, **grammar):
    return {"language": lang, "headword": lemma, "lexemes": [{
        "lemma": lemma, "pos": pos, "kind": "word", "grammar": {**grammar, "note": note},
        "pronunciations": [{"variety": {"en": "en-US", "es": "es-ES", "de": "de-DE", "fr": "fr-FR", "it": "it-IT", "pt": "pt-BR"}[lang], "ipa": "/ˈa/"}],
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
                  ("gender_also", "Masc,Masc", "plain"), ("valency", "Refl", "plain")]:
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


# the keys of prompt v4.21


def fields_of(lang, lemma, pos, clause, given, rest="", **grammar):
    e = entry(lang, lemma, pos, clause, **grammar)
    got = note_pass.read({"clause": clause, "lemma": lemma, "lang": lang}, said(given, rest))
    assert got is not None, given
    return note_pass.mend(lang, e, item(e, clause), *got)


def test_what_the_reflexive_pronoun_means_and_what_the_word_is_not_used_in():
    verb = fields_of("it", "incontrare", "VERB", "the pronoun usually means each other", [("reflexive_meaning", "Each", "mainly")])
    assert verb["lexemes"][0]["grammar"] == {"reflexive_meaning": "Each", "mainly": ["reflexive_meaning"]}
    verb = fields_of("en", "consist", "VERB", "not used in the passive or the progressive", [("not_used_in", "Voice=Pass", "plain"), ("not_used_in", "Aspect=Prog", "plain")])
    assert verb["lexemes"][0]["grammar"] == {"not_used_in": [{"Voice": "Pass"}, {"Aspect": "Prog"}]}
    # one key has one level: two levels in one clause stay a note
    assert fields_of("en", "consist", "VERB", "not used in the passive and not usually in the progressive",
                     [("not_used_in", "Voice=Pass", "plain"), ("not_used_in", "Aspect=Prog", "mainly")]) is None
    assert fields_of("en", "know", "VERB", "not used in the passive", [("not_used_in", "Voice=Pass", "plain")], used_in=[{"Voice": "Pass"}]) is None


def test_what_stands_beside_the_word_and_what_it_is_said_of():
    adverb = fields_of("en", "rabidly", "ADV", "usually before an adjective", [("beside", "Before ADJ", "mainly")])
    assert adverb["lexemes"][0]["grammar"] == {"beside": [{"side": "Before", "kinds": ["ADJ"], "level": "mainly"}]}
    phrase = fields_of("es", "a lo largo", "ADV", "always followed by de", [("beside", "Before =de", "plain")])
    assert phrase["lexemes"][0]["grammar"] == {"beside": [{"side": "Before", "words": ["de"]}]}
    verb = fields_of("es", "prestar", "VERB", "the subject is usually a thing", [("said_of", "Subject Thing", "mainly")])
    assert verb["lexemes"][0]["grammar"] == {"said_of": [{"role": "Subject", "kinds": ["Thing"], "level": "mainly"}]}
    fruit = fields_of("pt", "pintão", "ADJ", "said of the fruit", [("said_of", "Of =the fruit", "plain")])
    assert fruit["lexemes"][0]["grammar"] == {"said_of": [{"words": ["fruit"]}]}
    assert note_pass.read({"clause": "x", "lang": "en"}, said([("beside", "Under ADJ", "plain")])) is None
    assert note_pass.read({"clause": "x", "lang": "en"}, said([("said_of", "Subject Robot", "plain")])) is None


def test_flags_kinds_and_cases():
    noun = fields_of("it", "pezzo grosso", "NOUN", "masculine also when it refers to a woman", [("gender_fixed", "true", "plain")], gender="Masc")
    assert noun["lexemes"][0]["grammar"] == {"gender": "Masc", "gender_fixed": True}
    assert fields_of("en", "genius", "NOUN", "masculine also of a woman", [("gender_fixed", "true", "plain")]) is None  # no gender to keep
    saying = fields_of("en", "to err is human", "INTJ", "a proverb, used as a whole sentence", [("proverb", "true", "plain"), ("stands_alone", "true", "plain")])
    assert saying["lexemes"][0]["grammar"] == {"proverb": True, "stands_alone": True}
    cold = fields_of("de", "eiskalt", "ADJ", "mostly used as an adverb", [("also_as", "ADV", "mainly")])
    assert cold["lexemes"][0]["grammar"] == {"also_as": ["ADV"], "mainly": ["also_as"]}
    join = fields_of("de", "beitreten", "VERB", "takes a dative object", [("object_case", "Dat", "plain")])
    assert join["lexemes"][0]["grammar"] == {"object_case": "Dat"}
    assert fields_of("fr", "nuire", "VERB", "takes a dative object", [("object_case", "Dat", "plain")]) is None  # a German key
    assert note_pass.read({"clause": "x", "lang": "en"}, said([("collective", "true", "mainly")])) is None  # not a key with a level


def test_a_form_a_spelling_and_a_short_form_the_clause_names():
    scale = fields_of("de", "Skala", "NOUN", "plural usually Skalen, sometimes Skalas", [("plural", "Skalen", "mainly"), ("plural", "Skalas", "sometimes")], gender="Fem")
    assert scale["lexemes"][0]["forms"] == [{"form": "Skalen", "features": {"Case": "Nom", "Number": "Plur"}, "frequency": "mainly"},
                                            {"form": "Skalas", "features": {"Case": "Nom", "Number": "Plur"}, "frequency": "sometimes"}]
    assert "grammar" not in scale["lexemes"][0] or "note" not in scale["lexemes"][0]["grammar"]
    woman = fields_of("es", "noruego", "NOUN", "for a woman: noruega", [("feminine", "noruega", "plain")], gender="Masc")
    assert woman["lexemes"][0]["forms"] == [{"form": "noruega", "features": {"Gender": "Fem", "Number": "Sing"}}]
    assert note_pass.read({"clause": "plural Skalen", "lemma": "Skala", "lang": "de"}, said([("plural", "Skalien", "plain")])) is None  # not in the clause
    snack = fields_of("en", "pincho", "NOUN", "also written pintxo", [("spelling", "pintxo", "sometimes")])
    assert snack["lexemes"][0]["spellings"] == [{"text": "pincho"}, {"text": "pintxo"}]
    people = fields_of("en", "pygmy", "NOUN", "often written Pygmy", [("spelling", "Pygmy", "often")])
    assert people["lexemes"][0]["spellings"] == [{"text": "pygmy"}, {"text": "Pygmy", "frequency": "often"}]
    news = fields_of("fr", "journal télévisé", "NOUN", "shortened to JT", [("short_form", "JT", "plain")])
    assert news["lexemes"][0]["relations"] == [{"type": "short_form", "lemma": "JT", "pos": "NOUN"}]
    assert fields_of("fr", "JT", "NOUN", "shortened to journal", [("short_form", "journal", "plain")]) is None  # the short one is the shorter


def test_a_region_and_a_label_go_to_the_senses():
    word = fields_of("pt", "lapada", "NOUN", "used only in Brazil", [("region", "pt-BR", "plain")])
    assert word["lexemes"][0]["senses"][0]["regions"] == ["pt-BR"] and "grammar" not in word["lexemes"][0]
    word = fields_of("en", "boet", "NOUN", "mainly South African", [("region", "en-ZA", "mainly")])
    assert word["lexemes"][0]["senses"][0]["regions"] == [{"variety": "en-ZA", "extent": "mainly"}]
    assert note_pass.read({"clause": "x", "lang": "pt"}, said([("region", "en-GB", "plain")])) is None  # another language's variety
    insult = fields_of("fr", "emmanché", "NOUN", "mostly used as an insult", [("label", "attitude=offensive", "mainly")])
    assert insult["lexemes"][0]["senses"][0]["labels"] == {"attitude": ["offensive"]}
    assert note_pass.read({"clause": "x", "lang": "fr"}, said([("label", "attitude=humorous", "often")])) is None
