"""Which English a text is spelled in, and the same text in the other spelling.

Spelling only: ``colour`` and ``color``, never ``petrol`` and ``gas``. The words
come from ``spelling_en.tsv`` (see ``spelling_table``), and a word is touched
only when the table knows it to be written one way on one side and another way
on the other.

Beside it stands a short list of everyday words, ``everyday_en.tsv``: ``towards``
and ``toward``, ``whilst`` and ``while``, ``learnt`` and ``learned``. They are not
spelling and say nothing of how a text is spelled, because an author on either
side wrote both (Hawthorne has ``towards`` 48 times and ``toward`` never). They
are for what we write ourselves, where a model that writes ``color`` also writes
``toward``: a text of ours held to one spelling is held to that side's everyday
words with it (``everyday``), so that it does not read ``color`` and ``whilst``.

Three things the table cannot know are decided here:

- A name is not respelled. Arsène Lupin is not a lupine and Dorian Gray is not
  grey: a word that a text writes with a capital in the middle of a sentence
  keeps its capitalised spelling everywhere in that text.
- A possessive follows its word (``neighbour's``).
- A text with fewer than ``MIN_EVIDENCE`` such words says nothing, and one that
  is not ``CLEAR_SHARE`` one way is mixed. The 1925 New York Gatsby writes
  ``color`` and ``centre``; that is a fact about the book, not a fault. At 0.95
  Sense and Sensibility (350 British words, 29 American) and The Memoirs of
  Sherlock Holmes (176 and 18) were mixed; at 0.90 the mixed originals are the
  ones that read half and half, Bleak House and Poe's Tales among them.
"""

from __future__ import annotations

import hashlib
import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from difflib import SequenceMatcher
from functools import cache
from pathlib import Path

from almonium_studio.processing.text_edits import Edit, applied

AMERICAN = "en-US"
BRITISH = "en-GB"
MIXED = "mixed"
LANGUAGE = "en"
# The spellings a learner may pick that a text here can be written in.
SIDES = {AMERICAN: "us", BRITISH: "gb"}

MIN_EVIDENCE = 15
CLEAR_SHARE = 0.90

TABLE = Path(__file__).with_name("spelling_en.tsv")
EVERYDAY = Path(__file__).with_name("everyday_en.tsv")
WORD = re.compile(r"[^\W\d_]+(?:['\u2019][^\W\d_]+)*")
# What may stand between the end of one sentence and the first word of the next.
_OPENING = " \t\r\n\"'\u201c\u2018\u00ab([\u2014\u2013-"
_SENTENCE_END = ".!?\u2026"
# A full stop after one of these, or after an initial, does not end a sentence: Mr. Grey.
_TITLE = re.compile(
    r"(?:\b(?:Mr|Mrs|Ms|Messrs|Dr|St|Prof|Capt|Col|Gen|Lt|Sgt|Rev|Hon|Mme|Mlle|Sr|Jr|Mt|Ft)"
    r"|\b[B-HJ-NP-Z])\.$"
)
_CLOSING = "\"'\u201d\u2019\u00bb)]"


def _rows(path: Path) -> dict[str, dict[str, str]]:
    found: dict[str, dict[str, str]] = {"us": {}, "gb": {}}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            side, word, target = line.split("\t")
            found[side][word] = target
    return found


@cache
def tables() -> dict[str, dict[str, str]]:
    """For each side, the words it does not write and how it writes them."""

    return _rows(TABLE)


@cache
def everyday_words() -> dict[str, dict[str, str]]:
    """For each side, the everyday words a text we write there has in another form."""

    return _rows(EVERYDAY)


@cache
def _held(side: str, everyday: bool) -> dict[str, str]:
    return tables()[side] | everyday_words()[side] if everyday else tables()[side]


@cache
def version() -> str:
    """Moves with the table and with the numbers a label is decided by."""

    rules = f"{MIN_EVIDENCE}:{CLEAR_SHARE}:".encode()
    return "spelling-" + hashlib.sha256(rules + TABLE.read_bytes()).hexdigest()[:12]


def _key(token: str) -> tuple[str, str]:
    """A token's word as the table spells it, and the possessive ending it carries."""

    word = token.lower().replace("\u2019", "'")
    if word.endswith("'s"):
        return word[:-2], token[-2:]
    return word, ""


def _starts_sentence(text: str, start: int) -> bool:
    before = text[:start].rstrip(_OPENING)
    if not before:
        return True
    # a line of dialogue after its reporting clause: he said, "Honour demands it."
    if before[-1] == "," and text[start - 1] in "\"'\u201c\u2018\u00ab":
        return True
    if _TITLE.search(before):
        return False
    return before.rstrip(_CLOSING)[-1:] in _SENTENCE_END


def names(texts: Iterable[str]) -> frozenset[str]:
    """The table's words these texts use as names: capitalised inside a sentence."""

    known = tables()
    found = set()
    for text in texts:
        for match in WORD.finditer(text):
            token = match.group(0)
            if not token[0].isupper():
                continue
            word, _ = _key(token)
            if (word in known["us"] or word in known["gb"]) and not _starts_sentence(
                text, match.start()
            ):
                found.add(word)
    return frozenset(found)


def _recased(token: str, target: str) -> str:
    if len(token) > 1 and token.isupper():
        return target.upper()
    if token[0].isupper():
        return target[0].upper() + target[1:]
    return target


def edits(
    text: str, spelling: str, kept: frozenset[str] = frozenset(), *, everyday: bool = False
) -> list[Edit]:
    """Each word of ``text`` that ``spelling`` writes another way, as an edit of the text.

    ``kept`` are the names of the text it belongs to; ``everyday`` holds a text we wrote to
    the side's everyday words as well. The places are what lets a stored text be respelled
    where it stands: its sentences and everything that points into a paragraph move by them
    (``text_edits``).
    """

    table = _held(SIDES[spelling], everyday)
    found = []
    for match in WORD.finditer(text):
        token = match.group(0)
        word, ending = _key(token)
        target = table.get(word)
        if target is None or (token[0].isupper() and word in kept):
            continue
        written = _recased(token[: len(token) - len(ending)], target) + ending
        if written != token:
            found.append(Edit(match.start(), match.end(), written))
    return found


def respell(
    text: str, spelling: str, kept: frozenset[str] = frozenset(), *, everyday: bool = False
) -> str:
    """``text`` as ``spelling`` writes it; ``kept`` are the names of the text it belongs to."""

    return applied(text, edits(text, spelling, kept, everyday=everyday))


def _respelling(was: str, now: str) -> bool:
    """Whether ``now`` is what holding a text to one side makes of the word ``was``."""

    return any(respell(was, side, everyday=True) == now for side in SIDES)


def put_back(text: str, was: str) -> list[Edit]:
    """The edits that give ``text`` the words ``was`` had, where it has their other spelling.

    For taking a respelling back where the text stands. Only a word that is the respelling
    of the word that stood in its place is put back: whatever else was done to the
    paragraph since, a sentence rewritten or a footnote mark taken out, stays as it is.
    """

    now, then = list(WORD.finditer(text)), list(WORD.finditer(was))
    if len(now) == len(then):
        pairs = list(zip(now, then, strict=True))
    else:
        pairs = []
        matcher = SequenceMatcher(
            None, [m.group(0) for m in now], [m.group(0) for m in then], autojunk=False
        )
        for tag, i1, i2, j1, j2 in matcher.get_opcodes():
            if tag == "replace" and i2 - i1 == j2 - j1:
                pairs += zip(now[i1:i2], then[j1:j2], strict=True)
    return [
        Edit(here.start(), here.end(), there.group(0))
        for here, there in pairs
        if here.group(0) != there.group(0) and _respelling(there.group(0), here.group(0))
    ]


@dataclass(frozen=True, slots=True)
class Evidence:
    british: int
    american: int
    british_words: tuple[tuple[str, int], ...]
    american_words: tuple[tuple[str, int], ...]
    names: tuple[str, ...]

    @property
    def spelling(self) -> str:
        """American, British, mixed, or empty where the text is too short to say."""

        total = self.british + self.american
        if total < MIN_EVIDENCE:
            return ""
        if self.british >= CLEAR_SHARE * total:
            return BRITISH
        if self.american >= CLEAR_SHARE * total:
            return AMERICAN
        return MIXED

    def payload(self) -> dict:
        return {
            "spelling": self.spelling,
            "british": self.british,
            "american": self.american,
            "british_words": [list(pair) for pair in self.british_words],
            "american_words": [list(pair) for pair in self.american_words],
            "names": list(self.names),
        }


def evidence(texts: Iterable[str], *, shown: int = 12) -> Evidence:
    """Count the words only one side writes, leaving the text's names out."""

    texts = list(texts)
    known = tables()
    kept = names(texts)
    british: Counter[str] = Counter()
    american: Counter[str] = Counter()
    for text in texts:
        for match in WORD.finditer(text):
            token = match.group(0)
            word, _ = _key(token)
            if token[0].isupper() and word in kept:
                continue
            # a word the American side does not write is a British spelling, and the reverse
            if word in known["us"]:
                british[word] += 1
            elif word in known["gb"]:
                american[word] += 1
    return Evidence(
        british=sum(british.values()),
        american=sum(american.values()),
        british_words=tuple(british.most_common(shown)),
        american_words=tuple(american.most_common(shown)),
        names=tuple(sorted(kept)),
    )
