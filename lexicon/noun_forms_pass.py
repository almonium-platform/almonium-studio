"""The genitive singular, the nominative plural and the genitive plural of a Polish noun, written into the entries
that were written before a writer was asked for them.

Since prompt v4.29 every Polish noun lists the three (docs/LEXICON.md, "Prompt v4.29"): no rule tells stołu from
chleba, studenci from profesorowie, or ustaw from bluzeczek. The entries written before it list them nearly always;
where a noun shows no plural it is nearly always one that has none (Mass, or number Sing). Some hundred nouns that
are counted, or have no singular, or lack the genitive singular, are left (docs/LEXICON.md, "Polish nouns: no
declension class, and the forms the rare ones lacked"). This pass gives them the forms, in their own files, from
the one source that declines every noun: Wiktionary (kaikki.org's extract, the one lemma_index.py reads).

  build   reads the extract and keeps, for every declension table of a noun of its own: its gender as Wiktionary
          names it (m-pr for men, m-anml, m-in, f, n; "plural" for a noun without a singular) and what stands in
          the three places, each form with the cases of its number that are written the same:
          wiktionary/pl.nouns.tsv, one line for every table of a spelling (zamek has two: zamku the castle,
          zamka the lock)
  ask     writes the question a second reader is asked: every noun the pass would give a form, with its gender
          and its meanings and without Wiktionary's forms, to name the three forms itself
  read    turns the reader's answer into the file apply takes
  apply   writes the forms into every noun that lacks one of the three and is to list it, each form only where
          the second reader gives it too

Which forms a noun is to list: the genitive singular unless it has no singular (number Plur); the two plurals unless
it has no plural (number Sing) or is not counted (countability Mass on the word, softened or not, or on every sense
that states one). A noun that has no singular is its own nominative plural and gets the genitive plural only.

A noun is left as it is, and counted under the reason, when:

  - it lists the forms already, or is not to list them;
  - it is a phrase, does not change (invariable) or declines as an adjective;
  - its gender is Com, it states none (and has a singular), or one of its senses states another animacy than the
    word: which plural is meant is not a table's to say;
  - Wiktionary has no noun of that spelling, or none of the entry's gender; a masculine noun's animacy is part of
    it (Hum is m-pr, Anim m-anml, Inan m-in), and a noun that states none takes any masculine table;
  - a form the entry lists in one of the three places is not one Wiktionary gives there: where the entry lists the
    genitive singular this is what tells zamek the castle from zamek the lock;
  - the tables left do not give the same forms, or give none for a place;
  - the entry lists the spelling already as another form of the same number;
  - the second reader gives none of the forms (below);
  - the repair step has a record of the file, the rules would change the entry again (other than by reading a
    noun for men from its new plural, which is in_place.py's to write), or the dictionary's check would keep the
    new entry out and takes the old one (as in_place.py).

What is written is what a new entry lists (the Polish example entries, gold/pl.json): each form once, with every
case of its number that is written the same (ustawy: Nom,Acc,Voc of the plural; studentów: Gen,Acc), the genitive
singular first and the plurals last. Where Wiktionary gives two forms for a place both are written, in its order,
with no "frequency". A form Wiktionary marks (the depreciative plural "te studenty", an archaic one) is never
written. No transcription: the repository has no rule for the sound of a Polish form, and most forms the writers
list state none. A form the entry lists is never changed or moved.

The nouns that lacked these forms are rare words (the common ones were written with them), where Wiktionary is at
its thinnest. So a form is written only where a second reader, a model of another family that is asked for the
forms without seeing Wiktionary's, gives the same form among its own; a form it does not give is left and counted.
apply does not run without the reader's file.

A second run changes nothing.

Usage (from the studio repository root):
  noun_forms_pass.py build [--from FOLDER]      (a folder that holds Polish.jsonl already, instead of streaming it)
  noun_forms_pass.py ask QUESTION.txt           (and QUESTION.txt.key.json, the nouns in the order asked)
  noun_forms_pass.py read QUESTION.txt.key.json ANSWER.json READ.json
  noun_forms_pass.py apply --read READ.json [--dry-run] [--show N]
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

LANG = "pl"
CASES = (("nominative", "Nom"), ("genitive", "Gen"), ("dative", "Dat"), ("accusative", "Acc"), ("instrumental", "Ins"),
         ("locative", "Loc"), ("vocative", "Voc"))
CASE_OF = dict(CASES)
ORDER = [short for _, short in CASES]
NUMBERS = {"singular": "Sing", "plural": "Plur"}
PLACES = (("genitive", ("Gen", "Sing")), ("plural", ("Nom", "Plur")), ("plurals", ("Gen", "Plur")))
# how a declension template names the gender; the plain templates leave it to the headword line
TEMPLATES = {"pl-decl-noun-f": "f", "pl-decl-noun-n": "n", "pl-decl-noun-m-in": "m-in", "pl-decl-noun-masc-inani": "m-in",
             "pl-decl-noun-m-pr": "m-pr", "pl-decl-noun-masc-pers": "m-pr", "pl-decl-noun-m-anml": "m-anml",
             "pl-decl-noun-masc-ani": "m-anml", "pl-decl-noun-m-an": "m-anml"}
PLAIN_TEMPLATES = ("pl-decl-noun", "pl-decl-noun-sing", "pl-decl-noun-pl", "pl-decl-noun-irreg")
HEADS = {"f": "f", "n": "n", "m-in": "m-in", "m-pr": "m-pr", "m-anml": "m-anml", "m-an": "m-anml", "nv": "plural", "vr": "plural"}
GENDERS = {"Fem": {"f"}, "Neut": {"n"}}
MASCULINE = {"Hum": "m-pr", "Anim": "m-anml", "Inan": "m-in"}
WORD = re.compile(r"[A-Za-zÀ-ÿĀ-ž'’-]+")


def table_path():
    return lemma_index.INDEX / f"{LANG}.nouns.tsv"


def _head_gender(record):
    """The gender the headword line states, when it states one: m-pr, m-anml, m-in, f or n."""
    stated = set()
    for head in record.get("head_templates") or []:
        if head.get("name") != "pl-noun":
            continue
        for one in str((head.get("args") or {}).get("1") or "").split(","):
            one = re.sub(r"<[^>]*>", "", one).strip().rstrip("!")
            one = one[:-2] if one.endswith("-p") else one
            if one:
                stated.add(HEADS.get(one, "?"))
    return stated.pop() if len(stated) == 1 else "?"


def rows_of(record):
    """[(spelling, gender, genitive singular, nominative plural, genitive plural)] for every declension table of one
    entry of the extract. Each of the three is every unmarked form of the place, joined by commas, each written
    form:Case+Case with the cases of its number that are written the same. Empty when the entry is not a noun's
    own: a spelling that is only a form of one, a phrase."""
    word = record.get("word")
    if record.get("pos") != "noun" or not word or not WORD.fullmatch(word):
        return []
    if not any(lemma_index.sense_kind(sense) == "L" for sense in record.get("senses") or []):
        return []
    tables, table = [], None
    for form in record.get("forms") or []:
        tags, text = form.get("tags") or [], form.get("form") or ""
        if form.get("source") != "declension":
            continue
        if tags == ["table-tags"]:
            table = {"gender": None, "cells": defaultdict(list)}
            tables.append(table)
        elif tags == ["inflection-template"]:
            if table is not None:
                table["gender"] = TEMPLATES.get(text) or (_head_gender(record) if text in PLAIN_TEMPLATES else None)
        elif table is not None:
            tags = set(tags)
            case, number = tags & set(CASE_OF), tags & set(NUMBERS)
            # a form Wiktionary marks (derogatory: the depreciative plural; archaic) is not one a learner is given
            if len(case) != 1 or len(number) != 1 or tags - case - number:
                continue
            text = lemma_index.plain(text)
            cell = table["cells"][(CASE_OF[case.pop()], NUMBERS[number.pop()])]
            if WORD.fullmatch(text) and text not in cell:
                cell.append(text)
    rows = []
    for table in tables:
        if not table["gender"] or table["gender"] == "?":
            continue
        cells = []
        for _, (case, number) in PLACES:
            found = []
            for text in table["cells"].get((case, number), []):
                same = [other for other in ORDER if text in table["cells"].get((other, number), [])]
                found.append(f"{text}:{'+'.join(same)}")
            cells.append(",".join(found))
        if any(cells):
            rows.append((word, table["gender"], *cells))
    return rows


def collect(lines):
    """The rows of every noun of a JSONL stream of the extract."""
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
        for row in sorted(set(rows)):
            f.write("\t".join(row) + "\n")
    tmp.replace(out)  # a run cut off halfway leaves the old table, never half a new one
    return out, len(set(rows)), len({row[0] for row in rows})


def table(path=None):
    """Spelling -> the declensions Wiktionary has for it: [(gender, {place: [(form, cases)]})]."""
    rows = defaultdict(list)
    with (path or table_path()).open(encoding="utf-8") as f:
        for line in f:
            word, gender, *cells = line.rstrip("\n").split("\t")
            places = {}
            for (place, _), cell in zip(PLACES, cells):
                places[place] = [(form, cases.split("+")) for form, _, cases in (one.partition(":") for one in filter(None, cell.split(",")))]
            rows[word].append((gender, places))
    return rows


def places_of(form):
    """The places of the three a form of ours stands in: genitive, plural, plurals."""
    features = form.get("features") if isinstance(form, dict) else None
    if not isinstance(features, dict):
        return []
    cases, number = str(features.get("Case") or "").split(","), str(features.get("Number") or "")
    return [place for place, (case, in_number) in PLACES if case in cases and number == in_number]


def counted(lexeme):
    """Whether the noun is one a plural is listed for: not Mass on the word, softened or not, and not Mass on every
    sense that states it."""
    stated = (lexeme.get("grammar") or {}).get("countability")
    if stated:
        return stated != "Mass"
    senses = [(sense.get("grammar") or {}).get("countability") for sense in lexeme.get("senses") or [] if isinstance(sense, dict)]
    senses = [one for one in senses if one]
    return not senses or any(one != "Mass" for one in senses)


def wanted(lexeme):
    """The places of the three the noun is to list."""
    number = (lexeme.get("grammar") or {}).get("number")
    if number == "Plur":
        return ["plurals"]
    if number == "Sing" or not counted(lexeme):
        return ["genitive"]
    return ["genitive", "plural", "plurals"]


ASKED = {"Fem": "ż", "Neut": "n", "Hum": "m-os", "Anim": "m-zw", "Inan": "m-rz"}


def asked_as(lexeme):
    """The line a second reader is asked about a noun of ours: the word, its gender, its first meanings. It is the
    key of the reader's answer too, so an answer stands for the noun in these meanings and no other."""
    grammar = lexeme.get("grammar") or {}
    gender = grammar.get("animacy") if grammar.get("gender") == "Masc" else grammar.get("gender")
    gender = "lm" if grammar.get("number") == "Plur" else ASKED.get(gender, "m")
    meanings = [s["definition"] for s in lexeme.get("senses") or [] if isinstance(s, dict) and s.get("definition")]
    return f"{lexeme.get('lemma')} ({gender}): {' / '.join(meanings[:3])}"


def forms_for(lexeme, entry, rows, read=None, told=None):
    """([(place, form, cases)] to add to a noun of ours, None) or (None, why it is left). rows is the table. read,
    when given, is what the second reader gives ({noun as asked: {place: [forms]}}): a form it does not give is not added,
    and told, a Counter if given, counts it."""
    lemma, grammar = lexeme.get("lemma"), lexeme.get("grammar") or {}
    if lexeme.get("kind") not in (None, "word") or " " in str(lemma):
        return None, "is a phrase"
    if grammar.get("invariable") or grammar.get("declension") == "adjectival":
        return None, "does not change, or declines as an adjective"
    listed = defaultdict(list)
    for form in lexeme.get("forms") or []:
        for place in places_of(form):
            listed[place].append(form.get("form"))
    places = [place for place in wanted(lexeme) if not listed[place]]
    if not places:
        return None, "lists the forms already, or is not to list them"
    gender = grammar.get("gender")
    if gender == "Masc":
        if any((sense.get("grammar") or {}).get("animacy") not in (None, grammar.get("animacy")) for sense in lexeme.get("senses") or [] if isinstance(sense, dict)):
            return None, "a sense states another animacy than the word"
        fits = {MASCULINE[grammar["animacy"]]} if grammar.get("animacy") in MASCULINE else set(MASCULINE.values())
    elif gender in GENDERS:
        fits = GENDERS[gender]
    elif grammar.get("number") != "Plur":
        return None, "its gender is Com, or it states none"
    if grammar.get("number") == "Plur":
        # drzwi, spodnie: a noun without a singular states no gender of the three, here or there; what tells its
        # table is that it has no singular and that the headword is its nominative plural
        fits = {"plural", "f", "n", *MASCULINE.values()}
    known = rows.get(lemma) or []
    if not known:
        return None, "Wiktionary has no noun of this spelling"
    fitting = [found for kind, found in known if kind in fits]
    if not fitting:
        return None, "Wiktionary's gender is not the entry's"
    for place, _ in PLACES:
        if listed[place]:
            fitting = [found for found in fitting if all(text in [form for form, _ in found[place]] for text in listed[place])]
    if not fitting:
        return None, "a form the entry lists is not Wiktionary's"
    if (grammar.get("number") == "Plur") != all(not found["genitive"] for found in fitting):
        return None, "Wiktionary's noun has another number than the entry's"
    if grammar.get("number") == "Plur" and any(lemma not in [form for form, _ in found["plural"]] for found in fitting):
        return None, "Wiktionary's noun has another number than the entry's"
    if len({tuple((form, tuple(cases)) for place in places for form, cases in found[place]) for found in fitting}) > 1:
        return None, "Wiktionary's nouns of this spelling differ"
    found = fitting[0]
    if any(not found[place] for place in places):
        if places != ["genitive"] and found["genitive"] and not found["plural"] and not found["plurals"]:
            return None, "Wiktionary gives the noun no plural"
        return None, "Wiktionary gives no form for a place"
    add, seen = [], set()
    for place in places:
        number = dict(PLACES)[place][1]
        for form, cases in found[place]:
            if (form, number) in seen:  # miłości is the nominative and the genitive plural: one form, its cases joined
                continue
            seen.add((form, number))
            add.append((place, form, cases))
    for form in lexeme.get("forms") or []:
        if isinstance(form, dict) and (form.get("form"), (form.get("features") or {}).get("Number")) in seen:
            return None, "lists the spelling as another form of that number"
    if read is not None:
        given = read.get(asked_as(lexeme)) or {}
        agreed = [(place, form, cases) for place, form, cases in add if form in (given.get(place) or [])]
        if told is not None:
            told["forms left: the second reader gives another form"] += len(add) - len(agreed)
        if not agreed:
            return None, "the second reader gives none of the forms"
        add = agreed
    return add, None


def _listed(lexeme, add):
    """The lexeme with the forms where a writer puts them: the genitive singular first, the plurals last (the
    nominative before a plural the entry lists already). A lexeme without forms gets the list before the senses."""
    def made(form, cases, number):
        return {"form": form, "features": {"Case": ",".join(cases), "Number": number}}
    first = [made(form, cases, "Sing") for place, form, cases in add if place == "genitive"]
    plural = [made(form, cases, "Plur") for place, form, cases in add if place == "plural"]
    last = [made(form, cases, "Plur") for place, form, cases in add if place == "plurals"]
    old = list(lexeme.get("forms") or [])
    at = next((i for i, form in enumerate(old) if isinstance(form, dict) and (form.get("features") or {}).get("Number") == "Plur"), len(old))
    forms = [*first, *old[:at], *plural, *old[at:], *last]
    if "forms" in lexeme:
        lexeme["forms"] = forms
        return lexeme
    out = {}
    for key, value in lexeme.items():
        if key == "senses":
            out["forms"] = forms
        out[key] = value
    out.setdefault("forms", forms)
    return out


def with_forms(entry, rows, told=None, read=None):
    """The entry with the forms on every noun that is to get them, or None when no noun is. told, a Counter if given,
    takes one count for every noun ("written", or the reason it was left) and one for every form under its place.
    read is what the second reader gives (forms_for)."""
    new = copy.deepcopy(entry)
    changed = False
    for index, lexeme in enumerate(new.get("lexemes") or []):
        if not isinstance(lexeme, dict) or lexeme.get("pos") != "NOUN":
            continue
        add, why = forms_for(lexeme, new, rows, read, told)
        if told is not None:
            told[why or "written"] += 1
            for place, _, _ in add or []:
                told[f"form: {place}"] += 1
        if add:
            new["lexemes"][index] = _listed(lexeme, add)
            changed = True
    return new if changed else None


def only_animacy(new, again):
    """Whether all the rules would still do to the entry with its new forms is to read a noun for men from its new
    plural (animacy Hum): that is in_place.py's to write, and no reason to leave the forms out."""
    plain = copy.deepcopy(again)
    for lexeme, before in zip(plain.get("lexemes") or [], new.get("lexemes") or []):
        if isinstance(lexeme, dict) and isinstance(before, dict) and lexeme.get("pos") == "NOUN" and isinstance(lexeme.get("grammar"), dict):
            if lexeme["grammar"].get("animacy") == "Hum" and (before.get("grammar") or {}).get("animacy") != "Hum":
                lexeme["grammar"] = dict(before.get("grammar") or {}) if "grammar" in before else lexeme["grammar"]
    return plain == new


def run(dry_run=False, show=0, rows=None, sample=None, read=None):
    """sample, a list if given, takes (headword, lexeme, place, form, cases) for every form written or to be. read
    is what the second reader gives (forms_for); without it nothing is written, whatever dry_run says."""
    dry_run = dry_run or read is None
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
                new = with_forms(entry, rows, told, read)
            except Exception as broken:  # an entry the pass cannot read is the repair step's
                counts[f"files left: {type(broken).__name__}"] += 1
                continue
            forms = {name: n for name, n in told.items() if name.startswith("form: ")}
            counts["forms left: the second reader gives another form"] += told.pop("forms left: the second reader gives another form", 0)
            for why, n in told.items():
                if why != "written" and why not in forms:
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
                    again = in_place.shaped(LANG, new, phrases)[0]
                    if settled and again != new and not only_animacy(new, again):
                        why = "the rules would change the entry again"
                    elif in_place.refused(LANG, new, meta) and not in_place.refused(LANG, entry, meta):
                        why = "the dictionary's check would keep the entry out"
                except Exception as broken:
                    why = type(broken).__name__
            if why:
                counts[f"nouns left: {why}"] += nouns
                shown.append((path.stem, why))
                continue
            counts["nouns given forms" if not dry_run else "nouns that would be given forms"] += nouns
            for name, n in forms.items():
                counts[f"{name} written" if not dry_run else f"{name} that would be written"] += n
            counts["files changed" if not dry_run else "files that would change"] += 1
            if sample is not None:
                for lexeme in entry.get("lexemes") or []:
                    if isinstance(lexeme, dict) and lexeme.get("pos") == "NOUN":
                        for place, form, cases in forms_for(copy.deepcopy(lexeme), entry, rows, read)[0] or []:
                            sample.append((path.stem, lexeme, place, form, cases))
            if not dry_run:
                path.write_text(in_place.text_of(new), encoding="utf-8")
    return counts, shown[:show] if show else []


QUESTION = """You are checking Polish noun forms for a learner's dictionary. Each numbered line is a Polish noun, its gender in brackets (m-os: masculine personal; m-zw: masculine animate; m-rz: masculine inanimate; m: masculine; ż: feminine; n: neuter; lm: a noun used in the plural only), and its meanings (the forms asked for are those of the noun in these meanings).

For each noun give, as the standard language has them (Wielki słownik języka polskiego, Słownik języka polskiego PWN):
- "gen_sg": the genitive singular (dopełniacz liczby pojedynczej),
- "nom_pl": the nominative plural (mianownik liczby mnogiej),
- "gen_pl": the genitive plural (dopełniacz liczby mnogiej).
Each is a list: one form, or every form in use where the noun has two (the more usual first), or an empty list where the noun has no such form. Do not give depreciative or archaic forms.

Return JSON only: {"items": [{"n": 1, "gen_sg": ["..."], "nom_pl": ["..."], "gen_pl": ["..."]}]}
"""
ANSWERED = {"genitive": "gen_sg", "plural": "nom_pl", "plurals": "gen_pl"}


def question(rows=None):
    """(the text a second reader is asked, the nouns in the order asked, each as asked_as writes it): every noun the
    pass would give a form."""
    sample = []
    run(dry_run=True, rows=rows, sample=sample)
    asked = []
    for _, lexeme, _, _, _ in sample:
        if asked_as(lexeme) not in asked:
            asked.append(asked_as(lexeme))
    return QUESTION + "\n" + "\n".join(f"{n}. {line}" for n, line in enumerate(asked, 1)) + "\n", asked


def answered(asked, answer):
    """{noun as asked: {place: [forms]}} from the reader's answer (its JSON, with or without words around it)."""
    found = json.loads(answer[answer.index("{"):answer.rindex("}") + 1])
    read = {}
    for item in found.get("items") or []:
        if isinstance(item, dict) and isinstance(item.get("n"), int) and 1 <= item["n"] <= len(asked):
            # freestyle’i is freestyle'i: the entries write the straight apostrophe
            read[asked[item["n"] - 1]] = {place: [str(form).strip().replace("’", "'") for form in item.get(key) or []] for place, key in ANSWERED.items()}
    return read


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="step", required=True)
    b = sub.add_parser("build")
    b.add_argument("--from", dest="folder", help="a folder that holds Polish.jsonl already, instead of streaming it")
    q = sub.add_parser("ask")
    q.add_argument("question")
    r = sub.add_parser("read")
    r.add_argument("key")
    r.add_argument("answer")
    r.add_argument("out")
    p = sub.add_parser("apply")
    p.add_argument("--read", required=True, help="what the second reader gives: the file the read step wrote")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--show", type=int, default=0, help="name this many of the files left alone, with the reason")
    a = ap.parse_args()
    if a.step == "build":
        out, lines, nouns = build(a.folder)
        print(f"{LANG}: {nouns:,} nouns, {lines:,} declensions -> {out}")
    elif a.step == "ask":
        text, asked = question()
        Path(a.question).write_text(text, encoding="utf-8")
        Path(a.question + ".key.json").write_text(json.dumps(asked, ensure_ascii=False), encoding="utf-8")
        print(f"{LANG}: {len(asked):,} nouns asked -> {a.question}")
    elif a.step == "read":
        read = answered(json.loads(Path(a.key).read_text(encoding="utf-8")), Path(a.answer).read_text(encoding="utf-8"))
        Path(a.out).write_text(json.dumps(read, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"{LANG}: {len(read):,} nouns read -> {a.out}")
    else:
        counts, shown = run(a.dry_run, a.show, read=json.loads(Path(a.read).read_text(encoding="utf-8")))
        for name, n in sorted(counts.items()):
            print(f"{LANG} {name}: {n:,}")
        for headword, why in shown:
            print(f"  {LANG}/{headword}: {why}")
