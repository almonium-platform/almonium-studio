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
    assert (found.counts, found.spelling) == ({spelling.BRITISH: 0, spelling.AMERICAN: 0}, "")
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
    assert british.counts == {spelling.BRITISH: 20, spelling.AMERICAN: 0}
    assert british.spelling == spelling.BRITISH

    american = spelling.evidence(["A gray color in the center."] * 6)
    assert american.spelling == spelling.AMERICAN

    assert spelling.evidence(["The grey colour."]).spelling == ""
    # 18 British and 2 American is British; 16 and 4 is a book that writes both
    assert spelling.evidence(["grey colour " * 9 + "gray color"]).spelling == spelling.BRITISH
    mixed = spelling.evidence(["grey colour " * 8 + "gray color gray color"])
    assert mixed.spelling == spelling.MIXED
    assert mixed.payload()["words"][spelling.AMERICAN] == [["gray", 2], ["color", 2]]

    named = spelling.evidence(["We met Mr. Grey. " * 20 + "A gray color in the center. " * 6])
    assert named.names == ("grey",) and named.counts[spelling.BRITISH] == 0
    assert named.spelling == spelling.AMERICAN


def test_german_goes_to_todays_spelling_and_never_back():
    old = (
        "Er wußte, daß sie jedesmal irgend etwas vergaß; heute abend muß er um so mehr "
        "aufpassen, um so zu leben. Statt dessen floß der Fluß am Schloß vorbei."
    )
    today = (
        "Er wusste, dass sie jedes Mal irgendetwas vergaß; heute Abend muss er umso mehr "
        "aufpassen, um so zu leben. Stattdessen floss der Fluss am Schloss vorbei."
    )
    assert spelling.respell(old, spelling.TODAYS) == today
    assert spelling.respell(today, spelling.TODAYS) == today
    # there is no table back to the old spelling: nothing we write is put into it
    assert spelling.respell(today, spelling.BEFORE_1996) == today
    # a capital at the head of a sentence, and a word that became two
    assert spelling.respell("Jedesmal! Wieviel? Daß es so ist.", spelling.TODAYS) == (
        "Jedes Mal! Wie viel? Dass es so ist."
    )
    # a long vowel keeps its ß, and so does what today's spelling still allows
    kept = (
        "Die Straße war groß, er aß und grüßte im Erdgeschoß; die Photographie blieb selbständig."
    )
    assert spelling.respell(kept, spelling.TODAYS) == kept
    # what depends on the sentence is left as it is printed
    left = "Im allgemeinen weiß er soviel, und zur Zeit auf deutsch-französische Art."
    assert spelling.respell(left, spelling.TODAYS) == left
    assert spelling.respell("auf deutsch gesagt, im voraus", spelling.TODAYS) == (
        "auf Deutsch gesagt, im Voraus"
    )


def test_um_so_is_joined_only_before_a_comparative_that_is_not_in_a_clause_with_zu():
    joined = {
        "Um so lauter bestellte er Hummern.": "Umso lauter bestellte er Hummern.",
        "Sie war um so entsetzter, als er kam.": "Sie war umso entsetzter, als er kam.",
        "Er fand um so wärmeren Beifall.": "Er fand umso wärmeren Beifall.",
        "Er hatte um so mehr Zeit.": "Er hatte umso mehr Zeit.",
        "Das wog um so schwerer.": "Das wog umso schwerer.",
        "Um so neuer war es ihm.": "Umso neuer war es ihm.",
    }
    for old, today in joined.items():
        assert spelling.respell(old, spelling.TODAYS) == today
    left = [
        # an adjective whose own form ends in -er, and its endings
        "Was habe ich getan, um so schwer geprüft zu werden?",
        "Um so sicher manövriert zu werden, brauchte es viele Leute.",
        "Er tat es, um so schwere Lasten nicht tragen zu müssen.",
        "Er kam, um so unsere Zukunft zu retten.",
        # an adjective with its ending before a noun
        "Ich habe lange gelebt, um so voller Sehnsucht zu sein wie du.",
        "Er blieb um so guter Laune willen.",
        # a noun, and a clause that um opens
        "Er grub, um so Wasser zu finden.",
        "Er aß wenig, um so länger zu leben.",
        "Er sparte, um so mehr Geld zu verdienen.",
        "Er ging, um so weitere Verluste abzuwenden.",
    ]
    for text in left:
        assert spelling.respell(text, spelling.TODAYS) == text
    # the clause ends at the comma: what follows it is another one
    assert spelling.respell("Um so besser, er hat nichts zu tun.", spelling.TODAYS) == (
        "Umso besser, er hat nichts zu tun."
    )


def test_a_german_text_typed_without_eszett_gets_it_where_the_table_knows_the_word():
    typed = (
        "Schliesslich heisst es, er liess die Füsse im Wasser, ausser wenn er ass. "
        "Das Ass stach, die Masse floss, und er weiss, dass die Strasse gross ist."
    )
    assert spelling.respell(typed, spelling.TODAYS, spelling.names([typed], spelling.GERMAN)) == (
        "Schließlich heißt es, er ließ die Füße im Wasser, außer wenn er aß. "
        "Das Ass stach, die Masse floss, und er weiß, dass die Straße groß ist."
    )
    # in a text that writes ß such a word is a name or a quotation, and stays in either case
    written = (
        "Er ließ die Füße im Wasser und weiß, dass die Straße groß ist. Auf der Klinge stand "
        "Weiss & Co., an der Tür Gross & Hankey, im Brief Burgen-strasse 16; die Sassen der "
        "Hasen lagen im Gras, und im Lied hiess es: Da weiss ich den schönsten Ort."
    )
    kept = spelling.names([written], spelling.GERMAN)
    assert spelling.respell(written, spelling.TODAYS, kept) == written
    assert spelling.evidence([written] * 9, spelling.GERMAN).counts[spelling.BEFORE_1996] == 0
    # such a word is not today's spelling, and the ß it gets is not a sign of today's
    counted = spelling.evidence([typed] * 3, spelling.GERMAN)
    assert counted.counts == {spelling.TODAYS: 6, spelling.BEFORE_1996: 27}
    assert counted.spelling == spelling.MIXED
    old = "Er wußte, daß es so heißt, und daß die Straße groß war, mußte er nicht wissen. "
    assert spelling.evidence([old * 4], spelling.GERMAN).spelling == spelling.BEFORE_1996


def test_a_german_name_and_a_word_that_is_another_with_a_capital_keep_their_spelling():
    text = (
        "Herr Stengel pflückte einen Stengel. Das Floß floß davon, und im Schoß der Nacht "
        "schoß Herr Marcellus Stengel. Stengels Zuviel ist zuviel."
    )
    kept = spelling.names([text], spelling.GERMAN)

    # Stengel follows a title twice, and his genitive is his name; the raft and the lap are
    # listed in the table
    assert {"stengel", "stengels", "floß", "schoß", "zuviel"} <= kept
    assert spelling.respell(text, spelling.TODAYS, kept) == (
        "Herr Stengel pflückte einen Stengel. Das Floß floss davon, und im Schoß der Nacht "
        "schoss Herr Marcellus Stengel. Stengels Zuviel ist zu viel."
    )
    # once is a sentence that happens to read that way
    once = "Er gab dem Fräulein Kuß um Kuß."
    assert "kuß" not in spelling.names([once], spelling.GERMAN)
    assert spelling.respell(once, spelling.TODAYS, spelling.names([once], spelling.GERMAN)) == (
        "Er gab dem Fräulein Kuss um Kuss."
    )


def test_a_german_respelling_is_taken_back_phrase_for_phrase():
    was = "Jedesmal sagte er irgend etwas, heute abend um so lauter, daß es im voraus klar war."
    now = spelling.respell(was, spelling.TODAYS)

    assert now == (
        "Jedes Mal sagte er irgendetwas, heute Abend umso lauter, dass es im Voraus klar war."
    )
    assert applied(now, spelling.put_back(now, was)) == was
    # a sentence rewritten since stays as it was rewritten; the rest goes back
    later = now.replace("sagte er irgendetwas", "sprach er")
    assert applied(later, spelling.put_back(later, was)) == (
        "Jedesmal sprach er, heute abend um so lauter, daß es im voraus klar war."
    )
    # a phrase joined under an earlier reading of the rule goes back too, and one that was
    # never joined is left alone
    was = "Um so kleiner schien er zu werden, um so zu leben."
    assert spelling.respell(was, spelling.TODAYS) == was
    joined = "Umso kleiner schien er zu werden, um so zu leben."
    assert applied(joined, spelling.put_back(joined, was)) == was
    assert spelling.put_back(was, was) == []


def test_a_german_text_says_which_spelling_it_is_in_and_which_words_the_table_has_not_seen():
    old = spelling.evidence(["Er wußte, daß er es mußte."] * 6, spelling.GERMAN)
    assert old.counts == {spelling.TODAYS: 0, spelling.BEFORE_1996: 18}
    assert old.spelling == spelling.BEFORE_1996

    today = spelling.evidence(["Er wusste, dass er es musste."] * 6, spelling.GERMAN)
    assert today.spelling == spelling.TODAYS

    half = spelling.evidence(
        ["Er wußte, daß er es mußte."] * 3 + ["Er wusste, dass er es musste."] * 3, spelling.GERMAN
    )
    assert half.spelling == spelling.MIXED
    # a word that is two today tells of the old spelling and of nothing in today's
    assert spelling.evidence(["jedesmal"] * 20, spelling.GERMAN).spelling == spelling.BEFORE_1996
    assert spelling.evidence(["jedes Mal"] * 20, spelling.GERMAN).spelling == ""

    # Fuß and Straße keep their ß and weiß follows a diphthong; a name the table lists is
    # looked at; the walnut cake is new to it
    found = spelling.evidence(
        ["Törleß ging zu Fuß über die Straße und weiß nichts vom Walnußkuchen."], spelling.GERMAN
    )
    assert found.unseen == (("walnußkuchen", 1),)
    assert spelling.evidence(["The colour."]).unseen == ()


def test_every_row_of_the_german_table_changes_a_spelling_once():
    known = spelling.tables(spelling.GERMAN)
    new = known["new"]

    assert len(new) > 700 and set(known) == {"new", "noun", "same", "ss"}
    for old, today in new.items():
        assert old == old.lower() and old != today, old
        # respelled once, it is not respelled again
        assert spelling.respell(today, spelling.TODAYS) == today, old
        # a ß after a diphthong is never ss
        for at, letter in enumerate(old):
            if letter == "ß" and old[max(0, at - 2) : at] in ("ei", "ai", "au", "äu", "eu", "ie"):
                assert today[at] == "ß", old
    # a word typed with ss gets a ß that today's spelling keeps, and nothing else changes
    typed = known["ss"]
    for old, today in typed.items():
        assert "ß" not in old and old == today.replace("ß", "ss") and old not in new, old
        assert spelling._settled(today) or today in known["same"], old
        assert spelling.respell(today, spelling.TODAYS) == today, old
    # what stays as it is has no row that changes it
    assert not set(known["same"]) & (set(new) | set(typed))
    assert set(known["noun"]) <= set(new) | set(typed)
    # heißt is written by both spellings: it tells nothing about which one a text is in
    assert (
        not {today.lower() for today in typed.values()}
        & (spelling._telling(spelling.GERMAN)[spelling.TODAYS])
    )
    assert spelling.version(spelling.GERMAN) != spelling.version(spelling.ENGLISH)


def test_portuguese_is_told_apart_by_how_it_says_that_something_is_going_on():
    brazilian = "Ela está fazendo o jantar, e ele estava lendo. " * 8
    european = "Ela está a fazer o jantar, e ele estava a ler. " * 8

    found = spelling.evidence([brazilian], "pt")
    assert (found.spelling, found.counts) == ("pt-BR", {"pt-BR": 16, "pt-PT": 0})
    assert found.words["pt-BR"] == (("está fazendo", 8), ("estava lendo", 8))
    assert spelling.evidence([european], "pt").spelling == "pt-PT"
    assert spelling.evidence([brazilian, european], "pt").spelling == spelling.MIXED
    # said on both sides of the ocean, or no verb after it at all
    neither = (
        "Continuou a andar. Estava quando ela chegou. Está a par de tudo. Estava a mulher à "
        "porta. Está lindo."
    )
    assert spelling.evidence([neither] * 20, "pt").counts == {"pt-BR": 0, "pt-PT": 0}
    assert spelling.evidence([neither] * 20, "pt").spelling == ""
    # in a level, a turn its author has in the same paragraph is his and is not counted
    his = "Toda ela estava a pedir homem. O Bruno falava como se estivesse a trabalhar."
    level = [
        his,  # kept as he wrote it
        "Ela estava a pedir homem. O Bruno falava como se estava a trabalhar na forja.",
        "Ela estava a pedir homem e estava a rir. Ele estava olhando.",  # one more than his
        "Ele estava a correr.",  # he wrote nothing of the kind here
    ]
    own = spelling.evidence(level, "pt", theirs=[his, his, his.split(".")[0], ""])
    assert own.counts == {"pt-BR": 1, "pt-PT": 2}
    assert own.words["pt-PT"] == (("estava a rir", 1), ("estava a correr", 1))
    assert own.payload()["authors"] == {"pt-BR": 0, "pt-PT": 5}
    assert spelling.evidence(level, "pt").counts == {"pt-BR": 1, "pt-PT": 7}
    assert "authors" not in spelling.evidence(level, "pt").payload()
    # it is counted and never respelled: no table puts one Portuguese into the other
    assert "pt" in spelling.MEASURED and "pt" not in spelling.LANGUAGES
    assert spelling.forms("pt") == {"pt-BR", "pt-PT"}
    assert spelling.forms("en") == {"en-GB", "en-US"} and spelling.forms("fr") == frozenset()
    assert spelling.version("pt").startswith("spelling-pt-")
