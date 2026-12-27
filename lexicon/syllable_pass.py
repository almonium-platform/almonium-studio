#!/usr/bin/env python3
"""A dot at every syllable boundary of the transcriptions written without them: one pass of two models.

The dictionary's notation puts a dot at every syllable boundary (/al.ka.lɔ.ˈi.du/). Polish and Dutch were first
written from a one-line rule that did not ask for it (prompting.PRONUNCIATION_V4, prompt v4.19), so their
transcriptions had a dot only where ingest puts one, before a stress mark (/alka.ˈlɔjdu/): 30,994 Polish and
25,698 Dutch entries, some 152,800 transcriptions, counted on 27 December 2026. From prompt v4.30 the writers
of both get the symbol list and its conventions and write the dots; this pass puts them into the entries
written before, in their own files.

  collect   every transcription of a written entry with a syllable boundary left out, once for each spelling
            and transcription, in batches; run again after apply, it starts a round over what is left
  ask       each batch to a model through the studio's gateway: it returns each transcription with the dots
  check     the transcriptions in which the number of syllables is a judgement (two vowel letters side by side:
            a diphthong, or two syllables), in batches of their own, to a second model that does not see the
            first one's answers
  apply     an answer is written into every pronunciation and form that has the transcription it was given for,
            where it adds dots and changes nothing else, leaves one vowel to every syllable, and, for a
            transcription that was checked, the second model counts as many syllables in every word. A file a
            rule would then read otherwise, or the dictionary's check would keep out, is left as it was

Nothing but dots can come in: an answer that changes a symbol, moves a stress mark or drops a dot that was there
is refused by code (accepts), whatever the model meant by it. A transcription that is wrong in some other way
stays wrong; that is the source check's to find (witness.py).

Usage (from the studio repository root; ask and check are paid, on a plan, through ALMONIUM_GATEWAY or
ALMONIUM_GATEWAY_URL):
  syllable_pass.py collect [--langs pl,nl]          (LEXICON_SYLLABLE_PASS_DIR names the work folder)
  syllable_pass.py ask [--langs pl,nl] [--seat claude:claude-opus-5-6:low] [--workers 6] [--limit N]
  syllable_pass.py check [--langs pl,nl] [--seat codex:astra:low] [--workers 4] [--limit N]
  syllable_pass.py apply [--dry-run]
"""
import argparse, json, os, re, sys, unicodedata
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import in_place  # noqa: E402
import ingest_v4  # noqa: E402
import note_pass  # noqa: E402
import witness  # noqa: E402
from current_models import seat  # noqa: E402
from prompting import LANG_NAME  # noqa: E402

OUT = ingest_v4.OUT
WORK = Path(os.environ.get("LEXICON_SYLLABLE_PASS_DIR", Path.home() / ".cache/almonium-syllable-pass"))
BATCH = 80
FIRST, SECOND = seat("claude:opus:low"), seat("codex:astra:low")
ANSWER = {"type": "object", "required": ["items"], "additionalProperties": False, "properties": {"items": {"type": "array", "items": {
    "type": "object", "required": ["n", "ipa"], "additionalProperties": False, "properties": {"n": {"type": "integer"}, "ipa": {"type": "string"}}}}}}
SYSTEM = """You add syllable boundaries to transcriptions in a learner's dictionary of {name}. Each numbered item is a word, or an inflected form of a word, as it is spelt, and its transcription. The transcriptions were written without syllable dots: a dot stands only before a stress mark inside a word.

Return each transcription with a dot at every syllable boundary inside a word, and nothing else changed: the same symbols in the same order, every stress mark and every dot that is there left where it is. A stress mark is a syllable boundary by itself, so no dot is added after it; no dot stands at the beginning or the end of a word, inside an affricate written with a tie bar, or before a length mark. A sound in brackets that may be left out, like the n of Dutch /ˈloːpə(n)/, stays in the syllable it is said in.

One vowel or one diphthong to a syllable. Two vowels side by side that are said apart are two syllables and take a dot between them; a diphthong takes none. Divide a compound or a prefixed word at its joint where the language does (Dutch bloedarmoede is bloed, armoede), and a group of consonants between two vowels as a dictionary of {name} divides it. If a transcription is wrong in some other way, still add only the dots.

Return JSON only: {{"items": [{{"n": 1, "ipa": "/.../"}}]}}"""
FOLDER = {"first": "batches", "second": "batches-second"}  # each model's batches; its answers are under its own name
PLAIN = re.compile(r"[\u0300-\u036fːˑ]")  # what stands on or after a vowel letter without ending it


def words(ipa):
    """The words of a transcription: what stands between spaces, slashes, brackets, a tilde, a tie between words or a hyphen."""
    return [word for word in re.split(r"[\s~/\[\],‿\-]+", ipa) if word]


def syllables(word):
    """A word's syllables as its dots and stress marks divide it; a sound in brackets that may be left out makes none."""
    return [re.sub(r"\([^)]*\)", "", part) for part in re.split("[.ˈˌ]", word) if part]


def whole(ipa):
    """Whether every syllable boundary is marked: each syllable of each word has one vowel (a diphthong is one).
    A word without a vowel (Polish w, z) has nothing to divide."""
    for word in words(ipa):
        counts = [witness.nuclei(part) for part in syllables(word)]
        if sum(counts) and any(count != 1 for count in counts):
            return False
    return True


def wants(ipa):
    """Whether dots can make the transcription whole: some syllable of it has two vowels or more."""
    return isinstance(ipa, str) and any(witness.nuclei(part) > 1 for word in words(ipa) for part in syllables(word))


def judged(ipa):
    """Whether how many syllables the transcription has is a judgement: two vowel letters stand side by side in
    one of its syllables, which is a diphthong to one reader and two syllables to another."""
    bare = PLAIN.sub("", unicodedata.normalize("NFD", ipa))
    return any(one in witness.VOWELS and other in witness.VOWELS for one, other in zip(bare, bare[1:]))


def dots(ipa):
    """Where the dots stand, counted in the signs that are not dots."""
    places, at = set(), 0
    for sign in ipa:
        if sign == ".":
            places.add(at)
        else:
            at += 1
    return places


def accepts(old, new):
    """Whether an answer is the transcription it was given with dots added and nothing else: the same signs in the
    same order, every dot that was there still there, no dot where none can stand, and every syllable whole."""
    if not isinstance(new, str) or new == old or new.replace(".", "") != old.replace(".", "") or not dots(old) <= dots(new):
        return False
    if re.search(r"\.\.|[ˈˌ]\.|(^|[\s/~\[\],‿\-(])\.|\.($|[\s/~\[\],‿\-)])|\.[\u0300-\u036fːˑʲʷˠˤʰ]", new):
        return False
    return whole(new)


def collect(langs):
    """Write the batches: every transcription that wants dots, once for each spelling it stands on. Where a round
    was asked before, its batches and answers are set aside first (round-1, round-2, ...): an answer is read
    by the place of its item in its batch, and what was applied of that round is in the entries. So a second
    round asks again about what the first left: the answers code refused and the ones the models differed on."""
    if any(any((WORK / kind).glob("*.json")) for kind in FOLDER):
        aside = WORK / f"round-{1 + len(list(WORK.glob('round-*')))}"
        aside.mkdir(parents=True)
        for name in (*FOLDER, *FOLDER.values()):
            if (WORK / name).is_dir():
                (WORK / name).rename(aside / name)
    (WORK / "batches").mkdir(parents=True, exist_ok=True)
    counts = Counter()
    for lang in langs:
        found = {}
        for headword, (entry, _) in sorted(ingest_v4.load_raw(lang).items()):
            hit = False
            for spelling, ipa in said(entry):
                if wants(ipa):
                    found.setdefault((spelling, ipa), None)
                    counts[lang, "transcriptions"] += 1
                    hit = True
            counts[lang, "entries"] += hit
        items = [{"word": spelling, "ipa": ipa} for spelling, ipa in sorted(found)]
        for old in (WORK / "batches").glob(f"{lang}-*.json"):
            old.unlink()
        for start in range(0, len(items), BATCH):
            (WORK / "batches" / f"{lang}-{start // BATCH:05d}.json").write_text(
                json.dumps({"lang": lang, "items": items[start:start + BATCH]}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        counts[lang, "to ask, each once"], counts[lang, "of them a judgement"] = len(items), second_batches(lang, items)
    return counts


def second_batches(lang, items=None):
    """Write the second model's batches of a language, the transcriptions that are a judgement by themselves
    (one in eighty of the Polish ones is: a call for each of the first model's batches would ask about one
    word). Says how many transcriptions they hold."""
    if items is None:
        items = [item for path in sorted((WORK / FOLDER["first"]).glob(f"{lang}-*.json")) for item in json.loads(path.read_text(encoding="utf-8"))["items"]]
    items = [item for item in items if judged(item["ipa"])]
    (WORK / FOLDER["second"]).mkdir(parents=True, exist_ok=True)
    for old in (WORK / FOLDER["second"]).glob(f"{lang}-*.json"):
        old.unlink()
    for start in range(0, len(items), BATCH):
        (WORK / FOLDER["second"] / f"{lang}-{start // BATCH:05d}.json").write_text(
            json.dumps({"lang": lang, "items": items[start:start + BATCH]}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return len(items)


def said(entry):
    """(the spelling, the transcription) of every pronunciation and every transcribed form of an entry."""
    for lexeme in entry.get("lexemes") or []:
        if not isinstance(lexeme, dict):
            continue
        for spoken in lexeme.get("pronunciations") or []:
            if isinstance(spoken, dict) and isinstance(spoken.get("ipa"), str):
                yield lexeme.get("lemma") or entry.get("headword") or "", spoken["ipa"]
        for form in lexeme.get("forms") or []:
            if isinstance(form, dict) and isinstance(form.get("ipa"), dict):
                for ipa in form["ipa"].values():
                    if isinstance(ipa, str):
                        yield form.get("form") or "", ipa


def question(batch):
    """The items of a batch, numbered as they stand in it."""
    return "\n".join(f"{n}. {item['word']}  {item['ipa']}" for n, item in enumerate(batch["items"], 1))


def run(kind, seat, workers, limit=0, langs=None):
    """Ask every batch of this kind that has no answer yet. The answers are files, so a run can be stopped. Says
    what it cost."""
    import review_v4  # here: only a run that asks needs it
    (WORK / kind).mkdir(parents=True, exist_ok=True)
    names = [path.name for path in sorted((WORK / FOLDER[kind]).glob("*.json"))
             if not (WORK / kind / path.name).exists() and (langs is None or path.name.partition("-")[0] in langs)]
    held = []

    def one(name):
        if held:
            return 0
        batch = json.loads((WORK / FOLDER[kind] / name).read_text(encoding="utf-8"))
        try:
            answer, usage = review_v4.ask_gateway(seat, question(batch), SYSTEM.format(name=LANG_NAME.get(batch["lang"], batch["lang"])), ANSWER,
                                                  purpose="lexicon_syllables", prompt_cache=True)
        except review_v4.Wall as wall:
            held.append(str(wall))
            print(f"  the gateway holds the calls: {str(wall)[:160]}", flush=True)
            return 0
        except Exception as e:  # one batch that fails does not end the run
            print(f"  {name}: {type(e).__name__}: {str(e)[:120]}", flush=True)
            return 0
        (WORK / kind / name).write_text(json.dumps({"seat": seat, "answer": answer, "usage": usage}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        given = {i.get("n"): i.get("ipa") for i in answer.get("items") or [] if isinstance(i, dict)}
        if kind == "first":
            good = sum(accepts(item["ipa"], given.get(n)) for n, item in enumerate(batch["items"], 1))
            print(f"  first {name}: {good} of {len(batch['items'])} dotted and nothing else changed, ${usage.get('cost_usd') or 0:.3f}", flush=True)
        else:
            print(f"  second {name}: {len(given)} of {len(batch['items'])} read, ${usage.get('cost_usd') or 0:.3f}", flush=True)
        return usage.get("cost_usd") or 0

    with ThreadPoolExecutor(workers) as pool:
        return sum(pool.map(one, names[:limit] if limit else names))


def answers(kind):
    """{(language, spelling, transcription): what the model returned for it} over every answered batch of a kind."""
    got = {}
    for path in sorted((WORK / kind).glob("*.json")):
        batch = json.loads((WORK / FOLDER[kind] / path.name).read_text(encoding="utf-8"))
        given = {i.get("n"): i.get("ipa") for i in json.loads(path.read_text(encoding="utf-8"))["answer"].get("items") or [] if isinstance(i, dict)}
        for n, item in enumerate(batch["items"], 1):
            if n in given:
                got[batch["lang"], item["word"], item["ipa"]] = given[n]
    return got


def agree(one, other):
    """Whether two dottings of one transcription count as many syllables in every word. Where a consonant goes is
    not held against either: the two families divide a group of consonants differently and neither is wrong."""
    return isinstance(other, str) and other.replace(".", "") == one.replace(".", "") \
        and [len(syllables(word)) for word in words(one)] == [len(syllables(word)) for word in words(other)]


def decided(lang, spelling, ipa, first, second, counts):
    """The transcription to put in the place of one that wants dots, or None; counts why not."""
    new = first.get((lang, spelling, ipa))
    if new is None:
        counts["not asked yet"] += 1
    elif not accepts(ipa, new):
        counts["refused: the answer is not the transcription with dots added, or leaves a syllable unmarked"] += 1
    elif judged(ipa) and (lang, spelling, ipa) not in second:
        counts["a judgement the second model has not read yet"] += 1
    elif judged(ipa) and not agree(new, second[lang, spelling, ipa]):
        counts["the second model counts other syllables"] += 1
    else:
        return new
    return None


def apply(langs, dry_run=False):
    """Write the dots into the written files. Says what was done."""
    first, second = answers("first"), answers("second")
    counts, changed = Counter(), 0
    for lang in langs:
        for folder in ingest_v4.dictionary_folders(lang, OUT):
            for path in sorted(folder.glob("*.json")):
                if path.name.endswith(".meta.json"):
                    continue
                before = path.read_text(encoding="utf-8")
                try:
                    entry = json.loads(before)
                except json.JSONDecodeError:
                    continue
                if not isinstance(entry, dict) or not isinstance(entry.get("lexemes"), list):
                    continue
                done = 0
                for lexeme in entry["lexemes"]:
                    if not isinstance(lexeme, dict):
                        continue
                    for spoken in lexeme.get("pronunciations") or []:
                        if isinstance(spoken, dict) and wants(spoken.get("ipa")):
                            new = decided(lang, lexeme.get("lemma") or entry.get("headword") or "", spoken["ipa"], first, second, counts)
                            if new:
                                spoken["ipa"], done = new, done + 1
                    for form in lexeme.get("forms") or []:
                        for variety, ipa in list(form["ipa"].items()) if isinstance(form, dict) and isinstance(form.get("ipa"), dict) else ():
                            if wants(ipa):
                                new = decided(lang, form.get("form") or "", ipa, first, second, counts)
                                if new:
                                    form["ipa"][variety], done = new, done + 1
                if not done:
                    continue
                old = json.loads(before)
                try:
                    stands = in_place.shaped(lang, entry)[0] == entry or in_place.shaped(lang, old)[0] != old
                except Exception:
                    stands = False
                if not stands or (not note_pass.healthy(lang, path, entry) and note_pass.healthy(lang, path, old)):
                    counts["left as it was: a rule or the dictionary's check would not take the entry"] += done
                    continue
                if path.read_text(encoding="utf-8") != before:
                    counts["left as it was: the file was written by someone else meanwhile"] += done
                    continue
                changed += 1
                counts["transcriptions dotted"] += done
                if not dry_run:
                    part = path.with_name(path.name + ".part")
                    part.write_text(json.dumps(entry, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
                    part.replace(path)
    counts["files changed" if not dry_run else "files that would change"] = changed
    return counts


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("step", choices=("collect", "ask", "check", "apply"))
    ap.add_argument("--langs", default="pl,nl")
    ap.add_argument("--seat", default="", type=seat)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--limit", type=int, default=0, help="ask or check: at most this many batches")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    if a.step == "collect":
        for (lang, what), count in sorted(collect(a.langs.split(",")).items()):
            print(f"{lang}: {count} {what}")
    elif a.step in ("ask", "check"):
        kind = "first" if a.step == "ask" else "second"
        for lang in a.langs.split(",") if kind == "second" else ():
            if not any((WORK / FOLDER[kind]).glob(f"{lang}-*.json")):  # collected before the second model had batches of its own
                second_batches(lang)
        cost = run(kind, a.seat or (FIRST if kind == "first" else SECOND), a.workers, a.limit, a.langs.split(","))
        print(f"{kind}: ${cost:.2f}; {len(list((WORK / kind).glob('*.json')))} of {len(list((WORK / FOLDER[kind]).glob('*.json')))} batches answered")
    else:
        for what, count in sorted(apply(a.langs.split(","), a.dry_run).items()):
            print(f"{count:>7}  {what}")


if __name__ == "__main__":
    main()
