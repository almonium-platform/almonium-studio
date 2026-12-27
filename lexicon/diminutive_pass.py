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

Which of them are in use (rarity). Wiktionary names the diminutive of nearly every noun that can be counted, and a
good part of those can be made by the rule and are hardly ever met (machtje, lentetje, farmacoloogje). Such a form
says so: frequency "rarely". Nothing free tells them apart, so two models read every diminutive the entries list,
neither seeing the other's answer, and call it usual, rare or wrong:

  rarity collect   every listed diminutive that states no frequency yet, in batches (the order is shuffled once,
                   so every batch is a mix of words)
  rarity ask       the batches to one reader: first, second or third
  rarity apply     frequency "rarely" on the forms the first and the second both call rare. A form both call wrong
                   is not touched: it is listed, with what each said, in both-wrong.json of the work folder
  rarity settle    after a third reader of another maker: "rarely" is taken off a form it calls usual, and what it
                   calls rare and the two did not is listed in third-differs.json
  rarity official  a form two of the three readers call wrong is held against the word list of the Taalunie
                   (woordenlijst.org), which names a noun's diminutives. The readers alone are not enough: the list
                   has a good part of what all three call wrong (wieletje, wegje, imampje, tiramisu'tje). A form is
                   taken off only where the list names diminutives of the noun and the form is not one of them; when
                   the noun then lists none of the list's, they take its place. Every form looked at is in
                   wrong-checked.json, with what the list has

The first two are on the Claude plan (Opus, Sonnet) as in next_word_pass.py; the third is GPT on the Codex plan.

Usage (from the studio repository root):
  diminutive_pass.py build [--from FOLDER]      (a folder that holds Dutch.jsonl already, instead of streaming it)
  diminutive_pass.py apply [--dry-run] [--show N]
  diminutive_pass.py rarity collect [--skip wc,dvd]                 (headwords another pass is rewriting)
  diminutive_pass.py rarity ask first [--model opus] [--effort medium] [--workers 6]
  diminutive_pass.py rarity ask second [--model sonnet]
  diminutive_pass.py rarity ask third --through codex [--model astra]
  diminutive_pass.py rarity apply [--dry-run]      (LEXICON_DIMINUTIVE_PASS_DIR names the work folder)
  diminutive_pass.py rarity settle [--dry-run]
  diminutive_pass.py rarity official [--all] [--dry-run]   (asks woordenlijst.org once for each noun, one a second;
                                                   --all: every diminutive, not only the ones called wrong)
"""
import argparse, copy, html, io, json, os, random, re, subprocess, sys, time, urllib.parse, urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_v4  # noqa: E402
import in_place  # noqa: E402
import ingest_v4  # noqa: E402
import lemma_index  # noqa: E402
import note_links  # noqa: E402
import note_pass  # noqa: E402
import open_sources  # noqa: E402
import repair_v4  # noqa: E402
from current_models import current  # noqa: E402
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


# ---- which of the diminutives are in use ----

WORK = Path(os.environ.get("LEXICON_DIMINUTIVE_PASS_DIR", Path.home() / ".cache/almonium-diminutive-rarity"))
BATCH = 150
RARELY = "rarely"
USES = ("usual", "rare", "wrong")
READERS = ("first", "second", "third")
SYSTEM = """You are a Dutch lexicographer. Each item is a Dutch noun with its article, a short meaning that tells you which word is meant, and the diminutive (verkleinwoord) a learner's dictionary lists for it. For each item say how the diminutive stands in today's Dutch. A program writes your answer into the dictionary, so judge each form on its own and from what you know of how Dutch is spoken and written.

"use" is one of:
- usual: the diminutive is met in ordinary speech and writing. It need not be frequent: it is enough that speakers say and write it without it being a joke or an invention of the moment. huisje, boompje, mannetje, biertje, briefje, probleempje, vergaderingetje are usual.
- rare: the form is made correctly by the rule but is hardly ever said or written, because nobody makes this thing small: an abstraction, a science, an institution, a long technical compound. machtje, lentetje, farmacoloogje, persoonlijkheidsstoornisje are rare.
- wrong: this is not the diminutive of the noun as standard Dutch forms and spells it (koningje for koninkje, bloemje for bloempje), or it is not a diminutive of this noun at all.

"why" is empty for usual and rare. For wrong it says in a few words what is wrong and gives the right form.

Answer for every item, by its number."""
ANSWER = {"type": "object", "additionalProperties": False, "required": ["items"], "properties": {"items": {"type": "array", "items": {
    "type": "object", "additionalProperties": False, "required": ["n", "use", "why"],
    "properties": {"n": {"type": "integer"}, "use": {"enum": list(USES)}, "why": {"type": "string"}}}}}}


def _dim(form):
    return isinstance(form, dict) and (form.get("features") or {}).get("Degree") == "Dim"


def listed(skip=()):
    """Every diminutive the Dutch entries list without a frequency: {"file", "lexeme" (its place in the entry),
    "noun", "article", "meaning", "form"}."""
    items = []
    for folder in dictionary_folders(LANG, ingest_v4.OUT):
        for path in sorted(folder.glob("*.json")):
            if path.name.endswith(".meta.json") or path.stem in skip:
                continue
            try:
                entry = json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                continue
            if not isinstance(entry, dict) or "error" in entry or not entry.get("lexemes"):
                continue
            for index, lexeme in enumerate(entry["lexemes"]):
                if not isinstance(lexeme, dict) or lexeme.get("pos") != "NOUN":
                    continue
                senses = [sense for sense in lexeme.get("senses") or [] if isinstance(sense, dict)]
                for form in lexeme.get("forms") or []:
                    if _dim(form) and "frequency" not in form:
                        items.append({"file": f"{folder.parent.name}/{LANG}/{path.name}", "lexeme": index, "noun": lexeme.get("lemma"),
                                      "article": "/".join(sorted(articles_of(lexeme))), "meaning": senses[0].get("definition", "") if senses else "",
                                      "form": form.get("form")})
    return items


def collect_rarity(skip=()):
    """Write the batches. The same forms in the same order give the same batches, so answers already kept stay
    with their questions."""
    items = listed(skip)
    random.Random(20261225).shuffle(items)
    folder = WORK / "batches"
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("*.json"):
        old.unlink()
    for start in range(0, len(items), BATCH):
        (folder / f"{start // BATCH:04d}.json").write_text(json.dumps({"items": items[start:start + BATCH]}, ensure_ascii=False, indent=1) + "\n",
                                                            encoding="utf-8")
    return len(items)


def question(batch):
    return "\n".join(json.dumps({"n": n, "noun": f"{item['article']} {item['noun']}".strip(), "meaning": item["meaning"], "diminutive": item["form"]},
                                ensure_ascii=False) for n, item in enumerate(batch["items"], 1))


def ask_claude(batch, model, effort):
    """(answer, usage) from the Claude plan, waiting out a plan's limit."""
    cmd = ["claude", "-p", question(batch), "--model", model, "--effort", effort, "--tools", "", "--system-prompt", SYSTEM,
           "--json-schema", json.dumps(ANSWER), "--output-format", "json", "--no-session-persistence", "--strict-mcp-config",
           "--mcp-config", "{\"mcpServers\": {}}"]
    note_pass.EMPTY.mkdir(parents=True, exist_ok=True)
    for attempt in range(40):
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=900, cwd=note_pass.EMPTY)
            res = json.loads(r.stdout)
        except (subprocess.TimeoutExpired, json.JSONDecodeError) as e:
            res = {"is_error": True, "result": f"{type(e).__name__}"}
        if not res.get("is_error"):
            answer = res.get("structured_output")
            if answer is None:
                try:
                    answer = json.loads((res.get("result") or "").strip().strip("`").removeprefix("json"))
                except json.JSONDecodeError:
                    answer = None
            if answer is not None:
                return answer, {"cost_usd": res.get("total_cost_usd")}
        limited = re.search(r"limit|usage|quota", str(res.get("result") or ""), re.I)
        print(f"  {'limit' if limited else 'error'}: {str(res.get('result'))[:100]!r}; waiting", flush=True)
        time.sleep(600 if limited else 30)
    raise RuntimeError("no answer")


def ask_codex(batch, model, effort):
    """(answer, usage) from the Codex plan: the same question, to a model that sees no answer."""
    schema = WORK / "answer.schema.json"
    if not schema.exists() or schema.read_text(encoding="utf-8") != json.dumps(ANSWER):
        schema.write_text(json.dumps(ANSWER), encoding="utf-8")
    note_pass.EMPTY.mkdir(parents=True, exist_ok=True)
    cmd = [note_pass.CODEX, "exec", "-m", model, "--skip-git-repo-check", "--ephemeral", "--json", "--sandbox", "read-only", "-c", "mcp_servers={}",
           "-c", f"model_reasoning_effort={effort}", "--output-schema", str(schema), "-"]
    r = subprocess.run(cmd, input=SYSTEM + "\n\nDo not search the web: answer from what you know.\n\n" + question(batch), capture_output=True,
                       text=True, timeout=1500, cwd=note_pass.EMPTY)
    last = None
    for line in r.stdout.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        item = event.get("item") or {}
        if item.get("type") == "agent_message":
            last = item.get("text")
    if last is None:
        raise RuntimeError("no answer: " + " ".join((r.stdout or r.stderr or "")[-300:].split()))
    return json.loads(last), {}


def ask(reader, model, effort, workers, through=ask_claude):
    """Ask every batch that has no answer of this reader yet. The answers are files, so a run can be stopped."""
    (WORK / reader).mkdir(parents=True, exist_ok=True)

    def one(name):
        target = WORK / reader / name
        if target.exists():
            return 0
        batch = json.loads((WORK / "batches" / name).read_text(encoding="utf-8"))
        try:
            answer, usage = through(batch, model, effort)
        except Exception as e:  # one batch that fails does not end the run
            print(f"  {name}: {type(e).__name__}: {str(e)[:120]}", flush=True)
            return 0
        target.write_text(json.dumps({"answer": answer, "usage": usage, "model": model}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"  {reader} {name}: ${usage.get('cost_usd') or 0:.3f}", flush=True)
        return usage.get("cost_usd") or 0

    names = sorted(p.name for p in (WORK / "batches").glob("*.json"))
    with ThreadPoolExecutor(workers) as pool:
        return len(names), sum(pool.map(one, names))


def readings(reader, work=None):
    """{(batch name, n): (the item, use, why)} for every item the reader answered with one of the three."""
    got, work = {}, work or WORK
    for path in sorted((work / reader).glob("*.json")):
        batch = json.loads((work / "batches" / path.name).read_text(encoding="utf-8"))
        said = {i.get("n"): i for i in json.loads(path.read_text(encoding="utf-8"))["answer"].get("items", []) if isinstance(i, dict)}
        for n, item in enumerate(batch["items"], 1):
            if n in said and said[n].get("use") in USES:
                got[path.name, n] = (item, said[n]["use"], str(said[n].get("why") or "").strip())
    return got


def marked(entry, item, frequency):
    """The entry with the item's diminutive given the frequency (None takes it off), or None when the entry has no
    such form to change: the form is gone, or states another frequency than the one this pass writes."""
    new = copy.deepcopy(entry)
    lexemes = new.get("lexemes") or []
    lexeme = lexemes[item["lexeme"]] if item["lexeme"] < len(lexemes) else None
    if not isinstance(lexeme, dict) or lexeme.get("lemma") != item["noun"]:
        return None
    for form in lexeme.get("forms") or []:
        if _dim(form) and form.get("form") == item["form"]:
            if form.get("frequency") not in (None, RARELY) or form.get("frequency") == frequency:
                return None
            if frequency:
                form["frequency"] = frequency
            else:
                del form["frequency"]
            return new
    return None


def _others(item):
    """The other diminutives the item's noun lists: a form called wrong may be the second of two."""
    try:
        lexeme = json.loads((ingest_v4.OUT / item["file"]).read_text(encoding="utf-8"))["lexemes"][item["lexeme"]]
    except (OSError, ValueError, LookupError):
        return []
    return [form["form"] for form in lexeme.get("forms") or [] if _dim(form) and form.get("form") != item["form"]]


def _written(changes, dry_run, counts, change=None):
    """Write the changed entries, each file once: {file: [(item, frequency)]}, or with another change than marked,
    {file: [(item, what that change takes)]}. A file is left, and counted, as in
    apply: the repair step has a record of it, the rules would change it again, or the dictionary's check would
    keep the new entry out and takes the old one. Returns how many forms were changed."""
    done, change = 0, change or marked
    written = note_links.known((headword, entry) for headword, (entry, _) in ingest_v4.load_raw(LANG).items())
    for name, wanted in sorted(changes.items()):
        path = ingest_v4.OUT / name
        writer = path.parent.parent.name
        try:
            entry = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            counts["forms left: the file is gone"] += len(wanted)
            continue
        new, n = entry, 0
        for item, frequency in wanted:
            step = change(new, item, frequency)
            if step is None:
                counts["forms left: the entry says so already, or no longer lists the form"] += 1
            else:
                new, n = step, n + 1
        if not n:
            continue
        if repair_v4.record_path(ingest_v4.OUT, writer, LANG, path.stem).is_file():
            why = "the repair step has a record of the file"
        else:
            try:
                phrases = note_links.linked(entry, LANG, written)
                if list(check_v4.VALID.iter_errors(new)):
                    why = "the schema does not take it"
                elif in_place.shaped(LANG, entry, phrases)[0] == entry and in_place.shaped(LANG, new, phrases)[0] != new:
                    why = "the rules would change the entry again"
                elif not note_pass.healthy(LANG, path, new) and note_pass.healthy(LANG, path, entry):
                    why = "the dictionary's check would keep the entry out"
                else:
                    why = None
            except Exception as broken:
                why = type(broken).__name__
        if why:
            counts[f"forms left: {why}"] += n
            continue
        done += n
        counts["files changed" if not dry_run else "files that would change"] += 1
        if not dry_run:
            path.write_text(in_place.text_of(new), encoding="utf-8")
    return done


def takes_rarely():
    """Whether the schema lets a form say "rarely"."""
    schema = json.loads((Path(__file__).resolve().parent / "entry.schema.v4.json").read_text(encoding="utf-8"))
    return RARELY in (schema["$defs"]["form"]["properties"]["frequency"].get("enum") or [])


def apply_rarity(dry_run=False):
    """Give "rarely" to every diminutive the first and the second reader both call rare. Returns the counts: the
    agreement table (first/second), what was written and what was left."""
    first, second = readings("first"), readings("second")
    counts, changes, wrong = Counter(), defaultdict(list), []
    for key, (item, use, why) in sorted(first.items()):
        if key not in second:
            counts["read by the first only"] += 1
            continue
        other, other_why = second[key][1], second[key][2]
        counts[f"table: {use}/{other}"] += 1
        if use == other == "rare":
            changes[item["file"]].append((item, RARELY))
        elif use == other == "wrong":
            wrong.append({**item, "also": _others(item), "first": why, "second": other_why})
    if not dry_run and not takes_rarely():
        raise SystemExit(f'the schema does not let a form say "{RARELY}" yet: nothing written')
    counts['forms given "rarely"' if not dry_run else 'forms that would be given "rarely"'] = _written(changes, dry_run, counts)
    (WORK / "both-wrong.json").write_text(json.dumps(wrong, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    counts["forms both call wrong (both-wrong.json), not touched"] = len(wrong)
    return +counts


def settle_rarity(dry_run=False):
    """The third reader's word: "rarely" is taken off a form it calls usual; a form it calls rare that has no mark,
    and one it calls wrong, is listed in third-differs.json for a look into the sources."""
    first, second = readings("first"), readings("second")
    counts, changes, differs = Counter(), defaultdict(list), []
    for key, (item, use, why) in sorted(readings("third").items()):
        pair = (first.get(key, (None, None))[1], second.get(key, (None, None))[1])
        counts[f"third {use}, the two {pair[0]}/{pair[1]}"] += 1
        if use == "usual" and pair == ("rare", "rare"):
            changes[item["file"]].append((item, None))
        elif use != "usual" and pair != (use, use):
            differs.append({**item, "third": use, "why": why, "first": pair[0], "second": pair[1]})
    counts['forms that lose "rarely"' if not dry_run else 'forms that would lose "rarely"'] = _written(changes, dry_run, counts)
    (WORK / "third-differs.json").write_text(json.dumps(differs, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    counts["forms the third reads otherwise (third-differs.json)"] = len(differs)
    return +counts


# ---- the forms the readers call wrong, held against the official word list ----

OFFICIAL = open_sources.TAALUNIE  # the same question open_sources.py asks for a word's gender, plural and stress


def official_of(answer, noun):
    """The diminutives in -je the word list names for the noun, from its answer to a search for the spelling: every
    noun of that spelling counts, so a form any of them has is kept. None when the list has no such noun."""
    found = None
    for lemma in re.findall(r"<found_lemmata>.*?</found_lemmata>", answer, re.S):
        head = re.match(r"<found_lemmata><lemma>(.*?)</lemma>.*?<lemma_part_of_speech>(.*?)</lemma_part_of_speech>", lemma, re.S)
        if head and html.unescape(head.group(1)) == noun and head.group(2).startswith("NOU"):
            found = [*(found or []), *(html.unescape(form) for form in re.findall(r"<diminutives><lemma>(.*?)</lemma>", lemma))]
    return None if found is None else sorted({form for form in found if form.endswith("je")})


def asked_of_the_list(noun):
    req = urllib.request.Request(OFFICIAL.format(word=urllib.parse.quote(noun)), headers={"User-Agent": "almonium-lexicon-research/1.0"})
    with urllib.request.urlopen(req, timeout=60) as response:
        return response.read().decode("utf-8")


def official(nouns, fetch=asked_of_the_list, pause=1.0):
    """{noun: the list's diminutives of it, or None}. Kept in official.json of the work folder, so a noun is asked
    once; a noun the list did not answer for is not kept and is asked again by the next run."""
    path = WORK / "official.json"
    known = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}

    def keep():
        part = path.with_suffix(".json.part")
        part.write_text(json.dumps(known, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        part.replace(path)
    waiting = sorted(set(nouns) - set(known))
    try:
        for n, noun in enumerate(waiting, 1):
            try:
                known[noun] = official_of(fetch(noun), noun)
            except OSError as e:
                print(f"  {noun}: {type(e).__name__}: {str(e)[:100]}", flush=True)
                continue
            if n % 50 == 0:  # every answer was written at once until the list was asked for 11,000 nouns
                keep()
                print(f"  asked the list for {n:,} of {len(waiting):,} nouns", flush=True)
            time.sleep(pause)
    finally:
        if waiting:
            keep()
    return known


def without(entry, item, named):
    """The entry with the item's diminutive taken off. When the noun then lists none of the named ones, those it does
    not list in any place are put where the form stood. None when the entry no longer lists the form."""
    new = copy.deepcopy(entry)
    lexemes = new.get("lexemes") or []
    lexeme = lexemes[item["lexeme"]] if item["lexeme"] < len(lexemes) else None
    if not isinstance(lexeme, dict) or lexeme.get("lemma") != item["noun"]:
        return None
    forms = lexeme.get("forms") or []
    place = next((n for n, form in enumerate(forms) if _dim(form) and form.get("form") == item["form"]), None)
    if place is None:
        return None
    kept = forms[:place] + forms[place + 1:]
    if not any(_dim(form) and form.get("form") in named for form in kept):
        listed_already = {form.get("form") for form in kept if isinstance(form, dict)}
        kept[place:place] = [{"form": form, "features": dict(DIM)} for form in named if form not in listed_already]
    if kept:
        lexeme["forms"] = kept
    else:
        del lexeme["forms"]
    return new


def official_rarity(dry_run=False, fetch=asked_of_the_list, pause=1.0, every=False):
    """Hold every form two of the three readers call wrong against the word list, take off the ones it does not
    have among the noun's diminutives, and list them all in wrong-checked.json. With every, each diminutive the
    readers were shown is held against the list, whatever they said of it (all-checked.json): the readers are no
    source for "this form is wrong", and the list named another diminutive for forms none of them doubted."""
    read = [readings(reader) for reader in READERS]
    flagged = []
    for key in sorted(set().union(*read)):
        uses = [reader[key][1] if key in reader else None for reader in read]
        if every or uses.count("wrong") >= 2:
            flagged.append((next(reader[key][0] for reader in read if key in reader), uses))
    known = official([item["noun"] for item, _ in flagged], fetch, pause)
    counts, changes, checked = Counter(), defaultdict(list), []
    for item, uses in flagged:
        named = known.get(item["noun"])
        if item["noun"] not in known:
            verdict = "the list did not answer"
        elif named is None:
            verdict = "the list has no such noun"
        elif not named:
            verdict = "the list names no diminutive of the noun"
        elif item["form"] in named:
            verdict = "the list has the form"
        else:
            verdict = "the list names other diminutives"
            changes[item["file"]].append((item, named))
        counts[f"{'every form' if every else 'called wrong by two or three'}: {verdict}"] += 1
        checked.append({**item, "readers": uses, "official": named, "verdict": verdict})
    counts["forms taken off" if not dry_run else "forms that would be taken off"] = _written(changes, dry_run, counts, without)
    (WORK / ("all-checked.json" if every else "wrong-checked.json")).write_text(json.dumps(checked, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return +counts


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="step", required=True)
    r = sub.add_parser("rarity").add_subparsers(dest="part", required=True)
    c = r.add_parser("collect")
    c.add_argument("--skip", default="", help="headwords to leave out, comma-separated")
    q = r.add_parser("ask")
    q.add_argument("reader", choices=READERS)
    q.add_argument("--through", choices=("claude", "codex"), default="claude")
    q.add_argument("--model")
    q.add_argument("--effort", default="medium")
    q.add_argument("--workers", type=int, default=6)
    for name in ("apply", "settle", "official"):
        step = r.add_parser(name)
        step.add_argument("--dry-run", action="store_true")
        if name == "official":
            step.add_argument("--all", action="store_true", help="every diminutive, not only those two readers call wrong (11,000 nouns: three hours)")
            step.add_argument("--pause", type=float, default=1.0, help="seconds between two questions to the word list")
    b = sub.add_parser("build")
    b.add_argument("--from", dest="folder", help="a folder that holds Dutch.jsonl already, instead of streaming it")
    p = sub.add_parser("apply")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--show", type=int, default=0, help="name this many of the files left alone, with the reason")
    a = ap.parse_args()
    if a.step == "build":
        out, nouns, named = build(a.folder)
        print(f"{LANG}: {nouns:,} nouns, {named:,} of them with a diminutive -> {out}")
    elif a.step == "rarity" and a.part == "collect":
        print(f"{LANG}: {collect_rarity(tuple(filter(None, a.skip.split(',')))):,} diminutives -> {WORK / 'batches'}")
    elif a.step == "rarity" and a.part == "ask":
        model = a.model or {"first": "opus", "second": "sonnet", "third": current("astra")}[a.reader]
        batches, cost = ask(a.reader, model, a.effort, a.workers, through=ask_codex if a.through == "codex" else ask_claude)
        print(f"{a.reader}: {len(list((WORK / a.reader).glob('*.json')))} of {batches} batches answered; ${cost:.2f} at list price in this run")
    elif a.step == "rarity":
        counts = official_rarity(a.dry_run, pause=a.pause, every=a.all) if a.part == "official" else {"apply": apply_rarity, "settle": settle_rarity}[a.part](a.dry_run)
        for name, n in sorted(counts.items()):
            print(f"{LANG} {name}: {n:,}")
    else:
        counts, shown = run(a.dry_run, a.show)
        for name, n in sorted(counts.items(), key=lambda item: (item[0].startswith("  "), item[0])):
            print(f"{LANG} {name}: {n:,}")
        for headword, why in shown:
            print(f"  {LANG}/{headword}: {why}")
