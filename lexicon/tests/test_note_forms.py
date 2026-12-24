"""A clause of a grammar note that names a form, or says what the forms are, read into the field that says it
(note_forms.py)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from as_ingested import published, ruled  # noqa: E402
import note_forms  # noqa: E402

META = {"writer": "cc-claude-opus-5-5-v4", "model": "claude-opus-5-5", "effort": "high", "prompt_version": "v4.11"}
FEM = {"Gender": "Fem", "Number": "Sing"}
PLUR = {"Number": "Plur"}


def word(lemma, pos, note, forms=(), senses=None, **grammar):
    return {"lemma": lemma, "pos": pos, "kind": "word", "grammar": {**grammar, "note": note}, "forms": [dict(f) for f in forms],
            "senses": senses or [{"definition": "a thing of some kind that people use", "example": "People use it every day.", "cefr": "A1"}]}


def read(lang, lexeme):
    """How many clauses went, the note that is left, the forms as (spelling, features) and the grammar without the note."""
    gone = note_forms.settle(lang, lexeme)
    grammar = dict(lexeme.get("grammar") or {})
    return gone, grammar.pop("note", None), [(f["form"], f["features"]) for f in lexeme.get("forms") or []], grammar


def test_a_feminine_the_note_names_is_a_form():
    assert read("es", word("perjuro", "NOUN", "feminine perjura for a woman", gender="Masc")) == (1, None, [("perjura", FEM)], {"gender": "Masc"})
    for note in ("the feminine is perjura", "feminine form: perjura", "femenino: perjura", "a woman is called una perjura",
                 "the feminine, for a woman, is perjura", "feminine perjura when referring to a woman"):
        assert read("es", word("perjuro", "NOUN", note))[2] == [("perjura", FEM)], note
    # the words of the lemma, each in its own form
    assert read("fr", word("élu local", "NOUN", "feminine élue locale for a woman"))[2] == [("élue locale", FEM)]
    # a numeral, a determiner or a noun met in the plural only: the clause names no number
    assert read("es", word("ambos", "DET", "always plural; feminine ambas"))[1:3] == ("always plural", [("ambas", {"Gender": "Fem"})])
    assert read("es", word("gemelos", "NOUN", "feminine gemelas", number="Plur"))[2] == [("gemelas", {"Gender": "Fem"})]


def test_a_clause_that_says_more_or_names_another_word_stays_whole():
    for lang, lexeme in [("fr", word("moustachu", "NOUN", "feminine moustachue is rare")),
                         ("es", word("hombre", "NOUN", "the feminine is mujer")),  # another word, not a form
                         ("es", word("enfermera", "NOUN", "feminine enfermera", gender="Fem")),
                         ("it", word("underdog", "NOUN", "plural irregular")),  # a word of the clause, not a form
                         ("es", word("tóner", "NOUN", "plural usually tóneres")),
                         ("es", word("brío", "NOUN", "often used in the plural (bríos) with the same meaning")),
                         ("en", word("reserve", "NOUN", "often plural")),  # often is not mainly
                         # German makes the feminine of a noun as a word of its own, with a feminine_of relation
                         ("de", word("Franzose", "NOUN", "a woman is a Französin"))]:
        note = lexeme["grammar"]["note"]
        assert read(lang, lexeme)[:2] == (0, note), note


def test_a_plural_the_note_names_is_a_form():
    assert read("es", word("régimen", "NOUN", "plural regímenes")) == (1, None, [("regímenes", PLUR)], {})
    assert read("es", word("campo de visión", "NOUN", "plural campos de visión"))[2] == [("campos de visión", PLUR)]
    assert read("es", word("revisión", "NOUN", "plural revisiones, without the written accent"))[2] == [("revisiones", PLUR)]
    assert read("en", word("Nzema", "NOUN", "plural Nzema or Nzemas"))[2] == [("Nzema", PLUR), ("Nzemas", PLUR)]
    # German lists its nouns by case
    assert read("de", word("Spill", "NOUN", "plural also Spills", [{"form": "Spille", "features": {"Case": "Nom", "Number": "Plur"}}]))[2][1] == \
        ("Spills", {"Case": "Nom", "Number": "Plur"})
    # beside a feminine, two plurals a comma parts are the masculine's and the feminine's
    assert read("es", word("mexicano", "ADJ", "feminine mexicana; plural mexicanos, mexicanas")) == (
        2, None, [("mexicana", FEM), ("mexicanos", {"Gender": "Masc", "Number": "Plur"}), ("mexicanas", {"Gender": "Fem", "Number": "Plur"})], {})
    assert read("it", word("largo", "ADJ", "plural larghi, larghe"))[2] == [("larghi", {"Gender": "Masc", "Number": "Plur"}),
                                                                             ("larghe", {"Gender": "Fem", "Number": "Plur"})]
    assert read("it", word("economista", "NOUN", "plural economisti (m), economiste (f)", gender="Com"))[2] == [
        ("economisti", {"Gender": "Masc", "Number": "Plur"}), ("economiste", {"Gender": "Fem", "Number": "Plur"})]
    # two an "or" parts are two ways of making one plural
    assert read("es", word("café", "ADJ", "plural café or cafés"))[2] == [("café", PLUR), ("cafés", PLUR)]
    # a lexeme that lists another plural keeps the clause: it is not told twice, and may be a correction
    listed = word("isthmus", "NOUN", "plural isthmuses", [{"form": "isthmi", "features": PLUR}])
    assert read("en", listed)[:2] == (0, "plural isthmuses")


def test_a_form_the_lexeme_lists_is_not_listed_again_and_the_clause_goes():
    listed = word("antropófago", "NOUN", "feminine antropófaga for a woman", [{"form": "antropófaga", "features": FEM}])
    assert read("es", listed) == (1, None, [("antropófaga", FEM)], {})
    # the same spelling in another cell is another form
    weak = word("abogado", "NOUN", "feminine abogada", [{"form": "abogada", "features": {"Number": "Plur"}}])
    assert read("es", weak)[2] == [("abogada", {"Number": "Plur"}), ("abogada", FEM)]


def test_the_same_form_is_said_in_a_field():
    # in the plural: the lemma is its own plural, and nothing where "invariable" already says it
    assert read("es", word("cuádriceps", "NOUN", "same form in the plural: el cuádriceps, los cuádriceps"))[1:3] == (None, [("cuádriceps", PLUR)])
    assert read("fr", word("palmarès", "NOUN", "plural unchanged: les palmarès"))[2] == [("palmarès", PLUR)]
    assert read("it", word("rating", "NOUN", "English loanword; plural unchanged (i rating)", invariable=True)) == (
        1, "English loanword", [], {"invariable": True})
    assert read("it", word("underdog", "NOUN", "plural unchanged"))[2] == [("underdog", PLUR)]  # not a form called "unchanged"
    # for both genders: gender Com, as on a noun
    assert read("es", word("puntual", "ADJ", "same form for masculine and feminine; plural puntuales")) == (
        2, None, [("puntuales", PLUR)], {"gender": "Com"})
    for note in ("same form for both genders", "one form for masculine and feminine", "same form in the masculine and the feminine",
                 "same form in the feminine", "même forme aux deux genres: un Russe, une Russe"):
        assert read("fr", word("Russe", "NOUN", note, gender="Masc"))[3] == {"gender": "Com"}, note
    assert read("es", word("genial", "ADJ", "same form for masculine and feminine", gender="Com")) == (1, None, [], {"gender": "Com"})
    # in the singular only: the feminine is the lemma, and the plurals are the lexeme's own
    assert read("it", word("ipocrita", "ADJ", "same form for masculine and feminine in the singular"))[2] == [("ipocrita", FEM)]
    # for genders and numbers alike
    assert read("es", word("de lujo", "ADJ", "same form for every gender and number"))[3] == {"invariable": True}
    # a lexeme that lists a feminine of its own, an example that shows another word, a hedge: the note stays
    for lexeme in (word("macho", "ADJ", "same form for masculine and feminine", [{"form": "macha", "features": FEM}]),
                   word("macho", "ADJ", "same form for masculine and feminine (una ballena macho)"),
                   word("bimotor", "ADJ", "usually the same form for masculine and feminine")):
        assert read("es", lexeme)[0] == 0


def test_mostly_one_number_is_number_with_mainly():
    assert read("en", word("furor", "NOUN", "usually singular", countability="Count")) == (
        1, None, [], {"countability": "Count", "number": "Sing", "mainly": ["number"]})
    for note, number in (("mostly used in the plural", "Plur"), ("usually in the plural", "Plur"), ("plural rare", "Sing"),
                         ("the plural is rare", "Sing"), ("Plural selten", "Sing"), ("plural rarely used", "Sing")):
        assert read("de", word("Daune", "NOUN", note))[3] == {"number": number, "mainly": ["number"]}, note
    # a plural the clause shows is listed
    rare = read("de", word("Zuspruch", "NOUN", "plural Zusprüche is rare"))
    assert rare[2:] == ([("Zusprüche", {"Case": "Nom", "Number": "Plur"})], {"number": "Sing", "mainly": ["number"]})
    assert read("es", word("queta", "NOUN", "usually in the plural: las quetas"))[2] == [("quetas", PLUR)]
    # a number the lexeme states is qualified by the note, and one it states otherwise keeps the note
    assert read("de", word("Benommenheit", "NOUN", "plural rare", number="Sing"))[3] == {"number": "Sing", "mainly": ["number"]}
    assert read("en", word("scissors", "NOUN", "usually singular", number="Plur"))[:2] == (0, "usually singular")
    # a sense's note is read into the sense's own grammar
    senses = [{"definition": "one of two things", "grammar": {"note": "usually plural"}}, {"definition": "another thing altogether"}]
    lexeme = word("explosive", "NOUN", "used before a noun", senses=senses)
    assert note_forms.settle("en", lexeme) == 1
    assert lexeme["senses"][0]["grammar"] == {"number": "Plur", "mainly": ["number"]} and lexeme["grammar"] == {"note": "used before a noun"}


def test_ingest_reads_the_note_and_the_dictionary_takes_the_entry():
    import repair_v4

    raw = {"language": "es", "headword": "puntual", "lexemes": [{
        **word("puntual", "ADJ", "same form for masculine and feminine; plural puntuales"),
        "pronunciations": [{"variety": "es-ES", "ipa": "/pun.ˈtwal/"}, {"variety": "es-MX", "ipa": "/pun.ˈtwal/"}],
        "senses": [{"definition": "que llega o hace algo a la hora debida", "example": "Es muy puntual.", "cefr": "B1"}]}]}
    clean = published("es", raw, META)
    lexeme = clean["lexemes"][0]
    assert ruled("es", raw)["note_clauses_read_into_fields"] == 2 and lexeme["grammar"] == {"gender": "Com"}
    assert [(f["form"], f["features"]) for f in lexeme["forms"]] == [("puntuales", PLUR)]
    assert repair_v4.clean_faults("es", clean) == []
