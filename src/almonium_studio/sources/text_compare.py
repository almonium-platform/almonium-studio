"""Compare a book's text word by word with other copies of it. No model, no network.

A clean copy of a misprint is still a misprint: Der Prozess came from a faithful copy of the
1925 first edition and brought that edition's errors with it ("Sonntagabend" for
"Samstagabend"). Only another copy shows them, and only one of a different edition: the two
free copies of the 1925 print agree on every error it has.

Two copies differ in hundreds of places that are nobody's mistake (gehn, gehen). What is left
here for a model to look at is a place where other copies read another word, where that is not
a way of spelling the book uses throughout, and where no copy of another edition reads as we
do. Of Der Prozess' 900 differences 174 were left, 25 of them misprints (26 December 2026).
"""

from __future__ import annotations

import re
import unicodedata
from bisect import bisect_left
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from os.path import commonprefix

WORD = re.compile(r"[^\W_]+(?:['’][^\W_]+)*")
# A pair of words that differs this often in a book is how one of the copies spells.
STYLE_AT = 3
# The same letters changed in this many different words are the copy's spelling too (honorable,
# honourable; geraten, gerathen), when its word is one our text never uses.
STYLE_LETTERS_AT = 5
# A longer difference is a passage, not a word: another version of the text. Words the others
# have and we have not are a place up to ``MISSING_WORDS``, whatever their number: a line the
# file lost. Until 29 December 2026 a stretch of seven to thirty-nine was neither a place nor
# a missing passage, and nobody was shown the ten words Oliver Twist had lost in mid-sentence.
MAX_WORDS = 6
# Two copies that share this part of their differences from ours were set from one edition.
SAME_EDITION = 0.5
# A copy with fewer differences than this in ten thousand words is of our own edition.
OURS_PER_10K = 5
# The other text is a copy of this book when it has this part of our words in our order (a
# Wikisource page may hold half the stories), and where it can be compared, nearly all of them.
MIN_SHARED = 0.30
MIN_ALIKE = 0.85
# A stretch of the others this long that we lack is a passage.
MISSING_WORDS = 40
# At the very beginning and end the files differ by title pages, contents lists and notes.
EDGE = 0.01
# Between two places where the texts surely meet, more than this is not compared.
_MAX_GAP = 4000
_CONTEXT = (130, 100)


@dataclass(frozen=True)
class Word:
    text: str
    folded: str
    block: str
    start: int
    end: int


@dataclass
class Copy:
    """Another copy against ours: its differences by place, and how much of ours it has."""

    name: str
    differences: dict[tuple[int, int], str]
    shared: float
    missing: list[tuple[int, str]]
    covered: list[tuple[int, int]] = field(default_factory=list)
    edition: int = 0
    # the copy's own letters and punctuation of a stretch we lack, by the same place
    stretches: dict[tuple[int, int], str] = field(default_factory=dict)

    def covers(self, start: int, end: int) -> bool:
        place = bisect_left(self.covered, (start + 1, 0)) - 1
        return place >= 0 and self.covered[place][1] >= end

    def is_a_copy(self, total: int) -> bool:
        compared = sum(end - start for start, end in self.covered) / max(1, total)
        return self.shared >= MIN_SHARED and self.shared >= MIN_ALIKE * compared


@dataclass(frozen=True)
class Place:
    """Where other copies read another word: our words, theirs, and how many editions do."""

    block: str
    start: int
    end: int
    ours: str
    theirs: str
    editions: int
    before: str
    after: str
    # a stretch the others have and ours lacks, as the copy prints it up to its next word
    stretch: str = ""


def fold(word: str) -> str:
    """A word without its capitals; its accents stay, since "Barte" for "Bärte" is a misprint."""

    word = unicodedata.normalize("NFC", word.casefold().replace("’", "'"))
    return word.replace("œ", "oe").replace("æ", "ae")


def words(blocks) -> list[Word]:
    """The words of ``(block_id, text)`` pairs, each with its place."""

    found = []
    for block, text in blocks:
        for match in WORD.finditer(text.replace("\u00ad", "\u200b")):
            found.append(
                Word(match.group(), fold(match.group()), block, match.start(), match.end())
            )
    return found


def _anchors(ours: list[str], theirs: list[str]) -> list[tuple[int, int]]:
    """Where three words in a row stand once in each text, in the order both have them."""

    def once(text):
        seen = defaultdict(list)
        for place in range(len(text) - 2):
            seen[tuple(text[place : place + 3])].append(place)
        return {three: places[0] for three, places in seen.items() if len(places) == 1}

    here, there = once(ours), once(theirs)
    pairs = sorted((place, there[three]) for three, place in here.items() if three in there)
    # the longest run of pairs that rises in both texts
    tails, at, before = [], [], []
    for number, (_, place) in enumerate(pairs):
        spot = bisect_left(tails, place)
        before.append(at[spot - 1] if spot else -1)
        if spot == len(tails):
            tails.append(place)
            at.append(number)
        else:
            tails[spot], at[spot] = place, number
    chain, number = [], at[-1] if at else -1
    while number >= 0:
        chain.append(pairs[number])
        number = before[number]
    return chain[::-1]


def _differences(ours: list[str], theirs: list[str]):
    """Yield the unequal stretches of two texts, and the stretches of ours that were compared."""

    here = there = 0
    for mine, other in [*_anchors(ours, theirs), (len(ours), len(theirs))]:
        if mine < here or other < there:
            continue  # an anchor inside the last one
        if mine - here > _MAX_GAP or other - there > _MAX_GAP:
            yield "passage", here, mine, there, other
        elif mine > here or other > there:
            match = SequenceMatcher(None, ours[here:mine], theirs[there:other], autojunk=False)
            for kind, a, b, c, d in match.get_opcodes():
                yield (
                    "same" if kind == "equal" else "other",
                    here + a,
                    here + b,
                    there + c,
                    there + d,
                )
        end = min(3, len(ours) - mine)
        if end:
            yield "same", mine, mine + end, other, other + end
        here, there = mine + end, other + end


def against(ours: list[Word], name: str, text: str) -> Copy:
    """Our text beside one other copy."""

    theirs = words([("", text)])
    differences, missing, covered, same, stretches = {}, [], [], 0, {}
    mine, others = [word.folded for word in ours], [word.folded for word in theirs]
    for kind, a, b, c, d in _differences(mine, others):
        if kind == "same":
            same += b - a
        reading = " ".join(word.text for word in theirs[c:d])
        whole = kind == "same" or (b - a <= MAX_WORDS and d - c - (b - a) < MISSING_WORDS)
        if whole:
            if covered and covered[-1][1] == a:
                covered[-1] = (covered[-1][0], b)
            else:
                covered.append((a, b))
        elif d - c - (b - a) >= MISSING_WORDS and b - a <= MAX_WORDS:
            missing.append((a, reading))
        if kind == "other" and whole and "".join(mine[a:b]) != "".join(others[c:d]):
            differences[(a, b)] = _across_lines(text, theirs[c:d])
            if a == b and d - c > MAX_WORDS:
                end = theirs[d].start if d < len(theirs) else len(text)
                stretches[(a, b)] = text[theirs[c].start : end].rstrip()
    return Copy(name, differences, same / max(1, len(ours)), missing, covered, stretches=stretches)


def _across_lines(text: str, found: list[Word]) -> str:
    """A copy's words at a place, with a line break where the copy begins another line.

    Words of two paragraphs are not one reading of ours: a chapter's heading and the first
    word under it came together as the correction of that word.
    """

    parts = []
    for place, word in enumerate(found):
        if place:
            parts.append("\n" if "\n" in text[found[place - 1].end : word.start] else " ")
        parts.append(word.text)
    return "".join(parts)


def _folded(reading: str) -> str:
    return " ".join(fold(word) for word in WORD.findall(reading))


def _letters(mine: str, theirs: str) -> tuple[str, str]:
    """What is left of two words without the beginning and the end they share."""

    start = len(commonprefix((mine, theirs)))
    mine, theirs = mine[start:], theirs[start:]
    end = len(commonprefix((mine[::-1], theirs[::-1])))
    return mine[: len(mine) - end], theirs[: len(theirs) - end]


def _style(copy: Copy, ours: list[Word]) -> tuple[set[tuple[int, int]], set[tuple[int, int]]]:
    """The places of a copy that are its way of spelling, or its order of the same words.

    The second set are those that only look like it, by their letters: "Fließen" for "Fliesen"
    is a misprint beside a copy that writes "muß". Two editions that agree count for more.
    """

    pairs = Counter(
        (" ".join(w.folded for w in ours[a:b]), _folded(reading))
        for (a, b), reading in copy.differences.items()
    )
    known = {word.folded for word in ours}
    letters = Counter(_letters(*pair) for pair in pairs if all(pair))
    style, perhaps, moved = set(), set(), {}
    for (a, b), reading in sorted(copy.differences.items()):
        mine = " ".join(w.folded for w in ours[a:b])
        pair = (mine, _folded(reading))
        if pairs[pair] >= STYLE_AT or re.search(r"\d", mine + reading):
            style.add((a, b))
        elif letters[_letters(*pair)] >= STYLE_LETTERS_AT and not known >= {*pair[1].split()}:
            perhaps.add((a, b))
        elif not mine or not reading:
            # a word left out here and put in a few words on: only the order differs
            gone = mine or _folded(reading)
            earlier = moved.get((gone, bool(mine)))
            if earlier and a - earlier[1] <= 2 * MAX_WORDS:
                style |= {earlier, (a, b)}
            moved[(gone, not mine)] = (a, b)
    return style, perhaps


def _editions(copies: list[Copy], total: int, kin: set[str], own: set[str]) -> None:
    """Number the copies by the edition they were set from; 0 is ours.

    The copies named in ``kin`` descend from one another, so they are one edition however
    much one of them has been corrected. Those named in ``own`` are known to be of our own
    edition, however many words of ours have been corrected since.
    """

    def theirs(copy):
        return {(place, _folded(said)) for place, said in copy.differences.items()}

    found: list[tuple[int, set]] = []
    for copy in copies:
        said = theirs(copy)
        if copy.name in own or len(said) * 10_000 < OURS_PER_10K * total:
            copy.edition = 0
            continue
        for number, known in found:
            if len(said & known) >= SAME_EDITION * min(len(said), len(known)):
                copy.edition = number
                known |= said
                break
        else:
            copy.edition = len(found) + 1
            found.append((copy.edition, said))
    family = [copy for copy in copies if copy.edition and copy.name in kin]
    one = min((copy.edition for copy in family), default=0)
    for copy in family:
        copy.edition = one


def places(
    blocks, texts: dict[str, str], kin: set[str] = frozenset(), own: set[str] = frozenset()
) -> tuple[list[Place], list[Copy]]:
    """The places worth a model's look, and the copies that are copies of this book.

    ``own`` names copies known to be of our own edition (the file the book came from): where
    such a copy reads as we do it proves nothing.
    """

    blocks = [(block, text) for block, text in blocks if text.strip()]
    by_block, ours = dict(blocks), words(blocks)
    copies = [against(ours, name, text) for name, text in texts.items()]
    copies = [copy for copy in copies if copy.is_a_copy(len(ours))]
    _editions(copies, len(ours), kin, own)
    styles = {copy.name: _style(copy, ours) for copy in copies}
    spots = sorted(
        {spot for copy in copies for spot in copy.differences if spot not in styles[copy.name][0]}
    )
    found = []
    for a, b in spots:
        said, agree = defaultdict(set), False
        for copy in copies:
            reading = copy.differences.get((a, b))
            if reading is not None:
                said[_folded(reading)].add((copy.edition, reading))
            elif copy.edition and copy.covers(a, b):
                near = any(a < d and c < b for c, d in copy.differences if d > c)
                agree = agree or not near
        if agree:
            continue  # another edition reads as we do: the difference is someone else's
        _, readings = max(said.items(), key=lambda item: (len({n for n, _ in item[1]}), item[0]))
        editions = len({number for number, _ in readings})
        if editions < 2 and all(
            (a, b) in styles[copy.name][1] for copy in copies if (a, b) in copy.differences
        ):
            continue
        first = ours[a] if a < len(ours) else ours[-1]
        if b > a and ours[b - 1].block != first.block:
            continue
        start, end = (first.start, ours[b - 1].end) if b > a else (first.start, first.start)
        text = by_block[first.block]
        theirs = sorted(reading for _, reading in readings)[0]
        found.append(
            Place(
                block=first.block,
                start=start,
                end=end,
                ours=text[start:end],
                theirs=theirs,
                editions=editions,
                before=text[max(0, start - _CONTEXT[0]) : start],
                after=text[end : end + _CONTEXT[1]],
                stretch=next(
                    (
                        copy.stretches[(a, b)]
                        for copy in copies
                        if copy.differences.get((a, b)) == theirs and (a, b) in copy.stretches
                    ),
                    "",
                ),
            )
        )
    return found, copies


def missing(copies: list[Copy], ours: list[Word]) -> list[tuple[str, str]]:
    """Passages two editions have after the same paragraph of ours and we have not."""

    held, edge = defaultdict(dict), EDGE * len(ours)
    for copy in copies:
        for place, text in copy.missing:
            if not edge < place < len(ours) - edge:
                continue
            block = ours[max(0, min(place, len(ours)) - 1)].block
            held[block].setdefault(copy.edition, text)
    return [(block, min(said.values(), key=len)) for block, said in held.items() if len(said) > 1]
