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
  - the dictionary's check would keep the new entry out and takes the old one;
  - the repair step has a record of the file (a broken entry it is still mending: its record names the file by
    its text, so changing the text here would have the mend paid for again).

Run it after a change to the schema or to a rule, and after a pass that writes into the notes. It asks nothing of
a model and costs nothing.

Ingest does the same for one entry at a time (current, file_of): before it derives a new or changed entry it
brings the written file to today's shape and writes into it what a second look decided about the entry
(ingest_v4.apply_decisions) and the senses an editor approved for it from our books (with_sense). The step that
derives the clean entry runs no rule of its own (since 24 December 2026): it reads the file, so an entry is
never served in a shape its file does not have. The editor writes such a sense into the file itself the
moment it approves it (add_sense, from answer_book_gaps.py).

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
    its number, as a writer does. The identifiers ingest wrote into the file (ingest_v4.identified) and a sense's
    translations (translation_pass.py) are no rule's to read or change: they are set aside while the rules run and
    put back as they were."""
    new, done = copy.deepcopy(entry), Counter()
    for lexeme in new.get("lexemes") or []:
        if not isinstance(lexeme, dict):
            continue
        senses = lexeme.get("senses") if isinstance(lexeme.get("senses"), list) else []
        if any(not isinstance(sense, dict) for sense in senses):
            continue  # not an entry a writer of v4 wrote: the repair step's
        own = [sense.pop("id", None) for sense in senses]
        translated = [sense.pop("translations", None) for sense in senses]
        for n, sense in enumerate(senses, 1):
            sense["id"] = f"#{n}"
        done.update(ingest_v4.settle_lexeme(lang, lexeme, phrases))
        order = [sense.pop("id", None) for sense in lexeme.get("senses") or []]
        if order != [f"#{n}" for n in range(1, len(own) + 1)]:
            raise ValueError("a rule moved the senses")
        for n, uid in enumerate(own):
            if uid is not None:
                lexeme["senses"][n] = {"id": uid, **lexeme["senses"][n]}
            if translated[n] is not None:
                lexeme["senses"][n]["translations"] = translated[n]
        for form in lexeme.get("forms") or []:
            if isinstance(form, dict) and "sense_ids" in form:
                form["senses"] = sorted({*(form.get("senses") or []), *(int(i[1:]) for i in form.pop("sense_ids"))})
    return new, +done


def with_sense(entry, record, clean):
    """Put a sense an editor approved for an existing lexeme (book_additions.py: {"lexeme": the clean lexeme's id,
    "anchor": the id of the sense it was set beside, "sense": the sense}) into the written entry: at the end of
    the lexeme that holds the anchor's definition, or of the only lexeme with the clean one's lemma and part of
    speech. clean is the clean entry the editor read. True when the entry holds the sense, now or already."""
    parent = next((lexeme for lexeme in (clean or {}).get("lexemes") or [] if lexeme.get("id") == record.get("lexeme")), None)
    if parent is None:
        return False
    same = [lexeme for lexeme in entry.get("lexemes") or []
            if isinstance(lexeme, dict) and lexeme.get("lemma") == parent.get("lemma") and lexeme.get("pos") == parent.get("pos")]
    anchor = next((sense.get("definition") for sense in parent.get("senses") or [] if sense.get("id") == record.get("anchor")), None)
    said = ingest_v4.norm(record["sense"]["definition"])
    if any(ingest_v4.norm(sense.get("definition")) == said for lexeme in same for sense in lexeme.get("senses") or []):
        return True
    beside = [lexeme for lexeme in same
              if anchor and any(ingest_v4.norm(sense.get("definition")) == ingest_v4.norm(anchor) for sense in lexeme.get("senses") or [])]
    target = beside[0] if len(beside) == 1 else same[0] if len(same) == 1 else None
    if target is None:
        return False
    target.setdefault("senses", []).append(dict(record["sense"]))
    return True


class Unsettled(ValueError):
    """A second run of the rules would change the entry again: a fault of a rule, not of the file."""


def current(lang, entry, phrases=None, decisions=None, duplicates=None, additions=None, clean=None, left=None, told=None):
    """The entry as its file should hold it now, or None when the file is current: what a second look decided
    about it set where the entry still has the value the decision was made about, the senses an editor approved
    for it from our books put in (with_sense; clean is the entry's last clean copy, which names their lexeme), and
    the rules run. A decision names a lexeme by its place among the ones ingest keeps, so the ones ingest drops
    (not the headword's, or written under another headword: duplicates) are counted out. An approved sense that
    finds no lexeme is added to left, if given, and what the rules and the decisions did is added to told
    (a Counter), if given. Unsettled when a second run would change the entry again."""
    new = copy.deepcopy(entry)
    for record in additions or []:
        if not with_sense(new, record, clean) and left is not None:
            left.append(record)
    if decisions:
        kept = [lexeme for index, lexeme in enumerate(new.get("lexemes") or [])
                if isinstance(lexeme, dict) and ingest_v4.is_own(new["headword"], lexeme) and not (duplicates and index in duplicates)]
        facts = ingest_v4.apply_decisions(lang, {"lexemes": kept}, decisions)
        if told is not None and facts:
            told["facts_settled"] += facts
    new, done = shaped(lang, new, phrases)
    if new == entry:
        return None
    if shaped(lang, new, phrases)[0] != new:
        raise Unsettled("a second run of the rules would change the entry again")
    if told is not None:
        told.update(done)
    return new


def chosen(lang, headword):
    """(entry, path) of the word's written entry as ingest chooses it among the writers' (ingest_v4.load_raw), or
    None."""
    found = None
    for folder in dictionary_folders(lang, ingest_v4.OUT):
        path = folder / f"{headword}.json"
        try:
            entry = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None
        except json.JSONDecodeError:
            continue
        if not isinstance(entry, dict) or "error" in entry or "headword" not in entry:
            continue
        if found and (found[0].get("lexemes") or not entry.get("lexemes")):
            continue
        found = (entry, path)
    return found


def add_sense(lang, headword, record, clean):
    """Write a sense an editor approved from our books into the word's written file (with_sense). The path when
    the file holds the sense, None when it has no lexeme for it."""
    found = chosen(lang, headword)
    if not found:
        return None
    entry, path = found
    new = copy.deepcopy(entry)
    if not with_sense(new, record, clean):
        return None
    if new != entry:
        path.write_text(text_of(new), encoding="utf-8")
    return path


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


def refused(lang, entry, meta):
    """Whether the dictionary's check would keep out the clean entry of this written one; an entry that cannot be
    derived at all is one it would."""
    try:
        return bool(repair_v4.clean_faults(lang, ingest_v4.clean_entry(lang, copy.deepcopy(entry), meta, review=False)))
    except repair_v4.PROGRAM_FAULTS:
        # The program's fault, not the entry's: "refused" for the new shape and the old alike would let the new
        # one through unchecked. The pass counts the entry as left and writes nothing (`run`).
        raise
    except Exception:
        return True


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
                    if refused(lang, new, meta) and not refused(lang, entry, meta):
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
