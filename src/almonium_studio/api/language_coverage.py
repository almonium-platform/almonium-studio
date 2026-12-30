"""Public language support in the deployed Studio image."""

import re
from functools import lru_cache

from django.conf import settings
from django.db import OperationalError, connection, transaction
from django.db.models import Count
from django.http import HttpResponse, JsonResponse
from django.views.decorators.http import require_http_methods

from almonium_studio.ai.output_language import Language, _identifier
from almonium_studio.catalog.models import BookExample, EditionArtifact
from almonium_studio.dictionary import lexicon_writers
from almonium_studio.dictionary.book_examples import open_editions
from almonium_studio.dictionary.translation_targets import READERS
from almonium_studio.languages import LANGUAGE_CODES
from almonium_studio.processing import grammar_guide, lexical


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
            "grammar": grammar_guide.topics(language),
            "model": model,
            "headwordSource": _headwords(language, model),
            "simplemmaCode": lemma if lemma in dictionaries else None,
            "frequencyCode": frequency if frequency in frequencies else None,
            "writer": writers.get(language),
            "audioProduction": language in lexicon_writers.VOICED_LANGUAGES,
        }
    return rows


def _examples():
    # Count the current placements. The indexer removes sentences that changed during
    # a rebuild. Reading each paragraph again here would scan the entire library.
    examples = (
        BookExample.objects.filter(verdict=BookExample.Verdict.PLACED, edition__in=open_editions())
        .order_by()
        .values("edition__slug")
        .annotate(total=Count("pk"))
    )
    return {row["edition__slug"]: row["total"] for row in examples}


def _library():
    public = open_editions()
    artifacts = EditionArtifact.objects.filter(edition__in=public, is_current=True).order_by()
    kinds = EditionArtifact.Kind
    # count_words always writes a profile. Avoid detoasting every edition's full vocabulary.
    profiles = artifacts.filter(kind=kinds.WORD_COUNTS)
    summaries = artifacts.filter(kind=kinds.BOOK_SUMMARY)
    return {
        "profiles": list(profiles.values_list("edition__slug", flat=True)),
        "summaries": list(summaries.values_list("edition__slug", flat=True)),
    }


def _bounded_read(read):
    # A slow aggregate must never occupy a web worker for the full request timeout.
    with transaction.atomic():
        if connection.vendor == "postgresql":
            with connection.cursor() as cursor:
                cursor.execute("SET LOCAL statement_timeout = '6s'")
        return read()


def _public_read(request, read, *, aggregate=False):
    """Allow only the public guide's credential-free read, including its service worker header."""
    if request.method == "OPTIONS":
        response = HttpResponse(status=204)
        response["Access-Control-Allow-Methods"] = "GET, HEAD"
        response["Access-Control-Allow-Headers"] = "ngsw-bypass"
    else:
        try:
            response = JsonResponse(_bounded_read(read) if aggregate else read())
        except OperationalError:
            response = HttpResponse(status=503)
    response["Access-Control-Allow-Origin"] = "*"
    response["Cache-Control"] = "no-store"
    return response


@require_http_methods(["GET", "HEAD", "OPTIONS"])
def grammar_articles(request, language):
    if language not in LANGUAGE_CODES:
        return HttpResponse(status=404)
    return _public_read(request, lambda: grammar_guide.articles(language))


@require_http_methods(["GET", "HEAD", "OPTIONS"])
def language_coverage(request):
    return _public_read(request, _coverage)


@require_http_methods(["GET", "HEAD", "OPTIONS"])
def library_coverage(request):
    return _public_read(request, _library, aggregate=True)


@require_http_methods(["GET", "HEAD", "OPTIONS"])
def example_coverage(request):
    return _public_read(request, _examples, aggregate=True)
