"""The pass that gives the Dutch nouns written before prompt v4.29 their diminutive, from Wiktionary."""
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import check_v4  # noqa: E402
import diminutive_pass  # noqa: E402
import in_place  # noqa: E402

DIM = {"Degree": "Dim"}


def noun(lemma, gender="Neut", ipa="/ˈɦœys/", senses=None, **more):
    grammar = {"gender": gender, "countability": "Count", **more.pop("grammar", {})}
    return {"lemma": lemma, "pos": "NOUN", "kind": "word", "grammar": grammar,
            "pronunciations": [{"variety": "nl-NL", "ipa": ipa}, {"variety": "nl-BE", "ipa": ipa}],
            "forms": [{"form": lemma + "en", "features": {"Number": "Plur"}}],
            "senses": senses or [{"definition": "gebouw dat bedoeld is om in te wonen", "example": "Ze hebben een oud huis gekocht.", "cefr": "A1"}],
            **more}


def entry(*lexemes):
    return {"language": "nl", "headword": lexemes[0]["lemma"], "lexemes": list(lexemes)}


def rows(*lines):
    """The table as build writes it: (spelling, articles, diminutives, the nouns it is a diminutive of)."""
    table = {}
    for word, articles, named, *bases in lines:
        table.setdefault(word, []).append((set(articles.split()), named.split(), bases))
    return table


def record(word, tags, forms=(), pos="noun", **sense):
    return {"word": word, "pos": pos, "senses": [{"tags": list(tags), "glosses": ["something"], **sense}],
            "forms": [{"form": form, "tags": list(marks)} for form, marks in forms]}


def test_the_table_keeps_the_gender_and_the_diminutives_in_je_that_wiktionary_gives_without_a_label():
    man = record("man", ["masculine"], [("mannen", ["plural"]), ("mannetje", ["diminutive", "neuter"]), ("manneke", ["diminutive", "neuter"]),
                                         ("manneken", ["diminutive", "neuter"]), ("mannie", ["diminutive", "informal", "neuter"])])
    assert diminutive_pass.row_of(man) == ("man", ["de"], ["mannetje"], [])
    bloem = record("bloem", ["feminine"], [("bloempje", ["diminutive", "neuter"]), ("bloemetje", ["diminutive", "neuter"])])
    assert diminutive_pass.row_of(bloem) == ("bloem", ["de"], ["bloempje", "bloemetje"], [])
    # a noun that is a diminutive says of which noun; a name, and a spelling that is only a plural, have no line
    meisje = record("meisje", ["diminutive", "form-of", "neuter"], form_of=[{"word": "meid"}])
    assert diminutive_pass.row_of(meisje) == ("meisje", ["het"], [], ["meid"])
    assert diminutive_pass.row_of(record("Jan", ["masculine"], [("Jantje", ["diminutive", "neuter"])], pos="name")) is None
    assert diminutive_pass.row_of(record("huizen", ["form-of", "plural"], form_of=[{"word": "huis"}])) is None
    lines = [json.dumps(man), "not json", json.dumps(meisje)]
    assert [row[0] for row in diminutive_pass.collect(lines)] == ["man", "meisje"]


def test_a_noun_gets_its_diminutive_at_the_end_of_its_forms_and_a_second_run_changes_nothing():
    table = rows(("huis", "het", "huisje"), ("bloem", "de", "bloempje bloemetje"))
    told = Counter()
    new = diminutive_pass.with_diminutives(entry(noun("huis")), table, told)
    assert new["lexemes"][0]["forms"] == [{"form": "huisen", "features": {"Number": "Plur"}}, {"form": "huisje", "features": DIM}]
    assert told == {"written": 1}
    assert diminutive_pass.with_diminutives(new, table) is None
    # both where Wiktionary names two, in its order and without a frequency
    two = diminutive_pass.with_diminutives(entry(noun("bloem", "Fem")), table)
    assert two["lexemes"][0]["forms"][1:] == [{"form": "bloempje", "features": DIM}, {"form": "bloemetje", "features": DIM}]
    # the entry given is not touched, and the new one is one the schema and the rules take as it is
    whole = entry(noun("huis"))
    new = diminutive_pass.with_diminutives(whole, table)
    assert len(whole["lexemes"][0]["forms"]) == 1
    assert not list(check_v4.VALID.iter_errors(new)) and in_place.shaped("nl", new)[0] == new


def test_a_noun_without_forms_gets_the_list_before_its_senses():
    bare = noun("huis")
    del bare["forms"]
    new = diminutive_pass.with_diminutives(entry(bare), rows(("huis", "het", "huisje")))
    assert list(new["lexemes"][0]) == ["lemma", "pos", "kind", "grammar", "pronunciations", "forms", "senses"]
    assert new["lexemes"][0]["forms"] == [{"form": "huisje", "features": DIM}]


def left(lexeme, table, *others):
    told = Counter()
    assert diminutive_pass.with_diminutives(entry(lexeme, *others), table, told) is None
    return list(told)


def test_a_noun_that_has_one_is_one_or_cannot_have_one_is_left():
    table = rows(("huis", "het", "huisje"), ("meisje", "het", "", "meid"), ("koekje", "het", "koekjetje"), ("water", "het", "watertje"),
                 ("hersenen", "de", "hersentje"))
    assert left(noun("huis", forms=[{"form": "huisje", "features": DIM}]), table) == ["lists a diminutive already"]
    assert left(noun("huis", forms=[{"form": "huisje", "features": {"Number": "Sing"}}]), table) == ["lists the spelling as another form"]
    assert left(noun("meisje"), table) == ["is a diminutive itself"]
    assert left(noun("koekje", relations=[{"type": "diminutive_of", "lemma": "koek", "pos": "NOUN"}]), table) == ["is a diminutive itself"]
    assert left(noun("hersenen", "Fem", grammar={"number": "Plur"}), table) == ["has no singular"]
    assert left(noun("water", grammar={"countability": "Mass"}), table) == ["names a substance in every sense"]
    assert left(noun("lucht", "Fem"), table) == ["Wiktionary has no noun of this spelling"]
    # a noun that is mostly a substance, or is one in one sense only, can be counted: een watertje
    mostly = noun("water", grammar={"countability": "Mass", "mainly": ["countability"]})
    assert diminutive_pass.with_diminutives(entry(mostly), table)["lexemes"][0]["forms"][-1]["form"] == "watertje"
    senses = [{"definition": "heldere vloeistof die mensen drinken", "example": "Wil je een glas water?", "cefr": "A1", "grammar": {"countability": "Mass"}},
              {"definition": "meer, rivier of andere plas", "example": "Het dorp ligt aan een breed water.", "cefr": "B1"}]
    assert diminutive_pass.with_diminutives(entry(noun("water", senses=senses)), table)["lexemes"][0]["forms"][-1]["form"] == "watertje"
    sometimes = noun("hersenen", "Fem", grammar={"number": "Plur", "mainly": ["number"]})
    assert diminutive_pass.with_diminutives(entry(sometimes), table) is not None


def test_nouns_of_one_spelling_are_told_apart_by_their_gender_or_left():
    table = rows(("pad", "het", "paadje"), ("pad", "de", "padje"), ("bar", "de", ""), ("bar", "de", "barretje"), ("bal", "de", "balletje"),
                 ("bal", "het", "balletje"), ("icoon", "de", "icoontje"), ("aanrecht", "het", "aanrechtje"))
    both = diminutive_pass.with_diminutives(entry(noun("pad"), noun("pad", "Fem")), table)
    assert [lexeme["forms"][-1]["form"] for lexeme in both["lexemes"]] == ["paadje", "padje"]
    assert left(noun("bar", "Masc"), table) == ["Wiktionary's nouns of this spelling and gender differ"]
    assert left(noun("icoon", "Neut"), table) == ["Wiktionary gives the noun another gender"]
    assert left(noun("bal", "Masc"), table, noun("bal", "Fem")) == ["the entry has two nouns of this spelling and gender"]
    # a noun used with de and with het is either of Wiktionary's
    either = noun("aanrecht", "Masc", grammar={"gender_also": ["Neut"]})
    assert diminutive_pass.with_diminutives(entry(either), table)["lexemes"][0]["forms"][-1]["form"] == "aanrechtje"


def test_a_noun_in_ing_takes_the_diminutive_only_where_wiktionary_and_its_own_stress_agree():
    def ending(ipa):
        return diminutive_pass.by_stress(noun("x", ipa=ipa))
    assert ending("/ˈʋoːnɪŋ/") == "inkje" and ending("/vər.ˈrɑsɪŋ/") == "inkje" and ending("/ˈɔndər.ˌbɑuʋɪŋ/") == "inkje"
    assert ending("/ˈʋɑndəlɪŋ/") == "ingetje" and ending("/vər.ˈzeːkərɪŋ/") == "ingetje" and ending("/rɪŋ/") == "ingetje" and ending("/ˈrɪŋ/") == "ingetje"
    # a full vowel without a mark may hold the second stress the transcription left out: uitbreidinkje
    assert ending("/ˈœydbrɛidɪŋ/") is None and ending("/ʋoːnɪŋ/") is None and ending("/ˈʋoːnɪŋk/") is None
    table = rows(("woning", "de", "woninkje"), ("berekening", "de", "berekeninkje"), ("verzekering", "de", "verzekeringetje verzekerinkje"),
                 ("uitbreiding", "de", "uitbreidingetje uitbreidinkje"))
    assert diminutive_pass.with_diminutives(entry(noun("woning", "Fem", "/ˈʋoːnɪŋ/")), table)["lexemes"][0]["forms"][-1]["form"] == "woninkje"
    one = diminutive_pass.with_diminutives(entry(noun("verzekering", "Fem", "/vər.ˈzeːkərɪŋ/")), table)
    assert [form["form"] for form in one["lexemes"][0]["forms"][1:]] == ["verzekeringetje"]
    why = "Wiktionary's diminutive of a noun in -ing is not the one the entry's stress gives"
    assert left(noun("berekening", "Fem", "/bə.ˈreːkənɪŋ/"), table) == [why]
    assert left(noun("uitbreiding", "Fem", "/ˈœydbrɛidɪŋ/"), table) == [why]


def test_the_pass_writes_the_file_and_leaves_one_the_repair_step_has_a_record_of(tmp_path, monkeypatch):
    import ingest_v4
    import repair_v4
    folder = tmp_path / "writer-v4" / "nl"
    folder.mkdir(parents=True)
    for lemma in ("huis", "boek"):
        (folder / f"{lemma}.json").write_text(in_place.text_of(entry(noun(lemma))), encoding="utf-8")
    record = repair_v4.record_path(tmp_path, "writer-v4", "nl", "boek")
    record.parent.mkdir(parents=True)
    record.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(ingest_v4, "OUT", tmp_path)
    monkeypatch.setattr(diminutive_pass, "dictionary_folders", lambda lang, out: [folder])
    monkeypatch.setattr(ingest_v4, "load_raw", lambda lang: {})
    monkeypatch.setattr(in_place, "refused", lambda lang, new, meta: False)
    table = rows(("huis", "het", "huisje"), ("boek", "het", "boekje"))
    counts, shown = diminutive_pass.run(dry_run=True, show=5, rows=table)
    assert counts["nouns that would be given a diminutive"] == 1 and shown == [("boek", "the repair step has a record of the file")]
    assert "huisje" not in (folder / "huis.json").read_text(encoding="utf-8")
    counts, _ = diminutive_pass.run(rows=table)
    assert counts["nouns given a diminutive"] == 1 and counts["files changed"] == 1
    assert json.loads((folder / "huis.json").read_text(encoding="utf-8"))["lexemes"][0]["forms"][-1] == {"form": "huisje", "features": DIM}
    assert "boekje" not in (folder / "boek.json").read_text(encoding="utf-8")
    assert diminutive_pass.run(rows=table)[0]["files changed"] == 0
