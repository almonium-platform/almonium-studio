"""The pass that gives the Dutch verbs written before prompt v4.29 their past tense and past participle, from Wiktionary."""
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import check_v4  # noqa: E402
import in_place  # noqa: E402
import ingest_v4  # noqa: E402
import verb_forms_pass  # noqa: E402

PAST, PLURAL, PARTICIPLE = verb_forms_pass.PAST, verb_forms_pass.PAST_PLURAL, verb_forms_pass.PARTICIPLE


def verb(lemma, ipa="/ˈʋɛrkə(n)/", **more):
    grammar = {"valency": "Intr", "auxiliary": "have", **more.pop("grammar", {})}
    return {"lemma": lemma, "pos": "VERB", "kind": "word", "grammar": grammar,
            "pronunciations": [{"variety": "nl-NL", "ipa": ipa}, {"variety": "nl-BE", "ipa": ipa}],
            "senses": [{"definition": "iets doen om geld te verdienen", "example": "Ze moet morgen vroeg werken.", "cefr": "A1"}],
            **more}


def entry(*lexemes):
    return {"language": "nl", "headword": lexemes[0]["lemma"], "lexemes": list(lexemes)}


def rows(*lines):
    """The table as build writes it: (spelling, Wiktionary's name for the conjugation, past, past plural, participle)."""
    table = {}
    for word, kind, *cells in lines:
        table.setdefault(word, []).append((kind, *(cell.split(",") if cell else [] for cell in cells)))
    return table


def record(word, *tables, tags=(), **sense):
    forms = []
    for kind, template, cells in tables:
        forms += [{"form": kind, "tags": ["table-tags"]}, {"form": template, "tags": ["inflection-template"]}]
        forms += [{"form": form, "tags": list(marks)} for form, marks in cells]
    return {"word": word, "pos": "verb", "senses": [{"tags": list(tags), "glosses": ["to do something"], **sense}], "forms": forms}


def test_the_table_keeps_the_three_places_of_every_conjugation_as_a_main_clause_writes_them():
    werken = record("werken", ("weak", "nl-conj-wk", [
        ("werk", ["first-person", "present", "singular"]), ("werkte", ["first-person", "past", "singular"]),
        ("werkte", ["past", "second-person", "singular"]), ("werkte", ["archaic", "past", "singular", "subjunctive"]),
        ("werkten", ["past", "plural"]), ("werkten", ["archaic", "past", "plural", "subjunctive"]), ("gewerkt", ["participle", "past"])]),
        ("weak", "nl-conj-wk-cht", [("wrocht", ["first-person", "past", "singular"]), ("wrochten", ["past", "plural"]), ("gewrocht", ["participle", "past"])]),
        ("no-table-tags", "nl-decl-past-ptc", [("gewerkte", ["participle", "past"])]))
    assert verb_forms_pass.rows_of(werken) == [("werken", "weak", "werkte", "werkten", "gewerkt"), ("werken", "weak", "wrocht", "wrochten", "gewrocht")]
    opbellen = record("opbellen", ("separable weak", "nl-conj-wk", [
        ("belde op", ["first-person", "main-clause", "past", "singular"]), ("opbelde", ["first-person", "past", "singular", "subordinate-clause"]),
        ("belden op", ["main-clause", "past", "plural"]), ("opbelden", ["past", "plural", "subordinate-clause"]),
        ("opgebeld", ["main-clause", "participle", "past"])]))
    assert verb_forms_pass.rows_of(opbellen) == [("opbellen", "separable weak", "belde op", "belden op", "opgebeld")]
    # a spelling that is only a form of a verb, and a noun, have no line
    assert verb_forms_pass.rows_of(record("werkte", tags=["form-of", "past"], form_of=[{"word": "werken"}])) == []
    assert verb_forms_pass.rows_of({**werken, "pos": "noun"}) == []
    assert [row[0] for row in verb_forms_pass.collect([json.dumps(werken), "not json", json.dumps(opbellen)])] == ["werken", "werken", "opbellen"]


def test_a_verb_without_forms_gets_the_two_a_new_entry_lists_and_a_second_run_changes_nothing():
    table = rows(("werken", "weak", "werkte", "werkten", "gewerkt"), ("nemen", "strong", "nam", "namen", "genomen"),
                 ("lopen", "strong", "liep", "liepen", "gelopen"), ("opbellen", "separable weak", "belde op", "belden op", "opgebeld"))
    told = Counter()
    new = verb_forms_pass.with_forms(entry(verb("werken")), table, told)
    assert list(new["lexemes"][0]) == ["lemma", "pos", "kind", "grammar", "pronunciations", "forms", "senses"]
    assert new["lexemes"][0]["forms"] == [{"form": "werkte", "features": PAST}, {"form": "gewerkt", "features": PARTICIPLE}]
    assert told == {"written": 1, "forms": 2}
    assert verb_forms_pass.with_forms(new, table) is None
    # the plural only where its vowel is not the singular's: nam, namen, but not liep, liepen
    nemen = verb_forms_pass.with_forms(entry(verb("nemen")), table)["lexemes"][0]["forms"]
    assert nemen == [{"form": "nam", "features": PAST}, {"form": "namen", "features": PLURAL}, {"form": "genomen", "features": PARTICIPLE}]
    assert [form["form"] for form in verb_forms_pass.with_forms(entry(verb("lopen")), table)["lexemes"][0]["forms"]] == ["liep", "gelopen"]
    # a separable verb as a main clause writes it
    apart = verb("opbellen", grammar={"separable": True, "separable_prefix": "op"})
    assert [form["form"] for form in verb_forms_pass.with_forms(entry(apart), table)["lexemes"][0]["forms"]] == ["belde op", "opgebeld"]
    # the entry given is not touched, and the new one is one the schema takes; the rules then only read its conjugation
    whole = entry(verb("werken"))
    new = verb_forms_pass.with_forms(whole, table)
    assert "forms" not in whole["lexemes"][0] and not list(check_v4.VALID.iter_errors(new))
    again = in_place.shaped("nl", new)[0]
    assert again["lexemes"][0]["grammar"]["conjugation"] == "weak" and verb_forms_pass.only_conjugation(new, again)
    assert not verb_forms_pass.only_conjugation(new, {**again, "headword": "werk"})


def test_another_vowel_in_the_plural_is_a_lengthened_one_or_another_form():
    differs = verb_forms_pass.another_vowel
    assert differs("nam", "namen") and differs("zat", "zaten") and differs("sprak tegen", "spraken tegen") and differs("was", "waren") and differs("kon", "konden")
    assert not differs("liep", "liepen") and not differs("schoot", "schoten") and not differs("keek", "keken") and not differs("werkte", "werkten")
    assert not differs("sprong", "sprongen") and not differs("viel om", "vielen om") and not differs("schreef", "schreven")


def test_a_verb_that_lists_one_of_the_two_gets_the_other_and_keeps_its_own():
    table = rows(("eindigen", "weak", "eindigde", "eindigden", "geëindigd"), ("werken", "weak", "werkte", "werkten", "gewerkt"))
    has = verb("eindigen", forms=[{"form": "eindig", "features": {"Mood": "Imp", "VerbForm": "Fin"}}, {"form": "geëindigd", "features": {"VerbForm": "Part", "Tense": "Past"}, "ipa": {"nl-NL": "/ɣə.ˈɛindəxt/"}}])
    new = verb_forms_pass.with_forms(entry(has), table)["lexemes"][0]["forms"]
    assert [form["form"] for form in new] == ["eindig", "eindigde", "geëindigd"] and new[2] == has["forms"][1] and new[1] == {"form": "eindigde", "features": PAST}
    other = verb("werken", forms=[{"form": "gewrocht", "features": PARTICIPLE}])
    assert left(other, table) == ["the form the entry lists is not Wiktionary's"]


def left(lexeme, table, *others):
    told = Counter()
    assert verb_forms_pass.with_forms(entry(lexeme, *others), table, told) is None
    return [why for why in told if why != "forms"]


def test_a_verb_wiktionary_does_not_settle_is_left():
    table = rows(("werken", "weak", "werkte", "werkten", "gewerkt"), ("werken", "weak", "wrocht", "wrochten", "gewrocht"),
                 ("lopen", "strong", "liep", "liepen", "gelopen"), ("spugen", "strong weak", "spuugde,spoog", "", "gespuugd"),
                 ("voorkomen", "irregular separable strong", "kwam voor", "kwamen voor", "voorgekomen"), ("voorkomen", "irregular strong", "voorkwam", "voorkwamen", "voorkomen"),
                 ("opbellen", "separable weak", "belde op", "belden op", "opgebeld"), ("moeten", "irregular", "moest", "moesten", ""))
    both = [{"form": "liep", "features": {"Tense": "Past", "Number": "Sing", "VerbForm": "Fin"}}, {"form": "gelopen", "features": PARTICIPLE}]
    assert left(verb("lopen", forms=both), table) == ["lists both forms already"]
    assert left(verb("in beroep gaan", kind="multiword"), table) == ["is a phrase"]
    assert left(verb("fietsen"), table) == ["Wiktionary has no verb of this spelling"]
    assert left(verb("werken"), table) == ["Wiktionary's conjugations of this spelling differ"]
    assert left(verb("spugen"), table) == ["Wiktionary gives two forms for a place, or none"]
    assert left(verb("moeten"), table) == ["Wiktionary gives two forms for a place, or none"]
    assert left(verb("opbellen"), table) == ["Wiktionary's verb does not separate as the entry's does"]
    assert left(verb("lopen", grammar={"separable": True, "separable_prefix": "lo"}), table) == ["Wiktionary's verb does not separate as the entry's does"]
    assert left(verb("opbellen", grammar={"separable": True, "separable_prefix": "o"}), table) == ["Wiktionary's forms do not carry the entry's particle"]
    assert left(verb("lopen", grammar={"conjugation": "weak"}), table) == ["Wiktionary conjugates the verb another way than the entry says"]
    assert left(verb("lopen"), table, verb("lopen")) == ["the entry has two verbs of this spelling that separate alike"] * 1
    # two verbs of one spelling are told apart where one separates: vóórkomen, voorkómen
    two = verb_forms_pass.with_forms(entry(verb("voorkomen", grammar={"separable": True, "separable_prefix": "voor"}), verb("voorkomen", grammar={"separable": False})), table)
    assert [[form["form"] for form in lexeme["forms"]] for lexeme in two["lexemes"]] == [["kwam voor", "kwamen voor", "voorgekomen"], ["voorkwam", "voorkwamen", "voorkomen"]]


def test_the_pass_writes_the_file_and_leaves_one_the_repair_step_has_a_record_of(tmp_path, monkeypatch):
    import repair_v4
    folder = tmp_path / "writer-v4" / "nl"
    folder.mkdir(parents=True)
    for lemma in ("werken", "lopen"):
        (folder / f"{lemma}.json").write_text(in_place.text_of(entry(verb(lemma))), encoding="utf-8")
    record = repair_v4.record_path(tmp_path, "writer-v4", "nl", "lopen")
    record.parent.mkdir(parents=True)
    record.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(ingest_v4, "OUT", tmp_path)
    monkeypatch.setattr(verb_forms_pass, "dictionary_folders", lambda lang, out: [folder])
    monkeypatch.setattr(ingest_v4, "load_raw", lambda lang: {})
    monkeypatch.setattr(in_place, "refused", lambda lang, new, meta: False)
    table = rows(("werken", "weak", "werkte", "werkten", "gewerkt"), ("lopen", "strong", "liep", "liepen", "gelopen"))
    counts, shown = verb_forms_pass.run(dry_run=True, show=5, rows=table)
    assert counts["verbs that would be given forms"] == 1 and counts["forms that would be written"] == 2
    assert shown == [("lopen", "the repair step has a record of the file")]
    assert "werkte" not in (folder / "werken.json").read_text(encoding="utf-8")
    counts, _ = verb_forms_pass.run(rows=table)
    assert counts["verbs given forms"] == 1 and counts["files changed"] == 1
    assert json.loads((folder / "werken.json").read_text(encoding="utf-8"))["lexemes"][0]["forms"] == [
        {"form": "werkte", "features": PAST}, {"form": "gewerkt", "features": PARTICIPLE}]
    assert "liep" not in (folder / "lopen.json").read_text(encoding="utf-8")
    assert verb_forms_pass.run(rows=table)[0]["files changed"] == 0
