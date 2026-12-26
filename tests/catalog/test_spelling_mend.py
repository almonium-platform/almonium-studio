"""A finished text is held to one English where it stands, and what was made from it stands."""

from uuid import UUID, uuid4

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from almonium_studio.alignment.offline_sentence_alignment import processor_version, text_digest
from almonium_studio.alignment.parallel_content import inherited_pairs, pair_hash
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
from almonium_studio.difficulty.chapter_analysis import analyze_chapters, queue_analysis
from almonium_studio.levels.adaptation_quality import (
    adaptation_blocker,
    finished,
    judged_as_it_stands,
)
from almonium_studio.processing.sentence_correspondence import VERSION
from almonium_studio.publishing.public_chapters import public_chapters
from almonium_studio.publishing.publication import publication_payload
from almonium_studio.spellings.spelling import measure, spelling_updated
from almonium_studio.spellings.spelling_mend import held_to, mend, ours, plan, plan_undo
from tests.catalog.test_panel_analysis import ByChapter, Judges, edition  # noqa: F401
from tests.catalog.test_spelling import AMERICAN, BRITISH, _edition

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
# The same book as a London publisher printed it: his spelling, and the author's "towards".
PRINTING = (
    (
        "I",
        [
            "Ere dawn, the colour of the harbour pleased the traveller, and the neighbour's "
            "labour honoured the grey theatre.",
            "Mr. Gray paid no honour to rumour.",
        ],
    ),
    (
        "II",
        [
            "Ere noon, a favourite flavour filled the centre of the parlour, and the humour of "
            "the jewellery maker was marvellous.",
            "The end came towards night, in the grey harbour.",
        ],
    ),
)
# The level a model made from that printing; its last paragraph is the author's, as printed.
FOLLOWED = (
    (
        "I",
        [
            "Ere dawn, the colour of the harbour was nice. The traveller liked the neighbour's "
            "labour towards evening, and the grey theatre was honoured.",
            "Mr. Gray did not honour a rumour.",
        ],
    ),
    (
        "II",
        [
            "Ere noon, a favourite flavour filled the centre of the parlour. The humour of the "
            "jewellery maker was marvellous.",
            "The end came towards night, in the grey harbour.",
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


def _book(edition, settings, monkeypatch, original, written, language=""):  # noqa: F811
    """An original and its published B1, read by the judges and linked to it.

    The judges of these tests answer in English, so a book in another ``language`` is
    called that after they have read it.
    """

    for task in (
        "alignment.tasks.align_edition_sentences",
        "catalog.tasks.analyze_edition_lexicon",
    ):
        monkeypatch.setattr(f"almonium_studio.{task}.delay", lambda _: None)
    monkeypatch.setattr("almonium_studio.sources.text_cleanup._follow_up", lambda *_: None)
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
    for which, (one, chapters) in enumerate(((edition, original), (level, written)), 1):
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
    if language:
        Edition.objects.filter(pk__in=[edition.pk, level.pk]).update(language=language)
        edition.refresh_from_db()
        level.refresh_from_db()
    rows = inherited_pairs(edition, level)
    links = PipelineRun.objects.create(
        edition=edition,
        stage="align",
        status="succeeded",
        idempotency_key="links",
        input_hash=text_digest(rows),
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


@pytest.fixture
def book(edition, settings, monkeypatch):  # noqa: F811
    """An American original and a level of it that spells both ways."""

    return _book(edition, settings, monkeypatch, ORIGINAL, LEVEL)


@pytest.fixture
def printing(edition, settings, monkeypatch):  # noqa: F811
    """An American book in a British printing, with the warning that says so, and its level."""

    original, level = _book(edition, settings, monkeypatch, PRINTING, FOLLOWED)
    original.work.original_variety = "en-US"
    original.work.save(update_fields=["original_variety"])
    assert measure(original)["spelling"] == measure(level)["spelling"] == "en-GB"
    assert original.warnings.filter(code="spelling_source", resolved_at=None).exists()
    return original, level


def test_a_mixed_level_is_respelled_where_it_stands_and_keeps_what_was_paid_for(book):
    original, level = book
    assert measure(original)["spelling"] == "en-US"
    assert measure(level)["spelling"] == "mixed"
    assert held_to(level) == "en-US"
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
    assert original.pipeline_runs.get(stage="align").input_hash == text_digest(rows)
    # the old words are kept with the reason they went
    archived = level.pipeline_runs.get(summary__has_key="blocks_edited").summary
    assert archived["reason"] == "spelling"
    assert ["c1.p1", LEVEL[0][1][0]] in archived["blocks_edited"]
    assert measure(level)["spelling"] == "en-US"
    assert not plan(level).edits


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
    # an original is not ours
    assert plan(original) is None
    assert ours(["judged-en"]) == []
    assert [one.slug for one in ours()] == [level.slug]


def test_a_level_is_held_to_its_sides_everyday_words_and_the_authors_are_left(book):
    original, level = book
    ContentBlock.objects.filter(edition=level, block_id="c1.p2").update(
        text="Mr. Gray did not honour a rumor whilst he went towards town."
    )
    # the level kept this paragraph as the author wrote it, and the author wrote "towards"
    ContentBlock.objects.filter(edition__in=book, block_id="c2.p2").update(
        text="The end came towards night."
    )

    found = plan(level)

    ours_now = level.blocks.get(block_id="c1.p2")
    assert [edit.new for edit in found.edits[ours_now.pk]] == ["honor", "while", "toward"]
    assert level.blocks.get(block_id="c2.p2").pk not in found.edits

    mend([level], apply=True)

    assert _texts(level)[1] == "Mr. Gray did not honor a rumor while he went toward town."
    assert _texts(level)[3] == _texts(original)[3] == "The end came towards night."


def test_a_text_that_is_one_spelling_keeps_it():
    french = _edition("roman", ["Le salon gris."] * 3, language="fr")
    ours_of = {"edition_type": Edition.EditionType.MACHINE_TRANSLATION, "source_edition": french}
    british = _edition(
        "roman-en",
        [BRITISH, BRITISH, BRITISH + " Afterward they went toward the gray door."],
        work=french.work,
        **ours_of,
    )
    both = _edition(
        "roman-en-2", [BRITISH, BRITISH, AMERICAN, AMERICAN], work=french.work, **ours_of
    )

    # British all through, words and all: American spelling alone would make it read both ways
    found = plan(british)
    assert (found.spelling, found.words) == ("en-GB", 2)
    assert sorted(edit.new for edits in found.edits.values() for edit in edits) == [
        "Afterwards",
        "grey",
    ]
    # one that spells both ways goes where a new translation would
    assert held_to(both) == "en-US"

    # a British level of a book that spells both ways stays British where nobody knows what
    # its author wrote, and a level of a book that is one spelling follows the book
    mixed_book = _edition("bleak", [BRITISH, BRITISH, AMERICAN, AMERICAN])
    level_of = {"edition_type": Edition.EditionType.ADAPTATION}
    assert (
        held_to(
            _edition(
                "bleak-b1",
                [BRITISH + " Indeed."] * 4,
                work=mixed_book.work,
                source_edition=mixed_book,
                **level_of,
            )
        )
        == "en-GB"
    )
    american_book = _edition("oz", [AMERICAN] * 4)
    assert (
        held_to(
            _edition(
                "oz-b1",
                [BRITISH + " Indeed."] * 4,
                work=american_book.work,
                source_edition=american_book,
                **level_of,
            )
        )
        == "en-US"
    )


def test_a_level_of_a_book_that_spells_both_ways_follows_the_english_its_author_wrote():
    level_of = {"edition_type": Edition.EditionType.ADAPTATION}

    def level(slug, wrote, texts):
        book = _edition(slug, [BRITISH, BRITISH, AMERICAN, AMERICAN])
        book.work.original_variety = wrote
        book.work.save(update_fields=["original_variety"])
        assert measure(book)["spelling"] == "mixed"
        return _edition(f"{slug}-b2", texts, work=book.work, source_edition=book, **level_of)

    # Dickens wrote British English: a level that is American all through goes back to it
    bleak = level("bleak", "en-GB", [AMERICAN + " Afterward they went toward it."] * 4)
    assert measure(bleak)["spelling"] == "en-US"
    assert held_to(bleak) == "en-GB"
    found = plan(bleak)
    assert (found.spelling, found.words) == ("en-GB", 28)
    assert spelling_of(found, bleak.blocks.get(block_id="b1")) == (
        "The grey colour of my neighbour's parlour was a favourite of the travellers. "
        "Afterwards they went toward it."
    )
    # Wharton wrote American English: a British level of her book becomes American, words
    # and all
    ethan = level("ethan", "en-US", [BRITISH + " They went towards it."] * 4)
    assert measure(ethan)["spelling"] == "en-GB"
    assert held_to(ethan) == "en-US"
    assert (plan(ethan).spelling, plan(ethan).words) == ("en-US", 28)
    # nobody can say what a Canadian wrote, so the level keeps the spelling it is in
    anne = level("anne", "en-CA", [BRITISH + " Indeed."] * 4)
    assert held_to(anne) == "en-GB"


def spelling_of(found, block) -> str:
    from almonium_studio.processing.text_edits import applied

    return applied(block.text, found.edits[block.pk])


def test_a_mend_is_taken_back_letter_for_letter_and_the_level_stands(book):
    original, level = book
    written = _texts(level)
    said = [row["descriptions"] for row in public_chapters(level)]
    paid = AIRun.objects.count()
    mend([level], apply=True)
    assert _texts(level) == MENDED

    mends, counts = mend([level], apply=True, undo=True)

    assert [(one.edition.slug, one.words, len(one.edits)) for one in mends] == [(level.slug, 9, 3)]
    assert counts["paragraphs edited"] == 3
    level.refresh_from_db()
    assert _texts(level) == written
    first = level.blocks.get(block_id="c1.p1")
    assert _read(first) == [
        "Ere dawn, the colour of the harbor was nice.",
        "The traveller liked the neighbour's labor, and the grey theater was honored.",
    ]
    # it stands as it stood, on what was paid for
    assert level.status == Edition.Status.PUBLISHED
    assert judged_as_it_stands(level)
    assert adaptation_blocker(level) == ""
    assert [row["descriptions"] for row in public_chapters(level)] == said
    assert AIRun.objects.count() == paid
    assert measure(level)["spelling"] == "mixed"
    # what was taken back is kept too, under its own reason
    reasons = level.pipeline_runs.filter(summary__has_key="blocks_edited").order_by("created_at")
    assert [run.summary["reason"] for run in reasons] == ["spelling", "spelling undone"]
    # the mend is spent: there is nothing left to take back until the text is mended again
    assert mend([level], apply=True, undo=True)[0] == []
    mend([level], apply=True)
    assert _texts(level) == MENDED
    mend([level], apply=True, undo=True)
    assert _texts(level) == written


def test_an_undo_leaves_what_was_done_to_a_paragraph_since(book):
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
        suggested_text="",
        confidence=0.9,
        evidence={"adapted_quote": "the grey theater"},
    )
    mend([level], apply=True)
    finding.refresh_from_db()
    assert finding.evidence == {"adapted_quote": "the gray theater"}
    # a judge's fix since the mend: words put into a paragraph, as a model chose them
    ContentBlock.objects.filter(edition=level, block_id="c1.p2").update(
        text="Mr. Gray, a gray man, did not honor a rumor."
    )

    found = plan_undo(level)

    fixed = level.blocks.get(block_id="c1.p2")
    assert [(edit.start, edit.end, edit.new) for edit in found.edits[fixed.pk]] == [
        (30, 35, "honour")
    ]
    mend([level], apply=True, undo=True)
    assert _texts(level)[1] == "Mr. Gray, a gray man, did not honour a rumor."
    # an open finding quotes the paragraph as it reads again
    finding.refresh_from_db()
    block.refresh_from_db()
    assert finding.status == TextQualityFinding.Status.OPEN
    assert finding.evidence == {"adapted_quote": "the grey theater"}
    assert block.text[finding.start_offset : finding.end_offset] == "the grey theater"


def test_a_printing_put_back_says_so_and_goes_back_with_its_level(printing):
    original, level = printing
    printed, followed = _texts(original), _texts(level)
    assert not original.spelling_updated

    mend([original], apply=True, printing=True)

    original.refresh_from_db()
    # the reader is told that the letters are not the printing's
    assert original.spelling_updated
    assert publication_payload(original)["spellingUpdated"] is True
    assert "spellingUpdated" not in publication_payload(level)
    # the level followed the original paragraph for paragraph: it does not go back alone
    with pytest.raises(ValueError, match="undo judged-en"):
        mend([level], apply=True, undo=True)
    assert _texts(level) != followed

    mends, _ = mend([original], apply=True, undo=True)

    assert [(one.edition.slug, one.words) for one in mends] == [
        (original.slug, 19),
        (level.slug, 20),
    ]
    original.refresh_from_db()
    assert (_texts(original), _texts(level)) == (printed, followed)
    assert measure(original)["spelling"] == measure(level)["spelling"] == "en-GB"
    # it is a printing from the other side again, and says nothing of an updated spelling
    assert not original.spelling_updated
    assert "spellingUpdated" not in publication_payload(original)
    assert original.warnings.filter(code="spelling_source", resolved_at=None).exists()
    assert (original.status, level.status) == (Edition.Status.PUBLISHED,) * 2


def test_the_command_takes_a_mend_back_and_does_nothing_else_in_that_run(book, capsys):
    original, level = book
    written = _texts(level)
    call_command("mend_spelling", "--apply")
    capsys.readouterr()

    call_command("mend_spelling", "--undo", level.slug)

    out = capsys.readouterr().out
    assert "judged-en-b1: as it was, 9 words in 3 paragraphs" in out
    assert "1 editions would be put back, 0 books left as they were" in out
    assert _texts(level) == MENDED

    call_command("mend_spelling", "--undo", level.slug, "--apply")

    assert "1 editions put back, 0 books left as they were" in capsys.readouterr().out
    assert _texts(level) == written
    with pytest.raises(CommandError, match="--undo runs alone"):
        call_command("mend_spelling", "--undo", level.slug, "--only", level.slug)
    with pytest.raises(CommandError, match="There is no edition nowhere"):
        call_command("mend_spelling", "--undo", "nowhere")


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

    monkeypatch.setattr("almonium_studio.spellings.spelling_mend._standing", standing)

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

    with pytest.raises(ValueError, match="already running"):
        mend([level], apply=True)
    call_command("mend_spelling", "--apply")

    assert "judged-en: left as it was: Another job of the work is already running" in (
        capsys.readouterr().out
    )
    assert _texts(level) == before


def test_a_printing_is_put_back_into_its_authors_spelling_and_its_level_follows(printing):
    original, level = printing
    block = level.blocks.get(block_id="c1.p1")
    start = block.text.index("the grey theatre")
    finding = TextQualityFinding.objects.create(
        edition=level,
        block=block,
        stable_block_id=block.block_id,
        code="fidelity_minor",
        input_hash="a" * 64,
        fingerprint="f" * 64,
        message="The theatre was honoured by labour in the original.",
        start_offset=start,
        end_offset=start + len("the grey theatre"),
        original_text="the grey theatre",
        suggested_text="",
        confidence=0.9,
        evidence={"source_quote": "honoured the grey theatre", "adapted_quote": "the grey theatre"},
    )
    said = [row["descriptions"] for row in public_chapters(level)]
    paid = AIRun.objects.count()

    mends, counts = mend([original], apply=True, printing=True)

    assert [(one.edition.slug, one.spelling, one.words) for one in mends] == [
        (original.slug, "en-US", 19),
        (level.slug, "en-US", 20),
    ]
    original.refresh_from_db()
    level.refresh_from_db()
    # the publisher's spelling is undone; the author's "towards" is the author's
    assert _texts(original) == [
        *[text for _, texts in ORIGINAL for text in texts][:3],
        "The end came towards night, in the gray harbor.",
    ]
    # what we wrote goes with it, everyday words and all; the paragraph the level kept as
    # the author wrote it is still the author's, letter for letter
    assert _texts(level) == [
        "Ere dawn, the color of the harbor was nice. The traveler liked the neighbor's labor "
        "toward evening, and the gray theater was honored.",
        *MENDED[1:3],
        "The end came towards night, in the gray harbor.",
    ]
    assert measure(original)["spelling"] == measure(level)["spelling"] == "en-US"
    # it is a printing from the other side no longer
    assert not original.warnings.filter(code="spelling_source").exists()
    # both stand as they stood, on what was paid for
    assert (original.status, level.status) == (Edition.Status.PUBLISHED,) * 2
    assert judged_as_it_stands(level)
    assert adaptation_blocker(level) == ""
    assert [row["descriptions"] for row in public_chapters(level)] == said
    assert AIRun.objects.count() == paid
    assert not PipelineRun.objects.filter(status__in=("queued", "running")).exists()
    rows = inherited_pairs(original, level)
    served = original.artifacts.filter(kind="sentence_alignment", is_current=True)
    assert set(served.values_list("input_hash", flat=True)) == {pair_hash(*pair) for pair in rows}
    assert counts["sentence links carried"] == len(rows)
    # an open finding quotes both texts as they now are
    finding.refresh_from_db()
    assert finding.status == TextQualityFinding.Status.OPEN
    assert finding.evidence == {
        "source_quote": "honored the gray theater",
        "adapted_quote": "the gray theater",
    }
    # the printer's words are kept with the reason they went
    archived = original.pipeline_runs.get(summary__has_key="blocks_edited").summary
    assert archived["reason"] == "spelling"
    assert ["c1.p2", PRINTING[0][1][1]] in archived["blocks_edited"]


def test_only_a_printing_from_the_other_side_is_ever_respelled(book, capsys):
    original, level = book
    author = _texts(original)

    # spelled as its author wrote
    original.work.original_variety = "en-US"
    original.work.save(update_fields=["original_variety"])
    with pytest.raises(ValueError, match="not clearly spelled the other way"):
        mend([original], apply=True, printing=True)

    # a book that spells both ways is what it is, whoever wrote it
    ContentBlock.objects.filter(edition=original, block_id="c1.p1").update(text=PRINTING[0][1][0])
    assert measure(original)["spelling"] == "mixed"
    with pytest.raises(ValueError, match="not clearly spelled the other way"):
        mend([original], apply=True, printing=True)
    call_command("mend_spelling", "--original", original.slug, "--apply")

    assert "judged-en: left as it was: judged-en is not clearly spelled the other way" in (
        capsys.readouterr().out
    )
    assert _texts(original) == [PRINTING[0][1][0], *author[1:]]
    # and a level is not an original
    with pytest.raises(CommandError, match="judged-en-b1 is not an original"):
        call_command("mend_spelling", "--original", level.slug)


def test_the_command_names_a_printing_and_touches_no_other_book(printing, capsys):
    original, level = printing
    other = _edition("roman", ["Le salon gris."] * 3, language="fr")
    _edition(
        "roman-en",
        [BRITISH, BRITISH, AMERICAN, AMERICAN],
        work=other.work,
        edition_type=Edition.EditionType.MACHINE_TRANSLATION,
        source_edition=other,
    )
    before = _texts(original)

    call_command("mend_spelling", "--original", original.slug)

    out = capsys.readouterr().out
    assert "judged-en: to American, 19 words in 4 paragraphs" in out
    assert "judged-en-b1: to American, 20 words in 4 paragraphs" in out
    assert "roman" not in out
    assert "2 editions would be respelled, 0 books left as they were" in out
    assert _texts(original) == before
    assert original.warnings.filter(code="spelling_source", resolved_at=None).exists()


GERMAN = (
    (
        "I",
        [
            "Ere wußte, daß der Fluß naß war. Jedesmal muß er irgend etwas sagen, und sie mußte "
            "lachen, weil er gewiß nicht wußte, daß sie es wußte.",
            "Das Schloß war groß, und der Kuß war süß.",
        ],
    ),
    (
        "II",
        [
            "Ere schwieg. Heute abend floß das Wasser um so schneller. Das Floß blieb an der "
            "Straße, bis man den Paß und das Faß fand.",
            "Das Ende kam im voraus, und er vergaß den Haß.",
        ],
    ),
)
# what a model made of it: its own sentences half in today's spelling, the author's kept
GERMAN_LEVEL = (
    (
        "I",
        [
            "Ere wusste, daß der Fluß nass war. Er muß jedesmal etwas sagen, und sie mußte "
            "lachen, weil er gewiß nichts wußte.",
            GERMAN[0][1][1],
        ],
    ),
    (
        "II",
        [
            "Ere schwieg. Heute abend floß das Wasser schneller. Das Floß blieb an der Straße, "
            "bis man den Paß und das Faß fand, wie sie wußte.",
            GERMAN[1][1][1],
        ],
    ),
)
GERMAN_TODAY = [
    "Ere wusste, dass der Fluss nass war. Jedes Mal muss er irgendetwas sagen, und sie musste "
    "lachen, weil er gewiss nicht wusste, dass sie es wusste.",
    "Das Schloss war groß, und der Kuss war süß.",
    "Ere schwieg. Heute Abend floss das Wasser umso schneller. Das Floß blieb an der Straße, "
    "bis man den Pass und das Fass fand.",
    "Das Ende kam im Voraus, und er vergaß den Hass.",
]


@pytest.fixture
def german(edition, settings, monkeypatch):  # noqa: F811
    """A German book printed before 1996 and a level of it that mixes the two spellings.

    Ere is somebody's name there: the judges of these tests quote the word."""

    original, level = _book(edition, settings, monkeypatch, GERMAN, GERMAN_LEVEL, "de")
    assert measure(original)["spelling"] == "de-1901"
    assert measure(level)["spelling"] == "mixed"
    assert original.warnings.filter(code="spelling_source", resolved_at=None).exists()
    return original, level


def test_a_german_original_goes_to_todays_spelling_and_its_level_follows(german):
    original, level = german
    paid = AIRun.objects.count()

    mends, counts = mend([original], apply=True, printing=True)

    assert [(one.edition.slug, one.spelling, one.words) for one in mends] == [
        (original.slug, "de-1996", 21),
        (level.slug, "de-1996", 16),
    ]
    original.refresh_from_db()
    level.refresh_from_db()
    # spelling and nothing else: a word that is two today, two that are one, a capital the
    # reform gave a noun; the raft keeps its ß and so does every long vowel
    assert _texts(original) == GERMAN_TODAY
    # the paragraphs the level kept as the author wrote them follow the author's
    assert _texts(level) == [
        "Ere wusste, dass der Fluss nass war. Er muss jedes Mal etwas sagen, und sie musste "
        "lachen, weil er gewiss nichts wusste.",
        GERMAN_TODAY[1],
        "Ere schwieg. Heute Abend floss das Wasser schneller. Das Floß blieb an der Straße, bis "
        "man den Pass und das Fass fand, wie sie wusste.",
        GERMAN_TODAY[3],
    ]
    assert measure(original)["spelling"] == measure(level)["spelling"] == "de-1996"
    # the import warning is answered, and the reader is told of the original and not of
    # the level
    assert not original.warnings.filter(code="spelling_source").exists()
    assert spelling_updated(original) and not spelling_updated(level)
    # both stand as they stood (the mend refuses anything else), on what was paid for
    assert (original.status, level.status) == (Edition.Status.PUBLISHED,) * 2
    assert AIRun.objects.count() == paid
    assert counts["sentence links carried"] == len(inherited_pairs(original, level))
    # the sentences moved with the words that grew and shrank
    assert _read(original.blocks.get(block_id="c1.p1"))[1].startswith("Jedes Mal muss er")

    back, _ = mend([original], apply=True, undo=True)

    assert {one.edition.slug for one in back} == {original.slug, level.slug}
    assert _texts(original) == [text for _, texts in GERMAN for text in texts]
    assert _texts(level) == [text for _, texts in GERMAN_LEVEL for text in texts]
    original.refresh_from_db()
    assert not spelling_updated(original)


def test_a_german_text_of_ours_is_held_to_todays_spelling_by_itself(german):
    original, level = german

    assert held_to(level) == "de-1996"
    mends, _ = mend([level], apply=True)

    # without its original: the author's paragraphs in it are respelled as well, and the
    # original is as it was printed until it is named
    assert [(one.edition.slug, one.words) for one in mends] == [(level.slug, 16)]
    assert _texts(level)[1] == GERMAN_TODAY[1]
    assert _texts(original) == [text for _, texts in GERMAN for text in texts]
    assert original.warnings.filter(code="spelling_source", resolved_at=None).exists()


def test_a_translation_of_a_german_book_is_not_its_spellings(german):
    original, _ = german
    english = Edition.objects.create(
        work=original.work,
        slug="judged-en-parallel",
        language="en",
        edition_type=Edition.EditionType.MACHINE_TRANSLATION,
        source_edition=original,
        source_sha256="c" * 64,
    )
    # it spells both ways, which a pass over the English texts would mend
    for block in original.blocks.select_related("chapter"):
        chapter, _ = Chapter.objects.get_or_create(
            edition=english, sequence=block.chapter.sequence, title=block.chapter.title
        )
        ContentBlock.objects.create(
            edition=english,
            chapter=chapter,
            block_id=block.block_id,
            sequence=block.sequence,
            block_type="paragraph",
            text="He knew the colour of the river and the color of the harbour.",
            align_group=block.align_group,
        )

    mends, _ = mend([original], apply=False, printing=True)

    assert {one.edition.slug for one in mends} == {original.slug, "judged-en-b1"}
