"""The diminutive of a Dutch noun, written into the entries written before a writer was asked for it.

Since prompt v4.29 a Dutch noun lists its diminutive among its forms, with Degree=Dim (huisje of huis, boompje of
boom, weggetje of weg: docs/LEXICON.md, "Prompt v4.29"). The entries written before it list the plural only. This
pass gives them the form, in their own files, from the one source that states it for every noun: Wiktionary, whose
Dutch nouns each name their diminutive (kaikki.org's extract, the one lemma_index.py reads).

  build   reads the extract and keeps, for every noun Wiktionary has an entry of its own for, the gender it gives
          (de or het), the diminutives it names and, where the noun is itself a diminutive, the noun it is made
          from: wiktionary/nl.diminutives.tsv, one line for every entry of a spelling (pad the path, pad the toad)
  apply   writes the form into every noun that has none

A noun is left as it is, and counted under the reason, when:

  - it lists a diminutive already, or lists the same spelling as another form;
  - it is a diminutive itself (meisje, koekje): it says so in a diminutive_of relation, or Wiktionary does;
  - it has no singular (number Plur), or names a substance in every sense (countability Mass): Wiktionary names a
    diminutive for some of those, and it is not the form of the word the entry describes;
  - Wiktionary has no noun of that spelling and gender, or names no diminutive for it;
  - Wiktionary has several nouns of that spelling and gender and they do not name the same diminutives (pad: paadje
    for the path, padje for the toad are told apart by het and de; two de-words are not);
  - the entry has two nouns of that spelling and the same gender, so nothing says which one Wiktionary describes;
  - the repair step has a record of the file, the rules would change the entry again, or the dictionary's check
    would keep the new entry out and takes the old one (as in_place.py).

Only a diminutive in -je that Wiktionary gives without a label of its own is written: manneke, manneken and the forms
it marks as regional, informal or rare stay out. Where it names two (bloempje and bloemetje, kippetje and kipje)
both are written, in its order, and neither is given a frequency: Wiktionary states none.

A second run changes nothing. The pass asks nothing of a model.

Usage (from the studio repository root):
  diminutive_pass.py build [--from FOLDER]      (a folder that holds Dutch.jsonl already, instead of streaming it)
  diminutive_pass.py apply [--dry-run] [--show N]
"""
import argparse, copy, io, json, re, sys, urllib.request
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import in_place  # noqa: E402
import ingest_v4  # noqa: E402
import lemma_index  # noqa: E402
import note_links  # noqa: E402
import repair_v4  # noqa: E402
from prompting import dictionary_folders  # noqa: E402

LANG = "nl"
DIM = {"Degree": "Dim"}
ARTICLE = {"Masc": "de", "Fem": "de", "Com": "de", "Neut": "het"}
WIKTIONARY_ARTICLE = {"masculine": "de", "feminine": "de", "common-gender": "de", "neuter": "het"}
NUCLEUS = re.compile("[iyuɪʏeøoəɛœɔaɑʌʊ][iyuɪʏeøoəɛœɔaɑʌʊː\u0303]*")  # one syllable's vowel as a Dutch transcription writes it
PLAIN_TAGS = {"diminutive", "neuter"}  # a diminutive Wiktionary gives with any other tag (Southern, informal, rare) is not the standard one


def table_path():
    return lemma_index.INDEX / f"{LANG}.diminutives.tsv"


def row_of(record):
    """(spelling, the articles Wiktionary gives the noun, its diminutives in -je, the nouns it is a diminutive of) of
    one entry of the extract, or None when the entry is not a noun's own: a name, or a spelling that is only a form."""
    word = record.get("word")
    if record.get("pos") != "noun" or not word or any(c in word for c in "\t,"):
        return None
    articles, bases, own = set(), [], False
    for sense in record.get("senses") or []:
        tags = set(sense.get("tags") or [])
        if "diminutive" in tags and (sense.get("form_of") or "form-of" in tags):
            bases.extend(t["word"] for t in sense.get("form_of") or [] if t.get("word") and t["word"] not in bases)
        if lemma_index.sense_kind(sense) == "L":
            own = True
            articles |= {WIKTIONARY_ARTICLE[t] for t in tags if t in WIKTIONARY_ARTICLE}
    if not own:
        return None
    named = []
    for form in record.get("forms") or []:
        text = lemma_index.plain(form.get("form") or "")
        tags = set(form.get("tags") or [])
        if ("diminutive" in tags and tags <= PLAIN_TAGS and text.endswith("je") and text != word and text not in named
                and not any(c in text for c in " \t,")):
            named.append(text)
    return word, sorted(articles), named, [b for b in bases if not any(c in b for c in "\t,")]


def collect(lines):
    """The rows of every noun of a JSONL stream of the extract."""
    rows = []
    for line in lines:
        try:
            row = row_of(json.loads(line))
        except json.JSONDecodeError:
            continue
        if row:
            rows.append(row)
    return rows


def build(folder=None):
    if folder:
        with (Path(folder) / f"{lemma_index.KAIKKI[LANG]}.jsonl").open(encoding="utf-8") as lines:
            rows = collect(lines)
    else:
        req = urllib.request.Request(lemma_index.URL.format(name=lemma_index.KAIKKI[LANG]), headers={"User-Agent": "almonium-lexicon-research/1.0"})
        with urllib.request.urlopen(req, timeout=120) as response:
            rows = collect(io.TextIOWrapper(response, encoding="utf-8"))
    out = table_path()
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tsv.part")
    with tmp.open("w", encoding="utf-8") as f:
        for word, articles, named, bases in sorted(rows):
            f.write(f"{word}\t{','.join(articles)}\t{','.join(named)}\t{','.join(bases)}\n")
    tmp.replace(out)  # a run cut off halfway leaves the old table, never half a new one
    return out, len(rows), sum(1 for row in rows if row[2])


def table(path=None):
    """Spelling -> the rows Wiktionary has for it: [(articles, diminutives, the nouns it is a diminutive of)]."""
    rows = defaultdict(list)
    with (path or table_path()).open(encoding="utf-8") as f:
        for line in f:
            word, articles, named, bases = line.rstrip("\n").split("\t")
            rows[word].append((set(filter(None, articles.split(","))), list(filter(None, named.split(","))), list(filter(None, bases.split(",")))))
    return rows


def articles_of(lexeme):
    """de, het or both for a noun of ours; empty when it states no gender."""
    grammar = lexeme.get("grammar") or {}
    also = grammar.get("gender_also") or []
    return {ARTICLE[g] for g in (grammar.get("gender"), *(also if isinstance(also, list) else [also])) if g in ARTICLE}


def _always(lexeme, key, value):
    """Whether the lexeme has the value in every sense: stated for the lexeme or for each sense, and nowhere softened
    by mainly or often."""
    def said(grammar):
        grammar = grammar or {}
        if key not in grammar:
            return None
        return grammar[key] == value and key not in [*(grammar.get("mainly") or []), *(grammar.get("often") or [])]
    whole = said(lexeme.get("grammar"))
    each = [said(sense.get("grammar")) for sense in lexeme.get("senses") or [] if isinstance(sense, dict)]
    each = [whole if own is None else own for own in each] or [whole]
    return all(own is True for own in each)


def by_stress(lexeme):
    """"inkje" or "ingetje": the ending of the diminutive of a noun in -ing, read from the stress the entry's own
    transcriptions write. Directly after a stressed syllable -ing takes -kje (woning, woninkje; verrassing,
    verrassinkje); after an unstressed one, and where it is stressed itself, -etje (wandeling, wandelingetje; ring,
    ringetje). A syllable counts as unstressed only where its vowel is the one of -e- and -er- (/ə/): a full vowel
    without a mark may carry the second stress the transcription left out (uitbreiding, verantwoording, which take
    -kje). None when the transcriptions do not say, or say two things."""
    found = set()
    for sound in lexeme.get("pronunciations") or []:
        ipa = str(sound.get("ipa") or "").strip("/[]") if isinstance(sound, dict) else ""
        if not ipa.endswith("ɪŋ"):
            return None
        body = ipa[:-2]
        mark = max(body.rfind("ˈ"), body.rfind("ˌ"))
        vowels = NUCLEUS.findall(body[mark + 1:])  # the syllables from the last stress to -ing
        if len(vowels) == 1 and mark >= 0:
            found.add("inkje")
        elif not vowels or vowels[-1] == "ə":
            found.add("ingetje")
        else:
            return None
    return found.pop() if len(found) == 1 else None


def diminutives(lexeme, entry, rows):
    """(the diminutives to list on a noun of ours, None) or (None, why it is left). rows is the table."""
    lemma, forms = lexeme.get("lemma"), [f for f in lexeme.get("forms") or [] if isinstance(f, dict)]
    if any((f.get("features") or {}).get("Degree") == "Dim" for f in forms):
        return None, "lists a diminutive already"
    known = rows.get(lemma) or []
    if (any(isinstance(r, dict) and r.get("type") == "diminutive_of" for r in lexeme.get("relations") or [])
            or (str(lemma).endswith("je") and any(bases for _, _, bases in known))):
        return None, "is a diminutive itself"
    if _always(lexeme, "number", "Plur"):
        return None, "has no singular"
    if _always(lexeme, "countability", "Mass"):
        return None, "names a substance in every sense"
    if not known:
        return None, "Wiktionary has no noun of this spelling"
    own = articles_of(lexeme)
    fitting = [(articles, named) for articles, named, _ in known if not own or not articles or own & articles]
    if not fitting:
        return None, "Wiktionary gives the noun another gender"
    if len({tuple(sorted(named)) for _, named in fitting}) > 1:
        return None, "Wiktionary's nouns of this spelling and gender differ"
    named = fitting[0][1]
    if not named:
        return None, "Wiktionary names no diminutive"
    if str(lemma).endswith("ing"):
        # Wiktionary builds this one by a rule that does not know the stress (berekeninkje, formuleringetje)
        ending = by_stress(lexeme)
        named = [form for form in named if ending and form == lemma[:-3] + ending]
        if not named:
            return None, "Wiktionary's diminutive of a noun in -ing is not the one the entry's stress gives"
    twins = [other for other in entry.get("lexemes") or []
             if isinstance(other, dict) and other is not lexeme and other.get("pos") == "NOUN" and other.get("lemma") == lemma]
    if any(not own or not articles_of(other) or own & articles_of(other) for other in twins):
        return None, "the entry has two nouns of this spelling and gender"
    if any(f.get("form") in named for f in forms):
        return None, "lists the spelling as another form"
    return named, None


def _listed(lexeme, named):
    """The lexeme with the diminutives at the end of its forms; a lexeme without forms gets the list where a writer
    puts it, before the senses."""
    added = [{"form": form, "features": dict(DIM)} for form in named]
    if "forms" in lexeme:
        lexeme["forms"] = [*(lexeme["forms"] or []), *added]
        return lexeme
    out = {}
    for key, value in lexeme.items():
        if key == "senses":
            out["forms"] = added
        out[key] = value
    out.setdefault("forms", added)
    return out


def with_diminutives(entry, rows, told=None):
    """The entry with the diminutive on every noun that is to have one, or None when no noun is. told, a Counter if
    given, takes one count for every noun: "written", or the reason it was left."""
    new = copy.deepcopy(entry)
    changed = False
    for index, lexeme in enumerate(new.get("lexemes") or []):
        if not isinstance(lexeme, dict) or lexeme.get("pos") != "NOUN":
            continue
        named, why = diminutives(lexeme, new, rows)
        if told is not None:
            told[why or "written"] += 1
        if named:
            new["lexemes"][index] = _listed(lexeme, named)
            changed = True
    return new if changed else None


def run(dry_run=False, show=0, rows=None):
    rows = table() if rows is None else rows
    counts, shown = Counter(), []
    written = note_links.known((headword, entry) for headword, (entry, _) in ingest_v4.load_raw(LANG).items())
    for folder in dictionary_folders(LANG, ingest_v4.OUT):
        writer = folder.parent.name
        for path in sorted(folder.glob("*.json")):
            if path.name.endswith(".meta.json"):
                continue
            try:
                entry = json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                continue
            if not isinstance(entry, dict) or "error" in entry or "headword" not in entry or not entry.get("lexemes"):
                continue
            told = Counter()
            try:
                new = with_diminutives(entry, rows, told)
            except Exception as broken:  # an entry the pass cannot read is the repair step's
                counts[f"files left: {type(broken).__name__}"] += 1
                continue
            for why, n in told.items():
                if why != "written":
                    counts[f"nouns left: {why}"] += n
            if new is None:
                continue
            nouns, why = told["written"], None
            if repair_v4.record_path(ingest_v4.OUT, writer, LANG, path.stem).is_file():
                why = "the repair step has a record of the file"
            else:
                try:
                    phrases = note_links.linked(entry, LANG, written)
                    settled = in_place.shaped(LANG, entry, phrases)[0] == entry
                    meta_path = path.with_name(path.stem + ".meta.json")
                    meta = {**(json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}), "writer": writer}
                    if settled and in_place.shaped(LANG, new, phrases)[0] != new:
                        why = "the rules would change the entry again"
                    elif in_place.refused(LANG, new, meta) and not in_place.refused(LANG, entry, meta):
                        why = "the dictionary's check would keep the entry out"
                except Exception as broken:
                    why = type(broken).__name__
            if why:
                counts[f"nouns left: {why}"] += nouns
                shown.append((path.stem, why))
                continue
            counts["nouns given a diminutive" if not dry_run else "nouns that would be given a diminutive"] += nouns
            counts["files changed" if not dry_run else "files that would change"] += 1
            counts["  of them with two diminutives"] += sum(
                1 for lexeme in new["lexemes"] if isinstance(lexeme, dict)
                and sum(1 for f in lexeme.get("forms") or [] if isinstance(f, dict) and (f.get("features") or {}).get("Degree") == "Dim") > 1)
            if not dry_run:
                path.write_text(in_place.text_of(new), encoding="utf-8")
    return counts, shown[:show] if show else []


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="step", required=True)
    b = sub.add_parser("build")
    b.add_argument("--from", dest="folder", help="a folder that holds Dutch.jsonl already, instead of streaming it")
    p = sub.add_parser("apply")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--show", type=int, default=0, help="name this many of the files left alone, with the reason")
    a = ap.parse_args()
    if a.step == "build":
        out, nouns, named = build(a.folder)
        print(f"{LANG}: {nouns:,} nouns, {named:,} of them with a diminutive -> {out}")
    else:
        counts, shown = run(a.dry_run, a.show)
        for name, n in sorted(counts.items(), key=lambda item: (item[0].startswith("  "), item[0])):
            print(f"{LANG} {name}: {n:,}")
        for headword, why in shown:
            print(f"  {LANG}/{headword}: {why}")
