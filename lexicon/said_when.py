"""When a way of saying a word is the one said, in code: the "before" and "weak" of a pronunciation. Rules only, no
model call.

Some words are said differently by what follows them. French six is /ˈsiz/ before a vowel sound (six amis), /ˈsi/
before a consonant sound (six livres) and /ˈsis/ when nothing follows; grand is /ˈɡʁɑ̃t/ in grand homme; English the
is /ði/ before a vowel sound and /ðə/ before a consonant sound, and and, of, can are /ənd/, /əv/, /kən/ in running
speech. Since prompt v4.11 a reading may say so in "context", a clause in English a person reads. A program cannot
act on a clause (it had been written in 60 wordings by 22 December 2026), so from v4.14 the reading states it in code
as well:

  "before"   Vowel, Cons or Pause: what follows the word when this reading is the one said. How the next word begins
             is its own first sound, or its "initial" where it states one (initial.py)
  "weak"     true on a weak form

settle() gives the readings there are their code, in this order, and leaves a reading without one when none speaks:

  the writer's own code      an entry of v4.14 or later
  said_when.<lang>.tsv       the words whose entry did not have the reading at all, or had it without a word on when it
                             is said: the French words that link to a following vowel (grand, petit, bon, un, mon,
                             deux, très, dans) and the English words with a weak form (the, a, and, of, to, can).
                             Lemma, part of speech, homograph number (empty for each lexeme of that part of speech),
                             variety, transcription, "before", "weak", the clause shown (empty for the usual one) and
                             what the row rests on. A row whose transcription the lexeme has (stress marks and syllable
                             dots aside) gives that reading its code; any other row is a reading added after the
                             variety's last. Nothing is added to a variety the lexeme does not have. One model
                             wrote the rows (Claude Fable 5.2) and a second judged each word blind (GPT-6.3
                             Astra): "agreed" is a row both gave, "cross-check" one made finer by the second
                             model's answer, "second look" one of the two that stand as first written
  the reading's "context"    "before a vowel sound" is Vowel, "before a consonant sound" Cons, "at the end of a phrase"
                             Pause, "weak form" weak. A clause that names both a vowel and a consonant says nothing

A reading that has a code and no clause is given the usual clause, so the clause follows the code and never the other
way for anything new.

The files are not added to: a word written from v4.14 on states its own code.
"""
import re
from pathlib import Path

VOWEL, CONS, PAUSE = "Vowel", "Cons", "Pause"
CLAUSE = {VOWEL: "before a vowel sound", CONS: "before a consonant sound", PAUSE: "at the end of a phrase"}

LISTED_FILES = {lang: Path(__file__).resolve().parent / f"said_when.{lang}.tsv" for lang in ("fr", "en")}


def rows(path):
    listed = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line:
            lemma, pos, homograph, variety, ipa, before, weak, context, _ = line.split("\t")
            listed.setdefault((lemma, pos), []).append(
                {"homograph": int(homograph) if homograph else None, "variety": variety, "ipa": ipa,
                 "before": before or None, "weak": weak == "weak", "context": context or None})
    return listed


LISTED = {lang: rows(path) for lang, path in LISTED_FILES.items()}


def bare(ipa):
    """A transcription without what two writers may differ in: stress marks, syllable dots, the slashes."""
    return re.sub(r"[/ˈˌ.\s]", "", ipa or "")


def clause(before, weak):
    """The clause a person reads for a code."""
    if weak:
        return f"weak form, {CLAUSE[before]}" if before else "weak form, usual in running speech"
    return CLAUSE.get(before)


def from_clause(context):
    """(before, weak) as a reading's clause words it; None and False where it does not."""
    text = (context or "").lower()
    vowel, consonant = "before a vowel" in text, "consonant" in text
    before = None
    if vowel and not consonant:
        before = VOWEL
    elif "before a consonant" in text and not vowel:
        before = CONS
    elif not vowel and not consonant and re.search(r"\bat the end of a (phrase|clause|sentence)\b|\bbefore a pause\b|\bwith nothing after it\b", text):
        before = PAUSE
    return before, "weak form" in text


def code(said, before, weak, context=None):
    """Put a code on a reading that has none; the clause too, where it has none. Whether anything was put."""
    if "before" in said or "weak" in said or not (before or weak):
        return False
    if before:
        said["before"] = before
    if weak:
        said["weak"] = True
    if not said.get("context"):
        said["context"] = context or clause(before, weak)
    return True


def settle(lang, lexeme, homograph=None):
    """Give the lexeme's readings their code. How many were given one."""
    readings = lexeme.get("pronunciations")
    if not isinstance(readings, list):
        return 0
    done = 0
    for row in LISTED.get(lang, {}).get((lexeme.get("lemma"), lexeme.get("pos")), []):
        if row["homograph"] not in (None, homograph):
            continue
        same = [said for said in readings if isinstance(said, dict) and said.get("variety") == row["variety"]]
        if not same:
            continue
        had = next((said for said in same if bare(said.get("ipa")) == bare(row["ipa"])), None)
        if had is None:
            had = {"variety": row["variety"], "ipa": row["ipa"]}
            readings.insert(max(i for i, said in enumerate(readings) if said is same[-1]) + 1, had)
            done += 1
            code(had, row["before"], row["weak"], row["context"])
        else:
            done += code(had, row["before"], row["weak"], row["context"])
        if row["context"] and not had.get("context"):  # a row without a code: what decides is not a sound (neuf)
            had["context"] = row["context"]
    for said in readings:
        if isinstance(said, dict):
            done += code(said, *from_clause(said.get("context")))
    return done
