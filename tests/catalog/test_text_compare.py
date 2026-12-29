"""What two copies of a book are told apart by: a misprint is left, a way of spelling is not."""

from almonium_studio.sources import text_compare

NAMES = (
    "alder birch cedar dogwood elder fir gorse hazel ivy juniper kapok larch maple nettle "
    "oak pine quince rowan spruce teak umber vine willow yew zinnia"
)
FILLER = [
    f"The {name} walked slowly over bridge number {name} toward house {name} again."
    for name in NAMES.split()
]


def _book(*lines):
    """The lines between enough other text for the copies to be laid side by side."""

    return [
        (f"c1.p{number}", text)
        for number, text in enumerate([*FILLER[:12], *lines, *FILLER[12:]], 1)
    ]


def _text(*lines):
    return "\n".join(text for _, text in _book(*lines))


OURS = "He sat down in one of the chairs of bols and waited for his supper."
THEIRS = OURS.replace("bols", "wood")


def test_a_word_another_copy_reads_otherwise_is_a_place():
    places, copies = text_compare.places(_book(OURS), {"a": _text(THEIRS)})

    assert [(p.ours, p.theirs, p.editions) for p in places] == [("bols", "wood", 1)]
    assert places[0].before.endswith("chairs of ")
    assert places[0].after.startswith(" and waited")
    assert OURS[places[0].start : places[0].end] == "bols"
    assert copies[0].edition == 1


def test_a_copy_of_our_own_edition_checks_nothing():
    places, copies = text_compare.places(_book(OURS), {"a": _text(OURS)})

    assert not places
    assert copies[0].edition == 0


def test_the_file_the_book_came_from_agreeing_with_us_proves_nothing():
    # ours has been corrected in many places since: its own file now differs like an edition
    other = "They had long known that the harbour was empty of ships."
    mended = [line.replace("slowly", "slowlie") for line in FILLER]
    ours = _book(OURS, other)
    texts = {
        "own": "\n".join([*mended[:12], OURS, other, *mended[12:]]),
        "b": _text(THEIRS, other),
    }

    assert not text_compare.places(ours, texts)[0]
    found, copies = text_compare.places(ours, texts, own={"own"})
    assert [(p.ours, p.theirs) for p in found if p.ours == "bols"] == [("bols", "wood")]
    assert {copy.name: copy.edition for copy in copies}["own"] == 0


def test_a_place_where_another_edition_reads_as_we_do_is_left():
    other = "They had long known that the harbour was empty of ships."
    ours, texts = (
        _book(OURS, other),
        {
            "a": _text(THEIRS, other),
            "b": _text(OURS, other.replace("empty", "bare")),
        },
    )

    assert not text_compare.places(ours, texts)[0]


def test_two_editions_that_agree_are_counted_as_two():
    first = "It was the seventh of the month when the letter came."
    second = "Nobody in the village had ever seen the sea before."
    ours = _book(OURS, first, second)
    texts = {
        "a": _text(THEIRS, first.replace("letter", "parcel"), second),
        "b": _text(THEIRS, first, second.replace("village", "valley")),
    }
    # half of what they differ in is shared; with more of their own they are two
    texts["a"] = texts["a"].replace("bridge number oak", "path number oak")
    texts["b"] = texts["b"].replace("house pine", "barn pine")

    places, copies = text_compare.places(ours, texts)

    assert [copy.edition for copy in copies] == [1, 2]
    assert [(p.ours, p.editions) for p in places] == [("bols", 2)]

    # one made from the other is one edition's word, however far it was corrected
    places, copies = text_compare.places(ours, texts, {"a", "b"})
    assert [copy.edition for copy in copies] == [1, 1]
    assert [(p.ours, p.editions) for p in places] == [("bols", 1)]


def test_a_way_of_spelling_is_not_a_place_and_an_accent_is():
    words = ["honor", "color", "favor", "labor", "harbor", "vapor"]
    lines = [f"She spoke of {word} to the men who came by at dusk ({word})." for word in words]
    british = [line.replace("or ", "our ").replace("or)", "our)") for line in lines]
    ours = _book(*lines, "Er griff in seine Barte und lachte laut.")

    places, _ = text_compare.places(
        ours, {"a": _text(*british, "Er griff in seine Bärte und lachte laut.")}
    )

    assert [(p.ours, p.theirs) for p in places] == [("Barte", "Bärte")]


def test_another_book_is_no_copy():
    other = "\n".join(f"Nothing here is like {n} the first at all, said nobody." for n in "abcdef")

    assert text_compare.places(_book(OURS), {"a": other}) == ([], [])


def test_a_passage_two_editions_have_inside_the_book_is_missing_and_a_title_page_is_not():
    passage = " ".join(f"word{chr(97 + n % 26)}{chr(97 + n // 26)}" for n in range(60))
    a = THEIRS.replace("supper", "dinner")
    b = OURS.replace("waited", "stood").replace("one", "some")
    texts = {"a": _text(a, passage), "b": passage + "\n" + _text(b, passage)}

    places, copies = text_compare.places(_book(OURS), texts)
    gaps = text_compare.missing(copies, text_compare.words(_book(OURS)))

    assert [copy.edition for copy in copies] == [1, 2]
    assert gaps == [("c1.p13", passage)]


def test_a_reading_that_crosses_a_line_of_the_copy_keeps_the_line_break():
    # Le Fantôme de l'Opéra, 29 December 2026: "Chapitre X" and the first word under it were
    # offered, and agreed, as the correction of that word
    ours = "Bols were set on the table and he waited for his supper."
    theirs = "Chapter the Tenth\n" + ours.replace("Bols", "Bowls")

    places, _ = text_compare.places(_book(ours), {"a": _text(theirs)})

    assert [(p.ours, p.theirs) for p in places] == [("Bols", "Chapter the Tenth\nBowls")]


def test_a_word_only_we_have_is_a_place_with_nothing_to_read_in_the_copy():
    # Wuthering Heights, 29 December 2026: the copy's words at such a place are none, and
    # putting line breaks between none of them failed the whole comparison
    ours = "He sat sat down in one of the chairs of wood and waited for his supper."

    places, _ = text_compare.places(_book(ours), {"a": _text(ours.replace("sat sat", "sat"))})

    assert [(p.ours, p.theirs) for p in places] == [("sat", "")]


LOST = "which his father had made with his own two hands"
WHOLE = f"He sat down in one of the chairs of wood, {LOST}, and waited for his supper."
BROKEN = WHOLE.replace(f"{LOST}, ", "")


def test_a_line_the_others_have_and_we_have_not_is_a_place():
    # Oliver Twist, 29 December 2026: ten words gone in mid-sentence were too many for a place
    # and too few for a missing passage, and no check showed them to anyone
    places, _ = text_compare.places(_book(BROKEN), {"a": _text(WHOLE)})

    assert [(p.ours, p.theirs) for p in places] == [("", LOST)]
    assert places[0].before.endswith("chairs of wood, ")
    assert places[0].after.startswith("and waited")
