"""Pieces stored before they were marked are told from the author's chapters by the file."""

from io import StringIO

import pytest
from django.core.files.base import ContentFile
from django.core.management import call_command
from django.core.management.base import CommandError
from ebooklib import epub

from almonium_studio.catalog.management.commands import mark_pieces
from almonium_studio.catalog.models import Edition, PipelineRun, Work
from almonium_studio.ingest.epub import ingest_epub
from almonium_studio.publishing.public_chapters import chapter_outline
from almonium_studio.sources import unmarked_pieces
from almonium_studio.sources.intake import persist_artifact

pytestmark = pytest.mark.django_db


def _long(name):
    return "".join(f"<p>{name}, paragraph {n}. {'He walked on. ' * 60}</p>" for n in range(90))


@pytest.fixture
def source(tmp_path, settings):
    """Two chapters, the first too long to handle whole, and a letter that has no name."""

    settings.MEDIA_ROOT = tmp_path / "media"
    path = tmp_path / "book.epub"
    book = epub.EpubBook()
    book.set_identifier("urn:test:pieces")
    book.set_title("The Rider")
    book.set_language("en")
    book.add_author("Theodor Storm")
    bodies = [f"<h2>I</h2>{_long('One')}", "<h2>II</h2><p>Short.</p>", "<p>My dear friend.</p>"]
    items = []
    for number, body in enumerate(bodies, 1):
        item = epub.EpubHtml(title=str(number), file_name=f"text/c{number}.xhtml", lang="en")
        item.content = body
        book.add_item(item)
        items.append(item)
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav", *items]
    epub.write_epub(path, book)
    work = Work.objects.create(slug="rider", title="The Rider", author="Theodor Storm")
    edition = Edition.objects.create(
        work=work, slug="rider-en", title="The Rider", author="Theodor Storm", language="en"
    )
    edition.source_file.save("rider.epub", ContentFile(path.read_bytes()))
    run = PipelineRun.objects.create(
        edition=edition, stage="ingest", processor_version="0", idempotency_key="old"
    )
    persist_artifact(edition, ingest_epub(path, edition_slug="rider-en", work_slug="rider"), run)
    return edition


@pytest.fixture
def pieces(source):
    """The further pieces, as the import marks them today, with the mark taken away."""

    marked = list(source.chapters.filter(continues=True).values_list("sequence", flat=True))
    source.chapters.update(continues=False)
    assert len(marked) > 1
    return marked


def test_the_pieces_are_found_and_a_nameless_letter_is_not_one(source, pieces):
    assert unmarked_pieces.unmarked(source) == pieces
    assert len(unmarked_pieces.candidates(source)) > len(pieces)


def test_a_piece_whose_paragraphs_are_spelled_otherwise_is_known_by_its_file(source, pieces):
    source.blocks.filter(chapter__sequence=pieces[-1]).update(text="Another spelling of it.")

    assert unmarked_pieces.unmarked(source) == pieces


def test_marking_joins_them_for_readers_and_touches_nothing_else(source, pieces, monkeypatch):
    told = []
    monkeypatch.setattr(mark_pieces, "call_command", lambda *a, **options: told.append(options))
    words = list(source.blocks.order_by("pk").values_list("pk", "text", "chapter_id"))
    level = Edition.objects.create(
        work=source.work,
        slug="rider-en-b1",
        source_edition=source,
        language="en",
        edition_type=Edition.EditionType.ADAPTATION,
    )
    before = len(chapter_outline(source))

    out = StringIO()
    call_command("mark_pieces", stdout=out)
    assert "Nothing was changed" in out.getvalue() and len(chapter_outline(source)) == before
    call_command("mark_pieces", source.slug, apply=True, stdout=StringIO())

    assert len(chapter_outline(source)) == before - len(pieces)
    assert list(source.blocks.order_by("pk").values_list("pk", "text", "chapter_id")) == words
    assert told[0]["only"] == f"{source.slug},{level.slug}" and told[0]["main"]
    assert unmarked_pieces.unmarked(source) == []


def test_chapters_can_be_named_by_hand_but_never_one_that_has_a_name(source, pieces, monkeypatch):
    monkeypatch.setattr(mark_pieces, "call_command", lambda *a, **options: None)
    titled = source.chapters.exclude(title="").first().sequence
    with pytest.raises(ValueError, match="not nameless"):
        unmarked_pieces.mark(source, [titled])
    with pytest.raises(CommandError, match="one book"):
        call_command("mark_pieces", chapters=["1"])

    letter = source.chapters.order_by("sequence").last()
    call_command("mark_pieces", source.slug, "--chapters", str(letter.sequence), "--apply")
    letter.refresh_from_db()
    assert letter.continues
