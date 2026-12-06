"""Catalogue search and portable references for works outside the Studio library."""

import json
import os
import re
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import urlopen
from uuid import UUID

from django.core import signing

SALT = "catalog.prepared-book-queue"


def search(query):
    base = os.environ.get("ALMONIUM_API_URL", "").rstrip("/")
    if not base:
        raise ValueError("The product catalogue is not configured.")
    params = urlencode({"q": query, "limit": 15})
    try:
        with urlopen(f"{base}/public/catalog/search?{params}", timeout=6) as response:
            hits = json.load(response)
    except (URLError, TimeoutError, ValueError) as exc:
        raise ValueError("Catalogue search is unavailable. Try again shortly.") from exc
    result = []
    for hit in hits:
        row = {
            "kind": "catalogue",
            "id": str(UUID(hit["id"])),
            "title": hit["title"],
            "author": hit.get("author"),
            "year": hit.get("year"),
            "language": hit.get("originalLanguage"),
        }
        result.append({**row, "token": signing.dumps(row, salt=SALT)})
    return result


def catalogue_picks(tokens):
    rows = {}
    for token in tokens:
        try:
            row = signing.loads(token, salt=SALT)
        except signing.BadSignature as exc:
            raise ValueError("Pick the catalogue work again.") from exc
        rows[row["id"]] = (token, row)
    return list(rows.values())


def external_references(identifiers):
    rows = {}
    for value in identifiers.split():
        if match := re.fullmatch(r"Q([1-9][0-9]{0,14})", value, re.I):
            kind, key = "wikidata", f"Q{match[1]}"
        elif match := re.fullmatch(r"gutenberg:([1-9][0-9]{0,10})", value, re.I):
            kind, key = "gutenberg", match[1]
        else:
            raise ValueError(f"Unknown reference {value!r}. Use Q123 or gutenberg:123.")
        rows[(kind, key)] = {"kind": kind, "id": key}
    return list(rows.values())
