"""Resolve requested lemmas and guide patterns against the frozen dictionary inputs."""

import json
import re
import unicodedata
from collections import defaultdict
from copy import deepcopy
from urllib.parse import unquote


def normalize(word):
    return unicodedata.normalize("NFC", word).casefold().replace("’", "'")


def published(sitemaps):
    index = defaultdict(set)
    for path in sitemaps.glob("sitemap-dictionary-*.xml"):
        for lang, slug in re.findall(
            r"<loc>https://almonium.com/dictionary/([a-z-]+)/([^<]+)</loc>", path.read_text()
        ):
            word = unquote(slug)
            index[lang, normalize(word)].add(word)
    if not index:
        raise ValueError("No published dictionary spellings")
    return index


def requested_bases(index, dictionary, lang, word, pos):
    if not re.fullmatch("[a-z-]+", lang):
        raise ValueError("Invalid language")
    for spelling in sorted(index.get((lang, normalize(word)), ())):
        if "/" in spelling or "\x00" in spelling or len(spelling.encode()) > 250:
            continue
        path = dictionary / lang / (spelling + ".json")
        if not path.is_file():
            continue
        for x in json.loads(path.read_text())["lexemes"]:
            if x["lemma"] == spelling and x["kind"] == "word" and x["senses"] and x["pos"] == pos:
                yield dict(lemma=spelling, pos=pos, defs=[s["definition"] for s in x["senses"]])


def guide_patterns(guide):
    return [[p["baseClass"], p["resultClass"], p["meaning"]] for p in guide["patterns"]]


def expand(payload, answers, catalogue, index, dictionary):
    """Union both requests. The new input contains dictionary data only."""
    result = deepcopy(payload)
    lang = result["language"]
    entry = result["entries"][0]
    events = []
    requests = set()
    for answer in answers:
        for q in answer["links"]:
            if q["real"] == "no":
                continue
            if not q["baseIndex"]:
                requests.add(("base", q["base"], q["pos"]))
            if not q["pattern"]:
                requests.add(("guide", q["form"], ""))
    for kind, name, pos in sorted(requests):
        added = []
        if kind == "base":
            if normalize(name) != normalize(entry["word"]):
                for base in requested_bases(index, dictionary, lang, name, pos):
                    if base not in entry["bases"]:
                        entry["bases"].append(base)
                        added.append(base["lemma"])
        else:
            for form, guide in catalogue[lang].items():
                spellings = [form] + [v["form"] for v in guide["variants"]]
                if name in spellings and form not in result["patterns"]:
                    result["patterns"][form] = guide_patterns(guide)
                    added.append(form)
        events.append(dict(kind=kind, name=name, pos=pos, added=added))
    return result, events
