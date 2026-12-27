"""Find the written entries that are broken and mend them, cheapest way first.

A writer's answer can be an entry the schema does not allow: a key that had another name under an older
prompt, a label outside the list, a field put where it does not belong, a lexeme without a pronunciation.
The Claude writer keeps such an answer as an error file and never asks for the word again; another writer's
is taken for an entry and refused by the backend at every publish. Either way the word is missing from the
dictionary and nothing said so. This step looks at every written file and, for a broken one, tries in order:

  a rule, free      (ingest_v4.py has most of them already and an entry is judged by what ingest makes of
                    it.) Here: a key renamed to the name it has now; then whatever the schema does not allow and the entry
                    may lack is taken out, one place at a time, only where taking it out leaves fewer faults. A
                    rule never writes a value: it cannot give a lexeme the pronunciation it lacks.
  an amend, cents   the writer's own model is shown its entry and the faults by place, and answers with
                    operations on those places only (entry_patch.py), which are applied and checked again.
  a rewrite         the word is asked for once more, whole, as a writer asks.

and gives the word up, on record, when the rewrite is broken too.

A mended entry is written into the written file itself, in today's shape, in place of the broken one, and the
file's meta says how it was mended and what that cost (into_file). The file is the entry: nothing beside it
makes it one (the owner, 24 December 2026: "no permanently broken entries that are only displayed correctly
because we have some rule"; until that day the mended entry lived in a record and ingest took it in place of
the file). What the file held before is in the data repository's history.

A record, out/repair/<writer>/<lang>/<headword>.json, stands only for a word that is still broken: waiting
for a paid mend, with what was tried and paid so far, or given up. Such a word is left out of the dictionary
(apply_records), so a backend is sent healthy entries only. Records are shared through the data repository.
One machine mends a file, the one that wrote it, so that a word is not paid for twice. How many were mended,
by which step and at what cost is counted in out/repair/_mended.<machine>.json; what this machine has checked
is remembered in out/repair-state/, its own.

Usage: repair_v4.py [--langs en,de] [--mend N] [--day N] [--seat claude:opus:high] [--all]
       (run from the studio repository root; without --mend nothing is paid for. --mend is the most calls
       of one run and --day of one day, 100 unless said: a fault that breaks every answer cannot run away.)
       systemd/almonium-lexicon-repair.* runs it every ten minutes on the machine that mends.
"""
import argparse, copy, hashlib, json, os, sys, time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import jsonschema  # noqa: E402
from current_models import seat  # noqa: E402
from entry_patch import PatchError, apply_ops  # noqa: E402
from prompting import TARGET_LANGUAGES, dictionary_folders  # noqa: E402

HERE = Path(__file__).resolve().parent
OUT = Path(os.environ.get("LEXICON_OUT") or HERE / "out")
RECORDS = "repair"  # out/repair/<writer>/<lang>/<headword>.json, in the data repository: the words still broken
CHECKED = "repair-state"  # out/repair-state/<lang>.json, this machine's
LANGS = TARGET_LANGUAGES
SEAT = seat("claude:opus:high")  # the dictionary's writer: one model for every mend, whatever it is
MENDED, AMENDED, REWRITTEN, WAITING, GIVEN_UP = "mended by a rule", "amended", "rewritten", "waiting", "given up"
HEALTHY = (MENDED, AMENDED, REWRITTEN)
# What a check raises when a file of the program is missing or does not load: not a fault of the entry in hand.
# Whatever asks whether an entry is sound lets these through, so the run stops and judges nothing (see `faults`).
PROGRAM_FAULTS = (OSError, ImportError, SyntaxError)
COVERED = "another writer's entry stands"  # counted, not a state: the broken entry is left as it is
# keys an older prompt named otherwise: {place the item is in: {old name: name now}}
RENAMED = {"spellings": {"spelling": "text"}}
# a part of speech under another tag set's name for it
POS_NAMED = {"INTERJ": "INTJ", "ADVERB": "ADV", "ADJECTIVE": "ADJ", "PREP": "ADP", "PREPOSITION": "ADP", "PRONOUN": "PRON",
             "DETERMINER": "DET", "NUMERAL": "NUM", "PARTICLE": "PART", "INTERJECTION": "INTJ", "PROPER_NOUN": "PROPN"}
OPS_SCHEMA = {
    "type": "object", "required": ["ops"], "additionalProperties": False,
    "properties": {"ops": {"type": "array", "items": {
        "type": "object", "required": ["op", "path"], "additionalProperties": False,
        "properties": {"op": {"type": "string", "enum": ["replace", "add", "remove"]},
                       "path": {"type": "string", "description": "a JSON Pointer from the entry's root, e.g. /lexemes/0/pos"},
                       "value_json": {"type": "string", "description": "the value as JSON text; left out for remove"}}}}},
}

# EntrySchema.UN_REGIONS in the backend: the UN areas a region may name besides a country
BACKEND_UN_REGIONS = {"419", "029", "005", "013", "021", "150", "002", "142", "009"}
# LanguageVariety in the backend: the varieties its catalogue has (a test holds the two lists together)
BACKEND_VARIETIES = {"ar-EG", "de-AT", "de-CH", "de-DE", "en-AU", "en-GB", "en-IN", "en-US", "es-AR", "es-CO", "es-ES", "es-MX", "fr-BE", "fr-CA",
                     "fr-CH", "fr-FR", "it-IT", "ja-JP", "ko-KR", "nl-BE", "nl-NL", "pl-PL", "pt-BR", "pt-PT", "ru-RU", "sv-SE", "sw-KE",
                     "tr-TR", "uk-UA", "zh-CN", "zh-TW"}
_validator, _schema_text = [], []


def validator():
    """The schema the backend validates a publication with (published_schema.py derives it from the writers')."""
    if not _validator:
        import published_schema
        schema = published_schema.published()
        _schema_text.append(json.dumps(schema, ensure_ascii=False, sort_keys=True))
        _validator.append(jsonschema.Draft202012Validator(schema))
    return _validator[0]


def cleaned(lang, entry, meta=None):
    """The clean entry ingest derives from a written one, by itself: what a backend would be sent. The entry is
    judged in today's shape (in_place.shaped: what ingest writes into its file before it derives it), so a key an
    older prompt named otherwise is not a fault to pay a mend for."""
    import in_place
    import ingest_v4
    return ingest_v4.clean_entry(lang, in_place.shaped(lang, entry)[0], meta or {"writer": "repair"})


def pointer(path):
    return "/" + "/".join(str(step) for step in path) if path else "/"


def region_faults(lang, entry):
    """The backend's own rule beside the schema (EntrySchema.isRegionOf): a region is the language with a
    country or one of the UN areas it lists."""
    found = []
    for i, lexeme in enumerate(entry.get("lexemes") or []):
        for s, sense in enumerate((lexeme or {}).get("senses") or []):
            for r, region in enumerate((sense or {}).get("regions") or []):
                code = region if isinstance(region, str) else (region or {}).get("variety")
                area = code[len(lang) + 1:] if isinstance(code, str) and code.startswith(lang + "-") else ""
                if not ((len(area) == 2 and area.isalpha() and area.isupper()) or area in BACKEND_UN_REGIONS):
                    found.append((["lexemes", i, "senses", s, "regions", r], f"{code} is not {lang} with a country or a UN area"))
    return found


def variety_faults(lang, entry):
    """The backend's other rule (EntrySchema.strayPlaces): wherever an entry names a variety, it is one the
    catalogue has for the language."""
    named = []
    for i, lexeme in enumerate(entry.get("lexemes") or []):
        if not isinstance(lexeme, dict):
            continue
        here = ["lexemes", i]
        for place in ("spellings", "forms"):
            for k, item in enumerate(lexeme.get(place) or []):
                if isinstance(item, dict):
                    named += [(here + [place, k, "varieties", v], variety) for v, variety in enumerate(item.get("varieties") or [])]
                    if place == "forms" and isinstance(item.get("ipa"), dict):
                        named += [(here + [place, k, "ipa", variety], variety) for variety in item["ipa"]]
        if isinstance((lexeme.get("grammar") or {}).get("by_variety"), dict):
            named += [(here + ["grammar", "by_variety", variety], variety) for variety in lexeme["grammar"]["by_variety"]]
        named += [(here + ["pronunciations", k], (spoken or {}).get("variety")) for k, spoken in enumerate(lexeme.get("pronunciations") or [])]
    return [(path, f"{variety} is not a variety of {lang}") for path, variety in named
            if not (isinstance(variety, str) and variety.startswith(lang + "-") and variety in BACKEND_VARIETIES)]


def faults(lang, entry, meta=None):
    """Every fault of a written entry as (path, message): what the backend's schema and its region rule say of
    the clean entry ingest derives from it. The places are the clean entry's, which are the written one's
    wherever ingest dropped no lexeme before them."""
    if not isinstance(entry, dict) or not isinstance(entry.get("lexemes", []), list):
        return [([], "not an entry")]
    try:
        clean = cleaned(lang, entry, meta)
    except PROGRAM_FAULTS:
        # Not the entry's fault: a file of the program is missing or does not load. On 22 December 2026 a scan ran
        # on a checkout with a half-made change (a table ingest reads was not there yet), 13,847 sound entries were
        # recorded as broken, the server kept 13,167 of them out, and the paid step began to mend them. Stop.
        raise
    except Exception as broken:  # ingest reads what writers write; what it cannot read is a fault of the entry
        return [([], f"ingest cannot read it ({type(broken).__name__}: {str(broken)[:120]})")]
    return clean_faults(lang, clean)


def schema_mark():
    """Tells one schema, read by one version of the reader, from another: a clean entry found without fault under
    this mark need not be read against the schema again while its text stays what it was (ingest_v4.ingest)."""
    import hashlib

    validator()
    return hashlib.sha256(f"{jsonschema.__version__}\n{_schema_text[0]}".encode("utf-8")).hexdigest()[:16]


def clean_faults(lang, clean, schema_read=False):
    """The faults of a clean entry, for ingest too: it keeps an entry with any out of what is published.
    schema_read says this very text was read against this schema before and had no fault (schema_mark)."""
    found = [] if schema_read else [(list(error.absolute_path), error.message[:200]) for error in validator().iter_errors(clean)]
    return sorted(found, key=lambda fault: pointer(fault[0])) + region_faults(lang, clean) + variety_faults(lang, clean)


def stamp(lang, entry):
    """What every writer records beside an entry it has just written, the same for each of them: the machine
    it was written on, and what the dictionary's check says of it. The entry is kept either way and the repair
    step mends it; a writer never judges by a check of its own."""
    import socket

    told = {"written_on": socket.gethostname()}
    try:
        told["faults"] = said(faults(lang, entry))
    except Exception as broken:  # an answer that was paid for is never lost to the check
        told["faults"] = [f"the check could not run: {type(broken).__name__}: {str(broken)[:120]}"]
    return told


def said(found):
    return [f"{pointer(path)}: {message}" for path, message in found]


def at(doc, path):
    for step in path:
        doc = doc[step]
    return doc


def by_rule(lang, entry):
    """(the entry with what a rule can mend mended, what was done). A rule renames a key to the name it has
    now, or takes out what is not allowed where taking it out leaves fewer faults; it writes no value."""
    doc, done = copy.deepcopy(entry), []
    for i, lexeme in enumerate(doc.get("lexemes") or []):
        if isinstance(lexeme, dict) and lexeme.get("pos") in POS_NAMED:
            done.append(f"/lexemes/{i}/pos: {lexeme['pos']} is {POS_NAMED[lexeme['pos']]}")
            lexeme["pos"] = POS_NAMED[lexeme["pos"]]
        for place, names in RENAMED.items():
            for k, item in enumerate((lexeme or {}).get(place) or []):
                for old, new in names.items():
                    if isinstance(item, dict) and old in item and new not in item:
                        item[new] = item.pop(old)
                        done.append(f"/lexemes/{i}/{place}/{k}: {old} renamed {new}")
    for _ in range(40):  # each round takes one thing out; an entry has a handful of faults at most
        found = faults(lang, doc)
        if not found:
            break
        taken = None
        for path, message, why in removable(lang, doc):
            if fewer_without(lang, doc, path, len(found)):
                taken = path
                del at(doc, path[:-1])[path[-1]]
                done.append(f"{pointer(path)}: taken out ({why}: {message[:90]})")
                break
        if taken is None:
            break  # nothing more a rule may take out
    return doc, done


# what a schema fault must be for a rule to take the value out: the value is there and is not allowed. A value
# that is missing (required, minItems) is never a rule's to settle.
NOT_ALLOWED = ("enum", "pattern", "type", "const", "format", "maxLength", "maxItems", "minLength", "minimum", "maximum", "anyOf", "oneOf")
WHOLE = ("lexemes", "senses")  # a rule takes out a label or a field, never a lexeme or a sense


def removable(lang, doc):
    """The places a rule may try to take out of a written entry, each (path, the fault, the kind of fault):
    where the clean entry holds a value the schema does not allow, and the written one has that place too."""
    try:
        clean = cleaned(lang, doc)
    except Exception:
        return
    found = []
    for error in validator().iter_errors(clean):
        path = list(error.absolute_path)
        if error.validator == "additionalProperties" and isinstance(error.instance, dict):
            known = set(error.schema.get("properties") or {})
            found += [(path + [key], error.message[:200], "the schema has no such field there") for key in error.instance if key not in known]
        elif error.validator in NOT_ALLOWED and path and not (len(path) >= 2 and path[-2] in WHOLE):
            found.append((path, error.message[:200], "not a value the schema allows"))
    found += [(path, message, "not a region the dictionary has") for path, message in region_faults(lang, clean)]
    # a pronunciation in a variety the catalogue lacks is not taken out: it may be the lexeme's only one
    found += [(path, message, "not a variety the dictionary has") for path, message in variety_faults(lang, clean) if "pronunciations" not in path]
    for path, message, why in found:
        try:
            at(doc, path)
        except (KeyError, IndexError, TypeError):
            continue  # ingest made that place; it is not the written entry's to take out
        yield path, message, why
        if len(path) >= 2 and isinstance(at(doc, path[:-1]), list) and len(at(doc, path[:-1])) == 1:
            yield path[:-1], message, why  # the only item of a list: the list goes with it


def fewer_without(lang, doc, path, now):
    trial = copy.deepcopy(doc)
    try:
        del at(trial, path[:-1])[path[-1]]
    except (KeyError, IndexError, TypeError):
        return False
    return len(faults(lang, trial)) < now


# ------------------------------------------------------------------------------------------------ records

def sha(data):
    return hashlib.sha256(data).hexdigest()[:12]


def record_path(out, writer, lang, headword):
    return out / RECORDS / writer / lang / f"{headword}.json"


def records(lang, out=None):
    """Every record of the language whose written file is still the one it was made for."""
    out = out or OUT
    for path in sorted((out / RECORDS).glob(f"*/{lang}/*.json")):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
            written = out / record["of"]["path"]
            if sha(written.read_bytes()) == record["of"]["sha"]:
                yield record
        except (OSError, KeyError, json.JSONDecodeError):
            continue


def apply_records(lang, raw, out=None):
    """For ingest: raw (headword -> (entry, meta)) with the words still broken taken out, another writer's
    healthy entry standing in where there is one. Also says which were taken out: {headword: its faults}.
    A mended word needs nothing here: its file holds the mended entry."""
    out = out or OUT
    withheld = {}
    for record in records(lang, out):
        headword, writer = record["headword"], record["writer"]
        standing = raw.get(headword)
        if standing is not None and standing[1].get("writer") != writer:
            continue  # another writer's entry is the word's
        if standing is not None:
            del raw[headword]
            other = another_writers(lang, headword, writer, out)
            if other:
                raw[headword] = other
            else:
                withheld[headword] = record.get("faults") or [record["state"]]
        else:
            withheld[headword] = record.get("faults") or [record["state"]]
    return raw, withheld


def another_writers(lang, headword, but, out):
    """A healthy entry of the word by a writer other than the one whose entry is broken, if there is one."""
    for folder in dictionary_folders(lang, out):
        path = folder / f"{headword}.json"
        if folder.parent.name == but or not path.is_file():
            continue
        try:
            entry = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        if isinstance(entry, dict) and entry.get("lexemes") and "error" not in entry and not faults(lang, entry):
            meta_path = path.with_name(f"{headword}.meta.json")
            meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else {}
            return entry, {**meta, "writer": folder.parent.name}
    return None


def candidate(doc):
    """The entry a written file holds: itself, or the answer an error file kept."""
    if not isinstance(doc, dict):
        return None
    if "error" not in doc:
        return doc
    kept = doc.get("raw")
    if isinstance(kept, str):
        try:
            kept = json.loads(kept[kept.index("{"):kept.rindex("}") + 1])
        except ValueError:
            return None
    return kept if isinstance(kept, dict) and "lexemes" in kept else None


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# an entry is mended by the machine that wrote it, so no machine shares one half made and no word is paid for
# twice. What cloud sessions wrote has no machine to come back to: the laptop keeps those.
KEEPER = {"cloud": "yoga"}


def here():
    import socket

    return socket.gethostname()


def mine(written):
    """Whether the written entry at this path is this machine's to mend: its record names this machine, or no
    machine yet (a writer started before 3 December 2026 writes none, and the sync names it before it shares)."""
    try:
        named = json.loads(written.with_name(written.stem + ".meta.json").read_text(encoding="utf-8")).get("written_on")
    except (OSError, json.JSONDecodeError, AttributeError):
        named = None
    return named is None or KEEPER.get(named, named) == here()


def tally_path(out):
    return out / RECORDS / f"_mended.{here()}.json"


def tally(out):
    """What this machine has mended and written into files: {"mended": {lang: {outcome: n}}, "cost_usd": x,
    "calls": {day: paid calls of the mends that day}}."""
    try:
        return json.loads(tally_path(out).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"mended": {}, "cost_usd": 0.0, "calls": {}}


def into_file(out, record, entry, state, told=None):
    """The mended entry takes the broken one's place in the written file, in today's shape (in_place.shaped), and
    the file's meta says how it was mended and what the mend cost. No record is left: the file is the entry.
    Returns the file's path."""
    import in_place  # here, since it reads this module

    lang, written = record["language"], out / record["of"]["path"]
    meta_path = written.with_name(written.stem + ".meta.json")
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        meta = {}
    try:
        shaped, _ = in_place.shaped(lang, entry)
        if not faults(lang, shaped, {**meta, "writer": record["writer"]}):
            entry = shaped
    except Exception:  # an entry the rules cannot read stands as it was mended
        pass
    steps = record.get("steps") or []
    cost = sum(one.get("cost_usd") or 0 for one in steps)
    meta = {**meta, **(told or {}), "repair": state, **({"repair_cost_usd": round(cost, 6)} if cost else {}), "faults": []}
    written.write_text(json.dumps(entry, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    record_path(out, record["writer"], lang, record["headword"]).unlink(missing_ok=True)
    counted = tally(out)
    of_lang = counted["mended"].setdefault(lang, {})
    of_lang[state] = of_lang.get(state, 0) + 1
    counted["cost_usd"] = round(counted.get("cost_usd", 0) + cost, 6)
    for one in steps:
        day = str(one.get("at"))[:10]
        counted["calls"][day] = counted["calls"].get(day, 0) + 1
    tally_path(out).parent.mkdir(parents=True, exist_ok=True)
    tally_path(out).write_text(json.dumps(counted, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return written


def scan(lang, out=None, everything=False):
    """Look at every written file of the language that changed since it was last looked at. A broken one a rule
    can mend is mended in its file; for any other a record is written: waiting. Counts by outcome."""
    out = out or OUT
    seen_path = out / CHECKED / f"{lang}.json"
    code = sha((HERE / "entry.schema.v4.json").read_bytes() + Path(__file__).read_bytes())
    seen = json.loads(seen_path.read_text(encoding="utf-8")) if seen_path.is_file() and not everything else {}
    if seen.get("code") != code:
        seen = {"code": code, "files": {}}
    counts, files = Counter(), {}
    for folder in dictionary_folders(lang, out):
        writer = folder.parent.name
        for path in sorted(folder.glob("*.json")):
            if path.name.endswith(".meta.json"):
                continue
            relative = str(path.relative_to(out))
            stat = path.stat()
            mark = [stat.st_mtime_ns, stat.st_size]
            if seen["files"].get(relative) == mark:
                files[relative] = mark
                continue
            if not mine(path):  # another machine's: it mends it and shares the record
                files[relative] = mark
                continue
            data = path.read_bytes()
            try:
                doc = json.loads(data)
            except json.JSONDecodeError:
                doc = {"error": "not JSON"}
            entry = candidate(doc)
            target = record_path(out, writer, lang, path.stem)
            healthy = isinstance(doc, dict) and "error" not in doc and not faults(lang, doc)
            if healthy:  # an entry, or a refusal with its reason
                if target.is_file():
                    target.unlink()  # written again since, and well
                files[relative] = mark
                continue
            of = {"path": relative, "sha": sha(data)}
            old = json.loads(target.read_text(encoding="utf-8")) if target.is_file() else None
            if old and old.get("of") == of and old.get("steps"):
                counts[old["state"]] += 1  # what was paid for it stands
                files[relative] = mark
                continue
            record = {"headword": path.stem, "language": lang, "writer": writer, "of": of, "found": now(), "steps": [],
                      "was": "an answer kept as an error" if "error" in doc else "an entry the schema does not allow"}
            if entry is None:
                record.update(state=WAITING, faults=[f"/: {str(doc.get('error'))[:160]}"], rules=[])
            else:
                mended, done = by_rule(lang, entry)
                left = faults(lang, mended)
                record.update(state=WAITING if left else MENDED, faults=said(faults(lang, entry)), rules=done)
                if left:
                    record["left"] = said(left)
                else:  # a rule mended it: the file holds the mended entry from now on
                    stat = into_file(out, record, mended, MENDED).stat()
                    counts[MENDED] += 1
                    files[relative] = [stat.st_mtime_ns, stat.st_size]
                    continue
            write_record(out, record)
            counts[record["state"]] += 1
            files[relative] = mark
    seen_path.parent.mkdir(parents=True, exist_ok=True)
    seen_path.write_text(json.dumps({"code": code, "files": files}), encoding="utf-8")
    return counts


def write_record(out, record):
    path = record_path(out, record["writer"], record["language"], record["headword"])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


# ------------------------------------------------------------------------------------------- paid mending

def ask(seat, user, system, schema, purpose):
    import review_v4
    return review_v4.ask_gateway(seat, user, system, schema, purpose=purpose, prompt_cache=True)


def amend(lang, entry, left, seat, system, asking=ask):
    """(the entry with the model's operations applied, what the call used). The model sees its entry and the
    faults by place, and answers for those places only."""
    user = (
        f"Language: {lang}\nHeadword: {entry.get('headword')}\n\n"
        "This entry was written for the dictionary and does not pass its schema. Mend only the places named "
        "below, by the rules you write entries by, and leave everything else as it is. Answer with operations: "
        'each {"op": "replace" | "add" | "remove", "path": a JSON Pointer from the entry\'s root, "value_json": '
        "the new value as JSON text}. To give a list an item, add at the list's path followed by /- (its end).\n\n"
        "Faults:\n" + "\n".join(f"- {fault}" for fault in left) + "\n\nEntry:\n" + json.dumps(entry, ensure_ascii=False)
    )
    answer, usage = asking(seat, user, system, OPS_SCHEMA, "lexicon_repair")
    ops = []
    for op in answer.get("ops") or []:
        one = {"op": op.get("op"), "path": op.get("path") or ""}
        if op.get("op") != "remove":
            one["value"] = json.loads(op.get("value_json") or "null")
        ops.append(one)
    return apply_ops(entry, ops), usage


def rewrite(lang, headword, seat, system, asking=ask):
    """(the word written again, whole, as a writer asks for it; what the call used)."""
    from wordfreq import zipf_frequency

    from prompting import user_prompt, writer_schema

    row = {"headword": headword, "zipf": round(zipf_frequency(headword, lang), 2), "set": "repair"}
    return asking(seat, user_prompt(lang, row), system, writer_schema(), "lexicon_entry")


def step(kind, seat, usage, left):
    return {"kind": kind, "at": now(), "on": here(), "seat": seat, "cost_usd": (usage or {}).get("cost_usd"), "account": (usage or {}).get("account"),
            "output_tokens": (usage or {}).get("output"), "ok": not left, **({"left": left} if left else {})}


def mend(lang, limit, seat=SEAT, out=None, asking=ask):
    """Up to `limit` paid calls on the language's waiting words: an amend first where there is an entry to
    amend, then one rewrite, then the word is given up. Returns (calls made, counts by outcome)."""
    from prompting import system_prompt

    out = out or OUT
    calls, counts, system = 0, Counter(), None
    for record in list(records(lang, out)):
        if record["state"] != WAITING:
            continue
        if another_writers(lang, record["headword"], record["writer"], out):
            continue  # the word has a healthy entry: nothing is bought for the broken one
        if not mine(out / record["of"]["path"]):
            continue
        written = json.loads((out / record["of"]["path"]).read_text(encoding="utf-8"))
        entry = candidate(written)
        healthy = None
        while record["state"] == WAITING and calls < limit:
            kinds = [one["kind"] for one in record["steps"]]
            system = system or system_prompt(lang)
            try:
                if entry is not None and "amend" not in kinds:
                    kind = "amend"
                    started, _ = by_rule(lang, entry)
                    mended, usage = amend(lang, started, said(faults(lang, started)), seat, system, asking)
                elif "rewrite" not in kinds:
                    kind = "rewrite"
                    mended, usage = rewrite(lang, record["headword"], seat, system, asking)
                else:
                    record["state"] = GIVEN_UP
                    break
                mended, _ = by_rule(lang, mended)
                left = said(faults(lang, mended))
            except (PatchError, json.JSONDecodeError, KeyError, TypeError) as unfit:  # an answer that cannot be applied
                mended, usage, left = None, None, [f"the answer could not be used: {str(unfit)[:160]}"]
            except Exception as broken:
                import review_v4  # here and not at the top: the scan and the rules need none of it

                if isinstance(broken, review_v4.Wall):  # the gateway holds the call: nothing is counted against the word
                    print(f"held at {record['headword']} ({str(broken)[:100]})", flush=True)
                    write_record(out, record)
                    return calls, counts
                if not isinstance(broken, RuntimeError):
                    raise
                mended, usage, left = None, None, [f"the call failed: {str(broken)[:160]}"]
            calls += 1
            record["steps"].append(step(kind, seat, usage, left))
            if not left:
                record["state"] = AMENDED if kind == "amend" else REWRITTEN
                record.pop("left", None)
                healthy = mended
            elif kind == "rewrite":
                record["state"] = GIVEN_UP
                record["left"] = left
            print(f"repair {lang} {record['headword']:22} {kind:8} {'ok' if not left else 'still broken: ' + left[0][:80]}", flush=True)
        if record["state"] == WAITING and [one["kind"] for one in record["steps"]][-1:] == ["rewrite"]:
            record["state"] = GIVEN_UP
        if record["state"] in HEALTHY:  # the file holds the mended entry from now on, and no record is left
            into_file(out, record, healthy, record["state"], {"repaired_by": seat, "repaired_at": now()})
        else:
            write_record(out, record)
        counts[record["state"]] += 1
        if calls >= limit:
            break
    return calls, counts


def calls_today(langs, out=None):
    """How many paid calls the records show for today: a run's allowance is what the day's leaves."""
    today = now()[:10]
    standing = sum(str(one.get("at"))[:10] == today and one.get("on", here()) == here() for lang in langs for record in records(lang, out) for one in record["steps"])
    return standing + tally(out or OUT)["calls"].get(today, 0)  # and the calls of the words mended today, which have no record any more


def summary(out=None, langs=LANGS):
    """What stands, by language and outcome, for a page to show: out/repair/_summary.json. The words still broken
    are counted from their records, the mended ones from what each machine counted as it wrote them into files."""
    out = out or OUT
    by_lang, cost, words, mended = {}, 0.0, [], defaultdict(Counter)
    for path in sorted((out / RECORDS).glob("_mended.*.json")):
        try:
            counted = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        cost += counted.get("cost_usd") or 0
        for lang, states in (counted.get("mended") or {}).items():
            mended[lang].update(states)
    for lang in langs:
        counts = Counter(mended.get(lang) or {})
        for record in records(lang, out):
            cost += sum(one.get("cost_usd") or 0 for one in record["steps"])
            if record["state"] in (WAITING, GIVEN_UP) and another_writers(lang, record["headword"], record["writer"], out):
                counts[COVERED] += 1
                continue
            counts[record["state"]] += 1
            if record["state"] in (WAITING, GIVEN_UP):
                words.append({"language": lang, "headword": record["headword"], "writer": record["writer"], "state": record["state"],
                              "why": (record.get("left") or record.get("faults") or [""])[0][:160]})
        by_lang[lang] = dict(counts)
    total = Counter()
    for counts in by_lang.values():
        total.update(counts)
    told = {"updated_at": now(), "by_language": by_lang, "total": dict(total), "cost_usd": round(cost, 4),
            "not in the dictionary": words[:200]}
    path = out / RECORDS / "_summary.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(told, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return told


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--langs", default=",".join(LANGS))
    parser.add_argument("--mend", type=int, default=0, help="at most this many paid calls in this run (0: none)")
    parser.add_argument("--day", type=int, default=100, help="at most this many paid calls in a day, over every run")
    parser.add_argument("--seat", default=SEAT, type=seat)
    parser.add_argument("--all", action="store_true", help="look at every file again, also the ones not written since")
    args = parser.parse_args()
    langs = [lang.strip() for lang in args.langs.split(",") if lang.strip()]
    started, left = time.time(), max(0, min(args.mend, args.day - calls_today(langs))) if args.mend else 0
    for lang in langs:
        found = scan(lang, everything=args.all)
        if found:
            print(f"{lang}: found {dict(found)}", flush=True)
    for lang in langs:
        if left <= 0:
            break
        calls, _ = mend(lang, left, args.seat)
        left -= calls
    told = summary(langs=langs)
    print(f"repair: {told['total'] or 'nothing broken'}; ${told['cost_usd']} spent on mending so far; {time.time() - started:.0f}s")


if __name__ == "__main__":
    main()
