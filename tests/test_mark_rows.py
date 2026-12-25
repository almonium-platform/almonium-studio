"""A paragraph that is a row of marks is a scene break or a dotted line, by its marks alone."""

import pytest

from almonium_studio.ingest.common import BlockBuilder
from almonium_studio.ingest.mark_rows import BREAK, DOTS, kind, kind_of
from almonium_studio.models import BlockType


@pytest.mark.parametrize(
    "row",
    [
        "* * * * *",
        "*",
        "***",
        "* * *",
        "***** **** *****",  # Through the Looking-Glass
        "⁂",
        "— — — — — — — — — — — — — —",  # Der Golem
        "— — — — —",
        "-----",
        "–\u00a0–\u00a0–",
    ],
)
def test_asterisks_and_dashes_are_a_scene_break(row):
    assert kind(row) == BREAK


@pytest.mark.parametrize(
    "row",
    [
        ". . . . . . . . . . .",
        "………………………..",  # Voyage au centre de la terre
        ".......\n..........\n...",  # Le Mystère de la chambre jaune
        ". . . . .",
    ],
)
def test_dots_are_a_dotted_line(row):
    assert kind(row) == DOTS


@pytest.mark.parametrize(
    "text",
    [
        "—¡…!",  # speech made of marks
        "…",  # a reply nobody spoke
        "...",
        "—",
        "— —",
        "* — *",  # two kinds of mark
        "* 1 *",
        "A row. Of words.",
        "",
        "   ",
        "* " * 60,  # a table's rule, not a row
    ],
)
def test_speech_a_lone_mark_and_words_stay_text(text):
    assert kind(text) is None


def test_a_row_inside_a_poem_or_a_heading_is_left_alone():
    assert kind_of("verse_line", ". . . . . . .") is None
    assert kind_of("heading", "* * *") is None
    assert kind_of("paragraph", "* * *") == BREAK


def test_an_import_writes_a_row_of_marks_as_a_break_with_no_text():
    builder = BlockBuilder("book-en")
    builder.add(chapter=1, block_type=BlockType.PARAGRAPH, text="Morning.")
    builder.add(chapter=1, block_type=BlockType.PARAGRAPH, text=" * * * * * ")
    builder.add(chapter=1, block_type=BlockType.PARAGRAPH, text="Evening.")
    builder.add(chapter=1, block_type=BlockType.PARAGRAPH, text=". . . . . . .")
    builder.add(chapter=1, block_type=BlockType.PARAGRAPH, text="—¡…!")

    made = [(b.block_id, b.type.value, b.text, b.attributes) for b in builder.blocks]

    assert made == [
        ("c1.p1", "paragraph", "Morning.", {}),
        ("c1.sep2", "separator", "", {}),
        ("c1.p3", "paragraph", "Evening.", {}),
        ("c1.sep4", "separator", "", {"mark": "dots"}),
        ("c1.p5", "paragraph", "—¡…!", {}),
    ]
    assert not builder.warnings
