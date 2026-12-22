"""Edits inside a paragraph, and where everything measured in it moves to."""

import pytest

from almonium_studio.processing.text_edits import (
    Edit,
    applied,
    moved_sentences,
    without_sentences,
)


def _sentences(text, *parts):
    spans, cursor = [], 0
    for index, part in enumerate(parts, 1):
        start = text.index(part, cursor)
        cursor = start + len(part)
        spans.append({"id": f"c1.p1.s{index}", "start": start, "end": cursor})
    return spans


def _said(text, spans):
    return [(span["id"], text[span["start"] : span["end"]]) for span in spans]


def test_a_mark_taken_out_of_a_sentence_moves_what_follows():
    old = "He left.[3] She stayed."
    edits = [Edit(8, 11)]
    new = applied(old, edits)
    kept, gone = moved_sentences("c1.p1", new, edits, _sentences(old, "He left.[3]", "She stayed."))

    assert new == "He left. She stayed."
    assert _said(new, kept) == [("c1.p1.s1", "He left."), ("c1.p1.s2", "She stayed.")]
    assert not gone


def test_a_lost_first_letter_belongs_to_the_first_sentence():
    old = "ITHIN a walk. Then home."
    edits = [Edit(0, 0, "W")]
    new = applied(old, edits)
    kept, _ = moved_sentences("c1.p1", new, edits, _sentences(old, "ITHIN a walk.", "Then home."))

    assert _said(new, kept) == [("c1.p1.s1", "WITHIN a walk."), ("c1.p1.s2", "Then home.")]


def test_a_sentence_that_goes_whole_leaves_the_rest_numbered_anew():
    old = "One. [A note of the editor.] Two."
    edits = [Edit(5, 29)]
    new = applied(old, edits)
    kept, gone = moved_sentences(
        "c1.p1", new, edits, _sentences(old, "One.", "[A note of the editor.]", "Two.")
    )

    assert _said(new, kept) == [("c1.p1.s1", "One."), ("c1.p1.s2", "Two.")]
    assert gone == {1}


def test_links_keep_every_sentence_of_the_other_side():
    groups = [
        {"primary": [0], "secondary": [0], "certain": True},
        {"primary": [1], "secondary": [1], "certain": True},
        {"primary": [2], "secondary": [2], "certain": True},
    ]

    assert without_sentences(groups, "primary", {1}) == [
        {"primary": [0], "secondary": [0, 1], "certain": False},
        {"primary": [1], "secondary": [2], "certain": True},
    ]
    assert without_sentences(groups, "primary", {0})[0] == {
        "primary": [0],
        "secondary": [0, 1],
        "certain": False,
    }


def test_edits_that_overlap_are_refused():
    with pytest.raises(ValueError):
        applied("abcdef", [Edit(0, 3), Edit(2, 4)])
