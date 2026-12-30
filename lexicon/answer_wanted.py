#!/usr/bin/env python3
"""Write the entry a reader is waiting for, now, and put it into the dictionary at once.

A reader looks up a word the dictionary would write and has not. The dictionary service puts it on its list
of wanted words (one row a word, however many readers ask) and the reader's screen waits. This program asks
the service for the oldest of them, a word at a time, and for each:

- has the dictionary's own writer write it (claude_code_writer.write_one, loaded here once and not started for
  every word, so the entry is the one the word would have got in its turn), through the gateway's live line: the
  call is marked as one somebody waits on, and the studio hands it to the worker kept for such calls;
- derives the clean entry from it the way ingest does for one word (ingest_v4.clean_entry) and checks it
  against the schema;
- publishes that one entry to the service, which closes the request and shows the reader the entry.

Several words are written side by side (--parallel): as many are taken from the list as there are free places
here, each call goes to the studio's queue for live requests, and its worker starts a process for each up to its own
limit. A word past that stays on the service's list, where one row stands for every reader who asked and the
screen can be told how it stands; the queue only hands a call to a free process.

Nothing here asks on a timer. With no word to take, a request is held open by the service and answered the moment
a reader's lookup wants one (after HOLD seconds when none does, and it is sent again). That request only says that a
word waits: the word is taken with a request of its own, answered at once. A held request that handed words out
handed one to a program that had been restarted while it waited (5 December 2026), and that word sat taken, with
nobody writing it, for the service's fifteen minutes.

The ordinary passes still come by: the written entry is shared by the data sync, and the next ingest reads it
beside every other word (which lexemes are one word under two spellings is a question about all of them) and
publishes it again if that changed anything. This is the short way for one word, not another pipeline.

When the word cannot be written (the writer's gate stops it, the answer is no entry) the service is told, and
the reader is shown the word as not written. When something only got in the way (the gateway is held, the
entry is broken and waits for the mender) the claim is deferred with backoff. A writer that dies
without reporting a result leaves a claim that expires.

It also works through the words the books of this machine's studio lack (answer_book_gaps.py). --books-only does that
alone, and is how the owner's laptop runs it: its studio has books, and its readers' words are the host's to write,
since it asks the one live dictionary with a key that cannot publish (LEXICON_URL and LEXICON_SECRET in .env).

    .venv/bin/python lexicon/answer_wanted.py --backend URL                # until stopped
    .venv/bin/python lexicon/answer_wanted.py --backend URL --once         # one look
    .venv/bin/python lexicon/answer_wanted.py --books-only                 # the books' words alone
"""
import argparse
import hashlib
import hmac
import json
import os
import re
import sys
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from datetime import datetime, timezone
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from current_models import current  # noqa: E402
import entry_file  # noqa: E402

HERE = Path(__file__).resolve().parent
OUT = Path(os.environ.get("LEXICON_OUT") or HERE / "out")
HEADWORDS = HERE / "headwords"
LIST = "wanted"  # the set a wanted word's entry is written under (its meta.json says so)
SHORTENING = "abbreviation or misspelling"  # the gate's reason (lemma_gate.verdict) for a spelling Wiktionary has only as one of the two
WANTED = "/internal/lexicon/wanted"
TIMEOUT = 60
HOLD = 25  # seconds the service keeps the wait for the next word open; it answers the moment one is wanted
UNHELD_PAUSE = 2  # a service that answered at once, twice running, with no word to take did not hold the wait: pause


class Refused(Exception):
    """The word cannot be written: the service is told why."""


class WrittenAs(Refused):
    """The writer refused the spelling asked for and said how the abbreviation is written: that one is the entry."""

    def __init__(self, word):
        super().__init__(f"the writer answered that it is written {word}")
        self.word = word


class Later(Exception):
    """Something got in the way: the word is left for the service to hand out again."""


class PlanHeld(Later):
    """The provider is unavailable to every word on this worker."""


_plan_ready = 0.0
_plan_lock = threading.Lock()


def take_when_ready(backend, secret, free):
    with _plan_lock:
        remaining = _plan_ready - time.monotonic()
    if remaining > 0:
        time.sleep(remaining)
    return take(backend, secret, limit=free)


def defer(backend, secret, wanted_id, reason):
    return post(backend, secret, f"{WANTED}/defer", {"id": wanted_id, "reason": reason[:500]})["recorded"]


def post(backend, secret, path, payload, timeout=TIMEOUT):
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()
    timestamp = str(int(time.time()))
    signature = hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256).hexdigest()
    response = requests.post(
        backend.rstrip("/") + path,
        data=body,
        headers={
            "Content-Type": "application/json",
            "X-Almonium-Studio-Timestamp": timestamp,
            "X-Almonium-Studio-Signature": signature,
        },
        timeout=timeout,
    )
    if response.status_code != 200:
        raise RuntimeError(f"HTTP {response.status_code}: {response.text[:300]}")
    return response.json()


def take(backend, secret, limit=1):
    """The oldest wanted words, now this writer's: [{"id", "language", "word"}], answered at once."""
    return post(backend, secret, f"{WANTED}/take", {"limit": limit})["words"]


def wait_for_one(backend, secret, hold=HOLD):
    """Held open by the service until a word waits for a writer, `hold` seconds at most. It hands out nothing, so
    whoever sent it may be gone by the time it is answered and no word is lost."""
    return post(backend, secret, f"{WANTED}/wait", {"hold": hold})["waiting"]


def refuse(backend, secret, wanted_id, reason):
    return post(backend, secret, f"{WANTED}/failed", {"id": wanted_id, "reason": reason[:500]})["recorded"]


def fit_for_a_file(word):
    """An entry is a file named after its word; a slash in the word is written apart in the name (entry_file.py: km/h,
    w/o, and/or), so it cannot lead out of the folder."""
    return bool(word) and "\\" not in word and "\0" not in word and not word.startswith(".") and len(word.encode()) <= 200


def written_as(word, reject):
    """The spelling a refusal names as the way an abbreviation is written, or None. A tap in a book sends an
    abbreviation without its point, and the writer, asked for attn, answers "abbreviation, written attn.": the entry
    belongs under that spelling. Only a spelling with the letters of the word asked for is taken, one that differs by
    its points, spaces or capitals."""
    said = re.search(r"\bwritten\s+(?:as\s+)?[\"“«„']?(.+?)[\"”»']?\s*(?:\(|,|;|$)", reject or "")
    if not said or "abbreviation" not in reject.lower():
        return None
    other = said.group(1).strip()
    letters = lambda text: "".join(ch for ch in text.lower() if ch.isalpha())  # noqa: E731
    return other if other != word and letters(other) == letters(word) and len(other) <= 30 and fit_for_a_file(other) else None


def row(lang, word):
    """The word as a row of a list. The service hands out an abbreviation no list holds when a reader asks for it
    (the owner, 26 December 2026), and Wiktionary's index has one name for an abbreviation and a misspelling, which
    the gate stops: such a word is written past the gate, and the writer refuses it when it is a misspelling."""
    import lemma_gate
    from wordfreq import zipf_frequency

    made = {"headword": word, "zipf": round(zipf_frequency(word, lang), 2), "set": LIST}
    if lemma_gate.verdict(lang, word).reason == SHORTENING:
        made["shortening"] = True
    return made


def written(lang, word):
    """The word's written entry as ingest would choose it: (entry, meta), or None."""
    from prompting import dictionary_folders

    found, name = None, entry_file.stem(word)
    for folder in dictionary_folders(lang, OUT):
        path = folder / f"{name}.json"
        if not path.is_file():
            continue
        try:
            entry = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        if not isinstance(entry, dict) or "error" in entry or "headword" not in entry:
            continue
        if found and (found[0].get("lexemes") or not entry.get("lexemes")):
            continue
        meta_path = path.with_name(f"{name}.meta.json")
        meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else {}
        found = (entry, {**meta, "writer": folder.parent.name}, path)
    return found


_writer = {"systems": {}}  # the writer, and the writer's rules for each language whose tables are loaded
_loading = threading.Lock()  # two words of a language not read yet read its tables once
_deriving = threading.Lock()  # the model calls run side by side; deriving a clean entry is quick and done one at a time


def writer_for(lang):
    """The dictionary's writer, loaded once, with the language's tables in hand: the gate's (Wiktionary's index) and
    the spellings the written entries cover. Reading them takes six seconds or more for a language and some 200 to
    400 MB, so a language read once stays, and English is read when the program starts (warm)."""
    with _loading:
        if "module" not in _writer:
            import claude_code_writer

            claude_code_writer.LIVE = True  # the call goes to the gateway's live line and is not waited out when held
            _writer["module"] = claude_code_writer
        if lang not in _writer["systems"]:
            import lemma_gate
            from prompting import system_prompt

            lemma_gate.require([lang])
            lemma_gate.covered(lang, "")
            _writer["systems"][lang] = system_prompt(lang)
        return _writer["module"], _writer["systems"][lang]


def warm(langs):
    """Read the tables of the languages most asked for before the first word comes, so that it does not wait for them."""
    for lang in langs:
        try:
            writer_for(lang)
        except Exception as missing:  # a language without its index is refused when a word of it is taken, not here
            print(f"{lang}: not loaded ahead: {str(missing)[:200]}", flush=True)


def write(lang, word, model, effort):
    """Have the dictionary's writer write the one word. Returns what the writer said became of it."""
    import review_v4

    writer, system = writer_for(lang)
    try:
        return writer.write_one(model, effort, lang, system, row(lang, word))
    except review_v4.Wall as held:
        raise PlanHeld(f"the gateway holds the call: {str(held)[:200]}") from held
    except RuntimeError as broken:
        raise Later(f"the call failed: {str(broken)[:200]}") from broken


def derive(lang, word):
    """The publication of the word's written entry, made as ingest makes it for one word."""
    import in_place
    import ingest_v4
    import repair_v4
    from wordfreq import zipf_frequency

    found = written(lang, word)
    if found:
        from review_v4 import report_progress
        report_progress("CHECKING")
    name = entry_file.stem(word)  # what the records of the mender and of the reviews know the entry by: its file
    raw = {name: found[:2]} if found else {}
    raw, withheld = repair_v4.apply_records(lang, raw, OUT)
    if name in withheld:
        raise Later(f"the written entry is broken and waits for the mender: {'; '.join(map(str, withheld[name]))[:200]}")
    if name not in raw:
        return None
    entry, meta = raw[name]
    if not entry.get("lexemes"):
        if other := written_as(word, entry.get("reject")):
            raise WrittenAs(other)
        raise Refused("the writer answered that this is not a word to write an entry for")
    previous_path = ingest_v4.CLEAN / lang / f"{name}.json"
    previous = json.loads(previous_path.read_text(encoding="utf-8")) if previous_path.is_file() else None
    # the file is the entry: it is brought to today's shape in its own file, and the clean entry derived from that
    try:
        fresh = in_place.current(lang, entry)
        if fresh is not None:
            found[2].write_text(in_place.text_of(fresh), encoding="utf-8")
            entry = fresh
        named = ingest_v4.identified(lang, entry, previous)  # its identifiers are the file's from its first publication
        if named != entry:
            found[2].write_text(in_place.text_of(named), encoding="utf-8")
            entry = named
        if records := ingest_v4.reviewed(lang).get(name):  # and what a review of this text mended, with what it came to
            mended, noted, _ = ingest_v4.reviewed_into(lang, entry, meta, records, previous)
            if mended != entry:
                found[2].write_text(in_place.text_of(mended), encoding="utf-8")
            if noted != meta:
                meta_at = found[2].with_name(found[2].stem + ".meta.json")
                kept = json.loads(meta_at.read_text(encoding="utf-8")) if meta_at.exists() else {}
                meta_at.write_text(json.dumps({**kept, "review": noted["review"]}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            entry, meta = mended, noted
    except (in_place.Unsettled, OSError) as held:
        raise Later(f"the written entry could not be brought to today's shape in its file: {held}"[:300]) from held
    clean = ingest_v4.clean_entry(lang, entry, meta, previous)
    if not clean.get("lexemes"):
        raise Refused("nothing of the written entry is the word's own")
    broken = repair_v4.clean_faults(lang, clean)
    if broken:
        raise Later(f"the clean entry is not one the dictionary takes: {repair_v4.pointer(broken[0][0])}: {broken[0][1]}"[:300])
    source = found[2] if found else previous_path
    built_at = datetime.fromtimestamp(source.stat().st_mtime, tz=timezone.utc).isoformat() if source.exists() else datetime.now(timezone.utc).isoformat()
    import relation_targets
    relation_targets.resolve(clean, previous_path.parent)
    return {"writer": meta["writer"], "entry": clean, "meta": {key: value for key, value in meta.items() if key not in ("writer", "review")},
            "built_at": built_at, "zipf": round(zipf_frequency(clean["headword"], lang), 2)}


def publish(backend, secret, publication):
    import ownership
    import publish_entries

    entry = publication["entry"]
    inventory = ownership.read(ownership.path_for(OUT, entry["language"]))
    if entry_file.stem(entry["headword"]) in ownership.held(inventory):
        raise Later("publication held for competing lexeme owners")
    result = publish_entries.send(backend, secret, [(None, publication)])[0]
    if not result.get("accepted"):
        raise Later(f"the dictionary refused the entry: {str(result.get('message'))[:200]}")


def entry_of(lang, word, model, effort):
    """The publication of the word's entry, written now unless it was written already and not published yet."""
    with _deriving:
        publication = derive(lang, word)  # written already and not published yet: no second call is paid
    said = ""
    if publication is None:
        said = write(lang, word, model, effort)
        if said == "skip":
            import writer_claim

            word = writer_claim.existing(OUT, lang, word) or word
        with _deriving:
            publication = derive(lang, word)
    if publication is None:
        if said == "gated":
            raise Refused("the writers' gate stops it: Wiktionary does not have it as a word of its own")
        raise Later(f"the writer wrote no entry: {said or 'it said nothing'}")
    return publication


def answer(backend, secret, wanted, model, effort):
    """One wanted word, start to finish. Returns a line for the log."""
    lang, word = wanted["language"], wanted["word"]
    from review_v4 import entry_draft, entry_progress

    def report(phase):
        try:
            post(backend, secret, f"{WANTED}/progress", {"id": wanted["id"], "phase": phase}, timeout=2)
        except (requests.RequestException, RuntimeError) as error:
            print(f"{lang} {word}: could not report {phase}: {error}", flush=True)

    previous_draft = []
    sequence = 0

    def report_draft(senses):
        nonlocal previous_draft, sequence
        if senses == previous_draft:
            return
        previous_draft = senses
        sequence += 1
        try:
            post(backend, secret, f"{WANTED}/draft", {
                "id": wanted["id"], "sequence": sequence, "senses": senses,
            }, timeout=2)
        except (requests.RequestException, RuntimeError) as error:
            print(f"{lang} {word}: could not report draft: {error}", flush=True)

    observer = entry_progress.set(report)
    draft_observer = entry_draft.set(report_draft)
    began = time.time()
    try:
        if not fit_for_a_file(word):
            raise Refused("not a word an entry file can be named after")
        try:
            publication = entry_of(lang, word, model, effort)
        except WrittenAs as other:
            # attn asked for, "abbreviation, written attn." answered: the entry is written and published under that
            # spelling, which the reader's own finds, and the request for the spelling refused is closed as refused
            publication = entry_of(lang, other.word, model, effort)
            report("PUBLISHING")
            publish(backend, secret, publication)
            refuse(backend, secret, wanted["id"], f"{other}: that entry is published")
            return f"{lang} {word}: published as {other.word}, {len(publication['entry']['lexemes'])} lexemes, {round(time.time() - began)}s"
        report("PUBLISHING")
        publish(backend, secret, publication)
        return f"{lang} {word}: published, {len(publication['entry']['lexemes'])} lexemes, {round(time.time() - began)}s"
    except Refused as why:
        refuse(backend, secret, wanted["id"], str(why))
        return f"{lang} {word}: not written: {why}"
    except Exception as why:
        if isinstance(why, PlanHeld):
            global _plan_ready
            with _plan_lock:
                _plan_ready = time.monotonic() + 60
        defer(backend, secret, wanted["id"], str(why))
        return f"{lang} {word}: left for another try: {why}"
    finally:
        entry_draft.reset(draft_observer)
        entry_progress.reset(observer)


def serve(take_some, answer_one, parallel, once=False, pause=time.sleep, wait_for_some=lambda: None):
    """Take wanted words as places free and answer each in a place of its own, `parallel` side by side.
    take_some(n) asks the service for up to n words and is answered at once; with none to take, wait_for_some() is
    held by the service until one is wanted; answer_one(word) writes and publishes one. With `once`, what is wanted
    now is answered and this ends."""
    in_hand, unanswered, idle = set(), 0, False
    with ThreadPoolExecutor(parallel) as places:
        while True:
            in_hand = {word for word in in_hand if not word.done()}
            free = parallel - len(in_hand)
            if free == 0:
                wait(in_hand, return_when=FIRST_COMPLETED)
                continue
            unheld = False
            try:
                words = take_some(free)
                if not words and not once:
                    asked = time.time()
                    wait_for_some()
                    unheld = time.time() - asked < UNHELD_PAUSE
                unanswered = 0
            except (requests.RequestException, RuntimeError) as unreachable:
                if once:
                    raise
                # a rollout of the service cuts the held request: ask again soon, and less often while it stays away
                unanswered += 1
                again = min(60, 2 * unanswered)
                print(f"the dictionary service did not answer ({str(unreachable)[:200]}); asking again in {again} s", flush=True)
                pause(again)
                continue
            in_hand |= {places.submit(answer_one, wanted) for wanted in words}
            if once:
                return
            if unheld and idle:
                pause(UNHELD_PAUSE)
            idle = not words


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--backend", help="the dictionary service; with --books-only, LEXICON_URL of .env when left out")
    ap.add_argument("--books-only", action="store_true", help="only the words this machine's books lack: nothing is published")
    ap.add_argument("--model", default=current("opus"), type=current)
    ap.add_argument("--effort", default="high")
    ap.add_argument("--once", action="store_true", help="answer what is wanted now and end")
    ap.add_argument("--warm", default="en", help="languages whose tables are read at the start, comma-separated; the others are read at their first word")
    ap.add_argument("--parallel", type=int, default=1, help="words written side by side: no more than the processes of the worker that answers live requests")
    a = ap.parse_args()
    sys.path.insert(0, str(HERE))
    os.chdir(HERE.parent)  # the gate reads its tables from lexicon/ under the checkout
    from studio_env import dotenv_value, publisher_secret

    if a.books_only:
        from answer_book_gaps import serve as serve_books
        url, asker = (os.environ.get(key) or dotenv_value(key) for key in ("LEXICON_URL", "LEXICON_SECRET"))
        if not asker or not (a.backend or url):
            sys.exit("--books-only needs LEXICON_URL and LEXICON_SECRET, exported or in the studio's .env")
        return serve_books(a.backend or url, asker, publisher_secret())
    if not a.backend:
        ap.error("--backend is required")
    secret = publisher_secret()
    if not a.once:
        from answer_book_gaps import serve as serve_books
        threading.Thread(target=serve_books, args=(a.backend, secret), daemon=True).start()
        warm([lang for lang in a.warm.split(",") if lang])

    def answer_one(wanted):
        try:
            print(answer(a.backend, secret, wanted, a.model, a.effort), flush=True)
        except Exception as broken:  # one word's trouble is not the next word's: the service hands it out again
            print(f"{wanted.get('language')} {wanted.get('word')}: left for another try: {type(broken).__name__}: {str(broken)[:300]}", flush=True)

    try:
        serve(lambda free: take_when_ready(a.backend, secret, free), answer_one, max(1, a.parallel), once=a.once,
              wait_for_some=lambda: wait_for_one(a.backend, secret))
    except (requests.RequestException, RuntimeError) as unreachable:
        sys.exit(f"the dictionary service did not answer: {unreachable}")


if __name__ == "__main__":
    main()
