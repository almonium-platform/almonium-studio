"""Check a bounded list of proposed splits with two independent plan readers."""

import argparse
import csv
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import affixes
from affix_candidates import FIELDS
from formation_plans import digest, run_batches


def batches(rows):
    groups = defaultdict(list)
    known = {(g["language"], g["form"]) for g in affixes.read("affixes.json")}
    seen = set()
    for row in rows:
        lang, word, base, form, _ = row
        key = (lang, word, base, form)
        if (
            key in seen
            or (lang, form) not in known
            or not word
            or not base
            or word.casefold() == base.casefold()
        ):
            raise ValueError(f"Invalid or duplicate candidate: {key}")
        seen.add(key)
        groups[lang].append([str(len(seen)), word, base, form])
    return [
        dict(name=f"{lang}-{i}", payload=dict(language=lang, entries=entries[i : i + 100]))
        for lang, entries in groups.items()
        for i in range(0, len(entries), 100)
    ]


def verdict(first, second):
    if first is True and second is True:
        return "approved"
    return "disagree" if first or second else "rejected"


def write_review(root, rows, opus, astra):
    ids = {str(i) for i in range(1, len(rows) + 1)}
    if set(opus) != ids or set(astra) != ids:
        raise ValueError("Both reviewers must cover every row")
    with (
        (root / "review.csv").open("w", encoding="utf-8", newline="") as file,
        (root / "approved.csv").open("w", encoding="utf-8", newline="") as approved,
    ):
        writer = csv.writer(file)
        export = csv.writer(approved)
        writer.writerow([*FIELDS, "opus", "astra", "verdict"])
        export.writerow(FIELDS)
        for i, row in enumerate(rows, 1):
            a, b = opus[str(i)]["approved"], astra[str(i)]["approved"]
            status = verdict(a, b)
            writer.writerow([*row, a, b, status])
            if status == "approved":
                export.writerow(row)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidates", type=Path)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--opus", required=True)
    parser.add_argument("--astra", required=True)
    args = parser.parse_args()
    with args.candidates.open(encoding="utf-8-sig") as f:
        reader = csv.reader(f)
        if tuple(next(reader)) != FIELDS:
            raise ValueError("Expected an affix_candidates CSV")
        rows = list(reader)
    jobs = batches(rows)
    root = args.work / digest(rows)

    def read(model):
        return run_batches(root, model, "screen", jobs, getattr(args, model), 2)

    with ThreadPoolExecutor(2) as pool:
        opus, astra = pool.map(read, ["opus", "astra"])
    write_review(root, rows, opus, astra)
    print(root / "review.csv")


if __name__ == "__main__":
    main()
