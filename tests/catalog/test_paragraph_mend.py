"""A book an older import cut wrongly is recut where it stands, with all that was made from it."""

from types import SimpleNamespace

import pytest

from almonium_studio.alignment.parallel_status import pair_status, refresh_sentence_alignment
from almonium_studio.catalog.models import (
    AIRun,
    ContentBlock,
    Edition,
    PipelineRun,
    TextQualityFinding,
)
from almonium_studio.models import BlockType
from almonium_studio.processing.text_edits import Edit
from almonium_studio.sources import paragraph_mend
from almonium_studio.sources.paragraph_mend import REASON, mend, plan
from almonium_studio.sources.text_cleanup import Cleaning, clean
from almonium_studio.translations import translation_cefr
from almonium_studio.translations.translation_review import REVIEW_VERSION, review_plan
from tests.catalog.test_chapter_cut import book  # noqa: F401
from tests.catalog.test_panel_analysis import edition  # noqa: F401
from tests.catalog.test_text_cleanup import family  # noqa: F401

pytestmark = pytest.mark.django_db

# The book as its file is read today: a title page the stored book was cleaned of, then
# the paragraphs the stored book holds.
FILE = [
    ("heading", "EL SOMBRERO DE TRES PICOS"),
    ("paragraph", "Madrid, 1874"),
    ("paragraph", "Ere, el sombrero."),
    ("paragraph", "Ere the author was born in Guadix."),
    ("paragraph", "AL SEÑOR"),
    ("paragraph", "Ere, D. José."),
    ("paragraph", "Dedico esta obra."),
    ("paragraph", "Ere, de cuándo sucedió la cosa."),
    ("paragraph", "Fin."),
    ("paragraph", "Ere, chusco, m., joker."),
]


@pytest.fixture
def read(monkeypatch):
    """Say how the stored file reads today."""

    def reads(blocks):
        artifact = SimpleNamespace(
            blocks=[SimpleNamespace(type=BlockType(kind), text=text) for kind, text in blocks]
        )
        monkeypatch.setattr(paragraph_mend, "read_again", lambda source: (artifact, "f" * 64))

    return reads


@pytest.fixture
def pair(family):  # noqa: F811
    """An original with its file and its translation; no level was written yet."""

    original, level, translation = family
    level.delete()
    Edition.objects.filter(pk=original.pk).update(source_file="sources/sombrero.epub")
    return Edition.objects.get(pk=original.pk), translation


def _with(file, changes):
    return [changes.get(text, (kind, text)) for kind, text in file if changes.get(text) != ()]


def _finding(block, quote, **more):
    start = block.text.index(quote)
    return TextQualityFinding.objects.create(
        edition=block.edition,
        block=block,
        stable_block_id=block.block_id,
        code="fidelity_minor",
        input_hash="a" * 64,
        fingerprint=block.block_id.ljust(64, "f"),
        message="Not what the original says.",
        start_offset=start,
        end_offset=start + len(quote),
        original_text=quote,
        suggested_text="",
        confidence=0.9,
        evidence={"adapted_quote": quote},
        **more,
    )


def _set_as_verse(original, translation):
    """As the import of that day stored it: a paragraph set as a stanza, a line of the
    print to a line, and translated so; what was made from it is filed under that text."""

    edits = {
        one.blocks.get(block_id="c1.p1").pk: [Edit(place, place + 1, "\n")]
        for one, place in ((original, 14), (translation, 10))
    }
    clean(
        original,
        Cleaning(reason="as imported", edits=edits, kinds={"c1.p1": "verse_stanza"}),
        apply=True,
    )
    original.blocks.filter(block_id="c1.p1").update(attributes={"line_count": 2})
    assert original.blocks.get(block_id="c1.p1").text == "Ere the author\nwas born in Guadix."
    assert translation.blocks.get(block_id="c1.p1").block_type == "verse_stanza"
    assert pair_status(original, translation)["state"] == "current"


def test_a_paragraph_read_as_verse_is_a_paragraph_again_in_every_edition(pair, read):
    original, translation = pair
    _set_as_verse(original, translation)
    finding = _finding(translation.blocks.get(block_id="c1.p1"), "author\nwas")
    paid = AIRun.objects.count()
    read(FILE)

    found, counts = mend(original, apply=True)

    assert found.kinds == {"c1.p1": "paragraph"} and found.lines == {"c1.p1"}
    assert found.same == 7 and not found.joins and not found.other and not found.missing
    assert found.new == ["EL SOMBRERO DE TRES PICOS", "Madrid, 1874"]
    assert counts["blocks of another kind"] == 2 and counts["paragraphs edited"] == 2
    mine, theirs = (one.blocks.get(block_id="c1.p1") for one in pair)
    assert (mine.block_type, mine.text, mine.attributes) == (
        "paragraph",
        "Ere the author was born in Guadix.",
        {},
    )
    assert (theirs.block_type, theirs.text) == ("paragraph", "The author was born in Guadix.")
    assert mine.sentences == [{"id": "c1.p1.s1", "start": 0, "end": 34}]
    # what was made from the text stands: the links, the review, the finding and its place
    assert pair_status(original, translation)["state"] == "current"
    review = translation.pipeline_runs.get(processor_version=REVIEW_VERSION)
    assert review.input_hash == review_plan(translation)["hash"]
    finding.refresh_from_db()
    assert finding.status == TextQualityFinding.Status.OPEN
    assert finding.original_text == "author was" == finding.evidence["adapted_quote"]
    assert theirs.text[finding.start_offset : finding.end_offset] == "author was"
    for one in pair:
        one.refresh_from_db()
        assert one.status == Edition.Status.PUBLISHED
        kept = one.pipeline_runs.get(summary__reason=REASON).summary
        assert kept["blocks_retyped"] == [["c1.p1", "verse_stanza"]]
        assert kept["blocks_edited"][0][0] == "c1.p1" and "\n" in kept["blocks_edited"][0][1]
    assert AIRun.objects.count() == paid


def test_the_pieces_of_a_paragraph_are_one_again_and_the_lines_of_a_song_a_stanza(pair, read):
    original, translation = pair
    finding = _finding(translation.blocks.get(block_id="c2.p2"), "dedicate")
    paid = AIRun.objects.count()
    read(
        _with(
            FILE,
            {
                "Ere, D. José.": ("paragraph", "Ere, D. José. Dedico esta obra."),
                "Dedico esta obra.": (),
                "Ere, de cuándo sucedió la cosa.": (
                    "verse_stanza",
                    "Ere, de cuándo sucedió la cosa.\nFin.",
                ),
                "Fin.": (),
            },
        )
    )

    found, counts = mend(original, apply=True)

    assert found.joins == [("c2.p1", ["c2.p2"], " "), ("c3.p1", ["c3.p2"], "\n")]
    assert found.kinds == {"c3.p1": "verse_stanza"} and found.same == 4
    assert counts["paragraphs joined"] == 2
    said = {
        one.language: [
            (block.block_id, block.block_type, block.text)
            for block in one.blocks.filter(chapter__sequence__in=(2, 3))
        ]
        for one in pair
    }
    assert said[original.language] == [
        ("c2.p1", "paragraph", "Ere, D. José. Dedico esta obra."),
        ("c3.p1", "verse_stanza", "Ere, de cuándo sucedió la cosa.\nFin."),
    ]
    assert said[translation.language] == [
        ("c2.p1", "paragraph", "Mr José. I dedicate this work."),
        ("c3.p1", "verse_stanza", "Of when the thing happened.\nThe end."),
    ]
    whole = translation.blocks.get(block_id="c2.p1")
    assert whole.sentences == [
        {"id": "c2.p1.s1", "start": 0, "end": 8},
        {"id": "c2.p1.s2", "start": 9, "end": 30},
    ]
    # the finding about the piece is about the paragraph, where its words now stand
    finding.refresh_from_db()
    assert (finding.block, finding.stable_block_id) == (whole, "c2.p1")
    assert finding.status == TextQualityFinding.Status.OPEN
    assert whole.text[finding.start_offset : finding.end_offset] == "dedicate"
    kept = original.pipeline_runs.get(summary__reason=REASON).summary
    assert kept["blocks_joined"] == [
        ["c2.p1", " ", [["c2.p2", "Dedico esta obra."]]],
        ["c3.p1", "\n", [["c3.p2", "Fin."]]],
    ]
    for one in pair:
        one.refresh_from_db()
        assert one.status == Edition.Status.PUBLISHED
    review = translation.pipeline_runs.get(processor_version=REVIEW_VERSION)
    assert review.input_hash == review_plan(translation)["hash"]
    assert AIRun.objects.count() == paid
    # the links of the six paragraphs that were not touched stand; the two joined ones are
    # linked again by the local job, which the mend asks for once it is committed
    status = pair_status(original, translation)
    assert (status["state"], status["total"], status["current"]) == ("stale", 6, 4)
    assert [run.status for run in refresh_sentence_alignment(original)] == ["queued"]


def test_a_piece_that_begins_with_its_comma_stands_against_the_piece_before(pair, read):
    original, translation = pair
    for name, text in (("c2.p1", "Mr José"), ("c2.p2", ", I dedicate this work.")):
        translation.blocks.filter(block_id=name).update(
            text=text, sentences=[{"id": f"{name}.s1", "start": 0, "end": len(text)}]
        )
    read(
        _with(
            FILE,
            {
                "Ere, D. José.": ("paragraph", "Ere, D. José. Dedico esta obra."),
                "Dedico esta obra.": (),
            },
        )
    )

    # two judges read the translation's level, which costs money: the reading stays
    judges = ["claude-code:claude-opus-5-6:low", "codex:gpt-6.2-sol:low"]
    key = translation_cefr.fingerprint(translation_cefr.chapters(translation), judges)
    reading = PipelineRun.objects.create(
        edition=translation,
        stage="chapter_analysis",
        status="succeeded",
        processor_version=translation_cefr.VERSION,
        input_hash=key,
        idempotency_key=f"{translation.pk}:{translation_cefr.VERSION}:{key}",
        summary={"judges": judges},
    )
    translation.artifacts.create(
        kind="difficulty",
        processor_version=translation_cefr.VERSION,
        input_hash=key,
        pipeline_run=reading,
        payload={"cefr_estimate": "B2", "chapters": {}},
    )

    _, counts = mend(original, apply=True)

    assert translation.blocks.get(block_id="c2.p1").text == "Mr José, I dedicate this work."
    now = translation_cefr.fingerprint(translation_cefr.chapters(translation), judges)
    saved = translation_cefr.current(translation)
    assert now != key and counts["translation levels carried"] == 1
    assert saved.input_hash == now == saved.pipeline_run.input_hash
    assert saved.pipeline_run.idempotency_key.endswith(now)


def test_a_preview_says_what_would_change_and_changes_nothing(pair, read):
    original, translation = pair
    _set_as_verse(original, translation)
    read(
        _with(
            FILE,
            {
                "Ere, D. José.": ("paragraph", "Ere, D. José. Dedico esta obra."),
                "Dedico esta obra.": (),
            },
        )
    )
    before = list(ContentBlock.objects.order_by("id").values_list("id", "block_type", "text"))

    found, counts = mend(original)

    assert len(found.kinds) == 1 and len(found.joins) == 1
    assert counts["paragraphs joined"] == 1 and counts["blocks of another kind"] == 2
    assert list(ContentBlock.objects.order_by("id").values_list("id", "block_type", "text")) == (
        before
    )
    assert not PipelineRun.objects.filter(summary__reason=REASON).exists()


def test_what_the_file_reads_otherwise_is_reported_and_left(pair, read):
    original, _ = pair
    read(
        _with(
            FILE,
            {
                "AL SEÑOR": ("heading", "AL SEÑOR"),
                "Ere, de cuándo sucedió la cosa.": (
                    "heading",
                    "Ere, de cuándo sucedió la cosa. Fin.",
                ),
                "Fin.": (),
            },
        )
    )

    found = plan(original)

    assert found.nothing and found.same == 5
    assert found.other == [
        ("c1.p2", "paragraph, read today as heading"),
        ("c3.p1", "a piece of one heading"),
        ("c3.p2", "a piece of one heading"),
    ]
    assert mend(original, apply=True)[1] == {}


def test_another_text_and_a_book_with_a_level_are_left_alone(family, read):  # noqa: F811
    original, level, translation = family
    Edition.objects.filter(pk=original.pk).update(source_file="sources/sombrero.epub")
    original = Edition.objects.get(pk=original.pk)
    read([("paragraph", "Érase una vez un molinero."), *FILE[2:6]])
    with pytest.raises(ValueError, match="no longer holds 4 of the 8 stored blocks"):
        mend(original, apply=True)
    # the level kept the "stanza" word for word, as a level must keep verse
    for one in family:
        one.blocks.filter(block_id="c1.p1").update(block_type="verse_stanza")
    read(FILE)
    with pytest.raises(ValueError, match="judged-en-b1 was written from the text as it was"):
        mend(original, apply=True)
    assert level.blocks.get(block_id="c1.p1").block_type == "verse_stanza"
    with pytest.raises(ValueError, match="not an original with its file"):
        plan(translation)
