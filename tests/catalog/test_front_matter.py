"""Chapter roles are read off the titles at ingest; nobody tags front matter by hand."""

from __future__ import annotations

import uuid

import pytest

from almonium_studio.catalog.front_matter import (
    Story,
    _is_numbered,
    chapter_roles,
    prose_words,
    remark,
)
from almonium_studio.catalog.models import (
    AIRun,
    Chapter,
    ContentBlock,
    Edition,
    EditionArtifact,
    PipelineRun,
    Work,
)
from almonium_studio.difficulty.chapter_projections import (
    BOOK_VERSION,
    DIFFICULTY_VERSION,
    _book_projection,
)
from almonium_studio.models import (
    BlockType,
    BookArtifact,
    EditionMetadata,
    SourceMetadata,
)
from almonium_studio.models import (
    ContentBlock as ArtifactBlock,
)
from almonium_studio.sources.intake import persist_artifact

pytestmark = pytest.mark.django_db


def test_untitled_leading_chapters_and_a_preface_are_front_matter():
    # Alice: a title page and the dedication poem before Chapter I
    assert chapter_roles(["", "", "CHAPTER I. Down the Rabbit-Hole", "CHAPTER II."]) == [
        "front",
        "front",
        "body",
        "body",
    ]
    # Bleak House: the preface too
    assert chapter_roles(["", "", "PREFACE.", "CHAPTER I. IN CHANCERY.", "CHAPTER II."]) == [
        "front",
        "front",
        "front",
        "body",
        "body",
    ]
    # Frankenstein: Shelley's introduction and preface, then the letters
    assert chapter_roles(["INTRODUCTION.", "PREFACE.", "LETTER I.", "CHAPTER I."]) == [
        "front",
        "front",
        "body",
        "body",
    ]


def test_a_numbered_chapter_is_the_story_whatever_it_is_called():
    # The Time Machine: Wells calls his first chapter "Introduction"; the epilogue is the
    # story's, the notes after it are back matter
    titles = ["", "", "", "I INTRODUCTION", "II", "XV", "Epilogue", "NOTES"]
    assert chapter_roles(titles) == ["front"] * 3 + ["body"] * 4 + ["back"]


def test_titled_publisher_pages_before_the_first_numbered_chapter_are_front_matter():
    # Candide from Gutenberg: two title pages and the editor's preface, then CHAPITRE I
    titles = ["OEUVRES", "Préface de l’Éditeur", "CANDIDE,", "CHAPITRE I. Comment Candide fut"]
    assert chapter_roles(titles) == ["front", "front", "front", "body"]
    # a book whose chapters are titled, never numbered, keeps every titled chapter
    assert chapter_roles(["LE CRIME AU PÈRE BONIFACE", "ROSE", "LE PÈRE"]) == ["body"] * 3


def test_a_book_of_bare_numerals_or_without_titles_is_all_story():
    assert chapter_roles(["I", "II", "III"]) == ["body"] * 3
    assert chapter_roles(["", "", ""]) == ["body"] * 3
    # an untitled chapter inside the story is the story's
    assert chapter_roles(["CHAPTER I.", "", "CHAPTER III."]) == ["body"] * 3


def _edition(slug="roles"):
    work = Work.objects.create(slug=f"{slug}-work", title="Book", author="Ada")
    return Edition.objects.create(
        slug=slug,
        work=work,
        title="Book",
        author="Ada",
        language="en",
        edition_type="original",
        status=Edition.Status.PROCESSING,
    )


def _artifact(edition, chapters):
    blocks = []
    for number, heading in chapters:
        if heading:
            blocks.append(
                ArtifactBlock(
                    edition_slug=edition.slug,
                    block_id=f"c{number}.h1",
                    chapter=number,
                    seq=1,
                    type=BlockType.HEADING,
                    text=heading,
                )
            )
        blocks.append(
            ArtifactBlock(
                edition_slug=edition.slug,
                block_id=f"c{number}.p1",
                chapter=number,
                seq=2 if heading else 1,
                type=BlockType.PARAGRAPH,
                text=f"Text of chapter {number}.",
            )
        )
    return BookArtifact(
        processor_version="test",
        edition=EditionMetadata(
            edition_slug=edition.slug,
            work_slug=edition.work.slug,
            title=edition.title,
            author=edition.author,
            language=edition.language,
            source=SourceMetadata(format="tei", path="book.xml", sha256="a" * 64),
        ),
        blocks=blocks,
    )


def test_ingest_tags_the_chapters_from_their_titles():
    edition = _edition()
    run = PipelineRun.objects.create(
        edition=edition,
        stage=PipelineRun.Stage.INGEST,
        processor_version="test",
        input_hash="a" * 64,
        idempotency_key=f"{edition.slug}-{uuid.uuid4()}",
    )
    chapters = [(0, ""), (1, "PREFACE."), (2, "CHAPTER I."), (3, "NOTES")]
    persist_artifact(edition, _artifact(edition, chapters), run)

    roles = list(edition.chapters.order_by("sequence").values_list("analysis_role", flat=True))
    assert roles == ["front", "front", "body", "back"]


def _finished(ends=("c0.p1", "c2.p1"), marks=("front", "body", "back")):
    """A published original with a level and a translation, marked by its titles alone.

    Its first chapter is headed with the book's title, as Ethan Frome's is, and was taken for
    a title page; its last, "FIM", was taken for the story.
    """

    source = _edition("source")
    level = Edition.objects.create(
        slug="source-b1",
        work=source.work,
        title="Book",
        author="Ada",
        language="en",
        edition_type="adaptation",
        source_edition=source,
        cefr_level="B1",
    )
    translation = Edition.objects.create(
        slug="source-de",
        work=source.work,
        title="Buch",
        author="Ada",
        language="de",
        edition_type="machine_translation",
        parallel_role="parallel",
        source_edition=source,
    )
    for edition in (source, level, translation):
        for number, title in enumerate(["BOOK", "II", "FIM"]):
            chapter = Chapter.objects.create(
                edition=edition, sequence=number, title=title, analysis_role=marks[number]
            )
            ContentBlock.objects.create(
                edition=edition,
                chapter=chapter,
                block_id=f"c{number}.p1",
                sequence=1,
                block_type="paragraph",
                text=f"{edition.slug} says something in chapter {number}.",
            )
        Edition.objects.filter(pk=edition.pk).update(status=Edition.Status.PUBLISHED)
    if ends:
        PipelineRun.objects.create(
            edition=source,
            stage=PipelineRun.Stage.SOURCE_CHECK,
            status=PipelineRun.Status.SUCCEEDED,
            processor_version="test",
            input_hash="b" * 64,
            idempotency_key=f"check-{uuid.uuid4()}",
            summary={"story": {"start": ends[0], "end": ends[1]}},
        )
    return [Edition.objects.get(pk=edition.pk) for edition in (source, level, translation)]


def _read(edition, levels):
    """The readings of an earlier judge: no run of today's judges stands behind them."""

    run = PipelineRun.objects.create(
        edition=edition,
        stage=PipelineRun.Stage.CHAPTER_ANALYSIS,
        status=PipelineRun.Status.SUCCEEDED,
        processor_version="an earlier judge",
        input_hash="c" * 64,
        idempotency_key=f"read-{uuid.uuid4()}",
        summary={"spec": {}},
    )
    chapters = []
    for chapter, level in zip(edition.chapters.order_by("sequence"), levels, strict=True):
        payload = {
            "chapter_hash": str(chapter.pk),
            "complete": True,
            "cefr_estimate": level,
            "max_level": level,
            "whitespace_tokens_total": 10,
            "whitespace_tokens_analyzed": 10,
            "confidence_min": 0.9,
            "confidence_max": 0.9,
        }
        row = _artifact_row(edition, run, payload, DIFFICULTY_VERSION, chapter)
        chapters.append(
            {
                "id": str(chapter.pk),
                "role": chapter.analysis_role,
                "difficulty": payload,
                "difficulty_artifact_id": str(row.pk),
            }
        )
    roles = {row["id"]: row["role"] for row in chapters}
    book = _book_projection({"hash": "c" * 64}, roles, chapters)
    book["chapter_artifacts"] = [
        {key: row[key] for key in ("id", "role", "difficulty_artifact_id")} for row in chapters
    ]
    _artifact_row(edition, run, book, BOOK_VERSION, None)
    for one in (edition, *edition.derived_editions.filter(parallel_role="parallel")):
        Edition.objects.filter(pk=one.pk).update(
            cefr_level=book["cefr_estimate"], cefr_level_source="analysis"
        )
    return run


def _artifact_row(edition, run, payload, version, chapter):
    return EditionArtifact.objects.create(
        edition=edition,
        chapter=chapter,
        kind=EditionArtifact.Kind.DIFFICULTY,
        pipeline_run=run,
        input_hash=uuid.uuid4().hex,
        processor_version=version,
        payload=payload,
        is_current=True,
    )


def _marks(edition):
    return list(edition.chapters.order_by("sequence").values_list("analysis_role", flat=True))


def _book(edition):
    return edition.artifacts.get(chapter=None, is_current=True).payload


def test_a_finished_book_is_marked_by_where_its_story_was_found():
    source, level, translation = _finished(ends=("c0.p1", "c1.p1"), marks=("front", "body", "body"))
    _read(source, ["C1", "C1", "A2"])
    source.refresh_from_db()
    readings = set(source.artifacts.exclude(chapter=None).values_list("pk", "payload__max_level"))

    assert remark(source) == {0: ("front", "body"), 2: ("body", "back")}
    assert _marks(source) == ["front", "body", "body"]  # that was a preview

    remark(source, apply=True)

    for edition in (source, level, translation):
        assert _marks(edition) == ["body", "body", "back"]
        edition.refresh_from_db()
        assert edition.status == Edition.Status.PUBLISHED
    # the readings are the chapters' own; the book is reckoned again from the same ones
    assert (
        set(
            source.artifacts.exclude(chapter=None)
            .filter(is_current=True)
            .values_list("pk", "payload__max_level")
        )
        == readings
    )
    book = _book(source)
    assert (book["cefr_estimate"], book["complete"], book["chapters_total"]) == ("C1", True, 2)
    assert [row["role"] for row in book["chapter_artifacts"]] == ["body", "body", "back"]
    assert not AIRun.objects.exists()
    assert remark(source, apply=True) == {}


def test_a_mark_that_would_move_a_books_level_is_not_made():
    source, level, _ = _finished(ends=("c0.p1", "c1.p1"), marks=("front", "body", "body"))
    _read(source, ["C1", "B2", "B2"])
    source.refresh_from_db()
    assert source.cefr_level == "B2"

    with pytest.raises(ValueError, match="source: level would go from 'B2' to 'C1'"):
        remark(source, apply=True)

    assert _marks(source) == _marks(level) == ["front", "body", "body"]
    assert _book(source)["cefr_estimate"] == "B2"


def test_a_book_nobody_checked_is_marked_by_its_titles():
    source, *_ = _finished(ends=None, marks=("front", "body", "body"))

    assert remark(source, apply=True) == {2: ("body", "back")}


def test_the_ends_of_the_story_hold_when_the_chapters_are_cut_anew():
    story = Story("c1.p1", "c9.p4")

    assert story.roles({"c1.p1": 3, "c9.p4": 4}, [1, 2, 3, 4, 5]) == {
        1: "front",
        2: "front",
        3: "body",
        4: "body",
        5: "back",
    }
    assert story.roles({"c1.p1": 3}, [1, 2, 3]) is None


def test_a_first_chapter_headed_with_the_books_title_or_a_part_is_the_story():
    frome = ["ETHAN FROME", "I", "II"]
    bovary = ["", "PREMIÈRE PARTIE", "II", "III"]
    preface = ["AL LECTOR", "LA BARRACA", "II", "III"]
    contents = ["ETHAN FROME", "I", "II"]

    assert chapter_roles(frome, book_title="Ethan Frome", prose=[4259, 5000, 5000]) == ["body"] * 3
    assert chapter_roles(bovary, prose=[0, 3121, 900, 900]) == ["front", "body", "body", "body"]
    assert chapter_roles(preface, book_title="La barraca", prose=[1338, 3800, 900, 900]) == [
        "front",
        "body",
        "body",
        "body",
    ]
    # the same title over a title page, which holds no prose
    assert chapter_roles(contents, book_title="Ethan Frome", prose=[0, 5000, 5000])[0] == "front"
    assert prose_words(["A NOVEL", "BY THE AUTHOR", "word " * 30]) == 30


def test_the_portuguese_end_and_footnotes_close_a_book():
    assert chapter_roles(["I", "II", "FIM", "Footnotes."]) == ["body", "body", "back", "back"]
    assert chapter_roles(["O CORTICO", "I"], book_title="O Cortiço")[0] == "front"


def test_matter_pages_are_known_in_every_library_language():
    # the first hundred Gutenberg books of 2026-10-24: INDICE, TABLE DES MATIÈRES and Prólogo
    # pages counted as the story in twenty of them
    titles = ["INDICE", "I.", "II.", "NOTE"]
    assert chapter_roles(titles) == ["front", "body", "body", "back"]
    assert chapter_roles(["TABLE DES MATIÈRES", "Chapitre I", "Chapitre II"])[0] == "front"
    assert chapter_roles(["Prólogo", "Tratado primero", "Tratado segundo"])[0] == "front"
    assert chapter_roles(["INTRODUZIONE", "Capitolo I"])[0] == "front"
    assert chapter_roles(["Inhaltsverzeichnis", "Erstes Kapitel"])[0] == "front"
    assert chapter_roles(["ILLUSTRATIONS", "STAVE ONE.", "STAVE TWO."])[0] == "front"


def test_the_gutenberg_editions_note_and_the_title_page_are_front_matter():
    titles = [
        "There are several editions of this ebook in the Project Gutenberg collection.",
        "A Christmas Carol",
        "STAVE ONE.",
        "STAVE TWO.",
    ]
    assert chapter_roles(titles, book_title="A Christmas Carol in Prose") == [
        "front",
        "front",
        "body",
        "body",
    ]
    # without the book's title the title page cannot be told from a story chapter
    assert chapter_roles(titles)[1] == "body"
    # a story chapter that happens to share words with the title is not a title page
    assert chapter_roles(
        ["Faust", "Nacht", "Vor dem Tor"], book_title="Faust: Der Tragödie erster Teil"
    ) == [
        "front",
        "body",
        "body",
    ]


def test_a_matter_page_inside_the_story_span_is_still_matter():
    # Dracula: a spaced-out title page, the contents, an untitled page, the title again
    titles = ["D R A C U L A", "Contents", "", "D R A C U L A", "CHAPTER I", "CHAPTER II", "NOTES"]
    assert chapter_roles(titles, book_title="Dracula", author="Bram Stoker") == [
        "front",
        "front",
        "front",
        "front",
        "body",
        "body",
        "back",
    ]
    # a page named after the author is a title page too
    assert chapter_roles(
        ["ALESSANDRO MANZONI", "INTRODUZIONE", "I.", "II."], author="Alessandro Manzoni"
    ) == [
        "front",
        "front",
        "body",
        "body",
    ]


def test_untitled_parts_cut_by_size_are_the_story_wherever_they_fall():
    # Damiano: a title page, the story in parts, the last file cut into untitled parts
    # the closing word is back matter, as a page of notes would be
    assert chapter_roles(["DAMIANO", "A SUO ZIO", "", "", "", "FINE."], book_title="Damiano") == [
        "front",
        "body",
        "body",
        "body",
        "body",
        "back",
    ]
    # the real Damiano: untitled parts before any title the rules would take for the story
    titles = ["", "DAMIANO", "", "", "", "DAMIANO", "", "", "I H S.", "", "", "FINE."]
    cut = {2, 3, 4, 6, 7, 9, 10}
    assert chapter_roles(titles, book_title="Damiano", cut_by_size=cut) == [
        "front",
        "front",
        *["body"] * 9,
        "back",
    ]
    # Venus im Pelz: nothing but a title page, a preface and untitled parts
    assert chapter_roles(
        ["Venus im Pelz", "Vorwort", "Venus im Pelz", "", "", ""], book_title="Venus im Pelz"
    ) == ["front", "front", "front", "body", "body", "body"]
    # The Time Machine still: notes after the epilogue are back matter
    titles = ["", "", "", "I INTRODUCTION", "II", "XV", "Epilogue", "NOTES"]
    assert chapter_roles(titles) == ["front"] * 3 + ["body"] * 4 + ["back"]


def test_a_word_of_roman_letters_is_not_a_chapter_number():
    # ELTeC's The Hosts of the Lord: "CIVIL WAR" read as chapter CIVIL and opened the story late
    titles = ["", "A SHADOW", "DRIFTWOOD", "CIVIL WAR", "DIM LIGHTS", "MIXED COMPANY", "NOTES"]
    assert chapter_roles(titles) == ["front", "body", "body", "body", "body", "body", "back"]
    assert chapter_roles(["", "I", "II", "III"]) == ["front", "body", "body", "body"]
    assert chapter_roles(["", "XIV.", "XV."]) == ["front", "body", "body"]


def test_polish_footnotes_are_back_matter():
    assert chapter_roles(["Rozdział I", "Rozdział II", "Przypisy:"]) == ["body", "body", "back"]


def test_a_roman_numeral_typed_in_cyrillic_letters_is_a_chapter_number():
    # ELTeC's Захар Беркут: "І." is the Cyrillic letter, so the story was taken to open at "V."
    # and its first four chapters for front matter
    titles = ["", "І.", "ІI.", "ІII.", "ІV.", "V.", "VI.", "VІI.", "VIІI.", "ІX.", "", ""]

    prose = [213, 5743, 4297, 9308, 6533, 5700, 7056, 4450, 5102, 2793, 4, 117]

    roles = chapter_roles(titles, book_title="Захар Беркут", author="Іван Франко", prose=prose)

    assert roles[0] == "front"
    assert roles[1:10] == ["body"] * 9


def test_the_word_for_and_is_not_a_chapter_number():
    # "І" is also "and": a title that opens with it is a title, and no number
    titles = ["Передмова", "І знову весна", "Хата", "І.", "Примітки"]

    assert [_is_numbered(title) for title in titles] == [
        False,
        False,
        False,
        True,
        False,
    ]
