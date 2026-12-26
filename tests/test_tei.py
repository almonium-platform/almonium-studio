from __future__ import annotations

import pytest
from defusedxml.common import DefusedXmlException

from almonium_studio.ingest.source import ingest_source
from almonium_studio.ingest.tei import ingest_tei
from almonium_studio.models import (
    BlockType,
    IngestionWarningSeverity,
    ingestion_warning_severity,
)

TEI_FIXTURE = """<?xml version="1.0" encoding="UTF-8"?>
<TEI xmlns="http://www.tei-c.org/ns/1.0" xml:id="ENG-TEST" xml:lang="en">
  <teiHeader>
    <fileDesc>
      <titleStmt>
        <title>A TEI Novel</title>
        <author>Ada Author</author>
      </titleStmt>
      <publicationStmt><p>Test edition</p></publicationStmt>
      <sourceDesc><p>Test source</p></sourceDesc>
    </fileDesc>
  </teiHeader>
  <text>
    <front>
      <div type="titlepage"><p>Title page</p></div>
    </front>
    <body>
      <div type="group">
        <head>Volume I</head>
        <div type="chapter" xml:id="chapter-one">
          <head>Chapter One</head>
          <p>First <hi>important</hi> paragraph.<pb/> Still the same paragraph.</p>
          <quote><l>A quoted line</l><l>And another</l><p>The Poet.</p></quote>
          <note xml:id="note-one">A note.</note>
        </div>
      </div>
    </body>
  </text>
</TEI>
"""


def test_tei_extracts_metadata_structure_and_semantic_blocks(tmp_path) -> None:
    source = tmp_path / "novel.xml"
    source.write_text(TEI_FIXTURE)

    artifact = ingest_tei(
        source,
        edition_slug="tei-novel-en-orig",
        work_slug="tei-novel",
    )

    assert artifact.edition.title == "A TEI Novel"
    assert artifact.edition.author == "Ada Author"
    assert artifact.edition.language == "en"
    assert artifact.edition.source.format == "tei"
    assert artifact.edition.source.identifier == "ENG-TEST"
    assert [block.chapter for block in artifact.blocks] == [0, 1, 2, 2, 2, 2, 2]
    assert [block.type for block in artifact.blocks] == [
        BlockType.PARAGRAPH,
        BlockType.HEADING,
        BlockType.HEADING,
        BlockType.PARAGRAPH,
        BlockType.VERSE_STANZA,
        BlockType.EPIGRAPH,
        BlockType.FOOTNOTE,
    ]
    assert artifact.blocks[3].text == "First important paragraph. Still the same paragraph."
    assert artifact.blocks[4].text == "A quoted line\nAnd another"
    assert artifact.blocks[5].text == "The Poet."
    assert artifact.blocks[5].attributes["role"] == "attribution"
    assert artifact.blocks[6].source_ref == "ENG-TEST#note-one"


def _tei_with_body(body: str) -> str:
    start = TEI_FIXTURE.index("<body>")
    end = TEI_FIXTURE.index("</body>") + len("</body>")
    return TEI_FIXTURE[:start] + f"<body>{body}</body>" + TEI_FIXTURE[end:]


def test_tei_figure_keeps_alt_as_metadata_and_emits_visible_captions_once(tmp_path):
    source = tmp_path / "illustrated.xml"
    source.write_text(
        _tei_with_body(
            '<div><head>Chapter One</head><figure type="plate">'
            '<graphic url="left.jpg"/><graphic target="right.jpg"/>'
            "<figDesc>A map of the <hi>harbor</hi>.</figDesc>"
            '<head xml:id="caption">The old harbor</head><p>Drawn in 1842.</p>'
            "</figure><p>The story continues.</p></div>"
        )
    )

    artifact = ingest_tei(source, edition_slug="tei-novel-en-orig", work_slug="tei-novel")

    images = [block for block in artifact.blocks if block.type == BlockType.IMAGE]
    assert [image.source_ref for image in images] == ["left.jpg", "right.jpg"]
    assert all(image.text == "" for image in images)
    assert all(image.attributes["alt"] == "A map of the harbor." for image in images)
    captions = [block for block in artifact.blocks if block.attributes.get("role") == "caption"]
    assert [(block.type, block.text) for block in captions] == [
        (BlockType.PARAGRAPH, "The old harbor"),
        (BlockType.PARAGRAPH, "Drawn in 1842."),
    ]
    assert captions[0].source_ref == "ENG-TEST#caption"


def test_a_page_break_only_division_is_a_notice_and_claims_no_chapter(tmp_path) -> None:
    source = tmp_path / "novel.xml"
    source.write_text(
        _tei_with_body(
            '<div type="chapter"><head>One</head><p>Text.</p></div>'
            '<div type="chapter"><p><pb n="182"/></p></div>'
            '<div type="chapter"><head>Two</head><p>More.</p></div>'
        )
    )

    artifact = ingest_tei(source, edition_slug="tei-novel-en-orig", work_slug="tei-novel")

    assert sorted({block.chapter for block in artifact.blocks}) == [0, 1, 2]  # no gap at 2
    assert [w.code for w in artifact.warnings] == ["empty_block_skipped", "blank_tei_section"]
    assert artifact.warnings[1].source_ref == "ENG-TEST:chapter:2"
    assert ingestion_warning_severity("blank_tei_section") == IngestionWarningSeverity.INFO


def test_the_text_of_a_division_no_rule_could_read_is_kept(tmp_path) -> None:
    source = tmp_path / "novel.xml"
    source.write_text(
        _tei_with_body(
            '<div type="chapter"><head>One</head><p>Text.</p></div>'
            '<div type="chapter" xml:id="odd"><p/><list><item>Unplaced words</item></list></div>'
        )
    )

    artifact = ingest_tei(source, edition_slug="tei-novel-en-orig", work_slug="tei-novel")

    assert artifact.blocks[-1].text == "Unplaced words"
    said = [w for w in artifact.warnings if w.code == "text_without_a_rule"]
    assert len(said) == 1 and "Unplaced words" in said[0].message
    assert ingestion_warning_severity("text_without_a_rule") == IngestionWarningSeverity.INFO


def test_a_group_heading_does_not_count_nested_chapter_text_as_its_own(tmp_path) -> None:
    source = tmp_path / "novel.xml"
    source.write_text(
        _tei_with_body(
            '<div type="group"><head/><div type="chapter"><p>Chapter text.</p></div></div>'
        )
    )

    artifact = ingest_tei(source, edition_slug="tei-novel-en-orig", work_slug="tei-novel")

    assert [w.code for w in artifact.warnings] == ["empty_block_skipped", "blank_tei_section"]
    assert [block.chapter for block in artifact.blocks] == [0, 1]


def test_xml_dispatches_to_tei_adapter(tmp_path) -> None:
    source = tmp_path / "novel.xml"
    source.write_text(TEI_FIXTURE)

    artifact = ingest_source(
        source,
        edition_slug="tei-novel-en-orig",
        work_slug="tei-novel",
    )

    assert artifact.edition.source.format == "tei"


def test_tei_rejects_entity_expansion(tmp_path) -> None:
    source = tmp_path / "unsafe.xml"
    source.write_text(
        """<?xml version="1.0"?>
        <!DOCTYPE data [<!ENTITY payload "unsafe">]>
        <TEI xmlns="http://www.tei-c.org/ns/1.0"><text><body><p>&payload;</p></body></text></TEI>
        """
    )

    with pytest.raises(DefusedXmlException):
        ingest_tei(source, edition_slug="unsafe-en-orig", work_slug="unsafe")


def test_what_stands_between_the_lines_of_a_song_is_kept(tmp_path) -> None:
    # Alice lost the line "CHORUS. (In which the cook and the baby joined):—", and The
    # Shadow-Line the name of the poet under its epigraph
    path = tmp_path / "song.xml"
    path.write_text(
        _tei_with_body(
            "<div><head>VI</head><quote><l>And beat him when he sneezes:</l>"
            "<label>CHORUS. (In which the cook joined):—</label><l>Wow! wow! wow!</l></quote>"
            "<quote>—<l>D'autre fois, calme plat, grand miroir</l>"
            "<l>De mon desespoir</l>. —BAUDELAIRE</quote><p>Only the young.</p></div>"
        ),
        encoding="utf-8",
    )

    artifact = ingest_tei(path, edition_slug="song-en", work_slug="song")

    assert [block.text for block in artifact.blocks][1:] == [
        "VI",
        "And beat him when he sneezes:\nCHORUS. (In which the cook joined):—\nWow! wow! wow!",
        "D'autre fois, calme plat, grand miroir\nDe mon desespoir\n—BAUDELAIRE",
        "Only the young.",
    ]
    assert not [notice for notice in artifact.warnings if notice.code.startswith("text_")]


def test_text_outside_every_tei_section_is_kept(tmp_path) -> None:
    path = tmp_path / "list.xml"
    path.write_text(
        _tei_with_body(
            "<div><p>He made a list.</p></div>"
            "<div><list><item>Rise from bed</item><item>Work</item></list></div>"
            "<div><p>He kept to it.</p></div>"
        ),
        encoding="utf-8",
    )

    artifact = ingest_tei(path, edition_slug="list-en", work_slug="list")

    assert [block.text for block in artifact.blocks][1:] == [
        "He made a list.",
        "Rise from bed",
        "Work",
        "He kept to it.",
    ]


def test_a_change_of_who_is_on_stage_is_not_a_chapter(tmp_path) -> None:
    # DraCor's Вишнёвый сад: 74 such divisions in four acts, each read as a nameless chapter
    source = tmp_path / "play.xml"
    source.write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
<TEI xmlns="http://www.tei-c.org/ns/1.0" xml:id="rus000059" xml:lang="ru">
  <teiHeader><fileDesc><titleStmt><title>Вишневый сад</title><author>Чехов</author></titleStmt>
  <publicationStmt><p>DraCor</p></publicationStmt><sourceDesc><p>x</p></sourceDesc></fileDesc>
  </teiHeader>
  <text><body>
    <div type="act"><head>Действие первое</head>
      <div type="configuration"><stage>Входят Дуняша и Лопахин.</stage>
        <sp><speaker>Лопахин.</speaker> <p>Пришел поезд, слава богу.</p></sp></div>
      <div type="configuration"><sp><speaker>Дуняша.</speaker> <p>Скоро два.</p></sp></div>
    </div>
    <div type="act"><head>Действие второе</head>
      <div type="configuration"><sp><speaker>Шарлотта.</speaker> <p>У меня нет паспорта.</p></sp>
      </div>
    </div>
  </body></text>
</TEI>""",
        encoding="utf-8",
    )

    artifact = ingest_tei(source, edition_slug="sad-ru-original", work_slug="sad")

    assert sorted({block.chapter for block in artifact.blocks}) == [0, 1]
    assert [block.text for block in artifact.blocks if block.chapter == 0] == [
        "Действие первое",
        "Входят Дуняша и Лопахин.",
        "Лопахин. Пришел поезд, слава богу.",
        "Дуняша. Скоро два.",
    ]
