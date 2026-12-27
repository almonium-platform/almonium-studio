"""What an entry says in free text, said in the entry's own language: one pass over what was written in English.

Until prompt v4.22 a writer was told to write five things in English whatever the language of the entry: the
grammar note, the note of a form, the clause that says when a way of saying the word is the one used ("context"),
why a word is confused with another ("why"), and the words that say what a word is said of where no kind fits. A
German entry so defined its word in German and explained its grammar in English, to a reader who may know none.
From v4.22 a writer writes them in the language of the entry, as it writes the definition (docs/LEXICON.md,
"Prompt v4.22"). This pass does the same for the entries written before: each piece that still reads as English
is given to a model with its word, the answer is read by a second model that says whether it says the same thing
in good words, and what the second one passes is written into the written entry itself. Nothing is kept beside
the entries, and the pass can be run again at any time: it asks only about what still reads as English.

  collect   every such piece of the entries of a language that is not plainly in that language (own()), with its word, into
            batches under the work folder
  ask       each batch to a model on the Claude plan (claude -p, no tools), the answers kept beside the batches
  check     each answered batch to a second model (codex), which sees the English and the answer and says for each
            piece whether the answer says the same and is right in the language
  apply     the answers the second model passed into the written files. An answer is refused where it drops a
            word, a form or a transcription the English cites, is longer than the schema allows, still reads as
            English, would be read by a rule as something else (the file must stand as written: in_place.shaped
            changes nothing), or would make the dictionary's check keep the entry out

Usage (from the studio repository root; ask and check are paid, on a plan):
  own_language.py collect [--langs de,fr,es,it,pt,nl,pl,ru,uk] [--limit N] [--after FOLDER]   (LEXICON_OWN_LANGUAGE_DIR names the work folder)
  own_language.py ask [--model opus] [--effort medium] [--workers 6] [--limit N]
  own_language.py check [--workers 6]
  own_language.py apply [--dry-run]
"""
import argparse, copy, json, os, re, subprocess, sys, time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wordfreq import zipf_frequency  # noqa: E402
import in_place  # noqa: E402
import ingest_v4  # noqa: E402
import note_pass  # noqa: E402
from current_models import current  # noqa: E402
from prompting import LANG_NAME  # noqa: E402

OUT = ingest_v4.OUT
WORK = Path(os.environ.get("LEXICON_OWN_LANGUAGE_DIR", Path.home() / ".cache/almonium-own-language"))
BATCH = 40
LANGS = "de,fr,es,it,pt,nl,pl,ru,uk"
# the most characters the schema allows of each kind (entry.schema.v4.json); a "why" has no limit there
LONGEST = {"note": 120, "form note": 80, "context": 80, "said of": 80}
# whose spelling a language's definitions follow: the first variety of each (prompting.VARIETIES)
STANDARD = {"de": "Germany", "fr": "France", "es": "Spain", "it": "Italy", "pt": "Brazil", "nl": "the Netherlands"}

SYSTEM = """You are given short pieces of text taken from entries of a learner's dictionary of {language}. The dictionary is monolingual: every entry defines its word in {language} and gives its example in {language}. These pieces alone were written in English. Say each of them in {language}, as a learner's dictionary printed in {language} words such a remark.

Each piece comes with its word, its part of speech and its kind:
- "note": a note on the word's grammar or use;
- "form note": a note on one form of the word, saying where that form is used ("about" is the form);
- "context": the clause that says when one way of pronouncing the word is the one used;
- "why": why a learner confuses the word with another word ("about" is the other word);
- "said of": what the word is said of, a noun phrase ("fruit", "a mistake").

Rules:
- Say exactly what the English says: add nothing, drop nothing, and keep its strength ("usually" stays usually, "often" stays often, "only" stays only). Do not correct it and do not explain it further.
- Keep it as short as the English: a clause, not a sentence; no capital letter at the start unless {language} writes that word with one; no full stop at the end. Several clauses stay several clauses, divided as they are (a semicolon stays a semicolon).
- At most {note} characters for a "note", {form} for a "form note", {context} for a "context", {said} for a "said of".
- Every word, form, ending, letter and transcription of {language} that the English cites stays exactly as it is written there, with the marks around it. A transcription between slashes is never changed.
- Where the English tells two words apart by an English translation ("der Graben (ditch) looks like das Grab (grave)"), say in a few plain {language} words what each one is; leave no English word and use no third language.
- Use the grammar terms a school grammar or a dictionary of {language} uses, and the short forms a dictionary of {language} uses for "somebody" and "something" where the English has sb and sth.
- A word of another language that is cited as a word (an English word a loanword comes from) stays as it is.
- A program divides a note into its clauses at "; ": write the semicolon as the English does, with no space before it, whatever the typography of {language}.
- Where a piece comes with "tried" and "fault", an earlier answer ("tried") was refused for that fault: answer again without it.
- Where {language} is spelled differently in different countries, spell as {standard} does.
- If a piece is already in {language}, return it as it is.
- If you cannot tell what a piece means, return null for it.

Return JSON only: {{"items": [{{"n": 1, "text": "..."}}, {{"n": 2, "text": null}}]}}"""

JUDGE = """You check a translation of short remarks taken from entries of a learner's dictionary of {language}. Each remark was written in English and has been said again in {language}, to stand in the entry beside a definition and an example that are in {language}. For each item you see the word, its part of speech, the kind of remark ("note": on the word's grammar or use; "form note": where one form is used; "context": when one way of pronouncing the word is the one used; "why": why the word is confused with the word named in "about"; "said of": what the word is said of), the English ("english") and the {language} ("answer").

Say "ok": true only when all of this holds:
- the answer says what the English says: nothing added, nothing dropped, the same strength (usually, often, only, never);
- it is correct, natural {language}, with the grammar terms a school grammar or a dictionary of {language} uses;
- every word, form, ending, letter and transcription of {language} the English cites stands in the answer exactly as cited;
- no English is left, except a word cited as an English word;
- where the English told two words apart by English translations, the answer tells them apart in {language} and tells them apart rightly.

Otherwise say "ok": false and in "fault" what is wrong, in a few words of English. Do not pass an answer because it is close: a program writes every answer you pass into the dictionary. Do not fail an answer for wording you would merely have chosen otherwise.

Return JSON only: {{"items": [{{"n": 1, "ok": true}}, {{"n": 2, "ok": false, "fault": "drops 'usually'"}}]}}"""

ANSWER = {"type": "object", "additionalProperties": False, "required": ["items"], "properties": {"items": {"type": "array", "items": {
    "type": "object", "additionalProperties": False, "required": ["n", "text"],
    "properties": {"n": {"type": "integer"}, "text": {"type": ["string", "null"]}}}}}}
VERDICT = {"type": "object", "additionalProperties": False, "required": ["items"], "properties": {"items": {"type": "array", "items": {
    "type": "object", "additionalProperties": False, "required": ["n", "ok", "fault"],
    "properties": {"n": {"type": "integer"}, "ok": {"type": "boolean"}, "fault": {"type": ["string", "null"]}}}}}}


def _leaning(text, lang):
    """(how many of a piece's words are common in English and far rarer in the entry's language, how many are the
    other way round or not plain English letters at all, how many words)."""
    words = re.findall(r"[^\W\d_]+", (text or "").casefold())
    english_words = sum(1 for word in words if word.isascii() and zipf_frequency(word, "en") >= 2.0
                        and zipf_frequency(word, "en") - zipf_frequency(word, lang) >= 1.0)
    own_words = sum(1 for word in words if not word.isascii() or zipf_frequency(word, lang) - zipf_frequency(word, "en") >= 1.0)
    return english_words, own_words, len(words)


def own(text, lang):
    """Whether a piece is plainly in the language of the entry already: it has a word of that language and no word
    of English. Anything less plain ("wind" in a German entry, "plural also Patres") is asked about, and the model
    returns it as it is where it is right."""
    english_words, own_words, _ = _leaning(text, lang)
    return own_words > 0 and english_words == 0


def english(text, lang):
    """Whether a piece still reads as English: a third or more of its words are English ones. An answer that
    does is not written."""
    english_words, _, words = _leaning(text, lang)
    return words > 0 and english_words * 3 >= words


def pieces(entry):
    """(path into the entry, kind, what it is about, text) for every piece of free text a reader is shown."""
    for li, lexeme in enumerate(entry.get("lexemes") or []):
        if not isinstance(lexeme, dict):
            continue
        base = ("lexemes", li)
        holders = [(base, lexeme, None)] + [(base + ("senses", si), sense, (sense.get("definition") or "")[:120])
                                             for si, sense in enumerate(lexeme.get("senses") or []) if isinstance(sense, dict)]
        for at, holder, about in holders:
            grammar = holder.get("grammar")
            if not isinstance(grammar, dict):
                continue
            homes = [(at + ("grammar",), grammar)] + [(at + ("grammar", "by_variety", variety), part)
                                                      for variety, part in (grammar.get("by_variety") or {}).items() if isinstance(part, dict)]
            for home, part in homes:
                if isinstance(part.get("note"), str):
                    yield home + ("note",), "note", about, part["note"]
                for ni, named in enumerate(part.get("said_of") or []):
                    for wi, word in enumerate((named.get("words") if isinstance(named, dict) else None) or []):
                        if isinstance(word, str):
                            yield home + ("said_of", ni, "words", wi), "said of", about, word
        for fi, form in enumerate(lexeme.get("forms") or []):
            if isinstance(form, dict) and isinstance(form.get("note"), str):
                yield base + ("forms", fi, "note"), "form note", form.get("form"), form["note"]
        for pi, said in enumerate(lexeme.get("pronunciations") or []):
            if isinstance(said, dict) and isinstance(said.get("context"), str):
                yield base + ("pronunciations", pi, "context"), "context", said.get("ipa") or said.get("reading"), said["context"]
        for ri, relation in enumerate(lexeme.get("relations") or []):
            if isinstance(relation, dict) and isinstance(relation.get("why"), str):
                yield base + ("relations", ri, "why"), "why", relation.get("lemma"), relation["why"]


def at(entry, path):
    """What stands at a path, or None."""
    node = entry
    for key in path:
        try:
            node = node[key]
        except (KeyError, IndexError, TypeError):
            return None
    return node


def refused_before(folder):
    """{(language, kind, text): (the answer, why it was not written)} of an earlier round under another work
    folder: what the second model faulted and what a guard refused, so that the next answer can avoid it."""
    global WORK
    here, WORK = WORK, Path(folder)
    try:
        return {(item["lang"], item["kind"], item["text"]): (answer, (verdict or {}).get("fault") or fault(item["lang"], item, answer))
                for item, answer, verdict in answers()
                if isinstance(answer, str) and (fault(item["lang"], item, answer) or (verdict is not None and not verdict.get("ok")))}
    finally:
        WORK = here


def collect(langs, limit=0, after=None):
    """Write the batches: every piece of the chosen written entries that is not plainly in the entry's language,
    once for each wording, with every place it stands ("short form" is the note of 1,374 Russian forms)."""
    (WORK / "batches").mkdir(parents=True, exist_ok=True)
    counts, tried = Counter(), refused_before(after) if after else {}
    for lang in langs:
        found = {}
        for headword, (entry, meta) in sorted(ingest_v4.load_raw(lang).items()):
            for path, kind, about, text in pieces(entry):
                counts[lang, "pieces"] += 1
                if own(text, lang):
                    counts[lang, "in the language already"] += 1
                    continue
                lexeme = entry["lexemes"][path[1]]
                item = found.setdefault((kind, text), {"kind": kind, "lemma": lexeme.get("lemma"), "pos": lexeme.get("pos"), "about": about,
                                                       "text": text, "places": []})
                item["places"].append([meta["writer"], headword, list(path)])
        items = list(found.values())
        for item in items:
            if len(item["places"]) > 1:
                item["about"] = None  # said of many words: what it is about is not one thing
            if (lang, item["kind"], item["text"]) in tried:
                item["tried"], item["fault"] = tried[lang, item["kind"], item["text"]]
        counts[lang, "places asked about"] = sum(len(item["places"]) for item in items)
        if limit:
            items = items[::max(1, len(items) // limit)][:limit]
        for start in range(0, len(items), BATCH):
            (WORK / "batches" / f"{lang}-{start // BATCH:04d}.json").write_text(
                json.dumps({"lang": lang, "items": items[start:start + BATCH]}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        counts[lang, "asked about"] = len(items)
    return counts


def shown(item, n, answer=None):
    row = {"n": n, "word": item["lemma"], "pos": item["pos"], "kind": item["kind"]}
    if item.get("about"):
        row["about"] = item["about"]
    if len(item.get("places") or []) > 1:
        row["word"] = f"{item['lemma']} (and {len(item['places']) - 1} other words: the same remark)"
    if answer is None:
        return {**row, "text": item["text"], **({"tried": item["tried"], "fault": item["fault"]} if item.get("tried") else {})}
    return {**row, "english": item["text"], "answer": answer}


def system(lang):
    return SYSTEM.format(language=LANG_NAME.get(lang, lang), standard=STANDARD.get(lang, "its dictionaries"), note=LONGEST["note"], form=LONGEST["form note"], context=LONGEST["context"],
                         said=LONGEST["said of"])


def question(batch):
    return "\n".join(["The pieces:", ""] + [json.dumps(shown(item, n), ensure_ascii=False) for n, item in enumerate(batch["items"], 1)])


def judged(batch, first):
    """The question to the second model: every piece the first one answered and changed."""
    said = {i.get("n"): i.get("text") for i in first.get("items", [])}
    rows = [json.dumps(shown(item, n, said[n]), ensure_ascii=False) for n, item in enumerate(batch["items"], 1)
            if isinstance(said.get(n), str) and said[n].strip() and said[n].strip() != item["text"].strip()]
    return "\n".join(["The items:", ""] + rows) if rows else None


def ask_claude(batch, model, effort):
    """(answer, usage) from the Claude plan, waiting out a plan's limit."""
    cmd = ["claude", "-p", question(batch), "--model", model, "--effort", effort, "--tools", "", "--system-prompt", system(batch["lang"]),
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
                return answer, {"cost_usd": res.get("total_cost_usd"), "output_tokens": (res.get("usage") or {}).get("output_tokens")}
        limited = re.search(r"limit|usage|quota", str(res.get("result") or ""), re.I)
        print(f"  {'limit' if limited else 'error'}: {str(res.get('result'))[:100]!r}; waiting", flush=True)
        time.sleep(600 if limited else 30)
    raise RuntimeError("no answer")


def ask_codex(batch, first, model=current("astra"), effort="medium"):
    """The second model's verdict on each answer of the first."""
    asked = judged(batch, first)
    if asked is None:
        return {"items": []}, {}
    schema = WORK / "verdict.schema.json"
    if not schema.exists() or schema.read_text(encoding="utf-8") != json.dumps(VERDICT):
        schema.write_text(json.dumps(VERDICT), encoding="utf-8")
    note_pass.EMPTY.mkdir(parents=True, exist_ok=True)
    cmd = [note_pass.CODEX, "exec", "-m", model, "--skip-git-repo-check", "--ephemeral", "--json", "--sandbox", "read-only", "-c", "mcp_servers={}",
           "-c", f"model_reasoning_effort={effort}", "--output-schema", str(schema), "-"]
    r = subprocess.run(cmd, input=JUDGE.format(language=LANG_NAME.get(batch["lang"], batch["lang"])) + "\n\nDo not search the web.\n\n" + asked,
                       capture_output=True, text=True, timeout=1500, cwd=note_pass.EMPTY)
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
            answer, usage = ask(name, batch)
        except Exception as e:  # one batch that fails does not end the run
            print(f"  {name}: {type(e).__name__}: {str(e)[:120]}", flush=True)
            return 0
        target.write_text(json.dumps({"answer": answer, "usage": usage}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"  {kind} {name}: {len(answer.get('items', []))} of {len(batch['items'])}, ${usage.get('cost_usd') or 0:.3f}", flush=True)
        return usage.get("cost_usd") or 0

    with ThreadPoolExecutor(workers) as pool:
        return sum(pool.map(one, names))


WORD = r"[^\W\d_]+(?:[-'’][^\W\d_]+)*"


def cited(text):
    """What a piece cites that its answer must still hold: transcriptions, and every word that is not plain
    English letters (a word of the entry's language with its accents, or in its own script)."""
    held = set(re.findall(r"/[^/\s][^/]*/", text))
    held.update(word for word in re.findall(WORD, text) if not word.isascii())
    return held


def fault(lang, item, answer):
    """Why an answer is not written, or None."""
    if not isinstance(answer, str) or not answer.strip():
        return "no answer"
    answer = answer.strip()
    if "\n" in answer:
        return "more than one line"
    if len(answer) > LONGEST.get(item["kind"], 400):
        return "longer than the schema allows"
    words = {word.casefold() for word in re.findall(WORD, answer)}
    if any((word not in answer) if word.startswith("/") else (word.casefold() not in words) for word in cited(item["text"])):
        return "drops what the English cites"
    if english(answer, lang):
        return "still reads as English"
    return None


def answers():
    """(item, answer, the second model's verdict or None) for every piece the first model answered."""
    for path in sorted((WORK / "first").glob("*.json")):
        batch = json.loads((WORK / "batches" / path.name).read_text(encoding="utf-8"))
        said = {i.get("n"): i.get("text") for i in json.loads(path.read_text(encoding="utf-8"))["answer"].get("items", [])}
        second = WORK / "second" / path.name
        verdicts = {i.get("n"): i for i in json.loads(second.read_text(encoding="utf-8"))["answer"].get("items", [])} if second.exists() else None
        for n, item in enumerate(batch["items"], 1):
            yield {**item, "lang": batch["lang"]}, said.get(n), None if verdicts is None else verdicts.get(n)


def put(entry, path, text):
    node = entry
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = text


def apply(dry_run=False):
    """Write the answers the second model passed into the written files. Says what was done."""
    counts, files = Counter(), {}
    for item, answer, verdict in answers():
        lang = item["lang"]
        if isinstance(answer, str):
            answer = re.sub(r"\s+;\s*", "; ", answer.strip())  # the clauses of a note are divided at "; "
        if isinstance(answer, str) and answer.strip() == item["text"].strip():
            counts["already in the language, the first model says"] += 1
            continue
        why = fault(lang, item, answer)
        if why:
            counts[f"refused: {why}"] += 1
            continue
        if verdict is None:
            counts["not read by the second model"] += 1
            continue
        if not verdict.get("ok"):
            counts["the second model finds a fault"] += 1
            continue
        for writer, headword, where in item["places"]:
            path = OUT / writer / lang / f"{headword}.json"
            if path not in files:
                files[path] = (lang, json.loads(path.read_text(encoding="utf-8")))
            entry = files[path][1]
            if at(entry, where) != item["text"]:
                counts["not in the entry any more"] += 1
                continue
            trial = copy.deepcopy(entry)
            put(trial, where, answer.strip())
            try:
                stands = in_place.shaped(lang, trial)[0] == trial or in_place.shaped(lang, entry)[0] != entry
            except Exception:
                stands = False
            if not stands:
                counts["refused: a rule would read the answer as something else"] += 1
                continue
            files[path] = (lang, trial)
            counts[f"  {item['kind']}"] += 1
            counts["pieces said in the entry's language"] += 1
    changed = 0
    for path, (lang, entry) in files.items():
        text = json.dumps(entry, ensure_ascii=False, indent=1) + "\n"
        before = path.read_text(encoding="utf-8")
        if text == before:
            continue
        if not note_pass.healthy(lang, path, entry) and note_pass.healthy(lang, path, json.loads(before)):
            counts["files left as they were: the dictionary's check would keep the entry out"] += 1
            continue
        changed += 1
        if not dry_run:
            path.write_text(text, encoding="utf-8")
    counts["files changed" if not dry_run else "files that would change"] = changed
    return counts


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["collect", "ask", "check", "apply"])
    ap.add_argument("--langs", default=LANGS)
    ap.add_argument("--model", default="opus")
    ap.add_argument("--effort", default="medium")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--limit", type=int, default=0, help="collect: the most pieces of a language, spread over it; ask: the most batches of this run")
    ap.add_argument("--after", help="collect: the work folder of an earlier round; a piece refused there is asked again with what was wrong")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    if a.step == "collect":
        for (lang, what), n in sorted(collect(a.langs.split(","), a.limit, a.after).items()):
            print(f"{lang} {what}: {n}")
    elif a.step == "ask":
        names = sorted(p.name for p in (WORK / "batches").glob("*.json") if not (WORK / "first" / p.name).exists())
        names = names[:a.limit] if a.limit else names
        cost = run("first", lambda name, batch: ask_claude(batch, a.model, a.effort), names, a.workers)
        print(f"asked {len(names)} batches, ${cost:.2f} of plan usage as the CLI counts it")
    elif a.step == "check":
        names = sorted(p.name for p in (WORK / "first").glob("*.json"))
        run("second", lambda name, batch: ask_codex(batch, json.loads((WORK / "first" / name).read_text(encoding="utf-8"))["answer"]), names, a.workers)
        said = Counter("no verdict" if verdict is None else "passed" if verdict.get("ok") else "a fault" for _, _, verdict in answers())
        for what, n in said.most_common():
            print(f"{what}: {n}")
    else:
        for what, n in apply(dry_run=a.dry_run).items():
            print(f"{what}: {n}")
