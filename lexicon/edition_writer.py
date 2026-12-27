"""One staff-requested book ahead of a writer's list. Never replace the language lists."""
import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

import book_list
import entry_file
import lemma_gate
from prompting import list_prompt
from studio_env import publisher_secret


def studio(run_id, result=None):
    base = (os.getenv("ALMONIUM_GATEWAY_URL") or "http://127.0.0.1:8000/api/v1").rstrip("/")
    url = f"{base}/internal/book-dictionary/{run_id}/"
    response = requests.request("GET" if result is None else "POST", url, json=result,
                                headers={"X-Almonium-Studio-Secret": publisher_secret()},
                                timeout=90, allow_redirects=False)
    response.raise_for_status()
    return response.json()


def candidates(lang, request):
    if request["language"] != lang:
        raise ValueError("The requested edition is in another language")
    shelf = book_list.Shelf(lang)
    if not shelf.taken:
        raise ValueError(f"No {lang} entries on this machine")
    spellings = request["spellings"]
    # A name on the main list may still be unwritten. It matters as much as a rare one here.
    names = book_list.book_names(shelf, spellings, include_main=True)
    named = {r["headword"].lower() for r in names}
    if request["names"]:
        yield "booknames", names
    if request["words"]:
        if lang not in book_list.LANGUAGES or lang in book_list.HELD:
            raise ValueError(f"Ordinary vocabulary is held for {lang}")
        rows, _ = book_list.make(shelf, spellings)
        yield "books", [r for r in rows if r["headword"].lower() not in named]


def run(run_id, lang, workers, folder, write):
    request = studio(run_id)
    if not request["active"]:
        if request.get("empty"):
            studio(run_id, {"empty": True})
        return
    result = {"candidates": 0, "failed": 0, "refused": 0}
    for name, rows in candidates(lang, request):
        print(f"Book request {run_id}: {len(rows)} {lang} {name} candidates", flush=True)
        system = list_prompt(lang, name)
        lemma_gate.names(name == "booknames")
        with ThreadPoolExecutor(workers) as pool:
            for row, outcome in zip(rows, pool.map(lambda r: write(system, r), rows)):
                result["candidates"] += 1
                path = Path(folder) / (entry_file.stem(row["headword"]) + ".json")
                if outcome in ("have", "skip"):
                    continue
                if not path.is_file():
                    result["failed"] += 1
                    continue
                entry = json.loads(path.read_text(encoding="utf-8"))
                if entry.get("reject"):
                    result["refused"] += 1
                elif not entry.get("lexemes") or "error" in entry:
                    result["failed"] += 1
    studio(run_id, result)
    print(f"Book request {run_id}: {result}", flush=True)
