"""Reviewed additions to existing lexemes, shared alongside the writers' immutable entries."""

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
