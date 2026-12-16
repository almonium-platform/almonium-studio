"""Batch reads of the published dictionary: through Studio's read-only database connection, or,
where LEXICON_URL is set (the owner's laptop), from the dictionary service, which runs the same
query (its SenseCandidateStore; a change here belongs there too)."""

import hashlib
import hmac
import json
import time
from collections import defaultdict

import requests
from django.conf import settings
from django.db import connections

WORDS_AT_ONCE = 500


def _ask(language, words):
    body = json.dumps({"language": language, "words": words}, ensure_ascii=False).encode()
    timestamp = str(int(time.time()))
    signed = hmac.new(
        settings.LEXICON_SECRET.encode(), f"{timestamp}.".encode() + body, hashlib.sha256
    )
    response = requests.post(
        f"{settings.LEXICON_URL}/internal/lexicon/sense-candidates",
        data=body,
        headers={
            "Content-Type": "application/json",
            "X-Almonium-Studio-Timestamp": timestamp,
            "X-Almonium-Studio-Signature": signed.hexdigest(),
        },
        timeout=60,
    )
    response.raise_for_status()
    return response.json()["candidates"]


def lookup(language, words, *, with_headword=False):
    candidates = defaultdict(list)
    if not words:
        return candidates
    if settings.LEXICON_URL:
        for start in range(0, len(words), WORDS_AT_ONCE):
            for found in _ask(language, words[start : start + WORDS_AT_ONCE]):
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
                SELECT w.word, l.id FROM lexicon.lexeme l
                  CROSS JOIN LATERAL jsonb_array_elements(l.spellings) v
                  JOIN wanted w ON w.word=lower(v->>'text')
                  WHERE l.language=%s AND l.spellings IS NOT NULL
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
            [words, language, language, language, language, language],
        )
        for word, key, lemma, pos, definition, headword in cursor:
            row = (str(key), lemma, pos, definition)
            candidates[word].append((*row, headword) if with_headword else row)
    return candidates
