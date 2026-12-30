"""Verify the public lookup after publication. Never use a publisher credential for a read."""
import time
from concurrent.futures import ThreadPoolExecutor

import requests

import entry_file
import ownership


def touched(entry):
    """A competing form or alias can affect the name even when its own file did not change."""
    yield entry["headword"]
    yield from entry.get("aliases") or ()
    for lx in entry.get("lexemes") or ():
        yield lx["lemma"]
        for spelling in lx.get("spellings") or ():
            yield spelling["text"]
        for form in lx.get("forms") or ():
            yield form["form"]


def lookup(backend, key):
    lang, spelling = key
    try:
        response = requests.get(f"{backend.rstrip('/')}/public/lexicon/{lang}/entries",
                                params={"text": spelling}, timeout=(3, 6))
        if response.status_code == 404:
            return set()
        response.raise_for_status()
        return {(lx["lemma"], lx["homographNo"]) for lx in response.json()["lexemes"]
                if lx["pos"] == "PROPN" and lx.get("senses")}
    except (requests.RequestException, KeyError, TypeError, ValueError):
        return None  # the service did not answer, so no finding is closed or opened


def check(backend, path, inventories, taken, changed, refused, limit=300):
    previous = ownership.read(path)
    queue = previous.get("queue", {})
    hidden = previous.get("hidden", {})
    old = set(hidden)
    conflicts = previous.get("conflicts", {})
    expected = {}
    for lang, inventory in inventories.items():
        conflicts[lang] = [f"{lang} {lemma} {pos} #{number} ({', '.join(map(entry_file.headword, stems))})"
                           for lemma, pos, number, stems in inventory["overlaps"]]
        expected.update(ownership.expected(lang, inventory, taken))
    # Include refusals even if the competing owner is no longer in this machine's files.
    blocked = previous.get("blocked", {})
    for key in set(blocked) & taken.keys():
        del blocked[key]
    blocked.update({k: v for k, v in refused.items() if "already owned by" in v})
    for lang, word in expected:
        key = f"{lang}/{word}"
        queue.setdefault(key, 0)
    # Recheck previously seen names even if the latest publication lost the PROPN entirely.
    for key in queue:
        lang, word = key.split("/", 1)
        if lang in inventories and inventories[lang] and (lang, word) not in expected:
            expected[lang, word] = {tuple(pair) for pair in previous.get("expected", {}).get(key, [])}
    known = previous.get("expected", {})
    dirty = {k.lower() for k in changed}
    for key, pairs in expected.items():
        name = "/".join(key)
        values = [list(p) for p in sorted(pairs)]
        if name.lower() in dirty or (name in known and values != known[name]):
            queue[name] = -1
        known[name] = values
    # Oldest first within each priority. The background sweep eventually covers unchanged names
    # too, without issuing tens of thousands of lookups on every five-minute pass.
    failed = set(previous.get("errors", []))
    due = sorted(expected, key=lambda k: (queue["/".join(k)] > 0, "/".join(k) in failed, queue["/".join(k)]))[:limit]
    errors = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        for start in range(0, len(due), 4):
            group = due[start:start + 4]
            for key, found in zip(group, pool.map(lambda k: lookup(backend, k), group)):
                name = "/".join(key)
                if found is None:
                    queue[name] = 0
                    errors.append(name)
                    continue
                failed.discard(name)
                queue[name] = time.time()
                absent = expected[key] - found
                if absent:
                    hidden[name] = sorted(absent)
                else:
                    hidden.pop(name, None)
            if len(errors) >= 8:
                break
            if start + 4 < len(due):
                time.sleep(0.12)
    errors = sorted(failed.union(errors))
    overlaps = [v for values in conflicts.values() for v in values]
    new = sorted(set(hidden) - old)
    details = ([f"Newly hidden {key}" for key in new] + [f"Hidden {key}" for key in sorted(old & set(hidden))]
               + [f"{k} {v}" for k, v in blocked.items()] + overlaps)
    pending = sum(v <= 0 for v in queue.values())
    summary = (f"{len(overlaps)} overlap{'' if len(overlaps) == 1 else 's'} · "
               f"{len(hidden)} hidden name{'' if len(hidden) == 1 else 's'} ({len(new)} new)"
               f" · {len(queue) - pending:,}/{len(queue):,} spellings checked")
    if blocked:
        summary += f" · {len(blocked)} ownership refusals"
    if errors:
        summary += f" · {len(errors)} lookup failures"
    ownership.save(path, dict(queue=queue, expected=known, hidden=hidden, new=new, conflicts=conflicts, blocked=blocked,
                              errors=errors, pending=pending, summary=summary, details=details))
    return summary, details
