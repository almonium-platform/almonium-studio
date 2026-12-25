"""Reading a stored book again says what today's rules make of it, and mends what is free."""

from __future__ import annotations

import uuid
from io import StringIO

import pytest
from django.core.files.base import ContentFile
from django.core.management import call_command
from ebooklib import epub

from almonium_studio.api import reading
from almonium_studio.catalog.models import (
    Chapter,
    ContentBlock,
    Edition,
    PipelineRun,
    SourceDownload,
    Work,
)
from almonium_studio.publishing.chapter_names import names_for
from almonium_studio.sources import reread

pytestmark = pytest.mark.django_db

PROSE = {
    1: ["One thing was certain, that the white kitten had had nothing to do with it.", "The way."],
    2: ["I should see the garden far better, said Alice to herself.", "And so she did."],
}
NAMES = {1: ("CHAPTER I.", "LOOKING-GLASS HOUSE."), 2: ("CHAPTER II.", "THE GARDEN.")}


def _file(tmp_path):
    """A Wikisource book of two pages whose chapter names are plain centred lines."""

    source = tmp_path / "glass.epub"
    book = epub.EpubBook()
    book.set_identifier("https://en.wikisource.org/wiki/Through_the_Looking-Glass")
    book.set_title("Through the Looking-Glass")
    book.set_language("en")
    book.add_author("Lewis Carroll")
    book.add_metadata("DC", "contributor", "Wikisource")
    pages = []
    for number in (1, 2):
        page = epub.EpubHtml(title=f"c{number}", file_name=f"c{number}_Glass.xhtml", lang="en")
        page.content = "".join(f"<p>{line}</p>" for line in (*NAMES[number], *PROSE[number]))
        book.add_item(page)
        pages.append(page)
    book.toc = [
        epub.Link(p.file_name, NAMES[n][1].rstrip("."), p.file_name)
        for n, p in zip((1, 2), pages, strict=True)
    ]
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav", *pages]
    epub.write_epub(source, book)
    return source


def _stored(tmp_path, settings, *, lines=None):
    """The book as the old rules stored it: no chapter named, the names two paragraphs."""

    settings.MEDIA_ROOT = tmp_path / "media"
    work = Work.objects.create(slug="glass", title="Through the Looking-Glass", author="Carroll")
    source = Edition.objects.create(
        work=work,
        slug="glass-en",
        title="Through the Looking-Glass",
        author="Lewis Carroll",
        language="en",
        status=Edition.Status.PUBLISHED,
    )
    source.source_file.save("glass.epub", ContentFile(_file(tmp_path).read_bytes()))
    for number in (1, 2):
        chapter = Chapter.objects.create(edition=source, sequence=number - 1)
        texts = lines[number] if lines else (*NAMES[number], *PROSE[number])
        for position, text in enumerate(texts, 1):
            ContentBlock.objects.create(
                edition=source,
                chapter=chapter,
                block_id=f"c{number - 1}.p{position}",
                sequence=position,
                block_type="paragraph",
                text=text,
            )
    return source


def _level(source):
    level = Edition.objects.create(
        work=source.work,
        slug="glass-en-b1",
        language="en",
        edition_type=Edition.EditionType.ADAPTATION,
        source_edition=source,
        status=Edition.Status.PUBLISHED,
    )
    for chapter in source.chapters.all():
        Chapter.objects.create(edition=level, sequence=chapter.sequence)
    return level


def _for_the_shelf(source):
    SourceDownload.objects.create(
        edition=source,
        external_id=uuid.uuid4(),
        shelf_only=True,
        source_kind=SourceDownload.Kind.WIKISOURCE,
        source_page_url="https://en.wikisource.org/wiki/Through_the_Looking-Glass",
        download_url="https://ws-export.wmcloud.org/?page=Through_the_Looking-Glass",
        status=SourceDownload.Status.DOWNLOADED,
    )


def test_a_book_with_levels_gets_its_chapter_names_and_keeps_every_block(tmp_path, settings):
    source = _stored(tmp_path, settings)
    level = _level(source)
    before = list(source.blocks.order_by("block_id").values_list("block_id", "text", "chapter_id"))

    result = reread.reread(source)

    assert result.kind == reread.NAMES
    assert (result.untitled_before, result.untitled_after) == (2, 0)
    assert result.names == [
        (0, "", "CHAPTER I. LOOKING-GLASS HOUSE."),
        (1, "", "CHAPTER II. THE GARDEN."),
    ]

    assert reread.name_chapters(result) == 2

    # the stored titles, which the paid readings are filed under, and every block stand
    assert set(source.chapters.values_list("title", flat=True)) == {""}
    assert set(level.chapters.values_list("title", "found_title")) == {("", "")}
    after = list(source.blocks.order_by("block_id").values_list("block_id", "text", "chapter_id"))
    assert after == before
    assert reread.reread(source).kind == reread.SAME
    assert PipelineRun.objects.get(edition=source).summary["named"] == [
        [0, "CHAPTER I. LOOKING-GLASS HOUSE."],
        [1, "CHAPTER II. THE GARDEN."],
    ]
    # readers of the book and of its level are shown the names, and not twice
    names = {0: "CHAPTER I. LOOKING-GLASS HOUSE.", 1: "CHAPTER II. THE GARDEN."}
    assert names_for(source) == names_for(level) == names
    assert [row["title"] for row in reading.chapters(source)] == list(names.values())
    page = reading.blocks(source)
    assert {row["chapter_title"] for row in page} == set(names.values())
    assert [row["text"] for row in page] == [*PROSE[1], *PROSE[2]]


def test_a_chapter_that_has_a_title_keeps_it(tmp_path, settings):
    source = _stored(tmp_path, settings)
    _level(source)
    source.chapters.update(title="As it was imported")

    assert reread.reread(source).kind == reread.SAME


def test_a_book_nothing_was_made_from_is_read_afresh(tmp_path, settings, monkeypatch):
    source = _stored(tmp_path, settings)
    _for_the_shelf(source)
    queued = []
    monkeypatch.setattr("almonium_studio.sources.tasks.process_book_pipeline.delay", queued.append)

    assert reread.reread(source).kind == reread.AFRESH
    out = StringIO()
    call_command("reread_source", source.slug, stdout=out)
    assert queued == [] and "Nothing was changed" in out.getvalue()

    call_command("reread_source", source.slug, "--apply", stdout=out)

    assert queued == [str(source.id)]
    # a level made from it is something to lose: the same book is then only named
    _level(source)
    assert reread.reread(source).kind == reread.NAMES


def test_a_model_reading_is_something_made_from_the_book(tmp_path, settings):
    source = _stored(tmp_path, settings)
    _for_the_shelf(source)
    PipelineRun.objects.create(
        edition=source,
        stage=PipelineRun.Stage.CHAPTER_ANALYSIS,
        processor_version="1",
        input_hash="x",
        idempotency_key="analysis",
    )

    assert reread.reread(source).kind == reread.NAMES


def test_a_book_cut_differently_today_is_reported_and_left(tmp_path, settings):
    """Both pages stored as one chapter, with a level: a re-cut, which costs readings."""

    source = _stored(tmp_path, settings)
    first = source.chapters.get(sequence=0)
    for position, block in enumerate(source.blocks.filter(chapter__sequence=1), 10):
        ContentBlock.objects.filter(pk=block.pk).update(chapter=first, sequence=position)
    source.chapters.filter(sequence=1).delete()
    _level(source)

    result = reread.reread(source)

    assert result.kind == reread.RECUT
    out = StringIO()
    call_command("reread_source", source.slug, "--apply", stdout=out)
    assert source.chapters.count() == 1
    assert "recut: 1" in out.getvalue()


def test_a_book_whose_text_reads_differently_is_reported_and_left(tmp_path, settings):
    lines = {n: (*NAMES[n], "Something else entirely.", "And more of it.") for n in (1, 2)}
    source = _stored(tmp_path, settings, lines=lines)
    _level(source)

    assert reread.reread(source).kind == reread.TEXT
