"""Curated generation lists. Saving a decision never publishes or schedules work."""

import os
import unicodedata

import requests
from django.core import signing
from django.db import IntegrityError, transaction
from django.db.models import Q

from almonium_studio.catalog.discover_languages import DISCOVER_LANGUAGES
from almonium_studio.catalog.models import DemandHeadword

SALT = "catalog.demand.approve"


def annotate(rows):
    queries = [row["query"] for row in rows]
    listed = {}
    for word in DemandHeadword.objects.filter(Q(query__in=queries) | Q(normalized__in=queries)):
        listed[word.language, word.query] = word.headword
        listed[word.language, word.normalized] = word.headword
    for row in rows:
        key = (row["language"], row["query"])
        row["listed"] = listed.get(key)
        if not row["listed"] and row["outcome"] not in {"SERVED", "APPROVED"}:
            row["token"] = signing.dumps(key, salt=SALT)


def _headword(value):
    word = unicodedata.normalize("NFC", " ".join(value.split()))
    # Writers use the headword as a filename, alongside <word>.meta.json.
    if (
        not word.isprintable()
        or not any(c.isalpha() for c in word)
        or len(word) > 100
        or len(word.encode()) > 240
        or "/" in word
        or "\\" in word
        or word.startswith(".")
        or word.lower().endswith(".meta")
    ):
        raise ValueError("Enter a word or phrase safe to use as an entry filename.")
    return word


def _check_index(language, word):
    # The public suggestions API accepts at most 64 UTF-16 units. A longer phrase
    # has only the dashboard's recorded evidence and the editor's review.
    if len(word.encode("utf-16-le")) > 128:
        return
    base = os.getenv("ALMONIUM_API_URL", "").rstrip("/")
    try:
        response = requests.get(
            f"{base}/public/lexicon/{language.lower()}/suggestions",
            params={"prefix": word, "limit": 10},
            timeout=5,
        )
        response.raise_for_status()
        statuses = {
            item["availability"]
            for item in response.json()
            if item["headword"].lower() == word.lower()
        }
    except (requests.RequestException, ValueError, TypeError, KeyError) as exc:
        raise ValueError("Couldn’t check the dictionary. Try again.") from exc
    if statuses.intersection({"APPROVED_UNWRITTEN", "SERVED_BY_LEXICON"}):
        raise ValueError(f"“{word}” is already approved or served by the dictionary.")


def approve(token, value, username):
    try:
        language, query = signing.loads(token, salt=SALT, max_age=3600)
    except signing.BadSignature as exc:
        raise ValueError("Reload Demand and review this miss again.") from exc
    if language not in DISCOVER_LANGUAGES:
        raise ValueError("Unknown dictionary language.")
    word = _headword(value)
    normalized = word.lower()
    existing = DemandHeadword.objects.filter(language=language).filter(
        Q(query=query) | Q(normalized=normalized)
    )
    if previous := existing.first():
        return previous, False
    _check_index(language, word)
    try:
        with transaction.atomic():
            return DemandHeadword.objects.create(
                language=language,
                query=query,
                headword=word,
                normalized=normalized,
                approved_by=username,
            ), True
    except IntegrityError:
        if previous := existing.first():
            return previous, False
        raise


def generation_list(language):
    words = DemandHeadword.objects.filter(language=language.upper()).order_by("id")
    return [
        {
            "headword": word,
            "set": f"demand-{language.lower()}",
            "source": "discover-demand",
            "zipf": None,
        }
        for word in words.values_list("headword", flat=True)
    ]
