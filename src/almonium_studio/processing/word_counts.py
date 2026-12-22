"""How often a book uses each headword, and how much of it a vocabulary of a given size covers.

Built from the counts the lexical pass already makes, against ``wordfreq``'s lists on disk: no
model call and no request. A headword's rank says how many headwords of the language are at
least as frequent, so "rank 5,000" reads as "someone who knows the 5,000 most frequent words
knows this one". Ranks are found by frequency and not by looking the headword up in a ranked
list, because the lemmatizer that reads a sentence and the one that reads a bare word list do
not always agree on the headword.

A compound is as hard as its hardest part: whoever knows "Gericht" and "Sache" reads
"Gerichtssache", which no frequency list has.

Names are left out of the shares: nobody has to learn "Harker" to read about him.
"""

from __future__ import annotations

import math
from bisect import bisect_right
from collections.abc import Callable
from functools import lru_cache
from typing import Any

from almonium_studio.processing.lexical import (
    WORDFREQ_LANGUAGES,
    WordTally,
    fallback_headword,
)

WORD_COUNTS_VERSION = "word-counts-v1"
WORD_COUNTS_SCHEMA_VERSION = 1

# The vocabulary sizes a share is stored for; a reader's own size is read between two of them.
VOCABULARY_SIZES = (
    500,
    1000,
    1500,
    2000,
    3000,
    4000,
    5000,
    6000,
    8000,
    10000,
    12000,
    15000,
    20000,
    30000,
)
# Reading research puts reading with some help at 95% of the words known, at ease at 98%.
WITH_HELP, AT_EASE = 0.95, 0.98

# A capital inside a sentence marks a name only when the word is not an everyday one:
# "I", "Count" and "Sunday" are written with one too.
EVERYDAY_RANK = 3000

# Languages that write a compound as one word, and what may join its parts.
COMPOUND_JOINTS = {
    "de": ("", "s", "es", "n", "en", "er", "e"),
    "nl": ("", "s", "en", "e"),
    "sv": ("", "s"),
    "da": ("", "s", "e"),
    "no": ("", "s", "e"),
}
# Shorter pieces are prefixes and endings ("ver", "los") more often than words.
SHORTEST_PART = 4


@lru_cache(maxsize=4)
def _frequency_list(language: str) -> tuple[dict[str, float], list[float]]:
    """Every word wordfreq lists with the Zipf value of the headword it belongs to, and the
    negated values of those headwords in order, most frequent first."""

    try:
        from wordfreq import get_frequency_dict
    except ImportError as error:
        raise RuntimeError("Install the worker dependency group to rank word frequency") from error
    code = WORDFREQ_LANGUAGES.get(language, language)
    listed = get_frequency_dict(code, wordlist="best")
    headwords: dict[str, float] = {}
    words: dict[str, float] = {}
    for word, frequency in sorted(listed.items(), key=lambda item: -item[1]):
        if word.isalpha():
            # the first form met is the headword's most frequent one
            words[word] = headwords.setdefault(
                fallback_headword(word, language), round(math.log10(frequency) + 9, 2)
            )
    return words, sorted(-zipf for zipf in headwords.values())


def frequency_rank(zipf: float, language: str) -> int | None:
    """How many headwords are at least this frequent; None for a word no list has."""

    if zipf <= 0:
        return None
    return max(1, bisect_right(_frequency_list(language)[1], -round(zipf, 2)))


def compound_frequency(word: str, language: str) -> float:
    """The Zipf value of a compound's rarer part, at the split that reads best; 0 for no split."""

    joints = COMPOUND_JOINTS.get(language)
    if not joints or len(word) < 2 * SHORTEST_PART:
        return 0.0
    listed, _ = _frequency_list(language)
    best = 0.0
    for end in range(SHORTEST_PART, len(word) - SHORTEST_PART + 1):
        last = listed.get(word[end:], 0.0)
        if last <= best:
            continue
        for joint in joints:
            if not word[:end].endswith(joint):
                continue
            first = word[: end - len(joint)]
            if len(first) >= SHORTEST_PART:
                best = max(best, min(last, listed.get(first, 0.0)))
    return best


def _is_name(count: int, proper: int, capitalised: int, rank: int | None) -> bool:
    if proper * 2 > count:
        return True
    return capitalised * 2 > count and (rank is None or rank > EVERYDAY_RANK)


def count_words(
    tally: WordTally,
    *,
    rank_lookup: Callable[[float, str], int | None] = frequency_rank,
    compound_lookup: Callable[[str, str], float] = compound_frequency,
) -> dict[str, Any]:
    """The stored result: ``profile`` is what the product is told, ``counts`` the whole list."""

    counts: dict[str, list[int | None]] = {}
    names = 0
    for lemma, count in tally.counts.most_common():
        frequency = tally.frequencies[lemma]
        rank = rank_lookup(frequency, tally.language)
        if _is_name(count, tally.proper[lemma], tally.capitalised[lemma], rank):
            names += count
            continue
        parts = compound_lookup(lemma, tally.language)
        if parts > frequency:
            rank = rank_lookup(parts, tally.language)
        counts[lemma] = [count, rank]

    total = sum(count for count, _ in counts.values())
    ranked = sorted((rank, count) for count, rank in counts.values() if rank is not None)

    def share(size: int) -> float:
        return round(sum(count for rank, count in ranked if rank <= size) / total, 4)

    def needed(target: float) -> int | None:
        known = 0
        for rank, count in ranked:
            known += count
            if known >= target * total:
                return rank
        return None  # too many words no frequency list has

    return {
        "schema_version": WORD_COUNTS_SCHEMA_VERSION,
        "language": tally.language,
        "profile": {
            "words": total + names,
            "names": names,
            "headwords": len(counts),
            "sentenceWords": (
                round((total + names) / tally.sentences, 1) if tally.sentences else None
            ),
            "wordsFor95": needed(WITH_HELP) if total else None,
            "wordsFor98": needed(AT_EASE) if total else None,
            "coverage": (
                [{"words": size, "share": share(size)} for size in VOCABULARY_SIZES]
                if total
                else []
            ),
        },
        "counts": counts,
    }
