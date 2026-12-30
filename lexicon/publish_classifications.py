"""Publish a completed sense-classification export through the dictionary publisher."""
import argparse
import gzip
import hashlib
import hmac
import json
from pathlib import Path
import time

import requests

from studio_env import publisher_secret


def batches(folder, size=3000):
    manifest = json.loads((folder / "manifest.json").read_text())
    path = folder / "decisions.jsonl.gz"
    with path.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
    if manifest["pending"] or digest != manifest["decisions_sha256"]:
        raise ValueError("Incomplete or changed classification export")
    header = {"fingerprint": manifest["classifier_sha"]}
    for axis in ("topic", "function"):
        version, sha = manifest["taxonomies"][axis]
        header[axis] = {"version": version, "sha": sha}
    conflicts = set(manifest["conflicting_ids"])
    rows = []
    with gzip.open(path, "rt", encoding="utf8") as decisions:
        for line in decisions:
            record = json.loads(line)
            if record.get("conflicting_input") or record["sense_id"] in conflicts:
                continue
            rows.append(dict(key=record["sense_id"], sha=record["input_sha256"],
                             topics=record["topics"], functions=record["functions"]))
            if len(rows) == size:
                yield dict(header, rows=rows)
                rows = []
    if rows:
        yield dict(header, rows=rows)


def publish(session, backend, token, batch):
    data = json.dumps(batch, separators=(",", ":")).encode()
    timestamp = str(int(time.time()))
    signature = hmac.new(token.encode(), f"{timestamp}.".encode() + data, hashlib.sha256).hexdigest()
    response = session.post(backend.rstrip("/") + "/internal/lexicon/classifications", data=data,
                            headers={"X-Almonium-Studio-Timestamp": timestamp,
                                     "X-Almonium-Studio-Signature": signature,
                                     "Content-Type": "application/json"}, timeout=45, allow_redirects=False)
    response.raise_for_status()
    return response.json()["changed"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--backend", help="Omit for a dry run")
    args = parser.parse_args()
    total = changed = 0
    token = publisher_secret() if args.backend else None
    with requests.Session() as session:
        for i, batch in enumerate(batches(args.folder), 1):
            if args.backend:
                changed += publish(session, args.backend, token, batch)
            total += len(batch["rows"])
            if i % 25 == 0:
                print(f"{total} checked, {changed} changed", flush=True)
    print(f"Done. {total} checked, {changed} changed")


if __name__ == "__main__":
    main()
