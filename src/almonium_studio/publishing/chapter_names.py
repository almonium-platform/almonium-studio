"""No reader is shown a chapter without a name.

A chapter is named by its heading, and the import now finds the names it used to miss
(``ingest/wikisource.py``, ``ingest/chapter_split.py``). Some chapters have none to find, and
the next fault of the import will leave some bare again. Until 25 December 2026 each reader
made up its own: the page said "Chapter 7" in English whatever the book's language, the
website's contents said the same or left the row empty, the phone said "Untitled chapter".

The name is given here, once, as the chapters and the text are served, and never stored: a
chapter's stored title is part of what its readings and its level are filed under.

- A chapter the file names, in a book whose stored titles could not be changed without
  putting paid work out of date, is called what today's import reads there
  (``Chapter.found_title``, ``sources/reread.py``); a level of the book is called the same.
- A later part of a chapter cut by size keeps no name: the row says which part it is
  (``public_chapters.chapter_parts``).
- A chapter that opens with a heading the import kept as a part's label is called by it.
- The pages before the story are called by the book's title, the pages after it "Notes".
- A book that is one text is called by its title.
- Any other chapter is "Chapter 7" in the book's own language, as its named chapters are:
  the seventh chapter of the story, counting the named ones.

A book whose chapters were named in place (``sources/reread.py``) can hold the name twice:
as the chapter's title, and as the opening lines the old import stored as paragraphs. The
text is served without those lines; they are not removed, for the same reason.
"""

from __future__ import annotations

from itertools import groupby
from operator import itemgetter

from almonium_studio.catalog.models import Chapter, ContentBlock, Edition

# "{n}" is the chapter's number.
CHAPTER = {
    "bg": "Глава {n}",
    "ca": "Capítol {n}",
    "cs": "Kapitola {n}",
    "da": "Kapitel {n}",
    "de": "Kapitel {n}",
    "el": "Κεφάλαιο {n}",
    "en": "Chapter {n}",
    "es": "Capítulo {n}",
    "et": "{n}. peatükk",
    "fi": "Luku {n}",
    "fr": "Chapitre {n}",
    "ga": "Caibidil {n}",
    "hr": "Poglavlje {n}",
    "hu": "{n}. fejezet",
    "is": "{n}. kafli",
    "it": "Capitolo {n}",
    "ja": "第{n}章",
    "ko": "제{n}장",
    "lt": "{n} skyrius",
    "lv": "{n}. nodaļa",
    "mk": "Глава {n}",
    "mt": "Kapitlu {n}",
    "nl": "Hoofdstuk {n}",
    "no": "Kapittel {n}",
    "pl": "Rozdział {n}",
    "pt": "Capítulo {n}",
    "ro": "Capitolul {n}",
    "ru": "Глава {n}",
    "sk": "Kapitola {n}",
    "sl": "{n}. poglavje",
    "sr": "Поглавље {n}",
    "sv": "Kapitel {n}",
    "tr": "{n}. Bölüm",
    "uk": "Розділ {n}",
    "zh": "第{n}章",
}
NOTES = {
    "bg": "Бележки",
    "ca": "Notes",
    "cs": "Poznámky",
    "da": "Noter",
    "de": "Anmerkungen",
    "el": "Σημειώσεις",
    "en": "Notes",
    "es": "Notas",
    "et": "Märkused",
    "fi": "Huomautukset",
    "fr": "Notes",
    "ga": "Nótaí",
    "hr": "Bilješke",
    "hu": "Jegyzetek",
    "is": "Athugasemdir",
    "it": "Note",
    "ja": "注",
    "ko": "주",
    "lt": "Pastabos",
    "lv": "Piezīmes",
    "mk": "Белешки",
    "mt": "Noti",
    "nl": "Noten",
    "no": "Noter",
    "pl": "Przypisy",
    "pt": "Notas",
    "ro": "Note",
    "ru": "Примечания",
    "sk": "Poznámky",
    "sl": "Opombe",
    "sr": "Напомене",
    "sv": "Noter",
    "tr": "Notlar",
    "uk": "Примітки",
    "zh": "注释",
}
# A chapter's name spelled by its opening lines is a line or three.
OPENING_LINES = 3
_LEVELS = {Edition.EditionType.ADAPTATION, Edition.EditionType.ABRIDGEMENT}
_NAME_LINES = {
    ContentBlock.BlockType.PARAGRAPH.value,
    ContentBlock.BlockType.HEADING.value,
}


def _language(edition: Edition) -> str:
    return (edition.language or "").split("-")[0].lower()


def names_for(edition: Edition) -> dict[int, str]:
    """The name each chapter without a title is shown under, by chapter sequence."""

    from almonium_studio.publishing.public_chapters import chapter_parts

    rows = list(
        edition.chapters.order_by("sequence").values_list(
            "sequence", "title", "analysis_role", "found_title"
        )
    )
    chapters = [(sequence, title, role) for sequence, title, role, _ in rows]
    if all(title.strip() for _, title, _ in chapters):
        return {}
    found = {sequence: name.strip() for sequence, _, _, name in rows if name.strip()}
    if edition.source_edition_id and edition.edition_type in _LEVELS:
        # a level has its source's chapters and is called what they are
        for sequence, title, name in edition.source_edition.chapters.values_list(
            "sequence", "title", "found_title"
        ):
            if title.strip() or name.strip():
                found.setdefault(sequence, title.strip() or name.strip())
    later = {sequence for sequence, part in chapter_parts(edition).items() if part["number"] > 1}
    bare = [sequence for sequence, title, _ in chapters if not title.strip()]
    opening: dict[int, str] = {}
    for sequence, kind, text in (
        ContentBlock.objects.filter(edition=edition, chapter__sequence__in=bare, sequence=1)
        .order_by()
        .values_list("chapter__sequence", "block_type", "text")
    ):
        if kind == ContentBlock.BlockType.HEADING.value and text.strip():
            opening[sequence] = text.strip()
    story = [
        sequence
        for sequence, _, role in chapters
        if role == Chapter.AnalysisRole.BODY and sequence not in later
    ]
    language = _language(edition)
    book = edition.title or edition.work.title
    names: dict[int, str] = {}
    number = 0
    for sequence, title, role in chapters:
        if role == Chapter.AnalysisRole.BODY and sequence not in later:
            number += 1
        if title.strip() or (sequence in later and sequence not in found):
            continue
        if sequence in found:
            names[sequence] = found[sequence]
        elif sequence in opening:
            names[sequence] = opening[sequence]
        elif role == Chapter.AnalysisRole.FRONT or (
            role == Chapter.AnalysisRole.BODY and len(story) == 1
        ):
            names[sequence] = book
        elif role == Chapter.AnalysisRole.BACK:
            names[sequence] = NOTES.get(language, NOTES["en"])
        else:
            names[sequence] = CHAPTER.get(language, CHAPTER["en"]).format(n=number)
    return names


def name_chapters(edition: Edition, rows: list[dict]) -> list[dict]:
    """The chapter list with every title filled that can be."""

    names = names_for(edition)
    if not names:
        return rows
    return [
        {**row, "title": names[row["sequence"]]}
        if not (row["title"] or "").strip() and row["sequence"] in names
        else row
        for row in rows
    ]


def name_blocks(edition: Edition, rows: list[dict]) -> list[dict]:
    """The rows of a page, each saying its chapter's name where the chapter has no title."""

    names = names_for(edition)
    for row in rows:
        if not (row.get("chapter_title") or "").strip() and row["chapter"] in names:
            row["chapter_title"] = names[row["chapter"]]
    return rows


def _fold(text: str) -> str:
    return "".join(character for character in text.casefold() if character.isalnum())


def without_the_name_twice(rows: list[dict]) -> list[dict]:
    """Leave out the opening lines of a chapter that spell its title and are not its heading.

    "CHAPTER II." and "THE GARDEN OF LIVE FLOWERS." stored as two paragraphs under the title
    "CHAPTER II. THE GARDEN OF LIVE FLOWERS.": the page prints the title, and the lines
    would say it again. One heading that is the title is the page's to handle as before.
    """

    kept: list[dict] = []
    for _chapter, group in groupby(rows, key=itemgetter("chapter")):
        chapter = list(group)
        title = _fold(chapter[0].get("chapter_title") or "")
        spelled, taken = "", 0
        for row in chapter[:OPENING_LINES]:
            line = _fold(row.get("text") or "")
            if row["block_type"] not in _NAME_LINES or not line:
                break
            if not title.startswith(spelled + line):
                break
            spelled += line
            taken += 1
            if spelled == title:
                break
        if title and spelled == title and not _is_the_heading(chapter, taken):
            # a chapter that is nothing but its name keeps it: an empty chapter is no page
            chapter = chapter[taken:] or chapter
        kept.extend(chapter)
    return kept


def _is_the_heading(chapter: list[dict], taken: int) -> bool:
    return taken == 1 and chapter[0]["block_type"] == ContentBlock.BlockType.HEADING.value
