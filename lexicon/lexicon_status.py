"""Where the dictionary stands, as one JSON file the studio's Operations page shows.

For every language: v4 entries written and rejected, by writer (model and prompt), the faults
check_v4.py finds, senses per lexeme, entries written in the last day, the words of the queue no
writer has tried yet, the words with only an older (v3) entry still to be mended, and unusable
answers kept under out/failed/, and the headword lists a writer can be given. For every writer directory: model, effort, prompt and schema
version, entries, cost and output tokens per entry, and when it first and last wrote.

check_v4 is run once per file and remembered by the file's modification time, so a rerun reads only
what changed. Nothing here calls a model.

Output: out/status/status.json (out/status/cache.json holds the remembered checks).

Usage: lexicon_status.py [--queue all]   (run from the studio repository root; the host timer
       runs it every quarter of an hour, see the studio's RUNBOOK)
"""
import argparse, json, re, statistics, sys, time
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_v4  # noqa: E402
import entry_file  # noqa: E402
from prompting import HERE, NAME_LISTS, list_path, TARGET_LANGUAGES, VARIETIES, dictionary_folders, schema_of_meta  # noqa: E402

OUT = HERE / "out"
STATUS = OUT / "status"


# bumped whenever check_v4's checks change, so every entry is checked again once
CHECKS = 2
_references = {}


def references(lang):
    """check_v4's symbol inventories and stress witness for a language, read once."""
    if lang not in _references:
        _references[lang] = ({v: check_v4.symbols(v) for v in VARIETIES[lang]}, check_v4.stress_witness(lang))
    return _references[lang]


def read_entry(path, lang, cache):
    """(rejected, senses per lexeme, fault kinds) of one entry, from the cache when the file has not changed."""
    key, mtime = str(path), path.stat().st_mtime
    hit = cache.get(key)
    if hit and hit["mtime"] == mtime and hit.get("checks") == CHECKS:
        return hit
    try:
        entry = json.loads(path.read_text())
    except json.JSONDecodeError:
        entry = {"error": "not JSON"}
    rejected = bool(entry.get("reject")) and not entry.get("lexemes")
    faults = [("not JSON", "")] if "error" in entry else check_v4.check(lang, entry, *references(lang))
    hit = {"mtime": mtime, "checks": CHECKS, "rejected": rejected,
           "senses": [len(x.get("senses", [])) for x in entry.get("lexemes", [])],
           "faults": sorted({kind for kind, _ in faults})}
    cache[key] = hit
    return hit


def list_paths(lang):
    yield from (HERE / "headwords").glob(f"*-{lang}.json")
    for name in NAME_LISTS:
        path = list_path(HERE, name, lang)
        if path.exists():
            yield path


def list_progress(lang, written):
    """Report depth and progress for healthy, rewrite, books and proper name lists."""
    lower = {w.lower() for w in written}
    rows = []
    for path in sorted(list_paths(lang), key=lambda p: p.name):
        name = path.name[: -len(f"-{lang}.json")]
        if name not in NAME_LISTS and (not name.startswith(("healthy", "rewrite", "books")) or "doubtful" in name):
            continue
        words = json.loads(path.read_text(encoding="utf-8"))
        zipfs = [r["zipf"] for r in words if isinstance(r.get("zipf"), (int, float))]
        done = sum(1 for r in words if r["headword"] in written or r["headword"].lower() in lower)
        rows.append({"name": name, "words": len(words), "done": done,
                     "top_zipf": max(zipfs) if zipfs else None, "deepest_zipf": min(zipfs) if zipfs else None})
    return rows


def build(queue):
    STATUS.mkdir(parents=True, exist_ok=True)
    cache_path = STATUS / "cache.json"
    cache = json.loads(cache_path.read_text()) if cache_path.exists() else {}
    now = datetime.now(timezone.utc)
    day_ago = (now - timedelta(days=1)).timestamp()
    languages, writers = [], defaultdict(lambda: {"entries": 0, "rejected": 0, "costs": [], "out": [], "models": Counter(),
                                                   "efforts": Counter(), "prompts": Counter(), "schemas": Counter(),
                                                   "first": None, "last": None})
    # Reporting follows the files. This must never expand the set of active writers.
    for lang in dict.fromkeys((*TARGET_LANGUAGES, *sorted(VARIETIES))):
        row = {"lang": lang, "entries": 0, "rejected": 0, "by_writer": Counter(), "by_machine": Counter(), "faults": Counter(), "with_faults": 0,
               "last_day": 0, "senses": []}
        written = set()
        folders = dictionary_folders(lang, OUT)
        for folder in folders:
            writer = folder.parent.name
            for path in folder.glob("*.json"):
                if path.name.endswith(".meta.json"):
                    continue
                written.add(entry_file.headword(path.stem))
                seen = read_entry(path, lang, cache)
                row["entries"] += 1
                row["by_writer"][writer] += 1
                row["rejected"] += seen["rejected"]
                row["senses"] += seen["senses"]
                row["faults"].update(seen["faults"])
                row["with_faults"] += bool(seen["faults"])
                row["last_day"] += seen["mtime"] >= day_ago
                w = writers[writer]
                w["entries"] += 1
                w["rejected"] += seen["rejected"]
                w["first"] = min(w["first"] or seen["mtime"], seen["mtime"])
                w["last"] = max(w["last"] or seen["mtime"], seen["mtime"])
                meta_path = path.with_name(f"{path.stem}.meta.json")
                if meta_path.exists():
                    meta = cache.get(str(meta_path))
                    if not meta or meta["mtime"] != meta_path.stat().st_mtime:
                        m = json.loads(meta_path.read_text())
                        meta = {"mtime": meta_path.stat().st_mtime, "model": m.get("model"), "effort": m.get("effort"),
                                "prompt": m.get("prompt_version"), "schema": schema_of_meta(m),
                                "cost": m.get("total_cost_usd"), "out": m.get("output_tokens"), "machine": m.get("written_on")}
                        cache[str(meta_path)] = meta
                    for key, counter in (("model", "models"), ("effort", "efforts"), ("prompt", "prompts"), ("schema", "schemas")):
                        if meta.get(key):
                            w[counter][str(meta[key])] += 1
                    row["by_machine"][meta.get("machine") or "not recorded"] += 1
                    if meta.get("cost"):
                        w["costs"].append(meta["cost"])
                    if meta.get("out"):
                        w["out"].append(meta["out"])
        row["lists"] = list_progress(lang, written)
        queue_file = list_path(HERE, queue, lang)
        queued = [r["headword"] for r in json.loads(queue_file.read_text())] if queue_file.exists() else []
        row["queue"] = len(queued)
        row["queue_left"] = sum(1 for h in queued if h not in written)
        failed = OUT / "failed"
        row["failed"] = sum(1 for _ in failed.glob(f"*/{lang}/*.json")) if failed.is_dir() else 0
        senses = row.pop("senses")
        row["senses_per_lexeme"] = round(statistics.mean(senses), 2) if senses else None
        row["by_writer"] = dict(row["by_writer"].most_common())
        row["by_machine"] = dict(row["by_machine"].most_common())
        row["faults"] = dict(row["faults"].most_common())
        pilot = HERE / "headwords" / f"pilot-{lang}.json"
        if pilot.is_file():
            trial = {p.stem for p in OUT.glob(f"review-*/{lang}/*.json")
                     if not p.name.endswith(".meta.json") and p.parent not in folders}
            words = {r["headword"] for r in json.loads(pilot.read_text())}
            row["pilot"] = len(words)
            row["pilot_done"] = len(words & (trial | written))
        if lang in TARGET_LANGUAGES or written or row["failed"] or row["queue"] or row.get("pilot"):
            languages.append(row)
    stamp = lambda t: datetime.fromtimestamp(t, timezone.utc).isoformat() if t else None
    top = lambda c: c.most_common(1)[0][0] if c else None
    lists = {lang: sorted(f.name[: -len(f"-{lang}.json")] for f in list_paths(lang))
             for lang in (row["lang"] for row in languages)}
    status = {
        "built_at": now.isoformat(),
        "queue": queue,
        "lists": lists,
        "languages": languages,
        "writers": [{"writer": name, "entries": w["entries"], "rejected": w["rejected"], "model": top(w["models"]),
                     "effort": top(w["efforts"]), "prompt_version": top(w["prompts"]), "schema_version": top(w["schemas"]),
                     "list_usd_per_entry": round(statistics.mean(w["costs"]), 4) if w["costs"] else None,
                     "output_tokens_per_entry": round(statistics.mean(w["out"])) if w["out"] else None,
                     "first": stamp(w["first"]), "last": stamp(w["last"])}
                    for name, w in sorted(writers.items(), key=lambda kv: -kv[1]["entries"])],
    }
    repaired = OUT / "repair" / "_summary.json"  # what repair_v4.py found broken and what became of it
    if repaired.is_file():
        try:
            status["repair"] = json.loads(repaired.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    looked = OUT / "settle-state" / "summary.json"  # what settle_v4.py --auto found the sources contradict, and what became of it
    if looked.is_file():
        try:
            status["sources"] = json.loads(looked.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    cache_path.write_text(json.dumps(cache))
    target = STATUS / "status.json"
    partial = target.with_suffix(".json.part")
    partial.write_text(json.dumps(status, ensure_ascii=False, indent=1))
    partial.replace(target)  # the page never reads half a file
    return status


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--queue", default="all", help="the headword lists whose untried words are counted")
    a = ap.parse_args()
    t0 = time.time()
    s = build(a.queue)
    print(f"{sum(l['entries'] for l in s['languages'])} entries in {len(s['languages'])} languages, "
          f"{len(s['writers'])} writers; {time.time() - t0:.1f}s -> {STATUS / 'status.json'}")
