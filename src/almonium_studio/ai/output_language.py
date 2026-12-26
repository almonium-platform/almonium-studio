"""Offline, deterministic language gate for generated prose, never source quotations.

Language identification is statistical, not proof of fluency. Short labels and names
are ambiguous: assess short prose fields together, and longer fields separately so
an English recap cannot hide inside a Ukrainian assessment. Reject uncertainty.
"""

from functools import cache, lru_cache

from langid.langid import LanguageIdentifier, model
from lingua import IsoCode639_1, Language, LanguageDetectorBuilder

from almonium_studio.languages import normalize_language_code


class OutputLanguageError(ValueError):
    """Safe to record: contains no source or generated text."""


# Below this, langid's verdict on a single field is noise ("Before dawn, he left."
# scores English at 0.61), so shorter samples are only judged together.
MIN_ASSESSABLE_LETTERS = 40
# One field among several is judged on its own only when it is long enough to trust the
# verdict on it alone. Telling Ukrainian from Russian rests on the alphabet and holds for a
# phrase; telling one Latin-script language from another does not. At 48 and 57 letters the
# detector called plain English glosses Spanish ("Financial protection against specified
# losses or damage.", 0.69) and German ("An explicit cause-and-effect construction supports
# comprehension.", 0.87), and each rejection failed a whole analysis whose prose, read
# together, was English at 1.0. A field in the wrong language is rarely that short; a short
# one still counts in the text judged together.
MIN_FIELD_LETTERS = 100
# The most letters і a Russian text may have for naming them: about every eighteenth letter of
# Ukrainian is one.
OLD_SPELLING = 0.03
# Danish and the Norwegian of Undset's day are one written language to the detectors.
SAME_WRITTEN_PAIR = {"da", "no"}
# Galician lies between Portuguese and Spanish, and the first detector knows it by name while
# no book here is written in it. It read a judge's 143-letter Portuguese explanation of a
# word in Os Maias as Galician at 0.667 on 24 December 2026, which failed the reading of a
# 51-chapter book at window 29 of 102; twice before, a Spanish text had been refused the same
# way. A reading as Galician is settled by the second detector, choosing between the two
# neighbours alone: the text is taken for the expected one only when that detector says so.
GALICIAN = "gl"
GALICIAN_NEIGHBOURS = {"pt": "es", "es": "pt"}
# Text set in capitals is a title page, a dedication or a list of names and addresses, not
# prose: the detector read Candide's English title page ("WORKS OF VOLTAIRE ... PARIS, LEFÈVRE,
# BOOKSELLER") as French at 0.54 and once as Lao at 0.94, and a second translation of the
# same page can only come back the same. Above this share of capitals the sample is not
# assessable; the structural and exact-copy checks on it still apply.
MAX_CAPITALS_SHARE = 0.6


@lru_cache(maxsize=1)
def _identifier():
    return LanguageIdentifier.from_modelstring(model, norm_probs=True)


@lru_cache(maxsize=1)
def _cyrillic_identifier():
    return LanguageDetectorBuilder.from_languages(
        Language.UKRAINIAN,
        Language.RUSSIAN,
        Language.BULGARIAN,
        Language.MACEDONIAN,
        Language.SERBIAN,
        Language.ENGLISH,
    ).build()


def _classify(text: str, expected: str) -> tuple[str, float]:
    if expected not in {"uk", "ru"}:
        return _identifier().classify(text)
    letters = [c.lower() for c in text if c.isalpha()]
    uk = bool(set(letters) & set("іїєґ"))
    ru = bool(set(letters) & set("ыэъё"))
    # Alphabet evidence distinguishes Ukrainian/Russian, but must not let one
    # Cyrillic word disguise a predominantly English explanation.
    cyrillic = sum("\u0400" <= c <= "\u052f" for c in letters)
    if letters and cyrillic / len(letters) >= 0.8:
        if uk and ru:
            if expected == "ru" and _names_the_old_spelling(letters):
                return "ru", 1.0
            return "mixed-uk-ru", 0.0
        if uk:
            return "uk", 1.0
        if ru:
            return "ru", 1.0
    candidates = _cyrillic_identifier().compute_language_confidence_values(text)
    first = candidates[0]
    found = first.language.iso_code_639_1.name.lower()
    if (
        expected == "ru"
        and not uk
        and len(letters) >= MIN_ASSESSABLE_LETTERS
        and cyrillic / len(letters) >= 0.8
        and (found == "uk" or first.value < 0.8)
    ):
        # Russian of this length often has none of its own letters, and Ukrainian hardly ever
        # lacks an і: the detector's guess between them says less than the missing letter.
        return "ru", max(first.value, 0.8)
    return found, first.value


def _names_the_old_spelling(letters: list[str]) -> bool:
    """Whether a Russian text's few letters і come from the spelling before 1918.

    A judge of a book printed so names the letter ("ъ, ѣ, і") or cites a word ("нимфозоріи").
    None of the letters only Ukrainian has may be there.
    """

    return not set(letters) & set("їєґ") and letters.count("і") <= OLD_SPELLING * len(letters)


@cache
def _pair_identifier(first: str, second: str):
    """A detector with only two languages to choose from, or None where it knows one of
    them by no such code."""

    try:
        pair = [
            Language.from_iso_code_639_1(IsoCode639_1.from_str(code)) for code in (first, second)
        ]
    except ValueError:
        return None
    return LanguageDetectorBuilder.from_languages(*pair).build()


def _is_rather(text: str, language: str, other: str) -> bool:
    """Whether a text, known to be in one of two languages, is in ``language``."""

    identifier = _pair_identifier(*sorted((language, other)))
    if identifier is None:
        return False
    found = identifier.detect_language_of(text)
    return found is not None and found.iso_code_639_1.name.lower() == language


def _galician_for(text: str, expected: str, detected: str) -> bool:
    """Whether a text read as Galician is the expected Portuguese or Spanish after all."""

    return (
        detected == GALICIAN
        and expected in GALICIAN_NEIGHBOURS
        and _is_rather(text, expected, GALICIAN_NEIGHBOURS[expected])
    )


def set_in_capitals(text: str) -> bool:
    """Whether the text is a title, a name or a label set in capitals rather than prose."""

    letters = [c for c in text if c.isalpha()]
    return bool(letters) and sum(c.isupper() for c in letters) / len(letters) >= MAX_CAPITALS_SHARE


def reads_as(text: str, language: str) -> bool:
    """Whether a text reads as ``language`` with confidence: a source block that does not is a
    quotation, a cipher or a note in another tongue, and a translation may carry it unchanged."""

    expected = normalize_language_code(language)
    detected, confidence = _classify(text, expected)
    detected = {"nb": "no", "nn": "no"}.get(detected, detected)
    if expected in SAME_WRITTEN_PAIR and detected in SAME_WRITTEN_PAIR:
        return True
    if _galician_for(text, expected, detected):
        return True
    return detected == expected and confidence >= 0.8


def validate_output_language(
    texts: list[str], language: str, *, source_language: str | None = None
) -> None:
    """Refuse prose that is not in the expected language.

    The whole text must read as the expected language. A long field judged on its own is
    refused when it reads as another language; with ``source_language`` named, as a
    translation names the language it came from, a lone field is refused only when it reads
    as that source, left untranslated. A field in a third language is then a quotation the
    text carries by right: Marianela's English translation was refused on a Latin passage
    read as Latin at 1.000.

    Between two close languages the detector's word for the source is not enough. It read a
    Spanish paragraph of Quincas Borba as Portuguese at 1.000 for the names in it ("Doctor,
    aquí está mi amigo Christiano de Almeida e Palha"), and one of Os Maias likewise; each
    refused a whole finished book on 25 November 2026. A lone field read as the source is
    refused only when a second detector, choosing between the two languages alone, also reads
    it as the source.
    """

    expected = normalize_language_code(language)
    source = normalize_language_code(source_language) if source_language else None
    prose = [text.strip() for text in texts if text.strip()]
    if not prose or set_in_capitals("\n".join(prose)):
        return
    candidates = ["\n".join(prose)]
    if len(prose) > 1:
        minimum = MIN_ASSESSABLE_LETTERS if expected in {"uk", "ru"} else MIN_FIELD_LETTERS
        candidates += [t for t in prose if sum(c.isalpha() for c in t) >= minimum]
    for index, text in enumerate(candidates):
        detected, confidence = _classify(text, expected)
        # langid distinguishes Norwegian Bokmål and Nynorsk; the catalogue does not.
        detected = {"nb": "no", "nn": "no"}.get(detected, detected)
        # Norwegian prose of Undset's day is Riksmål, which the detectors read as Danish:
        # Jenny's pilot was refused at "detected da, confidence 0.907". For a Norwegian
        # book, Danish is the same written language of that time, not the wrong one.
        if expected == "no" and detected == "da":
            detected = "no"
        # The same pair the other way: Danish prose splits the detectors between da and no, so
        # Ved Vejen's B2 was refused at "detected da, confidence 0.547". For either language of
        # that written pair, a reading as either is a reading as the expected one.
        if expected in SAME_WRITTEN_PAIR and detected in SAME_WRITTEN_PAIR:
            detected, confidence = expected, max(confidence, 0.8)
        # Portuguese or Spanish read as Galician, and the second detector takes it for the
        # expected one of the two: the expected language, as surely as the gate asks
        if _galician_for(text, expected, detected):
            detected, confidence = expected, max(confidence, 0.8)
        # The gate is against prose in the wrong language. The whole text must be read as
        # the expected language with confidence; one block of it, short and without the
        # letters that tell Ukrainian from Russian, need only be read as that language: a
        # chapter of Wuthering Heights was refused on one such block read as Ukrainian at 0.79.
        if index > 0 and source is not None and detected not in {expected, source}:
            continue
        # a close language is not taken for the source on the first detector's word alone
        if (
            index > 0
            and source not in (None, expected)
            and detected == source
            and _is_rather(text, expected, source)
        ):
            continue
        if detected != expected or (index == 0 and confidence < 0.8):
            raise OutputLanguageError(
                f"Generated prose did not validate as {expected}: sample {index}, "
                f"detected {detected}, confidence {confidence:.3f}."
            )


def validate_analysis_language(result, language: str) -> None:
    validate_output_language(
        [
            result.spoiler_free_description,
            result.recap,
            result.setting,
            *result.themes,
            *result.content_flags,
            *(item.explanation for item in result.evidence),
            *(item.explanation for item in result.hard_words),
        ],
        language,
    )


def validate_rewritten_language(texts: list[str], language: str) -> None:
    """Gate for text written into a book: adapted blocks and audit corrections.

    Judged as one sample. Kept blocks are the source verbatim and a quotation inside
    a rewritten paragraph does not change its language, so callers pass only the
    changed text; a handful of short phrases is not enough evidence either way.
    """
    prose = "\n".join(text.strip() for text in texts if text.strip())
    # One correction is often a single sentence, and a sentence of one Romance language reads as
    # its neighbour: "Madame a des moyadors (des pièces d'or) et des diamants", 43 letters, was
    # Catalan at 0.39 and failed a whole fidelity audit. The field rule applies here too: a
    # Latin-script sample is judged alone only once it is long enough to trust the verdict.
    minimum = (
        MIN_ASSESSABLE_LETTERS
        if normalize_language_code(language) in {"uk", "ru"}
        else MIN_FIELD_LETTERS
    )
    if sum(c.isalpha() for c in prose) < minimum:
        return
    validate_output_language([prose], language)
