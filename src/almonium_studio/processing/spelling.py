"""Which spelling a text is written in, and the same text in another spelling.

Two languages have more than one: English is spelled the British way or the American, and
German was spelled one way from 1901 until the reform of 1996 and is spelled another way
since. English first.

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

German goes one way only: a text in the spelling from before 1996 (``daß``, ``mußte``,
``rauh``, ``jedesmal``, ``irgend etwas``) is put into today's, never the reverse. Its table
is ``spelling_de.tsv`` and holds the words of the books in the library, each one looked at:
a word that is not in it is left as it is printed. What differs from English:

- One old word may be two today (``jedesmal``, ``jedes Mal``) and two may be one
  (``irgend etwas``, ``irgendetwas``), so the table holds short phrases as well, and a
  phrase may ask for what follows it (``um so`` is ``umso`` only before a comparative).
- German writes every noun with a capital, so a capital says nothing about a name. A name
  there is a table word that a text puts after ``Herr``, ``Frau`` or another title: the
  teacher Stengel in Buddenbrooks is not a ``Stängel``. A few words are another word with a
  capital (``Floß`` the raft keeps its ß, ``floß`` the verb is ``floss``); the table lists
  them (``noun``).
- Only what the reform changed in every sentence is in the table. Whether ``im allgemeinen``
  takes a capital today depends on what follows it, so it stays as printed; and a form that
  today's spelling still allows (``Photographie``, ``selbständig``, the ``Geschoß`` of an
  Austrian author) is not touched.
- A word with ß that the table has not seen and that is not one of the stems which keep
  their ß (``Fuß``, ``groß``, ``Straße``) is reported (``unseen``): the next book brings
  words these did not have.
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
# German as it is spelled since the reform of 1996, and as it was spelled from 1901 until
# then. The names are the ones BCP 47 gives the two.
TODAYS = "de-1996"
BEFORE_1996 = "de-1901"
MIXED = "mixed"
ENGLISH = "en"
GERMAN = "de"
# For each language whose spelling is measured, the spellings a text in it can be written
# in, and what its table calls the side that reads each.
SPELLINGS = {
    ENGLISH: {BRITISH: "gb", AMERICAN: "us"},
    GERMAN: {TODAYS: "new", BEFORE_1996: "old"},
}
LANGUAGES = frozenset(SPELLINGS)
SIDES = {label: side for sides in SPELLINGS.values() for label, side in sides.items()}
_LANGUAGE = {label: language for language, sides in SPELLINGS.items() for label in sides}

# Portuguese is told apart and not respelled. Brazil and Portugal differ in grammar and in
# words more than in letters, so no table puts one into the other. What tells a text of
# ours apart is how it says that something is going on: "está fazendo" in Brazil, "está a
# fazer" in Portugal. Only with the verb estar: "continuou a andar" is said in both. A
# novel of the nineteenth century says "está a fazer" in Brazil too, so this is no measure
# of an original.
PORTUGUESE = "pt"
BRAZILIAN = "pt-BR"
EUROPEAN = "pt-PT"
_ESTAR = (
    r"\best(?:ou|ás|á|amos|ais|ão|ava|avas|ávamos|avam|ive|iveste|eve|ivemos|iveram|ivesse"
    r"|ivessem|iver|iverem|arei|ará|arão|aria|ariam|eja|ejam|ar|arem|ando|ado)"
)
TOLD_APART = {
    PORTUGUESE: {
        # not "estava quando" or "está lindo"
        BRAZILIAN: re.compile(
            _ESTAR + r"\s+(?!(?:quando|lindo|brando|horrendo|estupendo)\b)"
            r"[^\W\d_]+[aeio]ndo\b",
            re.IGNORECASE,
        ),
        # not "estava a mulher" or "está a par"
        EUROPEAN: re.compile(
            _ESTAR + r"\s+a\s+(?!(?:mulher|par|lugar|mar|ar|lar|bar|colher|altar|luar)\b)"
            r"[^\W\d_]+[aei]r\b",
            re.IGNORECASE,
        ),
    }
}
# Every language a text's spelling or variety is counted in.
MEASURED = LANGUAGES | frozenset(TOLD_APART)


def forms(language: str) -> frozenset[str]:
    """The labels a text in this language can have, mixed aside: en-GB and en-US, pt-BR and
    pt-PT; none for a language that is not counted."""

    return frozenset(SPELLINGS.get(language) or TOLD_APART.get(language) or ())


MIN_EVIDENCE = 15
CLEAR_SHARE = 0.90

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
# A German name is a table word that follows one of these, with a first name between or
# without: Herr Stengel, Herr Marcellus Stengel.
_NAMED = re.compile(
    r"\b(?:Herrn?|Frau|Fräulein|Frl\.|Doktor|Dr\.|Professor|Prof\.|Pastor|Konsul|Konsulin"
    r"|Senator|Direktor|Lehrer|Kandidat|Onkel|Tante|Baron|Baronin|Graf|Gräfin|Major|Leutnant"
    r"|Hauptmann|Oberst|Madame|Mademoiselle|Monsieur|Mister|Mr\.|Mrs\.|Miß|Miss)"
    r" ((?:(?:von|van|de) )?[A-ZÄÖÜ][^\W\d_]+(?: [A-ZÄÖÜ][^\W\d_]+)?)"
)
# Once is a sentence that happens to read that way ("gab dem Fräulein Kuß um Kuß").
_NAMED_TIMES = 2
_LETTER = r"[^\W\d_]"
# What must follow a phrase for it to be the one the table means: "um so besser" is "umso
# besser" today, and "um so zu leben" and "um so schwer geprüft zu werden" are as they
# were. A comparative follows, and that is none of the words below; a bare one stands
# before no noun ("um so voller Sehnsucht"); and the clause ends in no infinitive with zu,
# where um opens it and so belongs to the next word ("um so länger zu leben"). What is
# doubtful stays as it is printed.
# The small words that end like a comparative.
_NO_COMPARATIVE = (
    "aber|aller|allhier|anderer|außer|beider|deiner|derer|dieser|dreier|einer|einiger"
    "|entweder|etlicher|euer|euerer|eurer|fürder|heuer|hier|hinwieder|ihrer|immer|irgendeiner"
    "|irgendwelcher|jeder|jedweder|jeglicher|jener|keiner|leider|mancher|mehrerer|meiner"
    "|nimmer|oder|sämtlicher|seiner|selber|solcher|sonder|unsereiner|unserer|unsrer|vieler"
    "|vier|weder|weitere[mns]?|welcher|wider|wieder|zuwider|zweier"
    "|(?:dar|dr|hier|hin|her|r|vor|vorn|kopf|tags|gegen|demgegen|wor)über"
    "|(?:dar|dr|hier|hin|her|r|mit|wor)unter|(?:da|hier|wo)hinter"
    "|(?:bis|da|dort|ein|hier|hinter|je|nach|neben|seit|um|vor|wo|anderswo|irgendwo"
    "|nirgendwo|ringsum|bei|rund)her"
)
# The adjectives whose own form ends so, with their endings: schwer, schwere, schweren.
# schwerer is the comparative. The first group also as the end of a longer word
# (folgenschwer, todsicher, menschenleer, miteinander): no comparative ends that way.
_ENDS_IN_ER = (
    _LETTER + "*(?:wer|sicher|leer|bitter|sauber|munter|teuer|sauer|finster|d[uü]ster"
    "|schwanger|quer|einander)"
    "|ander|äußer|besonder|bieder|clever|geheuer|hager|heiser|heiter|hinter|illuster|inner"
    "|integer|koscher|lecker|leger|locker|mager|makaber|mehrer|mittler|nieder|ober|ocker"
    "|peripher|proper|queer|schier|schütter|sinister|super|tapfer|über|ungeheuer|unser|unter"
    "|vorder|wacker"
)
_COMPARATIVE = re.compile(
    r" (?!(?:" + _NO_COMPARATIVE + "|(?:" + _ENDS_IN_ER + ")(?:e[mns]?)?)(?!" + _LETTER + "))"
    r"(?=[a-zäöüß])(?P<word>mehr|weniger|" + _LETTER + r"{2,}er(?P<ending>e[mnrs]?)?)"
    r"(?!" + _LETTER + ")"
)
_NOUN_NEXT = re.compile(r" [A-ZÄÖÜ]")
_CLAUSE_END = re.compile(r"[,;:.!?()\"„“”»«–—]")
_INFINITIVE = re.compile(r"\bzu\s+[a-zäöüß]+n\b|\b[a-zäöüß]+zu[a-zäöüß]+n\b")


def _before_a_comparative(text: str, at: int) -> bool:
    found = _COMPARATIVE.match(text, at)
    if found is None:
        return False
    bare = not found.group("ending") and found.group("word") not in ("mehr", "weniger")
    if bare and _NOUN_NEXT.match(text, found.end()):
        return False
    ends = _CLAUSE_END.search(text, found.end())
    clause = text[found.end() : ends.start() if ends else len(text)]
    return _INFINITIVE.search(clause) is None


_FOLLOWED = {"um so": _before_a_comparative}
# The stems that keep their ß today, because the vowel before it is long. A German word
# with ß that the table has not seen is unknown unless every ß in it is in one of these or
# follows a diphthong, which is always long.
_LONG = (
    "fuß", "füß", "gruß", "grüß", "buß", "büß", "muße", "müßig", "ruß", "süß", "maß", "mäß",
    "spaß", "späß", "fraß", "fräß", "saß", "säß", "gaß", "gäß", "groß", "größ", "bloß",
    "blöß", "stoß", "stöß", "schoß", "schöß", "floß", "flöß", "kloß", "klöß", "soße",
    "gefäß", "gesäß", "straß", "sträß", "aßen",
)  # fmt: skip
_DIPHTHONGS = ("ei", "ai", "au", "äu", "eu", "ie")
_UNSEEN_SHOWN = 20


def _rows(path: Path) -> dict[str, dict[str, str]]:
    found: dict[str, dict[str, str]] = {}
    if not path.exists():
        return found
    for line in path.read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            side, word, target = line.split("\t")
            found.setdefault(side, {})[word] = target
    return found


def _file(kind: str, language: str) -> Path:
    return Path(__file__).with_name(f"{kind}_{language}.tsv")


@cache
def tables(language: str = ENGLISH) -> dict[str, dict[str, str]]:
    """For each side, the words it does not write and how it writes them.

    The German table has three more kinds of row: ``noun``, a word that is another word
    with a capital; ``same``, a word with ß that was looked at and stays as it is (a name, a
    dialect form, a spelling that is still allowed); and ``ss``, a word typed with ss where
    today's spelling has ß (``_TYPED``).
    """

    return _rows(_file("spelling", language))


@cache
def everyday_words(language: str = ENGLISH) -> dict[str, dict[str, str]]:
    """For each side, the everyday words a text we write there has in another form."""

    return _rows(_file("everyday", language))


# Rows a side reads like its own that are not the other spelling: a German word typed with
# ss where today's spelling has ß (heisst, as the Swiss write) goes to today's spelling and
# counts as a word that is not in it, but its ß says nothing about which spelling a text is
# in: the one from before 1996 writes heißt too.
_TYPED = {"new": "ss"}
# A text is typed without ß where at least this many of its words are such rows and they
# outnumber its words with ß. In any other text such a word is a name or a quotation
# (Weiss & Co., Burgen-strasse 16) and is one of the text's names, in either case.
_TYPED_MIN = 5


@cache
def _typed(language: str) -> frozenset[str]:
    known = tables(language)
    return frozenset(word for kind in _TYPED.values() for word in known.get(kind, {}))


def _is_kept(token: str, word: str, kept: frozenset[str]) -> bool:
    """Whether the text keeps this word as it is: a name with its capital, or a word typed
    with ss in a text that writes ß. A row that is another word with a capital (Ass, the
    card) is kept with its capital only."""

    if word not in kept:
        return False
    return token[0].isupper() or (
        word in _typed(GERMAN) and word not in tables(GERMAN).get("noun", {})
    )


@cache
def _held(spelling: str, everyday: bool) -> dict[str, str]:
    language, side = _LANGUAGE[spelling], SIDES[spelling]
    known = tables(language)
    table = known.get(side, {}) | known.get(_TYPED.get(side, ""), {})
    return table | everyday_words(language).get(side, {}) if everyday else table


@cache
def _phrases(spelling: str, everyday: bool) -> re.Pattern | None:
    """The table's entries of more than one word, as one pattern; None where it has none."""

    keys = sorted((key for key in _held(spelling, everyday) if " " in key), key=len, reverse=True)
    if not keys:
        return None
    # not a part of a longer or a hyphenated word: "auf deutsch-französisch"
    return re.compile(
        rf"(?<!{_LETTER})(?<!-)(?:" + "|".join(map(re.escape, keys)) + rf")(?!{_LETTER}|-)",
        re.IGNORECASE,
    )


@cache
def version(language: str = ENGLISH) -> str:
    """Moves with the language's table and with the numbers a label is decided by."""

    rules = f"{MIN_EVIDENCE}:{CLEAR_SHARE}:".encode()
    if language in TOLD_APART:
        # "own": in a level only the turns it wrote itself are counted (``evidence``)
        patterns = "".join(pattern.pattern for pattern in TOLD_APART[language].values())
        counted = f"own:{patterns}".encode()
    else:
        counted = _file("spelling", language).read_bytes()
    return f"spelling-{language}-{hashlib.sha256(rules + counted).hexdigest()[:12]}"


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


def names(texts: Iterable[str], language: str = ENGLISH) -> frozenset[str]:
    """The table's words these texts use as names, which keep their spelling with a capital.

    English: a word capitalised inside a sentence. German: a word that follows a title at
    least ``_NAMED_TIMES`` times, and the words the table lists as another word with a
    capital; and, unless the text is typed without ß (``_TYPED_MIN``), the words the table
    lists as typed with ss, which keep their spelling there in either case.
    """

    known = tables(language)
    if language == GERMAN:
        held, typed = _held(TODAYS, False), _typed(language)
        after_title: Counter[str] = Counter()
        with_ss = with_eszett = 0
        for text in texts:
            for match in _NAMED.finditer(text):
                after_title.update(
                    word.lower() for word in match.group(1).split() if word.lower() in held
                )
            for match in WORD.finditer(text):
                word = match.group(0).lower()
                with_ss += word in typed
                with_eszett += "ß" in word
        named = {word for word, times in after_title.items() if times >= _NAMED_TIMES}
        # the name's genitive is the name: Marcellus Stengels Aussprache
        named |= {word + "s" for word in named} | {word[:-1] for word in named if word[-1] == "s"}
        if not (with_ss >= _TYPED_MIN and with_ss > with_eszett):
            named |= typed
        return frozenset(named | set(known.get("noun", {})))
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
    text: str,
    spelling: str,
    kept: frozenset[str] = frozenset(),
    *,
    everyday: bool = False,
    loosely: bool = False,
) -> list[Edit]:
    """Each word of ``text`` that ``spelling`` writes another way, as an edit of the text.

    ``kept`` are the names of the text it belongs to; ``everyday`` holds a text we wrote to
    the side's everyday words as well. The places are what lets a stored text be respelled
    where it stands: its sentences and everything that points into a paragraph move by them
    (``text_edits``). ``loosely`` joins a phrase whatever follows it: every place an earlier
    reading of the rules could have changed, for taking a change back.
    """

    table = _held(spelling, everyday)
    found = []
    if (phrases := _phrases(spelling, everyday)) is not None:
        for match in phrases.finditer(text):
            token = match.group(0)
            follows = _FOLLOWED.get(token.lower())
            if follows is not None and not loosely and not follows(text, match.end()):
                continue
            written = _recased(token, table[token.lower()])
            if written != token:
                found.append(Edit(match.start(), match.end(), written))
    phrased = [(start, end) for start, end, _ in found]
    for match in WORD.finditer(text):
        if any(start < match.end() and match.start() < end for start, end in phrased):
            continue
        token = match.group(0)
        word, ending = _key(token)
        target = table.get(word)
        if target is None or _is_kept(token, word, kept):
            continue
        written = _recased(token[: len(token) - len(ending)], target) + ending
        if written != token:
            found.append(Edit(match.start(), match.end(), written))
    return sorted(found)


def respell(
    text: str, spelling: str, kept: frozenset[str] = frozenset(), *, everyday: bool = False
) -> str:
    """``text`` as ``spelling`` writes it; ``kept`` are the names of the text it belongs to."""

    return applied(text, edits(text, spelling, kept, everyday=everyday))


def put_back(text: str, was: str, kept: frozenset[str] = frozenset()) -> list[Edit]:
    """The edits that give ``text`` the words ``was`` had, where it has their other spelling.

    For taking a respelling back where the text stands; ``kept`` are the names of the text
    it belongs to. Only what is the respelling of what stood in its place is put back, a
    word or a phrase: whatever else was done to the paragraph since, a sentence rewritten or
    a footnote mark taken out, stays as it is.
    """

    now = list(WORD.finditer(text))
    words = [match.group(0) for match in now]
    found = []
    for spelling in SIDES:
        forward = edits(was, spelling, kept, everyday=True, loosely=True)
        if not forward:
            continue
        # what holding the old paragraph to this spelling makes of it, and which of its
        # words stand in the paragraph as it is
        made = applied(was, forward)
        then = list(WORD.finditer(made))
        matcher = SequenceMatcher(None, [match.group(0) for match in then], words, autojunk=False)
        stands = {
            a + step: b + step
            for a, b, size in matcher.get_matching_blocks()
            for step in range(size)
        }
        starts = {match.start(): index for index, match in enumerate(then)}
        ends = {match.end(): index for index, match in enumerate(then)}
        shift = 0
        for start, end, new in forward:
            first = starts.get(start + shift)
            last = ends.get(start + shift + len(new))
            shift += len(new) - (end - start)
            if first is None or last is None:
                continue
            here = [stands.get(index) for index in range(first, last + 1)]
            # every word of the respelling, side by side as it was written
            if None in here or here != list(range(here[0], here[0] + len(here))):
                continue
            found.append(Edit(now[here[0]].start(), now[here[-1]].end(), was[start:end]))
    return sorted(found)


@dataclass(frozen=True, slots=True)
class Evidence:
    """How many words of each spelling a text has, and which."""

    counts: dict[str, int]
    words: dict[str, tuple[tuple[str, int], ...]]
    names: tuple[str, ...]
    # German: the words with ß that the table has not seen
    unseen: tuple[tuple[str, int], ...] = ()
    # Portuguese, in a level: the turns of each side that are its author's and were left out
    authors: tuple[tuple[str, int], ...] = ()

    @property
    def spelling(self) -> str:
        """One of the language's spellings, mixed, or empty where the text is too short to say."""

        total = sum(self.counts.values())
        if total < MIN_EVIDENCE:
            return ""
        for label, count in self.counts.items():
            if count >= CLEAR_SHARE * total:
                return label
        return MIXED

    def payload(self) -> dict:
        found = {
            "spelling": self.spelling,
            "counts": dict(self.counts),
            "words": {label: [list(pair) for pair in found] for label, found in self.words.items()},
            "names": list(self.names),
            "unseen": [list(pair) for pair in self.unseen],
        }
        if self.authors:
            found["authors"] = dict(self.authors)
        return found


@cache
def _telling(language: str) -> dict[str, frozenset[str]]:
    """For each spelling of a language, the words only it writes.

    They are the words the other side's table reads. German has one table, from the old
    spelling to today's, so today's words are the ones that table writes.
    """

    known, sides = tables(language), SPELLINGS[language]
    found = {}
    for label, side in sides.items():
        read = {
            word
            for other in sides.values()
            if other != side
            for word in known.get(other, {}) | known.get(_TYPED.get(other, ""), {})
            if " " not in word
        }
        if not any(known.get(other) for other in sides.values() if other != side):
            mine = known.get(side, {})
            read = {target.lower() for target in mine.values() if " " not in target} - set(mine)
        found[label] = frozenset(read)
    return found


@cache
def _settled(word: str) -> bool:
    """Whether every ß of a German word stands where today's spelling keeps it."""

    kept = {
        at + stem.index("ß")
        for stem in _LONG
        for at in range(len(word))
        if word.startswith(stem, at)
    }
    return all(
        at in kept or word[max(0, at - 2) : at] in _DIPHTHONGS
        for at, letter in enumerate(word)
        if letter == "ß"
    )


def _turns(pattern: re.Pattern, text: str) -> list[str]:
    return [" ".join(match.group(0).lower().split()) for match in pattern.finditer(text)]


def _own(found: list[str], his: list[str]) -> list[str]:
    """The turns of one side in a paragraph of a level that the level wrote itself.

    As many as the author has in the same paragraph are his: first the ones in his very
    words, then, for each turn of his that is left, one more (a level that puts his
    "estivesse a espiar" into "estava a espiar" has kept his turn).
    """

    left, own = Counter(his), []
    for turn in found:
        if left[turn]:
            left[turn] -= 1
        else:
            own.append(turn)
    return own[sum(left.values()) :]


def evidence(
    texts: Iterable[str],
    language: str = ENGLISH,
    *,
    shown: int = 12,
    theirs: Iterable[str] | None = None,
) -> Evidence:
    """Count the words only one spelling writes, leaving the text's names out. In a language
    that is told apart (Portuguese), count the turns of phrase only one side uses.

    ``theirs`` is given for a level in such a language: what the author wrote in each of the
    paragraphs, in their order. A turn he has in the same paragraph is his and is left out,
    so that only what the level wrote itself is counted: a Brazilian of 1890 writes "estava
    a pedir", and a level that keeps his sentence has not written European Portuguese.
    """

    texts = list(texts)
    if language in TOLD_APART:
        wrote = list(theirs) if theirs is not None else [""] * len(texts)
        turns = {label: Counter() for label in TOLD_APART[language]}
        kept = dict.fromkeys(TOLD_APART[language], 0)
        for text, his in zip(texts, wrote, strict=True):
            for label, pattern in TOLD_APART[language].items():
                found = _turns(pattern, text)
                own = _own(found, _turns(pattern, his)) if his and found else found
                turns[label].update(own)
                kept[label] += len(found) - len(own)
        return Evidence(
            counts={label: sum(counted.values()) for label, counted in turns.items()},
            words={label: tuple(counted.most_common(shown)) for label, counted in turns.items()},
            names=(),
            authors=tuple(kept.items()) if theirs is not None else (),
        )
    telling = _telling(language)
    kept = names(texts, language)
    looked_at = set()
    if language == GERMAN:
        known = tables(language)
        looked_at = set(known.get("new", {})) | set(known.get("same", {}))
    found: dict[str, Counter[str]] = {label: Counter() for label in telling}
    unseen: Counter[str] = Counter()
    for text in texts:
        for match in WORD.finditer(text):
            token = match.group(0)
            word, _ = _key(token)
            if _is_kept(token, word, kept):
                continue
            for label, words in telling.items():
                if word in words:
                    found[label][word] += 1
                    break
            else:
                if language == GERMAN and "ß" in word and not (word in looked_at or _settled(word)):
                    unseen[word] += 1
    return Evidence(
        counts={label: sum(counted.values()) for label, counted in found.items()},
        words={label: tuple(counted.most_common(shown)) for label, counted in found.items()},
        names=tuple(sorted(kept)),
        unseen=tuple(unseen.most_common(_UNSEEN_SHOWN)),
    )
