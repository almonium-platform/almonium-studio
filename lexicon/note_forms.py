"""A clause of a grammar note that names a form, or says what the forms are, is read into the field that says it.
Rules only, no model call.

A writer of a Romance language is asked for a noun's or an adjective's forms only when they are irregular, and for
a learner the regular ones are still worth a word: "feminine mexicana", "plural turolenses", "same form for
masculine and feminine". With no field asked for, the word went into the note: of the 40,000 word-level notes of 23
December 2026 almost half were of this kind, 8,600 of them Spanish. A note is for what no key can say. These the
keys can say:

  "feminine X"                           a form X with Gender=Fem, Number=Sing ("the feminine is X", "feminine X for
                                         a woman", "féminin : X")
  "plural X", "plural X or Y"            a form with Number=Plur (German: Case=Nom as well, as its nouns list it);
                                         "plural X, Y" beside a feminine is the masculine and the feminine plural
  "same form in the plural"              the lemma as its own plural; nothing where "invariable" already says it
  "same form for masculine and feminine" "gender": "Com": one form for both genders, as on a noun (el/la artista)
  "same form for both genders and numbers"  "invariable": true
  "usually plural", "plural rare"        "number" with "mainly": ["number"], on the lexeme or on the sense whose note
                                         it is ("often" is not "mainly", and stays a note)

settle() takes a clause out of the note only when the clause says that and nothing else, and the field can take it:

  the clause is one of the shapes  every word of it is a word such a clause is made of, a form, or an example made of
                                   the lemma and its forms with their articles. "feminine moustachue is rare" says
                                   more, and stays whole
  a named form is the word's own   it has as many words as the lemma and begins as the lemma does (régimen,
                                   regímenes; élu local, élue locale). "the feminine is mujer" names another word
  the field does not say otherwise a lexeme that lists another plural keeps "plural X" as a note, one that states a
                                   number keeps "usually plural" unless it states that very thing

A form the lexeme already lists is not listed again, and the clause goes all the same: it was told twice. A note
left with no clause is removed.

Nothing here names a word of a language, except the articles that stand before an example.
"""
import re
import unicodedata

WORD = r"[^\W\d_]+(?:[-'’·][^\W\d_]+)*"
PHRASE = rf"{WORD}(?: {WORD})*?"  # as few words as the rest of the clause allows
SEVERAL = rf"{PHRASE}(?:(?:, | or | and | / ){PHRASE})*?"
ARTICLES = set("el la los las lo un una unos unas le les l' une des o a os as um uma uns umas il i gli l’ uno der die das "
               "ein eine the an".split())

FEMININE = r"(?:the )?(?:feminine|féminin|femminile|feminino|femenino|fem\.)(?: form)?(?:, for a woman,)?(?: is|: ?| :)? ?"
WOMAN = (r"(?:,? (?:for|of|when said of|when referring to|when it refers to|said of|used for|is used for) an? (?:woman|female|girl)"
         r"(?: or (?:an? )?girl)?)?")
PLURAL = r"(?:the )?(?:plural|pluriel|plurale|pl\.)(?: forms?)?(?: is| are|: ?| :)? ?(?P<also>also |auch )?"
NO_ACCENT = r"(?:,? without (?:the |an? )?(?:written )?accent(?: mark)?)?"
MOSTLY = r"(?:usually|mostly|mainly|chiefly|generally|normally|typically|predominantly|largely|almost always|nearly always)"
RARE = r"(?:rare|rarely used|seldom used|uncommon|hardly ever used|rarely found|selten|ungebräuchlich|unüblich)"
EXAMPLES = r"(?:\s*[:(]\s*(?P<examples>[^()]*?)\)?)?"
BOTH_GENDERS = (r"(?:both genders|masculine and (?:the )?feminine|feminine and (?:the )?masculine|either gender|the two genders|"
                r"the feminine)")
ONE_FORM = r"(?:the )?(?:same|one|a single|single|only one) (?:singular )?form (?:for|in) (?:the )?"


def shape(pattern):
    return re.compile(f"^{pattern}$", re.IGNORECASE)


SHAPES = [
    ("same plural", shape(r"(?:the )?(?:same form in (?:the )?(?:singular and (?:the )?)?plural|plural (?:is )?unchanged|"
                          r"unchanged in the plural|invariable in the plural|plural (?:is )?the same(?: as (?:the )?singular)?|"
                          r"(?:the )?plural (?:is )?identical(?: to the singular)?|same in the plural|does not change in the plural|"
                          r"singular and plural (?:are )?the same|same form in singular and plural|"
                          r"même forme au singulier et au pluriel)" + EXAMPLES)),
    ("same singular", shape(ONE_FORM + BOTH_GENDERS + r"(?: in the)? singular" + EXAMPLES)),
    ("same singular", shape(r"one (?:singular )?form for both genders in the singular" + EXAMPLES)),
    ("invariable", shape(ONE_FORM + r"(?:both genders and (?:both )?numbers|both genders and in the plural|every gender and number|"
                                    r"all genders and numbers|both numbers and genders|masculine and feminine, singular and plural|"
                                    r"(?:the )?masculine, (?:the )?feminine,? (?:singular )?and (?:the )?plural)" + EXAMPLES)),
    ("same gender", shape(ONE_FORM + BOTH_GENDERS + EXAMPLES)),
    ("same gender", shape(r"(?:invariable in gender|masculine and feminine (?:are )?(?:the same|alike|identical)|"
                          r"même forme aux deux genres|same in (?:the )?masculine and (?:the )?feminine)" + EXAMPLES)),
    ("feminine+plural", shape(rf"{FEMININE}(?P<forms>{PHRASE}){WOMAN}[,;]? (?:and )?{PLURAL}(?P<plurals>{SEVERAL})")),
    ("feminine", shape(rf"{FEMININE}(?P<forms>{PHRASE}){WOMAN}")),
    ("feminine", shape(rf"a woman is(?: called)? (?P<forms>{PHRASE})")),
    ("gendered plurals", shape(rf"{PLURAL}(?P<masculine>{PHRASE}) \((?:m|m\.|masc\.|masculine)\), (?P<feminine>{PHRASE}) \((?:f|f\.|fem\.|feminine)\)")),
    ("plural", shape(rf"{PLURAL}(?P<plurals>{SEVERAL}){NO_ACCENT}")),
    ("mostly", shape(rf"{MOSTLY}(?: used| found| met| occurs)?(?: in(?: the)?)? (?P<number>plural|singular)" + EXAMPLES)),
    ("mostly", shape(rf"(?:used |found |met |occurs )?{MOSTLY} in(?: the)? (?P<number>plural|singular)" + EXAMPLES)),
    ("rare", shape(rf"(?:the )?(?P<number>plural|singular)(?: form)?(?: (?P<forms>{PHRASE}))??(?: is| are)?,? {RARE}")),
    ("rare", shape(r"(?:rare|rarely used|rarely found|seldom used) in(?: the)? (?P<number>plural|singular)")),
]

FEMININE_CELL = {"Gender": "Fem", "Number": "Sing"}
MASCULINE_PLURAL = {"Gender": "Masc", "Number": "Plur"}
FEMININE_PLURAL = {"Gender": "Fem", "Number": "Plur"}
NOMINATIVE = {"de": {"Case": "Nom"}}  # a language whose nouns are listed by case names the case of these forms
INFLECTS_FOR_GENDER = ("ADJ", "NOUN", "DET", "PRON", "NUM")
# The languages whose nouns and adjectives are listed with a feminine (prompting.ROMANCE_FORMS). Elsewhere the
# feminine of a noun is a word of its own with a "feminine_of" relation (Französin of Franzose), and stays in the note.
FEMININE_IS_A_FORM = ("fr", "es", "it", "pt")
# Words of a clause that are never a form: "plural unchanged" beside the lemma "underdog" begins as the lemma does.
NOT_A_FORM = set("unchanged invariable rare rarely only also usually regular irregular same identical uncommon common none "
                 "not used often sometimes possible optional unknown both either singular plural feminine masculine".split())


def _plain(word):
    """A word without its accents and case, to hold two forms of one word against each other."""
    return "".join(c for c in unicodedata.normalize("NFD", word.casefold()) if not unicodedata.combining(c)).replace("’", "'")


def own_form(form, lemma):
    """Whether a named form is plausibly a form of the lemma and not another word: as many words, and each begins as
    the lemma's does (two letters, or the whole of a shorter word)."""
    a, b = form.split(" "), lemma.split(" ")
    if len(a) != len(b):
        return False
    for mine, theirs in zip(a, b):
        mine, theirs = _plain(mine), _plain(theirs)
        need = min(2, len(theirs), len(mine))
        if mine[:need] != theirs[:need]:
            return False
    return True


def _named(text, lemma):
    """The forms a clause names, each without the article before it; None when one of them is not the word's own."""
    forms = []
    for phrase in re.split(r"\s*(?:,| or | and | / )\s*", text.strip()):
        words = phrase.split(" ")
        if len(words) == len(lemma.split(" ")) + 1 and words[0].lower() in ARTICLES:
            words = words[1:]
        form = " ".join(words)
        if not form or not own_form(form, lemma) or any(w.lower() in NOT_A_FORM for w in words if _plain(w) not in _plain(lemma).split(" ")):
            return None
        forms.append(form)
    return forms


def _examples_are_the_word(examples, lexeme):
    """An example after the clause shows only the word: the lemma or a form it lists, with an article before it."""
    if not examples:
        return True
    known = {_plain(lexeme.get("lemma") or "")} | {_plain(f.get("form") or "") for f in lexeme.get("forms") or []}
    for phrase in re.split(r"\s*(?:,| or | and |;)\s*", examples.strip(" .")):
        words = [w for w in phrase.split(" ") if w]
        while words and (words[0].lower() in ARTICLES or re.fullmatch(r"(?:el|los|un|il|le|der|o|os)/(?:la|las|una|la|la|die|a|as)", words[0].lower())):
            words = words[1:]
        if not words or _plain(" ".join(words)) not in known:
            return False
    return True


def _in_cell(features, cell):
    """Whether a listed form's features put it in the cell: each value of the cell is one of the form's."""
    return all(str(value) in str((features or {}).get(key) or "").split(",") for key, value in cell.items())


def _plurals(lexeme):
    """The plurals the lexeme lists that are not a feminine's."""
    return [f for f in lexeme.get("forms") or []
            if "Plur" in str((f.get("features") or {}).get("Number") or "").split(",") and (f.get("features") or {}).get("Gender") != "Fem"]


def _steps(kind, said, text, lexeme, lang, of_sense):
    lemma, pos = lexeme.get("lemma") or "", lexeme.get("pos")
    grammar = lexeme.get("grammar") or {}
    case = NOMINATIVE.get(lang, {})
    plural_cell, FEM, MASC_PLUR, FEM_PLUR = ({**case, **cell} for cell in ({"Number": "Plur"}, FEMININE_CELL, MASCULINE_PLURAL, FEMININE_PLURAL))
    steps = []
    if kind in ("feminine", "feminine+plural"):
        if lang not in FEMININE_IS_A_FORM or pos not in INFLECTS_FOR_GENDER or (pos == "NOUN" and grammar.get("gender") in ("Fem", "Com")):
            return None
        feminine = _named(said["forms"], lemma)
        if not feminine or len(feminine) != 1 or _plain(feminine[0]) == _plain(lemma):
            return None
        # a numeral, a determiner, a pronoun or a noun met in the plural only: the clause names no number
        whole = pos in ("NOUN", "ADJ") and grammar.get("number") != "Plur"
        steps.append(("form", feminine[0], FEM if whole else {"Gender": "Fem"}))
    if kind == "gendered plurals":
        if pos not in ("NOUN", "ADJ"):
            return None
        masculine, feminine = _named(said["masculine"], lemma), _named(said["feminine"], lemma)
        if not masculine or not feminine or len(masculine) != 1 or len(feminine) != 1:
            return None
        return [("form", masculine[0], MASC_PLUR), ("form", feminine[0], FEM_PLUR)]
    if kind in ("plural", "feminine+plural"):
        if pos not in ("NOUN", "ADJ", "PROPN", "DET", "PRON", "NUM"):
            return None
        plurals = _named(said["plurals"], lemma)
        if not plurals:
            return None
        gendered = kind == "feminine+plural" or any(_in_cell(f.get("features"), {"Gender": "Fem"}) for f in lexeme.get("forms") or [])
        one_ending = grammar.get("gender") == "Com" or grammar.get("invariable")
        pair = len(plurals) == 2 and ", " in said["plurals"]
        if pair and gendered:
            cells = [MASC_PLUR if pos != "NOUN" else plural_cell, FEM_PLUR]
        elif pair and pos == "ADJ" and lang in FEMININE_IS_A_FORM and not one_ending:
            cells = [MASC_PLUR, FEM_PLUR]  # "plural larghi, larghe": the two a comma parts are the two genders'
        elif gendered and pos != "NOUN":
            return None  # one plural of a word with a feminine: whose it is the clause does not say
        else:
            cells = [plural_cell] * len(plurals)
            others = [f for f in _plurals(lexeme) if not any(_plain(f["form"]) == _plain(p) for p in plurals)]
            if others and not said.get("also"):
                return None  # the lexeme lists another plural: the note is not told twice, and may be a correction
        steps += [("form", form, cell) for form, cell in zip(plurals, cells)]
    if kind == "same plural":
        if pos not in ("NOUN", "ADJ", "PROPN") or not _examples_are_the_word(said.get("examples"), lexeme):
            return None
        if not grammar.get("invariable"):
            if any(_plain(f["form"]) != _plain(lemma) for f in _plurals(lexeme)):
                return None
            steps.append(("form", lemma, plural_cell))
    if kind == "same singular":
        if of_sense or pos != "ADJ" or not _examples_are_the_word(said.get("examples"), lexeme):
            return None
        if any(_in_cell(f.get("features"), FEM) and _plain(f["form"]) != _plain(lemma) for f in lexeme.get("forms") or []):
            return None
        if not grammar.get("invariable") and grammar.get("gender") != "Com":
            steps.append(("form", lemma, FEM))
    if kind == "same gender":
        if of_sense or pos not in INFLECTS_FOR_GENDER or not _examples_are_the_word(said.get("examples"), lexeme):
            return None
        if any(_in_cell(f.get("features"), FEM) and _plain(f["form"]) != _plain(lemma) for f in lexeme.get("forms") or []):
            return None  # it lists a feminine of its own
        if not grammar.get("invariable") and grammar.get("gender") != "Com":
            if pos != "NOUN" and grammar.get("gender"):
                return None
            steps.append(("grammar", "gender", "Com"))
    if kind == "invariable":
        if of_sense or pos not in INFLECTS_FOR_GENDER or not _examples_are_the_word(said.get("examples"), lexeme):
            return None
        if any(_plain(f["form"]) != _plain(lemma) for f in lexeme.get("forms") or []):
            return None
        if not grammar.get("invariable"):
            steps.append(("grammar", "invariable", True))
    if kind in ("mostly", "rare"):
        if pos not in ("NOUN", "PROPN"):
            return None
        number = said["number"].lower()
        if kind == "rare":
            number = "singular" if number == "plural" else "plural"
        if said.get("forms"):
            named = _named(said["forms"], lemma)
            if not named or len(named) != 1 or said["number"].lower() != "plural":
                return None
            steps.append(("form", named[0], plural_cell))
        if said.get("examples"):
            shown = _named(said["examples"].strip(" ."), lemma)
            if not shown or len(shown) != 1 or number != "plural":
                return None
            steps.append(("form", shown[0], plural_cell))
        steps.append(("mainly", "Plur" if number == "plural" else "Sing"))
    return steps


def read(clause, lexeme, lang, of_sense=False):
    """What a clause says, as the steps that would put it in fields: ("form", spelling, features), ("grammar", key,
    value) or ("mainly", number). None when the clause is not one of the shapes, names a word that is not the
    lexeme's own, or says what the fields contradict. An empty list is a clause the fields already say."""
    text = re.sub(r"\s+", " ", clause.strip().rstrip(".").replace("“", "").replace("”", "").replace('"', ""))
    for kind, pattern in SHAPES:
        found = pattern.match(text)
        if found:
            steps = _steps(kind, found.groupdict(), text, lexeme, lang, of_sense)
            if steps is not None:
                return steps
    return None


def _apply(steps, lexeme, holder, sense):
    """Put the steps in the fields. False, and nothing changed, when a field says otherwise."""
    grammar = dict(holder.get("grammar") or {})
    forms = [dict(f) for f in lexeme.get("forms") or []]
    for step in steps:
        if step[0] == "form":
            _, form, cell = step
            if any(_plain(f.get("form") or "") == _plain(form) and _in_cell(f.get("features"), cell) for f in forms):
                continue
            new = {"form": form, "features": dict(cell)}
            if sense is not None and len(lexeme.get("senses") or []) > 1 and sense.get("id"):
                new["sense_ids"] = [sense["id"]]
            forms.append(new)
        elif step[0] == "grammar":
            _, key, value = step
            own = dict(lexeme.get("grammar") or {})
            own[key] = value
            lexeme["grammar"] = own
            if holder is lexeme:
                grammar[key] = value
        else:
            value = step[1]
            if grammar.get("number") not in (None, value):
                return False
            grammar["number"] = value
            grammar["mainly"] = sorted(set(grammar.get("mainly") or []) | {"number"})
    if forms:
        lexeme["forms"] = forms
    holder["grammar"] = grammar
    return True


def _settle(holder, lexeme, lang, sense=None):
    note = (holder.get("grammar") or {}).get("note")
    if not note:
        return 0
    clauses = [c for c in re.split(r"\s*;\s*", note) if c.strip()]
    kept = []
    for clause in clauses:
        steps = read(clause, lexeme, lang, of_sense=sense is not None)
        if steps is None or not _apply(steps, lexeme, holder, sense):
            kept.append(clause)
    if len(kept) == len(clauses):
        return 0
    grammar = holder["grammar"]
    if kept:
        grammar["note"] = "; ".join(kept)
    else:
        del grammar["note"]
        if not grammar:
            del holder["grammar"]
    return len(clauses) - len(kept)


def settle(lang, lexeme):
    """Read into fields each clause of the lexeme's grammar note, and its senses', that names a form or says what
    the forms are. Returns how many clauses went."""
    if not lexeme.get("lemma"):
        return 0
    return _settle(lexeme, lexeme, lang) + sum(_settle(sense, lexeme, lang, sense) for sense in lexeme.get("senses") or [])
