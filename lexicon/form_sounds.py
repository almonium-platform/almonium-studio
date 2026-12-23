"""The forms whose sound the headword does not give, listed in the entry with their sound. Rules only, no model call.

A regular verb lists no forms: a reader's "abitano" reaches "abitare" through the index of spellings, and the entry
shows the infinitive, /a.bi.ˈta.re/. That is not how the form is said. Italian stresses the present on the stem, and
where on the stem is a fact about each verb: àbito, àbitano (not abìto, abitàno), telèfono, but invìto and lavóro.
French writes some verb forms like another word that is said differently: ils couvent /ˈkuv/ and le couvent
/ku.ˈvɑ̃/, nous portions /pɔʁ.ˈtjɔ̃/ and les portions /pɔʁ.ˈsjɔ̃/. Until 23 December 2026 the dictionary held
neither: the Italian forms were nowhere, and "couvent" opened the convent alone, because an entry answered for the
spelling and the verb was never asked.

A form the entry lists is a place for its sound (the schema's "reading" and "ipa" of a form) and a second door to the
lexeme: a spelling leads to every lexeme that lists it. So the forms are listed, by settle(), from two files:

  present.it.tsv        a regular Italian verb's first person singular of the present with its stress marked: lemma,
                        homograph number (empty where the lemma has one verb), the form, what the row rests on. A
                        verb with no first person has its third, "3:piòve". italian_present() builds from it the forms
                        that are stressed on the stem: the present indicative 1sg, 2sg, 3sg and 3pl and the present
                        subjunctive singular and 3pl (àbito, àbiti, àbita, àbitano, àbiti, àbitino), each with its
                        reading. One model wrote each row (Claude Fable 5.2) and Wiktionary's headword line was held
                        against it: "agreed" is a row both give (3,368 of 3,390), "second model" one where they
                        differed or Wiktionary had nothing and a second model, asked blind (GPT-6.3 Astra), gave the
                        row's value (18), "one model" a third person Wiktionary gives no form for (4). Three verbs
                        are left out: the sources did not agree on one (coadiuvare) and two have no such form
                        (googlare, malfare)
  form_sounds.<lang>.tsv  single forms: lemma, part of speech, homograph number, form, features (Mood=Ind|Tense=Pres),
                        variety, transcription, reading, what the row rests on. French: the third person plural in
                        -ent and the first person plural in -tions of a regular verb, where the spelling is also a
                        noun, an adjective or a noun's plural said differently (68 forms). Each transcription is
                        built from the verb's own: "agreed" where a second model, asked blind for the form, gave
                        the same sounds (66), "entry" where it gave the verb itself another sound and the form
                        follows the entry (exécutions, exemptions)

A form the lexeme already lists in the same cell is left as it is, and given the sound only where it had none. A verb
written from prompt v4.15 on lists its own first person, and italian_present() builds the others from that.

The files are not added to: a word written from v4.15 on lists such forms itself.
"""
from pathlib import Path

HERE = Path(__file__).resolve().parent
PRESENT_FILES = {"it": HERE / "present.it.tsv"}
FORM_FILES = {lang: HERE / f"form_sounds.{lang}.tsv" for lang in ("fr",)}
LISTED_FILES = {**{f"present.{lang}": path for lang, path in PRESENT_FILES.items()},
                **{f"forms.{lang}": path for lang, path in FORM_FILES.items()}}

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
    of the present ("àbito"; "3:piòve" for a verb that has only the third): [(form, features, reading)]. Empty when
    the verb is not one in -are, -ere or -ire or the form is not one such a verb has."""
    third_only = first.startswith("3:")
    given = first[2:] if third_only else first
    ending = lemma[-3:]
    if ending not in ("are", "ere", "ire") or sum(c in STRESSED for c in given) != 1:
        return []
    if given[-1] != (("a" if ending == "are" else "e") if third_only else "o"):
        return []
    stem = given[:-1]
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
    if third_only:
        rows = [row for row in rows if row[1] not in (FIRST, SECOND)]
    return [(plain(reading), dict(features), reading) for reading, features in rows]


def _lines(path):
    return [line.split("\t") for line in path.read_text(encoding="utf-8").splitlines() if line]


def _present(path):
    return {(lemma, int(homograph) if homograph else None): first for lemma, homograph, first, _ in _lines(path)}


def _features(text):
    return dict(pair.split("=", 1) for pair in text.split("|"))


def _forms(path):
    listed = {}
    for lemma, pos, homograph, form, features, variety, ipa, reading, _ in _lines(path):
        listed.setdefault((lemma, pos), []).append(
            {"homograph": int(homograph) if homograph else None, "form": form, "features": _features(features),
             "variety": variety or None, "ipa": ipa or None, "reading": reading or None})
    return listed


PRESENT = {lang: _present(path) for lang, path in PRESENT_FILES.items()}
FORMS = {lang: _forms(path) for lang, path in FORM_FILES.items()}


def _same_cell(a, b):
    return {k: str(v) for k, v in a.items()} == {k: str(v) for k, v in b.items()}


def _list(lexeme, form, features, reading=None, variety=None, ipa=None):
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
    if ipa and variety and variety not in (held.get("ipa") or {}):
        held.setdefault("ipa", {})[variety] = ipa
        changed = 1
    return changed


def _own_first(lexeme):
    """The first person of the present as the entry itself lists it with its stress: what a verb of v4.15 or later does."""
    own = [f for f in lexeme.get("forms") or [] if _same_cell(f.get("features") or {}, FIRST) and f.get("reading")]
    return own[0]["reading"] if own else None


def _filed_first(lang, lemma, homograph):
    """The first person the file holds for a verb written before the prompt asked for it."""
    table = PRESENT.get(lang, {})
    return table.get((lemma, homograph), table.get((lemma, None)))


def overtaken(lang, lexeme, homograph=None):
    """True when the entry states a first person and the file holds another for the verb. The entry is the one used:
    the file only fills what an older entry lacks, so a row an entry disagrees with is a row to look at and take out."""
    if lang != "it" or lexeme.get("pos") != "VERB" or lexeme.get("kind", "word") != "word" or (lexeme.get("grammar") or {}).get("irregular"):
        return False
    own, filed = _own_first(lexeme), _filed_first(lang, lexeme.get("lemma"), homograph)
    return bool(own and filed and own != filed)


def settle(lang, lexeme, homograph=None):
    """List on the lexeme the forms the files hold for it and the ones built from a first person it lists itself.
    Returns how many forms were added or given their sound."""
    if lexeme.get("kind", "word") != "word":
        return 0
    lemma, pos = lexeme.get("lemma"), lexeme.get("pos")
    changed = 0
    if lang == "it" and pos == "VERB" and not (lexeme.get("grammar") or {}).get("irregular"):
        first = _own_first(lexeme) or _filed_first(lang, lemma, homograph)
        for form, features, reading in italian_present(lemma, first) if first else []:
            changed += _list(lexeme, form, features, reading=reading)
    varieties = {said.get("variety") for said in lexeme.get("pronunciations") or []}
    for row in FORMS.get(lang, {}).get((lemma, pos), []):
        if row["homograph"] not in (None, homograph) or (row["variety"] and row["variety"] not in varieties):
            continue
        changed += _list(lexeme, row["form"], row["features"], row["reading"], row["variety"], row["ipa"])
    return changed
