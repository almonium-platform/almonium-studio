"""Load the index of spellings into a backend's lexicon, so that a word with no entry can be told from a form, a name
and a misspelling.

The gate's index (wiktionary/<lang>.tsv, built by lemma_index.py) knows the spellings of the dictionary languages:
which are words, which are only forms of another word, which are names, abbreviations or misspellings. The backend
asks it after the entries have had nothing to say: "walked" is shown as "walk", "paris" is called a name, "recieve" is
offered "receive". Nothing of it is displayed; it only decides where a reader's word leads.

One row per spelling as a reader types it, lowercased:
  spelling  the key
  word      how it is written as a word of its own ("Haus" for "haus"), absent when it is none
  flags     lemma_index's flags, over the casings the gate reads for a lowercase word; a small "n" is added when the
            same letters with a capital are a name and the gate did not read that casing ("paris" beside "Paris")
  lemmas    the words it is a form of
  unfit     why a headword list would leave it out (lemma_gate.unfit): name, form, alternative, shortened, fragment,
            marginal; absent for a word worth an entry. A word whose every sense of its own is a name (French
            "David") counts as a name here too.

Rows are PUT in signed batches to /internal/lexicon/spellings (the entries' signature, see publish_entries.py). The
last batch of a language closes the build: what an older build held and this one does not is removed.

Usage: publish_spellings.py [--langs en,de] --backend URL [--batch 5000] [--dry-run]
(run from the studio repository root; needs the index: lemma_index.py --langs ...)
"""
import argparse, hashlib, hmac, json, sys, time, unicodedata
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lemma_gate  # noqa: E402
from prompting import TARGET_LANGUAGES

PATH = "/internal/lexicon/spellings"
TIMEOUT = 300
LONGEST = 200
WORD_FLAGS = set("LCA")
UNFIT = {
    None: None,
    "proper name": "name",
    "inflected form": "form",
    "alternative spelling": "alternative",
    "abbreviation or misspelling": "shortened",
    "piece of a word or sign": "fragment",
    "only old, rare or slang senses": "marginal",
}


def key(spelling):
    """A spelling as the backend normalises a reader's word (WordNormalizer): NFC, trimmed, lowercase."""
    return unicodedata.normalize("NFC", spelling.strip()).lower()


def rows(lang):
    """Yield the row of every spelling of the language's index."""
    table = lemma_gate.load(lang)
    kinds = lemma_gate.kinds(lang)
    casings = {}
    for spelling in table:
        casings.setdefault(key(spelling), []).append(spelling)
    for lowered, cased in casings.items():
        if not lowered or len(lowered) > LONGEST:
            continue
        # what the gate reads for a word typed in lower case; a spelling it cannot reach that way ("McDonald") is read as written
        found = lemma_gate.known(lang, lowered) or [(s, table[s]) for s in cased]
        asked = lowered if lemma_gate.known(lang, lowered) else cased[0]
        read = {s for s, _ in found}
        flags = set("".join(fl for _, (fl, _) in found))
        lemmas = []
        for _, (_, aims) in found:
            lemmas += [a for a in aims if a not in lemmas]
        words = [s for s, (fl, _) in found if set(fl) & WORD_FLAGS]
        unfit = UNFIT[lemma_gate.unfit(lang, asked)]
        if unfit is None and words and all(kinds.get(s) == frozenset({"name"}) for s in words):
            unfit = "name"
        if any("N" in table[s][0] for s in cased if s not in read):
            flags.add("n")
        yield {
            "spelling": lowered,
            "word": words[0] if words and len(words[0]) <= LONGEST else None,
            "flags": "".join(sorted(flags)),
            "lemmas": [lemma for lemma in lemmas if len(lemma) <= LONGEST],
            "unfit": unfit,
        }


def send(backend, token, language, build, batch, last):
    import requests

    body = json.dumps({"language": language, "build": build, "spellings": batch, "last": last},
                      ensure_ascii=False, separators=(",", ":")).encode()
    timestamp = str(int(time.time()))
    signature = hmac.new(token.encode(), f"{timestamp}.".encode() + body, hashlib.sha256).hexdigest()
    response = requests.put(
        backend.rstrip("/") + PATH,
        data=body,
        headers={
            "Content-Type": "application/json",
            "X-Almonium-Studio-Timestamp": timestamp,
            "X-Almonium-Studio-Signature": signature,
        },
        timeout=TIMEOUT,
    )
    if response.status_code != 200:
        raise RuntimeError(f"HTTP {response.status_code}: {response.text[:300]}")
    return response.json()


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--langs", default=",".join(TARGET_LANGUAGES))
    parser.add_argument("--backend", required=True)
    parser.add_argument("--batch", type=int, default=5000)
    parser.add_argument("--dry-run", action="store_true", help="count the rows by kind and send nothing")
    args = parser.parse_args()
    langs = [lang for lang in args.langs.split(",") if lang]
    lemma_gate.require(langs)
    token = None
    if not args.dry_run:
        from studio_env import publisher_secret

        token = publisher_secret()
    build = time.strftime("%Y%m%dT%H%M%S", time.gmtime())
    for lang in langs:
        started = time.time()
        counts, batch, stored, retired = Counter(), [], 0, 0
        for row in rows(lang):
            counts[row["unfit"] or "word"] += 1
            if args.dry_run:
                continue
            batch.append(row)
            if len(batch) >= args.batch:
                stored += send(args.backend, token, lang, build, batch, False)["stored"]
                batch = []
        if not args.dry_run:
            result = send(args.backend, token, lang, build, batch, True)
            stored, retired = stored + result["stored"], result["retired"]
        # The timer has room for one large spelling index at a time.
        lemma_gate.load.cache_clear()
        lemma_gate.kinds.cache_clear()
        total = sum(counts.values())
        kinds = ", ".join(f"{name} {count}" for name, count in counts.most_common())
        print(f"{lang}: {total} spellings ({kinds})"
              + ("" if args.dry_run else f"; {stored} stored, {retired} of an older build removed")
              + f" in {time.time() - started:.0f} s", flush=True)


if __name__ == "__main__":
    sys.exit(main())
