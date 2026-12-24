"""What the German Wiktionary says of every German spelling: wiktionary/de.native.tsv.

lemma_index.py reads the English Wiktionary, which leaves out many ordinary German words (Gutmütigkeit, Streitigkeit,
sooft) and the forms of many it has (funkelnden, hinunterging). The Wiktionary written in German has a page for nearly
every one of them. One line a spelling: the spelling, its flags, the words it is a form of.

  L  a word of its own        F  a form of the words named        N  a name of a person, a place or a firm

It is read by book_list.py alone, to tell a word worth an entry from a form and from a compound nobody lists. Like the
other index it only decides what is worth a call (CC BY-SA); nothing of it is published, and it is not committed.

Usage: native_index.py [--from FILE.jsonl.gz] [--jobs N]   (run from the studio repository root)
       Without --from the extract (some 320 MB) is streamed from kaikki.org.
"""
import argparse, gzip, json, sys, urllib.request
from collections import defaultdict
from itertools import islice
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lemma_index import INDEX, table_forms  # noqa: E402

URL = "https://kaikki.org/dewiktionary/Deutsch/kaikki.org-dictionary-Deutsch.jsonl.gz"
OUT = INDEX / "de.native.tsv"
# pieces of words, signs, sayings and shortenings are no headwords of a book list
NOT_WORDS = {"prefix", "suffix", "infix", "interfix", "affix", "character", "symbol", "phrase", "proverb", "abbrev", "unknown"}
FEWEST = 500_000  # spellings; an extract that gives fewer was cut off or changed its shape


def read(lines):
    """[(spelling, flag, base or None)] of some lines of the extract."""
    found = []
    for line in lines:
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        word, pos = record.get("word") or "", record.get("pos")
        if not word or " " in word or pos in NOT_WORDS:
            continue
        own = False
        for sense in record.get("senses") or []:
            bases = [t["word"] for t in sense.get("form_of") or [] if t.get("word")]
            if bases or "form-of" in (sense.get("tags") or []):
                found += [(word, "F", base) for base in bases]
            elif sense.get("glosses") and not sense.get("alt_of"):
                own = True
        if own:
            found.append((word, "N" if pos == "name" else "L", None))
            if pos != "name":
                found += [(form, "F", word) for form in table_forms(record)]
    return found


def batches(lines, size=4000):
    lines = iter(lines)
    while batch := list(islice(lines, size)):
        yield batch


def build(stream, jobs=1):
    flags, bases = defaultdict(set), defaultdict(dict)
    with gzip.open(stream, "rt", encoding="utf-8") as lines, Pool(jobs) as pool:
        for found in pool.imap(read, batches(lines)):
            for word, flag, base in found:
                flags[word].add(flag)
                if base:
                    bases[word][base] = None
    return {word: ("".join(sorted(kinds)), list(bases.get(word, ()))) for word, kinds in flags.items()}


def write(verdicts, out=OUT):
    out.parent.mkdir(parents=True, exist_ok=True)
    part = out.with_suffix(".tsv.part")
    with part.open("w", encoding="utf-8") as f:
        for word in sorted(verdicts):
            kinds, bases = verdicts[word]
            f.write(f"{word}\t{kinds}\t{'|'.join(b for b in bases[:8] if '|' not in b and chr(9) not in b)}\n")
    part.replace(out)  # a run cut off halfway leaves the old index
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="file", default="")
    ap.add_argument("--jobs", type=int, default=1)
    a = ap.parse_args()
    if a.file:
        with open(a.file, "rb") as stream:
            verdicts = build(stream, a.jobs)
    else:
        request = urllib.request.Request(URL, headers={"User-Agent": "almonium-lexicon-research/1.0"})
        with urllib.request.urlopen(request, timeout=120) as stream:
            verdicts = build(stream, a.jobs)
    if len(verdicts) < FEWEST:
        sys.exit(f"only {len(verdicts)} spellings read: the extract was cut off or changed; the index is left as it was")
    print(f"{len(verdicts)} spellings, {sum('L' in k for k, _ in verdicts.values())} words of their own -> {write(verdicts)}")


if __name__ == "__main__":
    main()
