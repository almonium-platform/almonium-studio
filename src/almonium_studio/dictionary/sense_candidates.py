"""Batch reads of the published dictionary: from the dictionary service where LEXICON_URL is
set, which runs the same query (its SenseCandidateStore; a change here belongs there too), or
through a read-only connection to its database where only that is.

The service is asked wherever Studio and the dictionary are not on one host: the owner's
laptop, and the deployed Studio since it moved to a server of its own (December 2026). On
24 December 2026 both ways gave the same rows for 51 words of four languages.

Another spelling of a lexeme (colour beside color) is an alias of its entry, so the query
reads no ``lexeme.spellings``: the part that did walked every lexeme of the language and
cost the service 400 ms a question. It was dropped from both on 24 December 2026, with the
same rows for five sets of words on the live dictionary.

A dictionary that cannot be reached, or answers with a server error, raises
``DictionaryAway``: a passing state, which the jobs that look words up wait out the way they
wait out a database that is away. An answer that refuses the request (a wrong key, a request
it cannot read) is not one, and is raised as it came.
"""

import hashlib
import hmac
import json
import time
from collections import defaultdict

import requests
from django.conf import settings
from django.db import connections

from almonium_studio.jobs import circuits
from almonium_studio.jobs.retry import Unavailable

WORDS_AT_ONCE = 500


class DictionaryAway(Unavailable):
    """The dictionary service could not be reached or failed in passing; ask again later."""


@circuits.protect("dictionary")
def _ask(language, words, timeout):
    body = json.dumps({"language": language, "words": words}, ensure_ascii=False).encode()
    timestamp = str(int(time.time()))
    signed = hmac.new(
        settings.LEXICON_SECRET.encode(), f"{timestamp}.".encode() + body, hashlib.sha256
    )
    try:
        response = requests.post(
            f"{settings.LEXICON_URL}/internal/lexicon/sense-candidates",
            data=body,
            headers={
                "Content-Type": "application/json",
                "X-Almonium-Studio-Timestamp": timestamp,
                "X-Almonium-Studio-Signature": signed.hexdigest(),
            },
            timeout=timeout,
        )
    except (requests.ConnectionError, requests.Timeout) as error:
        raise DictionaryAway(f"The dictionary did not answer: {error}") from error
    if response.status_code >= 500:
        raise DictionaryAway(f"The dictionary answered {response.status_code}.")
    response.raise_for_status()
    return response.json()["candidates"]


def lookup(language, words, *, with_headword=False, timeout=60):
    candidates = defaultdict(list)
    if not words:
        return candidates
    if settings.LEXICON_URL:
        for start in range(0, len(words), WORDS_AT_ONCE):
            for found in _ask(language, words[start : start + WORDS_AT_ONCE], timeout):
                row = (found["sense"], found["lemma"], found["pos"], found["definition"])
                candidates[found["word"]].append(
                    (*row, found["headword"]) if with_headword else row
                )
        return candidates
    with connections[settings.LEXICON_DATABASE_ALIAS].cursor() as cursor:
        cursor.execute(
            """
            WITH wanted(word) AS (SELECT unnest(%s::text[])), hits AS (
                SELECT w.word, l.id FROM wanted w JOIN lexicon.lexeme l
                  ON l.language=%s AND (lower(l.headword)=w.word OR lower(l.lemma)=w.word)
                UNION
                SELECT w.word, f.lexeme_id FROM wanted w JOIN lexicon.lexeme_form f
                  ON f.language=%s AND f.normalized_form=w.word
                UNION
                SELECT w.word, l.id FROM wanted w JOIN lexicon.entry_alias a
                  ON a.language=%s AND a.normalized_alias=w.word
                  JOIN lexicon.lexeme l ON l.language=a.language AND l.headword=a.headword
                UNION
                SELECT w.word, l.id FROM wanted w JOIN lexicon.spelling sp
                  ON sp.language=%s AND sp.spelling=w.word
                  CROSS JOIN LATERAL jsonb_array_elements_text(sp.lemmas) base(lemma)
                  JOIN lexicon.lexeme l ON l.language=sp.language
                    AND lower(l.lemma)=lower(base.lemma)
            )
            SELECT h.word, s.sense_key, l.lemma, l.pos, s.definition, l.headword
            FROM hits h JOIN lexicon.lexeme l ON l.id=h.id
            JOIN lexicon.sense s ON s.lexeme_id=h.id
        """,
            [words, language, language, language, language],
        )
        for word, key, lemma, pos, definition, headword in cursor:
            row = (str(key), lemma, pos, definition)
            candidates[word].append((*row, headword) if with_headword else row)
    return candidates
