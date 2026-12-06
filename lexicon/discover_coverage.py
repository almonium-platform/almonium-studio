"""Measure exact Discover spellings against the English Wiktionary extract, without a writer.

Read the uncompressed Kaikki JSONL on stdin. --keys contains one UTF-8 file per live language
(code as filename, one normalized suggestion per line). --languages lists the app's codes.
Write a CSV for their union, plus supplementary headword lists for previously unindexed app
languages. Temporary partitions keep memory bounded to one language.
"""
import argparse
import csv
import gzip
import json
from itertools import islice
from pathlib import Path
import sys
import tempfile
import unicodedata

from lemma_index import classify


def normalized(word):
    return unicodedata.normalize("NFC", word.strip()).lower()


def evidence(verdicts):
    # A spelling can have several casings and senses. Prefer an own sense, then a
    # linked inflection. Other evidence includes names, fragments and misspellings.
    result = {}
    for word, (flags, targets, _) in verdicts.items():
        category = 3 if "L" in flags or "C" in flags else 2 if "F" in flags and targets else 1
        key = normalized(word)
        result[key] = max(result.get(key, 0), category)
    return result


def audit(lines, keys, languages, report, additions, temp):
    additions.mkdir(parents=True, exist_ok=True)
    if any(additions.glob("*.txt.gz")):
        raise ValueError("use an empty additions directory so old languages cannot enter the snapshot")
    codes = languages | {path.name for path in keys.iterdir() if path.is_file()}
    partitions = {}
    try:
        for line in lines:
            code = json.loads(line).get("lang_code")
            if code in codes:
                if code not in partitions:
                    partitions[code] = (temp / code).open("wb")
                partitions[code].write(line)
    finally:
        for partition in partitions.values():
            partition.close()
    write_report(keys, languages, report, additions, temp, codes)


def write_report(keys, languages, report, additions, temp, codes):
    output = csv.writer(report, lineterminator="\n")
    output.writerow(("language", "in_app", "indexed", "own_sense", "linked_form", "other_evidence",
                     "unknown", "additional_suggestions"))
    for code in sorted(codes):
        output.writerow(measure(code, keys, languages, additions, temp))
        report.flush()


def measure(code, keys, languages, additions, temp):
    path = temp / code
    counts = [0] * 4
    extra = {}
    if (keys / code).exists():
        with (keys / code).open() as words:
            matches = {word.rstrip("\n"): 0 for word in words}
        if path.exists():
            # Some languages have millions of inflections. Keep only spellings that
            # occur in the inventory, combining evidence across chunks and casings.
            with path.open("rb") as source:
                while chunk := list(islice(source, 1000)):
                    for word, category in evidence(classify(chunk)).items():
                        if word in matches:
                            matches[word] = max(matches[word], category)
        for category in matches.values():
            counts[category] += 1
        del matches
    elif code in languages and path.exists():
        with path.open("rb") as source:
            verdicts = classify(source)
        for word, (flags, _, _) in sorted(verdicts.items()):
            # Only standalone words and contractions for this supplement.
            key = normalized(word)
            if (("L" in flags or "C" in flags) and "R" not in flags and "M" not in flags
                    and key and len(key) <= 200 and len(word) <= 200 and word.isprintable()
                    and any(c.isalpha() for c in word)):
                extra.setdefault(key, word.strip())
        if extra:
            with (additions / f"{code}.txt.gz").open("wb") as raw:
                with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as compressed:
                    compressed.write(("\n".join(extra.values()) + "\n").encode())
    return code, int(code in languages), sum(counts), *reversed(counts), len(extra)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("keys", "languages", "report", "additions", "work-dir"):
        parser.add_argument("--" + arg, type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(dir=args.work_dir) as tmp, args.report.open("w", newline="") as report:
        audit(sys.stdin.buffer, args.keys, set(args.languages.read_text().split()), report,
              args.additions, Path(tmp))
