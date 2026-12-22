"""When a way of saying a word is the one said, in code (said_when.py)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ingest_v4  # noqa: E402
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
    assert said_when.settle("fr", six, 1) == 3
    assert codes(six) == [("/ˈsis/", "Pause", False), ("/ˈsi/", "Cons", False), ("/ˈsiz/", "Vowel", False)]
    assert six["pronunciations"][0]["context"] == "alone or at the end of a phrase"  # the clause stays as written
    # every language: the standard clause of a weak form
    und = word("und", "CONJ", said("de-DE", "/ˈʊnt/"), said("de-DE", "/ʊn/", "weak form, usual in running speech"))
    assert said_when.settle("de", und, 1) == 1 and codes(und)[1] == ("/ʊn/", None, True)
    # a clause that names both sounds says nothing, nor does one about a region, a sense or a kind of word
    for clause in ("before a consonant sound, and often before a vowel", "in a noun phrase, before a vowel sound or most consonants",
                   "north of England", "before a noun", "before s plus consonant, z, gn, ps, x, y or semivocalic i", "said alone or under stress"):
        assert said_when.from_clause(clause) == (None, False), clause
    assert said_when.from_clause("before a consonant sound, usual in running speech") == ("Cons", False)
    assert said_when.from_clause("at the end of a clause, with nothing after it") == ("Pause", False)


def test_what_a_writer_states_is_kept():
    the = word("thou", "PRON", said("en-GB", "/ˈðaʊ/"), said("en-GB", "/ðə/", "before a vowel sound", before="Cons", weak=True))
    assert said_when.settle("en", the, 1) == 0 and codes(the)[1] == ("/ðə/", "Cons", True)


def test_a_code_without_a_clause_is_given_the_usual_one():
    assert said_when.clause("Vowel", False) == "before a vowel sound" and said_when.clause("Pause", False) == "at the end of a phrase"
    assert said_when.clause(None, True) == "weak form, usual in running speech"
    assert said_when.clause("Cons", True) == "weak form, before a consonant sound"


def test_the_listed_words_are_given_the_reading_their_entry_lacked():
    """grand had /ˈɡʁɑ̃/ and a note about its liaison; the had /ˈðə/ and /ˈðiː/ with nothing on when each is said."""
    grand = word("grand", "ADJ", said("fr-FR", "/ˈɡʁɑ̃/"))
    assert said_when.settle("fr", grand, 1) == 1
    assert grand["pronunciations"] == [said("fr-FR", "/ˈɡʁɑ̃/"), said("fr-FR", "/ˈɡʁɑ̃t/", "before a vowel sound", before="Vowel")]
    assert said_when.settle("fr", word("grand", "NOUN", said("fr-FR", "/ˈɡʁɑ̃/")), 1) == 0  # the adjective only
    # a reading the entry has, stress mark aside, is given its code where it stands; the others follow their variety's last
    the = word("the", "DET", said("en-US", "/ˈðə/"), said("en-US", "/ˈðiː/"), said("en-GB", "/ˈðə/"), said("en-GB", "/ˈðiː/"))
    assert said_when.settle("en", the, 1) == 4
    assert codes(the) == [("/ˈðə/", "Cons", True), ("/ˈðiː/", None, False), ("/ði/", "Vowel", True)] * 2
    assert [p["variety"] for p in the["pronunciations"]] == ["en-US"] * 3 + ["en-GB"] * 3
    assert the["pronunciations"][2]["context"] == "weak form, before a vowel sound"
    # a variety the lexeme does not have is not invented
    assert said_when.settle("en", word("of", "ADP", said("en-GB", "/ˈɒv/")), 1) == 1
    # a row may name one homograph: the relative that is weak, the demonstrative is not
    assert said_when.settle("en", word("that", "PRON", said("en-GB", "/ˈðæt/")), 1) == 0
    assert said_when.settle("en", word("that", "PRON", said("en-GB", "/ˈðæt/")), 2) == 1
    # what decides is not always a sound: the row then carries a clause and no code
    neuf = word("neuf", "NUM", said("fr-FR", "/ˈnœf/"))
    said_when.settle("fr", neuf, 1)
    assert neuf["pronunciations"][1] == said("fr-FR", "/ˈnœv/", "before ans and heures")


def test_every_listed_row_is_well_formed():
    for lang, listed in said_when.LISTED.items():
        for (lemma, pos), found in listed.items():
            for row in found:
                assert row["variety"].startswith(lang + "-") and row["ipa"].startswith("/") and row["ipa"].endswith("/"), (lemma, pos)
                assert row["before"] in (None, "Vowel", "Cons", "Pause") and (row["before"] or row["weak"] or row["context"]), (lemma, pos)
                # a weak form of one syllable has no stress mark; because keeps the one on its second
                assert not row["weak"] or "." in row["ipa"] or "ˈ" not in row["ipa"], (lemma, pos)


def test_ingest_publishes_the_code_and_the_dictionary_takes_it():
    import repair_v4

    raw = {"language": "fr", "headword": "grand", "lexemes": [word("grand", "ADJ", said("fr-FR", "/ˈɡʁɑ̃/"))]}
    clean = ingest_v4.clean_entry("fr", raw, META)
    assert clean["readings_coded"] == 1 and clean["lexemes"][0]["pronunciations"][1]["before"] == "Vowel"
    assert repair_v4.clean_faults("fr", clean) == []
