"""Coordinate the dictionary writers that share a workspace, including reader and book requests."""
import fcntl
import hashlib
import json
import unicodedata
from contextlib import ExitStack, contextmanager

import entry_file
import lemma_gate
import prompting


@contextmanager
def claim(out, lang, words, enabled=True):
    """Take all locks in the same order, then recheck files. A crash releases every lock.

    Bound the number of files. A hash collision only serializes two unrelated calls.
    The lock covers retries and the write, not just the test that a file exists.
    """
    with ExitStack() as stack:
        if enabled:
            root = out / ".writer-locks" / lang
            root.mkdir(parents=True, exist_ok=True)
            keys = {hashlib.sha256(unicodedata.normalize("NFC", word).lower().encode()).hexdigest()[:3]
                    for word in words}
            for key in sorted(keys):
                lock = stack.enter_context((root / key).open("a"))
                fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def existing(out, lang, word, folders=None):
    """Return the existing file's headword. A frequency list can ask for Andaman as andaman.

    Do not let a different lemma like polish, an inflection or a refusal stand in for Polish.
    Without an index only trust the exact spelling of a lemma or file.
    """
    folders = prompting.dictionary_folders(lang, out) if folders is None else folders
    stem = entry_file.stem(word)
    if any((folder / f"{stem}.json").is_file() for folder in folders):
        return word
    candidates = dict.fromkeys([word.lower(), word[:1].upper() + word[1:], word.title(), word.upper()])
    for variant in candidates:
        if variant == word or variant.lower() != word.lower():
            continue
        for folder in folders:
            path = folder / f"{entry_file.stem(variant)}.json"
            if not path.is_file():
                continue
            try:
                entry = json.loads(path.read_text(encoding="utf-8"))
            except (FileNotFoundError, json.JSONDecodeError):
                continue
            for lexeme in entry.get("lexemes") or ():
                if lexeme.get("lemma") == word:
                    return variant
                if (word.islower() and lexeme.get("lemma") == variant and lemma_gate.index_path(lang).is_file()
                        and variant in lemma_gate.load(lang) and word not in lemma_gate.load(lang)):
                    return variant
    return None
