"""Public language support in the deployed Studio image."""

import re
from functools import lru_cache

from django.conf import settings
from django.db.models import Count, Exists, OuterRef
from django.db.models.functions import Substr
from django.http import HttpResponse, JsonResponse
from django.views.decorators.http import require_http_methods

from almonium_studio.ai.output_language import Language, _identifier
from almonium_studio.catalog.models import BookExample, ContentBlock, EditionArtifact
from almonium_studio.dictionary import lexicon_writers
from almonium_studio.dictionary.book_examples import open_editions
from almonium_studio.dictionary.translation_targets import READERS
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
    langid = set(_identifier().nb_classes)
    lingua = {lang.iso_code_639_1.name.lower() for lang in Language.all()}
    rows = {}
    for language in sorted(
        LANGUAGE_CODES
        | dictionaries
        | frequencies
        | writers.keys()
        | langid
        | lingua
        | set(READERS)
    ):
        # The image build checks every configured model. Only expose package names, never paths.
        model = settings.NLP_SPACY_MODELS.get(language)
        if model and not re.fullmatch(r"[a-z]{2,3}_[a-z0-9_]+", model):
            model = None
        lemma = lexical.SIMPLEMMA_LANGUAGES.get(language, language)
        frequency = lexical.WORDFREQ_LANGUAGES.get(language, language)
        rows[language.upper()] = {
            "translationTarget": language in READERS,
            "langid": language in langid,
            "lingua": language in lingua,
            "sentenceSplitter": ("model" if model else "rules")
            if language in LANGUAGE_CODES
            else None,
            "bookLanguage": language in LANGUAGE_CODES,
            "model": model,
            "headwordSource": _headwords(language, model),
            "simplemmaCode": lemma if lemma in dictionaries else None,
            "frequencyCode": frequency if frequency in frequencies else None,
            "writer": writers.get(language),
            "audioProduction": language in lexicon_writers.VOICED_LANGUAGES,
        }
    return rows


def _library():
    # Same visibility and text check as public_examples. A sentence may have been edited.
    standing = (
        ContentBlock.objects.filter(
            edition_id=OuterRef("edition_id"), block_id=OuterRef("block_id")
        )
        .annotate(
            sentence=Substr("text", OuterRef("start") + 1, OuterRef("end") - OuterRef("start"))
        )
        .filter(sentence=OuterRef("text"))
    )
    public = open_editions()
    examples = (
        BookExample.objects.filter(
            Exists(standing), verdict=BookExample.Verdict.PLACED, edition__in=public
        )
        .order_by()
        .values("edition__slug")
        .annotate(total=Count("pk"))
    )
    artifacts = EditionArtifact.objects.filter(edition__in=public, is_current=True).order_by()
    kinds = EditionArtifact.Kind
    profiles = artifacts.filter(kind=kinds.WORD_COUNTS, payload__profile__isnull=False).exclude(
        payload__profile=None
    )
    summaries = artifacts.filter(kind=kinds.BOOK_SUMMARY)
    return {
        "examples": {row["edition__slug"]: row["total"] for row in examples},
        "profiles": list(profiles.values_list("edition__slug", flat=True)),
        "summaries": list(summaries.values_list("edition__slug", flat=True)),
    }


def _public_read(request, read):
    """Allow only the public guide's credential-free read, including its service worker header."""
    if request.method == "OPTIONS":
        response = HttpResponse(status=204)
        response["Access-Control-Allow-Methods"] = "GET, HEAD"
        response["Access-Control-Allow-Headers"] = "ngsw-bypass"
    else:
        response = JsonResponse(read())
    response["Access-Control-Allow-Origin"] = "*"
    response["Cache-Control"] = "no-store"
    return response


@require_http_methods(["GET", "HEAD", "OPTIONS"])
def language_coverage(request):
    return _public_read(request, _coverage)


@require_http_methods(["GET", "HEAD", "OPTIONS"])
def library_coverage(request):
    return _public_read(request, _library)
