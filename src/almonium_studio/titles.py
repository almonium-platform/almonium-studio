"""Title and author casing, settled once where a book's metadata enters.

Sources shout titles often enough that the catalogue would otherwise mix
"Bleak House" with "FRANKENSTEIN, OU LE PROMÉTHÉE MODERNE". Ingestion, the
metadata stage and the upload forms all run their values through
:func:`calm_title`, so the stored title is the one every page prints and no
template needs to re-case it.
"""

from __future__ import annotations

import re

# Function words that stay lower-case inside a title once a shouting source
# title is calmed down. A few languages' worth is enough: the goal is to stop
# "FRANKENSTEIN, OU LE PROMÉTHÉE MODERNE" reading as a design decision, not to
# reproduce every house style.
_SMALL_WORDS = frozenset(
    # English
    ("a", "an", "the", "of", "and", "or", "nor", "but", "in", "on", "at", "to", "for", "by")
    + ("with", "from", "as")
    # French
    + ("le", "la", "les", "l", "un", "une", "des", "du", "de", "d", "et", "ou", "à", "au")
    + ("aux", "en", "sur")
    # German
    + ("der", "die", "das", "ein", "eine", "und", "oder", "von", "im", "am", "zu", "für")
    # Spanish and Italian
    + ("el", "los", "las", "y", "o", "del", "il", "lo", "gli", "e", "di", "della", "dei")
    + ("degli",)
    # Ukrainian and Russian
    + ("і", "й", "та", "або", "чи", "на", "в", "у", "з", "із", "до", "и", "или", "с", "из", "к")
)

_WORD = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)*", re.UNICODE)
# A one-letter elision ("l'", "d'", "O'") is not the word; the word follows it.
_ELISION = re.compile(r"^([^\W\d_])(['’])([^\W\d_])", re.UNICODE)


def calm_title(title: str) -> str:
    """A source title or author as the catalogue stores it, an all-capitals one calmed.

    A value with any lower-case letter is left exactly as it came: it already
    carries its own casing, and re-casing it would only lose information.
    """

    if not title or any(character.islower() for character in title):
        return title
    lowered = title.lower()
    first_start = None
    match = _WORD.search(lowered)
    if match:
        first_start = match.start()

    def capitalise(match: re.Match[str]) -> str:
        word = match.group(0)
        if match.start() != first_start and word in _SMALL_WORDS:
            return word
        elided = _ELISION.match(word)
        if elided:
            head, apostrophe, tail = elided.groups()
            return head.upper() + apostrophe + tail.upper() + word[3:]
        return word[0].upper() + word[1:]

    return _WORD.sub(capitalise, lowered)


# Latin letters for the scripts whose titles would otherwise leave nothing for an address:
# "Преступление и наказание" slugified to "" and the book was served as "book-28". The tables
# are the plain reader's romanisation, not a scholar's: an address is typed and read aloud.
_CYRILLIC = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "yo", "ж": "zh",
    "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o",
    "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f", "х": "kh", "ц": "ts",
    "ч": "ch", "ш": "sh", "щ": "shch", "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu",
    "я": "ya",
}  # fmt: skip
# Ukrainian reads four of those letters otherwise and has four of its own.
_UKRAINIAN = _CYRILLIC | {
    "г": "h", "ґ": "g", "е": "e", "є": "ye", "и": "y", "і": "i", "ї": "yi", "щ": "shch",
    "'": "", "’": "", "ʼ": "",
}  # fmt: skip
_GREEK = {
    "α": "a", "β": "v", "γ": "g", "δ": "d", "ε": "e", "ζ": "z", "η": "i", "θ": "th",
    "ι": "i", "κ": "k", "λ": "l", "μ": "m", "ν": "n", "ξ": "x", "ο": "o", "π": "p",
    "ρ": "r", "σ": "s", "ς": "s", "τ": "t", "υ": "y", "φ": "f", "χ": "ch", "ψ": "ps",
    "ω": "o",
}  # fmt: skip


def address_of(title: str, language: str = "") -> str:
    """A title as the Latin-letter slug of an address; empty when nothing of it can be written."""

    import unicodedata

    from django.utils.text import slugify

    letters = _UKRAINIAN if language[:2].lower() == "uk" else _CYRILLIC
    written = []
    # accents come off first, so that "ό" finds its letter and "й", "ё", "ї" keep theirs
    for letter in unicodedata.normalize("NFC", title.lower()):
        if letter in letters:
            written.append(letters[letter])
            continue
        bare = unicodedata.normalize("NFD", letter)[0]
        written.append(_GREEK.get(bare, letter))
    return slugify("".join(written))
