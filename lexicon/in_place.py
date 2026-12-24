"""Every written entry in today's shape, in its own file.

An entry file is not a record of what a writer once answered: it is the entry, and it is kept in the shape the
schema and the rules have today (the owner, 24 December 2026: "We need all those entries fixed in place, updated
to the latest schema, and served without any additional structure, tables, rules"; "If we are releasing a new
schema, we should just do a pass over existing entries and update them"). What an entry was before is in the
data repository's history.

This is that pass. For every written entry it runs the rules that bring a lexeme to today's shape
(ingest_v4.settle_lexeme: a key under the name it has now, the sounds as the dictionary writes them, a note's
clause in the field that says it, the frames respelled and split) and writes the result into the file. A file is
left alone, and counted, when:

  - the rules change nothing (it is in shape already);
  - a second run would change it again (a rule that does not settle is a fault of the rule, not of the file);
  - the entry the dictionary would be sent is not the same before and after (the pass moves what ingest did into
    the file; it must not change what is served);
  - the dictionary's check would keep the new entry out and takes the old one;
  - the repair step has a record of the file (a broken entry it is still mending: its record names the file by
    its text, so changing the text here would have the mend paid for again).

Run it after a change to the schema or to a rule, and after a pass that writes into the notes. It asks nothing of
a model and costs nothing.

Ingest does the same for one entry at a time (current, file_of): before it derives a new or changed entry it
brings the written file to today's shape and writes into it what a second look decided about the entry
(ingest_v4.apply_decisions), so that an entry is never served in a shape its file does not have.

Usage (from the studio repository root):
  in_place.py [--langs en,de,fr,es,it,pt] [--dry-run] [--show N]
"""
import argparse, copy, json, sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ingest_v4  # noqa: E402
import note_links  # noqa: E402
import repair_v4  # noqa: E402
from prompting import dictionary_folders  # noqa: E402

OUT = ingest_v4.OUT


def shaped(lang, entry, phrases=None):
    """(the entry as it should stand in its file, what the rules did). A form a rule ties to one sense names it by
    its number, as a writer does: the identifiers ingest gives are not the file's."""
    new, done = copy.deepcopy(entry), Counter()
    for lexeme in new.get("lexemes") or []:
        if not isinstance(lexeme, dict):
            continue
        senses = lexeme.get("senses") if isinstance(lexeme.get("senses"), list) else []
        if any(not isinstance(sense, dict) or "id" in sense for sense in senses):
            continue  # not an entry a writer of v4 wrote: the repair step's
        for n, sense in enumerate(senses, 1):
            sense["id"] = f"#{n}"
        done.update(ingest_v4.settle_lexeme(lang, lexeme, phrases))
        order = [sense.pop("id", None) for sense in lexeme.get("senses") or []]
        if order != [f"#{n}" for n in range(1, len(order) + 1)]:
            raise ValueError("a rule moved the senses")
        for form in lexeme.get("forms") or []:
            if isinstance(form, dict) and "sense_ids" in form:
                form["senses"] = sorted({*(form.get("senses") or []), *(int(i[1:]) for i in form.pop("sense_ids"))})
    return new, +done


def current(lang, entry, phrases=None, decisions=None, duplicates=None):
    """The entry as its file should hold it now, or None when the file is current: what a second look decided
    about it set where the entry still has the value the decision was made about, and the rules run. A decision
    names a lexeme by its place among the ones ingest keeps, so the ones ingest drops (not the headword's, or
    written under another headword: duplicates) are counted out. None, too, when a second run would change the
    entry again."""
    new = copy.deepcopy(entry)
    if decisions:
        kept = [lexeme for index, lexeme in enumerate(new.get("lexemes") or [])
                if isinstance(lexeme, dict) and ingest_v4.is_own(new["headword"], lexeme) and not (duplicates and index in duplicates)]
        ingest_v4.apply_decisions(lang, {"lexemes": kept}, decisions)
    new, _ = shaped(lang, new, phrases)
    if new == entry or shaped(lang, new, phrases)[0] != new:
        return None
    return new


def file_of(lang, headword, entry):
    """The written file that holds exactly this entry, if one does."""
    for folder in dictionary_folders(lang, ingest_v4.OUT):
        path = folder / f"{headword}.json"
        try:
            if path.is_file() and json.loads(path.read_text(encoding="utf-8")) == entry:
                return path
        except json.JSONDecodeError:
            continue
    return None


def served(lang, entry, meta, phrases):
    """What the dictionary would be sent for the entry, without the counts of what the rules still had to do."""
    clean = ingest_v4.clean_entry(lang, copy.deepcopy(entry), meta, additions=[], review=False, phrases=phrases)
    return {key: value for key, value in clean.items() if key not in ingest_v4.REPORTED}


def text_of(entry):
    return json.dumps(entry, ensure_ascii=False, indent=1) + "\n"


def run(langs, dry_run=False, show=0):
    counts, shown = Counter(), []
    for lang in langs:
        written = note_links.known((headword, entry) for headword, (entry, _) in ingest_v4.load_raw(lang).items())
        for folder in dictionary_folders(lang, OUT):
            writer = folder.parent.name
            for path in sorted(folder.glob("*.json")):
                if path.name.endswith(".meta.json"):
                    continue
                before = path.read_text(encoding="utf-8")
                try:
                    entry = json.loads(before)
                except json.JSONDecodeError:
                    continue
                if not isinstance(entry, dict) or "error" in entry or "headword" not in entry or not entry.get("lexemes"):
                    continue  # an error kept as a file, or a refusal: nothing to shape
                counts[lang, "entries"] += 1
                if repair_v4.record_path(OUT, writer, lang, path.stem).is_file():
                    counts[lang, "left: the repair step has a record of it"] += 1
                    continue  # its record names the file by its text: changed here, the mend would be bought again
                phrases = note_links.linked(entry, lang, written)
                try:
                    new, done = shaped(lang, entry, phrases)
                    if new == entry:
                        continue
                    if shaped(lang, new, phrases)[0] != new:
                        counts[lang, "left: a second run would change it again"] += 1
                        shown.append((lang, path.stem, "second run"))
                        continue
                    meta_path = path.with_name(path.stem + ".meta.json")
                    meta = {**(json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}), "writer": writer}
                    was, now = served(lang, entry, meta, phrases), served(lang, new, meta, phrases)
                    if was != now:
                        counts[lang, "left: what is served would change"] += 1
                        shown.append((lang, path.stem, "served"))
                        continue
                    if repair_v4.clean_faults(lang, now) and not repair_v4.clean_faults(lang, was):
                        counts[lang, "left: the dictionary's check would keep it out"] += 1
                        continue
                except Exception as broken:  # an entry the rules cannot read is the repair step's
                    counts[lang, f"left: {type(broken).__name__}"] += 1
                    shown.append((lang, path.stem, f"{type(broken).__name__}: {str(broken)[:80]}"))
                    continue
                counts[lang, "files changed" if not dry_run else "files that would change"] += 1
                for name, n in done.items():
                    counts[lang, f"  {name}"] += n
                if not dry_run:
                    path.write_text(text_of(new), encoding="utf-8")
    return counts, shown[:show] if show else []


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--langs", default="en,de,fr,es,it,pt")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--show", type=int, default=0, help="name this many of the files left alone, with the reason")
    a = ap.parse_args()
    counts, shown = run(a.langs.split(","), a.dry_run, a.show)
    for (lang, name), n in sorted(counts.items(), key=lambda item: (item[0][0], item[0][1].startswith("  "), item[0][1])):
        print(f"{lang} {name}: {n:,}")
    for lang, headword, why in shown:
        print(f"  {lang}/{headword}: {why}")
