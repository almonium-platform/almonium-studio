"""Translations of senses into the other languages of the dictionary: the trial that measures writers before a fill.

A sense has a definition and an example in the word's own language, and no translation (schema 4 left them to a
pass of their own). A reader who cannot read the definition yet needs the line a bilingual dictionary prints: one to
three words of their own language for this sense, not for the word. A machine translation of the bare word cannot
give it (every sense of *bank* comes back as *Bank*); a model shown the definition and the example can.

This file is the trial, not the fill: it writes nothing into the entries. It draws senses, has several models
translate them, has two models judge every translation without knowing who wrote it, and counts.

  collect   draw lexemes of each language (half with a sense of A1 to B1, half without, and a few known hard words)
            into batches under the work folder
  ask       each batch to one writer; the answers are kept beside the batches, a writer's under its seat
  judge     every translation any writer gave, shuffled and unsigned, to a judge that names the ones a dictionary
            would not print (poor) and the ones that are not this sense (wrong). Writers who answer after a
            judging are read in a round of their own (--round 2), which holds only the texts no round before has
  report    by writer: how many translations two judges or more faulted, by language, what a sense cost, and how
            often two writers' first choices are the same word

Usage (from the studio repository root; ask and judge are paid, on a plan, through the studio's gateway):
  translation_pass.py collect [--langs en,de,pl] [--senses 165]     (LEXICON_TRANSLATION_DIR names the work folder)
  translation_pass.py ask --seat claude:claude-opus-5-6:medium [--workers 3] [--limit N]
  translation_pass.py judge --seat codex:gpt-6.2-astra:medium [--workers 3] [--round 2]
  translation_pass.py report
"""
import argparse, json, os, random, re, sys, unicodedata
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ingest_v4  # noqa: E402
import review_v4  # noqa: E402
from prompting import LANG_NAME  # noqa: E402

OUT = ingest_v4.OUT
WORK = Path(os.environ.get("LEXICON_TRANSLATION_DIR", Path.home() / ".cache/almonium-translations/work"))
# the languages a reader may know: the ten the dictionary has entries in
READERS = ("en", "de", "fr", "es", "it", "pt", "ru", "uk", "pl", "nl")
EASY = ("A1", "A2", "B1")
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
            "senses": [{"id": s.get("id"), "definition": s["definition"], "example": s["example"], "cefr": s["cefr"],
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


def run(folder, seat, ask_one, workers, limit=None):
    """Ask every batch that has no answer in the folder yet. The answers are files, so a run can be stopped."""
    target = WORK / folder / slug(seat)
    target.mkdir(parents=True, exist_ok=True)

    def one(name):
        if (target / name).exists():
            return
        try:
            answer, usage = ask_one(name)
        except review_v4.Wall as wall:
            print(f"  {name}: held: {wall}", flush=True)
            return
        except Exception as e:  # one batch that fails does not end the run
            print(f"  {name}: {type(e).__name__}: {str(e)[:200]}", flush=True)
            return
        (target / name).write_text(json.dumps({"seat": seat, "answer": answer, "usage": usage}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"  {folder} {slug(seat)} {name}: ${usage.get('cost_usd') or 0:.3f}, {usage.get('output')} tokens out"
              + (", found again" if usage.get("found_again") else ""), flush=True)

    with ThreadPoolExecutor(workers) as pool:
        list(pool.map(one, names(limit)))


def ask(seat, workers, limit):
    def one(name):
        batch = json.loads((WORK / "batches" / name).read_text(encoding="utf-8"))
        return review_v4.ask_gateway(seat, question(batch), SYSTEM, ANSWER, purpose="lexicon_translation", prompt_cache=True)
    run("written", seat, one, workers, limit)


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
    sub.add_parser("report")
    args = parser.parse_args()
    if args.command == "collect":
        collect(args.langs.split(","), args.senses)
    elif args.command == "ask":
        ask(args.seat, args.workers, args.limit)
    elif args.command == "judge":
        judge(args.seat, args.workers, args.limit, args.round)
    else:
        report()


if __name__ == "__main__":
    main()
