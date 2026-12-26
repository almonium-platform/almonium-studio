"""Translations of senses into the other languages of the dictionary: the trial that measured writers, and the fill.

A sense has a definition and an example in the word's own language, and no translation (schema 4 left them to a
pass of their own). A reader who cannot read the definition yet needs the line a bilingual dictionary prints: one to
three words of their own language for this sense, not for the word. A machine translation of the bare word cannot
give it (every sense of *bank* comes back as *Bank*); a model shown the definition and the example can.

The trial draws senses, has several models translate them, has models judge every translation without knowing who
wrote it, and counts. The fill asks one writer for every sense that has no translations yet and writes the answers
into the entries' own files (a sense's `translations`: docs/LEXICON.md, "Translations of senses").

  collect   the trial: draw lexemes of each language (half with a sense of A1 to B1, half without, and a few known
            hard words) into batches under the work folder
  fill      the fill: draw every sense the written entries hold with an identifier and without translations (of the
            levels named, the lowest level first) into batches. A sense a batch of the folder holds already, under
            the same definition, is not drawn again, so a second run draws only what is new or was reworded
  ask       each batch to one writer; the answers are kept beside the batches, a writer's under its seat. With
            --apply each answer is written into the entries as it comes. A plan that refuses ends the run
  apply     write a writer's answers into the entries' files. A second run changes nothing
  judge     every translation any writer gave, shuffled and unsigned, to a judge that names the ones a dictionary
            would not print (poor) and the ones that are not this sense (wrong). Writers who answer after a
            judging are read in a round of their own (--round 2), which holds only the texts no round before has
  report    by writer: how many translations two judges or more faulted, by language, what a sense cost, and how
            often two writers' first choices are the same word

A sense is left as it is, and counted under the reason, when the entry no longer has it, it was reworded since it
was asked about (the next fill draws it again), it has translations already, the repair step has a record of the
file, or the dictionary's check would keep the new entry out and takes the old one. A translation is left out when
code can see it is no word of the language: a broken character, Cyrillic letters in a language written in Latin
ones or none in Russian and Ukrainian, a letter Ukrainian or Russian does not have, a stress mark. A when is left
off its translation only for a broken character.

Usage (from the studio repository root; ask and judge are paid, on a plan, through the studio's gateway):
  translation_pass.py collect [--langs en,de,pl] [--senses 165]     (LEXICON_TRANSLATION_DIR names the work folder)
  translation_pass.py fill [--langs en,de,...] [--levels A1,A2,B1] [--senses N]
  translation_pass.py ask --seat claude:claude-opus-5-6:medium [--workers 3] [--limit N] [--apply]
  translation_pass.py apply [--writer claude-claude-opus-5-6-medium] [--dry-run]
  translation_pass.py judge --seat codex:gpt-6.2-astra:medium [--workers 3] [--round 2]
  translation_pass.py report
"""
import argparse, copy, json, os, random, re, sys, threading, unicodedata
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import entry_file  # noqa: E402
import in_place  # noqa: E402
import ingest_v4  # noqa: E402
import note_pass  # noqa: E402
import repair_v4  # noqa: E402
import review_v4  # noqa: E402
from prompting import LANG_NAME  # noqa: E402

OUT = ingest_v4.OUT
WORK = Path(os.environ.get("LEXICON_TRANSLATION_DIR", Path.home() / ".cache/almonium-translations/work"))
# the languages a reader may know: the ten the dictionary has entries in
READERS = ("en", "de", "fr", "es", "it", "pt", "ru", "uk", "pl", "nl")
EASY = ("A1", "A2", "B1")
LEVELS = ("A1", "A2", "B1", "B2", "C1", "C2")
# the letters each of the two has and the other lacks: a Ukrainian word with one of Russian's is a Russian word respelled
NOT_OF = {"uk": "ыэъё", "ru": "іїєґ"}
BATCH = 25  # senses a call, about; a lexeme is never cut
# words whose translation is known to depend on the sense, the construction, the aspect or the person
HARD = {"en": ("know", "miss", "get up", "you", "room", "fare", "bank"),
        "de": ("kennen", "wissen", "Bank", "aufstehen", "gern", "Schloss"),
        "pl": ("znać", "wiedzieć", "ręka", "czytać", "przeczytać", "nauczycielka", "zamek")}
GRAMMAR_SHOWN = ("gender", "aspect", "reflexive", "number", "valency", "countability")

SYSTEM = """You write the translation line of a learner's dictionary.

You are shown words of one language, each with its senses: a definition and an example in the word's own language. For every sense, give what a good bilingual dictionary would print for that sense in each of the other languages listed.

Rules:
- Translate the sense, not the word. The definition and the example say which meaning is meant; two senses of one word usually need different translations.
- One to three translations a language, the most usual first. One is enough when it is the plain equivalent. Do not pad with rare synonyms.
- Dictionary form: a noun in the nominative singular without an article (plural only where the word has no singular), a verb in the infinitive, an adjective in its base form. Lower case unless the language capitalises the word (German nouns, names).
- The same part of speech where the language has such a word. Where the natural equivalent is a phrase or a construction, give the short phrase a dictionary would print (French "manquer à qqn" for English "miss someone"), not an explanation.
- Keep the register: a colloquial sense gets a colloquial word, a vulgar one a vulgar one, a formal one a formal one, where the language has one.
- Aspect: into Polish, Russian and Ukrainian from a verb that has an aspect, give the verb of the same aspect; from a language without aspect, give the imperfective first and the perfective second when both are usual.
- Where the language has no equivalent, give the shortest natural paraphrase. Never leave a language empty, except the word's own language, which is always an empty list.
- A name gets the name it has in each language, in that language's script.
- Portuguese as written in Brazil. Ukrainian words must be Ukrainian, not Russian ones respelled.
- "w" says when this translation is the one to use, and is empty in most cases. Fill it only when the translations you give for the sense are not interchangeable, or when the translation is narrower than the sense. Write it in the language of the translation (the reader's language), a few words, at most 40 characters: "von Personen", "про факти", "formal".

Answer for every sense you are shown, by the numbers l (the word) and s (the sense)."""

ANSWER = {"type": "object", "required": ["senses"], "additionalProperties": False, "properties": {"senses": {"type": "array", "items": {
    "type": "object", "required": ["l", "s", "to"], "additionalProperties": False, "properties": {
        "l": {"type": "integer"}, "s": {"type": "integer"},
        "to": {"type": "object", "required": list(READERS), "additionalProperties": False, "properties": {lang: {"type": "array", "items": {
            "type": "object", "required": ["t", "w"], "additionalProperties": False,
            "properties": {"t": {"type": "string"}, "w": {"type": "string"}}}} for lang in READERS}}}}}}}

JUDGE = """You check the translation line of a learner's dictionary.

You are shown words of one language, each with its senses (a definition and an example in the word's own language), and for every sense a numbered list of candidate translations in each of several other languages. The candidates come from several writers and are in no order.

Judge each candidate by itself: could a good bilingual dictionary print it as a translation of this sense?
- wrong: it means something else, it translates another sense of the word, it is not a word or phrase of that language, or it is a word of another language.
- poor: a reader would understand it, but a dictionary would not print it for this sense: a rare or dated synonym where a plain word exists, the wrong register, an explanation where the language has a word, the wrong form (an inflected form, an article added, the wrong aspect for the verb shown).
- Everything else is fine and is not named. A second or third synonym that a dictionary could print is fine. Most candidates are fine.

Name only the candidates that are wrong or poor, each with its word number l, sense number s, language, candidate number c, and a reason of a few words in English."""

VERDICTS = {"type": "object", "required": ["flags"], "additionalProperties": False, "properties": {"flags": {"type": "array", "items": {
    "type": "object", "required": ["l", "s", "lang", "c", "verdict", "why"], "additionalProperties": False, "properties": {
        "l": {"type": "integer"}, "s": {"type": "integer"}, "lang": {"enum": list(READERS)}, "c": {"type": "integer"},
        "verdict": {"enum": ["poor", "wrong"]}, "why": {"type": "string"}}}}}}


def slug(seat):
    return re.sub(r"[^a-z0-9.]+", "-", seat.lower()).strip("-")


def norm(text):
    return " ".join(unicodedata.normalize("NFC", text or "").casefold().split())


def lexemes_of(lang):
    """Every standing lexeme of a language's clean entries with a sense: (headword, lexeme)."""
    for path in sorted((OUT / "lexicon-s4" / lang).glob("*.json")):
        if path.name.endswith(".meta.json"):
            continue
        entry = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(entry, dict) or entry.get("reject") or not isinstance(entry.get("lexemes"), list):
            continue  # a writer's refusal, or a file of the folder that is no entry
        for lexeme in entry.get("lexemes") or []:
            senses = [s for s in lexeme.get("senses") or [] if not s.get("retired")]
            if senses and not lexeme.get("retired"):
                yield entry["headword"], {**lexeme, "senses": senses}


def shown(lang, headword, lexeme):
    grammar = {k: v for k, v in (lexeme.get("grammar") or {}).items() if k in GRAMMAR_SHOWN}
    return {"lang": lang, "headword": headword, "lexeme": lexeme.get("id"), "lemma": lexeme["lemma"], "pos": lexeme["pos"], "kind": lexeme.get("kind"),
            **({"grammar": grammar} if grammar else {}),
            "senses": [{"id": s.get("id"), "definition": s["definition"], "example": s["example"], "cefr": s.get("cefr"),
                        **({"labels": s["labels"]} if s.get("labels") else {}), **({"regions": s["regions"]} if s.get("regions") else {})}
                       for s in lexeme["senses"]]}


def collect(langs, senses):
    (WORK / "batches").mkdir(parents=True, exist_ok=True)
    rng = random.Random(20261226)
    for lang in langs:
        every = list(lexemes_of(lang))
        hard = [(h, lx) for h, lx in every if h in HARD.get(lang, ())]
        easy = [(h, lx) for h, lx in every if h not in HARD.get(lang, ()) and any(s["cefr"] in EASY for s in lx["senses"])]
        rest = [(h, lx) for h, lx in every if h not in HARD.get(lang, ()) and not any(s["cefr"] in EASY for s in lx["senses"])]
        rng.shuffle(easy), rng.shuffle(rest)
        drawn, count = list(hard), sum(len(lx["senses"]) for _, lx in hard)
        for pool, share in ((easy, 0.55), (rest, 1.0)):
            want = count + (senses - count) * share if pool is easy else senses
            for pair in pool:
                if count >= want:
                    break
                drawn.append(pair), (count := count + len(pair[1]["senses"]))
        rng.shuffle(drawn)
        batches, batch, size = [], [], 0
        for headword, lexeme in drawn:
            batch.append(shown(lang, headword, lexeme)), (size := size + len(lexeme["senses"]))
            if size >= BATCH:
                batches.append(batch), (batch := []), (size := 0)
        if batch:
            batches.append(batch)
        for n, items in enumerate(batches, 1):
            (WORK / "batches" / f"{lang}-{n:03d}.json").write_text(json.dumps({"lang": lang, "items": items}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        levels = Counter(s["cefr"] for _, lx in drawn for s in lx["senses"])
        print(f"{lang}: {len(every)} lexemes; drawn {len(drawn)} with {count} senses in {len(batches)} batches; {dict(sorted(levels.items()))}")


def wanted(lang, levels=()):
    """Every lexeme of the language's written entries with a sense to translate: (the file, by its place in the
    out folder; the headword; the lexeme with those senses alone). Such a sense has an identifier (ingest has
    taken the entry in), no translations, and one of the levels named, if any are."""
    for stem, (entry, meta) in sorted(ingest_v4.load_raw(lang).items()):
        for lexeme in entry.get("lexemes") or []:
            if not isinstance(lexeme, dict) or not lexeme.get("id") or not lexeme.get("lemma") or not lexeme.get("pos"):
                continue
            senses = [s for s in lexeme.get("senses") or [] if isinstance(s, dict) and s.get("id") and not s.get("translations")
                      and s.get("definition") and s.get("example") and (not levels or s.get("cefr") in levels)]
            if senses:
                yield f"{meta['writer']}/{lang}/{stem}.json", entry["headword"], {**lexeme, "senses": senses}


def rank(sense):
    return LEVELS.index(sense["cefr"]) if sense.get("cefr") in LEVELS else len(LEVELS)


def fill(langs, levels=(), senses=None):
    """Draw the senses that still lack translations into batches of the work folder, the lowest level first (a
    batch is named by the level of its first word, so the batches of A1 are asked before those of A2). A sense
    some batch holds already under the same definition is not drawn: asked once, it is not paid for again, and a
    sense reworded since is. senses: no more than about this many a language."""
    (WORK / "batches").mkdir(parents=True, exist_ok=True)
    asked, last = set(), Counter()
    for path in (WORK / "batches").glob("*.json"):
        last[path.stem.rpartition("-")[0]] = max(last[path.stem.rpartition("-")[0]], int(path.stem.rpartition("-")[2]))
        for item in json.loads(path.read_text(encoding="utf-8"))["items"]:
            asked.update((s.get("id"), norm(s["definition"])) for s in item["senses"])
    for lang in langs:
        drawn, count = [], 0
        for file, headword, lexeme in wanted(lang, levels):
            new = [s for s in lexeme["senses"] if (s["id"], norm(s["definition"])) not in asked]
            if new:
                drawn.append((min(map(rank, new)), file, headword, {**lexeme, "senses": new}))
        rng = random.Random(f"{lang}#{sum(last.values())}")
        rng.shuffle(drawn)  # every batch a mix of words, as in the trial
        drawn.sort(key=lambda row: row[0])
        batches, batch, size = [], [], 0
        for level, file, headword, lexeme in drawn:
            if senses and count >= senses:
                break
            batch.append((level, {"file": file, **shown(lang, headword, lexeme)})), (size := size + len(lexeme["senses"])), (count := count + len(lexeme["senses"]))
            if size >= BATCH:
                batches.append(batch), (batch := []), (size := 0)
        if batch:
            batches.append(batch)
        for items in batches:
            prefix = f"{LEVELS[items[0][0]].lower() if items[0][0] < len(LEVELS) else 'zz'}-{lang}"
            last[prefix] += 1
            (WORK / "batches" / f"{prefix}-{last[prefix]:05d}.json").write_text(
                json.dumps({"lang": lang, "items": [item for _, item in items]}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        by_level = Counter(str(s["cefr"]) for items in batches for _, item in items for s in item["senses"])
        print(f"{lang}: {count} senses of {sum(map(len, batches))} lexemes drawn into {len(batches)} batches; {dict(sorted(by_level.items()))}", flush=True)


def question(batch):
    lang = batch["lang"]
    others = ", ".join(f"{LANG_NAME[r]} ({r})" for r in READERS if r != lang)
    lines = [f"The words are {LANG_NAME[lang]} ({lang}). Translate every sense into: {others}.", ""]
    for l, item in enumerate(batch["items"], 1):
        lines.append(json.dumps({"l": l, "word": item["lemma"], "pos": item["pos"], **({"grammar": item["grammar"]} if item.get("grammar") else {}),
                                 "senses": [{"s": s, "definition": sense["definition"], "example": sense["example"],
                                             **({"labels": sense["labels"]} if sense.get("labels") else {}),
                                             **({"regions": sense["regions"]} if sense.get("regions") else {})}
                                            for s, sense in enumerate(item["senses"], 1)]}, ensure_ascii=False))
    return "\n".join(lines)


def names(limit=None):
    found = sorted(p.name for p in (WORK / "batches").glob("*.json"))
    return found[:limit] if limit else found


def run(folder, seat, ask_one, workers, limit=None, then=None):
    """Ask every batch that has no answer in the folder yet. The answers are files, so a run can be stopped. A plan
    that refuses a call ends the run: the batches not yet asked would be refused one by one. then(name, answer) is
    called with each new answer."""
    target = WORK / folder / slug(seat)
    target.mkdir(parents=True, exist_ok=True)
    held = threading.Event()

    def one(name):
        if (target / name).exists() or held.is_set():
            return
        try:
            answer, usage = ask_one(name)
        except review_v4.Wall as wall:
            if not held.is_set():
                print(f"  {name}: held, and the run ends here: {wall}", flush=True)
            held.set()
            return
        except Exception as e:  # one batch that fails does not end the run
            print(f"  {name}: {type(e).__name__}: {str(e)[:200]}", flush=True)
            return
        (target / name).write_text(json.dumps({"seat": seat, "answer": answer, "usage": usage}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"  {folder} {slug(seat)} {name}: ${usage.get('cost_usd') or 0:.3f}, {usage.get('output')} tokens out"
              + (", found again" if usage.get("found_again") else ""), flush=True)
        if then:
            try:
                then(name, answer)
            except Exception as e:  # the answer is kept: apply writes it later
                print(f"  {name}: not written into the entries: {type(e).__name__}: {str(e)[:200]}", flush=True)

    with ThreadPoolExecutor(workers) as pool:
        list(pool.map(one, names(limit)))
    return held.is_set()


def ask(seat, workers, limit, apply_too=False):
    def one(name):
        batch = json.loads((WORK / "batches" / name).read_text(encoding="utf-8"))
        return review_v4.ask_gateway(seat, question(batch), SYSTEM, ANSWER, purpose="lexicon_translation", prompt_cache=True)

    def write(name, answer):
        with WRITING:
            counts = put(json.loads((WORK / "batches" / name).read_text(encoding="utf-8")), answer)
        left = sum(n for key, n in counts.items() if key.startswith("senses left"))
        print(f"  {name}: {counts['senses given translations']} senses given {counts['translations']} translations in {counts['files changed']} files"
              + (f", {left} left" if left else ""), flush=True)

    return run("written", seat, one, workers, limit, then=write if apply_too else None)


WRITING = threading.Lock()  # one answer at a time is written into the files: two batches may hold senses of one entry
TAKES = None


def takes(translations):
    """Whether the schema takes this as a sense's translations."""
    global TAKES
    if TAKES is None:
        import jsonschema
        schema = json.loads((Path(__file__).resolve().parent / "entry.schema.v4.json").read_text(encoding="utf-8"))
        TAKES = jsonschema.Draft202012Validator(schema["$defs"]["sense"]["properties"]["translations"])
    return not list(TAKES.iter_errors(translations))


def tidy(text):
    return unicodedata.normalize("NFC", " ".join((text or "").split()))


def cyrillic(ch):
    return "\u0400" <= ch <= "\u04ff"


def refused(text, reader=None, lemma=""):
    """Why code will not write this text for a reader of the language, or None. Only what is certain without
    knowing the language: a judge found such faults once in thousands, and they are not a matter of taste. lemma
    is given for an abbreviation or a name, which may stand as it is in any script (DVD stays DVD in Russian); any
    other word left in Latin letters for a Russian or Ukrainian reader was not translated. With no reader named the script
    is not looked at: a when may cite the word it is about, and mark a stress that tells two verbs apart."""
    if not text:
        return "empty"
    if len(text) > 80:
        return "longer than a translation is"
    if "\ufffd" in text or any(unicodedata.category(ch) in ("Cc", "Cf", "Co", "Cs", "Cn") for ch in text):
        return "a broken character"
    has = any(cyrillic(ch) for ch in text)
    if reader is None:
        return None
    if reader in NOT_OF:
        if not has:
            return None if norm(text) == norm(lemma) else "no Cyrillic letter"
        if "\u0301" in unicodedata.normalize("NFD", text) or any(ch.isalpha() and ch > "\u007f" and not cyrillic(ch) for ch in text):
            return "a stress mark or an accented Latin letter in a Cyrillic word"
        if any(ch in NOT_OF[reader] for ch in text.lower()):
            return "a letter the language does not have"
    elif has:
        return "Cyrillic letters"
    return None


def accepted(lang, item, to, told=None):
    """What one sense's answer gives, as an entry holds it: {reader: [{"text", "when"?}]}, one to three a language,
    each once. A text code refuses is left out (refused) and counted in told; a when it refuses is left off its
    translation; a language left with nothing is not named. item is the batch's lexeme."""
    found, lemma = {}, item["lemma"] if item.get("kind") == "abbreviation" or item.get("pos") == "PROPN" else ""
    for reader in READERS:
        kept, seen = [], set()
        for item in (to.get(reader) or []) if reader != lang else []:
            text, when = tidy(item.get("t")), tidy(item.get("w"))
            why = refused(text, reader, lemma)
            if why and told is not None:
                told[f"translations left out: {why}"] += 1
            if why or norm(text) in seen or len(kept) == 3:
                continue
            seen.add(norm(text))
            if when and refused(when):
                when = ""
                if told is not None:
                    told["a when left off its translation"] += 1
            kept.append({"text": text, **({"when": when} if when else {})})
        if kept:
            found[reader] = kept
    return found


def with_translations(lang, entry, asked, said, told=None):
    """(the entry with the translations an answer gives its senses, how many senses took some, how many
    translations), or None when the answer gives the entry none. asked: the
    batch's items of this entry with their number in the batch, [(l, item)]; said: {(l, s): the answer's "to"}.
    A sense is found by its identifier, and takes the translations only while it has none and still says what
    the writer was shown."""
    told = told if told is not None else Counter()
    new, given, texts = copy.deepcopy(entry), 0, 0
    held = {sense.get("id"): sense for lexeme in new.get("lexemes") or [] if isinstance(lexeme, dict)
            for sense in lexeme.get("senses") or [] if isinstance(sense, dict) and sense.get("id")}
    for l, item in asked:
        for s, shown_sense in enumerate(item["senses"], 1):
            sense, to = held.get(shown_sense.get("id")), said.get((l, s))
            if to is None:
                told["senses left: the answer has nothing for it"] += 1
            elif sense is None:
                told["senses left: the entry no longer has the sense"] += 1
            elif sense.get("translations"):
                told["senses left: translated already"] += 1
            elif norm(sense.get("definition")) != norm(shown_sense["definition"]):
                told["senses left: reworded since it was asked about"] += 1
            elif not (found := accepted(lang, item, to, told)) or not takes(found):
                told["senses left: the answer gives nothing an entry can hold"] += 1
            else:
                sense["translations"], given, texts = found, given + 1, texts + sum(map(len, found.values()))
    return (new, given, texts) if given else None


def file_of(item):
    """The written file of a batch's item: the one the fill named, or the one ingest chooses for the headword."""
    if item.get("file"):
        return ingest_v4.OUT / item["file"]
    found = in_place.chosen(item["lang"], entry_file.stem(item["headword"]))
    return found[1] if found else None


def put(batch, answer, dry_run=False):
    """Write one batch's answer into the entries' files; the counts. Each file is read just before it is written."""
    counts, lang = Counter(), batch["lang"]
    said = {(s.get("l"), s.get("s")): s.get("to") or {} for s in answer.get("senses") or [] if isinstance(s, dict)}
    files = defaultdict(list)
    for l, item in enumerate(batch["items"], 1):
        files[file_of(item)].append((l, item))
    for path, asked in files.items():
        total = sum(len(item["senses"]) for _, item in asked)
        try:
            before = path.read_text(encoding="utf-8")
            entry = json.loads(before)
        except (AttributeError, OSError, json.JSONDecodeError):
            counts["senses left: the file is gone"] += total
            continue
        made = with_translations(lang, entry, asked, said, counts)
        if not made:
            continue
        new, given, texts = made
        if repair_v4.record_path(ingest_v4.OUT, path.parent.parent.name, lang, path.stem).is_file():
            why = "the repair step has a record of the file"
        elif not note_pass.healthy(lang, path, new) and note_pass.healthy(lang, path, entry):
            why = "the dictionary's check would keep the entry out"
        elif path.read_text(encoding="utf-8") != before:
            why = "the file was written meanwhile"  # the sync took in another machine's change, or a pass ran: apply does it later
        else:
            why = None
        if why:
            counts[f"senses left: {why}"] += given
            continue
        counts["senses given translations"] += given
        counts["translations"] += texts
        counts["files changed"] += 1
        if not dry_run:
            path.write_text(in_place.text_of(new), encoding="utf-8")
    return counts


def apply(writer=None, dry_run=False):
    """Write every answer of one writer into the entries' files; the counts."""
    writers = sorted(p.name for p in (WORK / "written").glob("*") if p.is_dir() and any(p.iterdir()))
    if writer is None and len(writers) != 1:
        raise SystemExit(f"name the writer whose answers are written (--writer): {', '.join(writers) or 'nobody has answered'}")
    writer = writer or writers[0]
    counts = Counter()
    for name in names():
        path = WORK / "written" / writer / name
        if path.exists():
            counts["batches"] += 1
            with WRITING:
                counts.update(put(json.loads((WORK / "batches" / name).read_text(encoding="utf-8")), json.loads(path.read_text(encoding="utf-8"))["answer"], dry_run))
    if dry_run and "files changed" in counts:
        counts["files that would change"] = counts.pop("files changed")
    return counts


def written(name):
    """{(l, s, reader): [(writer, place, text, when)]} for one batch, from every writer that answered it."""
    batch = json.loads((WORK / "batches" / name).read_text(encoding="utf-8"))
    said = defaultdict(list)
    for folder in sorted((WORK / "written").glob("*")):
        path = folder / name
        if not path.exists():
            continue
        for sense in json.loads(path.read_text(encoding="utf-8"))["answer"].get("senses", []):
            for reader, items in sense["to"].items():
                if reader == batch["lang"]:
                    continue
                for place, item in enumerate(items):
                    if norm(item["t"]):
                        said[(sense["l"], sense["s"], reader)].append((folder.name, place, item["t"].strip(), item["w"].strip()))
    return batch, said


def rounds():
    """The rounds of judging there are: 1, and one more for every later group of writers."""
    return [1] + sorted(int(p.name.split("-")[1]) for p in WORK.glob("candidates-*"))


def folder_of(kind, round_):
    return kind if round_ == 1 else f"{kind}-{round_}"


def candidates(name, round_=1):
    """The texts any writer gave for each sense and language, each once, in an order that names no writer.

    Round 1 is what the writers of the first judging gave. A later round holds only the texts the writers since
    then gave that no earlier round has, so a judge reads a text once however many writers gave it."""
    path = WORK / folder_of("candidates", round_) / name
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    batch, said = written(name)
    earlier = [candidates(name, r) for r in range(1, round_)]
    rng = random.Random(name if round_ == 1 else f"{name}#{round_}")
    listed = {}
    for (l, s, reader), items in sorted(said.items()):
        key = f"{l}.{s}.{reader}"
        seen = {norm(t) for before in earlier for t in before.get(key, [])}
        texts = sorted({norm(t): t for _, _, t, _ in items if norm(t) not in seen}.values())
        rng.shuffle(texts)
        if texts:
            listed[key] = texts
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(listed, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return listed


def judge_question(name, round_=1):
    batch = json.loads((WORK / "batches" / name).read_text(encoding="utf-8"))
    listed = candidates(name, round_)
    lines = [f"The words are {LANG_NAME[batch['lang']]} ({batch['lang']}).", ""]
    for l, item in enumerate(batch["items"], 1):
        senses = []
        for s, sense in enumerate(item["senses"], 1):
            per = {reader: {str(c): text for c, text in enumerate(listed.get(f"{l}.{s}.{reader}", []), 1)} for reader in READERS if reader != batch["lang"]}
            found = {reader: texts for reader, texts in per.items() if texts}
            if found:
                senses.append({"s": s, "definition": sense["definition"], "example": sense["example"], **({"labels": sense["labels"]} if sense.get("labels") else {}),
                               "candidates": found})
        if senses:
            lines.append(json.dumps({"l": l, "word": item["lemma"], "pos": item["pos"], **({"grammar": item["grammar"]} if item.get("grammar") else {}), "senses": senses}, ensure_ascii=False))
    return "\n".join(lines)


def judge(seat, workers, limit, round_=1):
    def one(name):
        return review_v4.ask_gateway(seat, judge_question(name, round_), JUDGE, VERDICTS, purpose="lexicon_translation_judge", prompt_cache=True)
    run(folder_of("judged", round_), seat, one, workers, limit)


def report():
    writers = sorted(p.name for p in (WORK / "written").glob("*") if any(p.iterdir()))
    judges = sorted({p.name for r in rounds() for p in (WORK / folder_of("judged", r)).glob("*")})
    given, firsts, hints, read_by = Counter(), Counter(), Counter(), Counter()
    faulted = {j: Counter() for j in judges}
    two, wrong_two, by_all, read_two, first_two, by_pair, by_pair_bad = Counter(), Counter(), Counter(), Counter(), Counter(), Counter(), Counter()
    same_first, pairs_seen, senses, cost, tokens, missing = Counter(), Counter(), 0, Counter(), Counter(), Counter()
    examples = []
    for name in names():
        batch, said = written(name)
        listed = {r: candidates(name, r) for r in rounds()} if judges else {}
        senses += sum(len(item["senses"]) for item in batch["items"])
        verdicts, read = {j: {} for j in judges}, {j: set() for j in judges}
        for j in judges:
            for r in rounds():
                path = WORK / folder_of("judged", r) / j / name
                if path.exists():
                    read[j].add(r)
                    for f in json.loads(path.read_text(encoding="utf-8"))["answer"].get("flags", []):
                        verdicts[j][(r, f["l"], f["s"], f["lang"], f["c"])] = f
        for w in writers:
            path = WORK / "written" / w / name
            if path.exists():
                usage = json.loads(path.read_text(encoding="utf-8"))["usage"]
                cost[w] += usage.get("cost_usd") or 0
                tokens[w] += usage.get("output") or 0
                cost[w + " senses"] += sum(len(item["senses"]) for item in batch["items"])
        expected = {(l, s, r) for l, item in enumerate(batch["items"], 1) for s in range(1, len(item["senses"]) + 1) for r in READERS if r != batch["lang"]}
        for key in expected:
            there = {w for w, _, _, _ in said.get(key, [])}
            for w in writers:
                if (WORK / "written" / w / name).exists() and w not in there:
                    missing[w] += 1
        for (l, s, reader), items in said.items():
            first = {w: norm(t) for w, place, t, _ in items if place == 0}
            for a in writers:
                for b in writers:
                    if a < b and a in first and b in first:
                        pairs_seen[(a, b)] += 1
                        same_first[(a, b)] += first[a] == first[b]
            for w, place, text, when in items:
                given[w] += 1
                firsts[w] += place == 0
                hints[w] += bool(when)
                by_pair[(w, batch["lang"], reader)] += 1
                where = next(((r, order.index(norm(text)) + 1) for r in listed for order in [[norm(t) for t in listed[r].get(f"{l}.{s}.{reader}", [])]]
                              if norm(text) in order), None)
                if not where:
                    continue
                found = {j: verdicts[j].get((where[0], l, s, reader, where[1])) for j in judges if where[0] in read[j]}
                flags = [f for f in found.values() if f]
                for j, f in found.items():
                    read_by[(j, w)] += 1
                    if f:
                        faulted[j][(w, f["verdict"])] += 1
                if len(found) >= 2:
                    read_two[w] += 1
                    by_all[w] += len(flags) == len(found)
                    if len(flags) >= 2:
                        worst = "wrong" if sum(f["verdict"] == "wrong" for f in flags) >= 2 else "faulted"
                        two[w] += 1
                        wrong_two[w] += worst == "wrong"
                        by_pair_bad[(w, batch["lang"], reader)] += 1
                        first_two[w] += place == 0
                        item = batch["items"][l - 1]
                        examples.append((worst, w, batch["lang"], item["lemma"], item["senses"][s - 1]["definition"][:70], reader, text, "; ".join(f["why"] for f in flags)[:200]))
    print(f"{senses} senses in {len(names())} batches; judges: {', '.join(judges) or 'none'}\n")
    for w in writers:
        n, asked, read = given[w] or 1, cost[w + " senses"] or 1, read_two[w] or 1
        print(f"{w}: {given[w]} translations ({given[w] / asked:.1f} a sense, {missing[w]} sense-languages left empty), {hints[w]} with a 'when' ({100 * hints[w] / n:.1f}%)")
        print(f"   the plan's share as the gateway counts it ${cost[w]:.2f} for {asked} senses (${1000 * cost[w] / asked:.2f} a thousand), {tokens[w] / asked:.0f} tokens out a sense")
        for j in judges:
            if read_by[(j, w)]:
                print(f"   {j}: wrong {faulted[j][(w, 'wrong')]} ({100 * faulted[j][(w, 'wrong')] / read_by[(j, w)]:.2f}%), "
                      f"poor {faulted[j][(w, 'poor')]} ({100 * faulted[j][(w, 'poor')] / read_by[(j, w)]:.2f}%) of {read_by[(j, w)]} read")
        if read_two[w]:
            print(f"   faulted by two judges or more: {two[w]} of {read_two[w]} ({100 * two[w] / read:.2f}%), called wrong by two or more {wrong_two[w]} ({100 * wrong_two[w] / read:.2f}%), "
                  f"faulted by every judge {by_all[w]} ({100 * by_all[w] / read:.2f}%); first choices faulted by two or more {first_two[w]} of {firsts[w]} ({100 * first_two[w] / (firsts[w] or 1):.2f}%)")
    print("\nthe same first choice, of the sense-languages both answered:")
    for (a, b), n in sorted(pairs_seen.items()):
        print(f"   {a} and {b}: {100 * same_first[(a, b)] / n:.1f}% of {n}")
    if examples:
        print("\nfaulted by two judges or more, by language pair (every writer together):")
        table = defaultdict(lambda: [0, 0])
        for (w, source, reader), n in by_pair.items():
            table[(source, reader)][0] += n
            table[(source, reader)][1] += by_pair_bad[(w, source, reader)]
        for (source, reader), (n, bad) in sorted(table.items()):
            print(f"   {source} to {reader}: {bad} of {n} ({100 * bad / n:.1f}%)")
        (WORK / "faulted.tsv").write_text("\n".join("\t".join(row) for row in sorted(examples)) + "\n", encoding="utf-8")
        print(f"\n{len(examples)} faulted translations listed in {WORK / 'faulted.tsv'}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    c = sub.add_parser("collect")
    c.add_argument("--langs", default="en,de,pl")
    c.add_argument("--senses", type=int, default=165)
    for name in ("ask", "judge"):
        p = sub.add_parser(name)
        p.add_argument("--seat", required=True)
        p.add_argument("--workers", type=int, default=3)
        p.add_argument("--limit", type=int)
        if name == "judge":
            p.add_argument("--round", type=int, default=1, help="2 and up: only the texts of writers who answered after the judging before")
        else:
            p.add_argument("--apply", action="store_true", help="write each answer into the entries' files as it comes")
    f = sub.add_parser("fill")
    f.add_argument("--langs", default=",".join(READERS))
    f.add_argument("--levels", default="", help="A1,A2,B1: only senses of these levels; every level when not given")
    f.add_argument("--senses", type=int, help="no more than about this many senses a language")
    a = sub.add_parser("apply")
    a.add_argument("--writer", help="the folder under written/ whose answers are written; not needed when there is one")
    a.add_argument("--dry-run", action="store_true")
    sub.add_parser("report")
    args = parser.parse_args()
    if args.command == "collect":
        collect(args.langs.split(","), args.senses)
    elif args.command == "fill":
        fill(args.langs.split(","), tuple(filter(None, args.levels.split(","))), args.senses)
    elif args.command == "apply":
        for name, n in sorted(apply(args.writer, args.dry_run).items()):
            print(f"{name}: {n:,}")
    elif args.command == "ask":
        if ask(args.seat, args.workers, args.limit, args.apply):
            sys.exit(3)  # a plan refused: the caller may wait and start again
    elif args.command == "judge":
        judge(args.seat, args.workers, args.limit, args.round)
    else:
        report()


if __name__ == "__main__":
    main()
