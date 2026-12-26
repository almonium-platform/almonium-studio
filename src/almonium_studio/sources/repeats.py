"""Find the chapters of a file that are a second copy of the book's own text.

A page of Russian Wikisource holds every printing of a work, and a whole-book page may hold each
part and then its chapters once more, so a file can bring the same text two, three or four times.
On 26 December 2026 nine published books did, Бесы and Братья Карамазовы among them, and the
copies were read by the judges and summarised at the same price as the book.

No model is asked. A chapter is a copy when nearly all of its runs of four words also stand in
chapters that stay, compared without accents and in the spelling after 1918. In 233 other
originals no chapter reached 0.4; every copy in those nine had 0.84 or more. The earliest copy
stays; one in the old spelling or with stress marks goes before any other.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass

logger = logging.getLogger(__name__)

RUN = 4
# The share of a chapter's runs that stand elsewhere for it to be a copy. The old spelling is
# only partly undone here and an old printing has other words now and then, so it needs less,
# and only beside chapters in today's spelling.
COPY, OLD_COPY = 0.85, 0.35
# A chapter with fewer runs is a title: it goes only with the chapters on both sides of it.
MIN_RUNS = 20
# With more than this share of the text's runs of eight words standing twice after the copies
# are gone, a long passage is printed twice and the file is not right yet.
LONG_RUN, LEFT_OVER = 8, 0.10

_OLD = frozenset("ѣѳѵі")
_NEW_LETTERS = str.maketrans({"ѣ": "е", "і": "и", "ѳ": "ф", "ѵ": "и", "ё": "е"})
_NEW_ENDINGS = (
    (re.compile(r"ъ\b"), ""),
    (re.compile(r"аго\b"), "ого"),
    (re.compile(r"яго\b"), "его"),
    (re.compile(r"ыя\b"), "ые"),
    (re.compile(r"ия\b"), "ие"),
)


@dataclass
class Repeats:
    """The chapters that are copies, by number, and the share of the text still standing twice."""

    copies: set[int]
    left_over: float


@dataclass
class _Chapter:
    sequence: int
    words: list[str]
    runs: list[int]
    old: bool
    stressed: bool
    yo: bool


def _words(text: str) -> list[str]:
    text = unicodedata.normalize("NFD", text.lower())
    text = "".join(c for c in text if not unicodedata.combining(c)).translate(_NEW_LETTERS)
    for old, new in _NEW_ENDINGS:
        text = old.sub(new, text)
    return re.sub(r"[\W_]+", " ", text).split()


def _chapter(sequence: int, text: str) -> _Chapter:
    words, lower = _words(text), text.lower()
    letters = sum(c.isalpha() for c in text) or 1
    return _Chapter(
        sequence=sequence,
        words=words,
        runs=[hash(tuple(words[at : at + RUN])) for at in range(len(words) - RUN + 1)],
        # Ukrainian has і in every line, so the letter alone does not make a spelling old
        old=sum(c in _OLD for c in lower) / letters > 0.005 and "ъ" in lower and "ѣ" in lower,
        stressed=unicodedata.normalize("NFD", text).count("\u0301") / letters > 0.02,
        yo="ё" in lower,
    )


def _pick(chapters: list[_Chapter], *, keep_first: bool) -> set[int]:
    """The chapters that can go with every other copy of their text still there."""

    seen = Counter()
    for chapter in chapters:
        seen.update(set(chapter.runs))
    order = sorted(
        chapters,
        key=lambda c: (c.old, c.stressed, c.sequence if keep_first else -c.sequence),
        reverse=True,
    )
    modern = any(not chapter.old and len(chapter.runs) >= MIN_RUNS for chapter in chapters)
    copies: set[int] = set()
    for chapter in order:
        if len(chapter.runs) < MIN_RUNS:
            continue
        share = sum(seen[run] > 1 for run in chapter.runs) / len(chapter.runs)
        if share >= (OLD_COPY if chapter.old and modern else COPY):
            seen.subtract(set(chapter.runs))
            copies.add(chapter.sequence)
    return copies


def _twins(chapters: list[_Chapter], copies: set[int]) -> dict[int, int]:
    """For each copy, the chapter that stays and holds the most of it."""

    home = {}
    for chapter in chapters:
        if chapter.sequence not in copies:
            for run in chapter.runs:
                home.setdefault(run, chapter.sequence)
    twins = {}
    for chapter in chapters:
        if chapter.sequence in copies:
            found = Counter(home[run] for run in chapter.runs if run in home)
            if found:
                twins[chapter.sequence] = found.most_common(1)[0][0]
    return twins


def _out_of_order(chapters: list[_Chapter], copies: set[int]) -> bool:
    """Whether chapters that stay belong between two others and now stand after them.

    They do when the copy they came in goes on, right after them, with text that stays before
    them: the first copy lacks what stands here, and the later one is the book.
    """

    twins = _twins(chapters, copies)
    told = [c.sequence for c in chapters if len(c.runs) >= MIN_RUNS]
    for at, first in enumerate(told):
        if first in copies or at == 0 or told[at - 1] not in copies:
            continue
        after = next((other for other in told[at:] if other in copies), None)
        if after is None:
            continue
        if twins.get(told[at - 1], first) < twins.get(after, first) < first:
            return True
    return False


def _with_yo(chapters: list[_Chapter], copies: set[int]) -> set[int]:
    """The same copies, but where the next printing of a chapter writes ё, that one stays.

    Only while nothing that stays stands between the two, so the order cannot change.
    """

    copies = set(copies)
    by_number = {chapter.sequence: chapter for chapter in chapters}
    for chapter in chapters:
        if chapter.sequence in copies or chapter.yo or len(chapter.runs) < MIN_RUNS:
            continue
        for other in (c for c in chapters if c.sequence > chapter.sequence):
            if other.sequence not in copies:
                break
            twin = by_number[other.sequence]
            if twin.old or twin.stressed or not twin.yo:
                continue
            there, here = set(twin.runs), set(chapter.runs)
            if min(len(there & here) / len(here), len(there & here) / len(there)) >= COPY:
                copies.remove(twin.sequence)
                copies.add(chapter.sequence)
                break
    return copies


def _titles_between(chapters: list[_Chapter], copies: set[int]) -> set[int]:
    """The titles that stand alone between copies, and go with them."""

    found = set()
    for at, chapter in enumerate(chapters):
        if len(chapter.runs) >= MIN_RUNS or chapter.sequence in copies:
            continue
        before = next((c for c in reversed(chapters[:at]) if len(c.runs) >= MIN_RUNS), None)
        after = next((c for c in chapters[at + 1 :] if len(c.runs) >= MIN_RUNS), None)
        # a title belongs to what follows it
        if before and after and {before.sequence, after.sequence} <= copies:
            found.add(chapter.sequence)
    return found


def find(texts: list[tuple[int, str]]) -> Repeats:
    """What stands in the book more than once; ``texts`` are its chapters' numbers and words."""

    chapters = [_chapter(sequence, text) for sequence, text in sorted(texts)]
    copies = _pick(chapters, keep_first=True)
    if copies and _out_of_order(chapters, copies):
        # the first copy lacks a chapter the later one has: that one is the book
        copies = _pick(chapters, keep_first=False)
        if _out_of_order(chapters, copies):
            copies = set()
    if copies:
        copies = _with_yo(chapters, copies)
        copies |= _titles_between(chapters, copies)
    runs = Counter(
        hash(tuple(chapter.words[at : at + LONG_RUN]))
        for chapter in chapters
        if chapter.sequence not in copies
        for at in range(len(chapter.words) - LONG_RUN + 1)
    )
    twice = sum(count for count in runs.values() if count > 1)
    return Repeats(copies, twice / (sum(runs.values()) or 1))


def find_in(edition) -> Repeats:
    """``find`` for the text of an edition as it stands."""

    texts: dict[int, list[str]] = {}
    for sequence, text in edition.blocks.order_by("chapter__sequence", "sequence").values_list(
        "chapter__sequence", "text"
    ):
        texts.setdefault(sequence, []).append(text)
    return find([(sequence, "\n".join(found)) for sequence, found in texts.items()])


def strip(edition, *, but=None) -> int:
    """Take the second copies out of a public original and what was made from it; how many
    chapters went. Refused as any clean-up is (``text_cleanup.clean``) with a ValueError."""

    from almonium_studio.catalog.models import Edition, Work
    from almonium_studio.sources.text_cleanup import Cleaning, clean

    if (
        edition.edition_type != Edition.EditionType.ORIGINAL
        or edition.source_edition_id
        or edition.work.visibility != Work.Visibility.PUBLIC
    ):
        return 0
    copies = find_in(edition).copies
    if not copies:
        return 0
    blocks = set(
        edition.blocks.filter(chapter__sequence__in=copies).values_list("block_id", flat=True)
    )
    clean(edition, Cleaning(reason="repeats", remove=blocks), apply=True, but=but)
    logger.warning(
        "%s held its text more than once: %s chapter(s) that were copies are gone.",
        edition.slug,
        len(copies),
    )
    return len(copies)
