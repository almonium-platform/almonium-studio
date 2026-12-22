"""A clause of a grammar note that a field of the entry now says (told_twice.py)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import told_twice  # noqa: E402


def word(note, initial=None, readings=(), sense_note=None):
    grammar = {"note": note, **({"initial": initial} if initial else {})}
    sense = {"definition": "a thing", **({"grammar": {"note": sense_note}} if sense_note else {})}
    return {"lemma": "x", "pos": "NOUN", "grammar": grammar, "pronunciations": [dict(r) for r in readings], "senses": [sense]}


def note(lexeme):
    return (lexeme.get("grammar") or {}).get("note")


def test_a_clause_the_field_says_goes_and_the_rest_of_the_note_stays():
    for text, initial, left in [
        ("no elision or liaison before it: le onzième", "Cons", None),
        ("no elision or liaison before initial y (le yogourt)", "Cons", None),
        ("pas d'élision ni de liaison devant ce mot : le oui, les oui", "Cons", None),
        ("usually blocks elision and liaison (le uhlan, les uhlans)", "Cons", None),
        ("the feminine is Wendate; no elision before the word: le Wendat", "Cons", "the feminine is Wendate"),
        ("no elision before it: le Yukonnais; the feminine is Yukonnaise", "Cons", "the feminine is Yukonnaise"),
        ("usually takes la and una without elision", "Impure", None),
        ("h muet: l'héroïsme, unlike le héros", "Vowel", None),
        ("the h is silent; takes l' in the singular: l'hamburger", "Vowel", None),
        ("elision and liaison are optional (l'hyène or la hyène)", "Both", None),
    ]:
        lexeme = word(text, initial)
        assert told_twice.strip(lexeme) >= 1, text
        assert note(lexeme) == left, text
    onze = word("no elision before it: le onze", "Cons")
    told_twice.strip(onze)
    assert onze["grammar"] == {"initial": "Cons"}  # the field stays, the note is gone


def test_a_clause_that_says_more_or_says_something_else_stays():
    for text, initial in [
        # more than the field: where the word is used, and that there the h behaves the other way
        ("today mostly in à huis clos, where the h is aspirated (le huis clos); old texts write l'huis", "Vowel"),
        # the field says either; the note says which is usual
        ("usually blocks elision and liaison (la ouate)", "Both"),
        ("the h is silent: l’hot dog, un hot dog, gli hot dog", "Both"),
        # the field does not say it at all
        ("no elision or liaison before it: le onze", None),
        ("no elision or liaison before it: le onze", "Vowel"),
        # spelling, not what a field holds
        ("e becomes è before a silent syllable (je harcèle); je harcelle is also accepted", "Cons"),
        ("d' before a vowel or mute h; de + le gives du, de + les gives des", None),
    ]:
        lexeme = word(text, initial)
        assert told_twice.strip(lexeme) == 0, text
        assert note(lexeme) == text


def test_a_liaison_or_a_weak_form_goes_only_where_a_reading_holds_it():
    linking = [{"variety": "fr-FR", "ipa": "/ˈɡʁɑ̃/"}, {"variety": "fr-FR", "ipa": "/ˈɡʁɑ̃t/", "before": "Vowel"}]
    grand = word("usually before the noun; liaison in /t/ before a vowel (grand homme)", readings=linking)
    assert told_twice.strip(grand) == 1 and note(grand) == "usually before the noun"
    deux = word("the x is said /z/ before a vowel sound (deux amis)", readings=linking)
    assert told_twice.strip(deux) == 1 and note(deux) is None
    assert told_twice.strip(word("liaison in /t/ before a vowel (grand homme)", readings=linking[:1])) == 0

    weak = [{"variety": "en-GB", "ipa": "/ˈænd/"}, {"variety": "en-GB", "ipa": "/ənd/", "weak": True},
            {"variety": "en-GB", "ipa": "/ən/", "weak": True}]
    and_ = word("usually weak /ən/ or /ənd/ in speech; strong form only when stressed", readings=weak)
    assert told_twice.strip(and_) == 2 and note(and_) is None
    # a sound the readings do not hold, or more than a weak form
    the = word("pronounced /ðiː/ before a vowel sound or when stressed", readings=[{"variety": "en-GB", "ipa": "/ði/", "before": "Vowel", "weak": True}])
    assert told_twice.strip(the) == 0
    assert told_twice.strip(word("weak form /əv/ is usual when unstressed", readings=weak)) == 0
    assert told_twice.strip(word("/ply/ before an adjective or adverb, /plys/ at the end of a phrase or meaning 'more'", readings=linking)) == 0


def test_a_sense_note_is_read_with_the_lexeme_s_fields():
    lexeme = word("masculine", "Cons", sense_note="no elision or liaison before it: le un, les un")
    assert told_twice.strip(lexeme) == 1
    assert note(lexeme) == "masculine" and "grammar" not in lexeme["senses"][0]


def test_the_notes_that_still_speak_of_sound_are_counted():
    assert told_twice.speaks_of_sound(word("stressed o is /o/ in recorro and /ɔ/ in recorre")) == 1
    assert told_twice.speaks_of_sound(word("é becomes è before a silent ending: je décrète")) == 1
    assert told_twice.speaks_of_sound(word("the feminine is Wendate")) == 0
    assert told_twice.speaks_of_sound(word("usually in the plural", sense_note="the b is silent")) == 1
