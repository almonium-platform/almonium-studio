"""Which chapters are the story, and which the matter around it.

The level gate, the book estimate and the probe read the substantive chapters: a title page,
a dedication poem or an author's preface is adapted as far as it goes and must not close a
level for the story. Nobody tags chapters by hand.

A source is tagged when it is ingested by a guess from its chapter titles. A public book is
then read once for where its own text starts and ends (``source_check``), and that answer
stands over the guess from then on: ``story_of`` keeps it by paragraph, so it holds when the
chapters are cut anew, and ``remark`` corrects a finished book by it without asking anybody.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass

from django.db import transaction

from almonium_studio.catalog.models import Chapter, Edition, PipelineRun
from almonium_studio.ingest.chapter_split import CYRILLIC_NUMERAL

# A numbered title is a chapter of the story whatever word follows the number: Wells calls
# the first chapter of The Time Machine "I Introduction".
# A roman numeral is a well-formed one and the whole first word: "CIVIL WAR" and "DIM" are
# words, not chapter numbers (ELTeC's The Hosts of the Lord lost 26 chapters to "CIVIL").
ROMAN = re.compile(r"^m{0,3}(cm|cd|d?c{0,3})(xc|xl|l?x{0,3})(ix|iv|v?i{0,3})$", re.IGNORECASE)
LABELLED = re.compile(
    r"^\W*(chapter|chapitre|kapitel|capitolo|capítulo|глава|розділ|letter|lettre|brief"
    r"|book|livre|buch|part|partie|teil|частина|\d+\b)",
    re.IGNORECASE,
)


# A roman numeral typed with the Cyrillic letters that look like its own (CYRILLIC_NUMERAL):
# ELTeC's Захар Беркут heads its chapters "І.", "ІI.", "VІI.", and the first four were taken
# for front matter.


def _is_numbered(title: str) -> bool:
    """Whether a title opens with a chapter number: a label word, digits, or a roman numeral."""

    title = title.strip()
    if LABELLED.match(title):
        return True
    opening = title.lstrip("([-–— ")
    first = re.split(r"[\s.:;,\-–—)\]]+", opening, maxsplit=1)[0] if title else ""
    if not first:
        return False
    if ROMAN.match(first):
        return True
    # "І знову весна" opens with the word for "and": in Cyrillic letters it is a number only
    # with a full stop after it, or as the whole title
    rest = opening[len(first) :]
    return bool(ROMAN.match(first.translate(CYRILLIC_NUMERAL))) and (
        rest.startswith(".") or not re.search(r"\w", rest)
    )


# What sits around a story, in the languages the library makes books in.
MATTER = re.compile(
    r"\b(preface|préface|prefazione|prefacio|pr[óo]logo|vorwort|vorrede|avant-propos|передмова"
    r"|foreword|introdu\w*|einleitung|einführung|вступ|dedication|dédicace|dedica|dedicatoria"
    r"|widmung|zueignung|присвята|contents|table des matières|sommaire|inhalt(sverzeichnis)?"
    r"|[íi]ndice|зміст|illustrations?|afterword|nachwort|післямова|appendix|appendice|anhang"
    r"|додаток"
    r"|(foot)?notes?|notas?|anmerkungen|przypisy|примітки|avvertenza|advertencia|glossary|glossaire|glossar"
    r"|глосарій|bibliography|bibliographie|бібліографія|acknowledg\w*|transcriber"
    r"|about the author|über den autor|про автора|colophon|advertisements?|errata"
    r"|there are several editions of this ebook)\b",
    re.IGNORECASE,
)

# A closing word is the whole title, so "LA FIN DU MONDE" stays a story title.
CLOSING = re.compile(r"^\W*(fin|fim|fine|the end|ende|finis|конец|кінець)\W*$", re.IGNORECASE)
# The name of a part, however its number is written: "PREMIÈRE PARTIE", "VOLUME I".
PART = re.compile(
    r"\b(part|partie|parte|teil|część|частина|volume|vol|tome|tomo|band|book|livre|buch|libro)\b",
    re.IGNORECASE,
)
# A title page and a list of contents hold no prose; a chapter with this many words of it that
# is named after the book, or after a part ("PREMIÈRE PARTIE"), is the story's first.
PROSE_WORDS = 150
# The words of a paragraph count as prose from this length: a line of a title page is shorter.
PARAGRAPH_WORDS = 25


def prose_words(texts) -> int:
    """How many words of prose these paragraphs hold."""

    return sum(words for text in texts if (words := len(text.split())) >= PARAGRAPH_WORDS)


def chapter_roles(
    titles: list[str],
    *,
    book_title: str | None = None,
    author: str | None = None,
    cut_by_size: set[int] | frozenset[int] = frozenset(),
    prose: list[int] | None = None,
) -> list[str]:
    """A role per chapter title, in order: front matter, the story, back matter.

    The story runs from the first to the last chapter with a story title: a numbered one, or
    any title that is not a word for the matter around a book. Untitled chapters and
    prefaces before the story are front matter, notes after it back matter. An untitled
    chapter inside the story is the story's. A book with no story title is all story.

    When the book numbers its chapters, the story begins at the first numbered one: the
    publisher's pages before it carry titles that are no word for matter ("OEUVRES DE
    VOLTAIRE", "CANDIDE, OU L'OPTIMISME" on Candide's title pages), and they would otherwise
    count as the story and be held to its level.

    ``prose`` is how many words of prose each chapter holds (``prose_words``). A chapter takes
    its title from its first heading, and the heading over a first chapter is often the book's
    own title or "PREMIÈRE PARTIE": by the title alone, twenty first chapters of a library of
    118 were taken for title pages (23 December 2026).
    """

    names = [name for name in (book_title, author) if name]
    told = [bool(prose) and prose[index] >= PROSE_WORDS for index in range(len(titles))]

    # a part of a text that ingest cut by size is the story, whatever it is called:
    # Damiano's untitled parts stood before any title the rules would take for the story
    story = [index in cut_by_size or _is_story(title) for index, title in enumerate(titles)]
    # the title page: chapters named after the book itself or its author, ahead of the story
    for index, title in enumerate(titles):
        if (
            story[index]
            and index not in cut_by_size
            and not told[index]
            and any(_same_title(title, name) for name in names)
        ):
            story[index] = False
        elif story[index]:
            break
    untitled = [
        not title.strip() and index not in cut_by_size for index, title in enumerate(titles)
    ]
    if not any(story):
        # Venus im Pelz: a title page, a "Vorwort" and the text cut by size into untitled
        # parts: the parts are the story, the titled pages the matter around it
        if any(untitled) and not all(untitled):
            story = untitled
        else:
            return [Chapter.AnalysisRole.BODY] * len(titles)
    # a title page is not a numbered chapter, whatever its letters look like ("D R A C U L A")
    numbered = [story[index] and _is_numbered(title) for index, title in enumerate(titles)]
    first = numbered.index(True) if any(numbered) else story.index(True)
    # ... unless the one before it is the first chapter under the name of its book or part; a
    # preface with a title of its own ("AL LECTOR") holds prose as well and stays outside
    first = min(
        [first, *(i for i in range(first) if story[i] and told[i] and _is_over(titles[i], names))]
    )
    if cut_by_size:
        first = min(first, min(index for index in cut_by_size if index < len(titles)))
    # an untitled chapter after the last titled one is the story's too: Damiano's last file is
    # 170,000 characters of story cut by size into untitled parts
    story_or_untitled = [story[i] or (untitled[i] and i > first) for i in range(len(titles))]
    last = len(titles) - 1 - story_or_untitled[::-1].index(True)
    roles = [
        Chapter.AnalysisRole.FRONT
        if index < first
        else Chapter.AnalysisRole.BACK
        if index > last
        else Chapter.AnalysisRole.BODY
        for index in range(len(titles))
    ]
    # a contents, notes or preface page inside the story's span is still matter: Dracula's
    # "Contents" sat between its title page and its first chapter
    for index, title in enumerate(titles):
        if roles[index] == Chapter.AnalysisRole.BODY and _is_matter(title):
            roles[index] = (
                Chapter.AnalysisRole.FRONT
                if index < (first + last) / 2
                else Chapter.AnalysisRole.BACK
            )
    return roles


def _is_matter(title: str) -> bool:
    title = title.strip()
    return bool(title) and (
        bool(CLOSING.match(title)) or (not _is_numbered(title) and bool(MATTER.search(title)))
    )


def _same_title(title: str, book_title: str) -> bool:
    """Whether a chapter title is the book's own, as a title page carries it."""

    def plain(text: str) -> str:  # "D R A C U L A" is Dracula and "O CORTICO" is O Cortiço
        return re.sub(r"[^\w]+", "", unicodedata.normalize("NFKD", text)).lower()

    chapter, book = plain(title), plain(book_title)
    return bool(chapter) and (
        chapter == book or book.startswith(chapter) or chapter.startswith(book)
    )


def _is_over(title: str, names: list[str]) -> bool:
    """Whether a title stands over more than its chapter: the book's own, or a part's."""

    return bool(PART.search(title)) or any(_same_title(title, name) for name in names)


def _is_story(title: str) -> bool:
    title = title.strip()
    if not title:
        return False
    if CLOSING.match(title):
        return False
    return _is_numbered(title) or not MATTER.search(title)


def source_role(edition: Edition, sequence: int) -> str:
    """The role of the source's chapter of this sequence, for an edition made from it."""

    role = edition.source_edition.chapters.filter(sequence=sequence).values_list(
        "analysis_role", flat=True
    )
    return role.first() or Chapter.AnalysisRole.BODY


@dataclass(frozen=True)
class Story:
    """The first and the last paragraph of a book's own story, by block id."""

    start: str
    end: str

    def roles(self, chapter_of: dict[str, int], chapters) -> dict[int, str] | None:
        """A role per chapter number, or None where the story's ends are not in the text."""

        first, last = chapter_of.get(self.start), chapter_of.get(self.end)
        if first is None or last is None or last < first:
            return None
        return {
            number: Chapter.AnalysisRole.FRONT
            if number < first
            else Chapter.AnalysisRole.BACK
            if number > last
            else Chapter.AnalysisRole.BODY
            for number in chapters
        }


def story_of(edition: Edition) -> Story | None:
    """Where the source check found the story, for an original that has been checked."""

    run = (
        edition.pipeline_runs.filter(
            stage=PipelineRun.Stage.SOURCE_CHECK,
            status=PipelineRun.Status.SUCCEEDED,
            summary__has_key="story",
        )
        .order_by("-created_at")
        .first()
    )
    return Story(**run.summary["story"]) if run else None


def right_roles(edition: Edition) -> dict[int, str]:
    """The role each chapter of an original should have: as it was read, else as it is titled."""

    rows = list(
        edition.blocks.order_by("chapter__sequence", "sequence").values_list(
            "block_id", "chapter__sequence", "block_type", "text"
        )
    )
    chapters = list(edition.chapters.order_by("sequence").values_list("sequence", "title"))
    if story := story_of(edition):
        found = story.roles({row[0]: row[1] for row in rows}, [number for number, _ in chapters])
        if found:
            return found
    texts = {number: [] for number, _ in chapters}
    for _, number, kind, text in rows:
        if kind != "heading":
            texts[number].append(text)
    guessed = chapter_roles(
        [title for _, title in chapters],
        book_title=edition.title,
        author=edition.author,
        prose=[prose_words(texts[number]) for number, _ in chapters],
    )
    return dict(zip([number for number, _ in chapters], guessed, strict=True))


def _said(edition: Edition) -> dict:
    """What an edition's level rests on, reckoned from its chapters' stored readings."""

    from almonium_studio.difficulty.chapter_projections import stored_readings
    from almonium_studio.levels.adaptation_quality import adaptation_blocker, adaptation_quality

    edition = Edition.objects.select_related("work", "source_edition").get(pk=edition.pk)
    said = {"status": edition.status, "level": edition.cefr_level}
    if edition.edition_type == Edition.EditionType.ADAPTATION:
        rows = stored_readings(edition)
        # the gate as its own judges left it, and the same sums whoever the judges were: a
        # level read by earlier ones is passed as finished and its sums are not looked at
        said["gate"] = adaptation_blocker(edition)
        said["sums"] = bool(rows) and adaptation_quality(
            edition, {"projection_state": "complete", "chapter_projections": rows}
        ).get("adaptation_blocker", "")
    return said


def remark(edition: Edition, *, apply: bool = False) -> dict[int, tuple[str, str]]:
    """Correct which chapters of an original and of everything made from it are the story.

    Returns the changed chapters of the original: number to (role before, role after). No
    model is asked and nothing paid for is filed anew: a reading is a chapter's own, and what
    is reckoned from the readings (the book's estimate, a level's gate) is reckoned again.
    Raises ``ValueError`` and changes nothing where an edition would lose its status, its
    level, its gate, or anything a reader is told of a chapter. A preview does all of it and
    takes it back.
    """

    from almonium_studio.sources.text_cleanup import Cleaning, clean, lineage

    if edition.edition_type != Edition.EditionType.ORIGINAL:
        raise ValueError(f"{edition.slug} is not an original; its source's chapters say it.")
    wanted = right_roles(edition)
    family = lineage(edition)
    now = {one.pk: dict(one.chapters.values_list("sequence", "analysis_role")) for one in family}
    if all(roles == {n: wanted.get(n) for n in roles} for roles in now.values()):
        return {}
    with transaction.atomic():
        before = {one.pk: _said(one) for one in family}
        clean(edition, Cleaning(reason="chapter_marks", roles=wanted), apply=True)
        for one in family:
            after = _said(one)
            for key, was in before[one.pk].items():
                if after[key] != was:
                    raise ValueError(f"{one.slug}: {key} would go from {was!r} to {after[key]!r}.")
        if not apply:
            transaction.set_rollback(True)
    return {
        number: (role, wanted[number])
        for number, role in now[edition.pk].items()
        if role != wanted[number]
    }


def tally(changed: dict[int, tuple[str, str]]) -> Counter:
    """How many chapters went where, for the command's report."""

    return Counter(f"{was} to {now}" for was, now in changed.values())
