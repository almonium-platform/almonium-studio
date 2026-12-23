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

settle() gives the readings there are their code from what the entry itself holds, in this order, and leaves a
reading without one when neither speaks:

  the writer's own code      an entry of v4.14 or later, and every older one whose clause could not be read (below)
  the reading's "context"    "before a vowel sound" is Vowel, "before a consonant sound" Cons, "at the end of a phrase"
                             Pause, "weak form" weak. A clause that names both a vowel and a consonant says nothing

A reading that has a code and no clause is given the usual clause, so the clause follows the code and never the other
way for anything new.

Nothing here names a word. Until 23 December 2026 two files (said_when.fr.tsv, said_when.en.tsv) held the readings
and the codes of 78 older entries that lacked them: the French words that link to a following vowel (grand, petit,
bon, un, mon, deux, très, dans) and the English words with a weak form (the, a, and, of, to, can). Each was written
into its entry that day and the files were deleted. How the rows were arrived at is in docs/LEXICON.md.
"""
import re

VOWEL, CONS, PAUSE = "Vowel", "Cons", "Pause"
CLAUSE = {VOWEL: "before a vowel sound", CONS: "before a consonant sound", PAUSE: "at the end of a phrase"}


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


def settle(lang, lexeme):
    """Give the lexeme's readings the code their clause words. How many were given one."""
    readings = lexeme.get("pronunciations")
    if not isinstance(readings, list):
        return 0
    return sum(code(said, *from_clause(said.get("context"))) for said in readings if isinstance(said, dict))
