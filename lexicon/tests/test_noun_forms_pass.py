"""The pass that gives the Polish nouns written without them their genitive singular and their plurals, from Wiktionary
where a second reader gives the same form."""
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import check_v4  # noqa: E402
import in_place  # noqa: E402
import ingest_v4  # noqa: E402
import noun_forms_pass  # noqa: E402


def noun(lemma, gender="Masc", animacy="Inan", countability="Count", forms=None, **grammar):
    stated = {"gender": gender, "animacy": animacy, "countability": countability, **grammar}
    lexeme = {"lemma": lemma, "pos": "NOUN", "kind": "word", "grammar": {key: value for key, value in stated.items() if value},
              "pronunciations": [{"variety": "pl-PL", "ipa": "/ˈrɔzʐut/"}]}
    if forms is not None:
        lexeme["forms"] = [{"form": form, "features": {"Case": case, "Number": number}} for form, case, number in forms]
    return {**lexeme, "senses": [{"definition": "stopień, w jakim różnią się od siebie wyniki", "example": "Rozrzut wyników był duży.", "cefr": "C1"}]}


def entry(*lexemes):
    return {"language": "pl", "headword": lexemes[0]["lemma"], "lexemes": list(lexemes)}


def rows(*lines):
    """The table as the pass reads it, from lines as build writes them: (spelling, gender, genitive singular,
    nominative plural, genitive plural), each form with the cases written the same."""
    table = {}
    for word, gender, *cells in lines:
        places = {}
        for (place, _), cell in zip(noun_forms_pass.PLACES, cells):
            places[place] = [(form, cases.split("+")) for form, _, cases in (one.partition(":") for one in filter(None, cell.split(",")))]
        table.setdefault(word, []).append((gender, places))
    return table


def record(word, *tables, head=None, tags=(), **sense):
    forms = []
    for template, cells in tables:
        forms += [{"form": "", "source": "declension", "tags": ["table-tags"]}, {"form": template, "source": "declension", "tags": ["inflection-template"]}]
        forms += [{"form": form, "source": "declension", "tags": list(marks)} for form, marks in cells]
    found = {"word": word, "pos": "noun", "senses": [{"tags": list(tags), "glosses": ["a thing"], **sense}], "forms": forms}
    return {**found, "head_templates": [{"name": "pl-noun", "args": {"1": head}}]} if head else found


ROZRZUT = ("rozrzut", "m-in", "rozrzutu:Gen", "rozrzuty:Nom+Acc+Voc", "rozrzutów:Gen")
STUDENT = ("student", "m-pr", "studenta:Gen+Acc", "studenci:Nom+Voc", "studentów:Gen+Acc")
KOŚĆ = ("kość", "f", "kości:Gen+Dat+Loc+Voc", "kości:Nom+Gen+Acc+Voc", "kości:Nom+Gen+Acc+Voc")


def test_the_table_keeps_the_three_places_of_every_declension_with_the_cases_written_the_same():
    student = record("student", ("pl-decl-noun-m-pr", [
        ("student", ["nominative", "singular"]), ("studenta", ["genitive", "singular"]), ("studenta", ["accusative", "singular"]),
        ("studenci", ["nominative", "plural"]), ("studenci", ["plural", "vocative"]),
        # the depreciative plural and an old form are marked, and are not a learner's
        ("studenty", ["derogatory", "nominative", "plural"]), ("studentowie", ["archaic", "nominative", "plural"]),
        ("studentów", ["genitive", "plural"]), ("studentów", ["accusative", "plural"])]))
    assert noun_forms_pass.rows_of(student) == [STUDENT]
    # two forms of a place, each with its own cases; a table that names no gender takes the headword line's
    małż = record("małż", ("pl-decl-noun", [
        ("małża", ["genitive", "singular"]), ("małża", ["accusative", "singular"]), ("małże", ["nominative", "plural"]),
        ("małże", ["accusative", "plural"]), ("małże", ["plural", "vocative"]), ("małży", ["genitive", "plural"]), ("małżów", ["genitive", "plural"])]), head="m-anml")
    assert noun_forms_pass.rows_of(małż) == [("małż", "m-anml", "małża:Gen+Acc", "małże:Nom+Acc+Voc", "małży:Gen,małżów:Gen")]
    # a noun without a singular: no genitive singular, whatever the headword line calls it
    drzwi = record("drzwi", ("pl-decl-noun-pl", [("drzwi", ["nominative", "plural"]), ("drzwi", ["genitive", "plural"]), ("drzwi", ["accusative", "plural"])]), head="nv-p")
    assert noun_forms_pass.rows_of(drzwi) == [("drzwi", "plural", "", "drzwi:Nom+Gen+Acc", "drzwi:Nom+Gen+Acc")]
    # a table whose gender nothing tells, a spelling that is only a form of a noun, a phrase and a verb have no line
    assert noun_forms_pass.rows_of(record("rzecz", ("pl-decl-noun", [("rzeczy", ["genitive", "singular"])]))) == []
    assert noun_forms_pass.rows_of(record("rzecz", ("pl-decl-noun", [("rzeczy", ["genitive", "singular"])]), head="m-in,f")) == []
    assert noun_forms_pass.rows_of(record("studenta", tags=["form-of", "genitive"], form_of=[{"word": "student"}])) == []
    assert noun_forms_pass.rows_of({**student, "word": "student prawa"}) == [] and noun_forms_pass.rows_of({**student, "pos": "verb"}) == []
    assert [row[0] for row in noun_forms_pass.collect([json.dumps(student), "not json", json.dumps(małż)])] == ["student", "małż"]


def test_the_table_is_read_back_as_it_was_built(tmp_path, monkeypatch):
    monkeypatch.setattr(noun_forms_pass.lemma_index, "INDEX", tmp_path / "wiktionary")
    (tmp_path / "Polish.jsonl").write_text(json.dumps(record("rozrzut", ("pl-decl-noun-m-in", [
        ("rozrzutu", ["genitive", "singular"]), ("rozrzuty", ["nominative", "plural"]), ("rozrzuty", ["accusative", "plural"]),
        ("rozrzuty", ["plural", "vocative"]), ("rozrzutów", ["genitive", "plural"])]))) + "\n", encoding="utf-8")
    out, declensions, nouns = noun_forms_pass.build(tmp_path)
    assert (out, declensions, nouns) == (tmp_path / "wiktionary" / "pl.nouns.tsv", 1, 1)
    assert noun_forms_pass.table() == rows(ROZRZUT)


def test_a_noun_gets_the_forms_it_lacks_where_a_writer_puts_them_and_a_second_run_changes_nothing():
    table = rows(ROZRZUT, STUDENT, KOŚĆ)
    told = Counter()
    listed = [("rozrzutu", "Gen", "Sing"), ("rozrzutowi", "Dat", "Sing"), ("rozrzuty", "Nom,Acc,Voc", "Plur")]
    new = noun_forms_pass.with_forms(entry(noun("rozrzut", forms=listed)), table, told)
    assert [form["form"] for form in new["lexemes"][0]["forms"]] == ["rozrzutu", "rozrzutowi", "rozrzuty", "rozrzutów"]
    assert new["lexemes"][0]["forms"][-1] == {"form": "rozrzutów", "features": {"Case": "Gen", "Number": "Plur"}}
    assert told == {"written": 1, "form: plurals": 1}
    assert noun_forms_pass.with_forms(new, table) is None
    # a noun without forms gets the three, before its senses; the cases written the same are one form
    bare = noun_forms_pass.with_forms(entry(noun("student", animacy="Hum")), table)["lexemes"][0]
    assert list(bare) == ["lemma", "pos", "kind", "grammar", "pronunciations", "forms", "senses"]
    assert [(form["form"], form["features"]["Case"], form["features"]["Number"]) for form in bare["forms"]] == [
        ("studenta", "Gen,Acc", "Sing"), ("studenci", "Nom,Voc", "Plur"), ("studentów", "Gen,Acc", "Plur")]
    # kości is the nominative and the genitive plural: one form; and the genitive singular is its own
    kość = noun_forms_pass.with_forms(entry(noun("kość", gender="Fem", animacy=None)), table)["lexemes"][0]["forms"]
    assert [(form["form"], form["features"]["Case"], form["features"]["Number"]) for form in kość] == [
        ("kości", "Gen,Dat,Loc,Voc", "Sing"), ("kości", "Nom,Gen,Acc,Voc", "Plur")]
    # the nominative plural goes before a plural the entry lists, the genitive singular first
    some = noun_forms_pass.with_forms(entry(noun("rozrzut", forms=[("rozrzutowi", "Dat", "Sing"), ("rozrzutów", "Gen", "Plur")])), table)
    assert [form["form"] for form in some["lexemes"][0]["forms"]] == ["rozrzutu", "rozrzutowi", "rozrzuty", "rozrzutów"]
    # the entry given is not touched, the new one is one the schema takes, and the rules have nothing to add to it
    whole = entry(noun("rozrzut"))
    new = noun_forms_pass.with_forms(whole, table)
    assert "forms" not in whole["lexemes"][0] and not list(check_v4.VALID.iter_errors(new))
    assert in_place.shaped("pl", new)[0] == new


def test_a_noun_that_has_no_plural_gets_the_genitive_only_and_one_without_a_singular_the_genitive_plural():
    table = rows(ROZRZUT, ("drzwi", "f", "", "drzwi:Nom+Gen+Acc+Voc", "drzwi:Nom+Gen+Acc+Voc"), ("sanie", "plural", "", "sanie:Nom+Acc+Voc", "sań:Gen,sani:Gen"))
    for mass in (noun("rozrzut", countability="Mass"), noun("rozrzut", countability="Mass", mainly=["countability"]), noun("rozrzut", countability=None, number="Sing")):
        assert [form["form"] for form in noun_forms_pass.with_forms(entry(mass), table)["lexemes"][0]["forms"]] == ["rozrzutu"]
    # Mass on every sense that states it is Mass on the word; one sense that counts is a plural to list
    senses = noun("rozrzut", countability=None)
    senses["senses"] = [{**senses["senses"][0], "grammar": {"countability": "Mass"}}, dict(senses["senses"][0])]
    assert noun_forms_pass.wanted(senses) == ["genitive"]
    senses["senses"][1]["grammar"] = {"countability": "Count"}
    assert noun_forms_pass.wanted(senses) == ["genitive", "plural", "plurals"]
    # a noun without a singular states no gender; its table is the one without a genitive singular whose nominative plural it is
    sanie = noun_forms_pass.with_forms(entry(noun("sanie", gender=None, animacy=None, countability=None, number="Plur")), table)["lexemes"][0]["forms"]
    assert [(form["form"], form["features"]) for form in sanie] == [("sań", {"Case": "Gen", "Number": "Plur"}), ("sani", {"Case": "Gen", "Number": "Plur"})]
    # drzwi is its own genitive plural: the headword, and nothing to write but that one form
    drzwi = noun_forms_pass.with_forms(entry(noun("drzwi", gender=None, animacy=None, countability=None, number="Plur")), table)["lexemes"][0]["forms"]
    assert drzwi == [{"form": "drzwi", "features": {"Case": "Nom,Gen,Acc,Voc", "Number": "Plur"}}]


def left(lexeme, table, **more):
    return noun_forms_pass.forms_for(lexeme, entry(lexeme), table, **more)


def test_a_noun_wiktionary_does_not_settle_is_left():
    table = rows(ROZRZUT, STUDENT)
    assert left(noun("rozrzut", forms=[("rozrzutu", "Gen", "Sing"), ("rozrzuty", "Nom,Acc,Voc", "Plur"), ("rozrzutów", "Gen", "Plur")]), table) == (None, "lists the forms already, or is not to list them")
    assert left({**noun("rozrzut wyników"), "kind": "phrase"}, table) == (None, "is a phrase")
    assert left(noun("rozrzut", invariable=True), table) == (None, "does not change, or declines as an adjective")
    assert left(noun("rozrzut", declension="adjectival"), table) == (None, "does not change, or declines as an adjective")
    assert left(noun("rozrzut", gender="Com", animacy=None), table) == (None, "its gender is Com, or it states none")
    assert left(noun("zarzut"), table) == (None, "Wiktionary has no noun of this spelling")
    assert left(noun("rozrzut", gender="Fem", animacy=None), table) == (None, "Wiktionary's gender is not the entry's")
    assert left(noun("rozrzut", animacy="Anim"), table) == (None, "Wiktionary's gender is not the entry's")
    # a sense that is a man where the word is a thing: which table is whose is not the pass's to say
    two = noun("student", animacy="Hum")
    two["senses"].append({**two["senses"][0], "grammar": {"animacy": "Inan"}})
    assert left(two, table) == (None, "a sense states another animacy than the word")
    # a form of the three the entry lists and Wiktionary does not have: another noun, or another reading of this one
    assert left(noun("rozrzut", forms=[("rozrzuta", "Gen", "Sing")]), table) == (None, "a form the entry lists is not Wiktionary's")
    # the entry counts the noun, Wiktionary gives it no plural; and the other way about
    alone = rows(("złom", "m-in", "złomu:Gen", "", ""), ("sanie", "f", "", "sanie:Nom+Acc+Voc", "sań:Gen"))
    assert left(noun("złom"), alone) == (None, "Wiktionary gives the noun no plural")
    assert left(noun("sanie", gender="Fem", animacy=None), alone) == (None, "Wiktionary's noun has another number than the entry's")
    assert left(noun("rozrzut", gender=None, animacy=None, countability=None, number="Plur"), table) == (None, "Wiktionary's noun has another number than the entry's")
    assert left(noun("sań", gender=None, animacy=None, countability=None, number="Plur"), rows(("sań", "plural", "", "sanie:Nom", "sań:Gen"))) == (None, "Wiktionary's noun has another number than the entry's")
    half = rows(("ful", "m-in", "fula:Gen", "fule:Nom+Acc+Voc", ""))
    assert left(noun("ful"), half) == (None, "Wiktionary gives no form for a place")
    # two nouns of the spelling and the gender that decline apart: the entry does not say which it is
    both = rows(("wet", "m-in", "wetu:Gen", "wety:Nom+Acc+Voc", "wetów:Gen"), ("wet", "m-in", "weta:Gen", "wety:Nom+Acc+Voc", "wetów:Gen"))
    assert left(noun("wet"), both) == (None, "Wiktionary's nouns of this spelling differ")
    # ... unless they differ only where the entry has its own form, or the entry's form tells them apart
    assert left(noun("wet", forms=[("wetu", "Gen", "Sing")]), both) == ([("plural", "wety", ["Nom", "Acc", "Voc"]), ("plurals", "wetów", ["Gen"])], None)
    # a masculine noun that states no animacy takes the one table there is, and none when there are two
    unstated = noun("małż", animacy=None)
    assert left(unstated, rows(("małż", "m-anml", "małża:Gen+Acc", "małże:Nom+Acc+Voc", "małży:Gen")))[0]
    assert left(unstated, rows(("małż", "m-anml", "małża:Gen+Acc", "małże:Nom+Acc+Voc", "małży:Gen"), ("małż", "m-pr", "małża:Gen+Acc", "małżowie:Nom+Voc", "małżów:Gen+Acc"))) == (None, "Wiktionary's nouns of this spelling differ")
    # the spelling is in the entry as another form of the number: the entry's reading of it stands
    assert left(noun("rozrzut", forms=[("rozrzutów", "Acc", "Plur")]), table) == (None, "lists the spelling as another form of that number")


def test_a_form_is_written_only_where_the_second_reader_gives_it_too():
    table = rows(("małż", "m-anml", "małża:Gen+Acc", "małże:Nom+Acc+Voc", "małży:Gen,małżów:Gen"))
    małż = noun("małż", animacy="Anim")
    asked = noun_forms_pass.asked_as(małż)
    assert asked == "małż (m-zw): stopień, w jakim różnią się od siebie wyniki"
    told = Counter()
    read = {asked: {"genitive": ["małża"], "plural": ["małże"], "plurals": ["małży"]}}
    new = noun_forms_pass.with_forms(entry(małż), table, told, read)
    assert [form["form"] for form in new["lexemes"][0]["forms"]] == ["małża", "małże", "małży"]
    assert told == {"written": 1, "form: genitive": 1, "form: plural": 1, "form: plurals": 1, "forms left: the second reader gives another form": 1}
    # what is left is left on a second run too: the place has its form now
    assert noun_forms_pass.with_forms(new, table, read=read) is None
    # the reader's second form counts; one it does not give, a noun it was not asked, another meaning: nothing is written
    assert len(left(małż, table, read={asked: {"genitive": ["małża"], "plural": ["małże"], "plurals": ["małżów", "małży"]}})[0]) == 4
    assert left(małż, table, read={asked: {"genitive": ["małżu"], "plural": [], "plurals": ["małżowi"]}}) == (None, "the second reader gives none of the forms")
    assert left(małż, table, read={}) == (None, "the second reader gives none of the forms")
    other = {**małż, "senses": [{**małż["senses"][0], "definition": "mężczyzna, z którym ktoś wziął ślub"}]}
    assert left(other, table, read=read) == (None, "the second reader gives none of the forms")


def test_the_question_names_every_noun_without_wiktionarys_forms_and_the_answer_is_read_by_its_number(tmp_path, monkeypatch):
    folder = tmp_path / "writer-v4" / "pl"
    folder.mkdir(parents=True)
    (folder / "rozrzut.json").write_text(in_place.text_of(entry(noun("rozrzut"))), encoding="utf-8")
    (folder / "student.json").write_text(in_place.text_of(entry(noun("student", animacy="Hum", forms=[("studenta", "Gen,Acc", "Sing"), ("studenci", "Nom,Voc", "Plur"), ("studentów", "Gen,Acc", "Plur")]))), encoding="utf-8")
    monkeypatch.setattr(ingest_v4, "OUT", tmp_path)
    monkeypatch.setattr(noun_forms_pass, "dictionary_folders", lambda lang, out: [folder])
    monkeypatch.setattr(ingest_v4, "load_raw", lambda lang: {})
    monkeypatch.setattr(in_place, "refused", lambda lang, new, meta: False)
    text, asked = noun_forms_pass.question(rows(ROZRZUT, STUDENT))
    assert asked == ["rozrzut (m-rz): stopień, w jakim różnią się od siebie wyniki"]
    assert text.endswith("\n1. rozrzut (m-rz): stopień, w jakim różnią się od siebie wyniki\n")
    assert "rozrzutu" not in text and "rozrzutów" not in text and "student" not in text
    answer = 'Here it is:\n```json\n{"items": [{"n": 1, "gen_sg": ["rozrzutu"], "nom_pl": ["rozrzuty"], "gen_pl": [" rozrzutów", "rozrzut’ów"]}, {"n": 7, "gen_sg": ["x"]}]}\n```'
    assert noun_forms_pass.answered(asked, answer) == {asked[0]: {"genitive": ["rozrzutu"], "plural": ["rozrzuty"], "plurals": ["rozrzutów", "rozrzut'ów"]}}


def test_the_pass_writes_the_file_only_with_the_readers_answer_and_leaves_one_the_repair_step_has_a_record_of(tmp_path, monkeypatch):
    import repair_v4
    folder = tmp_path / "writer-v4" / "pl"
    folder.mkdir(parents=True)
    for lemma in ("rozrzut", "zarzut"):
        (folder / f"{lemma}.json").write_text(in_place.text_of(entry(noun(lemma, forms=[(lemma + "u", "Gen", "Sing")]))), encoding="utf-8")
    kept = repair_v4.record_path(tmp_path, "writer-v4", "pl", "zarzut")
    kept.parent.mkdir(parents=True)
    kept.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(ingest_v4, "OUT", tmp_path)
    monkeypatch.setattr(noun_forms_pass, "dictionary_folders", lambda lang, out: [folder])
    monkeypatch.setattr(ingest_v4, "load_raw", lambda lang: {})
    monkeypatch.setattr(in_place, "refused", lambda lang, new, meta: False)
    table = rows(ROZRZUT, ("zarzut", "m-in", "zarzutu:Gen", "zarzuty:Nom+Acc+Voc", "zarzutów:Gen"))
    read = {noun_forms_pass.asked_as(noun(lemma)): {"plural": [lemma + "y"], "plurals": [lemma + "y"]} for lemma in ("rozrzut", "zarzut")}
    # without the reader's answer the pass only says what it would do, and a sample of it
    sample = []
    counts, shown = noun_forms_pass.run(show=5, rows=table, sample=sample)
    assert counts["nouns that would be given forms"] == 1 and counts["form: plural that would be written"] == 1 and counts["form: plurals that would be written"] == 1
    assert shown == [("zarzut", "the repair step has a record of the file")]
    assert [(headword, place, form, cases) for headword, _, place, form, cases in sample] == [("rozrzut", "plural", "rozrzuty", ["Nom", "Acc", "Voc"]), ("rozrzut", "plurals", "rozrzutów", ["Gen"])]
    assert "rozrzuty" not in (folder / "rozrzut.json").read_text(encoding="utf-8")
    counts, _ = noun_forms_pass.run(dry_run=True, rows=table, read=read)
    assert counts["files that would change"] == 1 and counts["forms left: the second reader gives another form"] == 2
    assert "rozrzuty" not in (folder / "rozrzut.json").read_text(encoding="utf-8")
    counts, _ = noun_forms_pass.run(rows=table, read=read)
    assert counts["nouns given forms"] == 1 and counts["files changed"] == 1 and counts["form: plural written"] == 1 and "form: plurals written" not in counts
    assert [form["form"] for form in json.loads((folder / "rozrzut.json").read_text(encoding="utf-8"))["lexemes"][0]["forms"]] == ["rozrzutu", "rozrzuty"]
    assert "zarzuty" not in (folder / "zarzut.json").read_text(encoding="utf-8")
    # a second run writes nothing: the genitive plural the reader did not give is still not given
    again, _ = noun_forms_pass.run(rows=table, read=read)
    assert again["files changed"] == 0 and again["nouns left: the second reader gives none of the forms"] == 1


def test_a_plural_that_tells_a_noun_for_men_is_no_reason_to_leave_the_forms():
    new = entry(noun("student", animacy=None, forms=[("studenta", "Gen,Acc", "Sing"), ("studentów", "Gen,Acc", "Plur")]))
    again = in_place.shaped("pl", new)[0]
    assert again["lexemes"][0]["grammar"]["animacy"] == "Hum" and noun_forms_pass.only_animacy(new, again)
    assert not noun_forms_pass.only_animacy(new, {**again, "headword": "studentka"})
