from almonium_studio.processing import spelling, spelling_table
from almonium_studio.processing.text_edits import applied

VARCON = """\
# color <verified> (level 10)
A Cv: color / AV B C: colour
A Cv: colors / AV B C: colours
A Cv: color's / AV B C: colour's

# realize <verified> (level 10)
A Z: realize / B: realise

# prize <verified> (level 10)
A B: prize | reward
A B: prizes | reward
A C: prize / B: prise | otherwise
A C: prized / B: prised | otherwise

# tire <verified> (level 20)
A B: tire | exhausted
A B: tired | exhausted
A C: tire / B: tyre | wheel
A C: tires / B: tyres | wheel

# gray <verified> (level 10)
A Cv: gray / AV B C: grey
A B: gray | (-) <N> physical unit

# toward <verified> (level 10)
A: toward / B: towards

# ernest (level 80)
A: ernest / B: renest

# gram (level 50)
A B: gram / Bv: gramme
"""


def test_the_table_keeps_what_one_side_never_writes_and_drops_what_depends_on_meaning():
    rows = spelling_table.build(VARCON)

    assert ("us", "colour", "color") in rows and ("gb", "color", "colour") in rows
    # Oxford spelling is British too, so realize is left alone there
    assert ("us", "realise", "realize") in rows
    assert not [row for row in rows if row[1] == "realize"]
    # the wheel is a tyre, the fatigue is not: no form of the word is respelled for Britain
    assert not [row for row in rows if row[0] == "gb" and row[1] in ("tire", "tires")]
    assert ("us", "tyre", "tire") in rows and ("us", "tyres", "tires") in rows
    # a form of a word whose plain form is doubtful is doubtful too
    assert not [row for row in rows if row[0] == "gb" and row[1] == "prized"]
    assert ("us", "prised", "prized") in rows
    # a rare sense does not make gray doubtful
    assert ("gb", "gray", "grey") in rows
    assert not [row for row in rows if "ward" in row[1] or "ernest" in row[1] or "'" in row[1]]
    # British writes gramme as well, so gramme is not an American word's other spelling
    assert not [row for row in rows if row[1] == "gram"]


def test_the_shipped_table_reads_and_holds_the_everyday_words():
    tables = spelling.tables()

    assert tables["us"]["colour"] == "color" and tables["gb"]["color"] == "colour"
    assert tables["us"]["grey"] == "gray" and tables["us"]["travelled"] == "traveled"
    for word in ("prized", "tire", "check", "story", "practice", "amongst", "learnt", "whiskey"):
        assert word not in tables["us"] and word not in tables["gb"], word
    assert spelling.version().startswith("spelling-")


def test_what_we_write_is_held_to_everyday_words_that_no_label_counts():
    british = "He went towards the harbour whilst they learnt to row. Afterwards all slept."

    # spelling alone leaves the words, as it must in a text we took in
    assert spelling.respell(british, spelling.AMERICAN) == (
        "He went towards the harbor whilst they learnt to row. Afterwards all slept."
    )
    assert spelling.respell(british, spelling.AMERICAN, everyday=True) == (
        "He went toward the harbor while they learned to row. Afterward all slept."
    )
    assert spelling.respell(
        "Afterward he turned toward the harbor.", spelling.BRITISH, everyday=True
    ) == ("Afterwards he turned toward the harbour.")
    # a word that is another word somewhere is not in the list
    kept = "She paced backwards and forwards, burnt the spelt bread and leapt inwards."
    assert spelling.respell(kept, spelling.AMERICAN, everyday=True) == kept
    # they are not spelling: twenty such sentences say nothing of how a text is spelled
    found = spelling.evidence(["Towards evening he went homewards, whilst she learnt."] * 20)
    assert (found.british, found.american, found.spelling) == (0, 0, "")
    words = spelling.everyday_words()
    assert words["us"]["towards"] == "toward" and "toward" not in words["gb"]
    for side in ("us", "gb"):
        assert not set(words[side]) & set(spelling.tables()[side])


def test_a_text_is_respelled_word_for_word_and_keeps_its_case_and_possessives():
    british = "Colour faded. The NEIGHBOUR\u2019S rose-coloured parlour was grey; he realized it."

    assert spelling.respell(british, spelling.AMERICAN) == (
        "Color faded. The NEIGHBOR\u2019S rose-colored parlor was gray; he realized it."
    )
    american = "The color of the tire; my neighbor's gray check; she realized it and prized it."
    assert spelling.respell(american, spelling.BRITISH) == (
        "The colour of the tire; my neighbour's grey check; she realized it and prized it."
    )
    assert spelling.respell(spelling.respell(british, spelling.AMERICAN), spelling.AMERICAN) == (
        spelling.respell(british, spelling.AMERICAN)
    )


def test_a_respelling_is_taken_back_and_whatever_else_was_done_to_the_text_stays():
    was = "The grey colour of the harbor pleased them whilst they went towards Mr. Gray."
    now = spelling.respell(was, spelling.AMERICAN, everyday=True)
    assert now == "The gray color of the harbor pleased them while they went toward Mr. Gray."

    assert applied(now, spelling.put_back(now, was)) == was
    # a sentence written since, and words put in, are not the respelling's to take back
    later = (
        now.replace("pleased them", "pleased the three of them") + " It rained on the gray pier."
    )
    assert applied(later, spelling.put_back(later, was)) == (
        "The grey colour of the harbor pleased the three of them whilst they went towards "
        "Mr. Gray. It rained on the gray pier."
    )
    # nor is a word that was changed for another: paint is not how anyone spells colour
    assert applied("The gray paint.", spelling.put_back("The gray paint.", "The grey colour.")) == (
        "The grey paint."
    )
    assert spelling.put_back(was, was) == []


def test_a_name_keeps_its_spelling_and_the_common_word_does_not():
    texts = [
        "Then Dorian Grey came in with Lupin.",
        "Grey looked at the grey sky. \u201cGrey skies again,\u201d said Lupin, picking a lupin.",
    ]
    kept = spelling.names(texts)

    assert kept == {"grey", "lupin"}
    assert spelling.respell(texts[1], spelling.AMERICAN, kept) == (
        "Grey looked at the gray sky. \u201cGrey skies again,\u201d said Lupin, picking a lupine."
    )
    # a title's full stop does not start a sentence, and neither does an initial's
    assert spelling.names(["We met Mr. Grey.", "By J. Harbour, of St. Honour."]) == {
        "grey",
        "harbour",
        "honour",
    }
    # the first word of a sentence, or of a line of speech, is not a name by its capital alone
    assert not spelling.names(["Colour ran. He said, \u201cHonour first.\u201d (Favour me.)"])


def test_a_label_needs_evidence_and_one_side_nine_times_in_ten():
    british = spelling.evidence(["The grey colour of my neighbour's parlour."] * 5)
    assert (british.british, british.american, british.spelling) == (20, 0, spelling.BRITISH)

    american = spelling.evidence(["A gray color in the center."] * 6)
    assert american.spelling == spelling.AMERICAN

    assert spelling.evidence(["The grey colour."]).spelling == ""
    # 18 British and 2 American is British; 16 and 4 is a book that writes both
    assert spelling.evidence(["grey colour " * 9 + "gray color"]).spelling == spelling.BRITISH
    mixed = spelling.evidence(["grey colour " * 8 + "gray color gray color"])
    assert mixed.spelling == spelling.MIXED
    assert mixed.payload()["american_words"] == [["gray", 2], ["color", 2]]

    named = spelling.evidence(["We met Mr. Grey. " * 20 + "A gray color in the center. " * 6])
    assert named.names == ("grey",) and named.british == 0 and named.spelling == spelling.AMERICAN
