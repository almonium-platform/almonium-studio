"""How the word before treats the start of a word: the "initial" of a lexeme's grammar. Rules only, no model call.

French decides three things by the start of the next word: whether le, de or que loses its vowel (l'homme, le héros),
whether a silent final consonant is said (les amis with /z/, les héros without) and which form of a word is used (cet
or ce, bel or beau, mon or ma). For most words the first sound decides: a vowel takes all three, a consonant none. It
does not decide for a word that begins with h, for a word whose first sound is /j/, /w/ or /ɥ/ (l'oiseau and le
ouistiti both begin with /w/), or for the few that begin with a vowel and are treated as a consonant (le onze).

Prompt v4.12 asks the writer for the value. The entries written before it said it three ways: "h_aspire" for a word in
h, the note for the others (in more than one wording, and not always), or nowhere. settle() gives each such lexeme its
value from what the entry itself holds, in this order, and leaves it without one when none of them speaks:

  the writer's "initial"       an entry of v4.12 or later, and every older one a look was needed for (below)
  "h_aspire"                   what an older entry said of its h: true is Cons, false is Vowel
  the entry's own examples     "l'habitude" in an example is Vowel, "le hibou" is Cons; two that disagree say nothing
  the spelling                 a word that begins with a consonant letter (w, y, j) is Cons, one in oi- or in i
                               before a vowel is Vowel

A lexeme left without a value is one a reader of entries must not guess about. "h_aspire" is never published: it is
read here and dropped.

Italian (prompt v4.13) decides by the start of the next word which article and which form of a few words is used:
l', un, gli before a vowel (l'amico), lo, uno, gli before s and a consonant, z, gn, ps, x and the sound of y (lo
studente, lo zio, lo yogurt), il, un, i before any other consonant (il libro). The first sound decides, with s before
/j/ or /w/ counting as a plain consonant (il siero, il suono), except for four kinds of word, and these are the ones
given a value:

  a word that begins with h    the h is silent, so the sound says Vowel, and it is (l'hotel, l'hobby), but not for
                               all: la hostess and la hall do not elide, and lo haiku stands beside l'haiku
  a word that begins with /w/  l'uomo and l'uovo, il whisky and il web
  /j/ written u                l'Unicode; lo username beside l'username
  sw-                          lo swing and lo swahili, though their sound is that of il suono

The values are the French ones and "Impure": the word before takes the form it has before s and a consonant (lo, uno,
gli; la, una without elision). "Both" is a word before which speakers elide or do not (l'haiku, lo haiku). The order:

  the writer's "initial"       an entry of v4.13 or later, and every older one a look was needed for
  the entry's own examples     "camera d'hotel" is Vowel, "sul web" is Cons, "lo username" is Impure, "nella hall" is
                               no elision: Cons for a word in w, Impure otherwise
  the spelling                 w- is Cons, uo- is Vowel, sw- is Impure

Nothing here names a word. Until 23 December 2026 a word list in this module (le onze, le oui, le ouistiti, after
Grevisse and Goosse, Le Bon Usage, §§ 47-50) and two files beside it (initial.fr.tsv, 523 words in h; initial.it.tsv,
114 lexemes) held the values of the older entries that none of the rules above could tell. Each value was written into
its entry's own "initial" that day (656 lexemes), and the list and the files were deleted: an entry that needs a value
the rules cannot give states it, whoever wrote it. How those values were arrived at is in docs/LEXICON.md.
"""
import re
import unicodedata

VOWEL, CONS, BOTH, IMPURE = "Vowel", "Cons", "Both", "Impure"
GLIDES = "jwɥ"
VOWELS = "aeiouyɑɐɒæɛəɘɜɞɤɨɪɔɵœøʊʌʏɶɯɚ"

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


# Italian: what stands before the word in an example. "un" and "gli" stand before a vowel and before another sound
# alike, and are not read.
IT_ELIDED = r"(?:l|un|d|dell|all|dall|nell|sull|quell|bell|quest)['’]\s?"
IT_PLAIN = r"(?:il|del|al|dal|nel|sul|quel|bel|i|dei|ai|dai|nei|sui|quei)\s+"
IT_FULL = r"(?:lo|uno|dello|allo|dallo|nello|sullo|quello|bello)\s+"
IT_UNELIDED = r"(?:la|una|della|alla|dalla|nella|sulla|quella|questa)\s+"


def needs_it(lexeme):
    """Whether an Italian lexeme is one whose first sound does not decide: in h, with the sound of w, with the
    sound of y under a letter that is not i, j or y, or in sw-."""
    lemma = lexeme.get("lemma") or ""
    starts = {(said.get("ipa") or "").lstrip("/[").lstrip("ˈˌ.‿ ")[:1] for said in lexeme.get("pronunciations") or []
              if said.get("spelling") in (None, lemma)}
    return (plain(lemma[0]) == "h" or "w" in starts or ("j" in starts and plain(lemma[0]) not in "ijy")
            or lemma.lower().startswith("sw"))


def from_examples_it(lexeme):
    """What the lexeme's examples and collocations show of the word before its lemma, when they all agree."""
    lemma = lexeme.get("lemma") or ""
    target = re.escape(lemma) + r"(?![\w-])"
    unelided = CONS if plain(lemma[0]) == "w" else IMPURE  # la webcam as il web; la hostess as lo hobbit
    seen = set()
    for sense in lexeme.get("senses") or []:
        for text in [sense.get("example") or "", *(c for c in sense.get("collocations") or [] if isinstance(c, str))]:
            for before, value in ((IT_ELIDED, VOWEL), (IT_PLAIN, CONS), (IT_FULL, IMPURE), (IT_UNELIDED, unelided)):
                if re.search(rf"(?iu)(?<![\w'’-]){before}{target}", text):
                    seen.add(value)
    return seen.pop() if len(seen) == 1 else None


def from_spelling_it(lemma):
    start = lemma.lower()
    return CONS if start[:1] == "w" else VOWEL if start[:2] == "uo" else IMPURE if start[:2] == "sw" else None


def settle_it(lexeme, grammar):
    lemma = lexeme["lemma"]
    if not needs_it(lexeme):
        return None
    value, source = from_examples_it(lexeme), "example"
    if value is None and (value := from_spelling_it(lemma)):
        source = "spelling"
    if value is None:
        return None
    lexeme["grammar"] = {**grammar, "initial": value}
    return source


def settle(lang, lexeme):
    """Give a French or Italian lexeme its "initial" where the first sound does not decide it, and drop "h_aspire"
    in any language. Says where the value came from ("h_aspire", "example", "spelling"), or
    None when the lexeme needs none, already states one, or nothing here could tell."""
    grammar = lexeme.get("grammar") or {}
    flag = grammar.pop("h_aspire", None)
    lemma = lexeme.get("lemma") or ""
    if lang not in ("fr", "it") or not lemma or "initial" in grammar:
        return None
    if lang == "it":
        return settle_it(lexeme, grammar)
    sounds = first_sounds(lexeme)
    in_h = plain(lemma[0]) == "h" and sounds != {"consonant"}
    if not (in_h or "glide" in sounds or isinstance(flag, bool)):
        return None
    value, source = None, None
    if isinstance(flag, bool):
        value, source = (CONS if flag else VOWEL), "h_aspire"
    if value is None and (value := from_examples(lexeme)):
        source = "example"
    if value is None and not in_h and (value := from_spelling(lemma)):
        source = "spelling"
    if value is None:
        return None
    lexeme["grammar"] = {**grammar, "initial": value}
    return source
