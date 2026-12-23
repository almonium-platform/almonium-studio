"""A clause of a grammar note that says what a field of the entry can say is read into that field. Rules only, no
model call.

note_forms.py took the clauses that name a form. These say how the word is used, or something another field was
made for, and the writers said it in words because no key could say it or the prompt did not send them to the key:

  "usually with the", "used with the definite     "article": Def, Ind or No, on a noun or a name
   article: der Sudan", "without an article"
  "often in the plural"                           "number": "Plur" with "often": ["number"]
  "usually passive", "in negative sentences",     "used_in": the features of each form or kind of sentence named
  "in questions", "only in the third person"      (Voice Pass, Polarity Neg, Mood Int, Person 3), alternatives
  "takes a singular verb"                         "agreement": Sing, Plur or Both
  "placed after the noun", "before the noun"      "placement": Post or Pre; in English "before a noun" is
                                                  "position": "Attr", of a noun used before another noun too
  "used after être"                               "position": "Pred"
  "also written with a capital letter"            the other spelling under "spellings" (eurodollar, Eurodollar);
  "written with a capital in this sense"          on a sense, under that sense's own "spellings" as well, and the
                                                  senses not spoken of keep the spellings the word had
  "usually written with a capital letter",        that spelling with "frequency": "mainly" or "often" (earth,
  "often written with a small m"                  Earth mainly); beside a headword that is written so already, the
                                                  headword is the one marked and the other spelling is added
  "always capitalized" beside a capital,          nothing: the headword, "valency": "Refl", a frame that shows the
  "pronominal", "used as elevarse", "takes the    case or the mood, "auxiliary", "invariable" or "declension":
  genitive", "with sein", "not inflected",        "adjectival" says it already
  "declined like an adjective"

The first word of a clause on use says how far it holds: none, "always" or "only" for the plain value; "usually",
"mostly", "almost always" for "mainly"; "often", "frequently" for "often". "sometimes" and "rarely" are neither.

settle() takes a clause out of the note only when the clause says that and nothing else, and the field can take it:

  the clause is one of the shapes   "often used reflexively as X" beside a verb that is not marked reflexive
                                    stays, and so does "usually with estar"
  what follows only shows the word  "used with the article: le Vatican, au Vatican" shows the lemma in use and
                                    is dropped; "without an article, mostly in avoir sommeil" names the phrase
                                    the word lives in, and the clause stays whole
  a named word is that spelling     "written with a capital: la Mafia" names the lemma with a capital. "written
                                    with a capital: gli Esteri" beside "estero" names the plural, and stays
  the field does not say otherwise  a headword in small letters keeps "always written with a capital"; a noun
                                    whose number is "mainly" Plur keeps "often in the plural"
  a mark holds where it is put      a spelling's "frequency" holds in every sense that carries the spelling, so
                                    "usually with a capital" under one sense is read only when no other sense is
                                    written both ways, and a spelling marked "mainly" keeps a sense's "often"

"a trademark, often written with a capital J" loses its second half and keeps "a trademark". split() makes two
clauses of "usually singular, with the", each with the first's "usually", so that each key's rule reads its half.

Nothing here names a word of a language, except the reflexive pronouns, the articles, the verb "be" and the
perfect auxiliaries the schema itself names.
"""
import re

from note_forms import ARTICLES, MOSTLY, _plain

WORD = r"[^\W\d_]+(?:[-'’·][^\W\d_]+)*"
ALSO = r"(?:also|sometimes|occasionally)"
OFTEN_SO = r"(?:often|frequently|commonly)"
ALWAYS = r"(?:always|normally)"
EXAMPLES = r"(?:\s*[:(,]\s*(?:as |written )?(?P<examples>[^();]*?)\)?)?"
HERE = r"(?: in this sense| in this meaning| here| when used in this sense)?"
LETTER = r"(?:letter|initial|(?P<letter>[^\W\d_]))"
WRITTEN = r"(?:written |spelled |spelt )?"
CAPITAL = (rf"(?:{WRITTEN}with (?:a |an )?(?:initial )?capital(?: {LETTER})?|{WRITTEN}with (?:a |an )?capital initial|"
           r"capitali[sz]ed|written capitali[sz]ed)")
SMALL = (rf"(?:{WRITTEN}with (?:a |an )?(?:small|lower-case|lowercase|lower case)(?: initial)? {LETTER}|"
         r"(?:written |spelled |spelt )?(?:in )?(?:lower case|lower-case|lowercase)|not capitali[sz]ed|uncapitali[sz]ed)")
TRADEMARK = r"(?P<mark>(?:originally |formerly )?an? (?:trademark|trade mark|brand name|registered trademark)),? ?(?:and )?"

PRONOUNS = ("se", "si", "sich", "s'", "s’")  # what a language adds to a verb to make it pronominal
PRONOMINAL = r"(?:pronominal|reflexive)(?: verb| use| form)?"
AS = rf"(?:(?:used |conjugated )?(?:only )?(?:pronominally |reflexively )?as (?:the )?(?:pronominal |reflexive )?)(?P<as>{WORD}(?: {WORD})*)"

CASES = {"genitive": "Gen", "dative": "Dat", "accusative": "Akk"}
MOODS = {"subjunctive": "subj", "indicative": "ind", "infinitive": "inf"}
SHOWS = {"Gen": r"\+ ?Gen\b|\bjmds\.", "Dat": r"\+ ?Dat\b|\bjmdm\.", "Akk": r"\+ ?Akk\b|\bjmdn\.",
         "subj": r"\+ ?(?:subj|cong|conj)", "ind": r"\+ ?ind", "inf": r"\+ ?inf\b|\bzu tun\b|\bto do\b|\bdo sth\b"}
TAKES = r"(?:takes|governs|requires|with|followed by|used with|is followed by|is used with|construed with)"

AUXILIARY = {"haben": "have", "avoir": "have", "avere": "have", "ter": "have", "haver": "have", "sein": "be", "être": "be",
             "essere": "be"}
AUX = "|".join(AUXILIARY)


def shape(pattern):
    return re.compile(f"^{pattern}$", re.IGNORECASE)


SHAPES = [
    ("capital", shape(rf"(?:{TRADEMARK})?(?P<how>{ALSO}|{OFTEN_SO}|{ALWAYS}|{MOSTLY})? ?{CAPITAL}{HERE}{EXAMPLES}")),
    ("small", shape(rf"(?:{TRADEMARK})?(?P<how>{ALSO}|{OFTEN_SO}|{ALWAYS}|{MOSTLY})? ?{SMALL}{HERE}{EXAMPLES}")),
    ("pronominal", shape(rf"(?P<how>{ALWAYS}|only|almost always|nearly always|{MOSTLY})? ?(?:used )?(?:{PRONOMINAL}|{AS})")),
    ("pronominal", shape(rf"(?P<how>{ALWAYS}|only|almost always|nearly always|{MOSTLY})? ?(?:used )?{PRONOMINAL}[:,]? \(?(?P<as>{WORD}(?: {WORD})*)\)?")),
    ("takes", shape(rf"(?P<how>{ALWAYS} )?{TAKES} (?:the |an? )?(?P<what>{'|'.join([*CASES, *MOODS])})(?: case| mood| object| complement)?")),
    ("auxiliary", shape(rf"(?P<how>also |sometimes )?(?:conjugated |used )?(?:with|takes) (?:the auxiliary )?(?P<aux>{AUX})"
                        rf"(?: (?:or|and) (?P<other>{AUX}))?(?: as (?:its |the )?auxiliary)?")),
    ("invariable", shape(r"(?:invariable|indeclinable|not inflected|not declined|uninflected|does not inflect|does not decline)")),
    ("adjectival", shape(rf"(?:(?:declined|declines|inflected|inflects) like an adjective|adjectival declension|"
                         rf"takes adjective endings){EXAMPLES}")),
]


def _capital(lemma, letter, upper):
    """The lemma with the first letter of one of its words in the other case: the word that begins with the letter
    the clause names, else the first. None when the lemma has that case already or the letter is in no word."""
    words = lemma.split(" ")
    for k, word in enumerate(words):
        if letter and word[:1].lower() != letter.lower():
            continue
        turned = (word[:1].upper() if upper else word[:1].lower()) + word[1:]
        if turned == word:
            return None
        return " ".join(words[:k] + [turned] + words[k + 1:])
    return None


def _names(examples, spelling):
    """Whether what stands after the clause is that spelling and nothing else, with or without an article, as many
    times as the writer cared to show it (la Mafia; the Outback, Outback)."""
    for example in re.split(r"\s*(?:,| or | and |/)\s*", examples.strip().strip("\"'«»“”")):
        words = [w for w in example.replace("l'", "l' ").replace("l’", "l’ ").split() if w.lower() not in ARTICLES]
        if " ".join(words) != spelling:
            return False
    return True


def _pronominal_of(word, lemma):
    """Whether a word is the lemma with the language's reflexive pronoun on it: elevarse, enjoar-se, laurearsi,
    prodursi, se repentir, sich wappnen; abrirse camino for abrir camino."""
    said, own = _plain(word).split(" "), _plain(lemma).split(" ")
    if said[0] in PRONOUNS or said[0][:2] in ("s'", "s’"):
        rest = said[1:] if said[0] in PRONOUNS else [said[0][2:], *said[1:]]
        return rest == own
    if len(said) != len(own) or said[1:] != own[1:]:
        return False
    first = said[0]
    if first == own[0]:
        return any(first.endswith(p) or first.endswith("-" + p) for p in ("se", "si"))  # the lemma is pronominal itself
    for pronoun in ("-se", "se", "si"):
        if first.endswith(pronoun):
            stem = first[:-len(pronoun)]
            if own[0] in (stem, stem + "e", stem + "re"):
                return True
    return False


def _is_reflexive(grammar):
    return grammar.get("valency") == "Refl" or grammar.get("reflexive") is True


def _frames(lexeme, sense):
    senses = [sense] if sense is not None else lexeme.get("senses") or []
    return [frame for s in senses for frame in s.get("frames") or []]


def read(clause, lexeme, lang, holder, sense=None):
    """What a clause of a note says, as steps that put it in the fields: [] when a field says it already, None when
    the clause is none of the shapes or the field cannot take it. A step is ("spelling", text, whether the sense is
    written only so), ("frequency", text, "mainly" or "often") or ("keep", what stays of the clause)."""
    text = clause.strip().rstrip(".").strip()
    lemma = lexeme.get("lemma") or ""
    for kind, pattern in SHAPES:
        found = pattern.match(text)
        if not found:
            continue
        said = found.groupdict()
        how = (said.get("how") or "").strip().lower()
        steps = None
        if kind in ("capital", "small"):
            steps = _spelling(kind == "capital", how, said, lexeme, lemma, sense)
        elif kind == "pronominal":
            own = holder.get("grammar") or {}
            told = _is_reflexive(own) or (sense is not None and _is_reflexive(lexeme.get("grammar") or {}))
            mostly = how and re.fullmatch(MOSTLY, how) and how not in ("almost always", "nearly always")
            fits = "valency" in (own.get("mainly") or []) if mostly else True
            if lexeme.get("pos") in ("VERB", "AUX") and told and fits and (not said.get("as") or _pronominal_of(said["as"], lemma)):
                steps = []
        elif kind == "takes":
            steps = _takes(said["what"].lower(), lexeme, sense)
        elif kind == "auxiliary":
            field = (holder.get("grammar") or {}).get("auxiliary")
            named = {AUXILIARY[said["aux"].lower()]} | ({AUXILIARY[said["other"].lower()]} if said.get("other") else set())
            if (field == "both" and (how or len(named) == 2)) or (not how and named == {field}):
                steps = []
        elif kind == "adjectival":
            told = "adjectival" in ((holder.get("grammar") or {}).get("declension"), (lexeme.get("grammar") or {}).get("declension"))
            if told and (not said.get("examples") or _shows_the_word(said["examples"], lexeme)):
                steps = []
        elif (holder.get("grammar") or {}).get("invariable") is True or (lexeme.get("grammar") or {}).get("invariable") is True:
            steps = []
        if steps is not None:
            return steps
    return None


def _spelling(upper, how, said, lexeme, lemma, sense):
    if not lemma:
        return None
    keep = [("keep", said["mark"])] if said.get("mark") else []
    named = said.get("examples")
    level = "mainly" if re.fullmatch(MOSTLY, how or "") else "often" if re.fullmatch(OFTEN_SO, how or "") else None
    has = lemma[:1].isupper() if not said.get("letter") else None
    if said.get("letter"):
        word = next((w for w in lemma.split(" ") if w[:1].lower() == said["letter"].lower()), None)
        if word is None:
            return None
        has = word[:1].isupper()
    if " " in lemma and not said.get("letter") and not (named and has != upper):
        if has == upper and not level and (not how or re.fullmatch(ALWAYS, how)) and (not named or _names(named, lemma)):
            return keep
        return None  # of several words, which one?
    other = _capital(lemma, said.get("letter"), not has)  # the word written the other way
    if has == upper:  # the headword is written so
        if (not how or re.fullmatch(ALWAYS, how)) and (not named or _names(named, lemma)):
            return keep
        if level and other and (not named or _names(named, lemma)) and _marks(lexeme, sense, lemma, other, level):
            return [("spelling", other, False), ("frequency", lemma, level), *keep]  # and the other way less often
        return None
    if other is None or (named and not _names(named, other)):
        return None  # "written with a capital: gli Esteri" names the plural, not this word with a capital
    if re.fullmatch(ALSO, how or ""):
        return [("spelling", other, False), *keep]
    if level:
        return [("spelling", other, False), ("frequency", other, level), *keep] if _marks(lexeme, sense, other, other, level) else None
    if sense is not None:
        return [("spelling", other, True), *keep]  # this sense is written so, and only so
    return None  # "written with a capital" of a whole word that is not: the headword says otherwise


def _marks(lexeme, sense, text, added, level):
    """Whether a spelling can be marked with how often the word is written so. The mark holds in every sense that
    carries the spelling beside another, so one sense's note marks it only when no other sense will be written
    both ways; and a spelling that has a mark keeps it."""
    listed = lexeme.get("spellings") or []
    stands = next((s.get("frequency") for s in listed if s["text"] == text), None)
    if stands:
        return stands == level
    if any(s.get("frequency") for s in listed):
        return False  # another spelling is the one marked
    senses = lexeme.get("senses") or []
    if sense is None or len(senses) < 2:
        return True
    before = [s["text"] for s in listed] or [lexeme["lemma"]]
    for other in senses:
        if other is sense:
            continue
        carried = other.get("spellings") or [s for s in before if s != added] or before
        if text in carried and len(carried) > 1:
            return False
    return True


def _takes(what, lexeme, sense):
    """A case or a mood that one of the frames concerned shows is told twice. Where no frame shows it the clause
    stays: which place of the frame the case belongs to is not something the clause says."""
    mark = CASES.get(what) or MOODS.get(what)
    if any(re.search(SHOWS[mark], frame, re.IGNORECASE) for frame in _frames(lexeme, sense)):
        return []
    return None


def _apply(steps, lexeme, sense):
    """Put the steps in the fields."""
    senses = lexeme.get("senses") or []
    for step in steps:
        if step[0] == "frequency":
            next(s for s in lexeme["spellings"] if s["text"] == step[1])["frequency"] = step[2]
        if step[0] != "spelling":
            continue
        _, text, only = step
        before = [s["text"] for s in lexeme.get("spellings") or []] or [lexeme["lemma"]]
        if text not in before:
            lexeme["spellings"] = [*(lexeme.get("spellings") or [{"text": lexeme["lemma"]}]), {"text": text}]
        if sense is not None and len(senses) > 1:
            for other in senses:  # the senses not spoken of are written as the word was
                if other is not sense and not other.get("spellings"):
                    other["spellings"] = [s for s in before if s != text] or before
            own = sense.get("spellings") or before
            sense["spellings"] = [text] if only else [*own, *([] if text in own else [text])]


# What the keys of v4.18 say. A clause of these shapes is about how the word is used, and its first word says how far
# it holds: nothing or "always" for a plain value, "usually" for "mainly", "often" for "often".
PLAINLY = r"(?:always|only|invariably|exclusively)"
MAINLY = rf"(?:{MOSTLY}|most often|almost only|almost exclusively|nearly only|in most cases)"
OFTEN = r"(?:often|frequently|commonly|very often|quite often)"
HOW = rf"(?:(?P<how>{PLAINLY}|{MAINLY}|{OFTEN}) )?"
USED = r"(?:used |found |met |seen |placed |put |written )?"
SHOWN = r"(?:\s*[:(,]\s*(?:as in |as |e\.g\. )?(?P<shown>[^();]*?)\)?)?"
THE = r"(?:the|\"the\"|'the'|“the”)"
AN = r"(?:an?|\"an?\"|'an?'|“an?”|a or an)"
ARTICLE_WORD = rf"(?: (?:{'|'.join(sorted(ARTICLES - {'the', 'an', 'a'}, key=len, reverse=True))}))?"
NOUNS = ("NOUN", "PROPN")
MODIFIERS = ("ADJ", "ADV", "NUM", "DET")
SIDES = ("fr", "es", "it", "pt")  # the languages whose adjectives stand on either side of the noun
BE = r"(?:the verb )?(?:to )?(?:be|être|sein|essere)"

IN_SENTENCE = [  # what a clause names the form or the kind of sentence with, and the features that say it
    (r"(?:in the |in |as a |as the )?passive(?: voice| form)?", {"Voice": "Pass"}),
    (r"(?:in |in the )?(?:the )?negative(?: sentences| clauses| contexts| form| statements)?|negated|in negatives|with a negative", {"Polarity": "Neg"}),
    (r"in (?:a |the )?(?:questions?|interrogative(?: sentences| clauses)?)|(?:the )?questions?", {"Mood": "Int"}),
    (r"(?:in |as )(?:the |an? )?(?:imperative|order|command|instruction)|(?:the )?imperative", {"Mood": "Imp"}),
    (r"(?:in |in the )?(?:the )?third[- ]person singular", {"Person": "3", "Number": "Sing"}),
    (r"(?:in |in the )?(?:the )?third[- ]person plural", {"Person": "3", "Number": "Plur"}),
    (r"(?:in |in the )?(?:the )?third[- ]person(?: only| forms)?", {"Person": "3"}),
    (r"(?:in |as )?(?:the |an? )?(?:past |present )?participle", {"VerbForm": "Part"}),
    (r"(?:in |as )?(?:the |an )?infinitive", {"VerbForm": "Inf"}),
    (r"(?:in )?(?:the )?(?:progressive|continuous)(?: tenses| form| forms)?", {"Aspect": "Prog"}),
]
IN_SENTENCE = [(re.compile(f"^(?:{pattern})$", re.IGNORECASE), features) for pattern, features in IN_SENTENCE]

USES = [
    ("article", "Def", NOUNS, None, shape(rf"{HOW}{USED}with {THE}{SHOWN}"), ("en",)),
    ("article", "Def", NOUNS, None, shape(rf"{HOW}{USED}(?:with |takes |preceded by )(?:the|a|its) (?:definite )?article{ARTICLE_WORD}{SHOWN}"), None),
    ("article", "Ind", NOUNS, None, shape(rf"{HOW}{USED}with (?:{AN}|the indefinite article){SHOWN}"), ("en",)),
    ("article", "No", NOUNS, None, shape(rf"{HOW}{USED}(?:without|with no) (?:an |the |any |a )?(?:definite )?article{SHOWN}"), None),
    ("article", "No", NOUNS, None, shape(rf"{HOW}(?:takes )?no article{SHOWN}"), None),
    ("number", "Plur", NOUNS, "often", shape(rf"(?P<how>{OFTEN}) {USED}(?:in (?:the )?)?plural{SHOWN}"), None),
    ("number", "Sing", NOUNS, "often", shape(rf"(?P<how>{OFTEN}) {USED}(?:in (?:the )?)?singular{SHOWN}"), None),
    ("agreement", "Both", NOUNS, None, shape(rf"{HOW}(?:takes|{USED}with|followed by|has) (?:either )?a (?:singular or (?:a )?plural|plural or (?:a )?singular) verb"), None),
    ("agreement", "Sing", NOUNS, None, shape(rf"(?:plural in form,? but |plural in form and )?{HOW}(?:takes|{USED}with|followed by|has) a singular verb"), None),
    ("agreement", "Plur", NOUNS, None, shape(rf"(?:singular in form,? but |singular in form and )?{HOW}(?:takes|{USED}with|followed by|has) a plural verb"), None),
    ("placement", "Post", MODIFIERS, None, shape(rf"{HOW}(?:{USED}|goes |comes |stands )(?:after|following) (?:the|a|its) noun(?: it (?:modifies|describes|qualifies))?{SHOWN}"), None),
    ("placement", "Post", MODIFIERS, None, shape(rf"{HOW}follows (?:the|a|its) noun{SHOWN}"), None),
    ("placement", "Pre", MODIFIERS, None, shape(rf"{HOW}(?:{USED}|goes |comes |stands )before (?:the|a|its) noun(?: it (?:modifies|describes|qualifies))?{SHOWN}"), SIDES),
    ("placement", "Pre", MODIFIERS, None, shape(rf"{HOW}precedes (?:the|a|its) noun{SHOWN}"), SIDES),
    ("position", "Attr", ("ADJ", "NOUN"), None, shape(rf"{HOW}{USED}before (?:an?|the|another|other) nouns?{SHOWN}"), ("en",)),
    ("position", "Pred", ("ADJ",), None, shape(rf"(?:not|never) {USED}before (?:a|the) noun{SHOWN}"), ("en",)),
    ("position", "Pred", ("ADJ", "ADV"), None, shape(rf"{HOW}{USED}after {BE}{SHOWN}"), ("en", "fr", "de", "it")),
    ("used_in", None, None, None, shape(rf"{HOW}{USED}(?P<where>[^:();,]+?){SHOWN}"), None),
]
LEVEL_KEYS = ("mainly", "often")
SAYS_MORE = set("mostly mainly usually especially only in often particularly almost chiefly except but when with after before for".split())
JOINED = re.compile(r"\s*(?:,| or | and |/)\s*")
SPLIT = re.compile(rf"^(?P<how>{PLAINLY}|{MAINLY}|{OFTEN}) (?P<number>singular|plural|uncountable|countable),? (?:and )?"
                   rf"(?P<again>(?:{PLAINLY}|{MAINLY}|{OFTEN}) )?(?P<rest>with(?:out)? .+)$", re.IGNORECASE)


def _level(how):
    how = (how or "").strip().lower()
    if not how or re.fullmatch(PLAINLY, how):
        return None
    return "often" if re.fullmatch(OFTEN, how) else "mainly"


def _shows_the_word(shown, lexeme):
    """Whether what stands after the clause only shows the word in use: each example holds every word of the lemma,
    or of one of its forms, and at most three more (le Vatican, au Vatican; in the negative: it's not an exact
    science is longer, and the clause stays)."""
    spellings = [lexeme.get("lemma") or "", *[f.get("form") or "" for f in lexeme.get("forms") or []]]
    for example in re.split(r"\s*(?:,| or | and |;)\s*", shown.strip().strip("\"'«»“”")):
        words = [_plain(w) for w in re.findall(WORD, example)]
        if not words or len(words) > max(len(s.split()) for s in spellings) + 3 or words[0] in SAYS_MORE:
            return False  # "mostly in avoir sommeil" names the phrase the word lives in, which is more
        if not any(all(any(word.startswith(_plain(part)[:4]) for word in words) for part in spelling.split())
                   for spelling in spellings if spelling):
            return False
    return True


def _in_sentence(where):
    """The features of each form or kind of sentence a clause names ("the negative or the imperative"), or None."""
    found = []
    for part in JOINED.split(where.strip()):
        features = next((f for pattern, f in IN_SENTENCE if pattern.match(part)), None)
        if features is None:
            return None
        if features not in found:
            found.append(dict(features))
    return found or None


def use(clause, lexeme, lang):
    """What a clause says of how the word is used, as (key, value, level): level is None, "mainly" or "often".
    None when the clause is none of the shapes."""
    text = clause.strip().rstrip(".").strip()
    for key, value, kinds, level, pattern, languages in USES:
        found = pattern.match(text)
        if not found or (kinds and lexeme.get("pos") not in kinds) or (languages and lang not in languages):
            continue
        said = found.groupdict()
        if said.get("shown") and not _shows_the_word(said["shown"], lexeme):
            continue
        if key == "used_in":
            value = _in_sentence(said["where"])
            if value is None:
                continue
        return key, value, level or _level(said.get("how"))
    return None


def _set(grammar, key, value, level):
    """Put a value and how far it holds in a grammar. False, and nothing changed, when the grammar says otherwise."""
    stands = next((name for name in LEVEL_KEYS if key in (grammar.get(name) or [])), None)
    if (key in grammar and (grammar[key] != value or stands != level)) or (key not in grammar and stands):
        return False
    grammar[key] = value
    if level:
        grammar[level] = sorted(set(grammar.get(level) or []) | {key})
    return True


def split(lexeme):
    """"usually singular, with the" says two things of two keys: it is made two clauses, each with the first's
    "usually", so that each is read by the rule for its key. Says how many clauses were split."""
    done = 0
    for holder in [lexeme, *(lexeme.get("senses") or [])]:
        note = (holder.get("grammar") or {}).get("note")
        if not note:
            continue
        clauses = []
        for clause in re.split(r"\s*;\s*", note):
            found = SPLIT.match(clause.strip().rstrip("."))
            if found:
                clauses += [f"{found['how']} {found['number']}", f"{found['again'] or found['how'] + ' '}{found['rest']}"]
                done += 1
            elif clause.strip():
                clauses.append(clause)
        holder["grammar"]["note"] = "; ".join(clauses)
    return done


def _settle(holder, lexeme, lang, sense=None):
    note = (holder.get("grammar") or {}).get("note")
    if not note:
        return 0
    clauses = [c for c in re.split(r"\s*;\s*", note) if c.strip()]
    kept, gone = [], 0
    for clause in clauses:
        steps = read(clause, lexeme, lang, holder, sense)
        if steps is None:
            said = use(clause, lexeme, lang)
            if said is None or not _set(holder["grammar"], *said):
                kept.append(clause)
            else:
                gone += 1
            continue
        _apply(steps, lexeme, sense)
        gone += 1
        kept.extend(step[1] for step in steps if step[0] == "keep")
    if not gone:
        return 0
    grammar = holder["grammar"]
    if kept:
        grammar["note"] = "; ".join(kept)
    else:
        del grammar["note"]
        if not grammar:
            del holder["grammar"]
    return gone


def settle(lang, lexeme):
    """Read into fields each clause of the lexeme's grammar note, and its senses', that says what a field can say.
    Returns how many clauses went."""
    if not lexeme.get("lemma"):
        return 0
    return _settle(lexeme, lexeme, lang) + sum(_settle(sense, lexeme, lang, sense) for sense in lexeme.get("senses") or [])
