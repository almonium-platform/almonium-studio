"""The notes on forms that say what a feature says, read into the feature: one pass of two models.

Since prompt v4.29 a form also has a register of its own (Style: разг., книжн., устар., pot., przest., spreektaal),
and a Dutch noun of measure says in its grammar that it stays singular after a number (after_number): the pass
reads those too, of the Dutch entries as well, and from notes that are in the entry's own language now.

A form may carry a note where its features cannot say where it is used. In the Polish, Russian and Ukrainian
entries a few such notes stood on thousands of forms, in English and in a dozen wordings each: "only of groups
that include men" on the masculine personal plural of every Polish adjective and past tense, "short form, used as
a predicate" on every Russian short adjective, "after в and на" on a second locative. The dictionaries of those
languages have a mark for each (mos and nmos; кратк. ф.; местн.; разд.; счётн. ф.; з прийм.), and since prompt
v4.23 the schema has a value for each (docs/LEXICON.md, "Prompt v4.23"). This pass writes the value into the
forms written before, and takes the words out of the note.

  collect   every wording of a form's note in the entries of a language, once, with every form it stands on and
            three of them as examples
  ask       each batch to a model on the Claude plan
  check     the same batches to a second model that does not see the first one's answers (codex)
  apply     where the two give the same features and the same frequency, they are written into every form that
            carries the wording and can take them (a plural for Vir and Nvir, a locative for Loc2, a genitive for
            Par), and the note keeps what both say is left; where their leftovers differ the note stays whole
            beside the features. A file a rule would then read otherwise, or the dictionary's check would keep
            out, is left as it was

Usage (from the studio repository root; ask and check are paid, on a plan):
  form_note_pass.py collect [--langs pl,ru,uk]      (LEXICON_FORM_NOTE_PASS_DIR names the work folder)
  form_note_pass.py ask [--model opus] [--effort medium] [--workers 6]
  form_note_pass.py check [--workers 6]
  form_note_pass.py apply [--dry-run]
  form_note_pass.py reformed [--dry-run]            (a rule, no model: Ukrainian forms the 2019 orthography allows)
"""
import argparse, json, os, re, subprocess, sys, time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import in_place  # noqa: E402
import ingest_v4  # noqa: E402
import note_pass  # noqa: E402
from current_models import current  # noqa: E402
from prompting import LANG_NAME  # noqa: E402

OUT = ingest_v4.OUT
WORK = Path(os.environ.get("LEXICON_FORM_NOTE_PASS_DIR", Path.home() / ".cache/almonium-form-note-pass"))
BATCH = 40
# the feature and the values a note may be read into, and what the form must say already for each
STYLES = ("Coll", "Form", "Arch", "Vrnc", "Nstd")
VALUES = {"Gender": ("Vir", "Nvir"), "Variant": ("Short",), "Case": ("Loc2", "Par", "Voc"), "Number": ("Count",), "PrepCase": ("Pre", "Npr"),
          "Style": STYLES}
LANGUAGES = {"Vir": ("pl",), "Nvir": ("pl",), "Loc2": ("ru",), "Par": ("ru", "uk"), "Short": ("ru", "uk", "pl"), "Count": ("ru", "uk", "pl", "nl"),
             "Voc": ("ru", "uk", "pl"), "Pre": ("ru", "uk", "pl"), "Npr": ("ru", "uk", "pl"), **{style: ("ru", "uk", "pl", "nl") for style in STYLES}}
FREQUENCIES = ("mainly", "often", "sometimes")
SHORT = re.compile(r"(?:^|[\s(])[^\W\d_]{1,2}\.$")  # what is left of a note ends in an abbreviation of one or two letters

SYSTEM = """You read notes that stand on single inflected forms in the entries of a learner's dictionary of Polish, Russian, Ukrainian or Dutch. A note is in the language of its entry; a few are still in English. A form has features (Number, Case, Gender and so on); the note says where the form is used when the features could not say it. Some notes say what a feature can now say. For each note, give the features that say what it says, how often the form is the one used if the note says that, and what is left of the note that neither says. A program writes your answer into every form that carries the note, so a feature you give wrongly becomes a wrong fact about thousands of forms: when in doubt, give nothing and return the whole note as "rest".

The features and their values:
- Gender=Vir: Polish only. The masculine personal plural (męskoosobowy, mos): the plural form used of men and of groups that include a man, or with nouns for them ("only of groups that include men", "with nouns for men or mixed groups", "masculine personal plural", "with masculine personal subjects").
- Gender=Nvir: Polish only. The other plural (niemęskoosobowy, nmos): used of everything else ("for groups that do not include a man", "with all other plural nouns", "for women, children, animals and things", "with all subjects that are not masculine personal").
- Variant=Short: the short form of an adjective or a participle (кратк. ф., коротка форма). A short form stands only as the predicate, so "used as a predicate", "used as the predicate" and "only as a predicate" say nothing more and are not left in "rest".
- Case=Loc2: Russian only. The second locative (местн., П2), used after в or на of a place or a time: в лесу, на мосту ("after в and на", "after в", "after на"). Which of the two prepositions it follows is worth keeping: leave "after в", "after на" or "after в and на" in "rest".
- Case=Par: Russian and Ukrainian. The second genitive, of an amount (разд., Р2): чаю, народу ("for an amount of it, beside the ordinary genitive").
- Number=Count: the form used after numerals (счётн. ф.): два часа́, два, три, чотири ("after numbers", "usual after numbers", "after the numerals two, three and four", "после числительных два, три, четыре", "na een getal", "na een telwoord"). In Dutch it is the form a noun of measure, time or money has after a number where the plural would be expected: twee ampère, tien gulden. Keep in "rest" which numerals, if the note names them, and anything else it adds ("voor een geldbedrag").
- Case=Voc: a form of address ("short form of address", "said when calling someone"). A remark on register stays in "rest" ("in casual speech").
- PrepCase=Pre: the form of a pronoun used after a preposition (з прийм.): до нього, do niego ("after a preposition", "with a preposition").
- PrepCase=Npr: the form of a pronoun used without a preposition (без прийм.): його, jego ("without a preposition", "not after a preposition").
- Style: the register of this one form, where the note states it. One value: Coll, a colloquial or spoken form (разг., "разговорное", "в разговорной речи", "в устной речи", "розмовне", pot., "w mowie potocznej", "spreektaal", "informeel"); Form, a bookish, literary, elevated or official form (книжн., высок., офиц., książk., "forma książkowa", "formeel", "schrijftaal"); Arch, a dated or obsolete form (устар., заст., przest., daw., "verouderd"); Vrnc, a form the note calls dialect, without naming the place (диал., обл., gw.); Nstd, a form the standard language rejects (прост., "просторечное", "niepoprawne", "niet standaard"). "mainly" or "chiefly" before the register is still that register ("в основном в разговорной речи" is Coll). The words that state the register are not left in "rest". No Style where the note gives two registers ("в старых или возвышенных текстах"), an attitude (contemptuous, humorous, "pogardliwe"), a region or place that is named ("w południowej Polsce"), the speech of a trade or a field of knowledge, a comparison with another form ("informeler", "more formal than the other"), or only "also" or "sometimes" in that register.

"frequency": how often this form is the one used beside another form of the same features: "mainly" (the usual one), "often", "sometimes" ("less common variant", "rare", "rarely used", "less common", "реже", "рідше", "rzadsza", "zeldzaam", "minder gebruikelijk"). Give it only where the note says how common the form is, and null otherwise. A register ("informal variant", "in poetry") is not a frequency and stays in "rest".

"rest": the words of the note that no feature and no frequency says, taken from the note as they stand, with nothing reworded; an empty string when nothing is left.

Each note comes with up to three of the forms it stands on, with the word, its part of speech and the features the form has now. Use them to check your reading: a note that reads like a feature but stands on forms that cannot have it (Gender=Vir on a singular, Case=Loc2 on a form that is not a locative) gets no feature.

Return JSON only: {"items": [{"n": 1, "features": [{"key": "Gender", "value": "Vir"}], "frequency": null, "rest": ""}]}"""

ANSWER = {"type": "object", "additionalProperties": False, "required": ["items"], "properties": {"items": {"type": "array", "items": {
    "type": "object", "additionalProperties": False, "required": ["n", "features", "frequency", "rest"], "properties": {
        "n": {"type": "integer"},
        "features": {"type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["key", "value"], "properties": {
            "key": {"type": "string", "enum": sorted(VALUES)}, "value": {"type": "string", "enum": sorted(v for values in VALUES.values() for v in values)}}}},
        "frequency": {"type": ["string", "null"], "enum": [*FREQUENCIES, None]},
        "rest": {"type": "string"}}}}}}


def collect(langs):
    """Write the batches: every wording of a form's note, once, with the forms that carry it."""
    (WORK / "batches").mkdir(parents=True, exist_ok=True)
    counts = Counter()
    for lang in langs:
        found = {}
        for headword, (entry, meta) in sorted(ingest_v4.load_raw(lang).items()):
            for li, lexeme in enumerate(entry.get("lexemes") or []):
                for fi, form in enumerate((lexeme.get("forms") if isinstance(lexeme, dict) else None) or []):
                    if isinstance(form, dict) and isinstance(form.get("note"), str) and form["note"].strip():
                        item = found.setdefault(form["note"], {"note": form["note"], "examples": [], "places": []})
                        item["places"].append([meta["writer"], headword, li, fi])
                        if len(item["examples"]) < 3:
                            item["examples"].append({"word": lexeme.get("lemma"), "pos": lexeme.get("pos"), "form": form.get("form"),
                                                     "features": form.get("features") or {}})
        items = sorted(found.values(), key=lambda item: -len(item["places"]))
        for start in range(0, len(items), BATCH):
            (WORK / "batches" / f"{lang}-{start // BATCH:04d}.json").write_text(
                json.dumps({"lang": lang, "items": items[start:start + BATCH]}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        counts[lang, "wordings"], counts[lang, "forms"] = len(items), sum(len(item["places"]) for item in items)
    return counts


def question(batch):
    lines = [f"The forms are {LANG_NAME.get(batch['lang'], batch['lang'])}. The notes:", ""]
    for n, item in enumerate(batch["items"], 1):
        lines.append(json.dumps({"n": n, "note": item["note"], "stands on": len(item["places"]), "examples": item["examples"]}, ensure_ascii=False))
    return "\n".join(lines)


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


def ask_codex(batch, model=current("astra"), effort="medium"):
    """The same question to the second model, which sees none of the first one's answers."""
    schema = WORK / "answer.schema.json"
    if not schema.exists() or schema.read_text(encoding="utf-8") != json.dumps(ANSWER):
        schema.write_text(json.dumps(ANSWER), encoding="utf-8")
    note_pass.EMPTY.mkdir(parents=True, exist_ok=True)
    cmd = [note_pass.CODEX, "exec", "-m", model, "--skip-git-repo-check", "--ephemeral", "--json", "--sandbox", "read-only", "-c", "mcp_servers={}",
           "-c", f"model_reasoning_effort={effort}", "--output-schema", str(schema), "-"]
    r = subprocess.run(cmd, input=SYSTEM + "\n\nDo not search the web: answer from the notes.\n\n" + question(batch), capture_output=True, text=True,
                       timeout=1500, cwd=note_pass.EMPTY)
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


def run(kind, ask, names, workers):
    """Ask every named batch that has no answer of this kind yet. The answers are files, so a run can be stopped."""
    (WORK / kind).mkdir(parents=True, exist_ok=True)

    def one(name):
        target = WORK / kind / name
        if target.exists():
            return 0
        batch = json.loads((WORK / "batches" / name).read_text(encoding="utf-8"))
        try:
            answer, usage = ask(batch)
        except Exception as e:  # one batch that fails does not end the run
            print(f"  {name}: {type(e).__name__}: {str(e)[:120]}", flush=True)
            return 0
        target.write_text(json.dumps({"answer": answer, "usage": usage}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"  {kind} {name}: {sum(bool(i.get('features') or i.get('frequency')) for i in answer.get('items', []))} of {len(batch['items'])} "
              f"with a feature, ${usage.get('cost_usd') or 0:.3f}", flush=True)
        return usage.get("cost_usd") or 0

    with ThreadPoolExecutor(workers) as pool:
        return sum(pool.map(one, names))


def read(lang, note, said):
    """(features as {key: value}, frequency, rest) of one answer, or None when it says what cannot be: a value the
    key does not take or the language does not have, a key given twice, a rest that is not the note's own words."""
    features = {}
    for field in said.get("features") or []:
        key, value = field.get("key"), field.get("value")
        if value not in VALUES.get(key, ()) or lang not in LANGUAGES[value] or key in features:
            return None
        features[key] = value
    frequency, rest = said.get("frequency"), (said.get("rest") or "").strip()
    if not SHORT.search(rest):  # "мн. ч.", "w lp." end in an abbreviation, whose stop is part of it
        rest = rest.rstrip(".").strip()
    if frequency not in (*FREQUENCIES, None) or (rest and not note_pass.own_words(rest, note)):
        return None
    if not features and not frequency:
        return {}, None, note
    return features, frequency, rest


def takes(lexeme, form, key, value):
    """Whether a form can have the feature: what it says already must allow it."""
    has = form.get("features") or {}
    if key in has and has[key] == value:
        return True
    if value in ("Vir", "Nvir") and lexeme.get("pos") == "NUM" and "Number" not in has:
        # a numeral's forms have no number: dwóch, czterdziestu are the form for men, and a form that names no gender
        # (pięć, tyle) is the other one. dwa and dwie say which gender they go with, and keep saying it
        return has.get("Gender") in ((None, "Masc") if value == "Vir" else (None,))
    if value in ("Vir", "Nvir"):
        return "Plur" in str(has.get("Number") or "").split(",") and (value == "Nvir" or has.get("Gender") in (None, "Masc"))
    if value == "Short":
        return lexeme.get("pos") in ("ADJ", "VERB", "DET", "PRON", "NUM") and "Variant" not in has
    if value == "Loc2":
        return has.get("Case") == "Loc"
    if value == "Par":
        return has.get("Case") == "Gen"
    if value == "Voc":
        return has.get("Case") in (None, "Voc", "Nom")
    if value == "Count":
        return lexeme.get("pos") in ("NOUN", "ADJ", "NUM", "PROPN")
    if key == "Style":
        return "Style" not in has  # a form has one register
    return lexeme.get("pos") in ("PRON", "DET") and "PrepCase" not in has  # Pre, Npr


def stays_singular(lexeme, form):
    """A Dutch noun whose form after a number is the singular itself (twee ampère) says so in its grammar, as prompt
    v4.29 has a writer say it: after_number Sing, of the word or of the senses the form is of. False where it cannot."""
    senses = lexeme.get("senses") or []
    try:
        holders = [senses[n - 1] for n in form.get("senses") or []] or [lexeme]
    except (IndexError, TypeError):
        return False
    if any({**(lexeme.get("grammar") or {}), **(holder.get("grammar") or {})}.get("number") == "Plur" for holder in holders):
        return False
    for holder in holders:
        if "after_number" not in (lexeme.get("grammar") or {}):
            holder.setdefault("grammar", {})["after_number"] = "Sing"
    return True


def mend(lexeme, form, features, frequency, rest, lang=None):
    """Write one reading into one form. False, and nothing changed, where the form cannot take it. A form that has
    nothing left to say (the singular of a Dutch noun, listed for what the grammar now says) is marked "gone" for
    the caller to take out: the places of the other forms are counted from the list as it was."""
    if any(not takes(lexeme, form, key, value) for key, value in features.items()) or (frequency and form.get("frequency") not in (None, frequency)):
        return False
    if lang == "nl" and features.get("Number") == "Count" and lexeme.get("pos") == "NOUN" and form.get("form") == lexeme.get("lemma"):
        if not stays_singular(lexeme, form):
            return False
        if not rest and not frequency:
            form["gone"] = True
            return True
    form["features"] = {**(form.get("features") or {}), **features}
    if frequency:
        form["frequency"] = frequency
    if rest:
        form["note"] = rest
    else:
        form.pop("note", None)
    return True


# a note that says the form is one the orthography of 2019 allows: the feature says it since 25 December 2026
REFORM = re.compile(r"2019|новою редакцією правопису")


def reformed(lang, form):
    """Read "allowed by the orthography of 2019" off a Ukrainian form's note into Reformed=Yes, by rule: the clause
    that names the reform goes, and the note with it when it said nothing else. Whether anything changed."""
    note = form.get("note") if isinstance(form, dict) else None
    if lang != "uk" or not isinstance(note, str) or not REFORM.search(note):
        return False
    kept = [clause.strip() for clause in note.split(";") if clause.strip() and not REFORM.search(clause)]
    form["features"] = {**(form.get("features") or {}), "Reformed": "Yes"}
    if kept:
        form["note"] = "; ".join(kept)
    else:
        del form["note"]
    return True


def apply_reformed(langs=("uk",), dry_run=False):
    """Write the rule into the written files. No model is asked. Says what was done."""
    counts = Counter()
    for lang in langs:
        for headword, (entry, meta) in sorted(ingest_v4.load_raw(lang).items()):
            path = OUT / meta["writer"] / lang / f"{headword}.json"
            before = path.read_text(encoding="utf-8")
            entry = json.loads(before)
            done = sum(reformed(lang, form) for lexeme in entry.get("lexemes") or [] if isinstance(lexeme, dict) for form in lexeme.get("forms") or [])
            if not done:
                continue
            old = json.loads(before)
            try:
                stands = in_place.shaped(lang, entry)[0] == entry or in_place.shaped(lang, old)[0] != old
            except Exception:
                stands = False
            if not stands or (not note_pass.healthy(lang, path, entry) and note_pass.healthy(lang, path, old)):
                counts["left as it was: a rule or the dictionary's check would not take the entry"] += done
                continue
            counts["forms marked as the reform's"] += done
            counts["files changed" if not dry_run else "files that would change"] += 1
            if not dry_run:
                path.write_text(json.dumps(entry, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return counts


# what a note cannot begin with: the words left over lean on the ones the feature took
JOINING = ("and", "or", "but", "which", "that", "who", "и", "или", "но", "і", "та", "або", "але", "i", "oraz", "lub", "albo", "ale", "en", "of", "maar",
           "który", "która", "które", "которые", "который", "які", "який", "die", "dat", "than", "niż", "чем", "ніж", "dan")


def answers(kind):
    """{(batch name, n): (language, item, the reading or None)} for every answered note."""
    got = {}
    for path in sorted((WORK / kind).glob("*.json")):
        batch = json.loads((WORK / "batches" / path.name).read_text(encoding="utf-8"))
        said = {i.get("n"): i for i in json.loads(path.read_text(encoding="utf-8"))["answer"].get("items", [])}
        for n, item in enumerate(batch["items"], 1):
            if n in said:
                got[path.name, n] = (batch["lang"], item, read(batch["lang"], item["note"], said[n]))
    return got


def apply(dry_run=False):
    """Write what both models read the same into the written files. Says what was done."""
    first, second = answers("first"), answers("second")
    counts, files, forms, loaded = Counter(), {}, Counter(), {}
    for at, (lang, item, got) in first.items():
        places = len(item["places"])
        if got is None:
            counts["an answer the features do not allow"] += places
            continue
        features, frequency, rest = got
        if not features and not frequency:
            counts["no feature"] += places
            continue
        other = second.get(at, (None, None, None))[2]
        if not other or (other[0], other[1]) != (features, frequency):
            counts["the second model reads it otherwise" if at in second else "not read by the second model"] += places
            continue
        if other[2] != rest:
            rest = item["note"]  # the two leave different words: the note stays whole beside the features
            counts["the two leave different words: the note stays whole"] += places
        elif rest.split(" ", 1)[0].lower() in JOINING or (rest and " " not in rest and item["note"].startswith(rest) and rest != item["note"]):
            rest = item["note"]  # "which stand in the genitive", "and words of quantity", "mostly": half a sentence is no note
            counts["what is left does not stand alone: the note stays whole"] += places
        for writer, headword, li, fi in item["places"]:
            path = OUT / writer / lang / f"{headword}.json"
            if path not in files:
                loaded[path] = path.read_text(encoding="utf-8")
                files[path] = (lang, json.loads(loaded[path]))
            entry = files[path][1]
            try:
                lexeme = entry["lexemes"][li]
                form = lexeme["forms"][fi]
            except (KeyError, IndexError, TypeError):
                form = None
            if not isinstance(form, dict) or form.get("note") != item["note"]:
                counts["not on the form any more"] += 1
                continue
            if not mend(lexeme, form, features, frequency, rest, lang):
                counts["refused: the form cannot take it"] += 1
                continue
            forms[path] += 1
            for key, value in features.items():
                counts[f"  {key}={value}"] += 1
            if frequency:
                counts[f"  frequency {frequency}"] += 1
    changed = 0
    for path, (lang, entry) in files.items():
        for lexeme in entry.get("lexemes") or []:
            if any(isinstance(form, dict) and form.get("gone") for form in lexeme.get("forms") or []):
                lexeme["forms"] = [form for form in lexeme["forms"] if not (isinstance(form, dict) and form.get("gone"))]
                if not lexeme["forms"]:
                    del lexeme["forms"]
        text = json.dumps(entry, ensure_ascii=False, indent=1) + "\n"
        before = path.read_text(encoding="utf-8")
        if text == before:
            continue
        if before != loaded[path]:
            counts["left as it was: the file was written by someone else meanwhile"] += forms[path]
            continue
        old = json.loads(before)
        try:
            stands = in_place.shaped(lang, entry)[0] == entry or in_place.shaped(lang, old)[0] != old
        except Exception:
            stands = False
        if not stands or (not note_pass.healthy(lang, path, entry) and note_pass.healthy(lang, path, old)):
            counts["left as it was: a rule or the dictionary's check would not take the entry"] += forms[path]
            continue
        changed += 1
        counts["forms given a feature"] += forms[path]
        if not dry_run:
            path.write_text(text, encoding="utf-8")
    counts["files changed" if not dry_run else "files that would change"] = changed
    return counts


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["collect", "ask", "check", "apply", "reformed"])
    ap.add_argument("--langs", default="pl,ru,uk,nl")
    ap.add_argument("--model", default="opus")
    ap.add_argument("--effort", default="medium")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    if a.step == "collect":
        for (lang, what), n in sorted(collect(a.langs.split(",")).items()):
            print(f"{lang} {what}: {n}")
    elif a.step == "ask":
        names = sorted(p.name for p in (WORK / "batches").glob("*.json"))
        cost = run("first", lambda batch: ask_claude(batch, a.model, a.effort), names, a.workers)
        print(f"asked {len(names)} batches, ${cost:.2f} of plan usage as the CLI counts it")
    elif a.step == "check":
        run("second", ask_codex, sorted(p.name for p in (WORK / "first").glob("*.json")), a.workers)
        first, second = answers("first"), answers("second")
        agree = Counter("not read" if at not in second else "the same" if second[at][2] is not None and got is not None
                        and second[at][2][:2] == got[:2] else "different" for at, (_, _, got) in first.items())
        for what, n in agree.most_common():
            print(f"{what}: {n}")
    elif a.step == "reformed":
        for what, n in apply_reformed(dry_run=a.dry_run).items():
            print(f"{what}: {n}")
    else:
        for what, n in apply(dry_run=a.dry_run).items():
            print(f"{what}: {n}")
