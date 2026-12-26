from __future__ import annotations

import os

import pytest
from ebooklib import epub

from almonium_studio.ingest.common import further_pieces
from almonium_studio.ingest.epub import ingest_epub
from almonium_studio.ingest.source import chapters_without_a_name, ingest_source
from almonium_studio.models import (
    BlockType,
    ContentBlock,
    IngestionWarningSeverity,
    ingestion_warning_severity,
)


def test_epub_uses_metadata_spine_order_and_resolves_images(tmp_path) -> None:
    source = tmp_path / "book.epub"
    book = epub.EpubBook()
    book.set_identifier("urn:test:book")
    book.set_title("Spine Test")
    book.set_language("de")
    book.add_author("Ada Author")

    second = epub.EpubHtml(title="Second", file_name="text/second.xhtml", lang="de")
    second.content = "<h2>Zwei</h2><p>Der zweite Abschnitt.</p>"
    first = epub.EpubHtml(title="First", file_name="text/first.xhtml", lang="de")
    first.content = (
        '<h2 id="one">Eins</h2><p>Der erste Abschnitt.</p>'
        '<figure><p><img src="../images/plate.jpg" alt="Bild"/></p>'
        "<figcaption>Eine sichtbare Bildunterschrift.</figcaption></figure>"
    )
    book.add_item(second)
    book.add_item(first)
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav", first, second]
    epub.write_epub(source, book)

    artifact = ingest_epub(
        source,
        edition_slug="spine-test-de-orig",
        work_slug="spine-test",
    )

    assert artifact.edition.title == "Spine Test"
    assert artifact.edition.source.identifier == "urn:test:book"
    assert [block.text for block in artifact.blocks[:2]] == ["Eins", "Der erste Abschnitt."]
    assert artifact.blocks[2].type == BlockType.IMAGE
    assert artifact.blocks[2].source_ref == "images/plate.jpg"
    assert artifact.blocks[2].text == ""
    assert artifact.blocks[2].attributes["alt"] == "Bild"
    assert [block.text for block in artifact.blocks[3:]] == [
        "Eine sichtbare Bildunterschrift.",
        "Zwei",
        "Der zweite Abschnitt.",
    ]
    assert [block.chapter for block in artifact.blocks] == [0, 0, 0, 0, 1, 1]


def _cover_epub(tmp_path, *, cover_page: str, extra=()) -> str:
    """A Gutenberg-shaped EPUB: an SVG-wrapped cover page ahead of the text."""

    source = tmp_path / "cover.epub"
    book = epub.EpubBook()
    book.set_identifier("urn:test:cover")
    book.set_title("Cover Test")
    book.set_language("de")
    book.add_author("Ada Author")
    book.set_cover("cover.jpg", b"binary", create_page=False)

    wrapper = epub.EpubHtml(title="Cover", file_name="wrap0000.xhtml", lang="de")
    wrapper.content = cover_page
    chapter = epub.EpubHtml(title="One", file_name="one.xhtml", lang="de")
    chapter.content = "<h2>Eins</h2><p>Der erste Abschnitt.</p>"
    book.add_item(wrapper)
    book.add_item(chapter)
    for item in extra:
        book.add_item(item)
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav", wrapper, *extra, chapter]
    epub.write_epub(source, book)
    return str(source)


SVG_COVER = (
    '<div class="x-ebookmaker-cover"><svg xmlns="http://www.w3.org/2000/svg" '
    'viewBox="0 0 425 672" xmlns:xlink="http://www.w3.org/1999/xlink">'
    '<image width="425" height="672" xlink:href="cover.jpg"/></svg></div>'
)


def test_declared_cover_page_is_a_notice_not_a_review_item(tmp_path) -> None:
    artifact = ingest_epub(
        _cover_epub(tmp_path, cover_page=SVG_COVER),
        edition_slug="cover-test-de-orig",
        work_slug="cover-test",
    )

    assert [(w.code, w.source_ref) for w in artifact.warnings] == [
        ("cover_document_skipped", "wrap0000.xhtml")
    ]
    assert ingestion_warning_severity("cover_document_skipped") == IngestionWarningSeverity.INFO
    # The cover is not content: the text still starts at the first chapter.
    assert [block.text for block in artifact.blocks] == ["Eins", "Der erste Abschnitt."]
    assert {block.chapter for block in artifact.blocks} == {0}


def test_an_svg_wrapped_illustration_becomes_an_image_block(tmp_path) -> None:
    plate = epub.EpubHtml(title="Plate", file_name="plate.xhtml", lang="de")
    plate.content = (
        '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink">'
        '<image width="425" height="672" xlink:href="images/plate.jpg"/></svg>'
    )

    artifact = ingest_epub(
        _cover_epub(tmp_path, cover_page=SVG_COVER, extra=(plate,)),
        edition_slug="plate-test-de-orig",
        work_slug="plate-test",
    )

    image = artifact.blocks[0]
    assert image.type == BlockType.IMAGE
    assert image.source_ref == "images/plate.jpg"
    assert image.attributes == {"width": "425", "height": "672"}
    assert [w.code for w in artifact.warnings] == ["cover_document_skipped"]


def test_an_unexplained_empty_document_still_needs_review(tmp_path) -> None:
    blank = epub.EpubHtml(title="Blank", file_name="blank.xhtml", lang="de")
    blank.content = '<div class="ornament"></div>'

    artifact = ingest_epub(
        _cover_epub(tmp_path, cover_page=SVG_COVER, extra=(blank,)),
        edition_slug="blank-test-de-orig",
        work_slug="blank-test",
    )

    assert ("empty_spine_document", "blank.xhtml") in [
        (w.code, w.source_ref) for w in artifact.warnings
    ]
    assert ingestion_warning_severity("empty_spine_document") == IngestionWarningSeverity.WARNING


def test_inline_drop_cap_does_not_create_a_space():
    from almonium_studio.ingest.common import normalize_text, parse_html

    for markup, expected in [
        ('<p><span class="dropcap">I</span>t was dark.</p>', "It was dark."),
        ('<p><span class="dropcap">W</span>e returned.</p>', "We returned."),
        ('<p><span class="dropcap">C</span>lerval spoke.</p>', "Clerval spoke."),
        ('<p><span class="dropcap">I</span> am here.</p>', "I am here."),
    ]:
        assert normalize_text(parse_html(markup).p) == expected


def _gutenberg_epub(tmp_path, *, header: str, closing: str, licence_document: bool = True) -> str:
    """The shape Project Gutenberg ships: cover wrapper, header, chapters, footer."""

    source = tmp_path / "gutenberg.epub"
    book = epub.EpubBook()
    book.set_identifier("urn:test:gutenberg")
    book.set_title("Gutenberg Test")
    book.set_language("fr")
    book.add_author("Jules Verne")
    book.set_cover("cover.jpg", b"binary", create_page=False)

    wrapper = epub.EpubHtml(title="Cover", file_name="wrap0000.xhtml", lang="fr")
    wrapper.content = SVG_COVER
    first = epub.EpubHtml(title="First", file_name="800-0.xhtml", lang="fr")
    first.content = header + "<p>Jules Verne</p><h2>LE TOUR DU MONDE</h2><p>Premier chapitre.</p>"
    middle = epub.EpubHtml(title="Middle", file_name="800-1.xhtml", lang="fr")
    middle.content = "<h2>II</h2><p>Deuxième chapitre.</p>"
    last = epub.EpubHtml(title="Last", file_name="800-7.xhtml", lang="fr")
    last.content = "<p>Le Tour du Monde?</p><h5>FIN</h5>" + closing
    documents = [wrapper, first, middle, last]
    if licence_document:
        licence = epub.EpubHtml(title="Licence", file_name="800-8.xhtml", lang="en")
        licence.content = "<p>Section 1. General Terms of Use of Project Gutenberg-tm works</p>"
        documents.append(licence)
    for item in documents:
        book.add_item(item)
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav", *documents]
    epub.write_epub(source, book)
    return str(source)


MODERN_HEADER = (
    '<div class="pg-boilerplate pgheader" id="pg-header"><h2>The Project Gutenberg eBook of '
    "<span>Le tour du monde</span></h2><div>This eBook is for the use of anyone anywhere.</div>"
    '<div id="pg-machine-header"><p><strong>Title</strong>: Le tour du monde</p></div>'
    '<div id="pg-start-separator"><span>*** START OF THE PROJECT GUTENBERG EBOOK '
    "LE TOUR DU MONDE ***</span></div></div>"
)
MODERN_FOOTER = (
    "<p>End of Project Gutenberg's Le Tour du Monde, by Jules Verne</p>"
    '<div class="pg-boilerplate pgheader footer" id="pg-footer"><div id="pg-end-separator">'
    "<span>*** END OF THE PROJECT GUTENBERG EBOOK LE TOUR DU MONDE ***</span></div>"
    "<div>Updated editions will replace the previous one.</div></div>"
)


def test_gutenberg_header_and_licence_are_cut_at_the_markers(tmp_path) -> None:
    artifact = ingest_epub(
        _gutenberg_epub(tmp_path, header=MODERN_HEADER, closing=MODERN_FOOTER),
        edition_slug="gutenberg-test-fr-orig",
        work_slug="gutenberg-test",
    )

    assert [block.text for block in artifact.blocks] == [
        "Jules Verne",
        "LE TOUR DU MONDE",
        "Premier chapitre.",
        "II",
        "Deuxième chapitre.",
        "Le Tour du Monde?",
        "FIN",
    ]
    assert [block.chapter for block in artifact.blocks] == [0, 0, 0, 1, 1, 2, 2]
    # Two notices, no review items: the cut is deliberate and the emptied
    # marker wrappers are not reported as skipped elements.
    assert [(w.code, w.source_ref) for w in artifact.warnings] == [
        ("gutenberg_boilerplate_trimmed", "800-0.xhtml"),
        ("gutenberg_boilerplate_trimmed", "800-7.xhtml"),
    ]
    assert "1 document(s) ahead" in artifact.warnings[0].message
    assert "1 document(s) after" in artifact.warnings[1].message
    assert (
        ingestion_warning_severity("gutenberg_boilerplate_trimmed") == IngestionWarningSeverity.INFO
    )


def test_an_old_gutenberg_header_shares_its_pre_with_the_marker(tmp_path) -> None:
    header = (
        "<pre>The Project Gutenberg EBook of Le Tour du Monde, by Jules Verne\n\n"
        "Title: Le Tour du Monde\n\n"
        "*** START OF THIS PROJECT GUTENBERG EBOOK LE TOUR DU MONDE ***\n\n\n\n"
        "Produced by ebooksgratuits\n</pre>"
    )
    closing = (
        "<pre>\nEnd of the Project Gutenberg EBook of Le Tour du Monde, by Jules Verne\n\n"
        "*** END OF THIS PROJECT GUTENBERG EBOOK LE TOUR DU MONDE ***\n\n"
        "***** This file should be named 800-8.txt *****\n</pre>"
    )

    artifact = ingest_epub(
        _gutenberg_epub(tmp_path, header=header, closing=closing, licence_document=False),
        edition_slug="gutenberg-old-fr-orig",
        work_slug="gutenberg-old",
    )

    texts = [block.text for block in artifact.blocks]
    assert texts[:2] == ["Produced by ebooksgratuits", "Jules Verne"]
    assert texts[-2:] == ["Le Tour du Monde?", "FIN"]
    assert not any("gutenberg" in text.lower() for text in texts)


def test_a_book_without_gutenberg_markers_is_left_alone(tmp_path) -> None:
    artifact = ingest_epub(
        _gutenberg_epub(tmp_path, header="<p>Preface.</p>", closing="<p>Colophon.</p>"),
        edition_slug="plain-fr-orig",
        work_slug="plain",
    )

    texts = [block.text for block in artifact.blocks]
    assert texts[0] == "Preface."
    assert texts[-1] == "Section 1. General Terms of Use of Project Gutenberg-tm works"
    assert [w.code for w in artifact.warnings] == ["cover_document_skipped"]


def _wikisource_epub(tmp_path, *, chapters: list[str], producer: bool = True) -> str:
    """The shape ws-export ships: its title page, the wiki's pages, its credits."""

    source = tmp_path / "wikisource.epub"
    book = epub.EpubBook()
    book.set_identifier("https://fr.wikisource.org/wiki/Le_Tour_du_monde")
    book.set_title("Le Tour du monde")
    book.set_language("fr")
    book.add_author("Jules Verne")
    if producer:
        book.add_metadata("DC", "contributor", "Wikisource")

    title = epub.EpubHtml(title="Title", file_name="title.xhtml", lang="fr")
    title.content = (
        "<h2>Le Tour du monde</h2><h3>Jules Verne</h3>"
        '<img alt="Wikisource logo" src="images/Wikisource-logo.svg.png"/>'
        "<h6>Exporté de Wikisource le 7 octobre 2026</h6>"
    )
    pages = []
    for index, content in enumerate(chapters):
        page = epub.EpubHtml(title=f"c{index}", file_name=f"c{index}_Le_Tour.xhtml", lang="fr")
        page.content = content
        pages.append(page)
    about = epub.EpubHtml(title="About", file_name="about.xhtml", lang="fr")
    about.content = (
        "<h1>À propos de cette édition électronique</h1>"
        "<p>Ce livre électronique est issu de la bibliothèque numérique Wikisource.</p>"
        "<p>Les contributeurs suivants ont permis la réalisation de ce livre :</p>"
        "<ul><li>Hsarrazin</li><li>Zyephyrus</li></ul>"
    )
    documents = [title, *pages, about]
    for item in documents:
        book.add_item(item)
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav", *documents]
    epub.write_epub(source, book)
    return str(source)


WIKISOURCE_LICENCE_BANNER = (
    '<div class="licenseContainer licenseBanner dynlayout-exempt"><p>This work is in the '
    "public domain in the United States because it was published before 1931.</p></div>"
)


def test_a_wikisource_export_loses_its_title_page_credits_and_licence_banner(tmp_path) -> None:
    artifact = ingest_epub(
        _wikisource_epub(
            tmp_path,
            chapters=[
                "<h2>Le Tour du monde</h2><p>Table des matières.</p>" + WIKISOURCE_LICENCE_BANNER,
                "<h2>I</h2><p>En l'année 1872, la maison portant le numéro 7.</p>",
            ],
        ),
        edition_slug="tour-fr-orig",
        work_slug="tour",
    )

    texts = [block.text for block in artifact.blocks]
    assert texts == [
        "Le Tour du monde",
        "Table des matières.",
        "I",
        "En l'année 1872, la maison portant le numéro 7.",
    ]
    assert [(w.code, w.source_ref) for w in artifact.warnings] == [
        ("wikisource_matter_trimmed", "title.xhtml"),
        ("wikisource_matter_trimmed", "c0_Le_Tour.xhtml"),
        ("wikisource_matter_trimmed", "about.xhtml"),
    ]
    assert ingestion_warning_severity("wikisource_matter_trimmed") == IngestionWarningSeverity.INFO


def test_an_epub_wikisource_did_not_make_keeps_pages_with_those_names(tmp_path) -> None:
    source = _wikisource_epub(tmp_path, chapters=["<p>Un texte.</p>"], producer=False)
    # Neither the producer nor a wiki identifier: someone else's title page.
    book = epub.read_epub(source)
    book.set_unique_metadata("DC", "identifier", "urn:test:other")
    epub.write_epub(source, book)

    artifact = ingest_epub(source, edition_slug="other-fr-orig", work_slug="other")

    assert artifact.blocks[0].text == "Le Tour du monde"
    assert not any(w.code == "wikisource_matter_trimmed" for w in artifact.warnings)


@pytest.mark.parametrize(
    "listing",
    [
        '<div class="ws-disambiguation"><i>Cette page répertorie les différents œuvres.</i></div>'
        "<ul><li>Le Corbeau et le Renard (La Fontaine)</li><li>(Ésope)</li></ul>",
        '<img src="images/c1_big.svg_40px_Disambig.svg.png"/>'
        "<p>Wikisource propose plusieurs éditions de Le Horla.</p>"
        "<ul><li>Le Horla (Ollendorff 1895)</li><li>Le Horla (Conard 1909)</li></ul>",
    ],
)
def test_a_wikisource_disambiguation_page_is_refused(tmp_path, listing) -> None:
    with pytest.raises(ValueError, match="disambiguation page"):
        ingest_epub(
            _wikisource_epub(tmp_path, chapters=[listing]),
            edition_slug="corbeau-fr-orig",
            work_slug="corbeau",
        )


def _wiki_book(tmp_path, pages: list[tuple[str, str, str]], *, language: str = "pt") -> str:
    """A book the wiki keeps as one page a chapter: (file, name in the contents, page)."""

    source = tmp_path / "wiki-book.epub"
    book = epub.EpubBook()
    book.set_identifier("https://pt.wikisource.org/wiki/Senhora")
    book.set_title("Senhora")
    book.set_language(language)
    book.add_author("José de Alencar")
    book.add_metadata("DC", "contributor", "Wikisource")
    documents = []
    for file_name, _name, content in pages:
        page = epub.EpubHtml(title=file_name, file_name=file_name, lang=language)
        page.content = content
        book.add_item(page)
        documents.append(page)
    book.toc = [epub.Link(file_name, name, file_name) for file_name, name, _ in pages]
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav", *documents]
    epub.write_epub(source, book)
    return str(source)


def _titles(artifact) -> list[str]:
    return [
        next((b.text for b in blocks if b.type == BlockType.HEADING), "")
        for blocks in _chapters(artifact).values()
    ]


def test_a_wiki_page_that_opens_in_the_story_is_named_from_the_contents(tmp_path) -> None:
    """Senhora: "Capítulo II" is the page's name in the list of contents and nowhere in it."""

    artifact = ingest_epub(
        _wiki_book(
            tmp_path,
            [
                (
                    "c0_Senhora.xhtml",
                    "Senhora",
                    '<h2>Parte I: O Preço</h2><ul><li><a href="c1_Senhora_I.xhtml">Capítulo I</a>'
                    '</li><li><a href="c2_Senhora_II.xhtml">Capítulo II</a></li></ul>',
                ),
                ("c1_Senhora_I.xhtml", "Capítulo I", f"<p>{_prose(60, 'estrela')}</p>"),
                ("c2_Senhora_II.xhtml", "Capítulo II", f"<p>{_prose(60, 'sala')}</p>"),
            ],
        ),
        edition_slug="senhora-pt-original",
        work_slug="senhora",
    )

    # the first page was the wiki's list of chapters and the heading over it: no page at all
    assert _titles(artifact) == ["Capítulo I", "Capítulo II"]
    assert [len(blocks) for blocks in _chapters(artifact).values()] == [2, 2]
    codes = {warning.code for warning in artifact.warnings}
    assert codes == {"wikisource_matter_trimmed", "wikisource_chapters_named"}
    assert ingestion_warning_severity("wikisource_chapters_named") == IngestionWarningSeverity.INFO


def test_a_wiki_page_keeps_its_own_opening_lines_as_the_heading(tmp_path) -> None:
    """Through the Looking-Glass and Il Corsaro Nero: the name is on the page, in plain type."""

    artifact = ingest_epub(
        _wiki_book(
            tmp_path,
            [
                (
                    "c1_Glass_I.xhtml",
                    "THE GARDEN OF LIVE FLOWERS",
                    '<div class="wst-center"><p><span>CHAPTER II.</span></p><p><br/>'
                    "<span>THE GARDEN OF LIVE FLOWERS.</span></p></div>"
                    f"<p>{_prose(60, 'hill')}</p>",
                ),
                (
                    "c2_Corsaro_II.xhtml",
                    "CAPITOLO II - Una spedizione audace",
                    '<div class="testi letteratura"><div class="centertext"><p>CAPITOLO II<br/>'
                    f"Una spedizione audace</p></div><p>{_prose(60, 'remo')}</p>"
                    f"<p>{_prose(60, 'vela')}</p></div>",
                ),
                (
                    "c3_Bras_II.xhtml",
                    "O emplasto",
                    '<h2>CAPITULO II</h2><div style="text-align:center"><b>O emplasto</b></div>'
                    f"<p>{_prose(60, 'idea')}</p>",
                ),
                ("c4_Numero.xhtml", "Terceiro", f"<p>III</p><p>{_prose(60, 'rua')}</p>"),
            ],
        ),
        edition_slug="glass-en-original",
        work_slug="glass",
    )

    assert _titles(artifact) == [
        "CHAPTER II. THE GARDEN OF LIVE FLOWERS.",
        "CAPITOLO II - Una spedizione audace",
        "CAPITULO II. O emplasto",
        "III",
    ]
    chapters = _chapters(artifact)
    # the name is said once, and an Italian page is paragraphs, not one letter
    assert [len(blocks) for blocks in chapters.values()] == [2, 3, 2, 2]
    assert {block.type for block in chapters[1][1:]} == {BlockType.PARAGRAPH}


def test_what_the_wiki_shows_around_a_text_is_not_the_text(tmp_path) -> None:
    """The Greek header bar and the Italian proofreading box."""

    artifact = ingest_epub(
        _wiki_book(
            tmp_path,
            [
                (
                    "c1_Phonissa_A.xhtml",
                    "Κεφάλαιο Α΄",
                    '<table class="headertemplate"><tr><td>←Κεφάλαιο Αʹ</td><td>Ἡ Φόνισσα '
                    'Συγγραφέας: Παπαδιαμάντης</td></tr></table><table class="header_notes">'
                    f"<tr><td>1903</td></tr></table><p>{_prose(60, 'λύχνος')}</p>",
                ),
                (
                    "c2_Cuore.xhtml",
                    "Prefazione",
                    '<div id="textquality-n10" class="75%"></div><div class="quality-ns0">'
                    "<table><tr><td>Questo testo è completo.</td></tr></table></div>"
                    f"<p>{_prose(60, 'libro')}</p>"
                    '<h3 id="Altri_progetti">Altri progetti</h3><div id="interProject-n3">'
                    "<ul><li>Wikipedia</li></ul></div>",
                ),
            ],
            language="el",
        ),
        edition_slug="phonissa-el-original",
        work_slug="phonissa",
    )

    assert _titles(artifact) == ["Κεφάλαιο Α΄", "Prefazione"]
    assert [len(blocks) for blocks in _chapters(artifact).values()] == [2, 2]


def test_a_long_wiki_page_never_goes_on_into_the_next(tmp_path) -> None:
    """Triste Fim de Policarpo Quaresma: fifteen chapters came in as four."""

    long_page = "".join(f"<p>{_prose(300, f'frase{n}')}</p>" for n in range(12))
    artifact = ingest_epub(
        _wiki_book(
            tmp_path,
            [
                ("c1_I.xhtml", "Capítulo I: A lição de violão", long_page),
                ("c2_II.xhtml", "Capítulo II: Reformas radicais", long_page),
            ],
        ),
        edition_slug="policarpo-pt-original",
        work_slug="policarpo",
    )

    assert _titles(artifact) == [
        "Capítulo I: A lição de violão",
        "Capítulo II: Reformas radicais",
    ]


def test_a_chapter_that_arrives_without_a_name_is_logged_as_an_error(tmp_path, caplog) -> None:
    """Whatever the next fault is: the book comes in, and the log says its chapters are bare."""

    source = _wiki_book(
        tmp_path,
        [
            ("c1_I.xhtml", "Capítulo I", f"<p>{_prose(60, 'um')}</p>"),
            ("c2_II.xhtml", "", f"<p>{_prose(60, 'dois')}</p>"),
            ("c3_III.xhtml", "", f"<p>{_prose(60, 'tres')}</p>"),
        ],
    )

    with caplog.at_level("ERROR", logger="almonium_studio.ingest.source"):
        artifact = ingest_source(source, edition_slug="bare-pt-original", work_slug="bare")

    assert _titles(artifact) == ["Capítulo I", "", ""]
    [warning] = [w for w in artifact.warnings if w.code == "chapters_without_a_name"]
    assert warning.message == "2 chapters have no name and were not cut by size: 2, 3"
    assert "bare-pt-original: 2 chapters have no name" in caplog.text
    assert ingestion_warning_severity(warning.code) == IngestionWarningSeverity.INFO


def test_parts_cut_by_size_and_the_pages_before_the_first_chapter_need_no_name() -> None:
    def block(chapter, kind=BlockType.PARAGRAPH, **attributes):
        return ContentBlock(
            edition_slug="x",
            block_id=f"c{chapter}.p1",
            chapter=chapter,
            seq=1,
            type=kind,
            text="t",
            attributes=attributes,
        )

    # a title page, a named chapter, two parts of a long one cut by size
    named = [block(0), block(1, BlockType.HEADING), block(2, cut="size"), block(3, cut="size")]
    assert chapters_without_a_name(named) == []
    # one text with no chapters at all, cut by size or whole
    assert chapters_without_a_name([block(0, cut="size"), block(1, cut="size")]) == []
    assert chapters_without_a_name([block(0)]) == []
    # several files and not one name
    assert chapters_without_a_name([block(0), block(1), block(2)]) == [0, 1, 2]


def test_chapters_numbered_in_words_split_a_book_made_from_plain_text(tmp_path) -> None:
    """Effi Briest: "Erstes Kapitel" is a paragraph and the book's only mark of a chapter."""

    content = "<p>Effi Briest</p><p>Theodor Fontane</p>" + "".join(
        f"<p>{label}</p><p>{_prose(400, f'wort{n}')}</p>"
        for n, label in enumerate(["Erstes Kapitel", "Zweites Kapitel", "Dreizehntes Kapitel"])
    )

    artifact = ingest_epub(
        _one_document_epub(tmp_path, content), edition_slug="effi-de-orig", work_slug="effi"
    )

    assert _titles(artifact) == ["", "Erstes Kapitel", "Zweites Kapitel", "Dreizehntes Kapitel"]
    assert not any(w.code == "long_document_split_by_size" for w in artifact.warnings)


def test_a_part_numbered_in_words_does_not_take_a_headed_chapter(tmp_path) -> None:
    """Germinal: "Deuxième Partie" stands over an <h2> "I"; the chapters stay the headings'."""

    content = (
        f"<h2>VI</h2><p>{_prose(300, 'fosse')}</p><p>Deuxième Partie</p>"
        f"<h2>I</h2><p>{_prose(300, 'coron')}</p><h2>II</h2><p>{_prose(300, 'cage')}</p>"
    )

    artifact = ingest_epub(
        _one_document_epub(tmp_path, content), edition_slug="germinal-fr-orig", work_slug="g"
    )

    assert _titles(artifact) == ["VI", "I", "II"]


def _one_document_epub(tmp_path, content: str, *, name: str = "book.xhtml") -> str:
    """An EPUB whose whole text sits in one spine document, as Gutenberg's do."""

    source = tmp_path / "one-document.epub"
    book = epub.EpubBook()
    book.set_identifier("urn:test:one-document")
    book.set_title("One Document")
    book.set_language("es")
    book.add_author("Ada Author")
    document = epub.EpubHtml(title="Text", file_name=name, lang="es")
    document.content = content
    book.add_item(document)
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav", document]
    epub.write_epub(source, book)
    return str(source)


def _prose(words: int, seed: str = "palabra") -> str:
    return " ".join(f"{seed}{index}" for index in range(words)) + "."


def _chapters(artifact) -> dict[int, list]:
    chapters: dict[int, list] = {}
    for block in artifact.blocks:
        chapters.setdefault(block.chapter, []).append(block)
    return chapters


def test_a_document_with_three_h2_chapters_is_split_at_them(tmp_path) -> None:
    content = "<h1>Marianela</h1><p>Por Benito Pérez Galdós</p>" + "".join(
        f'<h2 id="c{number}">-{numeral}- Capítulo</h2><p>{_prose(300)}</p><p>{_prose(300)}</p>'
        for number, numeral in enumerate(("I", "II", "III"), start=1)
    )

    artifact = ingest_epub(
        _one_document_epub(tmp_path, content), edition_slug="h2-es-orig", work_slug="h2"
    )

    chapters = _chapters(artifact)
    assert [chapter[0].text for chapter in chapters.values()] == [
        "Marianela",
        "-I- Capítulo",
        "-II- Capítulo",
        "-III- Capítulo",
    ]
    # The heading is the chapter's title block and nothing else: no repeat as a paragraph.
    assert [block.type for block in chapters[1]] == [
        BlockType.HEADING,
        BlockType.PARAGRAPH,
        BlockType.PARAGRAPH,
    ]
    assert chapters[1][0].source_ref == "book.xhtml#c1"
    assert [block.block_id for block in chapters[2]] == ["c2.h1", "c2.p2", "c2.p3"]
    split = [w for w in artifact.warnings if w.code == "spine_document_split"]
    assert len(split) == 1
    assert split[0].source_ref == "book.xhtml"
    assert split[0].chapter == 0
    assert "into 4 chapters" in split[0].message
    assert ingestion_warning_severity("spine_document_split") == IngestionWarningSeverity.INFO


def test_paragraph_chapter_labels_split_and_title_the_chapters(tmp_path) -> None:
    content = (
        f"<p>{_prose(200, 'prefacio')}</p>"
        f"<p>CAPÍTULO I</p><p>{_prose(300)}</p>"
        f"<p>CAPÍTULO II</p><p>{_prose(300)}</p>"
        f"<p>Capítulo III. La vuelta</p><p>{_prose(300)}</p>"
    )

    artifact = ingest_epub(
        _one_document_epub(tmp_path, content), edition_slug="label-es-orig", work_slug="label"
    )

    chapters = _chapters(artifact)
    assert len(chapters) == 4
    # Untitled preface material before the first label is a chapter of its own.
    assert [block.type for block in chapters[0]] == [BlockType.PARAGRAPH]
    assert [chapters[n][0].text for n in (1, 2, 3)] == [
        "CAPÍTULO I",
        "CAPÍTULO II",
        "Capítulo III. La vuelta",
    ]
    assert all(chapters[n][0].type == BlockType.HEADING for n in (1, 2, 3))
    assert all(len(chapters[n]) == 2 for n in (1, 2, 3))


def test_a_short_document_with_one_heading_is_not_split(tmp_path) -> None:
    content = f"<p>{_prose(60, 'intro')}</p><h2>Eins</h2><p>{_prose(120)}</p>"

    artifact = ingest_epub(
        _one_document_epub(tmp_path, content), edition_slug="short-es-orig", work_slug="short"
    )

    assert {block.chapter for block in artifact.blocks} == {0}
    assert not any(w.code == "spine_document_split" for w in artifact.warnings)


def test_a_title_page_with_several_headings_is_not_split(tmp_path) -> None:
    content = (
        "<h3>OEUVRES</h3><h5>DE VOLTAIRE</h5><p class='center'>RUE JACOB</p>"
        "<h3>OEUVRES</h3><p class='center'>RUE DU BATTOIR</p>"
        "<h1>CANDIDE,</h1><h5>OU L'OPTIMISME</h5>"
    )

    artifact = ingest_epub(
        _one_document_epub(tmp_path, content), edition_slug="title-fr-orig", work_slug="title"
    )

    assert {block.chapter for block in artifact.blocks} == {0}


def test_verse_inside_a_chapter_stays_whole(tmp_path) -> None:
    poem = (
        '<div class="poem"><h3>Canción</h3>'
        + "".join(f"<p>verso {index}<br/>otro verso {index}</p>" for index in range(40))
        + "</div>"
    )
    content = (
        f"<h2>I</h2><p>{_prose(2000)}</p>{poem}<p>{_prose(2000)}</p>"
        f"<h2>II</h2><p>{_prose(2000)}</p>"
    )

    artifact = ingest_epub(
        _one_document_epub(tmp_path, content), edition_slug="verse-es-orig", work_slug="verse"
    )

    chapters = _chapters(artifact)
    assert [chapter[0].text for chapter in chapters.values()] == ["I", "II"]
    first = chapters[0]
    assert any(block.type == BlockType.VERSE_LINE for block in first)
    # The poem's own heading and every verse line sit inside chapter I, with prose on both sides.
    types = [block.type for block in first]
    assert types[0] == BlockType.HEADING and types[1] == BlockType.PARAGRAPH
    assert types[-1] == BlockType.PARAGRAPH


def test_a_lone_section_numeral_does_not_start_a_chapter(tmp_path) -> None:
    content = (
        f"<h2>L'IVROGNE</h2><p>{_prose(2500)}</p><p>II</p><p>{_prose(1500)}</p>"
        f"<h2>UNE VENDETTA</h2><p>{_prose(2500)}</p>"
    )

    artifact = ingest_epub(
        _one_document_epub(tmp_path, content), edition_slug="section-fr-orig", work_slug="section"
    )

    chapters = _chapters(artifact)
    assert [chapter[0].text for chapter in chapters.values()] == ["L'IVROGNE", "UNE VENDETTA"]
    assert "II" in [block.text for block in chapters[0]]


def test_a_chapter_number_typed_in_cyrillic_letters_starts_a_chapter(tmp_path) -> None:
    # UkrLib's Місто: the first chapter is "І" in the Cyrillic letter, the others Latin
    content = (
        f"<p>\u0406</p><p>{_prose(300)}</p>"
        f"<p>II</p><p>{_prose(300)}</p>"
        f"<p>\u0425\u0406.</p><p>{_prose(300)}</p>"
    )

    artifact = ingest_epub(
        _one_document_epub(tmp_path, content), edition_slug="misto-uk-orig", work_slug="misto"
    )

    chapters = _chapters(artifact)
    assert [chapter[0].text for chapter in chapters.values()] == ["\u0406", "II", "\u0425\u0406."]


def test_a_word_in_cyrillic_letters_is_not_a_chapter_number(tmp_path) -> None:
    # "Мі" and "Сім" are words; only a paragraph that is a numeral and nothing else is one
    content = (
        f"<p>I</p><p>{_prose(300)}</p><p>Сім</p><p>{_prose(300)}</p><p>II</p><p>{_prose(300)}</p>"
    )

    artifact = ingest_epub(
        _one_document_epub(tmp_path, content), edition_slug="word-uk-orig", work_slug="word"
    )

    assert [chapter[0].text for chapter in _chapters(artifact).values()] == ["I", "II"]


def test_a_page_number_among_roman_chapters_is_not_a_chapter(tmp_path) -> None:
    # Кайдашева сім'я on UkrLib: "290", left from the printed page, stood between V and VI
    content = (
        f"<p>I</p><p>{_prose(300)}</p><p>II</p><p>{_prose(300)}</p>"
        f"<p>III</p><p>{_prose(200)}</p><p>290</p><p>{_prose(200)}</p>"
        f"<p>IV</p><p>{_prose(300)}</p>"
    )

    artifact = ingest_epub(
        _one_document_epub(tmp_path, content), edition_slug="pages-uk-orig", work_slug="pages"
    )

    chapters = _chapters(artifact)
    assert [chapter[0].text for chapter in chapters.values()] == ["I", "II", "III", "IV"]
    # the number stays in the text, where the source check can see and remove it
    assert "290" in [block.text for block in chapters[2]]


def test_chapters_numbered_in_figures_under_roman_parts_stay_chapters(tmp_path) -> None:
    content = (
        f"<p>I</p><p>1</p><p>{_prose(300)}</p><p>2</p><p>{_prose(300)}</p>"
        f"<p>II</p><p>3</p><p>{_prose(300)}</p><p>4</p><p>{_prose(300)}</p>"
    )

    artifact = ingest_epub(
        _one_document_epub(tmp_path, content), edition_slug="parts-uk-orig", work_slug="parts"
    )

    texts = [block.text for block in artifact.blocks]
    starts = [chapter[0].text for chapter in _chapters(artifact).values()]
    assert {"1", "2", "3", "4"} <= set(texts)
    assert {"2", "4"} <= set(starts)


def _sawn_book(tmp_path, *bodies: str):
    book = epub.EpubBook()
    book.set_identifier("sawn")
    book.set_title("Sawn")
    book.set_language("de")
    book.add_author("A.")
    files = []
    for number, body in enumerate(bodies):
        file = epub.EpubHtml(title=f"h-{number}", file_name=f"h-{number}.xhtml", lang="de")
        file.content = f"<html><body>{body}</body></html>"
        book.add_item(file)
        files.append(file)
    book.spine = files
    book.add_item(epub.EpubNcx())
    path = tmp_path / "sawn.epub"
    epub.write_epub(str(path), book)
    artifact = ingest_epub(path, edition_slug="sawn", work_slug="sawn")
    chapters: dict[int, list] = {}
    for block in artifact.blocks:
        chapters.setdefault(block.chapter, []).append(block)
    return chapters


LONG_BODY = "<p>Es war ein langer Tag, und niemand wusste, was der Abend bringen würde.</p>" * 400


def test_a_link_above_the_heading_does_not_join_a_chapter_to_the_one_before(tmp_path) -> None:
    # Der Prozess: chapters 4 and 10, short files after long ones, sat inside 3 and 9
    link = '<span class="pageNum">[<a href="h-9.xhtml#toc">Inhalt</a>]</span>'
    chapters = _sawn_book(
        tmp_path,
        f"<div>{link}<h2>DRITTES KAPITEL</h2>{LONG_BODY}</div>",
        f"<div>{link}<h2>VIERTES KAPITEL</h2><p>In der nächsten Zeit.</p></div>",
    )
    assert [blocks[0].text for blocks in chapters.values()] == [
        "DRITTES KAPITEL",
        "VIERTES KAPITEL",
    ]


def test_a_heading_that_closes_a_file_begins_the_chapter_of_the_next(tmp_path) -> None:
    # Buddenbrooks, Taugenichts, Dom Casmurro: sawn between a heading and its first paragraph
    chapters = _sawn_book(
        tmp_path,
        f"<h2>Erstes Kapitel</h2>{LONG_BODY}<h2>Zweites Kapitel</h2>",
        "<p>Da stand ich nun.</p><p>Und ging.</p>",
    )
    assert [[block.text for block in blocks][:1] for blocks in chapters.values()] == [
        ["Erstes Kapitel"],
        ["Zweites Kapitel"],
    ]
    last = chapters[1]
    assert [(block.seq, block.block_id) for block in last] == [
        (1, "c1.h1"),
        (2, "c1.p2"),
        (3, "c1.p3"),
    ]


def test_a_file_cut_mid_chapter_continues_the_previous_chapter(tmp_path) -> None:
    source = tmp_path / "cut.epub"
    book = epub.EpubBook()
    book.set_identifier("urn:test:cut")
    book.set_title("Cut Test")
    book.set_language("fr")
    book.add_author("Ada Author")
    first = epub.EpubHtml(title="h-0", file_name="h-0.xhtml", lang="fr")
    first.content = f"<h2>LE PÈRE</h2><p>{_prose(2500)}</p><h2>LE VIEUX</h2><p>{_prose(2500)}</p>"
    second = epub.EpubHtml(title="h-1", file_name="h-1.xhtml", lang="fr")
    second.content = f"<p>{_prose(800, 'suite')}</p><h2>UN LÂCHE</h2><p>{_prose(2500)}</p>"
    for item in (first, second, epub.EpubNcx(), epub.EpubNav()):
        book.add_item(item)
    book.spine = ["nav", first, second]
    epub.write_epub(source, book)

    artifact = ingest_epub(source, edition_slug="cut-fr-orig", work_slug="cut")

    chapters = _chapters(artifact)
    assert [chapter[0].text for chapter in chapters.values()] == ["LE PÈRE", "LE VIEUX", "UN LÂCHE"]
    assert chapters[1][-1].text.startswith("suite0 ")
    assert chapters[1][-1].source_ref == "h-1.xhtml"


def test_a_long_document_without_headings_is_cut_by_size(tmp_path) -> None:
    # Damiano: 766,000 characters in two files with no chapter marks; Venus im Pelz: 241,000 in one
    content = "".join(f"<p>{_prose(1200)}</p>" for _ in range(8))
    artifact = ingest_epub(
        _one_document_epub(tmp_path, content), edition_slug="long-es-orig", work_slug="long"
    )
    chapters = _chapters(artifact)
    sizes = [sum(len(block.text) for block in blocks) for blocks in chapters.values()]
    assert len(chapters) >= 3
    # a cut falls between paragraphs: no paragraph is torn and every part is near the target
    assert all(block.type == BlockType.PARAGRAPH for block in artifact.blocks)
    assert max(sizes) < 20_000 + max(len(block.text) for block in artifact.blocks)
    assert sum(sizes) == sum(len(block.text) for block in artifact.blocks)
    cut = [w for w in artifact.warnings if w.code == "long_document_split_by_size"]
    assert len(cut) == 1 and cut[0].source_ref == "book.xhtml"
    assert (
        ingestion_warning_severity("long_document_split_by_size") == IngestionWarningSeverity.INFO
    )
    assert not any(w.code == "long_document_unsplit" for w in artifact.warnings)


@pytest.mark.skipif(
    not os.environ.get("ALMONIUM_TEST_GUTENBERG_EPUB"),
    reason="set ALMONIUM_TEST_GUTENBERG_EPUB to a downloaded Gutenberg EPUB",
)
def test_a_real_gutenberg_epub_yields_readable_chapters() -> None:
    """Runs only against a file already on disk; CI never downloads a book.

    ALMONIUM_TEST_GUTENBERG_MIN_CHAPTERS and ALMONIUM_TEST_GUTENBERG_MAX_CHAPTER_CHARS
    tune the expectation for the book at hand (defaults: 3 chapters, 60,000 characters).
    """

    path = os.environ["ALMONIUM_TEST_GUTENBERG_EPUB"]
    min_chapters = int(os.environ.get("ALMONIUM_TEST_GUTENBERG_MIN_CHAPTERS", "3"))
    max_chars = int(os.environ.get("ALMONIUM_TEST_GUTENBERG_MAX_CHAPTER_CHARS", "60000"))

    artifact = ingest_epub(path, edition_slug="real-orig", work_slug="real")

    chapters = _chapters(artifact)
    assert len(chapters) >= min_chapters
    sizes = {
        number: sum(len(block.text) for block in blocks) for number, blocks in chapters.items()
    }
    assert max(sizes.values()) <= max_chars, sizes
    assert not any(w.code == "long_document_unsplit" for w in artifact.warnings)


def test_chapters_marked_with_h4_and_titled_with_h5_are_split_at_the_h4(tmp_path) -> None:
    # Gutenberg's Dom Casmurro (55752) and O Cortiço (69187): a title page of h4/h5 lines, then
    # every chapter an h4 label with its title in an h5. They came in as one 65,000-word chapter.
    title_page = (
        "<h4>DOM CASMURRO</h4><h5>B. L. GARNIER, LIVREIRO-EDITOR</h5>"
        "<h5>RIO DE JANEIRO</h5><h5>1899</h5>"
    )
    content = title_page + "".join(
        f'<h4 id="c{number}">CAPÍTULO {numeral}</h4><h5>{title}</h5>'
        f"<p>{_prose(300)}</p><p>{_prose(300)}</p>"
        for number, (numeral, title) in enumerate(
            (("I", "Do titulo"), ("II", "Do livro"), ("III", "A denuncia")), start=1
        )
    )

    artifact = ingest_epub(
        _one_document_epub(tmp_path, content), edition_slug="h4-pt-orig", work_slug="h4"
    )

    chapters = _chapters(artifact)
    # the title page's headings run straight into the first chapter's, so they are one chapter
    assert [chapter[0].text for chapter in chapters.values()] == [
        "DOM CASMURRO",
        "CAPÍTULO II",
        "CAPÍTULO III",
    ]
    assert "CAPÍTULO I" in [block.text for block in chapters[0]]
    # the h5 title stays inside its chapter as a heading block, not a chapter of its own
    assert [block.type for block in chapters[1]][:2] == [BlockType.HEADING, BlockType.HEADING]
    assert chapters[1][1].text == "Do livro"


def _book(tmp_path, documents, *, author="Ada Author"):
    source = tmp_path / "book.epub"
    book = epub.EpubBook()
    book.set_identifier("urn:test:fold")
    book.set_title("Also sprach Zarathustra")
    book.set_language("de")
    if author:
        book.add_author(author)
    items = []
    for index, content in enumerate(documents):
        item = epub.EpubHtml(title=f"d{index}", file_name=f"text/d{index}.xhtml", lang="de")
        item.content = content
        book.add_item(item)
        items.append(item)
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav", *items]
    epub.write_epub(source, book)
    return source


def test_a_heading_only_chapter_joins_the_next_as_its_part_label(tmp_path) -> None:
    # Zarathustra: the book's title and "Erster Theil" each stood as a chapter of their heading
    source = _book(
        tmp_path,
        [
            "<h1>Also sprach Zarathustra</h1>",
            "<h2>Erster Theil</h2>",
            "<h2>Zarathustra's Vorrede</h2><p>Als Zarathustra dreissig Jahr alt war.</p>",
            "<h2>Die Reden Zarathustra's</h2><p>Drei Verwandlungen nenne ich euch.</p>",
        ],
    )

    artifact = ingest_epub(source, edition_slug="z-de", work_slug="z")

    assert [block.chapter for block in artifact.blocks] == [0, 0, 0, 0, 1, 1]
    assert [block.text for block in artifact.blocks[:4]] == [
        "Also sprach Zarathustra",
        "Erster Theil",
        "Zarathustra's Vorrede",
        "Als Zarathustra dreissig Jahr alt war.",
    ]
    # the joined headings are part labels; the chapter's own title is the third heading
    assert [block.attributes.get("part") for block in artifact.blocks[:3]] == [True, True, None]
    assert [block.block_id for block in artifact.blocks] == [
        "c0.h1",
        "c0.h2",
        "c0.h3",
        "c0.p4",
        "c1.h1",
        "c1.p2",
    ]
    assert "heading_only_chapters_folded" in [w.code for w in artifact.warnings]


def test_a_book_without_an_author_is_still_a_book(tmp_path) -> None:
    source = _book(tmp_path, ["<h2>I</h2><p>Anonymous words.</p>"], author=None)

    artifact = ingest_epub(source, edition_slug="a-de", work_slug="a")

    assert artifact.edition.author == "Unknown"
    assert "author_missing" in [w.code for w in artifact.warnings]


def test_a_long_chapter_after_a_heading_and_a_continuing_file_are_cut_by_size(tmp_path) -> None:
    # Venus im Pelz: one heading, then 116,000 characters; the next file of 88,000 opens in
    # prose and continued the chapter. Both come out in parts of about 20,000.
    source = tmp_path / "book.epub"
    book = epub.EpubBook()
    book.set_identifier("urn:test:venus")
    book.set_title("Venus im Pelz")
    book.set_language("de")
    book.add_author("Leopold von Sacher-Masoch")
    first = epub.EpubHtml(title="a", file_name="text/a.xhtml", lang="de")
    first.content = "<h2>Venus im Pelz</h2>" + "".join(f"<p>{_prose(1200)}</p>" for _ in range(8))
    second = epub.EpubHtml(title="b", file_name="text/b.xhtml", lang="de")
    second.content = "".join(f"<p>{_prose(1200)}</p>" for _ in range(6))
    for item in (first, second, epub.EpubNcx(), epub.EpubNav()):
        book.add_item(item)
    book.spine = ["nav", first, second]
    epub.write_epub(source, book)

    artifact = ingest_epub(source, edition_slug="venus-de", work_slug="venus")

    chapters = _chapters(artifact)
    sizes = [sum(len(block.text) for block in blocks) for blocks in chapters.values()]
    longest_paragraph = max(len(block.text) for block in artifact.blocks)
    assert len(chapters) >= 5
    assert max(sizes) < 20_000 + longest_paragraph
    assert (
        artifact.blocks[0].text == "Venus im Pelz" and artifact.blocks[0].type == BlockType.HEADING
    )
    assert sum(1 for w in artifact.warnings if w.code == "long_document_split_by_size") == 2
    # every part carries the mark that makes it the story for the chapter roles
    assert all(block.attributes.get("cut") == "size" for block in artifact.blocks)
    # and every one but the first says it only goes on with the one before
    assert further_pieces(artifact.blocks) == set(chapters) - {0}


def test_a_closing_word_ends_the_last_chapter_instead_of_opening_one(tmp_path) -> None:
    # Damiano closes with a page that says only "FINE."
    source = _book(
        tmp_path,
        [
            "<h2>I</h2><p>Primo capitolo della storia.</p>",
            "<h2>II</h2><p>Secondo capitolo della storia.</p>",
            "<h2>FINE.</h2>",
        ],
    )

    artifact = ingest_epub(source, edition_slug="d-it", work_slug="d")

    assert [block.chapter for block in artifact.blocks] == [0, 0, 1, 1, 1]
    assert artifact.blocks[-1].text == "FINE." and artifact.blocks[-1].attributes.get("part")


def test_wolne_lektury_pages_are_dropped_and_the_footnotes_stay(tmp_path) -> None:
    # wolnelektury.pl: the text in one file, fundraising pages between the chapters
    source = tmp_path / "wolne.epub"
    book = epub.EpubBook()
    book.set_identifier("http://wolnelektury.pl/katalog/lektura/balzac-gabinet-starozytnosci")
    book.set_title("Gabinet Starożytności")
    book.set_language("pl")
    book.add_author("Honoré de Balzac")
    book.add_metadata("DC", "publisher", "Fundacja Wolne Lektury")
    pages = {
        "title.xhtml": "<h2>Strona tytułowa</h2><p>Ta lektura jest dostępna on-line.</p>",
        "fund0.xhtml": "<p>Książka, którą czytasz, pochodzi z biblioteki Wolne Lektury.</p>",
        "part1.xhtml": "<h2>Gabinet Starożytności</h2>",
        "part2.xhtml": "<h2>Rozdział I</h2><p>Pierwszy.</p><h2>Rozdział II</h2><p>Drugi.</p>",
        "fund1.xhtml": "<p>Wesprzyj naszą zbiórkę!</p>",
        "annotations.xhtml": "<h2>Przypisy:</h2><p>1. Objaśnienie.</p>",
        "support.xhtml": "<h2>Wesprzyj Wolne Lektury!</h2><p>Co roku...</p>",
        "last.xhtml": "<h2>Strona redakcyjna</h2><p>Licencja.</p>",
    }
    items = []
    for name, content in pages.items():
        item = epub.EpubHtml(title=name, file_name=f"EPUB/{name}", lang="pl")
        item.content = content
        book.add_item(item)
        items.append(item)
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav", *items]
    epub.write_epub(source, book)

    artifact = ingest_epub(source, edition_slug="gabinet-pl", work_slug="gabinet")

    texts = [block.text for block in artifact.blocks]
    assert "Wesprzyj naszą zbiórkę!" not in texts and "Licencja." not in texts
    assert "Ta lektura jest dostępna on-line." not in texts
    assert texts == [
        "Gabinet Starożytności",
        "Rozdział I",
        "Pierwszy.",
        "Rozdział II",
        "Drugi.",
        "Przypisy:",
        "1. Objaśnienie.",
    ]
    assert artifact.blocks[0].attributes.get("part") is True  # the bare title page is a label
    assert "wolne_lektury_matter_trimmed" in [w.code for w in artifact.warnings]


def _wolne_lektury(tmp_path, pages: dict[str, str]):
    source = tmp_path / "wolne.epub"
    book = epub.EpubBook()
    book.set_identifier("http://wolnelektury.pl/katalog/lektura/schulz-sklepy-cynamonowe")
    book.set_title("Sklepy cynamonowe (zbiór)")
    book.set_language("pl")
    book.add_author("Bruno Schulz")
    book.add_metadata("DC", "publisher", "Fundacja Wolne Lektury")
    items = []
    for name, content in pages.items():
        item = epub.EpubHtml(title=name, file_name=f"EPUB/{name}", lang="pl")
        item.content = content
        book.add_item(item)
        items.append(item)
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav", *items]
    epub.write_epub(source, book)
    return source


def _note_number(number: int) -> str:
    return (
        f'<a class="anchor" id="anchor-{number}" href="annotations.xhtml#annotation-{number}">'
        f"<sup>{number}</sup></a>"
    )


def _note(number: int, text: str) -> str:
    return (
        f'<div id="annotation-{number}" class="annotation">'
        f'<a href="part1.xhtml#anchor-{number}">{number}</a>. {text}</div>'
    )


def test_the_librarys_own_notes_and_their_numbers_are_not_the_book(tmp_path) -> None:
    # Sklepy cynamonowe: 349 notes by the library's editors, "Pomona1 z ognia dnia
    # rozżagwionego2" in 161 paragraphs and "Pan175" as a chapter title
    source = _wolne_lektury(
        tmp_path,
        {
            "part1.xhtml": (
                f'<h2 class="intitle">Pan{_note_number(1)}</h2>'
                f"<p>Adela wracała jak Pomona{_note_number(2)} z ognia dnia"
                f" rozżagwionego{_note_number(3)}, jak pisałem{_note_number(4)}.</p>"
            ),
            "annotations.xhtml": (
                '<div id="footnotes"><h2>Przypisy:</h2>'
                + _note(1, "Pan — bóg lasów. [przypis edytorski]")
                + _note(2, "Pomona — bogini urodzaju. [przypis edytorski]")
                + _note(3, "rozżagwiony — płonący. [przypis redakcyjny]")
                + _note(4, "W pierwszym wydaniu. [przypis autorski]")
                + "</div>"
            ),
        },
    )

    artifact = ingest_epub(source, edition_slug="sklepy-pl", work_slug="sklepy")

    assert [(block.type, block.text) for block in artifact.blocks] == [
        ("heading", "Pan"),
        ("paragraph", "Adela wracała jak Pomona z ognia dnia rozżagwionego, jak pisałem."),
        # the author's own note is the book: under its paragraph, with no number to follow
        ("footnote", "W pierwszym wydaniu."),
    ]
    assert "wolne_lektury_notes_dropped" in [w.code for w in artifact.warnings]


def test_the_authors_notes_stand_under_their_paragraphs_in_order(tmp_path) -> None:
    # W pustyni i w puszczy: 57 notes by Sienkiewicz, "Szlachetna26 Fatma", "Allach akbar27!"
    source = _wolne_lektury(
        tmp_path,
        {
            "part1.xhtml": (
                "<h2>Rozdział I</h2>"
                f"<p>— Szlachetna{_note_number(1)} Fatma zakazała."
                f" — Allach akbar{_note_number(2)}!</p>"
                "<p>Staś milczał.</p>"
            ),
            "annotations.xhtml": (
                '<div id="footnotes"><h2>Przypisy:</h2>'
                + _note(1, "szlachetna — tytuł krewnych Mahdiego. [przypis autorski]")
                + _note(2, "Allach akbar! — „Bóg jest wielki”. [przypis autorski]")
                + "</div>"
            ),
        },
    )

    artifact = ingest_epub(source, edition_slug="pustynia-pl", work_slug="pustynia")

    assert [(block.type, block.text) for block in artifact.blocks] == [
        ("heading", "Rozdział I"),
        ("paragraph", "— Szlachetna Fatma zakazała. — Allach akbar!"),
        ("footnote", "szlachetna — tytuł krewnych Mahdiego."),
        ("footnote", "Allach akbar! — „Bóg jest wielki”."),
        ("paragraph", "Staś milczał."),
    ]


def test_a_book_with_none_but_the_librarys_notes_has_no_notes_chapter(tmp_path) -> None:
    source = _wolne_lektury(
        tmp_path,
        {
            "part1.xhtml": f"<h2>Ptaki</h2><p>Nadeszły żółte dni{_note_number(1)} zimowe.</p>",
            "annotations.xhtml": (
                '<div id="footnotes"><h2>Przypisy:</h2>'
                + _note(1, "żółte dni — tu: dni nudy. [przypis edytorski]")
                + "</div>"
            ),
        },
    )

    artifact = ingest_epub(source, edition_slug="sklepy-pl", work_slug="sklepy")

    assert [block.text for block in artifact.blocks] == ["Ptaki", "Nadeszły żółte dni zimowe."]


def test_a_work_of_a_collection_is_one_chapter_under_its_own_title(tmp_path) -> None:
    # Sierpień came in as chapters "1", "2" and "3": its title stands on a page of its own and
    # each numbered section opens the next page. Long enough that the splitter would cut.
    prose = "<p>" + "W lipcu ojciec mój wyjeżdżał do wód. " * 60 + "</p>"
    source = _wolne_lektury(
        tmp_path,
        {
            "part1.xhtml": '<div class="title-page"><h1 class="title">Sklepy cynamonowe</h1></div>',
            "part2.xhtml": '<h2 class="intitle">Sierpień</h2>',
            "part3.xhtml": f'<h2 class="h3">1</h2>{prose}',
            "part4.xhtml": f'<h2 class="h3">2</h2>{prose}',
            "part5.xhtml": (
                '<h2 class="intitle">Traktat o Manekinach</h2>'
                f'<h2 class="insubtitle">Ciąg dalszy</h2>{prose}'
            ),
        },
    )

    artifact = ingest_epub(source, edition_slug="sklepy-pl", work_slug="sklepy")

    headings = [
        (block.chapter, block.text, bool(block.attributes.get("part")))
        for block in artifact.blocks
        if block.type == "heading"
    ]
    assert headings == [
        (0, "Sklepy cynamonowe", True),  # the collection's title page, a label
        (0, "Sierpień", False),
        (0, "1", False),
        (0, "2", False),
        (1, "Traktat o Manekinach. Ciąg dalszy", False),
    ]
    assert {block.chapter for block in artifact.blocks} == {0, 1}
    assert "wolne_lektury_works_joined" in [w.code for w in artifact.warnings]


def test_a_single_work_keeps_its_chapters(tmp_path) -> None:
    # a novel has no work titles inside it; its headings are its chapters, as before
    source = _wolne_lektury(
        tmp_path,
        {
            "part1.xhtml": '<h2 class="h3">Rozdział I</h2><p>Pierwszy.</p>',
            "part2.xhtml": '<h2 class="h3">Rozdział II</h2><p>Drugi.</p>',
        },
    )

    artifact = ingest_epub(source, edition_slug="lalka-pl", work_slug="lalka")

    assert [(block.chapter, block.text) for block in artifact.blocks] == [
        (0, "Rozdział I"),
        (0, "Pierwszy."),
        (1, "Rozdział II"),
        (1, "Drugi."),
    ]


def test_a_story_that_opens_under_its_title_gets_the_number_its_first_part_lacks(
    tmp_path,
) -> None:
    # Latarnik: its title, the first part without a number, then "II" and "III". A chapter
    # named after its book is read as a title page: 43% of the story stood outside its level.
    source = _wolne_lektury(
        tmp_path,
        {
            "part1.xhtml": '<h2 class="intitle">Latarnik</h2><p>Pewnego razu zdarzyło się.</p>',
            "part2.xhtml": '<h2 class="h3">II</h2><p>Skawiński był to człowiek.</p>',
            "part3.xhtml": '<h2 class="h3">III</h2><p>Rozpoczęły się dni.</p>',
        },
    )

    artifact = ingest_epub(source, edition_slug="latarnik-pl", work_slug="latarnik")

    assert [
        (block.chapter, block.type, block.text, bool(block.attributes.get("part")))
        for block in artifact.blocks
    ] == [
        (0, "heading", "Latarnik", True),
        (0, "heading", "I", False),
        (0, "paragraph", "Pewnego razu zdarzyło się.", False),
        (1, "heading", "II", False),
        (1, "paragraph", "Skawiński był to człowiek.", False),
        (2, "heading", "III", False),
        (2, "paragraph", "Rozpoczęły się dni.", False),
    ]


BREAK = '<p class="spacer">\xa0</p>'


def test_a_text_with_no_headings_is_cut_at_its_authors_breaks(tmp_path) -> None:
    # Król Maciuś Pierwszy: no chapter headings, 53 blank lines between its chapters. They were
    # dropped as empty paragraphs and the book cut by size into 22 pieces of 150 paragraphs.
    def chapter(number: int) -> str:
        return f"<p>Rozdział {number} zaczyna się tutaj.</p><p>{'Maciuś myślał długo. ' * 160}</p>"

    source = _wolne_lektury(
        tmp_path,
        {
            "part1.xhtml": (
                '<div id="book-text">'
                '<h2 class="intitle">Król Maciuś Pierwszy</h2><h2 class="insubtitle">Powieść</h2>'
                "<p>Więc kiedy byłem taki, jak na tej fotografii.</p>"
                + BREAK
                + BREAK.join(chapter(number) for number in range(1, 7))
                + BREAK
                + "<p>Koniec.</p></div>"
            ),
        },
    )

    artifact = ingest_epub(source, edition_slug="macius-pl", work_slug="macius")

    opening = [(b.type, b.text[:32], bool(b.attributes.get("part"))) for b in artifact.blocks[:5]]
    assert opening == [
        ("heading", "Król Maciuś Pierwszy", True),  # the book's title, naming no chapter
        ("heading", "Powieść", True),
        ("paragraph", "Więc kiedy byłem taki, jak na te", False),  # the preface opens chapter 1
        ("separator", "", False),
        ("paragraph", "Rozdział 1 zaczyna się tutaj.", False),
    ]
    starts = {}
    for block in artifact.blocks:
        if block.type == "paragraph" and block.text.startswith("Rozdział"):
            starts[block.text[:10]] = block.chapter
    assert starts == {f"Rozdział {number}": number - 1 for number in range(1, 7)}
    closing = [(b.chapter, b.type, b.text) for b in artifact.blocks[-2:]]
    assert closing == [(5, "separator", ""), (5, "paragraph", "Koniec.")]
    assert "wolne_lektury_cut_at_breaks" in [w.code for w in artifact.warnings]


def test_a_break_inside_a_chapter_stays_in_the_text(tmp_path) -> None:
    # W pustyni i w puszczy has its chapters at headings and ten breaks inside them
    source = _wolne_lektury(
        tmp_path,
        {
            "part1.xhtml": (
                '<h2 class="h3">Rozdział I</h2><p>Staś milczał.</p>'
                + BREAK
                + "<p>Nazajutrz ruszyli dalej.</p>"
            ),
        },
    )

    artifact = ingest_epub(source, edition_slug="pustynia-pl", work_slug="pustynia")

    assert [(block.chapter, block.type, block.text) for block in artifact.blocks] == [
        (0, "heading", "Rozdział I"),
        (0, "paragraph", "Staś milczał."),
        (0, "separator", ""),
        (0, "paragraph", "Nazajutrz ruszyli dalej."),
    ]


def test_verse_set_with_line_breaks_and_no_paragraphs_is_read_as_stanzas(tmp_path) -> None:
    # Os Lusíadas on Gutenberg: a <div> with 2,656 <br> and not one <p>; it came in as 300 chars
    source = _book(
        tmp_path,
        [
            "<div><h3>Canto Sétimo</h3><br/> 1<br/> Já se viam chegados junto à terra,<br/>"
            " Que desejada já de tantos fora,<br/> Que entre as correntes Indicas se encerra,<br/>"
            "<br/> 2<br/> A vós, ó geração de Luso, digo,<br/> Que tão pequena parte sois no mundo;"
            "<br/> Não digo ainda no mundo, mas no amigo<br/></div>"
        ],
    )

    artifact = ingest_epub(source, edition_slug="lus-pt", work_slug="lus")

    assert [block.type for block in artifact.blocks] == [
        BlockType.HEADING,
        BlockType.VERSE_STANZA,
        BlockType.VERSE_STANZA,
    ]
    assert artifact.blocks[1].text.split("\n") == [
        "1",
        "Já se viam chegados junto à terra,",
        "Que desejada já de tantos fora,",
        "Que entre as correntes Indicas se encerra,",
    ]


def test_plain_text_born_prose_with_blank_lines_is_read_as_paragraphs(tmp_path) -> None:
    long = "Toto je dlouhý řádek prózy, který se láme na konci řádku jako v textovém souboru. "
    source = _book(
        tmp_path,
        [f"<div><h2>I</h2>\n{long}\n{long}\n\n{long}\n{long}\n</div>"],
    )

    artifact = ingest_epub(source, edition_slug="rur-cs", work_slug="rur")

    assert [block.type for block in artifact.blocks] == [
        BlockType.HEADING,
        BlockType.PARAGRAPH,
        BlockType.PARAGRAPH,
    ]
    assert artifact.blocks[1].text == f"{long.strip()} {long.strip()}"


def test_prose_typed_a_printed_line_to_a_line_is_not_read_as_verse(tmp_path) -> None:
    # Os Maias on Gutenberg: no <p>, <br><br> between the paragraphs, and inside a paragraph
    # every printed line of 1888 on a line of the file. It came in as 4,572 "stanzas", 86% of
    # the book, which no level may rewrite; an empty page span on a line of its own cut 567
    # paragraphs in two
    source = _book(
        tmp_path,
        [
            "<div><h3>II\n</h3>\n<br/>\n<br/>\n"
            "Pedro e Maria, no entanto, n'uma felicidade de novella,\n"
            "iam descendo a Italia, a pequenas jornadas, só para ir ver\n"
            "<em>lazzaroni</em> engolir\nfios de macarrão. Além\nd'isso,\n"
            '<span class="x-ebookmaker-pageno" title="[40]" id="pgepubid00047"></span>\n'
            "Paris estava seguro.<br/>\n<br/>\n"
            "—Então, Villaça, o Saldanha lá foi\ndemittido do\nPaço?...<br/>\n<br/>\n"
            "E não se fallou mais de Pedro da Maia.<br/>\n</div>"
        ],
    )

    artifact = ingest_epub(source, edition_slug="maias-pt", work_slug="maias")

    assert [(block.type, block.text) for block in artifact.blocks] == [
        (BlockType.HEADING, "II"),
        (
            BlockType.PARAGRAPH,
            "Pedro e Maria, no entanto, n'uma felicidade de novella, iam descendo a Italia, a "
            "pequenas jornadas, só para ir ver lazzaroni engolir fios de macarrão. Além d'isso, "
            "Paris estava seguro.",
        ),
        (BlockType.PARAGRAPH, "—Então, Villaça, o Saldanha lá foi demittido do Paço?..."),
        (BlockType.PARAGRAPH, "E não se fallou mais de Pedro da Maia."),
    ]


def test_verse_typed_with_line_breaks_keeps_its_lines_whatever_the_file_wraps(tmp_path) -> None:
    source = _book(
        tmp_path,
        [
            "<div><h3>Canto</h3>\nJá se viam chegados junto à terra,<br/>\n"
            "Que desejada já\nde tantos fora,<br/>\n<br/>\n"
            "A vós, ó geração de Luso, digo,<br/>\nQue tão pequena parte sois no mundo;<br/>\n"
            "</div>"
        ],
    )

    artifact = ingest_epub(source, edition_slug="lus-pt", work_slug="lus")

    assert [block.text for block in artifact.blocks if block.type == BlockType.VERSE_STANZA] == [
        "Já se viam chegados junto à terra,\nQue desejada já de tantos fora,",
        "A vós, ó geração de Luso, digo,\nQue tão pequena parte sois no mundo;",
    ]


def test_a_song_quoted_in_one_span_keeps_its_lines(tmp_path) -> None:
    # Boule de Suif: the Marseillaise inside a <span>, a <br> after each line and the last
    # one outside it; a line the file wraps is still one line
    source = _book(
        tmp_path,
        [
            "<h2>I</h2><p>Parfois même il fredonnait les paroles:</p>"
            '<div style="margin-left: 120px;"><span class="xhtml_big">Amour sacré\n'
            "de la patrie,<br/>\nConduis, soutiens, nos bras vengeurs,<br/>\n"
            "Liberté, liberté chérie,<br/>\nCombats avec tes défenseurs!</span><br/>\n</div>"
            "<p>On fuyait plus vite.</p>"
        ],
    )

    artifact = ingest_epub(source, edition_slug="bds-fr", work_slug="bds")

    assert [(block.type, block.text) for block in artifact.blocks][2] == (
        BlockType.VERSE_STANZA,
        "Amour sacré de la patrie,\nConduis, soutiens, nos bras vengeurs,\n"
        "Liberté, liberté chérie,\nCombats avec tes défenseurs!",
    )


def test_a_page_number_between_two_lines_does_not_end_the_paragraph(tmp_path) -> None:
    long = "Toto je dlouhý řádek prózy, který se láme na konci řádku jako v textovém souboru."
    source = _book(
        tmp_path,
        [
            f'<div><h2>I</h2>\n{long}\n<span class="pagenum">[pg 5]</span>\n{long}\n\n'
            f'{long}\n<a id="Page_6"></a>\n{long}\n[7]\n{long}\n\n'
            f'<span class="pageno"></span>\n{long}\n</div>'
        ],
    )

    artifact = ingest_epub(source, edition_slug="rur-cs", work_slug="rur")

    assert [block.text for block in artifact.blocks] == [
        "I",
        f"{long} {long}",
        f"{long} {long} {long}",
        long,
    ]


def test_a_novel_that_still_comes_out_as_verse_is_called_unreadable(tmp_path) -> None:
    # a transcription that ends every printed line with <br>: the markup says lines, so lines
    # they are, and the shape of the whole says they are not a poet's
    from almonium_studio.sources.source_shape import measure, unreadable

    printed = (
        "A casa que os Maias vieram habitar em Lisboa, no<br/>"
        "outono de 1875, era conhecida na visinhança da<br/>"
        "rua de S. Francisco de Paula, e em todo o bairro<br/>"
        "das Janellas Verdes, pela casa do Ramalhete."
    )
    source = _book(tmp_path, ["<div><h2>I</h2>" + "<br/><br/>".join([printed] * 80) + "</div>"])

    artifact = ingest_epub(source, edition_slug="maias-pt", work_slug="maias")
    metrics = measure(artifact)

    assert metrics["verse_word_share"] == 1.0 and metrics["verse_lines"] == 320
    assert unreadable(metrics) == (
        "The file sets its prose as verse: 100% of the words stand in 320 short lines, 25% of "
        "them ending on punctuation and 75% starting in lower case."
    )


def test_a_play_is_not_cut_at_every_speaker(tmp_path) -> None:
    # Palvelusväkeä: 307 chapters called PEKKA and HANNA
    speeches = "".join(f"<h3>{name}</h3><p>{_prose(40)}</p>" for name in ["PEKKA", "HANNA"] * 40)
    source = _book(
        tmp_path, [f"<h2>ENSIMMÄINEN NÄYTÖS</h2>{speeches}<h2>TOINEN NÄYTÖS</h2>{speeches}"]
    )

    artifact = ingest_epub(source, edition_slug="play-fi", work_slug="play")

    assert len({block.chapter for block in artifact.blocks}) == 2


def test_a_book_laid_out_in_one_table_is_still_cut_at_its_headings(tmp_path) -> None:
    # R.U.R. on Gutenberg: the whole play inside a centred table
    acts = "".join(
        f"<h2>{name}</h2>" + "".join(f"<p>{_prose(60)}</p>" for _ in range(30))
        for name in ("PŘEDEHRA", "DĚJSTVÍ PRVNÍ", "DĚJSTVÍ DRUHÉ")
    )
    source = _book(tmp_path, [f"<div><table><tbody><tr><td>{acts}</td></tr></tbody></table></div>"])

    artifact = ingest_epub(source, edition_slug="rur-cs", work_slug="rur")

    chapters = _chapters(artifact)
    assert [blocks[0].text for blocks in chapters.values()] == [
        "PŘEDEHRA",
        "DĚJSTVÍ PRVNÍ",
        "DĚJSTVÍ DRUHÉ",
    ]


def test_loose_verse_of_a_whole_book_is_cut_by_size_between_stanzas(tmp_path) -> None:
    # the Greek Iliad: 630,000 characters of verse parted by <br>, no paragraphs, two headings
    stanza = "<br/>".join(
        f"Line {n} of the song of wrath and of the shining helmets" for n in range(8)
    )
    text = "<br/><br/>".join(stanza for _ in range(260))  # about 130,000 characters
    source = _book(tmp_path, [f"<div><h2>ΡΑΨΩΔΙΑ Α</h2><br/>{text}</div>"])

    artifact = ingest_epub(source, edition_slug="iliad-el", work_slug="iliad")

    chapters = _chapters(artifact)
    sizes = [sum(len(block.text) for block in blocks) for blocks in chapters.values()]
    assert len(chapters) >= 5 and max(sizes) < 25_000
    assert all(
        block.type in (BlockType.HEADING, BlockType.VERSE_STANZA) for block in artifact.blocks
    )
    # no stanza was torn: every stanza block still has its eight lines
    assert all(
        block.attributes.get("line_count") == 8
        for block in artifact.blocks
        if block.type == BlockType.VERSE_STANZA
    )


def test_a_poem_laid_out_as_a_numbered_table_is_read_line_by_line_and_cut_by_size(tmp_path) -> None:
    # the Greek Iliad on Gutenberg: a title page, then one table of 13,989 rows, a number and a line
    verse = "of the song of wrath and shining helms"
    rows = "".join(
        f"<tr><td>{n if n % 5 == 0 else ''}</td><td>Line {n} {verse}</td></tr>"
        for n in range(1, 2001)
    )
    source = _book(tmp_path, [f"<h1>ΙΛΙΑΔΑ</h1><p>ΤΟΥ</p><table><tbody>{rows}</tbody></table>"])

    artifact = ingest_epub(source, edition_slug="iliad-el", work_slug="iliad")

    lines = [block for block in artifact.blocks if block.type == BlockType.VERSE_LINE]
    assert len(lines) == 2000
    assert lines[4].text == f"Line 5 {verse}"  # the number is dropped
    chapters = _chapters(artifact)
    assert len(chapters) >= 4
    assert max(sum(len(block.text) for block in blocks) for blocks in chapters.values()) < 25_000


def test_an_edition_records_the_cut_that_made_it(tmp_path) -> None:
    import re

    from almonium_studio.ingest.common import INGEST_VERSION, _rules_digest

    source = _book(tmp_path, ["<h2>I</h2><p>Words.</p>"])
    artifact = ingest_epub(source, edition_slug="cut-de", work_slug="cut")
    assert artifact.processor_version.endswith(f"+{INGEST_VERSION}")
    # the cut is named after the code that made it, the same on every run of the same code
    assert re.fullmatch(r"cut-[0-9a-f]{12}", INGEST_VERSION)
    assert _rules_digest() == _rules_digest()


def test_printed_page_numbers_in_loose_text_are_not_words(tmp_path) -> None:
    # Der Untertan on Gutenberg: "[pg 5]" between the paragraphs, 132 of them
    source = _book(
        tmp_path,
        [
            '<div><h2>I</h2>\n<span class="pagenum">[pg 5]</span>\n'
            "Diederich Heßling war ein weiches Kind, das am liebsten träumte.\n\n"
            '<a id="Page_6"></a>[6]\nEr fürchtete sich vor allem.\n</div>'
        ],
    )

    artifact = ingest_epub(source, edition_slug="unt-de", work_slug="unt")

    assert [block.text for block in artifact.blocks] == [
        "I",
        "Diederich Heßling war ein weiches Kind, das am liebsten träumte.",
        "Er fürchtete sich vor allem.",
    ]


def test_a_page_number_set_as_a_paragraph_is_not_a_paragraph(tmp_path) -> None:
    source = _book(
        tmp_path,
        ['<h2>I</h2><p class="pagenum">[pg 10]</p><p>Words.</p><p>[11]</p><p>More words.</p>'],
    )

    artifact = ingest_epub(source, edition_slug="pg-de", work_slug="pg")

    assert [block.text for block in artifact.blocks] == ["I", "Words.", "More words."]


def test_epub_omits_tagged_print_pages_but_keeps_footnotes_and_joined_words(tmp_path):
    chapter = epub.EpubHtml(title="Book", file_name="book.xhtml", lang="de")
    chapter.content = (
        '<p><span class="pagenum">76</span></p>'
        '<p>nicht einmal <span class="pageNum"><a>[79]</a></span>mehr Beifall [12].</p>'
        '<p>like<span class="tei tei-pb">[pg 400]</span>wise, with '
        '<span role="doc-pagebreak">42</span>one meeting.</p>'
    )
    artifact = ingest_epub(
        _cover_epub(tmp_path, cover_page=SVG_COVER, extra=(chapter,)),
        edition_slug="print-pages-de-orig",
        work_slug="print-pages",
    )
    assert "76" not in [block.text for block in artifact.blocks]
    assert [block.text for block in artifact.blocks[:2]] == [
        "nicht einmal mehr Beifall [12].",
        "likewise, with one meeting.",
    ]


def test_a_school_edition_loses_its_line_numbers(tmp_path) -> None:
    # Gutenberg 29506, El sombrero de tres picos: every fifth line of the printed page
    source = _book(
        tmp_path,
        [
            "<h2>I</h2><p>hace ya más de treinta y           "
            '<span class="linenum">1-15</span><br/>\ncinco años, del 1-15 de mayo.</p>'
        ],
    )

    artifact = ingest_epub(source, edition_slug="hat-es", work_slug="hat")

    assert artifact.blocks[1].text == "hace ya más de treinta y cinco años, del 1-15 de mayo."


def test_epub_drops_digital_notice_before_chapter_splitting(tmp_path):
    first = epub.EpubHtml(title="Book", file_name="book.xhtml", lang="de")
    first.content = (
        "<h1>There are several editions of this ebook in the Project Gutenberg collection. "
        "Various characteristics of each ebook are listed to aid in selecting the preferred file."
        "</h1><h2>Actual book title</h2><p>This eBook was produced by Carlo Traverso.</p>"
        "<p>This e-text was produced from Project Runeberg’s digital facsimile edition "
        "of an earlier book.</p>"
        "<p>Project Runeberg publishes free digital editions of Nordic literature. "
        "Learn more at http://runeberg.org/</p>"
        "<p>Transcriber's Note: The original spelling is retained.</p><p>Actual prose.</p>"
    )
    artifact = ingest_epub(
        _cover_epub(tmp_path, cover_page=SVG_COVER, extra=(first,)),
        edition_slug="digital-note-de-orig",
        work_slug="digital-note",
    )
    assert [block.text for block in artifact.blocks[:3]] == [
        "Actual book title",
        "Transcriber's Note: The original spelling is retained.",
        "Actual prose.",
    ]


def _kept(artifact) -> list[str]:
    return [notice.message for notice in artifact.warnings if notice.code == "text_without_a_rule"]


def test_the_hours_of_a_day_set_in_a_table_are_words_and_not_line_numbers(tmp_path) -> None:
    # The Great Gatsby: young Gatsby's schedule came in as "Rise from bed a.m."
    rows = (("Rise from bed", "6:00", "a.m."), ("Work", "8:30–4:30", "p.m."))
    table = "".join(
        "<tr>" + "".join(f"<td>{cell}</td>" for cell in cells) + "</tr>" for cells in rows
    )
    source = _book(tmp_path, [f"<h2>IX</h2><p>And underneath:</p><table>{table}</table>"])

    artifact = ingest_epub(source, edition_slug="gatsby-en", work_slug="gatsby")

    assert [block.text for block in artifact.blocks][2:] == [
        "Rise from bed 6:00 a.m.",
        "Work 8:30–4:30 p.m.",
    ]


def test_a_sum_set_in_a_table_is_kept(tmp_path) -> None:
    # Through the Looking-Glass: Alice works 365 - 1 for Humpty Dumpty, a digit to a cell
    source = _book(
        tmp_path,
        [
            "<h2>VI</h2><p>She worked the sum for him:</p><table>"
            "<tr><td>3</td><td>6</td><td>5</td></tr><tr><td/><td/><td>1</td></tr>"
            '<tr><td colspan="3"/></tr><tr><td>3</td><td>6</td><td>4</td></tr></table>'
        ],
    )

    artifact = ingest_epub(source, edition_slug="alice-en", work_slug="alice")

    assert [block.text for block in artifact.blocks][2:] == ["365", "1", "364"]


def test_a_stanza_set_whole_into_a_table_cell_keeps_its_lines(tmp_path) -> None:
    # The Fall of the House of Usher: "The Haunted Palace"
    source = _book(
        tmp_path,
        [
            "<h2>USHER</h2><table><tr><td>I.</td><td/></tr><tr><td> </td>"
            "<td>In the greenest of our valleys,<br/> By good angels tenanted,<br/>"
            " Once a fair and stately palace—</td></tr></table>"
        ],
    )

    artifact = ingest_epub(source, edition_slug="usher-en", work_slug="usher")

    stanza = artifact.blocks[-1]
    assert stanza.type == BlockType.VERSE_STANZA
    assert stanza.text.split("\n") == [
        "In the greenest of our valleys,",
        "By good angels tenanted,",
        "Once a fair and stately palace—",
    ]
    assert stanza.attributes["line_count"] == 3


@pytest.mark.parametrize(
    ("stanza", "line"), [("poetry", "verse"), ("poem", "vers"), ("tei tei-lg", "tei tei-l")]
)
def test_a_song_with_an_element_to_every_line_is_one_stanza(tmp_path, stanza, line) -> None:
    source = _book(
        tmp_path,
        [
            "<h2>II</h2><p>Il chantait:</p>"
            f'<div class="{stanza}"><div class="{line}">Mes souliers sont rouges…</div>'
            f'<div class="{line}">Adieu, <i>mes amours</i>…</div></div><p>Puis il se tut.</p>'
        ],
    )

    artifact = ingest_epub(source, edition_slug="song-fr", work_slug="song")

    assert [(block.type.value, block.text) for block in artifact.blocks][2:] == [
        ("verse_stanza", "Mes souliers sont rouges…\nAdieu, mes amours…"),
        ("paragraph", "Puis il se tut."),
    ]


def test_a_paragraph_named_after_its_printed_page_is_the_authors(tmp_path) -> None:
    source = _book(
        tmp_path,
        [
            '<h2>I</h2><p id="Page_12">He went out and did not come back.</p>'
            '<p id="Page_13">[13]</p>'
        ],
    )

    artifact = ingest_epub(source, edition_slug="page-en", work_slug="page")

    assert [block.text for block in artifact.blocks][1:] == ["He went out and did not come back."]
    assert not _kept(artifact)


def test_text_no_rule_has_a_place_for_is_kept_where_it_stands(
    tmp_path, monkeypatch, caplog
) -> None:
    from almonium_studio.ingest import common

    # a rule that forgets: every row of a table is passed over, as the songs of Rouge were
    monkeypatch.setattr(common, "normalize_text", _without_songs(common.normalize_text))
    source = _book(
        tmp_path,
        [
            "<h2>I</h2><p>Oui.</p><table><tr><td>Souvent femme varie,</td></tr>"
            "<tr><td>Bien fol qui s'y fie.</td></tr></table><p>Oui.</p><p>Il se tut.</p>",
            "<h2>II</h2><p>Le lendemain.</p><table><tr><td>Souvent femme varie.</td></tr></table>",
        ],
    )

    artifact = ingest_epub(source, edition_slug="rouge-fr", work_slug="rouge")

    assert [(block.block_id, block.seq, block.text) for block in artifact.blocks] == [
        ("c0.h1", 1, "I"),
        ("c0.p2", 2, "Oui."),
        ("c0.p3", 3, "Souvent femme varie,"),
        ("c0.p4", 4, "Bien fol qui s'y fie."),
        ("c0.p5", 5, "Oui."),
        ("c0.p6", 6, "Il se tut."),
        ("c1.h1", 1, "II"),
        ("c1.p2", 2, "Le lendemain."),
        ("c1.p3", 3, "Souvent femme varie."),
    ]
    assert len(_kept(artifact)) == 2
    assert "Bien fol qui s'y fie." in caplog.text  # and somebody hears of it


def _without_songs(read):
    def forgetful(tag):
        return "" if tag.name == "td" else read(tag)

    return forgetful


def test_what_stands_beside_a_text_cut_by_size_stays_with_it(tmp_path) -> None:
    # the title page before the one table the Iliad is laid out in, and a line after it
    rows = "".join(
        f"<tr><td>Line {n} of the song of wrath and helms</td></tr>" for n in range(2000)
    )
    source = _book(
        tmp_path,
        [f"<p>HOMER</p><p>THE ILIAD</p><table><tbody>{rows}</tbody></table><p>THE END</p>"],
    )

    artifact = ingest_epub(source, edition_slug="iliad-en", work_slug="iliad")

    texts = [block.text for block in artifact.blocks]
    assert texts[:3] == ["HOMER", "THE ILIAD", "Line 0 of the song of wrath and helms"]
    assert texts[-1] == "THE END"
    assert not _kept(artifact)
