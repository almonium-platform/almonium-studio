from types import SimpleNamespace

import pytest

from almonium_studio.catalog.models import Chapter, ContentBlock, Edition, EditionArtifact, Work
from almonium_studio.extras.character_mentions import CharacterMentions


def card_row(chapter, name, *aliases):
    return {
        "chapter": chapter,
        "name": name,
        "aliases": list(aliases),
        "reminder": f"About {name}.",
    }


def matcher(*cards):
    edition = SimpleNamespace(
        reader_supplements={"character_cast": [{"updates": list(card)} for card in cards]}
    )
    return CharacterMentions(edition)


def test_exact_matches_use_the_current_card_and_edition_wide_alias_ownership():
    mentions = matcher(
        (
            card_row(2, "Victor", "George", "the stranger"),
            card_row(4, "Victor Frankenstein", "Victor"),
        ),
        (card_row(7, "George Rouncewell", "George"),),
    )
    text = "🙂 Victor, Victor Frankenstein, George, Victorious, victor, the stranger."
    assert mentions.in_block(text, 2) == []
    assert mentions.in_block(text, 3) == [
        {"start": 2, "end": 8, "name": "Victor", "reminder": "About Victor."}
    ]
    hits = mentions.in_block(text, 8)
    assert [text[hit["start"] : hit["end"]] for hit in hits] == ["Victor", "Victor Frankenstein"]
    assert {hit["name"] for hit in hits} == {"Victor Frankenstein"}


def test_a_shared_surname_or_generic_label_is_never_a_character_link():
    mentions = matcher(
        (card_row(2, "Victor Frankenstein", "Victor", "Frankenstein", "Stranger"),),
        (card_row(7, "Alphonse Frankenstein"),),
    )
    text = "Stranger, Frankenstein, Victor Frankenstein, Victor."
    assert [text[hit["start"] : hit["end"]] for hit in mentions.in_block(text, 3)] == [
        "Victor Frankenstein",
        "Victor",
    ]


def test_suppresses_names_inside_compounds_and_accepts_a_quoted_or_possessive_name():
    mentions = matcher((card_row(2, "Jean"),), (card_row(2, "Ján"),))
    text = "Jean-Pierre, Jean’s book, ‘Jean’, L’Jean, Ján, Jan."
    hits = mentions.in_block(text, 3)
    assert [text[hit["start"] : hit["end"]] for hit in hits] == ["Jean", "Jean", "Ján"]


@pytest.mark.django_db
def test_public_blocks_annotate_an_approved_cast_after_its_chapter(client):
    work = Work.objects.create(slug="reader-cast", title="Reader Cast")
    edition = Edition.objects.create(
        slug="reader-cast-en", work=work, language="en", status=Edition.Status.PUBLISHED
    )
    for sequence in (2, 5):
        chapter = Chapter.objects.create(edition=edition, sequence=sequence)
        ContentBlock.objects.create(
            edition=edition,
            chapter=chapter,
            sequence=1,
            block_type="paragraph",
            text="I met Viktor.",
            block_id=f"p-{sequence}",
        )
    approved = {"cast": [{"updates": [card_row(2, "Viktor")]}]}
    artifact = EditionArtifact.objects.create(
        edition=edition,
        processor_version="test",
        input_hash="test",
        kind=EditionArtifact.Kind.CHARACTER_CAST_DRAFT,
        payload=approved,
    )
    url = "/api/v1/public/editions/reader-cast-en/blocks/"
    assert all("character_mentions" not in row for row in client.get(url).json())
    artifact.kind = EditionArtifact.Kind.CHARACTER_CAST
    artifact.save(update_fields=["kind"])
    first, second = client.get(url).json()
    assert "front" not in first
    edition.chapters.filter(sequence=2).update(analysis_role=Chapter.AnalysisRole.FRONT)
    assert [row.get("front") for row in client.get(url).json()] == [True, None]
    assert "character_cast" not in first
    assert second["character_cast"] == [
        {"name": "Viktor", "aliases": [], "reminder": "About Viktor.", "mentioned": True}
    ]
    assert "character_mentions" not in first
    assert second["character_mentions"] == [
        {"start": 6, "end": 12, "name": "Viktor", "reminder": "About Viktor."}
    ]


@pytest.mark.django_db
def test_parallel_character_mentions_use_each_editions_chapter(client):
    from almonium_studio.catalog.models import BlockAlignment

    work = Work.objects.create(slug="cast-pair", title="Parallel Cast")
    primary = Edition.objects.create(
        slug="cast-pair-en", work=work, language="en", status=Edition.Status.PUBLISHED
    )
    companion = Edition.objects.create(
        slug="cast-pair-uk", work=work, language="uk", status=Edition.Status.PUBLISHED
    )
    primary_chapter = Chapter.objects.create(edition=primary, sequence=10)
    companion_chapter = Chapter.objects.create(edition=companion, sequence=3)
    for edition, name in ((primary, "Victor"), (companion, "Віктор")):
        EditionArtifact.objects.create(
            edition=edition,
            processor_version="test",
            input_hash="test",
            kind=EditionArtifact.Kind.CHARACTER_CAST,
            payload={"cast": [{"updates": [card_row(3, name)]}]},
        )
    left = ContentBlock.objects.create(
        edition=primary, chapter=primary_chapter, sequence=1, block_id="a", text="Victor."
    )
    right = ContentBlock.objects.create(
        edition=companion, chapter=companion_chapter, sequence=1, block_id="b", text="Віктор."
    )
    BlockAlignment.objects.create(
        source_edition=primary,
        target_edition=companion,
        source_block=left,
        target_block=right,
        confidence=1,
        strategy="test",
    )
    url = "/api/v1/public/editions/cast-pair-en/parallel/cast-pair-uk/"
    row = client.get(url).json()["blocks"][0]
    assert row["primary_character_mentions"][0]["name"] == "Victor"
    assert "secondary_character_mentions" not in row
    assert "secondary_chapter" not in row
    assert "front" not in row
    Chapter.objects.filter(pk=primary_chapter.pk).update(analysis_role=Chapter.AnalysisRole.FRONT)
    assert client.get(url).json()["blocks"][0]["front"] is True
    companion_chapter.sequence = 4
    companion_chapter.save(update_fields=["sequence"])
    row = client.get(url).json()["blocks"][0]
    assert row["secondary_character_mentions"][0]["name"] == "Віктор"
    assert [entry["name"] for entry in row["character_cast"]] == ["Victor"]
    # an original without a Who's Who shows the companion's
    EditionArtifact.objects.filter(edition=primary).delete()
    row = client.get(url).json()["blocks"][0]
    assert [(entry["name"], entry["mentioned"]) for entry in row["character_cast"]] == [
        ("Віктор", True)
    ]


def test_contents_keeps_unlinked_people_and_uses_only_prior_updates():
    characters = matcher(
        (card_row(3, "The creature"),),
        (card_row(1, "Victor", "Vic"), card_row(4, "Victor Frankenstein")),
        (card_row(5, "Henry"),),
    )
    cast = characters.contents(4, characters.in_block("Vic", 4))
    assert [(row["name"], row["mentioned"]) for row in cast] == [
        ("Victor", True),
        ("The creature", False),
    ]
    assert cast[0]["aliases"] == ["Vic"]
