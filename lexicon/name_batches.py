"""Astra's proper-name requests. The unit of payment is a group, the unit of publication a headword."""
import hashlib
import json
import os
import time
from collections import defaultdict
from tempfile import NamedTemporaryFile

import jsonschema

import check_v4
import entry_file
import in_place
import prompting
import repair_v4
import review_v4

SCHEMA = jsonschema.Draft202012Validator(prompting.writer_schema())
RULES = """Apply the entry instructions independently to each requested headword. Return a single JSON array,
one complete entry per input, in order. Copy language and headword exactly. Never combine entries or
omit a headword. Preserve the major distinct uses of each name, including both surname and given name
where established. Give each PROPN its requested IPA varieties. Each item in spellings uses "text"
for the spelling. Check every entry against the same rules as if requested alone."""


def request(lang, rows, problems):
    hints = ""
    if problems:
        hints = "\nCorrect these problems with the previous answers:\n" + "\n".join(
            f"{row['headword']}: {problems[row['headword']]}" for row in rows)
    return RULES + hints + "\n\n" + "\n\n".join(prompting.user_prompt(lang, row) for row in rows)


def by_headword(raw):
    """Never pair by position. A repeated name has no unambiguous answer."""
    found = defaultdict(list)
    try:
        entries = review_v4.parse(raw)
    except (ValueError, IndexError):
        return found
    if isinstance(entries, list):
        for entry in entries:
            if isinstance(entry, dict) and isinstance(entry.get("headword"), str):
                found[entry["headword"]].append(entry)
    return found


def sense_spellings(entry):
    """Sense spellings are references to the lexeme's spellings, not another spelling table.
    Keep their order. A per-sense frequency cannot be applied to every use of the name.
    """
    for lx in entry.get("lexemes") or []:
        if not isinstance(lx, dict):
            continue
        known = [sp.get("text") for sp in lx.get("spellings", []) if isinstance(sp, dict)]
        for sense in lx.get("senses") or []:
            if not isinstance(sense, dict) or not isinstance(sense.get("spellings"), list):
                continue
            for i, ref in enumerate(sense["spellings"]):
                if (isinstance(ref, dict) and set(ref) <= {"text", "frequency"}
                        and ref.get("text") in known and ref.get("frequency") in (None, "mainly", "often")):
                    sense["spellings"][i] = ref["text"]


def problem(lang, answers, inventories):
    if len(answers) != 1:
        return "Return exactly one entry with this exact headword in the array."
    entry = answers[0]
    if entry.get("language") != lang:
        return f"Expected language {lang}."
    # Use ingest's own free rules first, including spelling -> text and moving a grammar
    # default to the senses it applies to. A malformed member must not strand its neighbours.
    try:
        entry, _ = in_place.shaped(lang, entry)
        sense_spellings(entry)
    except (ValueError, KeyError, TypeError, AttributeError, IndexError) as error:
        return f"Malformed entry: {str(error)[:120]}"
    answers[0] = entry
    if error := next(SCHEMA.iter_errors(entry), None):
        return f"{error.json_path}: {error.message[:180]}"
    proper = [lx for lx in entry["lexemes"] if lx["pos"] == "PROPN"]
    if entry.get("reject") or not any(
            lx["lemma"] == entry["headword"] or any(s["text"] == entry["headword"] for s in lx.get("spellings", []))
            for lx in proper):
        return "Include the established proper-name use with senses and pronunciations."
    for lx in proper:
        readings = {p["variety"] for p in lx.get("pronunciations", []) if p.get("ipa")}
        if not lx["senses"] or not set(inventories) <= readings:
            return f"Include senses and IPA for {', '.join(inventories)} on each proper name."
    if issues := check_v4.check(lang, entry, inventories, None):
        return str(issues[:3])[:300]
    if faults := repair_v4.faults(lang, entry):
        return str(repair_v4.said(faults)[:3])[:300]
    return None


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.write("\n")
    os.replace(f.name, path)


def share(usage, index, size):
    """Allocate the gateway totals across the entries without multiplying the cost by eight."""
    result = {k: usage.get(k) for k in ("account", "through", "found_again")}
    for key, field in (("input", "input_tokens"), ("output", "output_tokens"),
                       ("reasoning", "reasoning_tokens"), ("cache_read", "cache_read")):
        if usage.get(key) is not None:
            base, extra = divmod(usage[key], size)
            result[field] = base + (index < extra)
    result["total_cost_usd"] = result["cost_usd"] = (usage.get("cost_usd") or 0) / size
    return result


class NameBatches:
    def __init__(self, out, args, lang, system, stopped, charge):
        self.args, self.lang, self.system = args, lang, system
        self.folder = out / args.out / lang
        self.pending = out / ".name-batches"
        self.stopped, self.charge = stopped, charge
        self.inventories = {v: check_v4.symbols(v) for v in prompting.VARIETIES[lang]}
        self.written = {p.stem.lower() for folder in prompting.dictionary_folders(lang, out)
                        for p in folder.glob("*.json") if not p.name.endswith(".meta.json")} if args.for_dictionary else set()

    def have(self, row):
        stem = entry_file.stem(row["headword"])
        return ((self.folder / f"{stem}.json").exists() or stem.lower() in self.written
                or (self.args.for_dictionary and prompting.already_written(self.lang, stem)))

    def call(self, user):
        for attempt in range(4):
            if self.stopped():
                return None
            try:
                start = time.monotonic()
                raw, usage = review_v4.ask_gateway(self.args.seat, user, self.system,
                                                  purpose="lexicon_entry", prompt_cache=True)
                self.charge(usage.get("cost_usd") or 0)
                return dict(raw=raw, usage=usage, seconds=round(time.monotonic() - start, 1))
            except review_v4.Wall:
                raise
            except RuntimeError as error:
                if attempt == 3:
                    raise
                print(f"Retrying the same request after gateway error: {str(error)[:140]}", flush=True)
                time.sleep(15 * (attempt + 1))

    def write(self, group):
        # Keep the list boundaries stable across restarts. A receipt survives a stop between two
        # files of one answer. The gateway can also replay a call interrupted before this save.
        missing = [r for r in group if not self.have(r)]
        if not missing:
            return ["have"] * len(group)
        results = ["have"] * (len(group) - len(missing))
        problems = {}
        for attempt in range(2):
            if self.stopped():
                return results + ["stopped"] * len(missing)
            key = hashlib.sha256(json.dumps([self.args.seat, self.system, request(self.lang, group, {}), attempt]).encode()).hexdigest()
            receipt = self.pending / f"{key}.json"
            answer = json.loads(receipt.read_text()) if receipt.exists() else None
            if not answer or not all(r["headword"] in answer["words"] for r in missing):
                user = request(self.lang, missing, problems)
                answer = self.call(user)
                if answer is None:
                    return results + ["stopped"] * len(missing)
                answer.update(words=[r["headword"] for r in missing], user=user)
                save(receipt, answer)
            entries = by_headword(answer["raw"])
            words, usage = answer["words"], answer["usage"]
            problems = {}
            for row in missing:
                word = row["headword"]
                if self.have(row):
                    results.append("have")
                    continue
                if issue := problem(self.lang, entries[word], self.inventories):
                    problems[word] = issue
                    continue
                entry = entries[word][0]
                meta = dict(headword=word, set=row.get("set"), seat=self.args.seat,
                            model=self.args.seat.split(":")[1], effort=self.args.seat.split(":")[2],
                            prompt_version=prompting.PROMPT_VERSION, schema_version=prompting.SCHEMA_VERSION,
                            prompt_sha=hashlib.sha256(self.system.encode()).hexdigest()[:12],
                            batch_sha=hashlib.sha256(answer["user"].encode()).hexdigest(),
                            batch_size=len(words), wall_s=answer["seconds"], **share(usage, words.index(word), len(words)))
                meta.update(repair_v4.stamp(self.lang, entry))
                stem = entry_file.stem(word)
                save(self.folder / f"{stem}.meta.json", meta)
                save(self.folder / f"{stem}.json", entry)
                results.append("written")
            print(f"{self.lang} {words} {answer['seconds']}s {usage.get('account')} cost~${usage.get('cost_usd')} "
                  f"problems={problems}", flush=True)
            if not problems:
                break
            missing = [r for r in missing if r["headword"] in problems]
        return results + ["error"] * len(problems)
