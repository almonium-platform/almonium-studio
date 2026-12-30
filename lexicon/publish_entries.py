"""Publish the dictionary to the backend's lexicon, the way the studio publishes editions.

What is published is the clean entry ingest_v4.py derives (out/lexicon-s4/<lang>/<headword>.json), not the entry a
writer returned: it carries the ids of its lexemes and senses, which the backend keys a sense by, its frames read
into parts, and the spellings it answers for. Run ingest first; it is free. Each entry goes with the meta record of
the writer that wrote it (out/<writer>/<lang>/<headword>.meta.json: model, prompt, tokens, cost) and with the
headword's Zipf frequency from wordfreq, which the backend keeps on its lexemes to rank suggestions; wordfreq ships
its tables, so this costs no network call (pip install -r requirements.txt). Entries are PUT in signed batches to
/internal/lexicon/entries and the backend answers one result per entry; it refuses an entry that does not pass the
published schema (published_schema.py) and names the fault. The signature is HMAC-SHA256 of "{timestamp}." and the
body under ALMONIUM_STUDIO_PUBLISHER_SECRET, exported or from the studio's .env (see studio_env.py); it is never
printed.
With --changed-only an entry the backend took before, unchanged since, is not sent again: what each backend
accepted is remembered by a hash of the entry, its writer and its meta in out/lexicon-s4/_published/<backend>.json,
so a pass after a few hundred new words sends those and not the whole dictionary, and a clean file not written
since the backend took it is not even read (<backend>.files.json, the dates of this machine's files). A refused entry is not
remembered and is sent again next time. Without the flag everything is sent, and what is accepted is remembered
all the same. What a backend refused in the pass, with its reason, is left beside it in
<backend>.refused.json: the words that are missing from that backend's dictionary until they are mended.
What a backend has taken is written down as the pass goes (every 5,000 entries) and when the pass is stopped, so
a pass that is cut off owes only what it had not sent. Until 24 December 2026 it was written once, at the end: a
pass of 80,000 changed entries that met the unit's three hours sent all of them again at the next.
Usage: publish_entries.py [--langs en,de] --backend URL [--words lead,program]
                          [--limit N] [--workers 4] [--batch 50] [--changed-only]
(run from the studio repository root)
"""
import argparse, hashlib, hmac, json, os, re, signal, sys, threading, time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from datetime import datetime, timezone
from pathlib import Path

import requests
from wordfreq import get_frequency_dict, get_frequency_list, zipf_frequency

import ownership
import publication_audit
import relation_targets
from prompting import TARGET_LANGUAGES
from studio_env import publisher_secret

HERE = Path(__file__).resolve().parent
OUT = Path(os.environ.get("LEXICON_OUT") or HERE / "out")
CLEAN = OUT / "lexicon-s4"
PUBLISHED = CLEAN / "_published"
PATH = "/internal/lexicon/entries"
TIMEOUT = 300
KEEP_EVERY = 5000  # entries answered between two writings of what the backend has taken


def publications(langs, limit, words=(), untouched=None, observed=None, inventories=None):
    """Yield (path, body) for every clean entry of the languages, with the meta of the entry it was derived from.
    untouched(path) says a file need not be read at all: the backend has it as it is."""
    count = 0
    publications.unread = 0
    for lang in langs:
        folder = CLEAN / lang
        if not folder.is_dir():
            print(f"no entries under {folder}: run ingest_v4.py first", file=sys.stderr)
            continue
        inventory = ownership.inventory_for(OUT, folder)
        if inventories is not None:
            inventories[lang] = inventory
        held = ownership.held(inventory)
        for path in sorted(folder.glob("*.json")):
            if path.stem in held:
                continue
            if path.name.startswith("_") or (words and path.stem not in words):  # _aliases.json, _report.json
                continue
            if untouched and untouched(path):
                publications.unread += 1
                continue
            mark = file_mark(path)
            entry = json.loads(path.read_text(encoding="utf-8"))
            dependencies = relation_targets.resolve(entry, folder)
            if observed is not None:
                observed[path] = [mark, dependencies]
            writer = (entry.get("source") or {}).get("writer")
            if not writer:
                print(f"held {path}: the entry does not say which writer wrote it", file=sys.stderr)
                continue
            written = OUT / writer / lang / path.name
            meta_path = written.with_name(path.stem + ".meta.json")
            meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
            built = written if written.exists() else path
            built_at = datetime.fromtimestamp(built.stat().st_mtime, tz=timezone.utc).isoformat()
            zipf = round(zipf_frequency(entry["headword"], lang), 2)
            yield path, {"writer": writer, "entry": entry, "meta": meta, "built_at": built_at, "zipf": zipf}
            count += 1
            if limit and count >= limit:
                return
        get_frequency_dict.cache_clear()
        get_frequency_list.cache_clear()


def fingerprint(publication):
    """What makes a publication the same one: the entry, its writer and its meta, not the file's date."""
    kept = {key: publication[key] for key in ("writer", "entry", "meta", "zipf")}
    return hashlib.sha256(json.dumps(kept, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def remembered_path(backend):
    return PUBLISHED / (re.sub(r"[^a-z0-9]+", "-", backend.lower().split("://")[-1]).strip("-") + ".json")


def remembered(backend):
    """{"<lang>/<headword>": fingerprint} of what this backend accepted."""
    path = remembered_path(backend)
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def file_mark(path):
    stat = path.stat()
    return [stat.st_mtime_ns, stat.st_size]


def remember(backend, taken):
    path = remembered_path(backend)
    path.parent.mkdir(parents=True, exist_ok=True)
    scratch = path.with_suffix(".tmp")
    scratch.write_text(json.dumps(taken, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    scratch.replace(path)


def keep(backend, taken, seen_path, seen):
    """Write down what the backend has taken, and the dates of the files it took them from."""
    remember(backend, taken)
    scratch = seen_path.with_suffix(".tmp")
    scratch.write_text(json.dumps(seen, ensure_ascii=False), encoding="utf-8")
    scratch.replace(seen_path)


def to_send(items, taken, changed_only, same=None):
    """The publications still owed to a backend, each with its key and fingerprint; counts the ones skipped.
    same(path, key) is told of one read and found to be what the backend has."""
    skipped = 0
    for path, publication in items:
        key, mark = f"{path.parent.name}/{path.stem}", fingerprint(publication)
        if changed_only and taken.get(key) == mark:
            skipped += 1
            if same:
                same(path, key)
            continue
        yield path, publication, key, mark
    to_send.skipped = skipped


def batched(items, size):
    batch = []
    for item in items:
        batch.append(item)
        if len(batch) == size:
            yield batch
            batch = []
    if batch:
        yield batch


def dispatch(pool, work, batches, workers):
    """Keep at most one extra batch per worker queued while the service stores the current ones."""
    pending = set()
    for batch in batches:
        pending.add(pool.submit(work, batch))
        if len(pending) >= workers * 2:
            finished, pending = wait(pending, return_when=FIRST_COMPLETED)
            for task in finished:
                task.result()
    for task in pending:
        task.result()


def with_formations(publication):
    """Attach to the signed envelope after change detection. Never rewrite a clean entry."""
    from affix_candidates import proposals

    entry = publication["entry"]
    try:
        candidates = proposals(CLEAN / entry["language"], entry)
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"Skipped formation hints for {entry.get('headword')}: {error}", file=sys.stderr)
        return publication
    return {**publication, "meta": {**publication["meta"], "formation_candidates": candidates}}


def send(backend, token, batch):
    body = json.dumps([with_formations(item[1]) for item in batch], ensure_ascii=False, separators=(",", ":")).encode()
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


def audit(backend, path, inventories, taken, changed, refused):
    summary, details = publication_audit.check(backend, path, inventories, taken, changed, refused)
    print("Publication audit " + json.dumps({"summary": summary, "details": details}, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--langs", default=",".join(TARGET_LANGUAGES), help="comma-separated language folders under out/lexicon-s4")
    parser.add_argument("--words", default="", help="comma-separated headwords, to publish these only")
    parser.add_argument("--backend", required=True)
    parser.add_argument("--limit", type=int, default=0, help="stop after this many entries (0 = all)")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--batch", type=int, default=50)
    parser.add_argument("--changed-only", action="store_true", help="skip what this backend took before, unchanged since")
    parser.add_argument("--audit-only", action="store_true", help="continue checking public lookups without publishing")
    args = parser.parse_args()

    langs = [lang.strip() for lang in args.langs.split(",") if lang.strip()]
    audit_path = remembered_path(args.backend).with_suffix(".audit.json")
    if args.audit_only:
        inventories = {lang: ownership.inventory_for(OUT, CLEAN / lang) for lang in langs if (CLEAN / lang).is_dir()}
        audit(args.backend, audit_path, inventories, remembered(args.backend), set(), {})
        return
    token = publisher_secret()
    words = {word.strip() for word in args.words.split(",") if word.strip()}
    accepted, rejected, failed_batches = 0, 0, 0
    rejections, reasons, refused = [], {}, {}
    lock = threading.Lock()
    started = time.time()
    taken = remembered(args.backend)
    # the clean file as it was when the backend took it: one that has not been written since is not even read.
    # This machine's own note (dates of files), kept beside what the backend accepted.
    seen_path = remembered_path(args.backend).with_suffix(".files.json")
    seen = json.loads(seen_path.read_text(encoding="utf-8")) if seen_path.is_file() else {}

    observed, inventories, changed = {}, {}, set()

    def untouched(path):
        key = f"{path.parent.name}/{path.stem}"
        saved = seen.get(key)
        return (key in taken and saved and saved[0] == file_mark(path)
                and all(relation_targets.dependency_mark(path.parent, lemma) == mark for lemma, mark in saved[1].items()))

    def work(batch):
        nonlocal accepted, rejected, failed_batches
        try:
            results = send(args.backend, token, batch)
        except Exception as exception:
            with lock:
                failed_batches += 1
                rejected += len(batch)
                if len(rejections) < 10:
                    rejections.append((f"batch of {len(batch)} from {batch[0][0].name}", str(exception)))
            return
        with lock:
            for (path, publication, key, mark), result in zip(batch, results):
                if result.get("accepted"):
                    accepted += 1
                    if taken.get(key) != mark:
                        changed.update(f"{path.parent.name}/{w}" for w in publication_audit.touched(publication["entry"]))
                    taken[key] = mark
                    seen[key] = observed.pop(path)
                else:
                    taken.pop(key, None)
                    refused[key] = result.get("message", "")
                    rejected += 1
                    reason = result.get("message", "")
                    reasons[reason[:60]] = reasons.get(reason[:60], 0) + 1
                    if len(rejections) < 10:
                        rejections.append((str(path.relative_to(OUT)), reason))
            done = accepted + rejected
            if done % 500 < len(batch):
                print(f"{done} entries in {time.time() - started:.0f}s: {accepted} accepted, {rejected} rejected", flush=True)
            if done // KEEP_EVERY > (done - len(batch)) // KEEP_EVERY:
                keep(args.backend, taken, seen_path, seen)

    def stopped(*_):
        raise SystemExit(143)  # the unit's time is up, or the host goes down: what was taken is written below

    if threading.current_thread() is threading.main_thread():
        signal.signal(signal.SIGTERM, stopped)
    try:
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            entries = publications(langs, args.limit, words, untouched if args.changed_only else None, observed, inventories)
            owed = to_send(entries, taken, args.changed_only, same=lambda path, key: seen.__setitem__(key, observed.pop(path)))
            dispatch(pool, work, batched(owed, args.batch), args.workers)
    finally:
        with lock:
            keep(args.backend, taken, seen_path, seen)
    if not words and not args.limit and args.langs == parser.get_default("langs"):  # a whole pass: all that is refused
        remembered_path(args.backend).with_suffix(".refused.json").write_text(
            json.dumps(refused, ensure_ascii=False, sort_keys=True, indent=1), encoding="utf-8"
        )
    audit(args.backend, audit_path, inventories, taken, changed, refused)
    elapsed = time.time() - started
    if args.changed_only:
        print(f"{to_send.skipped + publications.unread} unchanged since this backend took them, not sent")
    print(f"\n{accepted} accepted, {rejected} rejected ({failed_batches} whole batches failed) in {elapsed:.0f}s")
    for where, message in rejections:
        print(f"  {where}: {message}")
    if len(reasons) > 1 or rejected > len(rejections):
        print("refused, by how the reason begins:")
        for reason, count in sorted(reasons.items(), key=lambda item: -item[1])[:15]:
            print(f"  {count:6}  {reason}")
    sys.exit(1 if rejected else 0)


if __name__ == "__main__":
    main()
