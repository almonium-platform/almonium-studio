"""Write entries with any model that sits in a seat (review_v4.py), into a trial folder: a writer on trial.

The plans' writers are claude_code_writer.py and codex_writer.py. This one is for a model paid by the call
(openrouter:<vendor/model>:<effort>, gemini:<model>:<effort>) that is to be held against them on the same words,
under the same prompt, before anyone decides it should write the dictionary. It writes only into a folder whose
name begins review-, which no ingest reads; a word it has written is not bought again, and it stops for good
at --budget-usd, at the stop file, or when the account is empty.

  seat_writer.py --seat openrouter:google/gemini-4-carbon:high --headwords v411e --out review-writer-gemini-4-carbon
                 [--langs en,de] [--words reaction,top] [--limit N] [--budget-usd 5] [--workers 2] [--strict] [--stop-file PATH]

Astra can write the dictionary's proper names through the gateway in groups of up to eight.
Use --seat codex:astra:high --headwords names --batch-size 8, with --for-dictionary to publish.

Run from the Studio repository's root. The schema goes in the request's words and the answer is checked here.
--strict has the provider hold the answer to the schema instead; do not use it to judge a writer without the
plain run beside it: held that way, Gemini 4 Carbon wrote stubs and scored 65 of 80 hard cases against 77.
"""
import argparse
import hashlib
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path("lexicon")
sys.path.insert(0, str(HERE))
import entry_file  # noqa: E402
import current_models  # noqa: E402
import jsonschema  # noqa: E402
import repair_v4  # noqa: E402
import review_v4  # noqa: E402
from prompting import NAME_LISTS, require_pilot_folder, PROMPT_VERSION, SCHEMA_VERSION, SPOKEN_FOR, TARGET_LANGUAGES, WRITER_SUFFIX, spoken_for, list_prompt, list_rows, user_prompt, writer_schema  # noqa: E402

OUT = Path(os.environ.get("LEXICON_OUT") or HERE / "out")
SCHEMA = writer_schema()  # without the identifiers, which ingest sets
_lock, _spent, _stop = threading.Lock(), [0.0], []


def write_one(a, lang, system, row):
    folder = OUT / a.out / lang
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{entry_file.stem(row['headword'])}.json"
    if target.exists():
        return "have"
    if getattr(a, "for_dictionary", False) and (spoken_for(lang, entry_file.stem(row["headword"]), but=a.out)
                             or any((o / f"{entry_file.stem(row['headword'])}.json").exists() for o in OUT.glob(f"*{WRITER_SUFFIX}/{lang}"))):
        return "have"  # the dictionary has the word, or another plan's writer does
    if _stop or _spent[0] >= a.budget_usd or (a.stop_file and Path(a.stop_file).exists()):
        return "stopped"
    while True:
        started = time.time()
        try:
            # what the provider let through against the schema is kept and marked: an entry that does not fit is a result
            # a writer of the dictionary on a plan asks through the studio's gateway (check=True is what sends it
            # there), which chooses the account and obeys the dashboard's switches; a trial asks the provider itself
            entry, usage = review_v4.ask(a.seat, user_prompt(lang, row), system, SCHEMA, strict=a.strict, check=bool(getattr(a, "for_dictionary", False)))
            break
        except review_v4.Wall as wall:
            if not getattr(a, "for_dictionary", False):
                _stop.append(str(wall)[:120])
                return "wall"
            # a writer of the dictionary runs for days: it waits out the plan's limit, or a lost login, and asks again
            print(f"waiting ten minutes: {str(wall)[:160]}", flush=True)
            for _ in range(60):
                if a.stop_file and Path(a.stop_file).exists():
                    return "stopped"
                time.sleep(10)
        except (RuntimeError, json.JSONDecodeError) as broken:  # not an entry and not a file: the next run asks again
            print(f"{a.out} {lang} {row['headword']:20} {str(broken)[:200]}", flush=True)
            return "error"
    with _lock:
        _spent[0] += usage.get("cost_usd") or 0
    problems = [error.message[:120] for error in jsonschema.Draft202012Validator(SCHEMA).iter_errors(entry)]
    meta = {"wall_s": round(time.time() - started, 1), "prompt_version": PROMPT_VERSION, "prompt_sha": hashlib.sha256(system.encode("utf-8")).hexdigest()[:12],
            "schema_version": SCHEMA_VERSION, "headword": row["headword"], "set": row.get("set"), "seat": a.seat, "model": a.seat.split(":")[1],
            "effort": (a.seat.split(":") + ["medium"])[2], "total_cost_usd": usage.get("cost_usd"), "input_tokens": usage.get("input"),
            "output_tokens": usage.get("output"), "reasoning_tokens": usage.get("reasoning"), "cache_read": usage.get("cache_read"), "schema_problems": problems}
    meta.update(repair_v4.stamp(lang, entry))
    target.write_text(json.dumps(entry, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    target.with_name(target.stem + ".meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{a.out} {lang} {row['headword']:20} {len(entry.get('lexemes') or [])} lexemes {meta['wall_s']:6.1f}s out={usage.get('output')} thought={usage.get('reasoning')} "
          f"cached={usage.get('cache_read')} cost~${usage.get('cost_usd') or 0:.4f}" + (f"  NOT VALID: {problems[0]}" if problems else ""), flush=True)
    return "written"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seat", required=True)
    ap.add_argument("--headwords", required=True, help="headwords/<name>-<lang>.json")
    ap.add_argument("--out", required=True)
    ap.add_argument("--langs", default=",".join(TARGET_LANGUAGES))
    ap.add_argument("--batch-size", type=int, default=1, help="Astra proper names per gateway request (1 to 8)")
    ap.add_argument("--words", default="", help="only these headwords of the lists")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--budget-usd", type=float, default=5.0)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--max-tokens", type=int, default=32000, help="the longest answer, thinking included")
    ap.add_argument("--strict", action="store_true", help="the provider holds the answer to the schema (OpenRouter's structured outputs)")
    ap.add_argument("--loose", action="store_true", help="the default now; kept so that an older command still runs")
    ap.add_argument("--stop-file", default="")
    ap.add_argument("--for-dictionary", action="store_true",
                    help="these entries are meant for the dictionary: skip a word it has, and have every other writer skip the words written here")
    ap.add_argument("--book-run", type=int, help="write only this Studio edition request")
    a = ap.parse_args()
    if a.batch_size != 1:
        a.seat = current_models.seat(a.seat)
        if not (2 <= a.batch_size <= 8 and a.headwords in NAME_LISTS and not a.book_run
                and a.seat in {current_models.seat(f"codex:astra:{effort}") for effort in ("low", "medium", "high")}
                and SCHEMA_VERSION == "4" and not a.strict):
            ap.error("batching requires 2–8 names or booknames, a Codex Astra seat with effort, and the v4 text prompt")
    if not a.out.startswith("review-") or Path(a.out).name != a.out:
        sys.exit("--out takes a folder name that begins review-: any other would be read as the dictionary's entries")
    require_pilot_folder(a.langs.split(","), a.out, a.for_dictionary)
    if a.for_dictionary:
        (OUT / a.out).mkdir(parents=True, exist_ok=True)
        (OUT / a.out / SPOKEN_FOR).write_text("Written for the dictionary on another plan; the other writers skip these words (prompting.spoken_for).\n")
    review_v4.MAX_TOKENS = a.max_tokens
    if a.book_run:
        from edition_writer import run
        if not a.for_dictionary or a.langs not in TARGET_LANGUAGES:
            sys.exit("A book request requires one dictionary language")
        run(a.book_run, a.langs, a.workers, OUT / a.out / a.langs,
            lambda system, row: write_one(a, a.langs, system, row))
        print("done", flush=True)
        return
    only, got = set(filter(None, a.words.split(","))), []
    for lang in a.langs.split(","):
        if a.headwords == "demand":
            from demand_list import read_demand
            rows = read_demand(lang)
        else:
            rows = list_rows(HERE, a.headwords, lang, a.for_dictionary and a.batch_size == 1)
        rows = [row for row in rows if not only or row["headword"] in only][:a.limit or None]
        if any(not {"headword", "zipf"} <= set(row) for row in rows):
            sys.exit(f"{a.headwords}-{lang}.json: a row without its headword or zipf")
        system = list_prompt(lang, a.headwords)
        with ThreadPoolExecutor(a.workers) as pool:
            if a.batch_size == 1:
                got += list(pool.map(lambda row: write_one(a, lang, system, row), rows))
            else:
                from name_batches import NameBatches

                def stopped():
                    return bool(_stop or _spent[0] >= a.budget_usd or (a.stop_file and Path(a.stop_file).exists()))

                def charge(cost):
                    with _lock:
                        _spent[0] += cost

                batches = NameBatches(OUT, a, lang, system, stopped, charge)

                def write_group(group):
                    try:
                        return batches.write(group)
                    except (review_v4.Wall, RuntimeError) as error:
                        _stop.append(str(error)[:160])
                        return ["wall"] * len(group)

                for statuses in pool.map(write_group, (rows[i:i+a.batch_size] for i in range(0, len(rows), a.batch_size))):
                    got.extend(statuses)
    print(", ".join(f"{kind} {got.count(kind)}" for kind in sorted(set(got))) + f"; spent ${_spent[0]:.2f} of ${a.budget_usd:.2f}"
          + (f"; stopped at a wall ({_stop[0]})" if _stop else ""))
    if a.batch_size > 1 and any(status in got for status in ("error", "stopped", "wall")):
        sys.exit(75 if "wall" in got else 1)
    if a.for_dictionary and "stopped" not in got and "wall" not in got:
        print("done", flush=True)  # the end of the list: what the studio's page reads as finished


if __name__ == "__main__":
    main()
