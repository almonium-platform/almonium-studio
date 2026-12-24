"""When a way of saying a word is the one said, in code (said_when.py)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from as_ingested import published, ruled  # noqa: E402
import said_when  # noqa: E402

META = {"writer": "cc-claude-opus-5-5-v4", "model": "claude-opus-5-5", "effort": "high", "prompt_version": "v4.11"}


def word(lemma, pos, *readings):
    return {"lemma": lemma, "pos": pos, "kind": "word", "pronunciations": [dict(said) for said in readings],
            "senses": [{"definition": "a thing of some kind that people use", "example": "People use it every day.", "cefr": "A1"}]}


def said(variety, ipa, context=None, **more):
    return {"variety": variety, "ipa": ipa, **({"context": context} if context else {}), **more}


def codes(lexeme):
    return [(p["ipa"], p.get("before"), p.get("weak", False)) for p in lexeme["pronunciations"]]


def test_a_clause_is_read_into_its_code():
    """What the entries of v4.11 to v4.13 said in a clause a person reads, a program now reads beside it."""
    six = word("six", "NUM", said("fr-FR", "/ˈsis/", "alone or at the end of a phrase"),
               said("fr-FR", "/ˈsi/", "before a consonant sound"), said("fr-FR", "/ˈsiz/", "before a vowel sound or mute h"))
    assert said_when.settle("fr", six) == 3
    assert codes(six) == [("/ˈsis/", "Pause", False), ("/ˈsi/", "Cons", False), ("/ˈsiz/", "Vowel", False)]
    assert six["pronunciations"][0]["context"] == "alone or at the end of a phrase"  # the clause stays as written
    # every language: the standard clause of a weak form
    und = word("und", "CONJ", said("de-DE", "/ˈʊnt/"), said("de-DE", "/ʊn/", "weak form, usual in running speech"))
    assert said_when.settle("de", und) == 1 and codes(und)[1] == ("/ʊn/", None, True)
    # a clause that names both sounds says nothing, nor does one about a region, a sense or a kind of word
    for clause in ("before a consonant sound, and often before a vowel", "in a noun phrase, before a vowel sound or most consonants",
                   "north of England", "before a noun", "before s plus consonant, z, gn, ps, x, y or semivocalic i", "said alone or under stress"):
        assert said_when.from_clause(clause) == (None, False), clause
    assert said_when.from_clause("before a consonant sound, usual in running speech") == ("Cons", False)
    assert said_when.from_clause("at the end of a clause, with nothing after it") == ("Pause", False)


def test_what_a_writer_states_is_kept():
    the = word("thou", "PRON", said("en-GB", "/ˈðaʊ/"), said("en-GB", "/ðə/", "before a vowel sound", before="Cons", weak=True))
    assert said_when.settle("en", the) == 0 and codes(the)[1] == ("/ðə/", "Cons", True)


def test_a_code_without_a_clause_is_given_the_usual_one():
    assert said_when.clause("Vowel", False) == "before a vowel sound" and said_when.clause("Pause", False) == "at the end of a phrase"
    assert said_when.clause(None, True) == "weak form, usual in running speech"
    assert said_when.clause("Cons", True) == "weak form, before a consonant sound"


def test_a_reading_without_a_clause_is_given_nothing():
    """No list of words stands behind the rule: grand had /ˈɡʁɑ̃/ alone until its linked reading was written into
    the entry, and an entry like that one is left as it is."""
    grand = word("grand", "ADJ", said("fr-FR", "/ˈɡʁɑ̃/"))
    assert said_when.settle("fr", grand) == 0 and grand["pronunciations"] == [said("fr-FR", "/ˈɡʁɑ̃/")]
    the = word("the", "DET", said("en-US", "/ˈðə/"), said("en-US", "/ˈðiː/"))
    assert said_when.settle("en", the) == 0 and codes(the) == [("/ˈðə/", None, False), ("/ˈðiː/", None, False)]


def test_ingest_publishes_the_code_and_the_dictionary_takes_it():
    import repair_v4

    raw = {"language": "fr", "headword": "grand", "lexemes": [word("grand", "ADJ", said("fr-FR", "/ˈɡʁɑ̃/"),
                                                                       said("fr-FR", "/ˈɡʁɑ̃t/", "before a vowel sound"))]}
    clean = published("fr", raw, META)
    assert ruled("fr", raw)["readings_coded"] == 1 and clean["lexemes"][0]["pronunciations"][1]["before"] == "Vowel"
    assert repair_v4.clean_faults("fr", clean) == []
