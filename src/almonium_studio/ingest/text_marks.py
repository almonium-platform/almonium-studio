"""Marks a digitiser or a typesetter left in the words of a book.

What an old e-text writes for italics (``_so_``, ``#so#``), hyphens that only broke a line, a
scrap of HTML that stayed text, the way back from a note, and the large first letter of a
chapter that was a picture. All of it can be told from the text alone, in every edition of the
book, so the same rules serve a new import and the books made before there were any.
"""

from __future__ import annotations

import re

from bs4 import NavigableString, Tag

from almonium_studio.ingest.common import normalize_text
from almonium_studio.languages import LANGUAGE_ALIASES
from almonium_studio.models import ContentBlock
from almonium_studio.processing.text_edits import Edit, applied

SOFT_HYPHEN = "\u00ad"
# Only a pair that opens before a word: "snake_case", "N_w Yo_k" and a lone "#5" are left alone.
_EMPHASIS = (
    re.compile(r"(?<!\w)_(?=[^\s_])[^_\n]{2,400}?(?<=[^\s_])_"),
    re.compile(r"(?<![\w#])#(?=\w)[^#\n]{1,400}?(?<=[^\s#])#(?![\w#])"),
)
_MARKUP = re.compile(r"\s*\bclass=\"[\w -]*\"")
_WAY_BACK = re.compile(
    r"^(?:Note|Footnote|Fußnote|Anmerkung|Nota)\s*\d+\s*:\s*(\((?:retour|return|zurück|volver)\)\s*)"
)
# "celui- là", "Saint- Augustin": a line of the printed page ended at the hyphen. German and
# the Scandinavian languages leave a word open that way on purpose ("Hin- und Hergehen").
# Greek writes no hyphen inside a word, so there the hyphen goes with the space.
_OPEN_HYPHEN = {
    "fr": re.compile(r"(?<=[a-zà-öø-ÿœ])-( )(?=[^\W\d_])"),
    "pt": re.compile(
        r"(?<=[a-zà-öø-ÿ])-( )(?=(?:me|te|se|nos|vos|lhes?|[oa]s?|l[oa]s?|n[oa]s?)\b)"
    ),
    "el": re.compile(r"(?<=[α-ωά-ώ])(- )(?=[α-ωά-ώ])"),
}
# A letter that is a word of its own: "I will begin", not "Iwill begin".
_LETTER_WORDS = {"en": "aio", "es": "aeouy", "fr": "ayàô", "it": "aeio", "pt": "aeoàé"}
_FIRST_LETTER = re.compile(r"[“\"'‘«]?[^\W\d_]")


def _code(language: str) -> str:
    """The two letters of a language a file may name "en-GB" or "eng"."""

    code = language.strip().lower().replace("_", "-").split("-", 1)[0]
    return LANGUAGE_ALIASES.get(code, code)


def mark_edits(text: str, language: str) -> list[Edit]:
    """The edits that take the marks out of one paragraph."""

    edits = [Edit(m.start(), m.end()) for m in re.finditer(SOFT_HYPHEN, text)]
    for pattern in _EMPHASIS:
        for match in pattern.finditer(text):
            edits += (
                Edit(match.start(), match.start() + 1),
                Edit(match.end() - 1, match.end()),
            )
    edits += [Edit(m.start(), m.end()) for m in _MARKUP.finditer(text)]
    if match := _WAY_BACK.match(text):
        edits.append(Edit(*match.span(1)))
    if pattern := _OPEN_HYPHEN.get(_code(language)):
        edits += [Edit(*m.span(1)) for m in pattern.finditer(text)]
    return sorted(edits)


def without_marks(blocks: list[ContentBlock], language: str) -> list[ContentBlock]:
    """The blocks of an import with the marks taken out of their text."""

    return [
        block.model_copy(update={"text": applied(block.text, edits)})
        if (edits := mark_edits(block.text, language))
        else block
        for block in blocks
    ]


def first_letter(alt: str, text: str, language: str) -> str | None:
    """What a picture of a letter puts before the paragraph after it, or None if nothing.

    "W" before "ITHIN a short walk" is "W"; "I" before "will begin the story" is "I ", for the
    letter is a word of its own there.
    """

    from wordfreq import zipf_frequency

    alt = alt.strip()
    word = re.match(r"[^\W\d_]+", text)
    if not _FIRST_LETTER.fullmatch(alt) or word is None:
        return None

    def known(form: str) -> float:
        try:
            return zipf_frequency(form.lower(), _code(language))
        except LookupError:
            return 0.0

    rest, joined = known(word[0]), known(alt[-1] + word[0])
    if word[0][0].isupper() and joined <= rest:
        return None  # the paragraph begins with a whole word: the picture is not its letter
    alone = alt[-1].lower() in _LETTER_WORDS.get(_code(language), "")
    return f"{alt} " if alone and rest > joined else alt


def restore_first_letters(root: Tag, language: str) -> None:
    """Put the letter back where a chapter opens with a picture of one."""

    for image in root.find_all("img"):
        if not _FIRST_LETTER.fullmatch(str(image.get("alt") or "").strip()):
            continue
        following = next(
            (
                node
                for node in image.next_elements
                if type(node) is NavigableString and str(node).strip()
            ),
            None,
        )
        if following is None:
            continue
        text = str(following).lstrip()
        letter = first_letter(str(image["alt"]), text, language)
        if letter is None:
            continue
        following.replace_with(NavigableString(letter + text))
        holder = image.parent
        image.decompose()
        while holder is not None and holder.name in {"div", "figure", "span"}:
            outer = holder.parent
            if normalize_text(holder) or holder.find(["img", "svg"]):
                break
            holder.decompose()
            holder = outer
