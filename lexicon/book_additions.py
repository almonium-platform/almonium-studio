"""Senses an editor approved for existing lexemes from what our books use: the account of each approval.

The sense itself is written into the word's own file (in_place.add_sense, as it is approved; in_place.current,
before ingest derives the entry): since 24 December 2026 an entry file is the entry, and nothing beside it is
needed to serve it. What is kept here says which request was answered with which wording, so that a request
asked again gets the first approved wording and the editor can offer a sense that is not published yet."""

import hashlib
import json
import os
import tempfile


def folder(out, lang, headword):
    return out / "enrichment" / lang / hashlib.sha256(headword.encode()).hexdigest()


def read(out, lang, headword):
    return [
        json.loads(path.read_text()) for path in sorted(folder(out, lang, headword).glob("*.json"))
    ]


def save(out, lang, word, key, record):
    destination = folder(out, lang, word)
    destination.mkdir(parents=True, exist_ok=True)
    path = destination / (hashlib.sha256(key.encode()).hexdigest() + ".json")
    with tempfile.NamedTemporaryFile(mode="w", dir=destination, delete=False) as output:
        json.dump(record, output, ensure_ascii=False)
    try:
        try:
            os.link(output.name, path)  # retries keep the first approved wording
        except FileExistsError:
            pass
    finally:
        os.unlink(output.name)
    return json.loads(path.read_text())
