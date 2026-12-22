"""A text of ours that spells both ways is held to one, and what was made from it stands."""

from uuid import UUID, uuid4

import pytest
from django.core.management import call_command

from almonium_studio.catalog.adaptation_quality import (
    adaptation_blocker,
    finished,
    judged_as_it_stands,
)
from almonium_studio.catalog.chapter_analysis import analyze_chapters, queue_analysis
from almonium_studio.catalog.models import (
    AIRun,
    Chapter,
    ContentBlock,
    Edition,
    EditionArtifact,
    PipelineRun,
    ReviewDecision,
    TextQualityFinding,
)
from almonium_studio.catalog.offline_sentence_alignment import _digest, processor_version
from almonium_studio.catalog.parallel_content import inherited_pairs, pair_hash
from almonium_studio.catalog.public_chapters import public_chapters
from almonium_studio.catalog.spelling import measure
from almonium_studio.catalog.spelling_mend import mend, mixed, plan
from almonium_studio.processing.sentence_correspondence import VERSION
from tests.catalog.test_panel_analysis import ByChapter, Judges, edition  # noqa: F401

pytestmark = pytest.mark.django_db

MODEL = "sentence-transformers/LaBSE"
# The author's: seventeen words only an American writes, and a man called Gray. The judges
# of the tests cite "Ere" from the head of each chapter.
ORIGINAL = (
    (
        "I",
        [
            "Ere dawn, the color of the harbor pleased the traveler, and the neighbor's labor "
            "honored the gray theater.",
            "Mr. Gray paid no honor to rumor.",
        ],
    ),
    (
        "II",
        [
            "Ere noon, a favorite flavor filled the center of the parlor, and the humor of the "
            "jewelry maker was marvelous.",
            "The end.",
        ],
    ),
)
# Ours, as a model wrote it: nine British words and eight American ones.
LEVEL = (
    (
        "I",
        [
            "Ere dawn, the colour of the harbor was nice. The traveller liked the neighbour's "
            "labor, and the grey theater was honored.",
            "Mr. Gray did not honour a rumor.",
        ],
    ),
    (
        "II",
        [
            "Ere noon, a favourite flavor filled the centre of the parlor. The humour of the "
            "jewelry maker was marvellous.",
            "The end.",
        ],
    ),
)
MENDED = [
    "Ere dawn, the color of the harbor was nice. The traveler liked the neighbor's labor, "
    "and the gray theater was honored.",
    "Mr. Gray did not honor a rumor.",
    "Ere noon, a favorite flavor filled the center of the parlor. The humor of the jewelry "
    "maker was marvelous.",
    "The end.",
]


def _sentences(name: str, text: str) -> list[dict]:
    spans, start = [], 0
    for index, part in enumerate(text.split(". "), 1):
        end = start + len(part) + (0 if part.endswith(".") else 1)
        spans.append({"id": f"{name}.s{index}", "start": start, "end": end})
        start = end + 1
    return spans


def _read(block) -> list[str]:
    return [block.text[span["start"] : span["end"]] for span in block.sentences]


def _texts(one) -> list[str]:
    return list(one.blocks.order_by("chapter__sequence", "sequence").values_list("text", flat=True))


@pytest.fixture
def book(edition, settings, monkeypatch):  # noqa: F811
    """An American original and its published B1, read by the judges and linked to it."""

    for task in ("align_edition_sentences", "analyze_edition_lexicon"):
        monkeypatch.setattr(f"almonium_studio.catalog.tasks.{task}.delay", lambda _: None)
    monkeypatch.setattr("almonium_studio.catalog.text_cleanup._follow_up", lambda *_: None)
    settings.DIFFICULTY_READINGS = 1
    edition.chapters.all().delete()
    level = Edition.objects.create(
        work=edition.work,
        slug="judged-en-b1",
        language="en",
        edition_type=Edition.EditionType.ADAPTATION,
        source_edition=edition,
        source_sha256="b" * 64,
        status=Edition.Status.PUBLISHED,
    )
    Edition.objects.filter(pk=edition.pk).update(status=Edition.Status.PUBLISHED)
    edition.refresh_from_db()
    groups = {}
    for which, (one, chapters) in enumerate(((edition, ORIGINAL), (level, LEVEL)), 1):
        for number, (title, texts) in enumerate(chapters, 1):
            chapter = Chapter.objects.create(
                id=UUID(int=which * 1000 - number), edition=one, sequence=number, title=title
            )
            for place, text in enumerate(texts, 1):
                name = f"c{number}.p{place}"
                ContentBlock.objects.create(
                    edition=one,
                    chapter=chapter,
                    block_id=name,
                    sequence=place,
                    block_type="paragraph",
                    text=text,
                    sentences=_sentences(name, text),
                    align_group=groups.setdefault(name, uuid4()),
                )
    level.blocks.update(attributes={"adaptation": {"target_level": "B1"}})
    for one in (edition, level):
        Edition.objects.filter(pk=one.pk).update(
            word_count=sum(len(text.split()) for text in _texts(one))
        )
    judges = ByChapter({"claude-opus-5-5": set(), "gpt-6.1-sol": set()})
    analyze_chapters(str(queue_analysis(str(level.pk)).pk), provider=judges)
    analyze_chapters(
        str(queue_analysis(str(edition.pk)).pk),
        provider=Judges({"claude-opus-5-5": "B2", "gpt-6.1-sol": "B2"}),
    )
    rows = inherited_pairs(edition, level)
    links = PipelineRun.objects.create(
        edition=edition,
        stage="align",
        status="succeeded",
        idempotency_key="links",
        input_hash=_digest(rows),
        processor_version=processor_version(MODEL),
        summary={"secondary_id": str(level.pk), "model": MODEL, "method": VERSION},
    )
    for left, right in rows:
        EditionArtifact.objects.create(
            edition=edition,
            chapter=left.chapter,
            kind="sentence_alignment",
            input_hash=pair_hash(left, right),
            processor_version=links.processor_version,
            pipeline_run=links,
            payload={"groups": [{"primary": [0], "secondary": [0], "certain": True}]},
        )
    # other judges read books today
    settings.DIFFICULTY_JUDGES = "claude-code:claude-opus-5-6,codex:gpt-6.2-sol"
    edition.refresh_from_db()
    level.refresh_from_db()
    return edition, level


def test_a_mixed_level_is_respelled_where_it_stands_and_keeps_what_was_paid_for(book):
    original, level = book
    assert measure(original)["spelling"] == "en-US"
    assert measure(level)["spelling"] == "mixed"
    assert [one.slug for one in mixed()] == [level.slug]
    said = [row["descriptions"] for row in public_chapters(level)]
    author = _texts(original)
    paid = AIRun.objects.count()
    words = level.word_count

    mends, counts = mend([level], apply=True)

    assert [(one.edition.slug, one.spelling, one.words, len(one.edits)) for one in mends] == [
        (level.slug, "en-US", 9, 3)
    ]
    assert counts["paragraphs edited"] == 3
    level.refresh_from_db()
    original.refresh_from_db()
    assert _texts(level) == MENDED
    # an original is never respelled
    assert _texts(original) == author
    # each sentence is where it was, in the new words
    first = level.blocks.get(block_id="c1.p1")
    assert _read(first) == [
        "Ere dawn, the color of the harbor was nice.",
        "The traveler liked the neighbor's labor, and the gray theater was honored.",
    ]
    assert [span["id"] for span in first.sentences] == ["c1.p1.s1", "c1.p1.s2"]
    # the level is what it was: published, at its level, read from the text as it stands
    assert (level.status, level.word_count) == (Edition.Status.PUBLISHED, words)
    assert judged_as_it_stands(level)
    assert adaptation_blocker(level) == ""
    assert [row["descriptions"] for row in public_chapters(level)] == said
    assert [row["analysisStatus"] for row in public_chapters(level)] == ["complete"] * 2
    # nobody was asked and nothing waits to be
    assert AIRun.objects.count() == paid
    assert not PipelineRun.objects.filter(status__in=("queued", "running")).exists()
    # the sentence links are the ones a reader is served
    rows = inherited_pairs(original, level)
    served = original.artifacts.filter(kind="sentence_alignment", is_current=True)
    assert set(served.values_list("input_hash", flat=True)) == {pair_hash(*pair) for pair in rows}
    assert original.pipeline_runs.get(stage="align").input_hash == _digest(rows)
    # the old words are kept with the reason they went
    archived = level.pipeline_runs.get(summary__has_key="blocks_edited").summary
    assert archived["reason"] == "spelling"
    assert ["c1.p1", LEVEL[0][1][0]] in archived["blocks_edited"]
    assert measure(level)["spelling"] == "en-US"
    assert mixed() == []


def test_a_preview_changes_nothing(book, capsys):
    original, level = book
    before = _texts(level)
    runs = PipelineRun.objects.count()

    call_command("mend_spelling")

    out = capsys.readouterr().out
    assert "judged-en-b1: to American, 9 words in 3 paragraphs" in out
    assert "1 editions would be respelled, 0 books left as they were" in out
    assert _texts(level) == before
    assert PipelineRun.objects.count() == runs
    assert measure(level)["spelling"] == "mixed"

    call_command("mend_spelling", "--apply")

    assert "1 editions respelled, 0 books left as they were" in capsys.readouterr().out
    assert _texts(level) == MENDED


def test_the_authors_paragraphs_and_a_name_keep_their_spelling(book):
    original, level = book
    # the level kept this paragraph as the author wrote it, in the author's spelling
    ContentBlock.objects.filter(edition__in=book, block_id="c2.p2").update(
        text="The end of the grey harbour."
    )

    found = plan(level)

    kept = level.blocks.get(block_id="c2.p2")
    assert kept.pk not in found.edits
    assert "gray" in found.kept
    name = level.blocks.get(block_id="c1.p2")
    assert [(edit.start, edit.end, edit.new) for edit in found.edits[name.pk]] == [
        (17, 23, "honor")
    ]
    # nothing of an original, and nothing of a text that is not mixed
    assert plan(original) is None
    assert mixed(["judged-en"]) == []


def test_an_open_finding_keeps_its_place_in_the_new_words(book):
    original, level = book
    block = level.blocks.get(block_id="c1.p1")
    start = block.text.index("the grey theater")
    finding = TextQualityFinding.objects.create(
        edition=level,
        block=block,
        stable_block_id=block.block_id,
        code="fidelity_minor",
        input_hash="a" * 64,
        fingerprint="f" * 64,
        message="The theatre was red in the original.",
        start_offset=start,
        end_offset=start + len("the grey theater"),
        original_text="the grey theater",
        suggested_text="the red theatre",
        confidence=0.9,
        evidence={"adapted_quote": "the grey theater", "suggested_correction": "the red theatre"},
    )

    _, counts = mend([level], apply=True)

    finding.refresh_from_db()
    block.refresh_from_db()
    assert counts["open findings kept"] == 1
    assert finding.status == TextQualityFinding.Status.OPEN
    assert finding.original_text == "the gray theater"
    assert block.text[finding.start_offset : finding.end_offset] == "the gray theater"
    # what it suggests is written the way the text now is
    assert finding.suggested_text == "the red theater"
    assert finding.evidence == {
        "adapted_quote": "the gray theater",
        "suggested_correction": "the red theater",
    }


def test_a_signed_off_level_that_waits_to_be_published_stays_signed_off(book):
    original, level = book
    Edition.objects.filter(pk=level.pk).update(status=Edition.Status.READY)
    level.refresh_from_db()
    ReviewDecision.objects.create(edition=level)
    # today's judges never read it; the sign-off after the last reading is what holds it open
    assert finished(level)
    assert adaptation_blocker(level) == ""

    mend([level], apply=True)

    level.refresh_from_db()
    assert _texts(level) == MENDED
    # its readings were filed under the new words, not made again: the sign-off stands
    assert level.status == Edition.Status.READY
    assert finished(level)
    assert judged_as_it_stands(level)
    assert adaptation_blocker(level) == ""

    # a reading made after the sign-off was never signed off, carried or not
    read = level.artifacts.filter(kind="difficulty", chapter__isnull=False).first()
    payload = {key: value for key, value in read.payload.items() if key != "wrapper_cleanup"}
    EditionArtifact.objects.filter(pk=read.pk).update(payload=payload)
    assert not finished(level)


def test_a_mend_that_would_cost_an_edition_its_standing_does_not_happen(book, monkeypatch):
    original, level = book
    before = _texts(level)
    calls = []

    def standing(one):
        calls.append(one.slug)
        # the level stands otherwise after the mend than before it
        return {"status": "published" if calls.count(one.slug) == 1 else "review"}

    monkeypatch.setattr("almonium_studio.catalog.spelling_mend._standing", standing)

    with pytest.raises(ValueError, match="judged-en would lose its standing"):
        mend([level], apply=True)

    assert _texts(level) == before
    assert not level.pipeline_runs.filter(summary__has_key="blocks_edited").exists()


def test_a_book_at_work_is_left_as_it_was(book, capsys):
    original, level = book
    before = _texts(level)
    PipelineRun.objects.create(
        edition=original, stage="adapt", status="running", idempotency_key="at-work"
    )

    with pytest.raises(ValueError, match="queued or running"):
        mend([level], apply=True)
    call_command("mend_spelling", "--apply")

    assert "judged-en: left as it was: The work has a queued or running job." in (
        capsys.readouterr().out
    )
    assert _texts(level) == before
