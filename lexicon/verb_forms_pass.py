"""The past tense and the past participle of a Dutch verb, written into the entries written before a writer was
asked for them.

Since prompt v4.29 every Dutch verb lists its past tense singular and its past participle, the weak ones too (werkte,
gewerkt: docs/LEXICON.md, "Prompt v4.29"). The entries written before it list them for strong and irregular verbs
only, so half the verbs list no form. This pass gives them the two forms, in their own files, from the one source that
states them for every verb: Wiktionary, whose Dutch verbs each carry their conjugation (kaikki.org's extract, the one
lemma_index.py reads).

  build   reads the extract and keeps, for every conjugation Wiktionary gives a verb of its own: how it calls it
          (weak, strong, "strong weak" for a mixed one, with "separable" and "irregular"), the past tense singular,
          the past tense plural and the past participle: wiktionary/nl.verbs.tsv, one line for every conjugation of
          a spelling (voorkomen has two: kwam voor, voorkwam)
  apply   writes the forms into every verb that lacks the past tense singular or the past participle

A verb is left as it is, and counted under the reason, when:

  - it lists both forms already;
  - it is a phrase (kind multiword): Wiktionary has no conjugation for the phrase;
  - Wiktionary has no verb of that spelling, or none that separates as the entry's does (a verb with separable true
    takes a conjugation Wiktionary calls separable, any other verb one it does not);
  - Wiktionary has several such conjugations and they do not give the same forms (werken: werkte and the old wrocht),
    or gives two forms for one place, or none;
  - Wiktionary conjugates the verb another way than the entry's conjugation says (weak against strong);
  - the form the entry lists already is not the one Wiktionary gives for that place;
  - the entry has two verbs of that spelling that separate alike, so nothing says which one Wiktionary describes;
  - the repair step has a record of the file, the rules would change the entry again, or the dictionary's check
    would keep the new entry out and takes the old one (as in_place.py).

What is written is what a new entry lists (the Dutch example entries, gold/nl.json): the past tense singular, the
past tense plural only where its vowel is not the singular's (nam, namen; was, waren), and the past participle, each
as the verb is written in a main clause (belde op, opgebeld). No transcription and no note. A form the entry lists is
never changed, and a present form is never added: which one is irregular is not a table's to say.

A second run changes nothing. The pass asks nothing of a model. The conjugation of a verb that states none is not
this pass's: ingest_v4.conjugation_by_forms reads it from the two forms, and in_place.py writes it.

Usage (from the studio repository root):
  verb_forms_pass.py build [--from FOLDER]      (a folder that holds Dutch.jsonl already, instead of streaming it)
  verb_forms_pass.py apply [--dry-run] [--show N]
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
PAST = {"Mood": "Ind", "Tense": "Past", "Number": "Sing", "VerbForm": "Fin"}
PAST_PLURAL = {"Mood": "Ind", "Tense": "Past", "Number": "Plur", "VerbForm": "Fin"}
PARTICIPLE = {"Tense": "Past", "VerbForm": "Part"}
PLACES = (("past", {"first-person", "past", "singular"}), ("plural", {"past", "plural"}), ("participle", {"participle", "past"}))
CONJUGATION = {"weak": "weak", "strong": "strong", "strong weak": "mixed"}  # Wiktionary's name without "separable" and "irregular"
WORD = re.compile(r"[a-zà-ÿ'-]+( [a-zà-ÿ'-]+)?")


def table_path():
    return lemma_index.INDEX / f"{LANG}.verbs.tsv"


def rows_of(record):
    """[(spelling, what Wiktionary calls the conjugation, past singular, past plural, past participle)] for every
    conjugation of one entry of the extract; each of the three is every form given for the place, joined by commas.
    Empty when the entry is not a verb's own: a spelling that is only a form of one."""
    word = record.get("word")
    if record.get("pos") != "verb" or not word or any(c in word for c in "\t,"):
        return []
    if not any(lemma_index.sense_kind(sense) == "L" for sense in record.get("senses") or []):
        return []
    tables, table = [], None
    for form in record.get("forms") or []:
        tags, text = form.get("tags") or [], form.get("form") or ""
        if tags == ["table-tags"]:
            table = {"kind": text, "conjugation": False, "forms": []}
            tables.append(table)
        elif tags == ["inflection-template"]:
            if table is not None:
                table["conjugation"] = text.startswith("nl-conj")  # the others decline a participle
        elif table is not None:
            table["forms"].append((lemma_index.plain(text), set(tags) - {"main-clause"}))
    rows = []
    for table in tables:
        if not table["conjugation"]:
            continue
        cells = []
        for _, wanted in PLACES:
            found = []
            for text, tags in table["forms"]:
                if tags == wanted and text not in found and not any(c in text for c in "\t,"):
                    found.append(text)
            cells.append(",".join(found))
        rows.append((word, table["kind"], *cells))
    return rows


def collect(lines):
    """The rows of every verb of a JSONL stream of the extract."""
    rows = []
    for line in lines:
        try:
            rows.extend(rows_of(json.loads(line)))
        except json.JSONDecodeError:
            continue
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
        for row in sorted(rows):
            f.write("\t".join(row) + "\n")
    tmp.replace(out)  # a run cut off halfway leaves the old table, never half a new one
    return out, len(rows), len({row[0] for row in rows})


def table(path=None):
    """Spelling -> the conjugations Wiktionary has for it: [(its name for it, past singular, past plural, participle)],
    each of the three a list."""
    rows = defaultdict(list)
    with (path or table_path()).open(encoding="utf-8") as f:
        for line in f:
            word, kind, *cells = line.rstrip("\n").split("\t")
            rows[word].append((kind, *(list(filter(None, cell.split(","))) for cell in cells)))
    return rows


def place_of(form):
    """past, plural or participle for a form of ours that stands in one of the three places; else None."""
    features = form.get("features") if isinstance(form, dict) else None
    if not isinstance(features, dict) or features.get("Tense") != "Past":
        return None
    if features.get("VerbForm") == "Part":
        return "participle"
    if features.get("VerbForm", "Fin") != "Fin" or features.get("Mood", "Ind") != "Ind":
        return None
    number = str(features.get("Number") or "").split(",")
    return "past" if "Sing" in number else "plural" if "Plur" in number else None


def another_vowel(past, plural):
    """Whether the past tense plural has another vowel than the singular, so that it is listed beside it. The short
    vowel of nam, zat, sprak is long in namen, zaten, spraken, which the spelling shows by not doubling the
    consonant; schoot and schoten, keek and keken, liep and liepen, werkte and werkten are one vowel spelled as the
    syllable asks. Anything else (was, waren; kon, konden) is another form."""
    past, plural = past.split(" ")[0], plural.split(" ")[0]
    if plural == past + "en" and re.search(r"(?:^|[^aeiou])[aeiou][^aeiouwxy]$", past):
        return True
    if plural == past + "n" or (plural.endswith("en") and ingest_v4._nl_stem(plural[:-2]) == ingest_v4._nl_stem(past)):
        return False
    return True


def separates(lexeme):
    return (lexeme.get("grammar") or {}).get("separable") is True


def forms_for(lexeme, entry, rows):
    """({place: form} to add to a verb of ours, None) or (None, why it is left). rows is the table."""
    lemma, grammar = lexeme.get("lemma"), lexeme.get("grammar") or {}
    listed = defaultdict(list)
    for form in lexeme.get("forms") or []:
        if place_of(form):
            listed[place_of(form)].append(form.get("form"))
    if listed["past"] and listed["participle"]:
        return None, "lists both forms already"
    if lexeme.get("kind") not in (None, "word") or " " in str(lemma):
        return None, "is a phrase"
    known = rows.get(lemma) or []
    if not known:
        return None, "Wiktionary has no verb of this spelling"
    fitting = [row for row in known if ("separable" in row[0].split()) == separates(lexeme)]
    if not fitting:
        return None, "Wiktionary's verb does not separate as the entry's does"
    if len({(tuple(past), tuple(plural), tuple(participle)) for _, past, plural, participle in fitting}) > 1:
        return None, "Wiktionary's conjugations of this spelling differ"
    kind, past, plural, participle = fitting[0]
    if len(past) != 1 or len(participle) != 1 or len(plural) > 1:
        return None, "Wiktionary gives two forms for a place, or none"
    past, participle, plural = past[0], participle[0], plural[0] if plural else None
    if not all(WORD.fullmatch(text) for text in (past, participle, *([plural] if plural else []))):
        return None, "Wiktionary's form is not one written word, or two"
    if separates(lexeme):
        particle = grammar.get("separable_prefix") or past.partition(" ")[2]
        if not particle or past.partition(" ")[2] != particle or not str(lemma).startswith(particle) or not participle.startswith(particle):
            return None, "Wiktionary's forms do not carry the entry's particle"
    elif " " in past or " " in participle:
        return None, "Wiktionary's verb does not separate as the entry's does"
    named = CONJUGATION.get(" ".join(word for word in kind.split() if word not in ("separable", "irregular", "present")))
    if grammar.get("conjugation") and named and grammar["conjugation"] != named:
        return None, "Wiktionary conjugates the verb another way than the entry says"
    for place, form in (("past", past), ("participle", participle)):
        if listed[place] and [text.lower() for text in listed[place]] != [form]:
            return None, "the form the entry lists is not Wiktionary's"
    twins = [other for other in entry.get("lexemes") or []
             if isinstance(other, dict) and other is not lexeme and other.get("pos") == "VERB" and other.get("lemma") == lemma]
    if any(separates(other) == separates(lexeme) for other in twins):
        return None, "the entry has two verbs of this spelling that separate alike"
    add = {}
    if not listed["past"]:
        add["past"] = past
        if plural and not listed["plural"] and another_vowel(past, plural):
            add["plural"] = plural
    if not listed["participle"]:
        add["participle"] = participle
    if any(form.get("form") in add.values() for form in lexeme.get("forms") or [] if isinstance(form, dict)):
        return None, "lists the spelling as another form"
    return add, None


def _listed(lexeme, add):
    """The lexeme with the forms in the order a writer gives them: the past tense before the participle, each before
    what the entry lists after that place. A lexeme without forms gets the list before the senses."""
    finite = [{"form": add[place], "features": dict(features)} for place, features in (("past", PAST), ("plural", PAST_PLURAL)) if place in add]
    last = [{"form": add["participle"], "features": dict(PARTICIPLE)}] if "participle" in add else []
    if "forms" in lexeme:
        old = list(lexeme["forms"] or [])
        at = next((i for i, form in enumerate(old) if place_of(form) == "participle"), len(old))
        lexeme["forms"] = [*old[:at], *finite, *old[at:], *last]
        return lexeme
    out = {}
    for key, value in lexeme.items():
        if key == "senses":
            out["forms"] = [*finite, *last]
        out[key] = value
    out.setdefault("forms", [*finite, *last])
    return out


def with_forms(entry, rows, told=None):
    """The entry with the forms on every verb that is to get them, or None when no verb is. told, a Counter if given,
    takes one count for every verb: "written", or the reason it was left."""
    new = copy.deepcopy(entry)
    changed = False
    for index, lexeme in enumerate(new.get("lexemes") or []):
        if not isinstance(lexeme, dict) or lexeme.get("pos") != "VERB":
            continue
        add, why = forms_for(lexeme, new, rows)
        if told is not None:
            told[why or "written"] += 1
            told["forms"] += len(add or {})
        if add:
            new["lexemes"][index] = _listed(lexeme, add)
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
                new = with_forms(entry, rows, told)
            except Exception as broken:  # an entry the pass cannot read is the repair step's
                counts[f"files left: {type(broken).__name__}"] += 1
                continue
            forms = told.pop("forms", 0)
            for why, n in told.items():
                if why != "written":
                    counts[f"verbs left: {why}"] += n
            if new is None:
                continue
            verbs, why = told["written"], None
            if repair_v4.record_path(ingest_v4.OUT, writer, LANG, path.stem).is_file():
                why = "the repair step has a record of the file"
            else:
                try:
                    phrases = note_links.linked(entry, LANG, written)
                    settled = in_place.shaped(LANG, entry, phrases)[0] == entry
                    meta_path = path.with_name(path.stem + ".meta.json")
                    meta = {**(json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}), "writer": writer}
                    again = in_place.shaped(LANG, new, phrases)[0]
                    if settled and again != new and not only_conjugation(new, again):
                        why = "the rules would change the entry again"
                    elif in_place.refused(LANG, new, meta) and not in_place.refused(LANG, entry, meta):
                        why = "the dictionary's check would keep the entry out"
                except Exception as broken:
                    why = type(broken).__name__
            if why:
                counts[f"verbs left: {why}"] += verbs
                shown.append((path.stem, why))
                continue
            counts["verbs given forms" if not dry_run else "verbs that would be given forms"] += verbs
            counts["forms written" if not dry_run else "forms that would be written"] += forms
            counts["files changed" if not dry_run else "files that would change"] += 1
            if not dry_run:
                path.write_text(in_place.text_of(new), encoding="utf-8")
    return counts, shown[:show] if show else []


def only_conjugation(new, again):
    """Whether all the rules would still do to the entry with its new forms is to read a verb's conjugation from
    them: that is in_place.py's to write, and no reason to leave the forms out."""
    plain = copy.deepcopy(again)
    for lexeme, before in zip(plain.get("lexemes") or [], new.get("lexemes") or []):
        if isinstance(lexeme, dict) and isinstance(before, dict) and lexeme.get("pos") == "VERB" and isinstance(lexeme.get("grammar"), dict):
            if "conjugation" in (before.get("grammar") or {}):
                continue
            lexeme["grammar"] = {key: value for key, value in lexeme["grammar"].items() if key != "conjugation"}
            if not lexeme["grammar"] and "grammar" not in before:
                del lexeme["grammar"]
    return plain == new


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
        out, lines, verbs = build(a.folder)
        print(f"{LANG}: {verbs:,} verbs, {lines:,} conjugations -> {out}")
    else:
        counts, shown = run(a.dry_run, a.show)
        for name, n in sorted(counts.items()):
            print(f"{LANG} {name}: {n:,}")
        for headword, why in shown:
            print(f"  {LANG}/{headword}: {why}")
