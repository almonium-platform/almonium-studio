"""The forms whose sound the headword does not give, listed in the entry with their sound. Rules only, no model call.

A regular verb lists no forms: a reader's "abitano" reaches "abitare" through the index of spellings, and the entry
shows the infinitive, /a.bi.ˈta.re/. That is not how the form is said. Italian stresses the present on the stem, and
where on the stem is a fact about each verb: àbito, àbitano (not abìto, abitàno), telèfono, but invìto and lavóro.
French writes some verb forms like another word that is said differently: ils couvent /ˈkuv/ and le couvent
/ku.ˈvɑ̃/, nous portions /pɔʁ.ˈtjɔ̃/ and les portions /pɔʁ.ˈsjɔ̃/. Until 23 December 2026 the dictionary held
neither: the Italian forms were nowhere, and "couvent" opened the convent alone, because an entry answered for the
spelling and the verb was never asked.

A form the entry lists is a place for its sound (the schema's "reading" and "ipa" of a form) and a second door to the
lexeme: a spelling leads to every lexeme that lists it. So the entry lists them (prompt v4.15): an Italian verb its
first person singular of the present with the stress marked ("àbito"), a French verb each form written like another
word with its transcription. Of an Italian verb's forms the writer gives only that one; settle() builds from it,
with italian_present(), the others that are stressed on the stem: the present indicative 2sg, 3sg and 3pl and the
present subjunctive singular and 3pl (àbiti, àbita, àbitano, àbiti, àbitino), each with its reading. A form the
lexeme already lists in the same cell is left as it is, and given the sound only where it had none.

Nothing here names a word. Until 23 December 2026 two files held what the entries written before v4.15 lacked:
present.it.tsv, the stressed first person of 3,390 regular Italian verbs, and form_sounds.fr.tsv, 68 French forms
with their transcriptions. Each was written into its entry's own forms that day (a verb that has only the third
person, piòve, was given all four of its forms) and the files were deleted. How the rows were arrived at is in
docs/LEXICON.md.
"""
STRESSED = "àèéìòóù"
PLAIN = str.maketrans(STRESSED, "aeeioou")

FIN = {"VerbForm": "Fin"}
IND = {"Mood": "Ind", "Tense": "Pres", **FIN}
SUB = {"Mood": "Sub", "Tense": "Pres", **FIN}
FIRST = {**IND, "Person": "1", "Number": "Sing"}
SECOND = {**IND, "Person": "2", "Number": "Sing"}
THIRD = {**IND, "Person": "3", "Number": "Sing"}
THEY = {**IND, "Person": "3", "Number": "Plur"}
SUB_SING = {**SUB, "Person": "1,2,3", "Number": "Sing"}
SUB_THEY = {**SUB, "Person": "3", "Number": "Plur"}


def plain(reading):
    """A stress-marked spelling as it is written."""
    return reading.translate(PLAIN)


def italian_present(lemma, first):
    """The forms of a regular Italian verb that are stressed on the stem, from its stressed first person singular
    of the present ("àbito"): [(form, features, reading)]. Empty when the verb is not one in -are, -ere or -ire or
    the form is not one such a verb has."""
    ending = lemma[-3:]
    if ending not in ("are", "ere", "ire") or sum(c in STRESSED for c in first) != 1 or first[-1] != "o":
        return []
    stem = first[:-1]
    if not stem:
        return []
    soft = stem[-1] == "i"  # stùdi-o, màngi-o, cùci-o: the i is spelling or a glide, and is not written twice
    if ending == "are":
        you = stem + "hi" if stem[-1] in "cg" else stem if soft else stem + "i"
        rows = [(stem + "o", FIRST), (you, SECOND), (stem + "a", THIRD), (stem + "ano", THEY),
                (you, SUB_SING), (you + "no", SUB_THEY)]
    else:
        rows = [(stem + "o", FIRST), (stem if soft else stem + "i", SECOND), ((stem[:-1] if soft else stem) + "e", THIRD),
                (stem + "ono", THEY), (stem + "a", SUB_SING), (stem + "ano", SUB_THEY)]
    return [(plain(reading), dict(features), reading) for reading, features in rows]


def _same_cell(a, b):
    return {k: str(v) for k, v in a.items()} == {k: str(v) for k, v in b.items()}


def _list(lexeme, form, features, reading=None):
    """Give the lexeme the form with its sound, or the sound to the form it has in that cell. 1 when it changed."""
    forms = lexeme.setdefault("forms", [])
    held = next((f for f in forms if f.get("form", "").lower() == form.lower() and _same_cell(f.get("features") or {}, features)),
                None)
    if held is None:
        held = {"form": form, "features": dict(features)}
        forms.append(held)
        changed = 1
    else:
        changed = 0
    if reading and not held.get("reading"):
        held["reading"] = reading
        changed = 1
    return changed


def _own_first(lexeme):
    """The first person of the present as the entry lists it with its stress."""
    own = [f for f in lexeme.get("forms") or [] if _same_cell(f.get("features") or {}, FIRST) and f.get("reading")]
    return own[0]["reading"] if own else None


def settle(lang, lexeme):
    """List on a regular Italian verb the forms built from the first person it lists itself. Returns how many forms
    were added or given their sound."""
    if lang != "it" or lexeme.get("kind", "word") != "word" or lexeme.get("pos") != "VERB" or (lexeme.get("grammar") or {}).get("irregular"):
        return 0
    first = _own_first(lexeme)
    return sum(_list(lexeme, form, features, reading=reading)
               for form, features, reading in (italian_present(lexeme.get("lemma"), first) if first else []))


VOWELS = set("aeiouyàèéìòóùаеёиоуыэюяєії")


def unneeded(lexeme):
    """Take the transcription off the forms of a language led by its stressed spelling (prompting.PRONUNCIATION_GUIDE:
    Ukrainian, Russian, Italian): a form that carries its reading, or has one syllable and so no stress to mark,
    carries no ipa (prompt v4.34). A form of more syllables with a transcription and no reading keeps it, since
    nothing else says its stress. The headword's own transcription is not touched. Returns how many it took off."""
    taken = 0
    for form in lexeme.get("forms") or []:
        if not isinstance(form, dict) or not form.get("ipa"):
            continue
        if form.get("reading") or sum(letter in VOWELS for letter in str(form.get("form") or "").lower()) <= 1:
            del form["ipa"]
            taken += 1
    return taken
