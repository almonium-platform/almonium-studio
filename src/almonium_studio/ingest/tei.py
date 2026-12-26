"""TEI P5 source adapter, including the ELTeC customization."""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path
from xml.etree.ElementTree import Element

from defusedxml import ElementTree

from almonium_studio import ingest_processor_version
from almonium_studio.ingest.chapter_split import SIZE_SPLIT_TARGET_CHARS, UNSPLIT_DOCUMENT_CHARS
from almonium_studio.ingest.common import BlockBuilder, sha256_file
from almonium_studio.ingest.completeness import keep_what_is_left_out, tei_text
from almonium_studio.ingest.text_marks import without_marks
from almonium_studio.models import (
    BlockType,
    BookArtifact,
    EditionMetadata,
    IngestionWarning,
    SourceMetadata,
)

TEI_NAMESPACE = "http://www.tei-c.org/ns/1.0"
XML_NAMESPACE = "http://www.w3.org/XML/1998/namespace"
XML_ID = f"{{{XML_NAMESPACE}}}id"
XML_LANG = f"{{{XML_NAMESPACE}}}lang"
NS = {"tei": TEI_NAMESPACE}


def _local_name(element: Element) -> str:
    return element.tag.rsplit("}", 1)[-1]


def _normalized_text(element: Element) -> str:
    return re.sub(r"\s+", " ", "".join(element.itertext())).strip()


def _first_text(root: Element, path: str) -> str | None:
    element = root.find(path, NS)
    if element is None:
        return None
    return _normalized_text(element) or None


def _sections(text: Element) -> list[Element]:
    """Flatten structural wrappers while retaining their own headings/content."""

    sections: list[Element] = []
    content_tags = {
        "head",
        "p",
        "quote",
        "lg",
        "l",
        "note",
        "sp",
        "opener",
        "closer",
        "trailer",
        "figure",
        "milestone",
        "space",
    }

    def collect(container: Element) -> None:
        divisions = [child for child in container if _local_name(child) == "div"]
        if any(_local_name(child) in content_tags for child in container):
            sections.append(container)
        for division in divisions:
            collect(division)

    for part_name in ("front", "body", "back"):
        part = text.find(f"tei:{part_name}", NS)
        if part is not None:
            collect(part)
    return sections


# DraCor's plays mark every change of who is on stage as a division of its own
# (``<div type="configuration">``): Вишнёвый сад has 74 of them in its four acts, and each came
# in as a chapter without a name. They are no division of the play; their text is the act's.
_NOT_A_DIVISION = frozenset({"configuration"})


def _fold_stage_configurations(container: Element) -> None:
    """Put the content of divisions that divide nothing back into the division around them."""

    children = list(container)
    for child in children:
        _fold_stage_configurations(child)
    if not any(
        _local_name(child) == "div" and child.get("type") in _NOT_A_DIVISION for child in children
    ):
        return
    for child in children:
        container.remove(child)
    for child in children:
        if _local_name(child) == "div" and child.get("type") in _NOT_A_DIVISION:
            container.extend(list(child))
        else:
            container.append(child)


def _gather_notes(container: Element) -> None:
    """Make one division of the notes that stand one to a division, side by side.

    ELTeC's Тіні забутих предків keeps each of its 29 footnotes in a ``<div type="notes">`` of
    its own at the back, and each came in as a chapter of forty characters.
    """

    first = None
    for child in list(container):
        _gather_notes(child)
        if _local_name(child) != "div" or child.get("type") != "notes":
            first = None
        elif first is None:
            first = child
        else:
            first.extend(list(child))
            container.remove(child)


# Where an author parted a text that has no chapters: a part is closed there once it is this
# share of SIZE_SPLIT_TARGET_CHARS, and between any two paragraphs once it is half as long again.
PART_AT_A_BREAK = 0.75
PART_AT_MOST = 1.5
_AUTHORS_BREAK = frozenset({"milestone", "space"})


def _cut_by_size(section: Element) -> list[Element]:
    """A long division with no divisions inside it, in parts of about SIZE_SPLIT_TARGET_CHARS.

    ELTeC's В неділю рано зілля копала and Записки кирпатого Мефістофеля have no chapters: the
    body is 2,000 paragraphs parted only by the author's breaks, and came in as one chapter of
    57,000 and 73,000 words. As in an EPUB with no chapter headings (``split_by_size``), such a
    text is cut between its paragraphs, and here at the author's own breaks where there are
    any: the break at a cut is the cut. ``[section]`` comes back where nothing is to be cut.
    """

    if any(_local_name(child) == "div" for child in section):
        return [section]
    if len(_own_text(section)) <= UNSPLIT_DOCUMENT_CHARS:
        return [section]
    parts: list[list[Element]] = [[]]
    size = 0
    for child in section:
        breaks = _local_name(child) in _AUTHORS_BREAK
        length = len(_normalized_text(child))
        if breaks and size >= PART_AT_A_BREAK * SIZE_SPLIT_TARGET_CHARS:
            parts.append([])
            size = 0
            continue
        if size and size + length > PART_AT_MOST * SIZE_SPLIT_TARGET_CHARS:
            parts.append([])
            size = 0
        parts[-1].append(child)
        size += length
    parts = [part for part in parts if any(_normalized_text(child) for child in part)]
    if len(parts) < 2:
        return [section]
    pieces = []
    for part in parts:
        piece = Element(section.tag, dict(section.attrib))
        piece.extend(part)
        pieces.append(piece)
    return pieces


def _own_text(section: Element) -> str:
    """Text a section holds itself; nested divisions are sections of their own."""

    parts = [section.text or ""]
    for child in section:
        if _local_name(child) != "div":
            parts.append("".join(child.itertext()))
        parts.append(child.tail or "")
    return re.sub(r"\s+", " ", "".join(parts)).strip()


def _verse(element: Element) -> list[str]:
    """The lines of a song or poem with what stands between them: its title, "CHORUS.", or the
    name of its author written straight after the last line."""

    lines: list[str] = []
    verse = False

    def loose(text: str | None) -> None:
        text = re.sub(r"\s+", " ", text or "").strip(" .")
        if any(character.isalpha() for character in text):
            lines.append(text)

    def collect(container: Element) -> None:
        nonlocal verse
        loose(container.text)
        for child in container:
            name = _local_name(child)
            if name in {"l", "label", "stage", "speaker", "head"}:
                verse = verse or name == "l"
                if text := _normalized_text(child):
                    lines.append(text)
            elif name != "p":  # a paragraph of its own
                collect(child)
            loose(child.tail)

    collect(element)
    return lines if verse else []


def _section_ref(section: Element, *, source_name: str, position: int) -> str:
    identifier = section.get(XML_ID)
    if identifier:
        return f"{source_name}#{identifier}"
    kind = section.get("type") or _local_name(section)
    return f"{source_name}:{kind}:{position}"


def _extract_section(
    section: Element,
    *,
    chapter: int,
    source_name: str,
    builder: BlockBuilder,
) -> None:
    references: Counter[str] = Counter()

    def source_ref(element: Element) -> str:
        tag = _local_name(element)
        identifier = element.get(XML_ID)
        if identifier:
            return f"{source_name}#{identifier}"
        references[tag] += 1
        return f"{source_name}:{chapter}:{tag}:{references[tag]}"

    def attributes(element: Element, **extra: object) -> dict[str, object]:
        values: dict[str, object] = {"tei_element": _local_name(element)}
        if element.get("type"):
            values["tei_type"] = element.get("type")
        values.update(extra)
        return values

    def add_text(element: Element, block_type: BlockType, **extra: object) -> None:
        builder.add(
            chapter=chapter,
            block_type=block_type,
            text=_normalized_text(element),
            source_ref=source_ref(element),
            attributes=attributes(element, **extra),
        )

    def visit(element: Element) -> None:
        tag = _local_name(element)

        if tag in {"pb", "lb", "fw"}:
            return
        if tag == "div":
            return  # Nested divisions are emitted as their own sections.
        if tag == "head":
            add_text(element, BlockType.HEADING, level=1)
            return
        if tag == "p":
            add_text(element, BlockType.PARAGRAPH)
            return
        if tag in {"quote", "lg"}:
            lines = _verse(element)
            if lines:
                builder.add(
                    chapter=chapter,
                    block_type=BlockType.VERSE_STANZA,
                    text="\n".join(lines),
                    source_ref=source_ref(element),
                    attributes=attributes(element, line_count=len(lines), quoted=tag == "quote"),
                )
                if tag == "quote":
                    for paragraph in element.iter():
                        if _local_name(paragraph) == "p":
                            add_text(paragraph, BlockType.EPIGRAPH, role="attribution")
            else:
                add_text(element, BlockType.BLOCKQUOTE)
            return
        if tag == "l":
            add_text(element, BlockType.VERSE_LINE)
            return
        if tag == "note":
            add_text(element, BlockType.FOOTNOTE)
            return
        if tag in {"sp", "speaker", "stage"}:
            add_text(element, BlockType.DIALOGUE)
            return
        if tag in {"opener", "closer", "signed", "dateline", "salute", "postscript"}:
            add_text(element, BlockType.LETTER)
            return
        if tag == "trailer":
            add_text(element, BlockType.PARAGRAPH)
            return
        if tag == "figure":
            graphics = [child for child in element.iter() if _local_name(child) == "graphic"]
            description = " ".join(
                text
                for child in element
                if _local_name(child) == "figDesc" and (text := _normalized_text(child))
            )
            image_attributes = attributes(element)
            if description:
                image_attributes["alt"] = description
            for graphic in graphics:
                image_ref = graphic.get("url") or graphic.get("target")
                if image_ref:
                    builder.add(
                        chapter=chapter,
                        block_type=BlockType.IMAGE,
                        source_ref=image_ref,
                        attributes=image_attributes,
                    )
                else:
                    builder.warnings.append(
                        IngestionWarning(
                            code="image_without_source",
                            message="Skipped TEI graphic without a url or target",
                            source_ref=source_ref(graphic),
                            chapter=chapter,
                        )
                    )
            for child in element:
                if _local_name(child) in {"head", "label", "p", "ab"} and _normalized_text(child):
                    add_text(child, BlockType.PARAGRAPH, role="caption")
            return
        if tag in {"milestone", "space"}:
            builder.add(
                chapter=chapter,
                block_type=BlockType.SEPARATOR,
                source_ref=source_ref(element),
                attributes=attributes(element),
            )
            return

        for child in element:
            visit(child)

    for child in section:
        visit(child)


def ingest_tei(
    path: str | Path,
    *,
    edition_slug: str,
    work_slug: str,
    title: str | None = None,
    author: str | None = None,
    language: str | None = None,
    edition_type: str = "original",
    source_edition_slug: str | None = None,
    cefr_level: str | None = None,
    expected_chapters: int | None = None,
) -> BookArtifact:
    """Normalize a TEI P5 document without evaluating external entities."""

    source_path = Path(path)
    root = ElementTree.parse(source_path).getroot()
    if root.tag != f"{{{TEI_NAMESPACE}}}TEI":
        raise ValueError("XML source is not a TEI P5 document")

    title = title or _first_text(root, ".//tei:titleStmt/tei:title")
    author = author or _first_text(root, ".//tei:titleStmt/tei:author")
    language = language or root.get(XML_LANG)
    if not language:
        language_element = root.find(".//tei:langUsage/tei:language", NS)
        if language_element is not None:
            language = language_element.get("ident") or _normalized_text(language_element)
    missing = [
        name
        for name, value in (("title", title), ("author", author), ("language", language))
        if not value
    ]
    if missing:
        raise ValueError(f"TEI metadata is missing {', '.join(missing)}; provide an override")

    text = root.find("tei:text", NS)
    if text is None:
        raise ValueError("TEI document has no text element")
    _fold_stage_configurations(text)
    _gather_notes(text)
    sections = _sections(text)
    if not sections:
        raise ValueError("TEI document contains no supported text sections")

    # Temporary copies carry meaningless file names, so prefer the document's
    # own identifier (ELTeC assigns one to every text) when naming references.
    source_name = root.get(XML_ID) or source_path.name

    builder = BlockBuilder(edition_slug)
    chapter = 0
    for position, section in enumerate(sections):
        previous_count = len(builder.blocks)
        parts = _cut_by_size(section)
        if len(parts) > 1:
            first_chapter = chapter
            for part in parts:
                since = len(builder.blocks)
                _extract_section(part, chapter=chapter, source_name=source_name, builder=builder)
                if len(builder.blocks) == since:
                    continue
                # the parts of a text cut by size are the story, whatever they are called, and
                # each after the first goes on with the one before it
                builder.mark(chapter, since=since, cut="size")
                if chapter > first_chapter:
                    builder.mark(chapter, since=since, continues=True)
                chapter += 1
            builder.warnings.append(
                IngestionWarning(
                    code="long_document_split_by_size",
                    message=(
                        f"Cut a {len(_own_text(section)):,}-character division into "
                        f"{chapter - first_chapter} chapters at about "
                        f"{SIZE_SPLIT_TARGET_CHARS:,} characters, at the author's breaks where "
                        "it has them: it has no chapters of its own"
                    ),
                    source_ref=_section_ref(section, source_name=source_name, position=position),
                    chapter=first_chapter,
                )
            )
            continue
        _extract_section(
            section,
            chapter=chapter,
            source_name=source_name,
            builder=builder,
        )
        if len(builder.blocks) > previous_count:
            chapter += 1
            continue
        # An empty division must not claim a chapter number, or the book ends
        # up with a gap that alignment and the reader both trip over.
        # Text it holds that no rule placed is kept below, and said there.
        if not _own_text(section):
            builder.warnings.append(
                IngestionWarning(
                    code="blank_tei_section",
                    message="Skipped a TEI section with no readable text (page breaks only)",
                    source_ref=_section_ref(section, source_name=source_name, position=position),
                    chapter=chapter,
                )
            )

    if not builder.blocks:
        raise ValueError("TEI document contains no supported content blocks")
    keep_what_is_left_out(
        builder, tei_text(text), since=0, source_ref=source_name, chapter=builder.blocks[0].chapter
    )
    actual_chapters = len({block.chapter for block in builder.blocks})
    if expected_chapters is not None and actual_chapters != expected_chapters:
        builder.warnings.append(
            IngestionWarning(
                code="unexpected_chapter_count",
                message=f"Expected {expected_chapters} chapters, found {actual_chapters}",
                source_ref=str(source_path),
            )
        )

    return BookArtifact(
        processor_version=ingest_processor_version(),
        edition=EditionMetadata(
            edition_slug=edition_slug,
            work_slug=work_slug,
            title=title,
            author=author,
            language=language,
            edition_type=edition_type,
            source_edition_slug=source_edition_slug,
            cefr_level=cefr_level,
            source=SourceMetadata(
                format="tei",
                path=str(source_path),
                sha256=sha256_file(source_path),
                identifier=root.get(XML_ID),
            ),
        ),
        blocks=without_marks(builder.blocks, language),
        warnings=builder.warnings,
    )
