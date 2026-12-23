"""Which sentences of a book could show a learner how a word is used. No model call.

The rules and what they were measured on are in ``docs/BOOK_EXAMPLES.md``. A sentence gets
one score for itself (length, a whole sentence, quotation marks closed, few names, no speech
written as it sounds) and each of its words lowers it by the rare words standing beside it.
The best ``KEEP`` sentences of an edition are kept for every headword and part of speech.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

VERSION = "example-sentences-v1"
KEEP = 5
CONTENT = frozenset({"NOUN", "VERB", "ADJ", "ADV"})
END = re.compile(r"[.!?…][\"”’')“«»‹›]*$")
START = re.compile(r"^[\"“‘'(„»«›‹‚¿¡—–-]*\s*[A-ZÀ-ÖØ-Þ]")
# marks that make a sentence two thoughts: each costs a tenth
HEAVY = (";", ":", "—", "--", "(")


@dataclass(frozen=True, slots=True)
class Rules:
    joiners: frozenset[str]
    pointers: frozenset[str]
    quotes: tuple[tuple[str, str], ...]
    # a word is rare below this frequency (wordfreq's zipf scale)
    rare: float = 3.5
    # what one word the frequency list does not know, and one very rare word, leave of the score
    unknown: float = 0.5
    very: float = 0.8
    # whether a headword is written small (German nouns keep their capital)
    lower: bool = True
    dialect: re.Pattern[str] | None = None
    # the tags of a finite full verb and of a verb particle standing apart from it
    separable: tuple[frozenset[str], str] | None = None


def _words(*items: str) -> frozenset[str]:
    return frozenset(items)


ROMANCE_QUOTES = (("«", "»"), ("“", "”"))
RULES: dict[str, Rules] = {
    "en": Rules(
        joiners=_words("and", "but", "so", "then", "or", "for", "yet", "nor"),
        pointers=_words(
            "he", "she", "it", "they", "this", "that", "these", "those", "him", "her", "them"
        ),
        quotes=(("“", "”"),),
        # goin', 'em, a-spinning, tha', 'tis, warn't
        dialect=re.compile(
            r"\b\w+in[’'](?!\w)|(?<!\w)[’']em\b|\ba-\w+ing\b|\b(?:tha|wi|o|th)[’'](?!\w)|"
            r"(?<!\w)[’']t(?:is|was)\b|\b(?:ain|warn|hain)[’']t\b|"
            r"\b(?:yer|ye|thee|thou|thy|hath|doth)\b",
            re.I,
        ),
    ),
    "de": Rules(
        joiners=_words(
            "und", "aber", "oder", "denn", "doch", "sondern", "dann", "so", "da", "also"
        ),
        pointers=_words(
            "er",
            "sie",
            "es",
            "das",
            "dies",
            "dieser",
            "diese",
            "dieses",
            "ihm",
            "ihn",
            "ihr",
            "ihnen",
        ),
        quotes=(("„", "“"), ("»", "«")),
        # a compound is rare without being hard
        rare=3.0,
        unknown=0.8,
        very=0.9,
        lower=False,
        # hab', is', 'ne, 's; Berlin speech
        dialect=re.compile(
            r"\b[a-zäöüß]+[’'](?!\w)|(?<!\w)[’'](?:s|n|ne|nen|nem|ner)\b|"
            r"\b(?:ick|icke|det|nich|nischt|wat|dat|jut|ooch|uff|biste|haste|kannste|willste)\b"
        ),
        separable=(frozenset({"VVFIN", "VVIMP"}), "PTKVZ"),
    ),
    # Not measured yet: the English rules with each language's own small words.
    "fr": Rules(
        joiners=_words("et", "mais", "ou", "donc", "or", "car", "puis", "alors"),
        pointers=_words("il", "elle", "ils", "elles", "ce", "cela", "ceci", "ça", "lui", "leur"),
        quotes=ROMANCE_QUOTES,
    ),
    "es": Rules(
        joiners=_words("y", "e", "pero", "o", "u", "pues", "entonces", "luego", "mas"),
        pointers=_words("él", "ella", "ellos", "ellas", "esto", "eso", "aquello", "lo", "le"),
        quotes=ROMANCE_QUOTES,
    ),
    "it": Rules(
        joiners=_words("e", "ed", "ma", "o", "dunque", "poi", "allora", "però"),
        pointers=_words("egli", "ella", "lui", "lei", "essi", "esse", "loro", "ciò", "questo"),
        quotes=ROMANCE_QUOTES,
    ),
    "pt": Rules(
        joiners=_words("e", "mas", "ou", "pois", "então", "logo", "porém"),
        pointers=_words("ele", "ela", "eles", "elas", "isto", "isso", "aquilo", "lhe"),
        quotes=ROMANCE_QUOTES,
    ),
}


@dataclass(frozen=True, slots=True)
class Block:
    chapter: int
    # how far into the book the chapter stands, 0 to 1: later sentences give more away
    position: float
    block_id: str
    text: str


@dataclass(frozen=True, slots=True)
class Candidate:
    lemma: str
    pos: str
    score: float
    chapter: int
    block_id: str
    # the sentence in the block's text, and the word in the sentence (code points, end excluded)
    start: int
    end: int
    word_start: int
    word_end: int
    text: str
    before: str
    after: str


def length_score(words: int) -> float:
    if words < 5 or words > 30:
        return 0.0
    if 8 <= words <= 18:
        return 1.0
    if words < 8:
        return 0.55 + 0.15 * (words - 5)
    return max(0.4, 1.0 - 0.05 * (words - 18))


def sentence_score(text: str, words: list[str], names: int, position: float, rules: Rules) -> float:
    """What the sentence is worth by itself, whichever of its words is looked up.

    ``words`` are its words in small letters, in order; ``names`` how many of them are names.
    """

    score = length_score(len(words))
    if not score:
        return 0.0
    if not START.match(text) or not END.search(text):
        score *= 0.3
    if any(text.count(a) != text.count(b) for a, b in rules.quotes) or text.count('"') % 2:
        score *= 0.5
    if text[0] == "‘" and not text.rstrip(".!?,").endswith("’"):
        score *= 0.5
    if rules.dialect and rules.dialect.search(text):
        score *= 0.2
    score *= (1.0, 0.92, 0.7)[names] if names < 3 else 0.4
    if words[0] in rules.joiners:
        score *= 0.8
    elif words[0] in rules.pointers:
        score *= 0.92
    score *= 0.9 ** sum(text.count(mark) for mark in HEAVY)
    return score * (1.0 - 0.15 * min(max(position, 0.0), 1.0))


def _near(tokens: list[Any], index: int, step: int) -> str:
    """The nearest word beside the looked-up one: what tells one pattern of use from another."""

    index += step
    while 0 <= index < len(tokens):
        if tokens[index].is_alpha:
            return tokens[index].text.lower()
        index += step
    return ""


def _joined(tokens: list[Any], rules: Rules) -> dict[int, str]:
    """German "zog ... aus" is ausziehen: the particle goes back to the finite verb before it."""

    if rules.separable is None:
        return {}
    finite, particle = rules.separable
    found, verb = {}, None
    for index, token in enumerate(tokens):
        if token.tag_ in finite:
            verb = index
        elif token.tag_ == particle and verb is not None:
            found[verb] = token.text.lower() + tokens[verb].lemma_
            verb = None
    return found


def candidates(
    blocks: Iterable[Block],
    language: str,
    *,
    pipeline: Any,
    frequency: Callable[[str], float],
    keep: int = KEEP,
) -> list[Candidate]:
    """The best ``keep`` sentences for every headword and part of speech of these blocks.

    ``pipeline`` is the language's spaCy pipeline with sentence boundaries; ``frequency`` gives a
    word's zipf frequency in this language.
    """

    rules = RULES[language]
    known: dict[str, float] = {}

    def zipf(word: str) -> float:
        if word not in known:
            known[word] = frequency(word)
        return known[word]

    best: dict[tuple[str, str], list[Candidate]] = defaultdict(list)
    blocks = list(blocks)
    documents = pipeline.pipe((block.text for block in blocks), batch_size=64)
    for block, document in zip(blocks, documents, strict=True):
        for sentence in document.sents:
            raw = sentence.text
            text = raw.strip()
            if not text:
                continue
            start = sentence.start_char + len(raw) - len(raw.lstrip())
            tokens = list(sentence)
            words = [token for token in tokens if token.is_alpha]
            if not words:
                continue
            names = sum(token.pos_ == "PROPN" for token in words)
            base = sentence_score(
                text, [token.text.lower() for token in words], names, block.position, rules
            )
            if not base:
                continue
            rare = [
                index
                for index, token in enumerate(tokens)
                if token.is_alpha
                and token.pos_ != "PROPN"
                and zipf(token.text.lower()) < rules.rare
            ]
            base *= rules.unknown ** sum(zipf(tokens[i].text.lower()) == 0 for i in rare)
            lemmas = [token.lemma_.lower() if rules.lower else token.lemma_ for token in words]
            joined = _joined(tokens, rules)
            seen: set[tuple[str, str]] = set()
            for index, token in enumerate(tokens):
                if not token.is_alpha or token.pos_ not in CONTENT:
                    continue
                lemma = token.lemma_.lower() if rules.lower else token.lemma_
                if not lemma.strip():
                    continue
                # horse-drawn, fine-looking: a part of another word; twice: which use is meant?
                beside = (
                    tokens[index - 1].text if index else "",
                    tokens[index + 1].text if index + 1 < len(tokens) else "",
                )
                if "-" in beside or lemmas.count(lemma) > 1:
                    continue
                if index in joined:
                    lemma = joined[index]
                    if zipf(lemma.lower()) == 0:
                        continue
                key = (lemma, token.pos_)
                if key in seen:
                    continue
                seen.add(key)
                others = sum(1 for i in rare if i != index)
                very = sum(1 for i in rare if i != index and zipf(tokens[i].text.lower()) < 2.5)
                score = base * max(0.1, 1.0 - 3.0 * others / len(words)) * rules.very**very
                kept = best[key]
                if len(kept) == keep and score <= kept[-1].score:
                    continue
                if any(row.text == text for row in kept):
                    continue
                word_start = token.idx - start
                kept.append(
                    Candidate(
                        lemma=lemma,
                        pos=token.pos_,
                        score=round(score, 4),
                        chapter=block.chapter,
                        block_id=block.block_id,
                        start=start,
                        end=start + len(text),
                        word_start=word_start,
                        word_end=word_start + len(token.text),
                        text=text,
                        before=_near(tokens, index, -1),
                        after=_near(tokens, index, 1),
                    )
                )
                kept.sort(key=lambda row: -row.score)
                del kept[keep:]
    return [row for rows in best.values() for row in rows]
