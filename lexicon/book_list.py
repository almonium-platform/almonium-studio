"""The words and proper names missing from our books' dictionary coverage. No model is asked.

The names list uses exact spellings before the ordinary list folds case and resolves forms.
It needs a Wiktionary name flag and evidence away from sentence openings, with no frequency floor.
The main names list takes priority. A form of a different word does not count as coverage.

The studio's `manage.py book_spellings` counts every spelling of the story chapters of the public books, as printed.
Each is looked up in the Wiktionary tables, which know the word a form belongs to; a lemmatizer is not asked, because
outside English it makes words up ("mussn", "autrefoi", "personn"). A spelling is left out when

  have      an entry or a writer's refusal of it is on disk, or an entry lists it as a spelling
  form      it is a form of a word that has one
  name      it is written with a capital inside sentences (not German), or is only a name
  number    twenty-four, vierhundert: the numbers a learner needs have entries
  joined    French a-t-il, Italian salutandolo: a verb and its pronoun
  parts     a compound that reads as its parts (German Schultertuch, a hyphenated word no dictionary lists)
  unfit     what the gate finds unfit for a list of words to write (lemma_gate.UNFIT)
  unknown   no table has it

What is left is queued under its base word, the words met in the most books first.

German builds a compound wherever it wants one, so a list of "missing" compounds never ends. One is queued when the
English Wiktionary has it, or when the German one has it (native_index.py) and it cannot be read as two words we have,
or stands in COMPOUND_BOOKS books or more. The rest are not missing words: the reader needs their parts.

The list is made whole each time and holds only what is unwritten. It is not committed: the server makes its own every
night (lexicon/host/list-book-words). The report beside it, out/book-words/<lang>.json, keeps the commonest spellings
of each kind that was left out.

Usage: book_list.py --lang de --spellings FILE.json [--names-only] [--dry]   (run from the studio repository root)
       prints one line of JSON: how many words the list holds and how many of them the last one did not
"""
import argparse, json, re, sys
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core_list  # noqa: E402
import lemma_gate  # noqa: E402
from native_index import OUT as NATIVE  # noqa: E402
from prompting import HERE, TARGET_LANGUAGES, dictionary_folders, list_path  # noqa: E402

LIST = "books"
LANGUAGES = ("en", "de", "fr", "es", "it", "pt")
# Half of what the Portuguese books lack is a spelling of before the reforms (somno, hombro, francez), which Wiktionary
# lists as words and no frequency tells from a rare modern one. Its list is only counted (--dry) until those texts are
# in today's spelling.
HELD = ("pt",)
COMPOUND_BOOKS = 3
SHORTEST_PART = 3
JOINTS = ("", "s", "es", "n", "en", "er", "e")
SAMPLES = 200
WORD = re.compile(r"[^\W\d_]+(?:-[^\W\d_]+)*")
INVERSION = re.compile(r"-(?:t-)?(?:je|tu|ils?|elles?|on|nous|vous|ce|moi|toi|lui|leur|les?|la|y|en)$")
# how a verb's own headword ends; a "verb" of any other shape is a form with a pronoun on it, or an imperative
INFINITIVE = {"fr": ("er", "ir", "ïr", "re"), "es": ("ar", "er", "ir", "ír", "arse", "erse", "irse", "írse"),
              "it": ("are", "ere", "ire", "rre", "arsi", "ersi", "irsi", "rsi"), "pt": ("ar", "er", "ir", "or", "ôr", "ir-se", "ar-se", "er-se")}


def together(spellings):
    """{lower case: [uses, books, capitals inside a sentence, uses in lower case]} of {spelling: [uses, openings, books]}."""
    words = {}
    for word, (uses, openings, books) in spellings.items():
        row = words.setdefault(word.lower(), [0, 0, 0, 0])
        row[0] += uses
        row[1] = max(row[1], books)
        if word[:1].isupper():
            row[2] += uses - openings
        else:
            row[3] += uses
    return words


@lru_cache(maxsize=1)
def native():
    """The German Wiktionary's table by lower-case spelling: (flags, base words, the spelling it lists)."""
    if not NATIVE.is_file():
        raise SystemExit(f"no {NATIVE}: run lexicon/native_index.py once")
    table = {}
    with NATIVE.open(encoding="utf-8") as f:
        for line in f:
            word, flags, bases = line.rstrip("\n").split("\t")
            old = table.get(word.lower())
            bases = tuple(b for b in bases.split("|") if b)
            if old:
                listed = old[2] if "L" in old[0] else word
                table[word.lower()] = (old[0] + flags, old[1] + bases, listed)
            else:
                table[word.lower()] = (flags, bases, word)
    return table


class Shelf:
    """What the dictionary has in one language, and what the tables say of a spelling."""

    def __init__(self, lang, taken=None):
        self.lang = lang
        self.taken = taken if taken is not None else {
            f.stem.lower() for d in dictionary_folders(lang, lemma_gate.OUT) for f in d.glob("*.json")
            if not f.name.endswith(".meta.json")}
        self._splits = {}

    def has(self, word):
        return word.lower() in self.taken or bool(lemma_gate.covered(self.lang, word))

    def look(self, word):
        found = lemma_gate.known(self.lang, word)
        flags, bases = "".join(f for _, (f, _) in found), [b for _, (_, aims) in found for b in aims]
        if self.lang == "de" and (more := native().get(word.lower())):
            flags, bases = flags + more[0], bases + [b for b in more[1] if b not in bases]
        return set(flags), bases

    def bases(self, word):
        """The words a form leads to, nearest first: funkelnden, funkelnd, funkeln."""
        seen, queue = [], [word]
        for step in range(3):
            queue = [b for w in queue for b in self.look(w)[1] if b.lower() != word.lower() and b not in seen]
            queue = list(dict.fromkeys(queue))
            seen += queue
        return seen

    def part(self, word):
        """Whether a piece of a compound is a word a reader finds: it or its base word has an entry."""
        return len(word) >= SHORTEST_PART and bool(self.look(word)[0] & set("LF")) and (
            self.has(word) or any(self.has(b) for b in self.bases(word)))

    def split(self, word):
        """(first, last) when a German compound reads as two words we have, the longest last word first."""
        if word not in self._splits:
            self._splits[word] = next(
                ((word[:end], word[at:]) for at in range(SHORTEST_PART, len(word) - SHORTEST_PART + 1) if self.part(word[at:])
                 for joint in JOINTS if word[:at].endswith(joint) for end in [at - len(joint)] if self.part(word[:end])), None)
        return self._splits[word]


def fate(shelf, word, books, capitals=0, lower=1):
    """(why a spelling is left out, None) or (None, the headword to queue)."""
    lang = shelf.lang
    if len(word) < 2 or not WORD.fullmatch(word):
        return "unfit", None
    if shelf.has(word):
        return "have", None
    if lang != "de" and capitals and capitals >= lower:
        return "name", None
    flags, _ = shelf.look(word)
    bases = shelf.bases(word) if "F" in flags else []
    if any(shelf.has(b) for b in bases):
        return "form", None
    if lang == "fr" and INVERSION.search(word):
        return "joined", None
    if "-" in word:
        if shelf.has(word.replace("-", "")) or shelf.has(word.replace("-", " ")):
            return "have", None
        if "L" not in flags:
            return "parts", None
    table = lemma_gate.load(lang)
    target = core_list.as_written(lang, word, table)
    if "L" not in flags:
        own = [b for b in bases if "L" in shelf.look(b)[0]]
        if not own:
            return ("name" if "N" in flags else "unfit" if flags else "parts" if lang == "de" and shelf.split(word) else "unknown"), None
        target = own[0]
    kinds = set().union(*(lemma_gate.kinds(lang).get(s, frozenset()) for s, _ in lemma_gate.known(lang, target)))
    if "num" in kinds:
        return "number", None
    if lang in INFINITIVE and kinds == {"verb"} and not target.lower().endswith(INFINITIVE[lang]):
        return "joined", None
    why = lemma_gate.unfit(lang, target)
    if why and lang == "de" and why != "proper name" and "L" in native().get(target.lower(), ("",))[0]:
        if books < COMPOUND_BOOKS and shelf.split(target.lower()):
            return "parts", None
        return None, native()[target.lower()][2]
    if why:
        return "name" if why == "proper name" else "unfit" if shelf.look(target)[0] else "unknown", None
    return None, target


def make(shelf, spellings):
    """The rows of the list, and the report of what was left out."""
    from wordfreq import zipf_frequency

    words, wanted = together(spellings), {}
    counts, uses_of, left = Counter(), Counter(), defaultdict(list)
    for word, (uses, books, capitals, lower) in words.items():
        why, target = fate(shelf, word, books, capitals, lower)
        counts[why or "queued"] += 1
        uses_of[why or "queued"] += uses
        if why:
            left[why].append((books, uses, word))
            continue
        row = wanted.setdefault(target, [0, 0])
        row[0] += uses
        row[1] = max(row[1], books)
    rows = [{"headword": w, "zipf": round(zipf_frequency(w, shelf.lang), 2), "set": f"{LIST}-{shelf.lang}", "books": b, "uses": u}
            for w, (u, b) in sorted(wanted.items(), key=lambda kv: (-kv[1][1], -kv[1][0], kv[0]))]
    total = sum(uses_of.values()) or 1
    report = {"spellings": len(words), "running_words": total,
              "kinds": {k: {"spellings": n, "share": round(uses_of[k] / total, 5)} for k, n in counts.most_common()},
              "left_out": {k: [{"word": w, "books": b, "uses": u} for b, u, w in sorted(found, reverse=True)[:SAMPLES]]
                           for k, found in left.items() if k not in ("have", "form")}}
    return rows, report


def book_names(shelf, spellings, *, include_main=False):
    """One indexed spelling per name, most books first. An ordinary form like Kansas can still be a name."""
    from wordfreq import zipf_frequency

    lang = shelf.lang
    main = list_path(HERE, "names", lang)
    reserved = set() if include_main else {row["headword"].lower() for row in json.loads(main.read_text(encoding="utf-8"))}
    table = lemma_gate.load(lang)
    candidates = []
    for word, (uses, openings, books) in spellings.items():
        if not word[:1].isupper() or uses <= openings or "N" not in table.get(word, ("",))[0]:
            continue
        if word.lower() in reserved or not core_list.WORD.fullmatch(word) or not core_list.a_word(lang, word):
            continue
        if not shelf.has(word):
            candidates.append((word, books, uses - openings, uses))
    candidates.sort(key=lambda row: (-row[1], -row[2], -row[3], row[0]))
    rows = []
    for word, books, _, uses in candidates:
        if word.lower() in reserved:
            continue
        reserved.add(word.lower())
        rows.append({"headword": word, "zipf": round(zipf_frequency(word, lang), 2),
                     "set": f"booknames-{lang}", "books": books, "uses": uses})
    return rows


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".json.part")
    part.write_text(json.dumps(value, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    part.replace(path)


def update(lang, name, rows, dry):
    path = list_path(HERE, name, lang)
    before = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None
    old = {r["headword"] for r in before or []}
    if not dry and before != rows:
        save(path, rows)
    return sum(r["headword"] not in old for r in rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lang", required=True, choices=TARGET_LANGUAGES)
    ap.add_argument("--spellings", required=True)
    ap.add_argument("--names-only", action="store_true", help="refresh booknames without touching ordinary vocabulary")
    ap.add_argument("--dry", action="store_true", help="write nothing")
    a = ap.parse_args()
    if not a.names_only and (a.lang not in LANGUAGES or (a.lang in HELD and not a.dry)):
        sys.exit(f"the {a.lang} vocabulary list is held: use --names-only for proper names")
    asked = json.loads(Path(a.spellings).read_text(encoding="utf-8"))
    if asked["language"] == a.lang and asked["texts"] == 0 and asked["words"] == {}:
        # No list until the first book. Retire names if the last public edition went away.
        if list_path(HERE, "booknames", a.lang).is_file():
            update(a.lang, "booknames", [], a.dry)
        print(json.dumps({"language": a.lang, "texts": 0}))
        return
    if asked["language"] != a.lang or not asked["texts"] or not asked["words"]:
        sys.exit(f"{a.spellings} holds no {a.lang} spellings")
    shelf = Shelf(a.lang)
    if not shelf.taken:
        sys.exit(f"no {a.lang} entries on this machine: every word would look missing")
    names = book_names(shelf, asked["words"])
    result = {"language": a.lang, "texts": asked["texts"], "names": len(names)}
    if not a.names_only:
        rows, report = make(shelf, asked["words"])
        result.update(words=len(rows), new=update(a.lang, LIST, rows, a.dry), kinds=report["kinds"])
        if not a.dry:
            save(lemma_gate.OUT / "book-words" / f"{a.lang}.json", report)
    result["new_names"] = update(a.lang, "booknames", names, a.dry)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
