"""The dictionary's unique key is case-sensitive. Keep the language outside each per-language index."""
import json
from collections import defaultdict
from pathlib import Path
from tempfile import NamedTemporaryFile


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", dir=path.parent, delete=False, encoding="utf-8") as f:
        json.dump(value, f, ensure_ascii=False)
    Path(f.name).replace(path)


def read(path):
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def claims(entry):
    keys, names = [], []
    for lx in entry.get("lexemes") or []:
        keys.append([lx["lemma"], lx["pos"], lx["homograph"]])
        if lx["pos"] == "PROPN":
            names.append([lx["lemma"], lx["homograph"], [s["text"] for s in lx.get("spellings") or []]])
    return [keys, names]


def report(records):
    owners, conflicts, names = {}, {}, {}
    for stem, (keys, proper) in records.items():
        if proper:
            names[stem] = proper
        for lemma, pos, number in keys:
            key = lemma, pos, number
            other = owners.setdefault(key, stem)
            if other != stem:
                conflicts.setdefault(key, {other}).add(stem)
    return {"overlaps": [[*key, sorted(stems)] for key, stems in sorted(conflicts.items())],
            "names": names}


def path_for(out, lang):
    return out / "ingest-state" / f"{lang}.ownership.json"


def held(inventory):
    return {stem for _, _, _, stems in inventory.get("overlaps", []) for stem in stems}


def expected(lang, inventory, taken):
    """A spelling can legitimately return several different proper nouns."""
    names = defaultdict(set)
    blocked = held(inventory)
    for stem, proper in inventory.get("names", {}).items():
        if stem in blocked or f"{lang}/{stem}" not in taken:
            continue
        for lemma, number, spellings in proper:
            for spelling in (lemma, *spellings):
                names[lang, spelling].add((lemma, number))
    return names


def from_folder(folder):
    records = {}
    for path in folder.glob("*.json"):
        if not path.name.startswith("_"):
            records[path.stem] = claims(read(path))
    return report(records)


def inventory_for(out, folder):
    """Ingest refreshes the index. Build one for an already populated workspace on first use."""
    path = path_for(out, folder.name)
    if path.exists():
        return read(path)
    inventory = from_folder(folder)
    save(path, inventory)
    return inventory
