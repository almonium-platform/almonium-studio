"""A clause of a grammar note that says what a field can say is read into the field (note_fields.py)."""
import copy
import json
import sys
from pathlib import Path

import jsonschema

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import note_fields  # noqa: E402
import note_forms  # noqa: E402

GRAMMAR = json.loads((Path(__file__).resolve().parents[1] / "entry.schema.v4.json").read_text())


def lexeme(lemma, pos, note=None, senses=None, **grammar):
    own = {**grammar, **({"note": note} if note else {})}
    return {"lemma": lemma, "pos": pos, **({"grammar": own} if own else {}),
            "senses": senses or [{"definition": "a thing", "example": "A thing."}]}


def sense(note=None, frames=None, **grammar):
    own = {**grammar, **({"note": note} if note else {})}
    return {"definition": "a thing", "example": "A thing.", **({"grammar": own} if own else {}), **({"frames": frames} if frames else {})}


def settle(lang, word):
    note_fields.split(word)
    return note_forms.settle(lang, word) + note_fields.settle(lang, word)


def valid(word):
    """What the schema says against the grammar and the spellings of a word and of its senses."""
    defs = GRAMMAR["$defs"]
    parts = [(defs["lexeme"]["properties"]["grammar"], word.get("grammar")), (defs["lexeme"]["properties"]["spellings"], word.get("spellings"))]
    parts += [(defs["sense"]["properties"]["grammar"], s.get("grammar")) for s in word["senses"]]
    parts += [(defs["sense"]["properties"]["spellings"], s.get("spellings")) for s in word["senses"]]
    return [error.message for schema, value in parts if value is not None
            for error in jsonschema.Draft202012Validator({**schema, "$defs": defs}).iter_errors(value)]


def test_how_a_noun_stands_with_an_article_is_a_key_with_how_far_it_holds():
    sudan = lexeme("Sudan", "PROPN", "used with the definite article: der Sudan, im Sudan", gender="Masc")
    assert settle("de", sudan) == 1
    assert sudan["grammar"] == {"gender": "Masc", "article": "Def"}
    eye = lexeme("evil eye", "NOUN", "usually with the")
    assert settle("en", eye) == 1 and eye["grammar"] == {"article": "Def", "mainly": ["article"]}
    malta = lexeme("Malta", "PROPN", "used without an article")
    assert settle("de", malta) == 1 and malta["grammar"] == {"article": "No"}
    must = lexeme("must", "NOUN", "often with a")
    assert settle("en", must) == 1 and must["grammar"] == {"article": "Ind", "often": ["article"]}
    assert not valid(sudan) and not valid(eye) and not valid(must)


def test_a_clause_that_says_more_than_the_key_stays():
    for lang, word in [("de", lexeme("Babylonien", "PROPN", "usually without an article, except with an adjective (das alte Babylon)")),
                       ("fr", lexeme("sommeil", "NOUN", "used without an article, mostly in avoir sommeil")),
                       ("en", lexeme("evil eye", "NOUN", "rarely with the")),
                       ("en", lexeme("run", "VERB", "usually with the")),  # an article is a noun's
                       ("es", lexeme("contento", "ADJ", "usually with estar or andar"))]:
        before = copy.deepcopy(word)
        assert settle(lang, word) == 0 and word == before


def test_two_things_said_in_one_clause_go_to_their_two_keys():
    lottery = lexeme("poverty line", "NOUN", "usually singular, with the")
    assert settle("en", lottery) == 2
    assert lottery["grammar"] == {"number": "Sing", "mainly": ["article", "number"], "article": "Def"}


def test_often_is_a_level_of_its_own_and_does_not_overwrite_mainly():
    wave = lexeme("onda electromagnética", "NOUN", "often used in the plural: ondas electromagnéticas", gender="Fem")
    assert settle("es", wave) == 1
    assert wave["grammar"] == {"gender": "Fem", "number": "Plur", "often": ["number"]}
    stated = lexeme("guante", "NOUN", "often in the plural", number="Plur", mainly=["number"])
    before = copy.deepcopy(stated)
    assert settle("es", stated) == 0 and stated == before
    assert not valid(wave)


def test_the_form_or_kind_of_sentence_a_word_is_met_in():
    encumber = lexeme("encumber", "VERB", "usually passive")
    assert settle("en", encumber) == 1
    assert encumber["grammar"] == {"used_in": [{"Voice": "Pass"}], "mainly": ["used_in"]}
    science = lexeme("exact science", "NOUN", senses=[sense("often in questions and negative sentences")])
    assert settle("en", science) == 1
    assert science["senses"][0]["grammar"] == {"used_in": [{"Mood": "Int"}, {"Polarity": "Neg"}], "often": ["used_in"]}
    gelingen = lexeme("gelingen", "VERB", "only in the third person")
    assert settle("de", gelingen) == 1 and gelingen["grammar"] == {"used_in": [{"Person": "3"}]}
    kept = lexeme("abtun", "VERB", "usually in the phrase etwas als Unsinn abtun")
    assert settle("de", kept) == 0
    assert not valid(encumber) and not valid(science) and not valid(gelingen)


def test_the_verb_a_noun_takes_and_the_side_a_modifier_stands_on():
    news = lexeme("obstetrics", "NOUN", "plural in form but takes a singular verb")
    assert settle("en", news) == 1 and news["grammar"] == {"agreement": "Sing"}
    team = lexeme("waitstaff", "NOUN", "used with a singular or plural verb")
    assert settle("en", team) == 1 and team["grammar"] == {"agreement": "Both"}
    late = lexeme("à retardement", "ADJ", "placed after the noun")
    assert settle("fr", late) == 1 and late["grammar"] == {"placement": "Post"}
    vast = lexeme("vasto", "ADJ", "often placed before the noun: una vasta llanura")
    assert settle("es", vast) == 1 and vast["grammar"] == {"placement": "Pre", "often": ["placement"]}
    barroom = lexeme("barroom", "NOUN", "often used before another noun")
    assert settle("en", barroom) == 1 and barroom["grammar"] == {"position": "Attr", "often": ["position"]}
    assert not valid(news) and not valid(late) and not valid(vast) and not valid(barroom)


def test_a_second_spelling_with_a_capital_is_a_spelling():
    dollar = lexeme("eurodollar", "NOUN", "also written with a capital E")
    assert settle("en", dollar) == 1
    assert dollar["spellings"] == [{"text": "eurodollar"}, {"text": "Eurodollar"}] and "grammar" not in dollar
    brand = lexeme("Rizla", "NOUN", "a trademark of long standing; sometimes written with a small r")
    assert settle("en", brand) == 1
    assert brand["spellings"] == [{"text": "Rizla"}, {"text": "rizla"}] and brand["grammar"] == {"note": "a trademark of long standing"}
    eden = lexeme("eden", "NOUN", senses=[sense(), sense("written with a capital letter: Eden")])
    assert settle("en", eden) == 1
    assert [s.get("spellings") for s in eden["senses"]] == [["eden"], ["Eden"]]
    assert eden["spellings"] == [{"text": "eden"}, {"text": "Eden"}]
    shown = lexeme("Hallenser", "ADJ", "always capitalized")
    assert settle("de", shown) == 1 and "grammar" not in shown and "spellings" not in shown
    assert not valid(dollar) and not valid(eden)


def test_how_far_a_word_is_written_one_way_is_said_on_the_spelling():
    sphynx = lexeme("sphynx", "NOUN", "usually written with a capital letter")
    assert settle("en", sphynx) == 1 and "grammar" not in sphynx
    assert sphynx["spellings"] == [{"text": "sphynx"}, {"text": "Sphynx", "frequency": "mainly"}]
    wine = lexeme("pinotage", "NOUN", "often written with a capital P")
    assert settle("en", wine) == 1 and wine["spellings"] == [{"text": "pinotage"}, {"text": "Pinotage", "frequency": "often"}]
    # beside a headword that is written so already, the headword is the usual one and the other spelling is added
    brand = lexeme("Vaseline", "NOUN", "a trademark, usually written with a capital letter")
    assert settle("en", brand) == 2 and brand["grammar"] == {"trademark": "Yes"}  # what stays of the clause is a field's too
    assert brand["spellings"] == [{"text": "Vaseline", "frequency": "mainly"}, {"text": "vaseline"}]
    # a spelling the entry lists already takes the mark
    listed = {**lexeme("Victrola", "NOUN", "usually written with a capital letter"), "spellings": [{"text": "Victrola"}, {"text": "victrola"}]}
    assert settle("en", listed) == 1 and listed["spellings"] == [{"text": "Victrola", "frequency": "mainly"}, {"text": "victrola"}]
    assert not valid(sphynx) and not valid(wine) and not valid(brand) and not valid(listed)


def test_a_spelling_one_sense_is_mostly_written_in_is_carried_by_that_sense_alone():
    digest = lexeme("digesto", "NOUN", senses=[sense("usually written with a capital letter: il Digesto"), sense()])
    assert settle("it", digest) == 1
    assert digest["spellings"] == [{"text": "digesto"}, {"text": "Digesto", "frequency": "mainly"}]
    assert [s.get("spellings") for s in digest["senses"]] == [["digesto", "Digesto"], ["digesto"]]
    war = lexeme("Kulturkampf", "NOUN", senses=[sense("usually capitalized"), sense()])
    assert settle("en", war) == 1
    assert war["spellings"] == [{"text": "Kulturkampf", "frequency": "mainly"}, {"text": "kulturkampf"}]
    assert [s.get("spellings") for s in war["senses"]] == [["Kulturkampf", "kulturkampf"], ["Kulturkampf"]]
    assert not valid(digest) and not valid(war)


def test_a_mark_that_would_hold_in_another_sense_too_or_against_another_mark_stays_a_note():
    # the first sense's "usually" marks Alpine; the second sense's "often" would say otherwise of the same spelling
    two = lexeme("alpine", "ADJ", senses=[sense("usually written with a capital A"), sense("often written with a capital A"), sense()])
    assert settle("en", two) == 1
    assert two["spellings"] == [{"text": "alpine"}, {"text": "Alpine", "frequency": "mainly"}]
    assert two["senses"][1]["grammar"] == {"note": "often written with a capital A"}
    # a word whose other sense is written both ways already: the mark on the headword would hold there too
    both = {**lexeme("Gothic", "ADJ", senses=[sense("usually capitalized"), sense()]), "spellings": [{"text": "Gothic"}, {"text": "Gothick"}]}
    before = copy.deepcopy(both)
    assert settle("en", both) == 0 and both == before


def test_what_declension_says_is_not_said_again():
    boss = lexeme("Vorgesetzte", "NOUN", "declined like an adjective: der Vorgesetzte, ein Vorgesetzter", declension="adjectival")
    assert settle("de", boss) == 1 and boss["grammar"] == {"declension": "adjectival"}
    number = lexeme("fünfzehnte", "ADJ", "declined like an adjective")
    assert settle("de", number) == 0


def test_a_plural_named_and_a_capital_of_several_words_stay_a_note():
    for lang, word in [("it", lexeme("estero", "NOUN", senses=[sense(), sense("written with a capital: gli Esteri")])),
                       ("en", lexeme("boat race", "NOUN", "often written with a capital letter")),
                       ("en", lexeme("hall", "NOUN", "always written with a capital letter"))]:
        before = copy.deepcopy(word)
        assert settle(lang, word) == 0 and word == before


def test_what_valency_a_frame_or_a_key_says_is_not_said_again():
    rise = lexeme("elevar", "VERB", senses=[sense(), sense("used as elevarse", valency="Refl")])
    assert settle("es", rise) == 1 and rise["senses"][1]["grammar"] == {"valency": "Refl"}
    other = lexeme("elevar", "VERB", senses=[sense("used as alzarse", valency="Refl")])
    assert settle("es", other) == 0
    loose = lexeme("cohesionar", "VERB", "also used reflexively as cohesionarse", valency="Tr")
    assert settle("es", loose) == 0
    within = lexeme("inmitten", "ADP", "with the genitive", senses=[sense(frames=["inmitten + Gen"])])
    assert settle("de", within) == 1 and "grammar" not in within
    attend = lexeme("beiwohnen", "VERB", "takes a dative object", senses=[sense(frames=["etw. beiwohnen"])])
    assert settle("de", attend) == 0  # "etw." shows no case: the note is the only place that says it


def test_sometimes_is_the_third_level():
    thirst = lexeme("thirst", "NOUN", "also used with a: a terrible thirst", countability="Mass")
    assert settle("en", thirst) == 1
    assert thirst["grammar"] == {"countability": "Mass", "article": "Ind", "sometimes": ["article"]}
    fauna = lexeme("fauna", "NOUN", "sometimes used with a plural verb")
    assert settle("en", fauna) == 1 and fauna["grammar"] == {"agreement": "Plur", "sometimes": ["agreement"]}
    eye = lexeme("evil eye", "NOUN", "sometimes with the", article="Def", mainly=["article"])  # the grammar says mainly
    assert settle("en", eye) == 0
    assert not valid(thirst) and not valid(fauna)


def test_a_second_gender_stands_beside_the_first():
    cigar = lexeme("Zigarillo", "NOUN", "also neuter: das Zigarillo", gender="Masc")
    assert settle("de", cigar) == 1 and cigar["grammar"] == {"gender": "Masc", "gender_also": ["Neut"]}
    van = lexeme("minivan", "NOUN", "sometimes used as masculine", gender="Fem")
    assert settle("es", van) == 1 and van["grammar"] == {"gender": "Fem", "gender_also": ["Masc"]}
    assert not valid(cigar) and not valid(van)
    for lang, word in [("de", lexeme("Sechstel", "NOUN", "in Switzerland also masculine", gender="Neut")),
                       ("fr", lexeme("cadre", "NOUN", "also feminine for a woman: une cadre", gender="Masc")),
                       ("de", lexeme("Habit", "NOUN", "also masculine", gender="Masc")),  # that is its gender
                       ("de", lexeme("Kurkuma", "NOUN", "also neuter"))]:  # which gender is the first is not said
        before = copy.deepcopy(word)
        assert settle(lang, word) == 0 and word == before


def test_where_a_word_comes_from_and_how_it_is_printed_are_keys():
    cosplay = lexeme("cosplay", "NOUN", "English loanword, often written in italics", gender="Masc")
    assert settle("es", cosplay) == 2
    assert cosplay["grammar"] == {"gender": "Masc", "loan": "en", "italics": True, "often": ["italics"]}
    slide = lexeme("slide", "NOUN", "loanword from English")
    assert settle("pt", slide) == 1 and slide["grammar"] == {"loan": "en"}
    brand = lexeme("Tamagotchi", "NOUN", "a trademark")
    assert settle("en", brand) == 1 and brand["grammar"] == {"trademark": "Yes"}
    roof = lexeme("uralita", "NOUN", "originally a trademark")
    assert settle("es", roof) == 1 and roof["grammar"] == {"trademark": "Orig"}
    post = lexeme("post", "NOUN", "anglicism, often in italics", gender="Masc")
    assert settle("es", post) == 2 and post["grammar"] == {"gender": "Masc", "loan": "en", "italics": True, "often": ["italics"]}
    secular = lexeme("laïcité", "NOUN", "a French word, usually italicized")
    assert settle("en", secular) == 2 and secular["grammar"] == {"loan": "fr", "italics": True, "mainly": ["italics"]}
    seen = lexeme("apud", "ADP", None)
    seen["senses"][0]["grammar"] = {"note": "often printed in italics"}  # how a word is printed is the word's, not one sense's
    assert settle("en", seen) == 0
    assert not valid(cosplay) and not valid(slide) and not valid(brand) and not valid(roof) and not valid(post) and not valid(secular)
    for lang, word in [("en", lexeme("weekend", "NOUN", "English loanword")),  # not in English
                       ("en", lexeme("astaghfirullah", "INTJ", "from Arabic, 'I ask God's forgiveness'")),
                       ("en", lexeme("ugg", "NOUN", "written UGG as a brand name"))]:
        before = copy.deepcopy(word)
        assert settle(lang, word) == 0 and word == before


def test_a_change_of_spelling_in_the_forms_is_said_in_parts():
    touch = lexeme("tocar", "VERB", "c becomes qu before e (toquei, toque)", conjugation="1")
    assert settle("pt", touch) == 1
    assert touch["grammar"] == {"conjugation": "1", "respelling": [{"change": "c", "to": "qu", "before": ["e"], "examples": ["toquei", "toque"]}]}
    start = lexeme("commencer", "VERB", "c becomes ç before a and o: nous commençons")
    assert settle("fr", start) == 1
    assert start["grammar"]["respelling"] == [{"change": "c", "to": "ç", "before": ["a", "o"], "examples": ["nous commençons"]}]
    yield_ = lexeme("céder", "VERB", "é becomes è before a silent ending: je cède")
    assert settle("fr", yield_) == 1 and yield_["grammar"]["respelling"] == [{"change": "é", "to": "è", "when": "silent", "examples": ["je cède"]}]
    pay = lexeme("étayer", "VERB", "y may become i before a silent e: il étaie or il étaye")
    assert settle("fr", pay) == 1
    assert pay["grammar"]["respelling"] == [{"change": "y", "to": "i", "when": "silent", "optional": True, "examples": ["il étaie", "il étaye"]}]
    excel = lexeme("excel", "VERB", "doubles the l: excelled, excelling")
    assert settle("en", excel) == 1 and excel["grammar"]["respelling"] == [{"change": "l", "to": "ll", "examples": ["excelled", "excelling"]}]
    big = lexeme("big", "ADJ", "final g doubles: bigger, biggest")
    assert settle("en", big) == 1 and big["grammar"]["respelling"] == [{"change": "g", "to": "gg", "examples": ["bigger", "biggest"]}]
    think = lexeme("pensar", "VERB", "e becomes ie when stressed: pienso")
    assert settle("es", think) == 1 and think["grammar"]["respelling"] == [{"change": "e", "to": "ie", "when": "stressed", "examples": ["pienso"]}]
    for word in (touch, start, yield_, pay, excel, big, think):
        assert not valid(word)
    for lang, word in [("fr", lexeme("de", "ADP", "de becomes d' before a vowel sound")),  # no form of a word that inflects
                       ("es", lexeme("tocar", "VERB", "z becomes c before e")),  # no z in it
                       ("es", lexeme("el que sea", "PRON", "sea becomes sean in the plural")),
                       ("es", lexeme("tocar", "VERB", "c becomes qu before e: llegué"))]:  # another word's form
        before = copy.deepcopy(word)
        assert settle(lang, word) == 0 and word == before


def test_where_a_word_stands_in_its_sentence_is_a_key():
    frankly = lexeme("frankly", "ADV", "usually at the start of a sentence")
    assert settle("en", frankly) == 1 and frankly["grammar"] == {"sentence_place": ["Start"], "mainly": ["sentence_place"]}
    way = lexeme("by the way", "ADV", "usually at the start or end of a sentence, set off by a comma")
    assert settle("en", way) == 2
    assert way["grammar"] == {"sentence_place": ["Start", "End"], "mainly": ["sentence_place"], "parenthetical": True}
    leave = lexeme("mit Verlaub", "ADV", "usually set off by commas inside the sentence")
    assert settle("de", leave) == 1 and leave["grammar"] == {"parenthetical": True, "mainly": ["parenthetical"]}
    anyway = lexeme("anywho", "ADV", "usually at the start of a sentence, followed by a comma")
    assert settle("en", anyway) == 2
    assert anyway["grammar"] == {"sentence_place": ["Start"], "mainly": ["sentence_place"], "parenthetical": True}
    aside = lexeme("so to speak", "ADV", "used parenthetically")
    assert settle("en", aside) == 1 and aside["grammar"] == {"parenthetical": True}
    but = lexeme("pero", "CCONJ", "usually preceded by a comma")  # a comma before a conjunction sets nothing off
    assert settle("es", but) == 0
    each = lexeme("respectivamente", "ADV", "usually at the end of the clause, after a comma")
    before = copy.deepcopy(each)
    assert settle("es", each) == 0 and each == before
    assert not valid(frankly) and not valid(way) and not valid(leave)


def test_which_verb_be_and_a_reflexive_use_are_keys():
    happy = lexeme("contento", "ADJ", "usually with estar", comparable=True)
    assert settle("es", happy) == 1 and happy["grammar"] == {"comparable": True, "copula": "estar", "mainly": ["copula"]}
    soap = lexeme("lambuzar", "VERB", "often used reflexively (lambuzar-se)", valency="Tr")
    assert settle("pt", soap) == 1 and soap["grammar"] == {"valency": "Tr", "reflexive": True, "often": ["reflexive"]}
    cut = lexeme("truncar", "VERB", "also used reflexively (truncarse)")
    assert settle("es", cut) == 1 and cut["grammar"] == {"reflexive": True, "sometimes": ["reflexive"]}
    assert not valid(happy) and not valid(soap) and not valid(cut)
    for lang, word in [("es", lexeme("enjabonar", "VERB", "often reflexive: enjabonarse las manos", valency="Tr")),  # more than the verb
                       ("pt", lexeme("entornar", "VERB", "also reflexive when the contents spill")),
                       ("it", lexeme("contento", "ADJ", "usually with estar"))]:  # not a language with two verbs be
        before = copy.deepcopy(word)
        assert settle(lang, word) == 0 and word == before
