"""Choose the destination of a word relation from clean entries at publication time."""
import json
import re
from pathlib import Path

from wordfreq import zipf_frequency


def choose(language, source, relation, candidates):
    if len(candidates) == 1:
        return candidates[0]
    if not candidates:
        return None
    if relation["type"] == "confusable":
        # The source definition describes the other side of the contrast. Use explicit target evidence only.
        why = relation.get("why") or ""
        named = [lx for lx in candidates if any(s["definition"].casefold() in why.casefold() for s in lx["senses"])]
        return named[0] if len(named) == 1 else None
    positions = relation.get("senses") or []
    senses = [sense for n, sense in enumerate(source["senses"], 1) if not positions or n in positions]
    evidence = " ".join([relation.get("why") or "", *(sense["definition"] for sense in senses)])

    def terms(text):
        return set(re.findall(r"[^\W\d_]+", text.casefold()))

    # Only distinctive content shared with one candidate counts. Function words and the
    # target spelling itself say nothing about which homograph the writer meant.
    context = {word for word in terms(evidence) - terms(relation["lemma"])
               if len(word) > 2 and 0 < zipf_frequency(word, language) < 4.8}
    supported = []
    for candidate in candidates:
        definitions = terms(" ".join(s["definition"] for s in candidate["senses"]))
        reciprocal = any(r["lemma"] == source["lemma"] and r["pos"] == source["pos"]
                         for r in candidate.get("relations", []))
        if reciprocal or len(context & definitions) >= 2:
            supported.append(candidate)
    return supported[0] if len(supported) == 1 else None


def dependency_mark(folder, lemma):
    if not lemma or Path(lemma).name != lemma or lemma.startswith("_"):
        return None
    try:
        stat = (folder / f"{lemma}.json").stat()
    except FileNotFoundError:
        return None
    return [stat.st_mtime_ns, stat.st_size]


def resolve(entry, folder):
    """Annotate this outgoing payload, and return the dependencies of its publication fingerprint."""
    marks, targets = {}, {entry["headword"]: entry}
    for source in entry["lexemes"]:
        for relation in source.get("relations", []):
            relation.pop("target", None)
            lemma = relation["lemma"]
            if lemma not in targets:
                marks[lemma] = dependency_mark(folder, lemma)
                targets[lemma] = json.loads((folder / f"{lemma}.json").read_text(encoding="utf-8")) if marks[lemma] else {}
            candidates = [lexeme for lexeme in targets[lemma].get("lexemes", [])
                          if lexeme["lemma"] == lemma and lexeme["pos"] == relation["pos"] and lexeme["id"] != source["id"]]
            target = choose(entry["language"], source, relation, candidates)
            if target:
                relation["target"] = {"id": target["id"], "homograph": target["homograph"]}
    return marks
