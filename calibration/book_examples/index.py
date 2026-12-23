"""Throwaway: score every sentence of the downloaded editions as a dictionary example.

Usage: python -I index.py <data dir> <out sqlite>
Keeps the best KEEP sentences per (edition, headword, part of speech). No model call.
"""

import html
import json
import re
import sqlite3
import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

KEEP = 5
CONTENT = {"NOUN", "VERB", "ADJ", "ADV"}
JOINERS = {"and", "but", "so", "then", "or", "for", "yet", "nor"}
POINTERS = {"he", "she", "it", "they", "this", "that", "these", "those", "him", "her", "them"}
SECTION = re.compile(r'<section class="chapter"[^>]*>(.*?)</section>', re.S)
PARA = re.compile(r"<p[^>]*>(.*?)</p>", re.S)
TAG = re.compile(r"<[^>]+>")
END = re.compile(r"[.!?][\"”’')]*$")
START = re.compile(r"^[\"“‘'(]*[A-Z]")
# Speech written as it sounds: goin', 'em, a-spinning, tha', 'tis, warn't.
DIALECT = re.compile(
    r"\b\w+in[’'](?!\w)|(?<!\w)[’']em\b|\ba-\w+ing\b|\b(?:tha|wi|o|th)[’'](?!\w)|"
    r"(?<!\w)[’']t(?:is|was)\b|\b(?:ain|warn|hain)[’']t\b|\b(?:yer|ye|thee|thou|thy|hath|doth)\b",
    re.I,
)

_nlp = None
_zipf = {}


def nlp():
    global _nlp
    if _nlp is None:
        import spacy

        _nlp = spacy.load("en_core_web_sm", exclude=["ner", "parser"])
        _nlp.enable_pipe("senter")
        _nlp.max_length = 5_000_000
    return _nlp


def zipf(word):
    value = _zipf.get(word)
    if value is None:
        from wordfreq import zipf_frequency

        value = _zipf[word] = zipf_frequency(word, "en")
    return value


def chapters(path):
    raw = path.read_text(encoding="utf-8")
    for body in SECTION.findall(raw):
        yield [
            " ".join(html.unescape(TAG.sub("", p)).split())
            for p in PARA.findall(body)
        ]


def length_score(n):
    if n < 5 or n > 30:
        return 0.0
    if 8 <= n <= 18:
        return 1.0
    if n < 8:
        return 0.55 + 0.15 * (n - 5)
    return max(0.4, 1.0 - 0.05 * (n - 18))


def sentence_score(sent, text, position):
    """Everything about the sentence that does not depend on which word is looked up."""
    words = [t for t in sent if t.is_alpha]
    n = len(words)
    score = length_score(n)
    if not score:
        return 0.0, n
    if not START.match(text) or not END.search(text):
        score *= 0.3
    if text.count("“") != text.count("”") or text.count('"') % 2:
        score *= 0.5
    if text[0] == "‘" and not text.rstrip(".!?,").endswith("’"):
        score *= 0.5
    if DIALECT.search(text):
        score *= 0.2
    names = sum(t.pos_ == "PROPN" for t in words)
    score *= (1.0, 0.92, 0.7)[names] if names < 3 else 0.4
    first = words[0].lower_
    if first in JOINERS:
        score *= 0.8
    elif first in POINTERS:
        score *= 0.92
    score *= 0.9 ** sum(text.count(mark) for mark in (";", ":", "—", "--", "("))
    score *= 1.0 - 0.15 * position
    return score, n


def _near(sent, token, step):
    """The nearest word beside the looked-up one, for telling one pattern of use from another."""
    i = token.i + step
    while sent.start <= i < sent.end:
        if sent.doc[i].is_alpha:
            return sent.doc[i].lower_
        i += step
    return ""


def index_edition(args):
    path, slug = args
    best = defaultdict(list)  # (lemma, pos) -> [(score, chapter, paragraph, text, surface)]
    counts = defaultdict(int)
    sentences = 0
    book = list(chapters(path))
    total = max(1, len(book))
    for c, paragraphs in enumerate(book):
        for p, doc in enumerate(nlp().pipe(paragraphs, batch_size=64)):
            for sent in doc.sents:
                text = sent.text.strip()
                base, n = sentence_score(sent, text, c / total)
                sentences += 1
                words = [t for t in sent if t.is_alpha]
                rare = [t for t in words if t.pos_ != "PROPN" and zipf(t.lower_) < 3.5]
                unknown = sum(1 for t in rare if zipf(t.lower_) == 0)
                base *= 0.5**unknown
                lemmas = [t.lemma_.lower() for t in words]
                seen = set()
                for t in words:
                    if t.pos_ not in CONTENT:
                        continue
                    lemma = t.lemma_.lower()
                    key = (lemma, t.pos_)
                    counts[key] += 1
                    if not base or key in seen:
                        continue
                    seen.add(key)
                    # horse-drawn, fine-looking: the word is a part of another word here
                    before = doc[t.i - 1].text if t.i > sent.start else ""
                    after = doc[t.i + 1].text if t.i + 1 < sent.end else ""
                    if before == "-" or after == "-" or lemmas.count(lemma) > 1:
                        continue
                    others = sum(1 for r in rare if r.i != t.i)
                    very = sum(1 for r in rare if r.i != t.i and zipf(r.lower_) < 2.5)
                    score = base * max(0.1, 1.0 - 3.0 * others / n) * 0.8**very
                    rows = best[key]
                    if any(row[3] == text for row in rows):
                        continue
                    near = (_near(sent, t, -1), _near(sent, t, 1))
                    if len(rows) < KEEP:
                        rows.append((score, c, p, text, t.text, near))
                        rows.sort(reverse=True)
                    elif score > rows[-1][0]:
                        rows[-1] = (score, c, p, text, t.text, near)
                        rows.sort(reverse=True)
    out = [
        (slug, lemma, pos, counts[(lemma, pos)], rank, round(score, 4), c, p, text, surface,
         near[0], near[1])
        for (lemma, pos), rows in best.items()
        for rank, (score, c, p, text, surface, near) in enumerate(rows)
    ]
    return slug, sentences, out


def main():
    data, target = Path(sys.argv[1]), sys.argv[2]
    listing = {x["editionSlug"]: x for x in json.loads((data / "list.json").read_text())}
    jobs = sorted(
        ((p, p.stem) for p in (data / "text").glob("*.html")),
        key=lambda job: -job[0].stat().st_size,
    )
    db = sqlite3.connect(target)
    db.executescript(
        """
        drop table if exists example; drop table if exists edition;
        create table edition(slug primary key, work, title, author, level, kind, sentences);
        create table example(slug, lemma, pos, count, rank, score, chapter, paragraph, text, surface, prev, next);
        """
    )
    with ProcessPoolExecutor(max_workers=6) as pool:
        for slug, sentences, rows in pool.map(index_edition, jobs):
            meta = listing[slug]
            db.execute(
                "insert into edition values (?,?,?,?,?,?,?)",
                (slug, meta["workSlug"], meta["title"], meta["author"], meta["cefrLevel"],
                 meta["editionType"], sentences),
            )
            db.executemany("insert into example values (?,?,?,?,?,?,?,?,?,?,?,?)", rows)
            db.commit()
            print(slug, sentences, len(rows), flush=True)
    db.execute("create index example_lemma on example(lemma)")
    db.commit()


if __name__ == "__main__":
    main()
