from importlib import import_module
from unittest.mock import patch

import pytest
from django.apps import apps

from almonium_studio.catalog.models import (
    Chapter,
    ContentBlock,
    Edition,
    EditionArtifact,
    Work,
)
from almonium_studio.difficulty.chapter_analysis import current_chapter_hashes
from almonium_studio.difficulty.chapter_projections import DIFFICULTY_VERSION, SUMMARY_VERSION
from almonium_studio.publishing.public_chapters import chapter_outline
from almonium_studio.publishing.publication import publication_payload


@pytest.mark.django_db
def test_public_chapters_are_safe_current_projections(client):
    work = Work.objects.create(slug="chapters", title="Book", author="Author")
    edition = Edition.objects.create(
        work=work, slug="chapters-en", language="en", status="published"
    )
    chapter = Chapter.objects.create(edition=edition, sequence=10, title="IV")
    url = "/api/v1/public/editions/chapters-en/chapters/"
    assert client.get(url).json()[0]["cefrEstimate"] is None
    context = {
        "projection_state": "complete",
        "chapter_projections": [
            {
                "chapter": chapter,
                "difficulty": {"complete": True, "cefr_estimate": "B2", "evidence": "secret"},
                "summary": {
                    "complete": True,
                    "sections": [
                        {"spoiler_free_description": "A difficult choice.", "recap": "The ending."}
                    ],
                },
            }
        ],
    }
    with patch("almonium_studio.publishing.public_chapters.analysis_context", return_value=context):
        assert client.get(url).json() == [
            {
                "id": str(chapter.id),
                "sequence": 10,
                "title": "IV",
                "analysisStatus": "complete",
                "cefrEstimate": "B2",
                "descriptions": ["A difficult choice."],
                "part": None,
            }
        ]
        context["chapter_projections"][0]["difficulty"]["complete"] = False
        context["chapter_projections"][0]["summary"]["complete"] = False
        context["projection_state"] = "partial"
        assert client.get(url).json()[0]["cefrEstimate"] is None
        assert client.get(url).json()[0]["descriptions"] == []
    edition.status = Edition.Status.REVIEW
    edition.save()
    assert client.get(url).status_code == 404
    edition.status = Edition.Status.PUBLISHED
    edition.save()
    work.visibility = Work.Visibility.PRIVATE
    work.save()
    assert client.get(url).status_code == 404


@pytest.mark.django_db
def test_public_chapters_keep_the_last_complete_projection_when_the_run_is_stale(client):
    work = Work.objects.create(slug="kept", title="Book", author="Author")
    edition = Edition.objects.create(
        work=work, slug="kept-en", language="en", status="published", source_sha256="a" * 64
    )
    chapters = [
        Chapter.objects.create(edition=edition, sequence=n, title=f"Chapter {n}") for n in (1, 2, 3)
    ]
    for chapter in chapters:
        ContentBlock.objects.create(
            edition=edition,
            chapter=chapter,
            block_id=f"c{chapter.sequence}.p1",
            sequence=1,
            block_type=ContentBlock.BlockType.PARAGRAPH,
            text=f"W e were brought up together in chapter {chapter.sequence}.",
        )
    hashes = current_chapter_hashes(edition)
    counter = iter(range(100))

    def persist(chapter, cefr, description):
        common = {
            "complete": True,
            "chapter_hash": hashes[str(chapter.id)],
            "analysis_spec_hash": "spec",
        }
        for kind, version, extra in (
            (
                EditionArtifact.Kind.DIFFICULTY,
                DIFFICULTY_VERSION,
                {"cefr_estimate": cefr, "evidence": "secret"},
            ),
            (
                EditionArtifact.Kind.CHAPTER_SUMMARY,
                SUMMARY_VERSION,
                {"sections": [{"spoiler_free_description": description, "recap": "The ending."}]},
            ),
        ):
            EditionArtifact.objects.create(
                edition=edition,
                chapter=chapter,
                kind=kind,
                input_hash=f"{next(counter):064d}",
                processor_version=version,
                payload={**common, **extra},
                is_current=False,
            )

    persist(chapters[0], "B2", "An older description.")
    persist(chapters[0], "C1", "The newest description.")
    persist(chapters[1], "B1", "An unchanged chapter.")
    # A drop-cap repair on chapter 1 makes the run stale; chapter 2 is untouched
    # and chapter 3 was never analyzed.
    ContentBlock.objects.filter(chapter=chapters[0]).update(
        text="We were brought up together in chapter 1."
    )
    url = "/api/v1/public/editions/kept-en/chapters/"
    context = {"projection_state": "stale", "chapter_projections": []}
    with patch("almonium_studio.publishing.public_chapters.analysis_context", return_value=context):
        response = client.get(url)
        rows = response.json()
        assert [(r["analysisStatus"], r["cefrEstimate"], r["descriptions"]) for r in rows] == [
            ("stale", "C1", ["The newest description."]),
            ("complete", "B1", ["An unchanged chapter."]),
            ("stale", None, []),
        ]
        assert "secret" not in response.content.decode()
        assert "ending" not in response.content.decode()
        # While a new run is still working, chapters it has not reached keep them too.
        context["projection_state"] = "running"
        context["chapter_projections"] = [
            {
                "chapter": chapters[1],
                "difficulty": {"complete": False},
                "summary": {"complete": False},
            }
        ]
        rows = client.get(url).json()
        assert rows[1]["descriptions"] == ["An unchanged chapter."]
        assert rows[2]["analysisStatus"] == "running"


@pytest.mark.django_db
def test_chapter_sequences_list_every_published_public_edition_in_one_query(
    client, django_assert_max_num_queries
):
    def edition(slug, status="published", visibility=Work.Visibility.PUBLIC, sequences=()):
        work = Work.objects.create(slug=slug, title=slug, author="Author", visibility=visibility)
        made = Edition.objects.create(work=work, slug=f"{slug}-en", language="en", status=status)
        for sequence in sequences:
            Chapter.objects.create(edition=made, sequence=sequence, title=str(sequence))

    edition("late-start", sequences=(12, 11, 13))
    edition("short", sequences=(1,))
    edition("in-review", status="review", sequences=(1, 2))
    edition("owned", visibility=Work.Visibility.PRIVATE, sequences=(1,))

    with django_assert_max_num_queries(1):
        response = client.get("/api/v1/public/editions/chapter-sequences/")

    assert response.status_code == 200
    assert response.json() == {"late-start-en": [11, 12, 13], "short-en": [1]}

    with django_assert_max_num_queries(1):
        response = client.get(
            "/api/v1/public/editions/chapter-sequences/", {"edition": "late-start-en"}
        )
    assert response.status_code == 200
    assert response.json() == {"late-start-en": [11, 12, 13]}

    for slug in ("in-review-en", "owned-en", "missing-en"):
        response = client.get("/api/v1/public/editions/chapter-sequences/", {"edition": slug})
        assert response.status_code == 200
        assert response.json() == {}


def _numbered(edition, titles, continues=()):
    for sequence, title in enumerate(titles):
        chapter = Chapter.objects.create(
            edition=edition, sequence=sequence, title=title, continues=sequence in continues
        )
        for place in range(2):
            ContentBlock.objects.create(
                edition=edition,
                chapter=chapter,
                block_id=f"{edition.slug}-{sequence}-{place}",
                sequence=sequence * 2 + place,
                block_type="paragraph",
                text="Text.",
            )


@pytest.mark.django_db
def test_a_chapter_cut_by_size_says_which_part_it_is_in_every_edition(client):
    work = Work.objects.create(slug="amok", title="Amok", author="Author")
    original = Edition.objects.create(work=work, slug="amok-de", language="de", status="published")
    # a poem, a story in three parts, two untitled chapters of the source's own, a story in two
    # parts right behind a cut chapter that stayed whole
    titles = ["Amok", "Der Amokläufer", "", "", "Die Frau", "", "Nacht", "Brief", ""]
    _numbered(original, titles, continues={2, 3, 8})
    translation = Edition.objects.create(
        work=work,
        slug="amok-en",
        language="en",
        status="published",
        source_edition=original,
        edition_type=Edition.EditionType.MACHINE_TRANSLATION,
    )
    _numbered(translation, titles)  # only the original's rows say it

    def parts(slug):
        rows = client.get(f"/api/v1/public/editions/{slug}/chapters/").json()
        return [row["part"] and tuple(row["part"].values()) for row in rows]

    expected = [None, (1, 1, 3), (1, 2, 3), (1, 3, 3), None, None, None, (7, 1, 2), (7, 2, 2)]
    assert parts("amok-de") == expected
    assert parts("amok-en") == expected
    outline = [[0], [1, 2, 3], [4], [5], [6], [7, 8]]
    for edition in (original, translation):
        payload = publication_payload(edition)
        assert payload["outline"] == {"chapters": outline}
        assert payload["chapterCount"] == 6

    translation.chapters.filter(sequence=8).delete()  # no longer numbered as the original is
    assert parts("amok-en") == [None] * 8


@pytest.mark.django_db
def test_a_text_with_no_titles_at_all_is_one_text_in_parts(client):
    work = Work.objects.create(slug="else", title="Else", author="Author")
    edition = Edition.objects.create(work=work, slug="else-de", language="de", status="published")
    _numbered(edition, ["", "", ""], continues={1, 2})
    rows = client.get("/api/v1/public/editions/else-de/chapters/").json()
    assert [row["part"] for row in rows] == [
        {"first": 0, "number": number, "count": 3} for number in (1, 2, 3)
    ]


@pytest.mark.django_db
def test_the_fill_joins_the_pieces_of_one_file_and_no_others():
    # Der Prozess: chapters 7 and 8 were both cut by size and neither has a title. Only the
    # file each piece came from tells them apart; a picture's own path says nothing.
    work = Work.objects.create(slug="prozess", title="Der Prozess", author="Author")
    edition = Edition.objects.create(work=work, slug="prozess-de", language="de")
    pieces = [("", "h-6", False), ("", "h-7", True), ("", "h-7", True), ("", "h-8", True)]
    pieces += [("", "h-8", True), ("Im Dom", "h-8", True), ("", "h-9", False)]
    for sequence, (title, name, cut) in enumerate(pieces):
        chapter = Chapter.objects.create(edition=edition, sequence=sequence, title=title)
        for place, (kind, ref) in enumerate((("image", "a.jpg"), ("paragraph", f"{name}#p"))):
            ContentBlock.objects.create(
                edition=edition,
                chapter=chapter,
                block_id=f"c{sequence}.{place}",
                sequence=place,
                block_type=kind,
                text="Text.",
                source_ref=ref,
                attributes={"cut": "size"} if cut else {},
            )

    import_module("almonium_studio.catalog.migrations.0102_chapter_continues").fill(apps, None)

    assert chapter_outline(edition) == [[0], [1, 2], [3, 4], [5], [6]]
