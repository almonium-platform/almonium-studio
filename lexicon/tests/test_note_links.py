"""A clause of a grammar note that names the phrase a word lives in, or the verb it is conjugated like, is read into
a relation, and a phrase with no entry is listed for the writers (note_links.py)."""
import copy
import json
import sys
from pathlib import Path

import jsonschema

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import note_links  # noqa: E402

SCHEMA = json.loads((Path(__file__).resolve().parents[1] / "entry.schema.v4.json").read_text())


def lexeme(lemma, pos, note=None, senses=None):
    return {"lemma": lemma, "pos": pos, **({"grammar": {"note": note}} if note else {}),
            "senses": senses or [{"definition": "a thing", "example": "A thing."}]}


def sense(note=None):
    return {"definition": "a thing", "example": "A thing.", **({"grammar": {"note": note}} if note else {})}


def entry(headword, *lexemes):
    return {"headword": headword, "lexemes": list(lexemes)}


def known(*phrases):
    return note_links.known((headword, entry(headword, lexeme(headword, pos))) for headword, pos in phrases)


def valid(word):
    relations = {**SCHEMA["$defs"]["lexeme"]["properties"]["relations"], "$defs": SCHEMA["$defs"]}
    return [error.message for error in jsonschema.Draft202012Validator(relations).iter_errors(word.get("relations") or [])]


def test_the_phrase_a_word_lives_in_is_a_relation_to_the_phrase():
    end = lexeme("Garaus", "NOUN", "used only in the phrase den Garaus machen")
    assert note_links.settle("de", end, known(("den Garaus machen", "VERB"))) == 1
    assert end["relations"] == [{"type": "only_in", "lemma": "den Garaus machen", "pos": "VERB"}] and "grammar" not in end
    here = lexeme("çà", "ADV", "mostly in the expression çà et là, meaning here and there")
    assert note_links.settle("fr", here, known(("çà et là", "ADV"))) == 1
    assert here["relations"] == [{"type": "mainly_in", "lemma": "çà et là", "pos": "ADV"}]
    assert not valid(end) and not valid(here)


def test_what_a_clause_calls_the_phrase_is_not_part_of_it():
    buyer = lexeme("emptor", "NOUN", "only in the Latin phrase caveat emptor")
    assert note_links.named(entry("emptor", buyer), "en") == {"caveat emptor"}
    bird = lexeme("mistle", "NOUN", "only in the bird name mistle thrush")
    assert note_links.settle("en", bird, known(("mistle thrush", "NOUN"))) == 1
    assert bird["relations"] == [{"type": "only_in", "lemma": "mistle thrush", "pos": "NOUN"}]
    god = lexeme("God", "PROPN", "often in the name of God")
    assert note_links.named(entry("God", god), "en") == set()


def test_two_phrases_are_two_relations_and_a_sense_note_names_its_sense():
    show = lexeme("Vorschein", "NOUN", "used only in zum Vorschein kommen and zum Vorschein bringen")
    assert note_links.settle("de", show, known(("zum Vorschein kommen", "VERB"), ("zum Vorschein bringen", "VERB"))) == 1
    assert [r["lemma"] for r in show["relations"]] == ["zum Vorschein kommen", "zum Vorschein bringen"]
    for lang, word, said in [("en", lexeme("kith", "NOUN", "only in the phrase kith and kin"), {"kith and kin"}),
                             ("en", lexeme("tune", "NOUN", "mostly in in tune and out of tune"), {"in tune", "out of tune"}),
                             ("fr", lexeme("sus", "ADV", "only in en sus or en sus de"), {"en sus", "en sus de"}),
                             ("de", {**lexeme("Mut", "NOUN", "only in frohen Mutes, guten Mutes"), "forms": [{"form": "Mutes"}]},
                              {"frohen mutes", "guten mutes"}),
                             ("en", lexeme("shedload", "NOUN", "mostly in a shedload of or shedloads of"), set()),
                             ("fr", {**lexeme("sou", "NOUN", "mostly in negative phrases or in de deux sous"), "forms": [{"form": "sous"}]}, set()),
                             ("en", lexeme("mercat", "NOUN", "only in mercat cross and in place names"), set())]:
        assert note_links.named(entry(word["lemma"], word), lang) == said
    pale = lexeme("pale", "NOUN", senses=[sense(), sense("now only in the phrase beyond the pale")])
    assert note_links.settle("en", pale, known(("beyond the pale", "ADJ"))) == 1
    assert pale["relations"] == [{"type": "only_in", "lemma": "beyond the pale", "pos": "ADJ", "senses": [2]}]
    assert not valid(show) and not valid(pale)


def test_a_phrase_with_no_entry_or_with_two_parts_of_speech_keeps_the_note():
    for lang, word, entries in [
            ("de", lexeme("Garaus", "NOUN", "used only in the phrase den Garaus machen"), {}),
            ("de", lexeme("Vorschein", "NOUN", "used only in zum Vorschein kommen and zum Vorschein bringen"), known(("zum Vorschein kommen", "VERB"))),
            ("en", lexeme("pale", "NOUN", "only in the phrase beyond the pale"),
             note_links.known([("beyond the pale", entry("beyond the pale", lexeme("beyond the pale", "ADJ"), lexeme("beyond the pale", "ADV")))]))]:
        before = copy.deepcopy(word)
        assert note_links.settle(lang, word, entries) == 0 and word == before


def test_a_clause_that_names_no_phrase_of_the_word_is_not_read():
    entries = known(("im Endeffekt", "ADV"), ("go bonzo", "VERB"), ("petit jury", "NOUN"))
    for lang, word in [("en", lexeme("scissors", "NOUN", "mostly in the plural")),
                       ("en", lexeme("bonzo", "ADJ", "usually in go bonzo, often as an order")),
                       ("en", lexeme("petit", "ADJ", "only in fixed legal phrases such as petit jury")),
                       ("de", lexeme("umhin", "ADV", "only in nicht umhin können with a zu-infinitive")),
                       ("fr", lexeme("kyrielle", "NOUN", "mostly in une kyrielle de + plural noun")),
                       ("de", lexeme("Rochus", "NOUN", "only in einen Rochus auf jmdn. haben"))]:
        before = copy.deepcopy(word)
        assert note_links.settle(lang, word, entries) == 0 and word == before
        assert note_links.named(entry(word["lemma"], word), lang) == set()


def test_the_verb_a_verb_is_conjugated_like_is_a_relation():
    take = lexeme("entreprendre", "VERB", "irregular; conjugated like prendre")
    assert note_links.settle("fr", take) == 1
    assert take["relations"] == [{"type": "inflects_like", "lemma": "prendre", "pos": "VERB"}] and take["grammar"] == {"note": "irregular"}
    phrase = lexeme("fare la gavetta", "VERB", "conjugated like fare")
    noun = lexeme("prise", "NOUN", "conjugated like prendre")
    assert note_links.settle("it", phrase) == 0 and note_links.settle("fr", noun) == 0
    assert not valid(take)


def test_a_relation_the_word_has_is_not_added_twice():
    end = {**lexeme("Garaus", "NOUN", "only in den Garaus machen"), "relations": [{"type": "only_in", "lemma": "den Garaus machen", "pos": "VERB"}]}
    assert note_links.settle("de", end, known(("den Garaus machen", "VERB"))) == 1
    assert end["relations"] == [{"type": "only_in", "lemma": "den Garaus machen", "pos": "VERB"}]


def test_the_phrases_no_entry_has_are_listed_for_the_writers():
    entries = [entry("Garaus", lexeme("Garaus", "NOUN", "used only in the phrase den Garaus machen")),
               entry("Fug", lexeme("Fug", "NOUN", "only in the phrase mit Fug und Recht")),
               entry("mit Fug und Recht", lexeme("mit Fug und Recht", "ADV")),
               entry("Hehl", {**lexeme("Hehl", "NOUN"), "relations": [{"type": "only_in", "lemma": "keinen Hehl aus etwas machen", "pos": "VERB"}]}),
               entry("Kandare", lexeme("Kandare", "NOUN", "mostly in an die Kandare nehmen")),
               entry("Abrede", lexeme("Abrede", "NOUN", "only in the phrase in Abrede stellen"))]
    rows = note_links.wanted("de", entries, aliases={"in Abrede stellen": {"to": "Abrede"}})
    assert [row["headword"] for row in rows] == ["an die Kandare nehmen", "den Garaus machen", "keinen Hehl aus etwas machen"]
    assert rows[0] == {"headword": "an die Kandare nehmen", "zipf": 0.0, "set": "notephrases-de", "named": 1}
    assert note_links.named(entries[0], "de") == {"den garaus machen"}
