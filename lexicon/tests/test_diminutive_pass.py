"""The pass that gives the Dutch nouns written before prompt v4.29 their diminutive, from Wiktionary."""
import json
import sys
from collections import Counter
from pathlib import Path

import pytest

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


# ---- which of the diminutives are in use ----

def rarity_folder(tmp_path, monkeypatch, *lexemes):
    """A dictionary of the given nouns, each with its diminutive, and an empty work folder."""
    import ingest_v4
    import note_pass
    folder = tmp_path / "out" / "writer-v4" / "nl"
    folder.mkdir(parents=True)
    for lexeme in lexemes:
        (folder / f"{lexeme['lemma']}.json").write_text(in_place.text_of(entry(lexeme)), encoding="utf-8")
    monkeypatch.setattr(ingest_v4, "OUT", tmp_path / "out")
    monkeypatch.setattr(diminutive_pass, "dictionary_folders", lambda lang, out: [folder])
    monkeypatch.setattr(ingest_v4, "load_raw", lambda lang: {})
    monkeypatch.setattr(note_pass, "healthy", lambda lang, path, new: True)
    monkeypatch.setattr(diminutive_pass, "WORK", tmp_path / "work")
    return folder


def with_dim(lemma, *named, **more):
    word = noun(lemma, **more)
    word["forms"] += [{"form": form, "features": DIM} for form in named]
    return word


def answer(reader, *uses):
    """The reader's answer to the one batch: a use, or (use, why), for each item in order."""
    folder = diminutive_pass.WORK / reader
    folder.mkdir(parents=True, exist_ok=True)
    items = [{"n": n, "use": use if isinstance(use, str) else use[0], "why": "" if isinstance(use, str) else use[1]} for n, use in enumerate(uses, 1)]
    (folder / "0000.json").write_text(json.dumps({"answer": {"items": items}}), encoding="utf-8")


def forms_of(folder, lemma):
    return json.loads((folder / f"{lemma}.json").read_text(encoding="utf-8"))["lexemes"][0]["forms"][1:]


def test_every_listed_diminutive_without_a_frequency_is_asked_about_once(tmp_path, monkeypatch):
    weg = with_dim("weg", "wegje", "weggetje", gender="Masc")
    weg["forms"][1]["frequency"] = "sometimes"  # one that compares with the other already is not asked about
    rarity_folder(tmp_path, monkeypatch, with_dim("huis", "huisje"), with_dim("macht", "machtje", gender="Fem"), weg, with_dim("wc", "wc'tje", gender="Masc"))
    assert diminutive_pass.collect_rarity(skip=("wc",)) == 3
    batch = json.loads((diminutive_pass.WORK / "batches" / "0000.json").read_text(encoding="utf-8"))
    assert sorted(item["form"] for item in batch["items"]) == ["huisje", "machtje", "weggetje"]
    huis = next(item for item in batch["items"] if item["form"] == "huisje")
    assert huis == {"file": "writer-v4/nl/huis.json", "lexeme": 0, "noun": "huis", "article": "het", "meaning": "gebouw dat bedoeld is om in te wonen",
                    "form": "huisje"}
    # a reader sees the noun, its article, the meaning and the form, and nothing of what another reader said
    shown = [json.loads(line) for line in diminutive_pass.question(batch).splitlines()]
    assert {"n": batch["items"].index(huis) + 1, "noun": "het huis", "meaning": huis["meaning"], "diminutive": "huisje"} in shown
    # the same forms give the same batches again, so an answer kept stays with its question
    assert diminutive_pass.collect_rarity(skip=("wc",)) == 3
    assert json.loads((diminutive_pass.WORK / "batches" / "0000.json").read_text(encoding="utf-8")) == batch


def test_rarely_is_written_only_where_both_readers_say_rare(tmp_path, monkeypatch):
    folder = rarity_folder(tmp_path, monkeypatch, with_dim("huis", "huisje"), with_dim("lente", "lentetje", gender="Fem"),
                           with_dim("macht", "machtje", gender="Fem"), with_dim("wiel", "wieletje"))
    diminutive_pass.collect_rarity()
    order = [item["form"] for item in json.loads((diminutive_pass.WORK / "batches" / "0000.json").read_text(encoding="utf-8"))["items"]]
    first = {"huisje": "usual", "lentetje": "rare", "machtje": "rare", "wieletje": ("wrong", "wieltje")}
    second = {"huisje": "usual", "lentetje": "usual", "machtje": "rare", "wieletje": ("wrong", "het is wieltje")}
    answer("first", *(first[form] for form in order))
    answer("second", *(second[form] for form in order))
    counts = diminutive_pass.apply_rarity(dry_run=True)
    assert counts['forms that would be given "rarely"'] == 1 and "frequency" not in (folder / "macht.json").read_text(encoding="utf-8")
    counts = diminutive_pass.apply_rarity()
    assert {name: n for name, n in counts.items() if name.startswith("table")} == {
        "table: usual/usual": 1, "table: rare/usual": 1, "table: rare/rare": 1, "table: wrong/wrong": 1}
    assert counts['forms given "rarely"'] == 1 and counts["files changed"] == 1
    assert forms_of(folder, "macht") == [{"form": "machtje", "features": DIM, "frequency": "rarely"}]
    assert forms_of(folder, "lente") == [{"form": "lentetje", "features": DIM}] and forms_of(folder, "huis") == [{"form": "huisje", "features": DIM}]
    # a form both call wrong is listed with what each said, and stays
    assert forms_of(folder, "wiel") == [{"form": "wieletje", "features": DIM}]
    wrong = json.loads((diminutive_pass.WORK / "both-wrong.json").read_text(encoding="utf-8"))
    assert [(w["noun"], w["form"], w["also"], w["first"], w["second"]) for w in wrong] == [("wiel", "wieletje", [], "wieltje", "het is wieltje")]
    # the entry is one the schema takes and the rules leave, and a second run changes nothing
    macht = json.loads((folder / "macht.json").read_text(encoding="utf-8"))
    assert not list(check_v4.VALID.iter_errors(macht)) and in_place.shaped("nl", macht)[0] == macht
    again = diminutive_pass.apply_rarity()
    assert again['forms given "rarely"'] == 0 and again["forms left: the entry says so already, or no longer lists the form"] == 1


def test_nothing_is_written_while_the_schema_has_no_such_frequency_or_the_repair_step_holds_the_file(tmp_path, monkeypatch):
    import repair_v4
    folder = rarity_folder(tmp_path, monkeypatch, with_dim("macht", "machtje", gender="Fem"))
    diminutive_pass.collect_rarity()
    answer("first", "rare")
    answer("second", "rare")
    monkeypatch.setattr(diminutive_pass, "takes_rarely", lambda: False)
    with pytest.raises(SystemExit):
        diminutive_pass.apply_rarity()
    assert "rarely" not in (folder / "macht.json").read_text(encoding="utf-8")
    monkeypatch.setattr(diminutive_pass, "takes_rarely", lambda: True)
    record = repair_v4.record_path(tmp_path / "out", "writer-v4", "nl", "macht")
    record.parent.mkdir(parents=True)
    record.write_text("{}", encoding="utf-8")
    counts = diminutive_pass.apply_rarity()
    assert counts["forms left: the repair step has a record of the file"] == 1 and "rarely" not in (folder / "macht.json").read_text(encoding="utf-8")


def test_a_third_reader_takes_rarely_off_what_it_calls_usual_and_lists_what_it_alone_calls_rare(tmp_path, monkeypatch):
    folder = rarity_folder(tmp_path, monkeypatch, with_dim("huis", "huisje"), with_dim("lente", "lentetje", gender="Fem"),
                           with_dim("macht", "machtje", gender="Fem"))
    diminutive_pass.collect_rarity()
    order = [item["form"] for item in json.loads((diminutive_pass.WORK / "batches" / "0000.json").read_text(encoding="utf-8"))["items"]]
    two = {"huisje": "usual", "lentetje": "rare", "machtje": "rare"}
    for reader in ("first", "second"):
        answer(reader, *(two[form] for form in order))
    assert diminutive_pass.apply_rarity()['forms given "rarely"'] == 2
    third = {"huisje": ("rare", "zelden"), "lentetje": "usual", "machtje": "rare"}
    answer("third", *(third[form] for form in order))
    counts = diminutive_pass.settle_rarity()
    assert counts['forms that lose "rarely"'] == 1
    assert forms_of(folder, "lente") == [{"form": "lentetje", "features": DIM}]
    assert forms_of(folder, "macht") == [{"form": "machtje", "features": DIM, "frequency": "rarely"}]
    differs = json.loads((diminutive_pass.WORK / "third-differs.json").read_text(encoding="utf-8"))
    assert [(d["form"], d["third"], d["first"], d["second"]) for d in differs] == [("huisje", "rare", "usual", "usual")]
    assert diminutive_pass.settle_rarity()['forms that lose "rarely"'] == 0


def list_answer(*nouns):
    """What the word list answers to a search: (lemma, its kind, its diminutives) for each word of that spelling."""
    return "<root>" + "".join(
        f"<found_lemmata><lemma>{lemma}</lemma><lemma_id>1</lemma_id><lemma_part_of_speech>{kind}</lemma_part_of_speech><diminutives>"
        + "".join(f"<diminutives><lemma>{form}</lemma><lemma_part_of_speech>NOU-C(gender=n,number=sg)</lemma_part_of_speech></diminutives>"
                  for form in named)
        + "</diminutives><paradigm></paradigm></found_lemmata>" for lemma, kind, named in nouns) + "</root>"


def test_the_list_s_diminutives_are_those_of_every_noun_of_the_spelling_and_only_the_ones_in_je():
    two = list_answer(("pad", "NOU-C(gender=n,number=sg)", ["paadje"]), ("pad", "NOU-C(gender=f,number=sg)", ["padje", "paddeke"]),
                      ("pad", "VRB(finiteness=fin)", ["padderdje"]), ("paden", "NOU-C(number=sg)", ["padentje"]))
    assert diminutive_pass.official_of(two, "pad") == ["paadje", "padje"]
    assert diminutive_pass.official_of(list_answer(("halte", "NOU-C(gender=f,number=sg)", [])), "halte") == []
    assert diminutive_pass.official_of(list_answer(("lopen", "VRB(finiteness=inf)", [])), "lopen") is None
    assert diminutive_pass.official_of(list_answer(("rho", "NOU-C(gender=f,number=sg)", ["rho&apos;tje"])), "rho") == ["rho'tje"]


def test_a_form_the_readers_call_wrong_is_taken_off_only_where_the_list_names_others(tmp_path, monkeypatch):
    folder = rarity_folder(tmp_path, monkeypatch, with_dim("wiel", "wieltje", "wieletje", gender="Neut"),
                           with_dim("voorwiel", "voorwieltje", "voorwieletje", gender="Neut"), with_dim("affaire", "affairtje", gender="Fem"),
                           with_dim("halte", "haltje", gender="Fem"), with_dim("muide", "muitje", gender="Fem"),
                           with_dim("huis", "huisje", gender="Neut"), with_dim("cyste", "cystje", "cystetje", gender="Fem"))
    diminutive_pass.collect_rarity()
    order = [item["form"] for item in json.loads((diminutive_pass.WORK / "batches" / "0000.json").read_text(encoding="utf-8"))["items"]]
    wrong = {"wieletje", "voorwieletje", "affairtje", "haltje", "muitje", "cystje"}
    for reader in ("first", "second"):
        answer(reader, *(("wrong", "fout") if form in wrong else "usual" for form in order))
    answer("third", *(("wrong", "fout") if form in wrong - {"cystje"} else "usual" for form in order))
    has = {"wiel": [("wiel", "NOU-C(gender=n)", ["wieltje", "wieletje"])], "voorwiel": [("voorwiel", "NOU-C(gender=n)", ["voorwieltje"])],
           "affaire": [("affaire", "NOU-C(gender=f)", ["affairetje"])], "halte": [("halte", "NOU-C(gender=f)", [])], "muide": [],
           "cyste": [("cyste", "NOU-C(gender=f)", ["cystetje"])]}
    asked = []

    def fetch(noun):
        asked.append(noun)
        return list_answer(*has[noun])

    counts = diminutive_pass.official_rarity(dry_run=True, fetch=fetch, pause=0)
    assert counts["forms that would be taken off"] == 3 and forms_of(folder, "affaire") == [{"form": "affairtje", "features": DIM}]
    counts = diminutive_pass.official_rarity(fetch=fetch, pause=0)
    assert sorted(asked) == sorted(has)  # each noun once: the second run read the kept answers, and huis was never asked about
    assert counts["forms taken off"] == 3 and counts["files changed"] == 3
    assert counts["called wrong by two or three: the list has the form"] == 1
    assert counts["called wrong by two or three: the list names no diminutive of the noun"] == 1
    assert counts["called wrong by two or three: the list has no such noun"] == 1
    assert forms_of(folder, "wiel") == [{"form": "wieltje", "features": DIM}, {"form": "wieletje", "features": DIM}]
    assert forms_of(folder, "voorwiel") == [{"form": "voorwieltje", "features": DIM}]  # the other one is the list's
    assert forms_of(folder, "cyste") == [{"form": "cystetje", "features": DIM}]  # two readers are enough
    assert forms_of(folder, "affaire") == [{"form": "affairetje", "features": DIM}]  # its only one: the list's takes the place
    assert forms_of(folder, "halte") == [{"form": "haltje", "features": DIM}]
    assert forms_of(folder, "muide") == [{"form": "muitje", "features": DIM}]
    checked = {c["form"]: (c["verdict"], c["official"]) for c in json.loads((diminutive_pass.WORK / "wrong-checked.json").read_text(encoding="utf-8"))}
    assert checked["affairtje"] == ("the list names other diminutives", ["affairetje"]) and checked["muitje"] == ("the list has no such noun", None)
    assert diminutive_pass.official_rarity(fetch=fetch, pause=0)["forms left: the entry says so already, or no longer lists the form"] == 3
    # every form held against the list, not only the doubted ones: huis is asked about now, and a form no reader
    # doubted goes where the list names others
    has["huis"] = [("huis", "NOU-C(gender=n)", ["huisje"])]
    has["wiel"] = [("wiel", "NOU-C(gender=n)", ["wieltje"])]
    del asked[:]
    (diminutive_pass.WORK / "official.json").write_text(json.dumps({noun: None for noun in ("muide",)}), encoding="utf-8")
    counts = diminutive_pass.official_rarity(fetch=fetch, pause=0, every=True)
    assert "huis" in asked and counts["every form: the list has the form"] >= 2 and counts["forms taken off"] == 1
    assert forms_of(folder, "wiel") == [{"form": "wieltje", "features": DIM}] and forms_of(folder, "huis") == [{"form": "huisje", "features": DIM}]
    assert (diminutive_pass.WORK / "all-checked.json").is_file()
