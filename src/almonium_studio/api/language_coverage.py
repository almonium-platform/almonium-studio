"""Public language support in the deployed Studio image. No model loading or book reads."""

import re
from functools import lru_cache

from django.conf import settings
from django.http import HttpResponse, JsonResponse
from django.views.decorators.http import require_http_methods

from almonium_studio.dictionary import lexicon_writers
from almonium_studio.languages import LANGUAGE_CODES
from almonium_studio.processing import lexical


@lru_cache(maxsize=1)
def _resources() -> tuple[set[str], set[str]]:
    """These data files change only when the image is rebuilt."""
    from simplemma.strategies.dictionaries.dictionary_factory import SUPPORTED_LANGUAGES
    from wordfreq import available_languages

    return set(SUPPORTED_LANGUAGES), set(available_languages())


def _headwords(language: str, model: str | None) -> str | None:
    if not model:
        return None
    if language in lexical.UNINFLECTED_LANGUAGES:
        return "surface"
    if language in lexical.TOKENIZER_LEMMA_LANGUAGES:
        return "tokenizer"
    return "model"


def _coverage() -> dict:
    dictionaries, frequencies = _resources()
    writers = dict.fromkeys(lexicon_writers.PILOT_LANGUAGES, "trial")
    writers.update(dict.fromkeys(lexicon_writers.LANGUAGES, "live"))
    rows = {}
    for language in sorted(LANGUAGE_CODES | dictionaries | frequencies | writers.keys()):
        # The image build checks every configured model. Only expose package names, never paths.
        model = settings.NLP_SPACY_MODELS.get(language)
        if model and not re.fullmatch(r"[a-z]{2,3}_[a-z0-9_]+", model):
            model = None
        lemma = lexical.SIMPLEMMA_LANGUAGES.get(language, language)
        frequency = lexical.WORDFREQ_LANGUAGES.get(language, language)
        rows[language.upper()] = {
            "bookLanguage": language in LANGUAGE_CODES,
            "model": model,
            "headwordSource": _headwords(language, model),
            "simplemmaCode": lemma if lemma in dictionaries else None,
            "frequencyCode": frequency if frequency in frequencies else None,
            "writer": writers.get(language),
            "audioProduction": language in lexicon_writers.VOICED_LANGUAGES,
        }
    return rows


@require_http_methods(["GET", "HEAD", "OPTIONS"])
def language_coverage(request):
    """Allow only the public guide's credential-free read, including its service worker header."""
    if request.method == "OPTIONS":
        response = HttpResponse(status=204)
        response["Access-Control-Allow-Methods"] = "GET, HEAD"
        response["Access-Control-Allow-Headers"] = "ngsw-bypass"
    else:
        response = JsonResponse(_coverage())
    response["Access-Control-Allow-Origin"] = "*"
    response["Cache-Control"] = "no-store"
    return response
