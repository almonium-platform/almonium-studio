"""Write entries through the Claude Code CLI on the owner's subscription instead of the API.

Each entry is one request to the studio's AI gateway (review_v4.ask_gateway, its `manage.py ask`): the
writer names the model and the effort, and the gateway chooses the account, a plan signed in on this machine
or an API key the owner added, by the switches, order and limits on its dashboard. So a provider switched off
there stops the writers too, and a writer is tied to no account. The call itself is still one `claude -p`: a
fresh headless session with no tools and the same system prompt as the bake-off.

LEXICON_DIRECT=1 calls the CLI here instead, on this shell's own login, as every writer did until 3 December
2026: for a machine without the processor, or a model its gateway does not price. --pause-session and
--stop-week pace only such a run; through the gateway the dashboard's limits of each account do.

The subscription may be used this way only through the claude CLI itself, not through the Agent
SDK or another harness.

Output: out/cc-<model>/<lang>/<headword>.json and .meta.json, the same layout as the bake-off,
so score.py and judge.py read it unchanged.

A long run paces itself by the plan's own meters, read from the CLI's /usage screen: it waits
while the five-hour session is nearly used up, so the owner's other sessions are not locked
out, and stops for good at a share of the week.

Before any call, lemma_gate.py asks the Wiktionary index whether the headword is a lemma at all;
an inflected form ("festlichen") is not written, and its lemma is recorded under out/gate/.

Usage: claude_code_writer.py [--model opus] [--effort high] [--langs en,de,uk] [--limit N] [--workers 2]
           [--headwords NAME] [--pause-session 70] [--stop-week 0] [--no-gate] [--stop-file PATH]
       (run from the studio repository root; --headwords NAME reads headwords/NAME-<lang>.json;
        build the index once with lemma_index.py)
"""
import argparse, hashlib, json, os, re, subprocess, sys, threading, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, "lexicon")
import entry_file
import lemma_gate
import repair_v4
import review_v4
from prompting import HERE, PILOT_LANGUAGES, PROMPT_VERSION, TARGET_LANGUAGES, SCHEMA_VERSION, WRITER_SUFFIX, require_pilot_folder, NAME_LISTS, list_path, list_prompt, list_rows, since_v4, spoken_for, user_prompt, writer_schema

OUT = Path(os.environ.get("LEXICON_OUT") or HERE / "out")
GATE = True  # --no-gate turns off the Wiktionary check that keeps inflected forms from being written
EMPTY = Path(os.environ.get("LEXICON_WRITER_EMPTY_DIR", "/tmp/claude-1000/lexicon-writer-empty"))
EMPTY.mkdir(parents=True, exist_ok=True)
# the CLI's words for a plan's 5-hour or weekly wall (also "rate limit", "usage limit")
PLAN_LIMIT = re.compile(r"limit|usage|quota", re.I)
# the CLI's validator takes draft-07 shapes: no $schema keyword, definitions instead of $defs
_schema = writer_schema()  # without the identifiers, which ingest sets
_schema.pop("$schema", None)
_schema["definitions"] = _schema.pop("$defs")
SCHEMA = json.dumps(_schema).replace("#/$defs/", "#/definitions/")
GATEWAY_SCHEMA = writer_schema()  # the gateway takes the schema as written and fits it to the CLI itself
DIRECT = bool(os.environ.get("LEXICON_DIRECT"))
UNUSABLE = re.compile(r"does not fit the schema|no structured output|not JSON", re.I)  # the gateway's words for an answer that is no entry


_gate, _checked, _stopped = threading.Lock(), 0.0, False
STOP_FILE = ""  # --stop-file: once it exists the calls in flight are finished and no other is made
EVIDENCE = False  # --evidence: Wiktionary's record of the word is shown in the request (wiktionary.py)
TRIAL_FOLDER = ""  # --out: write under out/<name>/ and not among the dictionary's entries
# answer_wanted.py sets it: a reader is waiting for this word, so the call goes to the gateway's live line and a
# call that is held or fails is not waited out here (the dictionary service hands the word out again)
LIVE = False


def stopping():
    return bool(STOP_FILE) and Path(STOP_FILE).exists()


def rest(seconds):
    """Waits; False as soon as the stop file appears, so a run held at a plan's wall can be ended without a kill."""
    until = time.time() + seconds
    while time.time() < until:
        if stopping():
            return False
        time.sleep(min(10, max(0.0, until - time.time())))
    return True


def meters():
    """Percent used of the five-hour session and of the week, as /usage shows them. No tokens."""
    r = subprocess.run(["claude", "-p", "--output-format", "json", "--no-session-persistence", "--strict-mcp-config",
                        "--mcp-config", "{\"mcpServers\": {}}"], input="/usage", capture_output=True, text=True, timeout=120, cwd=EMPTY)
    screen = json.loads(r.stdout)["result"]
    used = lambda label: int(m.group(1)) if (m := re.search(label + r": (\d+)% used", screen)) else None
    return used("Current session"), used(r"Current week \(all models\)")


def allowed(pause_session, stop_week):
    """False once the week's share is reached. Waits, holding every worker, while the session is nearly used up."""
    global _checked, _stopped
    with _gate:
        if _stopped:
            return False
        if time.time() - _checked < 180:
            return True
        while True:
            try:
                session, week = meters()
            except Exception:
                session = week = None  # a meter that cannot be read does not stop the run
            _checked = time.time()
            if stop_week and week is not None and week >= stop_week:
                print(f"stopping: {week}% of the week is used", flush=True)
                _stopped = True
                return False
            if session is not None and session >= pause_session:
                print(f"waiting: {session}% of the session is used", flush=True)
                time.sleep(300)
                continue
            return True


def through_gateway(model, effort, lang, system, row, prompt, d, f, about_evidence, covered, retries=0):
    """The word's one call, on whichever account the gateway opens for it. A held call (a provider switched off, an
    account paused or at its limit, the owner's monthly cap) is waited out and counts nothing against the word; any
    other failure is tried for a day, then left for the next run, with no file written."""
    while True:
        t0 = time.time()
        try:
            entry, usage = review_v4.ask_gateway(f"claude:{model}:{effort}", prompt, system, GATEWAY_SCHEMA, purpose="lexicon_entry", prompt_cache=True, live=LIVE)
            break
        except review_v4.Wall as held:
            if LIVE:
                raise
            print(f"held at {row['headword']} ({str(held)[:100]!r}); waiting ten minutes", flush=True)
        except RuntimeError as broken:
            if UNUSABLE.search(str(broken)):  # paid and not an entry: asking again at once would buy the same; the next run asks
                print(f"cc-{model}{WRITER_SUFFIX} {lang} {row['headword']:22} unusable answer ({str(broken)[:100]!r})", flush=True)
                return "error"
            if LIVE:
                raise
            retries += 1
            if retries > 144:
                print(f"giving up for this run at {row['headword']}: {str(broken)[:120]!r}", flush=True)
                return "error"
            print(f"error at {row['headword']} ({str(broken)[:100]!r}); waiting ten minutes", flush=True)
        if not rest(600):
            return "stopped"
    meta = {"wall_s": round(time.time() - t0, 1), "prompt_version": PROMPT_VERSION, "prompt_sha": hashlib.sha256(system.encode("utf-8")).hexdigest()[:12],
            "schema_version": SCHEMA_VERSION, "headword": row["headword"], "set": row["set"], "model": model, "effort": effort, **about_evidence}
    if covered:
        meta["covered"] = [f"{lemma} ({pos})" for lemma, pos in covered]
    # cost_usd is what the call cost the owner as the gateway counts it: a plan's share of the list price, or the list price on a key
    meta.update({"through": "gateway", "account": usage.get("account"), "cost_usd": usage.get("cost_usd"), "found_again": usage.get("found_again"),
                 "input_tokens": usage.get("input"), "output_tokens": usage.get("output"), "cache_read": usage.get("cache_read")})
    f.write_text(json.dumps(entry, ensure_ascii=False, indent=1) + "\n")
    meta.update(repair_v4.stamp(lang, entry))
    (d / f"{entry_file.stem(row['headword'])}.meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n")
    if not TRIAL_FOLDER:
        lemma_gate.register(lang, entry)
    status = "error" if "error" in entry else f"{len(entry.get('lexemes', []))} lexemes"
    print(f"cc-{model}{WRITER_SUFFIX} {lang} {row['headword']:22} {status:12} {meta['wall_s']}s out={meta.get('output_tokens')} cache_read={meta.get('cache_read')} "
          f"on {meta.get('account')} cost~${meta.get('cost_usd')}", flush=True)
    return status


def write_one(model, effort, lang, system, row, pause_session=70, stop_week=0, retries=0):
    d = OUT / (TRIAL_FOLDER or f"cc-{model}{WRITER_SUFFIX}") / lang
    d.mkdir(parents=True, exist_ok=True)
    f = d / f"{entry_file.stem(row['headword'])}.json"
    if f.exists():
        return "skip"
    # a v4 entry from any writer (the API writer, Codex) is the word's entry: never buy it twice. A trial folder is
    # the exception it was made for: the same words written a second way, kept apart from the dictionary's entries.
    if WRITER_SUFFIX and not TRIAL_FOLDER and any((o / f"{entry_file.stem(row['headword'])}.json").exists() for o in OUT.glob(f"*{WRITER_SUFFIX}/{lang}")):
        return "skip"
    if not TRIAL_FOLDER and spoken_for(lang, entry_file.stem(row["headword"])):  # another plan's writer has it
        return "skip"
    # a reader asked for a spelling Wiktionary has only as an abbreviation or a misspelling (answer_wanted.row): the
    # gate cannot tell which, so the writer is asked, and it refuses a misspelling
    if lemma_gate.stop(lang, row, f"cc-{model}{WRITER_SUFFIX}", GATE and not row.get("shortening")):
        return "gated"
    if stopping() or (DIRECT and not allowed(pause_session, stop_week)):
        return "stopped"
    covered = lemma_gate.covered(lang, row["headword"]) if GATE else []
    shown = None
    if EVIDENCE:  # what Wiktionary states of the word, at the end of the request; a word it does not have is written without
        import wiktionary
        # from v4.11e the meanings of the language's own Wiktionary follow the English edition's record
        shown, listed = wiktionary.shown(lang, row["headword"], own=since_v4(PROMPT_VERSION, "v4.11e"))
    if not DIRECT:
        return through_gateway(model, effort, lang, system, row, user_prompt(lang, row, evidence=shown, covered=covered), d, f,
                               {"evidence_chars": len(shown or ""), "evidence_senses": listed} if EVIDENCE else {}, covered)
    cmd = ["claude", "-p", user_prompt(lang, row, evidence=shown, covered=covered), "--model", model, "--effort", effort, "--tools", "",
           "--system-prompt", system, "--json-schema", SCHEMA, "--output-format", "json", "--no-session-persistence",
           "--strict-mcp-config", "--mcp-config", "{\"mcpServers\": {}}"]  # no MCP servers: their tool schemas would ride along in every call
    while True:
        t0 = time.time()
        # run from an empty directory so no CLAUDE.md, AGENTS.md, memory or project settings are loaded
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=600, cwd=EMPTY)
        except subprocess.TimeoutExpired:
            # a call that hangs used to end the whole language's run; it is one more try
            r = subprocess.CompletedProcess(cmd, 1, stdout="", stderr="the call took longer than ten minutes")
        wall = round(time.time() - t0, 1)
        try:
            res = json.loads(r.stdout)
        except json.JSONDecodeError:
            res = {"is_error": True, "result": (r.stderr or r.stdout or "no output")[-300:]}
        text = res.get("result") or ""
        if not res.get("is_error"):
            break
        # a plan's limit is waited out however long it lasts and counts nothing against the word; any
        # other refusal from the CLI is tried for a day, then left for the next run, with no file written
        limited = PLAN_LIMIT.search(text)
        if not limited:
            retries += 1
            if retries > 144:
                print(f"giving up for this run at {row['headword']}: {text[:120]!r}", flush=True)
                return "error"
        print(f"{'limit' if limited else 'error'} at {row['headword']} ({text[:80]!r}); waiting ten minutes", flush=True)
        if not rest(600):
            return "stopped"
    meta = {"wall_s": wall, "prompt_version": PROMPT_VERSION, "prompt_sha": hashlib.sha256(system.encode("utf-8")).hexdigest()[:12],
            "schema_version": SCHEMA_VERSION, "headword": row["headword"], "set": row["set"], "model": model, "effort": effort}
    if EVIDENCE:
        meta["evidence_chars"], meta["evidence_senses"] = len(shown or ""), listed  # the longest list of meanings the writer saw
    if covered:
        meta["covered"] = [f"{lemma} ({pos})" for lemma, pos in covered]
    meta.update({k: res.get(k) for k in ("duration_ms", "duration_api_ms", "num_turns", "total_cost_usd", "is_error", "subtype")})
    u = res.get("usage") or {}
    meta.update({"input_tokens": u.get("input_tokens"), "output_tokens": u.get("output_tokens"),
                 "cache_read": u.get("cache_read_input_tokens"), "cache_write": u.get("cache_creation_input_tokens")})
    try:
        structured = res.get("structured_output")
        entry = structured if structured is not None else json.loads(text.strip().strip("`").removeprefix("json"))
    except Exception as e:
        # an unusable answer is kept for a look outside the writer's directory, so the next run writes the word
        failed = OUT / "failed" / f"cc-{model}{WRITER_SUFFIX}" / lang
        failed.mkdir(parents=True, exist_ok=True)
        (failed / f"{entry_file.stem(row['headword'])}.json").write_text(json.dumps(
            {"error": f"{type(e).__name__}: {str(e)[:200]}", "meta": meta, "raw": (r.stdout or "")[:20000]}, ensure_ascii=False, indent=1) + "\n")
        print(f"cc-{model}{WRITER_SUFFIX} {lang} {row['headword']:22} unusable answer, kept under out/failed/", flush=True)
        return "error"
    f.write_text(json.dumps(entry, ensure_ascii=False, indent=1) + "\n")
    meta.update(repair_v4.stamp(lang, entry))
    (d / f"{entry_file.stem(row['headword'])}.meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n")
    if not TRIAL_FOLDER:
        lemma_gate.register(lang, entry)
    status = "error" if "error" in entry else f"{len(entry.get('lexemes', []))} lexemes"
    print(f"cc-{model}{WRITER_SUFFIX} {lang} {row['headword']:22} {status:12} {wall}s out={meta.get('output_tokens')} cache_read={meta.get('cache_read')} cost~${meta.get('total_cost_usd')}", flush=True)
    return status


def main():
    global GATE, STOP_FILE, EVIDENCE, TRIAL_FOLDER
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="opus")
    ap.add_argument("--effort", default="high")
    ap.add_argument("--langs", default=",".join(TARGET_LANGUAGES))
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--headwords", default="", help="a tranche name: reads headwords/<name>-<lang>.json")
    ap.add_argument("--pause-session", type=int, default=70, help="wait while this percent of the 5-hour session is used")
    ap.add_argument("--stop-week", type=int, default=0, help="stop for good at this percent of the week; 0 never stops")
    ap.add_argument("--no-gate", action="store_true", help="write inflected forms too, without asking the Wiktionary index")
    ap.add_argument("--names", action="store_true", help="write headwords that are only proper names too (people, towns, firms)")
    ap.add_argument("--evidence", action="store_true", help="show the writer what Wiktionary states of the word (for a prompt version that says how to use it)")
    ap.add_argument("--out", default="", help="a trial: write under out/<name>/ (a name beginning review-), also words that have an entry already")
    ap.add_argument("--stop-file", default="", help="once this file exists, finish the calls in flight and make no other: a stop that loses no paid answer")
    ap.add_argument("--book-run", type=int, help="write only this Studio edition request")
    a = ap.parse_args()
    for _lang in a.langs.split(","):
        if _lang not in TARGET_LANGUAGES + PILOT_LANGUAGES:
            sys.exit(f"{_lang} is not a target language; entries are written for {', '.join(TARGET_LANGUAGES)}, and for {', '.join(PILOT_LANGUAGES)} on trial")
    GATE = not a.no_gate
    lemma_gate.names(a.names or a.headwords in NAME_LISTS)
    STOP_FILE = a.stop_file
    EVIDENCE = a.evidence
    if a.out and not a.out.startswith("review-"):
        sys.exit("--out takes a folder name that begins review-: any other would be read as a writer's entries")
    require_pilot_folder(a.langs.split(","), a.out)
    TRIAL_FOLDER = a.out
    if GATE:
        lemma_gate.require(a.langs.split(","))
    if a.book_run:
        from edition_writer import run
        if a.out or a.langs not in TARGET_LANGUAGES or DIRECT:
            sys.exit("A book request requires one dictionary language and the Studio gateway")
        run(a.book_run, a.langs, a.workers, OUT / f"cc-{a.model}{WRITER_SUFFIX}" / a.langs,
            lambda system, row: write_one(a.model, a.effort, a.langs, system, row, a.pause_session, a.stop_week))
        print("done", flush=True)
        return
    for lang in a.langs.split(","):
        path = list_path(HERE, a.headwords, lang)
        if a.headwords == "demand":
            from demand_list import read_demand
            rows = read_demand(lang)
        else:
            if not path.exists():
                print(f"no list {path}: nothing written for {lang}", flush=True)
                continue
            rows = list_rows(HERE, a.headwords, lang, for_dictionary=not a.out)
        # a row short of a field used to stop the run after its call was paid: the list is read whole before any call
        if short := [str(r.get("headword")) for r in rows if not {"headword", "zipf", "set"} <= set(r)]:
            sys.exit(f"{path}: rows without headword, zipf or set ({', '.join(short[:5])}); nothing written")
        if a.limit:
            rows = rows[:a.limit]
        system = list_prompt(lang, a.headwords)
        with ThreadPoolExecutor(a.workers) as ex:
            list(ex.map(lambda r: write_one(a.model, a.effort, lang, system, r, a.pause_session, a.stop_week), rows))
    print("done")


if __name__ == "__main__":
    main()
