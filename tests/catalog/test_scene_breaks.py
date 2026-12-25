"""A translation holds no scene breaks; its page shows the original's, in their places."""

import uuid

import pytest

from almonium_studio.catalog.models import Chapter, ContentBlock, Edition, Work

pytestmark = pytest.mark.django_db

# the original: (chapter, sequence, kind); a break is "sep"
BOOK = [
    (1, 1, "p"),
    (1, 2, "sep"),  # between two paragraphs
    (1, 3, "p"),
    (2, 1, "sep"),  # a chapter that opens with a break
    (2, 2, "p"),
    (2, 3, "sep"),  # and closes with one
    (3, 1, "sep"),  # a chapter with no words at all: a translation has nothing of it
]


@pytest.fixture
def book():
    work = Work.objects.create(slug="breaks", title="Book")
    original = Edition.objects.create(
        work=work, slug="orig", language="de", parallel_role="canonical", status="published"
    )
    groups = {(chapter, sequence): uuid.uuid4() for chapter, sequence, _ in BOOK}

    def edition(slug, language, *, breaks, kind="machine_translation"):
        made = (
            original
            if slug == "orig"
            else Edition.objects.create(
                work=work,
                slug=slug,
                language=language,
                source_edition=original,
                edition_type=kind,
                parallel_role="parallel",
                status="published",
            )
        )
        chapters = {}
        for chapter, sequence, what in BOOK:
            if what == "sep" and not breaks:
                continue
            if chapter not in chapters:
                chapters[chapter] = Chapter.objects.create(
                    edition=made, sequence=chapter, title=f"{slug} {chapter}"
                )
            ContentBlock.objects.create(
                edition=made,
                chapter=chapters[chapter],
                block_id=f"c{chapter}.{what}{sequence}",
                sequence=sequence,
                block_type="separator" if what == "sep" else "paragraph",
                align_group=groups[chapter, sequence],
                text="" if what == "sep" else f"{slug} {chapter}.{sequence}.",
                sentences=[] if what == "sep" else [{"start": 0, "end": len(slug) + 5}],
            )
        return made

    edition("orig", "de", breaks=True)
    edition("fr", "fr", breaks=False)
    edition("es", "es", breaks=False)
    edition("b2", "de", breaks=True, kind="adaptation")
    return original


def shape(rows, text="text"):
    return [
        (row["chapter"], "*" if row["block_type"] == "separator" else row[text]) for row in rows
    ]


def test_the_page_of_a_translation_shows_the_originals_breaks_in_their_places(client, book):
    rows = client.get("/api/v1/public/editions/fr/blocks/").json()

    assert shape(rows) == [
        (1, "fr 1.1."),
        (1, "*"),
        (1, "fr 1.3."),
        (2, "*"),
        (2, "fr 2.2."),
        (2, "*"),
    ]
    # a break is told as a block of the chapter it stands in, as the translation names it
    first = rows[1]
    assert first["block_id"] == "c1.sep2" and first["text"] == "" and first["notes"] == []
    assert first["chapter_title"] == "fr 1"
    # nothing is written into the translation: its fingerprints stay what they were
    assert not Edition.objects.get(slug="fr").blocks.filter(block_type="separator").exists()


def test_an_edition_that_holds_its_breaks_is_served_them_once(client, book):
    for slug in ("orig", "b2"):
        rows = client.get(f"/api/v1/public/editions/{slug}/blocks/").json()
        assert [row["block_type"] for row in rows].count("separator") == 4, slug
        assert len(rows) == 7, slug


@pytest.mark.parametrize(
    "first, second, breaks",
    [
        ("orig", "fr", 3),  # the translation lacks them
        ("fr", "orig", 3),
        ("fr", "es", 3),  # neither translation holds them
        ("orig", "b2", 4),  # both hold them: paired already, shown once
    ],
)
def test_two_editions_side_by_side_show_the_breaks(client, book, first, second, breaks):
    payload = client.get(f"/api/v1/public/editions/{first}/parallel/{second}/").json()
    rows = payload["blocks"]

    assert [row["block_type"] for row in rows].count("separator") == breaks
    assert shape(rows, "primary_text")[:3] == [(1, f"{first} 1.1."), (1, "*"), (1, f"{first} 1.3.")]
    assert shape(rows, "primary_text")[3:6] == [(2, "*"), (2, f"{first} 2.2."), (2, "*")]
    added = [row for row in rows if row["block_type"] == "separator" and row["revision"] == ""]
    assert all(row["primary_text"] == "" and row["secondary_text"] == "" for row in added)
    assert all("secondary_chapter" not in row for row in rows)


# A book imported before 25 December 2026 holds its typed breaks as paragraphs, and so does
# every edition made from it: (sequence, the original's text, the translation's)
TYPED = [
    (1, "Morgen.", "Matin."),
    (2, "* * * * *", "* * * * *"),
    (3, "Abend.", "Soir."),
    (4, "………………………..", "……………………….."),
    (5, "—¡…!", "— … !"),  # speech: words to a translator
    (6, "Nacht.", "Nuit."),
]


@pytest.fixture
def typed():
    work = Work.objects.create(slug="typed", title="Typed")
    original = Edition.objects.create(
        work=work, slug="typed-de", language="de", parallel_role="canonical", status="published"
    )
    french = Edition.objects.create(
        work=work,
        slug="typed-fr",
        language="fr",
        source_edition=original,
        edition_type="machine_translation",
        parallel_role="parallel",
        status="published",
    )
    groups = {sequence: uuid.uuid4() for sequence, _, _ in TYPED}
    for edition, column in ((original, 1), (french, 2)):
        chapter = Chapter.objects.create(edition=edition, sequence=1, title="I")
        for row in TYPED:
            ContentBlock.objects.create(
                edition=edition,
                chapter=chapter,
                block_id=f"c1.p{row[0]}",
                sequence=row[0],
                block_type="paragraph",
                align_group=groups[row[0]],
                text=row[column],
                sentences=[{"start": 0, "end": len(row[column])}],
            )
    return original


def marks(rows, text="text"):
    return [
        row.get("mark", "break") if row["block_type"] == "separator" else row[text] for row in rows
    ]


@pytest.mark.parametrize(
    "slug, words",
    [("typed-de", ["Morgen.", "Abend.", "—¡…!", "Nacht."]), ("typed-fr", ["Matin.", "Soir."])],
)
def test_a_typed_row_of_marks_is_served_as_the_break_it_is(client, typed, slug, words):
    stored = list(Edition.objects.get(slug=slug).blocks.order_by("sequence").values_list("text"))

    rows = client.get(f"/api/v1/public/editions/{slug}/blocks/").json()

    assert marks(rows)[:4] == [words[0], "break", words[1], "dots"]
    assert rows[1]["text"] == "" and rows[1]["sentences"] == [] and rows[1]["block_id"] == "c1.p2"
    assert len(rows) == 6
    # nothing stored is changed, so every fingerprint made from the edition stands
    again = list(Edition.objects.get(slug=slug).blocks.order_by("sequence").values_list("text"))
    assert again == stored and not Edition.objects.get(slug=slug).blocks.filter(text="").exists()


def test_a_typed_row_is_a_break_side_by_side_and_speech_stays_text(client, typed):
    rows = client.get("/api/v1/public/editions/typed-de/parallel/typed-fr/").json()["blocks"]

    assert marks(rows, "primary_text") == ["Morgen.", "break", "Abend.", "dots", "—¡…!", "Nacht."]
    assert rows[1]["secondary_text"] == "" and rows[1]["sentence_alignment"] == []
    assert rows[4]["secondary_text"] == "— … !"


def test_a_dotted_line_a_new_import_wrote_is_served_as_one_in_every_edition(client, book):
    ContentBlock.objects.filter(block_id="c1.sep2").update(attributes={"mark": "dots"})

    for slug in ("orig", "fr", "b2"):
        rows = client.get(f"/api/v1/public/editions/{slug}/blocks/").json()
        assert marks(rows)[1:4] == ["dots", f"{slug} 1.3.", "break"], slug
    for first, second in (("orig", "fr"), ("fr", "es"), ("orig", "b2")):
        rows = client.get(f"/api/v1/public/editions/{first}/parallel/{second}/").json()["blocks"]
        assert marks(rows, "primary_text")[1:4] == ["dots", f"{first} 1.3.", "break"], first
