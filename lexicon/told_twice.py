"""A clause of a grammar note that a field of the entry now says is taken out of the note. Rules only, no model call.

Before a word could say in a field how the word before treats its start ("initial", initial.py) or when a way of
saying it is the one said ("before" and "weak" on a reading, said_when.py), the writers said it in the grammar note:
"no elision or liaison before it: le onze", "liaison in /t/ before a vowel (grand homme)", "weak form /ət/ is usual
when unstressed". With the field there, the clause tells a reader the same thing a second time, in words a program
cannot read, and the two can come apart when one of them is corrected.

strip() reads a note as the clauses its semicolons make and takes out a clause only when all of this holds:

  the lexeme has the field   "initial" with the value the clause states (Cons or Impure for "no elision", Vowel for
                             "h muet", Both for "optional"), a reading with "before": "Vowel" for a liaison, a weak
                             reading for a weak form
  the clause says only that  every word before its examples (what follows a colon or stands in brackets) is one of
                             the few such a clause is made of. "today mostly in à huis clos, where the h is
                             aspirated" says more, and stays whole
  its sounds are the field's a transcription in a clause on weak forms is one of the lexeme's weak readings

The same holds for what a listed form says. Portuguese opens the stressed vowel in some forms of a word (ovo with
/o/, ovos with /ɔ/; fervo with /e/, ferve with /ɛ/), and 534 notes said so beside the forms that carry it: "stressed
o is close /o/ in the singular and open /ɔ/ in the plural". Such a clause goes when every form it names is one the
lexeme lists with its transcription and every vowel it names is the stressed vowel of one of them or of the lemma.
Where the word lists no such form ("stressed o is open /ɔ/, as in abolo, abola", and no forms), the note is the
only place that says it, and stays.

A note left with no clause is removed. speaks_of_sound() tells whether a note that stays still talks of how the word
is said: the count ingest prints, which should fall as fields take over what the notes carry.
"""
import re

import said_when

CONS_WORDS = set("usually normally generally no without blocks block pas d'élision ni de liaison elision élision or and "
                 "before it the word this initial y h w devant ce mot is aspiré aspirated aspirate takes la una either "
                 "here there".split())
VOWEL_WORDS = set("the h is muet mute silent takes l' in singular elision élision and liaison are made usual before it "
                  "with".split())
BOTH_WORDS = set("elision élision and liaison are is optional or both possible".split())
LIAISON_WORDS = set("the final consonant x s t d n z f is are said pronounced sounded heard liaison in with before a vowel "
                    "sound or mute h muet as it".split())
WEAK_WORDS = set("usually weak form forms is are usual when unstressed in speech running connected or and strong only "
                 "stressed the".split())

FORM_WORDS = set("the a stressed stress vowel stem o e is are stays remains close closed open opens to in and but or as of "
                 "with on alternates alternate between singular plural plurals feminine masculine both all forms form "
                 "other others rest present present-tense tense becomes when has ɔ ɛ".split())
TAIL_WORDS = FORM_WORDS | set("reduced unstressed elsewhere otherwise".split())
OPEN = "ɔɛ"

SOUND = re.compile(r"elision|élision|liaison|aspir|\bmuet\b|\bmute h\b|\bsilent\b|pronounc|\bweak form|\bunstressed\b|"
                   r"\bsaid /|/[^/\s]+/", re.IGNORECASE)
IPA = re.compile(r"/[^/\s]+/")


def _head(clause):
    """The words of a clause before its examples, lowercased, and the transcriptions among them."""
    head = re.split(r"[:(]", clause, maxsplit=1)[0]
    sounds = IPA.findall(head)
    words = [w.strip(".,").lower().replace("’", "'") for w in IPA.sub(" ", head).split()]
    return [w for w in words if w], sounds


def _only(words, allowed, *needed):
    return bool(words) and set(words) <= allowed and any(set(words) & need for need in needed)


def told_by_field(clause, lexeme):
    """Whether a field of the lexeme says what this clause of its note says, and the clause says nothing more."""
    grammar = lexeme.get("grammar") or {}
    readings = lexeme.get("pronunciations") or []
    words, sounds = _head(clause)
    start = grammar.get("initial")
    if not sounds:
        if start in ("Cons", "Impure") and _only(words, CONS_WORDS, {"elision", "élision", "d'élision", "liaison", "aspiré",
                                                                    "aspirated"}):
            return bool({"no", "without", "blocks", "block", "pas", "aspiré", "aspirated"} & set(words))
        if start == "Vowel" and _only(words, VOWEL_WORDS, {"muet", "mute", "silent", "l'"}):
            return True
        if start == "Both" and _only(words, BOTH_WORDS, {"optional", "possible"}):
            return True
    if any(r.get("before") == "Vowel" for r in readings) and _only(words, LIAISON_WORDS, {"liaison", "vowel"}):
        return "liaison" in words or bool({"said", "pronounced", "sounded", "heard"} & set(words))
    weak = {said_when.bare(r["ipa"]) for r in readings if r.get("weak") and r.get("ipa")}
    if weak and _only(words, WEAK_WORDS, {"weak", "unstressed", "strong"}):
        return all(said_when.bare(sound) in weak for sound in sounds)
    return False


def _stressed(ipa):
    """The stressed syllable of a transcription."""
    return ipa.split("ˈ", 1)[1].split(".", 1)[0] if "ˈ" in ipa else ""


def told_by_forms(clause, lexeme):
    """Whether the forms the lexeme lists, with their sound, say what this clause says of a stressed vowel:
    "stressed o is close /o/ in the singular and open /ɔ/ in the plural", with "ovos" /ˈɔ.vuʃ/ listed. Every form
    the clause names is one the lexeme lists with a transcription, and every vowel it names is the stressed vowel
    of one of them or of the lemma."""
    said = [ipa for form in lexeme.get("forms") or [] for ipa in (form.get("ipa") or {}).values()]
    if not said:
        return False
    listed = {form["form"].lower() for form in lexeme.get("forms") or [] if form.get("ipa")} | {(lexeme.get("lemma") or "").lower()}
    stressed = "".join(_stressed(ipa) for ipa in said + [r["ipa"] for r in lexeme.get("pronunciations") or [] if r.get("ipa")])
    words, sounds = _head(clause)
    if "stressed" not in words or not set(words) <= FORM_WORDS | listed:
        return False
    rest = clause[len(re.split(r"[:(]", clause, maxsplit=1)[0]):]
    named = [w.lower() for w in re.findall(r"[^\W\d_]+(?:-[^\W\d_]+)*", IPA.sub(" ", rest))]
    if not set(named) <= FORM_WORDS | listed:
        return False
    vowels = [sound.strip("/") for sound in sounds + IPA.findall(rest)] + [w for w in words if w in OPEN]
    if any(len(v) != 1 or v not in stressed for v in vowels):
        return False
    return not ({"open", "opens"} & set(words)) or any(v in stressed for v in OPEN)


def _strip(holder, lexeme):
    note = (holder.get("grammar") or {}).get("note")
    if not note:
        return 0
    clauses = [c for c in re.split(r"\s*;\s*", note) if c.strip()]
    kept = [c for c in clauses if not told_by_field(c, lexeme) and not told_by_forms(c, lexeme)]
    if any(told_by_forms(c, lexeme) for c in clauses):  # "close or reduced when unstressed" is the end of what went
        kept = [c for c in kept if not set(_head(c)[0]) <= TAIL_WORDS or re.search(r"[:(]", c)]
    if len(kept) == len(clauses):
        return 0
    if kept:
        holder["grammar"]["note"] = "; ".join(kept)
    else:
        del holder["grammar"]["note"]
        if not holder["grammar"]:
            del holder["grammar"]
    return len(clauses) - len(kept)


def strip(lexeme):
    """Take out of the lexeme's grammar note, and its senses', each clause a field says. Returns how many went."""
    return _strip(lexeme, lexeme) + sum(_strip(sense, lexeme) for sense in lexeme.get("senses") or [])


def speaks_of_sound(lexeme):
    """How many of the lexeme's notes still talk of how the word is said or joins its neighbours."""
    notes = [(holder.get("grammar") or {}).get("note") for holder in [lexeme, *(lexeme.get("senses") or [])]]
    return sum(1 for note in notes if note and SOUND.search(note))
