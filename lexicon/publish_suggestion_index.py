"""Publish the offline Discover autocomplete inventory. No lookup, entry generation or model call.

Sources are wordfreq's largest installed list per language, local Wiktionary TSVs, WikiPron,
and the studio's approved headword lists. A signed gzip snapshot replaces one language atomically.
"""
import argparse
from collections import defaultdict
import gzip
import hashlib
import hmac
import io
import json
from pathlib import Path
import re
import shutil
import tarfile
import tempfile
import time
import unicodedata

import requests

from studio_env import publisher_secret

HERE = Path(__file__).resolve().parent
# Discover's codes for the shared wordfreq inventories.
FREQUENCY_ALIASES = {"nb": ("no",), "sh": ("bs", "hr", "sr"), "fil": ("tl",)}


WIKIPRON_REVISION = "d282e848a211ea31cfd730f0ced8bc8cdab9e83d"


def wikipron_inventory(cache):
    """Cache the pinned upstream wordlists. Expose the directory only after the download completes."""
    target = cache / WIKIPRON_REVISION
    if target.is_dir():
        return target
    cache.mkdir(parents=True, exist_ok=True)
    url = f"https://codeload.github.com/CUNY-CL/wikipron/tar.gz/{WIKIPRON_REVISION}"
    with tempfile.TemporaryDirectory(dir=cache) as tmp:
        folder = Path(tmp) / "tsv"
        folder.mkdir()
        with requests.get(url, stream=True, timeout=(10, 120)) as response:
            response.raise_for_status()
            with tarfile.open(fileobj=response.raw, mode="r|gz") as archive:
                for member in archive:
                    match = re.fullmatch(r"wikipron-[^/]+/data/scrape/tsv/([a-z]{3}_[^/]+\.tsv)", member.name)
                    if match and member.isfile():
                        with (folder / match[1]).open("wb") as output:
                            shutil.copyfileobj(archive.extractfile(member), output)
        if not any(folder.iterdir()):
            raise ValueError("Missing WikiPron wordlists")
        folder.rename(target)
    return target


def sources(upstream):
    import langcodes
    from wordfreq import available_languages

    result = defaultdict(list)
    for lang, path in available_languages().items():
        for code in (lang, *FREQUENCY_ALIASES.get(lang, ())):
            result[code].append(("frequency", Path(path)))
    for folder in (upstream, HERE / "wikipron"):
        for path in sorted(folder.glob("*.tsv")):
            code = langcodes.Language.get(path.name.split("_")[0]).language
            result[code].append(("pronunciation", path))
            if code == "cmn":
                result["zh"].append(("pronunciation", path))
    for path in sorted((HERE / "wiktionary").glob("*.tsv")):
        if re.fullmatch("[a-z]{2,3}", path.stem):
            result[path.stem].append(("spelling", path))
    for path in sorted((HERE / "discover_headwords").glob("*.txt.gz")):
        result[path.name.split(".")[0]].append(("headword", path))
    for path in sorted((HERE / "headwords").glob("all-*.json")):
        result[path.stem[4:]].append(("approved", path))
    return result


def entries(files):
    words = {}
    varieties = defaultdict(set)

    def add(text, score=None, approved=False):
        word = unicodedata.normalize("NFC", text.strip())
        key = word.lower()
        if not key or len(key) > 200 or not word.isprintable() or not any(c.isalpha() for c in word):
            return
        previous = words.get(key)
        if previous:
            # Keep the first (highest ranked) approved casing. Dictionary casing overrides corpus casing.
            if previous[2]:
                return
            if score is None:
                score = previous[1]
        words[key] = (word, score, approved)

    for kind, path in files:
        if kind == "frequency":
            from wordfreq import cB_to_zipf, read_cBpack

            for index, group in enumerate(read_cBpack(str(path))):
                for word in group:
                    add(word, cB_to_zipf(-index))
        elif kind == "headword":
            # An optional second language code records the source written standard.
            variety = re.fullmatch(r"[a-z]{2,3}\.([a-z]{2,3})\.txt\.gz", path.name)
            with gzip.open(path, "rt", encoding="utf-8") as source:
                for word in source:
                    if variety:
                        key = unicodedata.normalize("NFC", word.strip()).lower()
                        if key not in words:
                            add(word)
                        if key in words:
                            varieties[key].add(variety[1])
                    else:
                        add(word)
        elif kind == "approved":
            for item in json.loads(path.read_text(encoding="utf-8")):
                add(item["headword"], item["zipf"], True)
        else:
            with path.open(encoding="utf-8") as f:
                for line in f:
                    cells = line.rstrip("\n").split("\t")
                    if kind == "pronunciation" or set(cells[1]) - {"X", "P", "S"}:
                        add(cells[0])
    for key, codes in varieties.items():
        words[key] = (*words[key], sorted(codes))
    return words


def snapshot(language, words):
    body = io.BytesIO()
    with gzip.GzipFile(fileobj=body, mode="wb", compresslevel=1, mtime=0) as gz:
        gz.write((language + "\n").encode())
        chunk = []
        for key, row in words.items():
            chunk.append((key, *row))
            if len(chunk) == 5000:
                gz.write(json.dumps(chunk, ensure_ascii=False, separators=(",", ":")).encode() + b"\n")
                chunk.clear()
        if chunk:
            gz.write(json.dumps(chunk, ensure_ascii=False, separators=(",", ":")).encode() + b"\n")
    return body.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", required=True)
    parser.add_argument("--state", type=Path, help="skip already published source revisions for this destination")
    parser.add_argument("--langs", help="publish only these comma-separated language snapshots")
    parser.add_argument("--cache", type=Path, default=Path.home() / ".cache" / "almonium" / "wikipron")
    args = parser.parse_args()
    secret = publisher_secret()
    files = sources(wikipron_inventory(args.cache))
    state = json.loads(args.state.read_text()) if args.state and args.state.exists() else {}
    sent = state.setdefault(args.backend, {})
    revision = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    languages = files.keys() | sent.keys()
    if args.langs:
        requested = set(args.langs.split(","))
        if unknown := requested - languages:
            parser.error(f"no inventory for {', '.join(sorted(unknown))}")
        languages = requested
    for language in sorted(languages):
        inputs = files[language]
        mark = [revision, *[[p.name, p.stat().st_size, p.stat().st_mtime_ns] for _, p in inputs]]
        if sent.get(language) == mark:
            continue
        words = entries(inputs)
        body = snapshot(language, words)
        stamp = str(int(time.time()))
        signature = hmac.new(secret.encode(), stamp.encode() + b"." + body, hashlib.sha256).hexdigest()
        response = requests.put(args.backend.rstrip("/") + "/internal/lexicon/suggestion-index", data=body,
                                headers={"Content-Type": "application/octet-stream", "X-Almonium-Studio-Timestamp": stamp,
                                         "X-Almonium-Studio-Signature": signature}, timeout=600)
        response.raise_for_status()
        if response.json() != len(words):
            raise ValueError(f"{language}: incomplete suggestion index")
        print(f"{language}: {len(words)} suggestions", flush=True)
        if inputs:
            sent[language] = mark
        else:
            sent.pop(language)
        if args.state:
            pending = args.state.with_suffix(".tmp")
            pending.write_text(json.dumps(state))
            pending.replace(args.state)
        del words, body


if __name__ == "__main__":
    main()
