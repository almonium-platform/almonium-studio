"""What is not the author's leaves every edition; what was made from the rest stands as it was."""

import re
from uuid import uuid4

import pytest

from almonium_studio.alignment.offline_sentence_alignment import processor_version, text_digest
from almonium_studio.alignment.parallel_content import inherited_pairs, pair_hash
from almonium_studio.alignment.parallel_status import pair_status
from almonium_studio.catalog.models import (
    AIRun,
    Chapter,
    ContentBlock,
    Edition,
    EditionArtifact,
    GlossNote,
    PipelineRun,
)
from almonium_studio.dictionary import book_senses
from almonium_studio.levels.adaptation_quality import judged_as_it_stands
from almonium_studio.levels.adaptation_wording import wording_judges
from almonium_studio.processing.sentence_correspondence import VERSION
from almonium_studio.processing.text_edits import Edit
from almonium_studio.publishing import promotion
from almonium_studio.publishing.public_chapters import chapter_rows, public_chapters
from almonium_studio.sources.text_cleanup import Cleaning, Passage, clean
from almonium_studio.translations.metadata_translation import title_page_hash, translated_summaries
from almonium_studio.translations.translation_review import REVIEW_VERSION, review_plan
from tests.catalog.test_chapter_cut import MODEL, book  # noqa: F401
from tests.catalog.test_panel_analysis import edition  # noqa: F401

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def sentences_without_the_language_library(monkeypatch):
    """The build that checks a release has no spaCy; a new paragraph is cut at its full stops."""

    monkeypatch.setattr(
        "almonium_studio.sources.page_cleanup.split_sentences",
        lambda text, language: [
            part.strip() for part in re.findall(r"[^.!?]+[.!?]*", text) if part.strip()
        ],
    )


WORDS = {
    "Ere, el sombrero.": "The hat.",
    "Ere the author was born in Guadix.": "The author was born in Guadix.",
    "AL SEÑOR": "TO MR",
    "Ere, D. José.": "Mr José.",
    "Dedico esta obra.": "I dedicate this work.",
    "Ere, de cuándo sucedió la cosa.": "Of when the thing happened.",
    "Fin.": "The end.",
    "Ere, chusco, m., joker.": "Chusco, joker.",
}


@pytest.fixture
def family(book, settings):  # noqa: F811
    """The original and its level, and a reviewed, linked and described translation."""

    settings.SENTENCE_ALIGNMENT_MODEL = MODEL
    original, level = book
    translation = Edition.objects.create(
        work=original.work,
        slug="judged-uk-parallel",
        title="Капелюх",
        author="Judge",
        language="uk",
        cefr_level="C1",
        edition_type=Edition.EditionType.MACHINE_TRANSLATION,
        parallel_role=Edition.ParallelRole.PARALLEL,
        source_edition=original,
        source_sha256="c" * 64,
        status=Edition.Status.PUBLISHED,
    )
    for chapter in original.chapters.all():
        mirror = Chapter.objects.create(
            edition=translation, sequence=chapter.sequence, title=chapter.title
        )
        for block in chapter.blocks.all():
            text = WORDS[block.text]
            ContentBlock.objects.create(
                edition=translation,
                chapter=mirror,
                block_id=block.block_id,
                sequence=block.sequence,
                block_type=block.block_type,
                text=text,
                sentences=[{"id": f"{block.block_id}.s1", "start": 0, "end": len(text)}],
                align_group=block.align_group,
            )
    rows = inherited_pairs(original, translation)
    links = PipelineRun.objects.create(
        edition=original,
        stage="align",
        status="succeeded",
        idempotency_key="translation-links",
        input_hash=text_digest(rows),
        processor_version=processor_version(MODEL),
        summary={"secondary_id": str(translation.pk), "model": MODEL, "method": VERSION},
    )
    for left, right in rows:
        EditionArtifact.objects.create(
            edition=original,
            chapter=left.chapter,
            kind="sentence_alignment",
            input_hash=pair_hash(left, right),
            processor_version=links.processor_version,
            pipeline_run=links,
            payload={"groups": [{"primary": [0], "secondary": [0], "certain": True}]},
        )
    PipelineRun.objects.create(
        edition=translation,
        stage="translate_metadata",
        status="succeeded",
        idempotency_key="title-page",
        summary={"title_page_hash": title_page_hash(translation)},
    )
    own = {chapter.sequence: chapter for chapter in translation.chapters.all()}
    from almonium_studio.levels.adaptation import digest

    for row in chapter_rows(original):
        EditionArtifact.objects.create(
            edition=translation,
            chapter=own[row["sequence"]],
            kind="chapter_summary_translation",
            processor_version="metadata-translation-v1",
            input_hash=digest(row["id"]),
            payload={
                "source_chapter_id": row["id"],
                "language": translation.language,
                "complete": True,
                "chapter_hash": row["chapter_hash"],
                "analysis_spec_hash": row["analysis_spec_hash"],
                "source_descriptions_hash": digest(row["descriptions"]),
                "descriptions": [f"Розділ {row['sequence']}."],
            },
        )
    from almonium_studio.translations import metadata_translation

    translation.artifacts.filter(kind="chapter_summary_translation").update(
        processor_version=metadata_translation.VERSION
    )
    plan = review_plan(translation)
    PipelineRun.objects.create(
        edition=translation,
        stage="translate",
        status="succeeded",
        processor_version=REVIEW_VERSION,
        input_hash=plan["hash"],
        idempotency_key=f"review:{plan['hash']}",
    )
    return original, level, translation


def _described(one):
    return [
        (row["title"], row["analysisStatus"], row["descriptions"]) for row in public_chapters(one)
    ]


def test_a_foreign_paragraph_and_a_foreign_chapter_leave_the_translation_too(family):
    original, level, translation = family
    paid = AIRun.objects.count()
    before = {row[0]: row for row in _described(translation)}
    assert before["I"][2] == ["Розділ 3."]

    clean(original, Cleaning(reason="test", remove={"c1.p1", "c4.p1"}), apply=True)

    for one in family:
        one.refresh_from_db()
        assert [
            (chapter.sequence, [block.block_id for block in chapter.blocks.all()])
            for chapter in one.chapters.all()
        ] == [(0, ["c0.p1"]), (1, ["c1.p2"]), (2, ["c2.p1", "c2.p2"]), (3, ["c3.p1", "c3.p2"])]
        assert one.status == Edition.Status.PUBLISHED
    # the same descriptions, one number up, and nothing to pay for
    assert _described(translation) == [
        before[title] for title in ("El sombrero", "INTRODUCTION", "D. JOSÉ", "I")
    ]
    assert judged_as_it_stands(level) and judged_as_it_stands(original)
    assert len(translated_summaries(translation)) == 4
    for other in (level, translation):
        assert pair_status(original, other)["state"] == "current"
    review = translation.pipeline_runs.get(processor_version=REVIEW_VERSION)
    assert review.input_hash == review_plan(translation)["hash"]
    assert review.input_hash in review.idempotency_key
    assert AIRun.objects.count() == paid
    assert not PipelineRun.objects.filter(status__in=("queued", "running")).exists()


def test_a_mark_inside_a_sentence_goes_and_its_readings_links_and_glosses_stay(family, settings):
    from almonium_studio.extras.glosses import text_hash

    settings.DIFFICULTY_JUDGES = "claude-code:claude-opus-5-5,codex:gpt-6.1-sol"

    original, level, translation = family
    block = original.blocks.get(block_id="c3.p1")
    note = GlossNote.objects.create(
        edition=original,
        chapter=block.chapter,
        block=block,
        source_text_hash=text_hash(block.text),
        start_offset=block.text.index("sucedió"),
        end_offset=block.text.index("sucedió") + 7,
        quote="sucedió",
        body="happened",
        status="approved",
    )
    judged = wording_judges(level)
    edits = {
        one.blocks.get(block_id="c3.p1").pk: [Edit(0, 5 if one != translation else 3)]
        for one in family
    }

    counts = clean(original, Cleaning(reason="test", edits=edits), apply=True)

    assert counts["paragraphs edited"] == 3
    assert original.blocks.get(block_id="c3.p1").text == "de cuándo sucedió la cosa."
    assert translation.blocks.get(block_id="c3.p1").sentences == [
        {"id": "c3.p1.s1", "start": 0, "end": 24}
    ]
    for other in (level, translation):
        assert pair_status(original, other)["state"] == "current"
    note.refresh_from_db()
    fresh = original.blocks.get(block_id="c3.p1")
    assert fresh.text[note.start_offset : note.end_offset] == "sucedió"
    assert note.source_text_hash == text_hash(fresh.text)
    assert wording_judges(level) == judged != {}
    archived = original.pipeline_runs.get(summary__reason="test").summary
    assert archived["blocks_edited"] == [["c3.p1", "Ere, de cuándo sucedió la cosa."]]
    review = translation.pipeline_runs.get(processor_version=REVIEW_VERSION)
    assert review.input_hash == review_plan(translation)["hash"]


def test_the_floor_stands_after_the_readings_and_audit_have_both_moved(family, settings):
    from almonium_studio.levels.fidelity_audit import queue_edition_audit, run_edition_audit
    from tests.catalog.test_adaptation_floor import Auditor

    settings.OPENAI_API_KEY = "fake"
    original, level, translation = family
    run = queue_edition_audit(level.pk)
    run_edition_audit(run.id, provider=Auditor())
    original.work.refresh_from_db()
    assert original.work.adapts_to == "B1"
    edits = {
        one.blocks.get(block_id="c3.p1").pk: [Edit(0, 5 if one != translation else 3)]
        for one in family
    }
    clean(original, Cleaning(reason="test", edits=edits), apply=True)
    original.work.refresh_from_db()
    assert original.work.adapts_to == "B1"
    assert original.work.adaptation_evidence["levels"]["B1"]["fidelity_run_id"] == str(run.id)


def test_a_corrected_word_does_not_buy_the_books_guide_again(family):
    from almonium_studio.extras import book_summaries

    original, _, _ = family
    before = book_summaries.stamps([original])[original.pk][0]
    written = PipelineRun.objects.create(
        edition=original,
        stage=book_summaries.STAGE,
        processor_version=book_summaries.VERSION,
        idempotency_key=f"{original.pk}:{book_summaries.VERSION}:{before}",
        input_hash=before,
        status=PipelineRun.Status.SUCCEEDED,
    )
    guide = EditionArtifact.objects.create(
        edition=original,
        kind=EditionArtifact.Kind.BOOK_SUMMARY,
        processor_version=book_summaries.VERSION,
        input_hash=before,
        pipeline_run=written,
        payload={"chapters": []},
        is_current=True,
    )
    block = original.blocks.get(block_id="c3.p1")
    place = block.text.index("sucedió")

    counts = clean(
        original,
        Cleaning(reason="misprint", edits={block.pk: [Edit(place, place + 7, "ocurrió")]}),
        apply=True,
    )

    after = book_summaries.stamps([original])[original.pk][0]
    guide.refresh_from_db()
    written.refresh_from_db()
    assert counts["guides carried"] == 1
    assert before != after == guide.input_hash == written.input_hash

    # a passage that leaves the book is another matter: the guide is written for what is left
    clean(original, Cleaning(reason="test", remove={"c3.p1"}), apply=True)
    guide.refresh_from_db()
    assert guide.input_hash == after != book_summaries.stamps([original])[original.pk][0]


def test_a_word_is_corrected_in_a_book_with_a_first_chapter_at_a_level(family):
    original, level, _ = family
    first = level.chapters.order_by("sequence").first()
    level.chapters.exclude(pk=first.pk).delete()
    block = original.blocks.get(block_id="c3.p1")
    place = block.text.index("sucedió")
    correction = Cleaning(reason="misprint", edits={block.pk: [Edit(place, place + 7, "ocurrió")]})

    # a level that lacks chapters and is no first chapter is a book cut short
    with pytest.raises(ValueError, match="does not mirror"):
        clean(original, correction, apply=True)

    Edition.objects.filter(pk=level.pk).update(sample=True)
    counts = clean(original, correction, apply=True)

    block.refresh_from_db()
    assert counts["paragraphs edited"] == 1 and "ocurrió" in block.text
    assert list(level.chapters.values_list("pk", flat=True)) == [first.pk]

    # a paragraph that leaves the book is not a corrected word
    with pytest.raises(ValueError, match="does not mirror"):
        clean(original, Cleaning(reason="test", remove={"c3.p1"}), apply=True)


def test_a_light_copy_is_cleaned_with_what_it_carries(family):
    original, level, translation = family
    senses = {
        str(chapter.pk): {
            "fingerprint": book_senses.fingerprint(chapter, book_senses.blocks(chapter)),
            "blocks": {
                block.block_id: [{"parts": [[5, 7]], "senseId": str(uuid4())}]
                for block in chapter.blocks.all()
                if len(block.text) > 8
            },
        }
        for chapter in original.chapters.all()
    }
    cast = [{"updates": [{"chapter": 1, "name": "A"}, {"chapter": 3, "name": "Lucas"}]}]
    for one in family:
        data = promotion.reader_copy.supplements(one)
        if one == original:
            data.update(book_senses=senses, character_cast=cast)
        Edition.objects.filter(pk=one.pk).update(reader_supplements=data)
    before = {row[0]: row for row in _described(Edition.objects.get(pk=translation.pk))}
    spans = book_senses.reader_spans(Edition.objects.get(pk=original.pk))

    edits = {original.blocks.get(block_id="c3.p1").pk: [Edit(0, 5)]}
    clean(
        Edition.objects.get(pk=original.pk),
        Cleaning(reason="test", chapters={1}, remove={"c1.p1", "c1.p2"}, edits=edits),
        apply=True,
    )

    fresh = Edition.objects.get(pk=original.pk)
    assert [row["sequence"] for row in chapter_rows(fresh)] == [0, 1, 2, 3]
    assert _described(Edition.objects.get(pk=translation.pk)) == [
        before[title] for title in ("El sombrero", "D. JOSÉ", "I", "VOCABULARY")
    ]
    now = book_senses.reader_spans(fresh)
    assert now["c2.p1"] == spans["c2.p1"]
    assert [(s["start"], s["end"]) for s in now["c3.p1"]] == [(0, 2)]
    # its words are counted anew where it is served
    assert not PipelineRun.objects.filter(status="queued").exists()
    PipelineRun.objects.create(edition=fresh, stage="lexical", idempotency_key="count")
    assert Edition.objects.get(pk=original.pk).reader_supplements is not None
    assert [
        [update["chapter"] for update in card["updates"]]
        for card in fresh.reader_supplements["character_cast"]
    ] == [[1, 2]]


def test_a_clean_up_that_would_cost_a_reader_something_is_refused(family, monkeypatch):
    original, level, translation = family
    monkeypatch.setattr(
        "almonium_studio.sources.text_cleanup._Edition._carry_readings", lambda *_: None
    )
    # a chapter whose own words change and whose level is not carried is out of date
    with pytest.raises(ValueError, match="chapter 1 would read"):
        clean(original, Cleaning(reason="test", remove={"c1.p1"}), apply=True)
    assert original.blocks.filter(block_id="c1.p1").exists()
    # the chapters behind one that goes are told nothing new: their words are what was read
    clean(original, Cleaning(reason="test", chapters={0}, remove={"c0.p1"}), apply=True)
    assert original.chapters.count() == 4


def test_a_chapter_whose_reading_broke_off_does_not_hold_up_the_clean_up(family, monkeypatch):
    # 26 December 2026: eleven books were refused their source check over "failed" and "stale"
    original, *_ = family
    told = iter(["failed", "stale"])
    kept = {str(pk) for pk in original.chapters.values_list("pk", flat=True)}

    def view(told_of):
        if told_of.pk != original.pk:
            return {}
        return dict.fromkeys(kept, (next(told), None, ()))

    monkeypatch.setattr("almonium_studio.sources.text_cleanup._reader_view", view)
    clean(original, Cleaning(reason="test", remove={"c1.p1"}), apply=True)
    assert not original.blocks.filter(block_id="c1.p1").exists()


def test_a_book_at_work_or_all_foreign_is_left_alone(family):
    original, level, _ = family
    every = set(original.blocks.values_list("block_id", flat=True))
    with pytest.raises(ValueError, match="Nothing would be left"):
        clean(original, Cleaning(reason="test", remove=every), apply=True)
    PipelineRun.objects.create(edition=level, stage="adapt", status="running", idempotency_key="x")
    with pytest.raises(ValueError, match="already running"):
        clean(original, Cleaning(reason="test", remove={"c4.p1"}), apply=True)


def test_marks_go_from_every_edition_and_the_letter_in_the_picture_comes_back(family):  # noqa: F811
    from almonium_studio.sources.source_marks import marks

    original, level, translation = family
    story = original.chapters.get(blocks__text="Ere, de cuándo sucedió la cosa.")
    opening = story.blocks.get(text="Ere, de cuándo sucedió la cosa.")
    for one, text in ((original, "uándo _sucedió_"), (level, "uándo _sucedió_")):
        for block in one.blocks.filter(block_id=opening.block_id):
            block.text, block.sentences = text, []
            block.save()
    translation.blocks.filter(block_id=opening.block_id).update(text="Of when it hap\u00adpened.")
    for block in story.blocks.filter(sequence__gte=opening.sequence).order_by("-sequence"):
        ContentBlock.objects.filter(pk=block.pk).update(sequence=block.sequence + 1)
    picture = ContentBlock.objects.create(
        edition=original,
        chapter=story,
        block_id="c9.i1",
        sequence=opening.sequence,
        block_type="image",
        attributes={"alt": "C"},
    )
    cleaning = marks(original)

    assert cleaning.remove == {picture.block_id}
    from almonium_studio.processing.text_edits import applied

    said = {
        block.edition_id: applied(block.text, sorted(cleaning.edits[block.pk]))
        for block in ContentBlock.objects.filter(block_id=opening.block_id)
        if block.pk in cleaning.edits
    }
    assert said == {
        original.pk: "Cuándo sucedió",
        level.pk: "Cuándo sucedió",
        translation.pk: "Of when it happened.",
    }


def _new(family, *texts, kind="paragraph"):
    """New passages, each given as its words in the (original, level, translation)."""

    return [
        Passage({one.pk: text for one, text in zip(family, words, strict=True)}, kind)
        for words in texts
    ]


def test_a_paragraph_the_file_lacks_goes_into_every_edition_and_the_editors_read_it(
    family,
    django_capture_on_commit_callbacks,
    monkeypatch,
):
    from almonium_studio.translations import tasks as translations_tasks

    original, level, translation = family
    read, linked = [], []
    monkeypatch.setattr(
        translations_tasks.review_edition_translation, "delay", lambda *a: read.append(a)
    )
    monkeypatch.setattr(
        "almonium_studio.sources.text_cleanup._link_again", lambda source: linked.append(source.pk)
    )
    monkeypatch.setattr("celery.canvas._chain.apply_async", lambda self: None)
    before = {one.pk: _described(one) for one in family}
    standing = judged_as_it_stands(level)
    paid = AIRun.objects.count()

    with django_capture_on_commit_callbacks(execute=True):
        counts = clean(
            original,
            Cleaning(
                reason="missing in the file",
                inserts=[
                    (
                        "c2.p1",
                        _new(
                            family,
                            ("Falta uno. Y otro.", "Falta uno.", "One is missing."),
                            ("Falta dos.", "Falta dos.", "Two is missing."),
                        ),
                    )
                ],
            ),
            apply=True,
        )

    assert counts["paragraphs put in"] == 2
    placed = {
        one.pk: list(
            one.blocks.filter(chapter__sequence=2)
            .order_by("sequence")
            .values_list("block_id", "sequence", "text")
        )
        for one in family
    }
    assert placed[original.pk] == [
        ("c2.p1", 1, "Ere, D. José."),
        ("c2.p3", 2, "Falta uno. Y otro."),
        ("c2.p4", 3, "Falta dos."),
        ("c2.p2", 4, "Dedico esta obra."),
    ]
    assert [text for *_, text in placed[translation.pk]] == [
        "Mr José.",
        "One is missing.",
        "Two is missing.",
        "I dedicate this work.",
    ]
    # one paragraph in every edition: the same name, the same place in the family
    assert len({one.blocks.get(block_id="c2.p3").align_group for one in family}) == 1
    assert original.blocks.get(block_id="c2.p3").sentences == [
        {"id": "c2.p3.s1", "start": 0, "end": 10},
        {"id": "c2.p3.s2", "start": 11, "end": 18},
    ]
    # what was made from the rest stands
    assert {one.pk: _described(one) for one in family} == before
    assert judged_as_it_stands(level) == standing
    review = translation.pipeline_runs.get(processor_version=REVIEW_VERSION)
    assert review.input_hash == review_plan(translation)["hash"]
    status = pair_status(original, translation)
    assert status["state"] == "stale" and status["total"] - status["current"] == 2
    # nobody has read the new ones: the editors are asked, for that chapter only
    assert read == [(str(translation.pk), [2])] and linked == [original.pk]
    assert AIRun.objects.count() == paid
    kept = translation.pipeline_runs.get(summary__reason="missing in the file").summary
    assert kept["blocks_inserted"] == [
        ["c2.p1", "c2.p3", "One is missing."],
        ["c2.p1", "c2.p4", "Two is missing."],
    ]


def test_an_answer_about_a_chapter_does_not_speak_for_the_paragraph_put_into_it(family):
    from almonium_studio.catalog.models import ModelConfiguration, PromptTemplate

    original, _, translation = family
    model = ModelConfiguration.objects.create(
        name="editor", provider="test", model="editor", purpose="review"
    )
    prompt = PromptTemplate.objects.create(
        name="editor", version=1, purpose="review", system_prompt="s", user_template="u"
    )
    answers = {
        window["data"]["chapter_sequence"]: AIRun.objects.create(
            edition=translation,
            model_configuration=model,
            prompt_template=prompt,
            status="succeeded",
            input_hash=window["hash"],
        )
        for window in review_plan(translation)["windows"]
    }

    clean(
        original,
        Cleaning(
            reason="missing in the file",
            inserts=[("c2.p1", _new(family, ("Falta uno.", "Falta uno.", "One is missing.")))],
        ),
        apply=True,
    )

    now = {
        window["data"]["chapter_sequence"]: window["hash"]
        for window in review_plan(translation)["windows"]
    }
    for chapter, answer in answers.items():
        answer.refresh_from_db()
        assert (answer.input_hash == now[chapter]) is (chapter != 2)


def test_a_song_goes_in_as_a_song_and_a_light_copy_gets_its_words_too(
    family, django_capture_on_commit_callbacks, monkeypatch
):
    from almonium_studio.translations import tasks as translations_tasks

    original, level, translation = family
    picture = original.blocks.get(block_id="c2.p2")
    ContentBlock.objects.filter(pk=picture.pk).update(sequence=9)
    ContentBlock.objects.create(
        edition=original,
        chapter=picture.chapter,
        block_id="c2.sep7",
        sequence=2,
        block_type="separator",
    )
    supplements = {
        "provisional_level": False,
        "chapters": [
            {"id": str(chapter.pk), "sequence": chapter.sequence, "title": chapter.title}
            for chapter in translation.chapters.all()
        ],
    }
    Edition.objects.filter(pk=translation.pk).update(reader_supplements=supplements)
    read = []
    monkeypatch.setattr(
        translations_tasks.review_edition_translation, "delay", lambda *a: read.append(a)
    )
    monkeypatch.setattr("almonium_studio.sources.text_cleanup._link_again", lambda source: None)
    monkeypatch.setattr("celery.canvas._chain.apply_async", lambda self: None)
    standing = judged_as_it_stands(level)
    song = (
        "Mi sombrero\ntiene tres picos.",
        "Mi sombrero\ntiene tres picos.",
        "My hat\nhas three.",
    )

    with django_capture_on_commit_callbacks(execute=True):
        clean(
            original,
            Cleaning(
                reason="lost at import",
                inserts=[("c2.sep7", _new(family, song, kind="verse_stanza"))],
            ),
            apply=True,
        )

    for one, words in zip(family, song, strict=True):
        block = one.blocks.get(block_id="c2.vs8")  # after the last number of the chapter
        assert (block.block_type, block.text) == ("verse_stanza", words)
        assert block.attributes == {"line_count": 2}
    order = [row.block_id for row in original.blocks.filter(chapter__sequence=2)]
    assert order == ["c2.p1", "c2.sep7", "c2.vs8", "c2.p2"]
    # a translation has no block for the separator: the song follows what stands before it
    order = [row.block_id for row in translation.blocks.filter(chapter__sequence=2)]
    assert order == ["c2.p1", "c2.vs8", "c2.p2"]
    assert judged_as_it_stands(level) == standing
    translation.refresh_from_db()
    assert translation.reader_supplements == supplements  # a light copy still, and not sent out
    assert not read


def test_a_line_put_into_a_stanza_is_counted_and_belongs_to_the_sentence_after_it(family):
    original, _, translation = family
    song = "Y pégale al niño.\n¡Ay!"
    ContentBlock.objects.filter(block_id="c2.p2", edition__in=family).update(
        block_type="verse_stanza",
        text=song,
        attributes={"line_count": 2},
        sentences=[
            {"id": "c2.p2.s1", "start": 0, "end": 17},
            {"id": "c2.p2.s2", "start": 18, "end": 22},
        ],
    )
    blocks = ContentBlock.objects.filter(block_id="c2.p2", edition__in=family)

    clean(
        original,
        Cleaning(reason="lost at import", edits={b.pk: [Edit(18, 18, "CORO.\n")] for b in blocks}),
        apply=True,
    )

    block = translation.blocks.get(block_id="c2.p2")
    assert block.text == "Y pégale al niño.\nCORO.\n¡Ay!"
    assert block.attributes == {"line_count": 3}
    assert [block.text[s["start"] : s["end"]] for s in block.sentences] == [
        "Y pégale al niño.",
        "CORO.\n¡Ay!",
    ]


def test_a_new_passage_needs_its_words_in_every_edition(family):
    original, level, translation = family
    whole = _new(family, ("Falta uno.", "Falta uno.", "One is missing."))
    for inserts, why in (
        ([("c2.p1", [Passage({original.pk: "Falta uno."})])], "every edition"),
        ([("c2.p1", [Passage({**whole[0].words, level.pk: " "})])], "every edition"),
        ([("c2.p1", [Passage(whole[0].words, "song")])], "kind of block"),
        ([("c9.p9", whole)], "a block that stays"),
        ([("c2.p1", whole), ("c2.p1", whole)], "given together"),
    ):
        with pytest.raises(ValueError, match=why):
            clean(original, Cleaning(reason="test", inserts=inserts), apply=True)
    chapter = translation.chapters.get(sequence=2)
    Edition.objects.filter(pk=translation.pk).update(
        reader_supplements={
            "chapters": [],
            "book_senses": {str(chapter.pk): {"fingerprint": "f", "blocks": {}}},
        }
    )
    with pytest.raises(ValueError, match="their meanings"):
        clean(original, Cleaning(reason="test", inserts=[("c2.p1", whole)]), apply=True)


@pytest.mark.parametrize("light", [False, True])
def test_a_preface_opens_a_chapter_before_the_first_in_every_edition(family, light, monkeypatch):
    from almonium_studio.translations import tasks as translations_tasks
    from almonium_studio.translations import translation_cefr

    original, level, translation = family
    monkeypatch.setattr("almonium_studio.sources.text_cleanup._link_again", lambda source: None)
    read = []
    monkeypatch.setattr(
        translations_tasks.review_edition_translation, "delay", lambda *a: read.append(a)
    )
    rows = translation_cefr.chapters(translation)
    judges = [{"model": "reader"}]
    key = translation_cefr.fingerprint(rows, judges)
    run = PipelineRun.objects.create(
        edition=translation,
        stage="chapter_analysis",
        status="succeeded",
        processor_version=translation_cefr.VERSION,
        input_hash=key,
        idempotency_key=f"level:{key}",
        summary={"judges": judges},
    )
    EditionArtifact.objects.create(
        edition=translation,
        kind="difficulty",
        processor_version=translation_cefr.VERSION,
        input_hash=key,
        pipeline_run=run,
        payload={"chapters": {str(n): {"cefr_estimate": f"B{1 + n % 2}"} for n, _ in rows}},
    )
    if light:
        for one in family:
            Edition.objects.filter(pk=one.pk).update(
                reader_supplements=promotion.reader_copy.supplements(one)
            )
        original, level, translation = family = [Edition.objects.get(pk=one.pk) for one in family]
    before = {one.pk: public_chapters(one) for one in family}
    paid = AIRun.objects.count()
    standing = judged_as_it_stands(level)

    counts = clean(
        original,
        Cleaning(
            reason="the author's preface",
            opening=[
                *_new(family, ("PRÓLOGO", "PRÓLOGO", "PREFACE"), kind="heading"),
                *_new(family, ("Escribí esto.", "Escribí esto.", "I wrote this.")),
            ],
        ),
        apply=True,
    )

    assert counts["chapters opened"] == 1 and AIRun.objects.count() == paid
    for one in family:
        one = Edition.objects.get(pk=one.pk)
        new, *rest = public_chapters(one)
        first = before[one.pk][0]["sequence"]
        assert (new["sequence"], new["cefrEstimate"], new["descriptions"]) == (first, None, [])
        assert new["title"] == ("PREFACE" if one.pk == translation.pk else "PRÓLOGO")
        # every chapter has what it had, and is one further on
        assert rest == [{**row, "sequence": row["sequence"] + 1} for row in before[one.pk]]
        chapter = one.chapters.get(sequence=first)
        assert chapter.analysis_role == Chapter.AnalysisRole.FRONT
        names = list(chapter.blocks.order_by("sequence").values_list("block_id", flat=True))
        assert len(names) == 2 and not set(names) & {
            f"c{n}.{kind}" for n in range(5) for kind in ("h1", "p2")
        }
    if not light:
        # nobody has read the preface, and no level is held to it
        assert judged_as_it_stands(level) == standing
        saved = translation_cefr.current(translation)
        now = translation_cefr.chapters(translation)
        assert saved.input_hash == translation_cefr.fingerprint(now, judges)


def test_a_new_first_chapter_begins_with_its_heading(family):
    with pytest.raises(ValueError, match="begins with its heading"):
        clean(
            family[0],
            Cleaning(reason="x", opening=_new(family, ("Escribí.", "Escribí.", "I wrote."))),
            apply=True,
        )
