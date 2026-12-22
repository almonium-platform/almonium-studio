"""What a digitiser and a typesetter leave in the words, and what only looks like it."""

import pytest

from almonium_studio.ingest.common import parse_html
from almonium_studio.ingest.text_marks import first_letter, mark_edits, restore_first_letters
from almonium_studio.processing.text_edits import applied


@pytest.mark.parametrize(
    ("language", "text", "clean"),
    [
        ("de", "nie anders als _Sie_ oder _Er_, hörst du", "nie anders als Sie oder Er, hörst du"),
        ("da", "De #interesserer# Dem", "De interesserer Dem"),
        ("nl", "dat is: _win_gewesten", "dat is: wingewesten"),
        ("fr", "il me reste celui- là, dit- il", "il me reste celui-là, dit-il"),
        ("fr-FR", "rue Neuve- Saint-Augustin", "rue Neuve-Saint-Augustin"),
        ("pt", "os seus olhos pareciam- lhe irradiar", "os seus olhos pareciam-lhe irradiar"),
        ("el", "τον περίμενε και κάθη- σε", "τον περίμενε και κάθησε"),
        ("de", "ver\u00adheddere", "verheddere"),
        ("pt", 'EZEQUIEL A. DE SANTIAGO class="center"', "EZEQUIEL A. DE SANTIAGO"),
        ("fr", "Note 1: (retour) La chèvre", "Note 1: La chèvre"),
    ],
)
def test_marks_go_and_the_words_stay(language, text, clean):
    assert applied(text, mark_edits(text, language)) == clean


@pytest.mark.parametrize(
    ("language", "text"),
    [
        ("de", "dieses Hin- und Hergehen"),
        ("en", "the letters in the word N_w Yo_k"),
        ("en", "rooms #5 and #6"),
        ("fr", "-II- Guidé"),
        ("en", "He came back (return) at noon"),
        ("fr", "_________________________"),
    ],
)
def test_what_only_looks_like_a_mark_is_left_alone(language, text):
    assert mark_edits(text, language) == []


@pytest.mark.parametrize(
    ("alt", "text", "letter"),
    [
        ("W", "ITHIN a short walk", "W"),
        ("I", "will begin the story", "I "),
        ("I", "n the forenoon", "I"),
        ("I", "T is a truth", "I"),
        ("P", "resently there came", "P"),
        ("C", "Chapter one", None),
        ("The garden", "ate", None),
        ("", "ITHIN", None),
    ],
)
def test_a_picture_of_a_letter_begins_the_paragraph(alt, text, letter):
    assert first_letter(alt, text, "en") == letter


def test_the_letter_is_put_into_the_paragraph_and_its_picture_goes():
    root = parse_html(
        '<body><div class="figleft"><img alt="P" src="p.jpg"/></div>\n<p>\nresently there came</p>'
        '<p><span class="letra"><img alt="W" src="w.png"/></span>ITHIN a short walk</p>'
        '<img alt="A" src="map.jpg"/><p>Whole words.</p></body>'
    )

    restore_first_letters(root, "en")

    assert [p.get_text() for p in root.find_all("p")] == [
        "Presently there came",
        "WITHIN a short walk",
        "Whole words.",
    ]
    assert [image["src"] for image in root.find_all("img")] == ["map.jpg"]
