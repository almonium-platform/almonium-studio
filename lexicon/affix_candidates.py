"""Build word-level proposals from snapshot entries. A spelling match is never an approval."""

import argparse
import csv
import json
from collections import defaultdict
from functools import cache
from pathlib import Path

import affixes

DERIVATIONS = frozenset(
    [
        "diminutive_of",
        "augmentative_of",
        "endearing_of",
        "feminine_of",
        "agent_noun_of",
        "verbal_noun_of",
        "abstract_noun_of",
        "adjective_of",
        "adverb_of",
        "derived_from",
        "causative_of",
        "passive_of",
        "reciprocal_of",
        "reflexive_of",
        "aspect_partner",
    ]
)
FIELDS = ("language", "word", "base", "affix", "evidence")


def fold(lang, word):
    if lang == "tr":
        word = word.translate(str.maketrans("Iİ", "ıi"))
    return word.lower().replace("’", "'")


def index(lang, guides):
    shapes = defaultdict(list)
    known = set()
    for g in guides:
        for p in g["patterns"]:
            known.update((x["word"], x["base"], g["form"]) for x in p["examples"])
        for variant in [g, *g["variants"]]:
            form = fold(lang, variant["form"])
            if "-...-" in form:
                left, right = form.split("-...-")
            elif form.startswith("-"):
                left, right = "", form[1:]
            else:
                left, right = form[:-1], ""
            shapes[left[:1], right[-1:]].append((left, right, g["form"]))
    return shapes, known


def candidates(lang, word, relations, vocab, shapes):
    """Prefer explicit bases. Only pair a changed suffix stem with a related lemma."""
    w = fold(lang, word)
    hits = {}
    bases = {r["lemma"] for r in relations if r.get("type") in DERIVATIONS}
    for key in [(w[:1], ""), ("", w[-1:]), (w[:1], w[-1:])]:
        for left, right, form in shapes.get(key, ()):
            if not w.startswith(left) or not w.endswith(right):
                continue
            stem = w[len(left) : len(w) - len(right)]
            if not stem:
                continue
            for base in vocab.get(stem, ()):
                hits.setdefault((base, form), "spelling")
            for base in bases:
                b = fold(lang, base)
                if b == w or base not in vocab.get(b, ()):
                    continue
                if stem == b or (right and len(stem) >= 3 and b.startswith(stem[:-1])):
                    hits[base, form] = "relation"
    for r in relations:
        if r.get("type") in DERIVATIONS and r.get("affix"):
            base = r["lemma"]
            b = fold(lang, base)
            if b != w and base in vocab.get(b, ()):
                for variants in shapes.values():
                    for left, right, form in variants:
                        marked = left + ("-...-" if left and right else "-") + right
                        if r["affix"] in (marked, form):
                            hits[base, form] = "writer"
    return hits


def writer_hints(folder, path, entry, lexemes):
    """Only reuse hints from a matching written lexeme and an extant clean relation."""
    writer = (entry.get("source") or {}).get("writer")
    version = (entry.get("source") or {}).get("prompt_version")
    if not writer or Path(writer).name != writer or writer in (".", "..") or not version:
        return
    from prompting import SCHEMA_OF, since_v4

    if SCHEMA_OF.get(version) != "4" or not since_v4(version, "v4.36"):
        return
    raw = folder.parent.parent / writer / folder.name / path.name
    if not raw.is_file():
        return
    target = json.loads(raw.read_text())
    if (target.get("language"), target.get("headword")) != (entry["language"], entry["headword"]):
        return
    current = {x["id"]: x for x in lexemes if x.get("id")}
    for x in target.get("lexemes", []):
        clean = current.get(x.get("id"))
        if not clean or x.get("lemma") != clean["lemma"] or x.get("pos") != clean["pos"]:
            continue
        for r in x.get("relations", []):
            if r.get("affix") and any(
                {k: v for k, v in r.items() if k not in ("affix", "target")}
                == {k: v for k, v in link.items() if k != "target"}
                for link in clean.get("relations", [])
            ):
                yield r


@cache
def catalogue():
    grouped = defaultdict(list)
    for guide in affixes.read("affixes.json"):
        grouped[guide["language"]].append(guide)
    return {lang: index(lang, guides) for lang, guides in grouped.items()}


def proposals(folder, entry):
    """Explicit derivations only. A base may itself still be waiting to be published."""
    lang, word = entry["language"], entry["headword"]
    if lang not in catalogue() or len(word.split()) != 1 or Path(word).name != word:
        return []
    shapes, known = catalogue()[lang]
    lexemes = [
        x
        for x in entry["lexemes"]
        if x.get("kind") == "word"
        and x.get("lemma") == word
        and x.get("pos") != "PROPN"
        and x.get("senses")
    ]
    relations = [r for x in lexemes for r in x.get("relations", []) if r["type"] in DERIVATIONS]
    if not relations:
        return []
    vocab = defaultdict(set)
    for rel in relations:
        base = rel["lemma"]
        if len(base.split()) == 1:
            vocab[fold(lang, base)].add(base)
    relations.extend(writer_hints(folder, folder / (word + ".json"), entry, lexemes))
    hits = candidates(lang, word, relations, vocab, shapes)
    return [
        {"base": base, "form": form}
        for (base, form), evidence in sorted(hits.items())
        if evidence in {"writer", "relation"} and (word, base, form) not in known
    ]


def scan(folder, guides, lang):
    shapes, known = index(lang, guides)
    vocab = defaultdict(set)
    entries = {}
    for path in sorted(folder.glob("*.json")):
        if path.name.startswith("_") or len(path.stem.split()) != 1:
            continue
        entry = json.loads(path.read_text())
        word = entry["headword"]
        if word != path.stem:
            continue
        lexemes = [
            x
            for x in entry["lexemes"]
            if x["kind"] == "word" and x["lemma"] == word and x["pos"] != "PROPN" and x["senses"]
        ]
        if not lexemes:
            continue
        vocab[fold(lang, word)].add(word)
        entries[word] = [
            r for x in lexemes for r in x.get("relations", []) if r["type"] in DERIVATIONS
        ]
        entries[word].extend(writer_hints(folder, path, entry, lexemes))
    print(
        lang, len(entries), "words", sum(map(bool, entries.values())), "with relations", flush=True
    )
    for word, relations in entries.items():
        for (base, form), source in sorted(
            candidates(lang, word, relations, vocab, shapes).items()
        ):
            if (word, base, form) not in known:
                yield lang, word, base, form, source


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--dictionary", type=Path, default=affixes.HERE / "out/lexicon-s4")
    args = parser.parse_args()
    grouped = defaultdict(list)
    for g in affixes.read("affixes.json"):
        grouped[g["language"]].append(g)
    with args.output.open("x", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(FIELDS)
        for lang, guides in sorted(grouped.items()):
            folder = args.dictionary / lang
            if folder.is_dir():
                writer.writerows(scan(folder, guides, lang))


if __name__ == "__main__":
    main()
