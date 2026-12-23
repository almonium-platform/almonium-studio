"""Throwaway: what Discover would show for a word. Usage: python -I pick.py <sqlite> <out json> word..."""

import json
import sqlite3
import sys

LEVELS = ["A2", "B1", "B2", "C1", "C2"]


def fit(edition_level, learner_level):
    gap = LEVELS.index(edition_level) - LEVELS.index(learner_level)
    return {0: 1.0, 1: 0.8, 2: 0.55, 3: 0.4}.get(gap, 0.9 if gap < 0 else 0.4)


def pick(db, word, learner, kinds, limit=5):
    rows = db.execute(
        """select e.work, e.title, e.level, e.kind, x.pos, x.score, x.chapter, x.text, x.surface
           from example x join edition e using (slug) where x.lemma = ?""",
        (word,),
    ).fetchall()
    ranked = sorted(
        (
            (score * fit(level, learner), work, title, level, kind, pos, chapter, text, surface)
            for work, title, level, kind, pos, score, chapter, text, surface in rows
            if kind in kinds
        ),
        reverse=True,
    )
    shown, works, texts = [], set(), set()
    for score, work, title, level, kind, pos, chapter, text, surface in ranked:
        if work in works or text in texts:
            continue
        works.add(work)
        texts.add(text)
        shown.append(
            dict(score=round(score, 2), title=title, level=level, kind=kind, pos=pos,
                 chapter=chapter, text=text, surface=surface)
        )
        if len(shown) == limit:
            break
    return shown, len(rows), len({r[0] for r in rows})


def main():
    db = sqlite3.connect(sys.argv[1])
    out = []
    for word in sys.argv[3:]:
        learner, rows, works = pick(db, word, "B1", {"original", "adaptation"})
        authors, _, _ = pick(db, word, "C1", {"original"})
        out.append(dict(word=word, stored=rows, works=works, learner=learner, authors=authors))
    json.dump(out, open(sys.argv[2], "w"), ensure_ascii=False, indent=1)
    for item in out:
        print(f"\n== {item['word']}  ({item['stored']} stored, {item['works']} books)")
        for label in ("learner", "authors"):
            print(f"  -- {'for a B1 learner' if label == 'learner' else 'from originals only'}")
            for x in item[label]:
                print(f"   {x['score']:.2f} [{x['level']} {x['pos']}] {x['text']}  — {x['title']}")


if __name__ == "__main__":
    main()
