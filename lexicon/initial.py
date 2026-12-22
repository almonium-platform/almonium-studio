"""How the word before treats the start of a word: the "initial" of a lexeme's grammar. Rules only, no model call.

French decides three things by the start of the next word: whether le, de or que loses its vowel (l'homme, le héros),
whether a silent final consonant is said (les amis with /z/, les héros without) and which form of a word is used (cet
or ce, bel or beau, mon or ma). For most words the first sound decides: a vowel takes all three, a consonant none. It
does not decide for a word that begins with h, for a word whose first sound is /j/, /w/ or /ɥ/ (l'oiseau and le
ouistiti both begin with /w/), or for the few that begin with a vowel and are treated as a consonant (le onze).

Prompt v4.12 asks the writer for the value. The entries written before it said it three ways: "h_aspire" for a word in
h, the note for the others (in more than one wording, and not always), or nowhere. settle() gives each such lexeme its
value from what is already there, in this order, and leaves it without one when none of them speaks:

  the writer's "initial"       an entry of v4.12 or later
  LISTED                       the words below, ours, after the grammars named there
  "h_aspire"                   what an older entry said of its h: true is Cons, false is Vowel
  the entry's own examples     "l'habitude" in an example is Vowel, "le hibou" is Cons; two that disagree say nothing
  initial.fr.tsv               the words in h that none of the above decided, looked at once, on 22 December 2026:
                               lemma, part of speech, value and what it rests on. "wiktionary" is a word whose writer
                               flagged no h_aspire and whose h the English Wiktionary lists as mute (313); "second
                               look" is a model's reading (Claude Fable 5.2) of the rest, word by word (210). It left
                               30 without a value: every interjection, and the words it was not sure of.
                               "cross-check" is one of the five where a second model, asked blind (GPT-6.3 Astra),
                               said otherwise and the dictionaries it cited bore it out
  the spelling                 a word that begins with a consonant letter (w, y, j) is Cons, one in oi- or in i
                               before a vowel is Vowel

A lexeme left without a value is one a reader of entries must not guess about. "h_aspire" is never published: it is
read here and dropped.

The file is not added to: a word written from v4.12 on states its own value.
"""
import re
import unicodedata
from pathlib import Path

VOWEL, CONS, BOTH = "Vowel", "Cons", "Both"
GLIDES = "jwɥ"
VOWELS = "aeiouyɑɐɒæɛəɘɜɞɤɨɪɔɵœøʊʌʏɶɯɚ"

# Words whose value neither their sound nor their spelling gives. After Grevisse and Goosse, Le Bon Usage, §§ 47-50
# ("la disjonction"), and the Office québécois de la langue française, Banque de dépannage linguistique, "Élision
# interdite". A part of speech of None is every lexeme of the lemma.
LISTED = {
    # begin with a vowel and are treated as a consonant: le onze, le onzième, le uhlan, le un (the figure)
    ("onze", None): CONS, ("onzième", None): CONS, ("uhlan", None): CONS, ("un", "NOUN"): CONS,
    # ou- before a vowel is /w/, and the spelling says nothing: le oui, que oui, le ouistiti; l'ouest, l'ouïe, l'oued
    ("oui", None): CONS, ("ouistiti", None): CONS,
    ("ouest", None): VOWEL, ("ouïe", None): VOWEL, ("oued", None): VOWEL, ("ouïr", None): VOWEL, ("ouailles", None): VOWEL,
    # speakers do either: l'ouate, la ouate; l'hyène, la hyène
    ("ouate", None): BOTH, ("hyène", None): BOTH,
    # y- is a consonant except in these: l'yeuse, l'yèble, l'Yonne; le duc d'York and de York
    ("yeuse", None): VOWEL, ("yèble", None): VOWEL, ("yonne", None): VOWEL, ("york", None): BOTH,
    # i before a vowel elides except in these two verbs
    ("iodler", None): CONS, ("iouler", None): CONS,
}

DECIDED_FILE = Path(__file__).resolve().parent / "initial.fr.tsv"
DECIDED = {(lemma, pos): value for lemma, pos, value, _ in
           (line.split("\t") for line in DECIDED_FILE.read_text(encoding="utf-8").splitlines() if line)}

ELIDED = r"(?:[ldjmtsnc]|qu|jusqu|lorsqu|puisqu|quoiqu|presqu)['’]"
# the forms these words keep before a consonant, and the ones they take before a vowel
BEFORE_CONSONANT = r"(?:le|la|de|du|au|je|me|te|se|ne|que|ce|ma|ta|sa|beau|nouveau|vieux)\s+"
BEFORE_VOWEL = r"(?:cet|bel|nouvel|vieil)\s+"


def first_sounds(lexeme):
    """The kinds of sound the lemma begins with, over every way of saying it: "vowel", "glide", "consonant". A way
    of saying another spelling of the word (yogourt under yaourt) is not one of them."""
    kinds = set()
    for said in lexeme.get("pronunciations") or []:
        ipa = (said.get("ipa") or "").lstrip("/[").lstrip("ˈˌ.‿ ")
        if ipa and said.get("spelling") in (None, lexeme.get("lemma")):
            kinds.add("glide" if ipa[0] in GLIDES else "vowel" if ipa[0] in VOWELS else "consonant")
    return kinds


def plain(letter):
    return unicodedata.normalize("NFD", letter.lower())[:1]


def from_examples(lexeme):
    """What the lexeme's own examples show of the word before its lemma or one of its forms, when they all agree."""
    lemma = lexeme.get("lemma") or ""
    words = {lemma, lemma + "s"} | {form.get("form") or "" for form in lexeme.get("forms") or []}
    target = "(?:" + "|".join(re.escape(w) for w in sorted(words - {""}, key=len, reverse=True) if plain(w[0]) == plain(lemma[0])) + r")(?![\w-])"
    seen = set()
    for sense in lexeme.get("senses") or []:
        text = sense.get("example") or ""
        if re.search(rf"(?iu)(?<![\w'’-])(?:{ELIDED}|{BEFORE_VOWEL}){target}", text):
            seen.add(VOWEL)
        if re.search(rf"(?iu)(?<![\w'’-]){BEFORE_CONSONANT}{target}", text):
            seen.add(CONS)
    return seen.pop() if len(seen) == 1 else None


def from_spelling(lemma):
    """A word whose first sound is /j/, /w/ or /ɥ/ and that does not begin with h, by how it is written."""
    start = unicodedata.normalize("NFC", lemma.lower()).split(" ")[0]
    if len(start) < 2:
        return None  # the pronoun of "y avoir" elides what is before it: il n'y a
    if plain(start[0]) not in "aeiou":
        return CONS  # le whisky, le week-end, le yaourt, le yoga, le jass
    if start[:2] in ("oi", "oy", "oî"):
        return VOWEL  # l'oiseau, l'oie
    if start[0] in "iï" and plain(start[1:2]) in set("aeiouy"):
        return VOWEL  # l'iode, l'ion, l'iambe
    return None


def settle(lang, lexeme):
    """Give a French lexeme its "initial" where the first sound does not decide it, and drop "h_aspire" in any
    language. Says where the value came from ("listed", "h_aspire", "example", "decided", "spelling"), or None when
    the lexeme needs none, already states one, or nothing here could tell."""
    grammar = lexeme.get("grammar") or {}
    flag = grammar.pop("h_aspire", None)
    lemma = lexeme.get("lemma") or ""
    if lang != "fr" or not lemma or "initial" in grammar:
        return None
    sounds = first_sounds(lexeme)
    listed = LISTED.get((lemma.lower(), lexeme.get("pos")), LISTED.get((lemma.lower(), None)))
    in_h = plain(lemma[0]) == "h" and sounds != {"consonant"}
    if not (listed or in_h or "glide" in sounds or isinstance(flag, bool)):
        return None
    value, source = listed, "listed"
    if value is None and isinstance(flag, bool):
        value, source = (CONS if flag else VOWEL), "h_aspire"
    if value is None and (value := from_examples(lexeme)):
        source = "example"
    if value is None and (value := DECIDED.get((lemma, lexeme.get("pos")))):
        source = "decided"
    if value is None and not in_h and (value := from_spelling(lemma)):
        source = "spelling"
    if value is None:
        return None
    lexeme["grammar"] = {**grammar, "initial": value}
    return source
