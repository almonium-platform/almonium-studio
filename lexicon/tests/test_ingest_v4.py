"""The rule-based step from written entries to the clean lexicon, on hand-made entries. Run from the repository root:
    scripts/.venv/bin/python -m pytest lexicon/tests -q
"""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import check_v4  # noqa: E402
import entry_file  # noqa: E402
import ingest_v4  # noqa: E402
from as_ingested import published, ruled  # noqa: E402
import lemma_gate  # noqa: E402


def sense(definition, **more):
    return {"definition": definition, "example": "An example sentence of some words.", "cefr": "B1", **more}


def lexeme(lemma, pos="NOUN", senses=None, **more):
    return {"lemma": lemma, "pos": pos, "kind": "word", "pronunciations": [{"variety": "en-US", "ipa": "/ˈx/"}],
            "senses": senses or [sense("a thing of some kind that people use")], **more}


def entry(headword, *lexemes, lang="en"):
    return {"language": lang, "headword": headword, "lexemes": list(lexemes)}


META = {"writer": "cc-claude-opus-5-5-v4", "model": "claude-opus-5-5", "effort": "high", "prompt_version": "v4"}


# ---------------------------------------------------------------- ids


def test_ids_are_the_same_on_every_machine_and_every_run():
    raw = entry("lead", lexeme("lead", "VERB"), lexeme("lead"), lexeme("lead", grammar={"gender": "Fem"}))
    one, two = ingest_v4.clean_entry("en", raw, META), ingest_v4.clean_entry("en", raw, META)
    assert one == two
    assert [lx["homograph"] for lx in one["lexemes"]] == [1, 1, 2]
    assert len({lx["id"] for lx in one["lexemes"]} | {s["id"] for lx in one["lexemes"] for s in lx["senses"]}) == 6
    assert one["source"]["prompt_sha"] == ingest_v4.V4_SHA["en"]  # entries written before the hash was recorded


def test_a_rewrite_keeps_the_id_of_a_sense_that_says_the_same():
    first = ingest_v4.clean_entry("en", entry("camp", lexeme("camp", senses=[
        sense("a place where people live in tents for a short time"),
        sense("a guarded place where prisoners are kept by force"),
        sense("a group of people who share the same opinions")])), META)
    a, b, c = [s["id"] for s in first["lexemes"][0]["senses"]]
    rewritten = entry("camp", lexeme("camp", senses=[
        sense("a guarded place where prisoners are kept by force"),           # the same words, moved up
        sense("a place where people live in tents for a short while"),         # one word changed
        sense("a style that is funny because it is deliberately too much")]))  # new; the third old sense is gone
    second = ingest_v4.clean_entry("en", rewritten, {**META, "prompt_version": "v4.1"}, previous=first)
    lx = second["lexemes"][0]
    assert lx["id"] == first["lexemes"][0]["id"]
    assert [s["id"] for s in lx["senses"]][:2] == [b, a]
    assert lx["senses"][2]["id"] not in (a, b, c)
    assert lx["retired"] == [{"id": c, "definition": "a group of people who share the same opinions"}]
    # ingesting the same rewrite again changes nothing, and the retired sense stays on record
    assert ingest_v4.clean_entry("en", rewritten, {**META, "prompt_version": "v4.1"}, previous=second) == second


def test_homographs_keep_their_ids_when_a_rewrite_lists_them_in_another_order():
    castle = lexeme("замок", pronunciations=[{"variety": "uk-UA", "ipa": "/ˈza.mɔk/"}], senses=[sense("велика укріплена будівля, де жили правителі")])
    lock = lexeme("замок", pronunciations=[{"variety": "uk-UA", "ipa": "/za.ˈmɔk/"}], senses=[sense("пристрій, яким зачиняють двері на ключ")])
    first = ingest_v4.clean_entry("uk", entry("замок", castle, lock, lang="uk"), META)
    second = ingest_v4.clean_entry("uk", entry("замок", lock, castle, lang="uk"), META, previous=first)
    assert [lx["id"] for lx in second["lexemes"]] == [first["lexemes"][1]["id"], first["lexemes"][0]["id"]]
    assert [lx["homograph"] for lx in second["lexemes"]] == [2, 1]


def test_a_new_homograph_never_takes_the_number_of_one_that_was_dropped():
    first = ingest_v4.clean_entry("en", entry("bass", lexeme("bass", grammar={"gender": "Masc"}), lexeme("bass", grammar={"gender": "Fem"})), META)
    second = ingest_v4.clean_entry("en", entry("bass", lexeme("bass", grammar={"gender": "Fem"}), lexeme("bass", "ADJ")), META, previous=first)
    assert [(lx["pos"], lx["homograph"]) for lx in second["lexemes"]] == [("NOUN", 2), ("ADJ", 1)]
    assert second["retired_lexemes"] == [{"id": first["lexemes"][0]["id"], "lemma": "bass", "pos": "NOUN"}]


def test_a_form_tied_to_senses_names_them_by_id():
    raw = entry("braccio", lexeme("braccio", senses=[sense("parte del corpo dalla spalla alla mano"), sense("parte lunga che sporge da una macchina")],
                                  forms=[{"form": "braccia", "features": {"Number": "Plur"}, "senses": [1]}]), lang="it")
    lx = ingest_v4.clean_entry("it", raw, META)["lexemes"][0]
    assert lx["forms"][0] == {"form": "braccia", "features": {"Number": "Plur"}, "sense_ids": [lx["senses"][0]["id"]]}


def test_an_id_the_file_holds_is_kept_whatever_is_rewritten_around_it():
    raw = entry("camp", lexeme("camp", senses=[sense("a place where people live in tents for a short time"),
                                               sense("a group of people who share the same opinions")]))
    named = ingest_v4.identified("en", raw)
    lx = named["lexemes"][0]
    a, b = [s["id"] for s in lx["senses"]]
    assert list(lx)[:2] == ["id", "homograph"] and list(lx["senses"][0])[0] == "id"
    assert ingest_v4.identified("en", named) == named  # a second run changes nothing
    assert ingest_v4.unidentified(named) == raw and ingest_v4.raw_sha_of(named) == ingest_v4.raw_sha_of(raw)  # and a review of the entry still names it
    # a definition written anew, a sense added before it, and no clean entry of an earlier run to look at
    lx["senses"][0]["definition"] = "tents put up together for a night or a season"
    lx["senses"].insert(0, sense("a style that is funny because it is deliberately too much"))
    again = ingest_v4.clean_entry("en", named, META)["lexemes"][0]
    assert again["id"] == lx["id"] and [s["id"] for s in again["senses"]][1:] == [a, b]
    assert again["senses"][0]["id"] not in (a, b)


def test_a_sense_taken_out_of_the_file_is_retired_in_the_file():
    raw = entry("camp", lexeme("camp", senses=[sense("a place where people live in tents for a short time"),
                                               sense("a group of people who share the same opinions")]))
    first = ingest_v4.clean_entry("en", raw, META)
    named = ingest_v4.identified("en", raw)
    gone = named["lexemes"][0]["senses"].pop()
    now = ingest_v4.identified("en", named, previous=first)
    assert now["lexemes"][0]["retired"] == [{"id": gone["id"], "definition": "a group of people who share the same opinions"}]
    # the file says it from then on: a machine without that clean entry publishes the same
    assert ingest_v4.clean_entry("en", now, META) == ingest_v4.clean_entry("en", now, META, previous=first)
    assert ingest_v4.clean_entry("en", now, META)["lexemes"][0]["retired"] == now["lexemes"][0]["retired"]


def test_a_lexeme_that_is_another_headwords_now_gives_up_its_id():
    raw = entry("colour", lexeme("colour"), lexeme("colour", "VERB"))
    named = ingest_v4.identified("en", raw)
    uid = named["lexemes"][1]["id"]
    now = ingest_v4.identified("en", named, duplicates={1: "color"})
    assert "id" not in now["lexemes"][1] and "id" not in now["lexemes"][1]["senses"][0]
    assert now["retired_lexemes"] == [{"id": uid, "lemma": "colour", "pos": "VERB"}]
    assert ingest_v4.clean_entry("en", now, META, duplicates={1: "color"})["retired_lexemes"] == now["retired_lexemes"]


def test_no_writer_is_asked_for_an_id_and_a_file_may_hold_one():
    import jsonschema

    import prompting

    whole = json.loads((Path(__file__).resolve().parents[1] / "entry.schema.v4.json").read_text(encoding="utf-8"))
    asked = prompting.writer_schema(whole)
    assert "id" in whole["$defs"]["sense"]["properties"] and "id" not in asked["$defs"]["sense"]["properties"]
    assert not {"id", "homograph", "retired"} & set(asked["$defs"]["lexeme"]["properties"]) and "retired_lexemes" not in asked["properties"]
    raw = entry("camp", lexeme("camp", pronunciations=[{"variety": "en-US", "ipa": "/kæmp/"}]))
    named = ingest_v4.identified("en", raw)
    assert not list(jsonschema.Draft202012Validator(whole).iter_errors(named))
    assert not list(jsonschema.Draft202012Validator(asked).iter_errors(raw))
    assert list(jsonschema.Draft202012Validator(asked).iter_errors(named))


def test_no_writer_is_asked_for_translations_and_an_entry_given_them_is_not_written_again():
    import jsonschema

    import in_place
    import prompting

    whole = json.loads((Path(__file__).resolve().parents[1] / "entry.schema.v4.json").read_text(encoding="utf-8"))
    assert "translations" not in prompting.writer_schema(whole)["$defs"]["sense"]["properties"]
    raw = ingest_v4.identified("en", entry("camp", lexeme("camp", pronunciations=[{"variety": "en-US", "ipa": "/kæmp/"}])))
    translated = json.loads(json.dumps(raw))
    translated["lexemes"][0]["senses"][0]["translations"] = {"de": [{"text": "Lager"}, {"text": "Zeltlager", "when": "mit Zelten"}], "uk": [{"text": "табір"}]}
    assert not list(jsonschema.Draft202012Validator(whole).iter_errors(translated))
    assert ingest_v4.raw_sha_of(translated) == ingest_v4.raw_sha_of(raw)  # a review of the entry still holds for it
    # the rules that keep a file in today's shape leave them as they are, and so does a second ingest
    assert in_place.shaped("en", translated)[0] == translated
    assert ingest_v4.identified("en", translated) == translated
    # and the clean entry, which is what is published, holds them
    clean = ingest_v4.clean_entry("en", translated, META)
    assert clean["lexemes"][0]["senses"][0]["translations"] == translated["lexemes"][0]["senses"][0]["translations"]
    for wrong in ({}, {"de": []}, {"German": [{"text": "Lager"}]}, {"de": [{"when": "mit Zelten"}]}, {"de": [{"text": "Lager", "exact": True}]}):
        translated["lexemes"][0]["senses"][0]["translations"] = wrong
        assert list(jsonschema.Draft202012Validator(whole).iter_errors(translated)), wrong


def test_a_word_written_again_keeps_the_translations_of_a_sense_whose_definition_stands():
    lager = {"de": [{"text": "Lager"}]}
    first = ingest_v4.identified("en", entry("camp", lexeme("camp", senses=[
        sense("a place where people live in tents for a short time"),
        sense("a guarded place where prisoners are kept by force")])))
    for s in first["lexemes"][0]["senses"]:
        s["translations"] = lager
    first = ingest_v4.clean_entry("en", first, META)
    a, b = [s["id"] for s in first["lexemes"][0]["senses"]]
    rewritten = entry("camp", lexeme("camp", senses=[
        sense("a guarded place where prisoners are kept by force"),      # the same words: its translations stand
        sense("a place where people live in tents for a short while")]))  # reworded: the same sense, translated anew
    second = ingest_v4.identified("en", rewritten, first)
    kept, reworded = second["lexemes"][0]["senses"]
    assert (kept["id"], reworded["id"]) == (b, a)
    assert kept["translations"] == lager and "translations" not in reworded


# ---------------------------------------------------------------- leaks and duplicates


def test_a_lexeme_of_another_lemma_is_dropped_but_a_capital_or_a_listed_spelling_is_not():
    raw = entry("hash", lexeme("hash"), lexeme("hash out", "VERB"), lexeme("Hash"),
                lexeme("hashe", spellings=[{"text": "hashe"}, {"text": "hash"}]))
    clean = ingest_v4.clean_entry("en", raw, META)
    assert [lx["lemma"] for lx in clean["lexemes"]] == ["hash", "Hash", "hashe"]
    assert clean["dropped"] == [{"lemma": "hash out", "pos": "VERB", "reason": "not the headword's lemma"}]


def both_spellings():
    spellings = [{"text": "color", "varieties": ["en-US"]}, {"text": "colour", "varieties": ["en-GB"]}]
    us = entry("color", lexeme("color", senses=[sense("the quality such as red or blue that you see in things")], spellings=spellings),
               lexeme("color", "VERB", senses=[sense("to put paint or pencil on a picture")], spellings=spellings))
    gb = entry("colour", lexeme("colour", senses=[sense("the quality such as red, blue or green that you see in things")], spellings=spellings),
               lexeme("colour", "VERB", senses=[sense("to put paint or pencil on something")]))  # this one does not list the other spelling
    return {"color": (us, META), "colour": (gb, META)}


def test_a_word_written_under_two_spellings_is_kept_once_under_the_more_frequent():
    duplicates, aliases = ingest_v4.find_duplicates(both_spellings(), {"color": 5.2, "colour": 4.9})
    assert dict(duplicates) == {"colour": {0: "color", 1: "color"}}
    assert aliases == {"colour": {"to": "color", "as": "spelling"}}
    duplicates, aliases = ingest_v4.find_duplicates(both_spellings(), {"color": 4.0, "colour": 4.9})
    assert dict(duplicates) == {"color": {0: "colour", 1: "colour"}}


def test_another_word_with_the_same_spelling_is_not_a_duplicate():
    tyre = entry("tyre", lexeme("tyre", senses=[sense("a thick rubber ring that fits round a wheel")],
                                spellings=[{"text": "tyre", "varieties": ["en-GB"]}, {"text": "tire", "varieties": ["en-US"]}]))
    tire = entry("tire", lexeme("tire", "VERB", senses=[sense("to make someone feel that they need to rest")]),
                 lexeme("tire", senses=[sense("a thick rubber ring that fits around a wheel")]))
    duplicates, aliases = ingest_v4.find_duplicates({"tyre": (tyre, META), "tire": (tire, META)}, {"tire": 4.5, "tyre": 3.9})
    assert dict(duplicates) == {"tyre": {0: "tire"}} and aliases == {"tyre": {"to": "tire", "as": "spelling"}}
    story = entry("story", lexeme("story", senses=[sense("a description of events that people tell or read for pleasure")]))
    storey = entry("storey", lexeme("storey", senses=[sense("one level of a building, with rooms on it")],
                                    spellings=[{"text": "storey"}, {"text": "story", "varieties": ["en-US"]}]))
    assert ingest_v4.find_duplicates({"story": (story, META), "storey": (storey, META)}, {})[0] == {}


def test_a_reject_that_names_its_word_becomes_an_alias_of_the_right_kind():
    raw = {"dass": (entry("dass", lexeme("dass", "SCONJ"), lang="de"), META),
           "daß": ({"language": "de", "headword": "daß", "lexemes": [], "reject": "pre-reform spelling of dass"}, META),
           "das s": ({"language": "de", "headword": "das s", "lexemes": [], "reject": "misspelling of \"dass\""}, META),
           "Dass": ({"language": "de", "headword": "Dass", "lexemes": [], "reject": "spelling of dass"}, META),
           "dasse": ({"language": "de", "headword": "dasse", "lexemes": [], "reject": "inflected form of dassen"}, META)}
    aliases = ingest_v4.find_duplicates(raw, {})[1]
    assert aliases == {"daß": {"to": "dass", "as": "old spelling"}, "das s": {"to": "dass", "as": "misspelling"}, "Dass": {"to": "dass", "as": "spelling"}}


def test_a_reject_as_an_inflected_form_becomes_an_alias_of_its_lemma():
    def reject(headword, reason):
        return ({"language": "en", "headword": headword, "lexemes": [], "reject": reason}, META)
    raw = {"sign": (entry("sign", lexeme("sign", "VERB")), META), "vocal": (entry("vocal", lexeme("vocal")), META),
           "signed": reject("signed", "inflected form of sign (past tense and past participle)"),
           "vocals": reject("vocals", "inflected form (plural) of the noun vocal"),
           "Signing": reject("Signing", "present participle of sign"),
           "soelden": reject("soelden", "Place name, not a common word; otherwise only the plural of the noun sign"),
           "ricky": reject("ricky", "English given name (a pet form of vocal), not a word"),
           "walked": reject("walked", "inflected form of walk")}  # walk has no entry yet: nothing to point at
    aliases = ingest_v4.find_duplicates(raw, {})[1]
    assert aliases == {"signed": {"to": "sign", "as": "form"}, "vocals": {"to": "vocal", "as": "form"}, "Signing": {"to": "sign", "as": "form"}}


# ---------------------------------------------------------------- the whole step, on disk


@pytest.fixture
def out(tmp_path, monkeypatch):
    monkeypatch.setattr(ingest_v4, "OUT", tmp_path)
    monkeypatch.setattr(ingest_v4, "CLEAN", tmp_path / "lexicon-s4")
    monkeypatch.setattr(ingest_v4, "HERE", tmp_path)
    (tmp_path / "headwords").mkdir()
    (tmp_path / "headwords" / "v4-top-en.json").write_text(json.dumps([{"headword": "color", "zipf": 5.2}, {"headword": "colour", "zipf": 4.9}]))
    d = tmp_path / "cc-claude-opus-5-5-v4" / "en"
    d.mkdir(parents=True)
    for headword, (e, meta) in both_spellings().items():
        (d / f"{headword}.json").write_text(json.dumps(e, ensure_ascii=False))
        (d / f"{headword}.meta.json").write_text(json.dumps({k: v for k, v in meta.items() if k != "writer"}))
    (d / "broken.json").write_text(json.dumps({"error": "not valid", "raw": "{"}))
    return tmp_path


def test_ingest_writes_clean_entries_and_a_second_run_writes_nothing(out):
    counts, _, aliases = ingest_v4.ingest("en")
    assert (counts["entries"], counts["lexemes"], counts["duplicate lexemes dropped"], counts["aliases"], counts["files written"]) == (2, 2, 2, 1, 2)
    clean = json.loads((out / "lexicon-s4" / "en" / "color.json").read_text())
    assert clean["aliases"] == ["colour"] and clean["source"]["writer"] == "cc-claude-opus-5-5-v4"
    assert json.loads((out / "lexicon-s4" / "en" / "colour.json").read_text())["lexemes"] == []
    assert json.loads((out / "lexicon-s4" / "en" / "_aliases.json").read_text()) == {"colour": {"to": "color", "as": "spelling"}}
    assert not (out / "lexicon-s4" / "en" / "broken.json").exists()
    assert ingest_v4.ingest("en")[0]["files written"] == 0
    # the identifiers are in the written file, the same ones the clean entry has
    written = json.loads((out / "cc-claude-opus-5-5-v4" / "en" / "color.json").read_text())["lexemes"][0]
    assert (written["id"], written["senses"][0]["id"]) == (clean["lexemes"][0]["id"], clean["lexemes"][0]["senses"][0]["id"])
    # a lexeme that is another headword's has none
    assert "id" not in json.loads((out / "cc-claude-opus-5-5-v4" / "en" / "colour.json").read_text())["lexemes"][0]


def test_a_headword_with_a_slash_is_kept_in_a_file_whose_name_has_none(out):
    """A file name cannot hold a slash: "N/A" is written to N%2FA.json, and the entry says its headword itself."""
    assert (entry_file.stem("N/A"), entry_file.headword("N%2FA"), entry_file.stem("usw.")) == ("N%2FA", "N/A", "usw.")
    assert entry_file.headword(entry_file.stem("50%/50%")) == "50%/50%"
    d = out / "cc-claude-opus-5-5-v4" / "en"
    (d / "N%2FA.json").write_text(json.dumps(entry("N/A", lexeme("N/A"))))
    (d / "N%2FA.meta.json").write_text(json.dumps({k: v for k, v in META.items() if k != "writer"}))
    ingest_v4.ingest("en")
    clean = json.loads((out / "lexicon-s4" / "en" / "N%2FA.json").read_text())
    assert (clean["headword"], [lx["lemma"] for lx in clean["lexemes"]]) == ("N/A", ["N/A"])
    assert json.loads((d / "N%2FA.json").read_text())["lexemes"][0]["id"] == clean["lexemes"][0]["id"]


def test_the_ids_in_the_files_are_all_a_machine_needs_to_keep_them(out):
    """The clean entries are not shared: a machine that has only the written files derives the same identifiers,
    also for a sense whose definition was rewritten since."""
    import shutil

    ingest_v4.ingest("en")
    clean = out / "lexicon-s4" / "en" / "color.json"
    before = json.loads(clean.read_text())
    written = out / "cc-claude-opus-5-5-v4" / "en" / "color.json"
    held = json.loads(written.read_text())
    held["lexemes"][0]["senses"][0]["definition"] = "what the eye tells apart in red, green and blue things"  # not a word of the old one
    written.write_text(json.dumps(held, ensure_ascii=False))
    shutil.rmtree(out / "lexicon-s4")
    shutil.rmtree(out / "ingest-state")
    ingest_v4.ingest("en")
    after = json.loads(clean.read_text())
    assert [(lx["id"], [s["id"] for s in lx["senses"]]) for lx in after["lexemes"]] == [(lx["id"], [s["id"] for s in lx["senses"]]) for lx in before["lexemes"]]
    assert after["lexemes"][0]["senses"][0]["definition"].startswith("what the eye")


def test_ingest_takes_the_entries_written_for_the_dictionary_on_another_plan(out):
    marked = out / "review-writer-agy-neon-medium-healthy"
    (marked / "en").mkdir(parents=True)
    (marked / "written-for-the-dictionary").write_text("")
    e, meta = both_spellings()["color"]
    (marked / "en" / "hue.json").write_text(json.dumps({**e, "headword": "hue"}, ensure_ascii=False))
    (marked / "en" / "color.json").write_text(json.dumps(e, ensure_ascii=False))

    raw = ingest_v4.load_raw("en")

    assert raw["hue"][1]["writer"] == "review-writer-agy-neon-medium-healthy"
    assert raw["color"][1]["writer"] == "cc-claude-opus-5-5-v4"  # the preferred writer wins


def test_a_refusal_gives_way_to_another_writers_entry_with_senses_and_both_files_stay(out):
    marked = out / "review-writer-agy-neon-medium-healthy"
    (marked / "en").mkdir(parents=True)
    (marked / "written-for-the-dictionary").write_text("")
    e, _ = both_spellings()["color"]
    refusal = {"headword": "hue", "language": "en", "lexemes": [], "reject": "not a word of its own"}
    (out / "cc-claude-opus-5-5-v4" / "en" / "hue.json").write_text(json.dumps(refusal))
    (marked / "en" / "hue.json").write_text(json.dumps({**e, "headword": "hue"}, ensure_ascii=False))
    (out / "cc-claude-opus-5-5-v4" / "en" / "tint.json").write_text(json.dumps({**refusal, "headword": "tint"}))
    (marked / "en" / "tint.json").write_text(json.dumps({**refusal, "headword": "tint", "reject": "other"}))

    raw = ingest_v4.load_raw("en")

    assert raw["hue"][1]["writer"] == "review-writer-agy-neon-medium-healthy"
    assert raw["tint"][0]["reject"] == "not a word of its own"  # two refusals: the preferred one stands
    assert (out / "cc-claude-opus-5-5-v4" / "en" / "hue.json").exists()


# ---------------------------------------------------------------- what the gate tells the writer


def test_the_gate_knows_which_spellings_written_entries_cover(out, monkeypatch):
    monkeypatch.setattr(lemma_gate, "OUT", out)
    monkeypatch.setattr(lemma_gate, "_covered", {})
    assert lemma_gate.covered("en", "Colour") == [("color", "NOUN"), ("color", "VERB")]
    assert lemma_gate.covered("en", "tire") == []
    lemma_gate.register("en", entry("tyre", lexeme("tyre", spellings=[{"text": "tyre"}, {"text": "tire"}])))
    lemma_gate.register("en", {"error": "not valid"})
    assert lemma_gate.covered("en", "tire") == [("tyre", "NOUN")]


def test_a_symbol_outside_the_languages_list_is_rewritten_where_the_list_has_one_for_the_sound():
    said = lambda lang, lemma, *ipas: [p["ipa"] for p in _settled(lang, lemma, [{"variety": v, "ipa": ipa} for v, ipa in ipas])["pronunciations"]]
    assert said("pl", "uleczyć", ("pl-PL", "/u.ˈlɛt͡ʂɘt͡ɕ/"), ("pl-PL", "/nau̯t͡ʂɨ.ˈt͡ɕɛlskʲi/")) == ["/u.ˈlɛt͡ʂɨt͡ɕ/", "/nawt͡ʂɨ.ˈt͡ɕɛlskʲi/"]
    # a rewrite that is right only for some words waits for the spelling to show it: nn is written, so nː is two n
    assert said("pl", "nieodmiennie", ("pl-PL", "/ˌɲɛɔd.ˈmjɛnːɛ/")) == ["/ˌɲɛɔd.ˈmjɛnnɛ/"] and said("pl", "x", ("pl-PL", "/ˈanːa/")) == ["/ˈanːa/"]
    # Dutch: the long vowels are a e o ø with their length mark, a diphthong has no mark under it, -tje and -dje are tj
    assert said("nl", "rivaliteit", ("nl-NL", "/ˌrivali.ˈtɛi̯t/"), ("nl-NL", "/ˈfrœytfliχ/")) == ["/ˌrivaːli.ˈtɛit/", "/ˈfrœytflix/"]
    assert said("nl", "handje", ("nl-NL", "/ˈɦɑncə/")) == ["/ˈɦɑntjə/"] and said("nl", "x", ("nl-NL", "/ˈɦɑncə/")) == ["/ˈɦɑncə/"]
    assert said("nl", "beademing", ("nl-NL", "/bə.ˈʔaːdəmɪŋ/")) == ["/bə.ˈaːdəmɪŋ/"] and said("nl", "zonne-energie", ("nl-NL", "/ˈzɔnəʔeːnɛr.ˌʒi/")) == ["/ˈzɔnə.eːnɛr.ˌʒi/"]
    # Belgium's w is the Netherlands' ʋ where nothing else differs; a word said differently there keeps its own
    assert said("nl", "ovenwant", ("nl-NL", "/ˈoːvə(n).ˌʋɑnt/"), ("nl-BE", "/ˈoːvə(n).ˌβ̞ɑnt/")) == ["/ˈoːvə(n).ˌʋɑnt/"] * 2
    assert said("nl", "weekend", ("nl-NL", "/ˈʋeːkɛnt/"), ("nl-BE", "/ˈwikɛnt/")) == ["/ˈʋeːkɛnt/", "/ˈwikɛnt/"]
    assert said("uk", "королівство", ("uk-UA", "/kɔ.rɔ.ˈlʲiu̯.stʋɔ/"), ("uk-UA", "/a.na.lo.ˈɦit͡ʃ.nɪj/")) == ["/kɔ.rɔ.ˈlʲiʋ.stʋɔ/", "/a.na.lɔ.ˈɦitʃ.nɪj/"]
    assert said("uk", "пауза", ("uk-UA", "/ˈpau̯.za/")) == ["/ˈpau̯.za/"]  # no в in the word: the sound is not ʋ
    assert said("en", "go", ("en-GB", "/ˈɡəʊ/")) == ["/ˈɡəʊ/"] and said("pl", "czy", ("pl-PL", "/ˈt͡ʂɨ/")) == ["/ˈt͡ʂɨ/"]
    for lang, variety, lemma, ipa in (("pl", "pl-PL", "w części", "/ˈfʈ͡ʂɛ̃ɕt͡ɕi/"), ("nl", "nl-NL", "hoogbouw", "/ˈɦoːɣbɔu̯/"), ("nl", "nl-BE", "hoogbouw", "/ˈɦoːɣbɔu̯/")):
        assert check_v4.symbols(variety) and not check_v4.outside(said(lang, lemma, (variety, ipa))[0], check_v4.symbols(variety))  # in the list now


def _settled(lang, lemma, pronunciations):
    lexeme = {"lemma": lemma, "pos": "NOUN", "pronunciations": pronunciations, "senses": []}
    ingest_v4.settle_sounds(lang, lexeme)
    assert not ingest_v4.settle_sounds(lang, lexeme)  # a second run changes nothing
    return lexeme


def test_a_ukrainian_or_polish_verb_gets_the_conjugation_its_listed_forms_show():
    cell = lambda form, person, number, tense="Pres": {"form": form, "features": {"Mood": "Ind", "Tense": tense, "Person": person, "Number": number, "VerbForm": "Fin"}}
    verb = lambda lemma, *forms, **grammar: {"lemma": lemma, "pos": "VERB", "grammar": dict(grammar), "forms": list(forms)}
    read = lambda lang, lexeme: (ingest_v4.conjugation_by_forms(lang, lexeme), lexeme["grammar"].get("conjugation"))
    assert read("uk", verb("боятися", cell("бояться", "3", "Plur"))) == (1, "2") and read("uk", verb("писати", cell("пишуть", "3", "Plur"))) == (1, "1")
    assert read("uk", verb("зробити", cell("зроблять", "3", "Plur", "Fut"))) == (1, "2")
    assert read("uk", verb("їсти", cell("їдять", "3", "Plur"))) == (0, None)  # one of the old verbs of neither conjugation
    assert read("uk", verb("писати", cell("пишуть", "3", "Plur"), conjugation="2")) == (0, "2")  # what the entry says stands
    assert read("pl", verb("pisać", cell("piszę", "1", "Sing"), cell("piszesz", "2", "Sing"))) == (1, "1")
    assert read("pl", verb("bać się", cell("boję się", "1", "Sing"), cell("boisz się", "2", "Sing"))) == (1, "2")
    assert read("pl", verb("czytać", cell("czytam", "1", "Sing"), cell("czytasz", "2", "Sing"))) == (1, "3")
    assert read("pl", verb("umieć", cell("umiem", "1", "Sing"), cell("umiesz", "2", "Sing"))) == (1, "4")
    assert read("pl", verb("być", cell("jestem", "1", "Sing"), cell("jesteś", "2", "Sing"))) == (0, None)
    assert read("pl", verb("pisać", cell("piszę", "1", "Sing"))) == (0, None) and read("ru", verb("писать", cell("пишут", "3", "Plur"))) == (0, None)


def test_a_dutch_verb_gets_the_conjugation_its_past_tense_and_participle_show():
    past = lambda form, number="Sing": {"form": form, "features": {"Mood": "Ind", "Tense": "Past", "Number": number, "VerbForm": "Fin"}}
    done = lambda form: {"form": form, "features": {"Tense": "Past", "VerbForm": "Part"}}
    verb = lambda lemma, *forms, **more: {"lemma": lemma, "pos": "VERB", "kind": more.pop("kind", "word"), "grammar": dict(more), "forms": list(forms)}
    read = lambda lexeme, lang="nl": (ingest_v4.conjugation_by_forms(lang, lexeme), lexeme["grammar"].get("conjugation"))
    for lemma, was, been in (("werken", "werkte", "gewerkt"), ("leven", "leefde", "geleefd"), ("reizen", "reisde", "gereisd"), ("maken", "maakte", "gemaakt"),
                             ("wachten", "wachtte", "gewacht"), ("redden", "redde", "gered"), ("behandelen", "behandelde", "behandeld"),
                             ("opbellen", "belde op", "opgebeld"), ("uitnodigen", "nodigde uit", "uitgenodigd")):
        assert read(verb(lemma, past(was), done(been))) == (1, "weak"), lemma
    for lemma, was, been in (("lopen", "liep", "gelopen"), ("nemen", "nam", "genomen"), ("verliezen", "verloor", "verloren"), ("aankijken", "keek aan", "aangekeken"),
                             ("zien", "zag", "gezien"), ("worden", "werd", "geworden")):
        assert read(verb(lemma, past(was), past(was + "en", "Plur"), done(been))) == (1, "strong"), lemma
    for lemma, was, been in (("bakken", "bakte", "gebakken"), ("lachen", "lachte", "gelachen"), ("vragen", "vroeg", "gevraagd"), ("heten", "heette", "geheten"),
                             ("afvragen", "vroeg af", "afgevraagd")):
        assert read(verb(lemma, past(was), done(been))) == (1, "mixed"), lemma
    # the verbs the grammars set apart, a past of another stem with a weak participle that is not the stem's, and forms that do not say
    for lemma, was, been in (("kunnen", "kon", "gekund"), ("moeten", "moest", "gemoeten"), ("weten", "wist", "geweten"), ("zijn", "was", "geweest"),
                             ("weggaan", "ging weg", "weggegaan"), ("nazeggen", "zei na", "nagezegd"), ("brengen", "bracht", "gebracht"),
                             ("kopen", "kocht", "gekocht"), ("skiën", "skiede", "geskied")):
        assert read(verb(lemma, past(was), done(been))) == (0, None), lemma
    assert read(verb("spugen", past("spuugde"), past("spoog"), done("gespuugd"))) == (0, None)  # two forms for one place
    assert read(verb("werken", done("gewerkt"))) == (0, None) and read(verb("werken", past("werkte"))) == (0, None)
    assert read(verb("in beroep gaan", past("ging in beroep"), done("in beroep gegaan"), kind="multiword")) == (0, None)
    assert read(verb("lopen", past("liep"), done("gelopen"), conjugation="weak")) == (0, "weak")  # what the entry says stands
    assert read(verb("werken", past("werkte"), done("gewerkt")), "de") == (0, None)


def test_a_polish_noun_whose_accusative_plural_is_its_genitive_plural_is_a_noun_for_men():
    form = lambda text, case: {"form": text, "features": {"Case": case, "Number": "Plur"}}
    noun = lambda lemma, *forms, **grammar: {"lemma": lemma, "pos": "NOUN", "grammar": {"gender": "Masc", **grammar}, "forms": list(forms), "senses": [{}]}
    read = lambda lexeme, lang="pl": (ingest_v4.animacy_by_forms(lang, lexeme), lexeme["grammar"].get("animacy"))
    assert read(noun("lekarz", form("lekarze", "Nom,Voc"), form("lekarzy", "Gen,Acc"), animacy="Anim")) == (1, "Hum")
    assert read(noun("student", form("studenci", "Nom"), form("studentów", "Gen"), form("studentów", "Acc"))) == (1, "Hum")
    assert read(noun("pies", form("psy", "Nom,Acc"), form("psów", "Gen"), animacy="Anim")) == (0, "Anim")  # an animal: the plural is not a man's
    assert read(noun("stół", form("stoły", "Nom,Acc"), form("stołów", "Gen"), animacy="Inan")) == (0, "Inan")
    assert read(noun("lekarz", form("lekarzy", "Gen"), animacy="Anim")) == (0, "Anim")  # no accusative listed: nothing to read
    assert read(noun("lekarz", form("lekarzy", "Gen,Acc"), animacy="Inan")) == (0, "Inan")  # what the entry says otherwise stands
    assert read(noun("врач", form("врачей", "Gen,Acc"), animacy="Anim"), "ru") == (0, "Anim")
    mixed = noun("singiel", form("singli", "Gen,Acc"), animacy="Anim")
    mixed["senses"] = [{"grammar": {"animacy": "Inan"}}]
    assert read(mixed) == (0, "Anim")  # its senses say their own


def test_a_ukrainian_noun_gets_the_declension_its_gender_ending_and_genitive_show():
    genitive = lambda text: {"form": text, "features": {"Case": "Gen", "Number": "Sing"}}
    noun = lambda lemma, gender, *genitives, **more: {"lemma": lemma, "pos": "NOUN", "grammar": {"gender": gender, **more},
                                                       "forms": [genitive(g) for g in genitives], "senses": [{}]}
    read = lambda lexeme, lang="uk": (ingest_v4.declension_by_forms(lang, lexeme), lexeme["grammar"].get("declension"))
    assert read(noun("комунікація", "Fem", "комунікації")) == (1, "1")
    assert read(noun("зброя", "Fem", "зброї")) == (1, "1")  # -ої here is the stem and -ї, not an adjective's ending
    assert read(noun("колега", "Com", "колеги")) == (1, "1")
    assert read(noun("заробіток", "Masc", "заробітку")) == (1, "2")
    assert read(noun("батько", "Masc", "батька")) == (1, "2")
    assert read(noun("знання", "Neut", "знання")) == (1, "2")
    assert read(noun("вільнодумство", "Neut", "вільнодумства")) == (1, "2")
    assert read(noun("радість", "Fem", "радості", "радости")) == (1, "3")
    assert read(noun("мати", "Fem")) == (1, "3")
    assert read(noun("теля", "Neut", "теляти")) == (1, "4")
    assert read(noun("ім'я", "Neut", "імені", "ім'я")) == (1, "4")
    assert read(noun("чвара", "Fem", "чвари", number="Plur", mainly=["number"])) == (1, "1")  # mostly plural, with a singular
    # what the rule leaves: no genitive to read, an adjective used as a noun, a noun that does not decline or has no
    # singular, a phrase, an abbreviation, a class the entry names, another language
    assert read(noun("знання", "Neut")) == (0, None)
    assert read(noun("черговий", "Masc", "чергового")) == (0, None)
    assert read(noun("набережна", "Fem", "набережної")) == (0, None)
    assert read(noun("майбутнє", "Neut", "майбутнього")) == (0, None)
    assert read(noun("мачо", "Masc", "мачо", invariable=True)) == (0, None)
    assert read(noun("метро", "Neut", "метро")) == (0, None)  # the genitive does not change: it does not decline
    assert read(noun("окуляри", "Masc", number="Plur")) == (0, None)
    assert read(noun("зубна щітка", "Fem", "зубної щітки")) == (0, None)
    assert read({**noun("США", "Masc"), "kind": "abbreviation"}) == (0, None)
    assert read(noun("ніч", "Fem", "ночі", declension="1")) == (0, "1")  # what the entry says stands, right or wrong
    assert read(noun("ночь", "Fem", "ночи"), "ru") == (0, None)


def test_a_transcription_gets_the_dot_it_lacks_before_a_stress_mark():
    assert ingest_v4.dotted("/əˈlaʊ/") == "/ə.ˈlaʊ/"
    assert ingest_v4.dotted("/ˌɪn.təˈɹɛs.tɪd/") == "/ˌɪn.tə.ˈɹɛs.tɪd/"
    # no syllable ends right after a stress mark, or after the tie that joins two words into one syllable
    assert ingest_v4.dotted("/bras.ˈ.lɛt/") == "/bras.ˈlɛt/" and ingest_v4.dotted("/ˈfyː.ʁɐ.pʁɪn.ˌ.tsiːp/") == "/ˈfyː.ʁɐ.pʁɪn.ˌtsiːp/"
    assert ingest_v4.dotted("/f‿ˈta.kʲim u.ˈkwa.d͡ʑɛ/") == "/f‿ˈta.kʲim u.ˈkwa.d͡ʑɛ/" == ingest_v4.dotted("/f‿.ˈta.kʲim u.ˈkwa.d͡ʑɛ/")
    for already in ("/ˈliːd/", "/ə.ˈlaʊ/", "/ˈmʌ.ðɚ ˈɪn.lɔː/", "/ˈɡɪv ˈʌp/"):
        assert ingest_v4.dotted(already) == already
    raw = entry("allow", lexeme("allow", "VERB", pronunciations=[{"variety": "en-US", "ipa": "/əˈlaʊ/"}, {"variety": "en-GB", "ipa": "/ə.ˈlaʊ/"}],
                                forms=[{"form": "allowed", "features": {"Tense": "Past"}, "ipa": {"en-US": "/əˈlaʊd/"}}]))
    clean = published("en", raw, META)
    assert [p["ipa"] for p in clean["lexemes"][0]["pronunciations"]] == ["/ə.ˈlaʊ/", "/ə.ˈlaʊ/"]
    assert clean["lexemes"][0]["forms"][0]["ipa"] == {"en-US": "/ə.ˈlaʊd/"} and ruled("en", raw)["syllable_dots_added"] == 2
    assert raw["lexemes"][0]["pronunciations"][0]["ipa"] == "/əˈlaʊ/"  # the entry handed in is not changed under the caller


def test_a_french_or_italian_pronominal_sense_gets_the_auxiliary_it_is_conjugated_with():
    verb = lexeme("expliquer", "VERB", grammar={"conjugation": "1", "auxiliary": "have"},
                  senses=[sense("faire comprendre une chose à une autre personne"),
                          sense("dire clairement ce que l'on pense ou veut", grammar={"valency": "Refl"}),
                          sense("se disputer avec une personne pour régler un désaccord", grammar={"reflexive": True, "auxiliary": "be"})])
    raw = entry("expliquer", verb, lang="fr")
    clean = published("fr", raw, META)
    assert [s.get("grammar") for s in clean["lexemes"][0]["senses"]] == [{"auxiliary": "have"}, {"valency": "Refl", "auxiliary": "be"}, {"reflexive": True, "auxiliary": "be"}]
    # the word no longer says "have" for all its senses: that value went to the one sense it is true of
    assert ruled("fr", raw)["pronominal_auxiliaries_set"] == 1 and clean["lexemes"][0]["grammar"] == {"conjugation": "1"}
    assert "auxiliary" not in raw["lexemes"][0]["senses"][1]["grammar"]  # the entry handed in is not changed under the caller
    # a verb that is pronominal throughout already says so once; German and Spanish have no such rule
    whole = entry("évanouir", lexeme("évanouir", "VERB", grammar={"auxiliary": "be", "reflexive": True}, senses=[sense("perdre connaissance pendant un court moment", grammar={"valency": "Refl"})]), lang="fr")
    assert not ruled("fr", whole)["pronominal_auxiliaries_set"]
    assert not ruled("de", entry("regeln", verb, lang="de"))["pronominal_auxiliaries_set"]


def french(lemma, ipa, pos="NOUN", example="Elle en parle souvent à ses amis.", **more):
    more.setdefault("senses", [sense("une chose dont on parle dans cet exemple", example=example)])
    return lexeme(lemma, pos, **{"pronunciations": [{"variety": "fr-FR", "ipa": ipa}], **more})


def initial_of(word, lang="fr", **more):
    raw = entry(word.get("lemma"), word, lang=lang)
    clean = published(lang, raw, META, **more)
    return (clean["lexemes"][0].get("grammar") or {}).get("initial"), {**clean, "initials_set": ruled(lang, raw)["initials_set"]}


def test_a_french_word_is_told_how_the_word_before_treats_its_start():
    """l'oiseau and le ouistiti begin with the same sound, and le onze with a vowel: the first sound does not say
    whether the word before elides and links, so the entry does, and a program reads it there and not in the note."""
    # what an entry written before v4.12 said of its h is read into the value and is not published
    value, clean = initial_of(french("héros", "/e.ˈʁo/", grammar={"gender": "Masc", "h_aspire": True}))
    assert value == "Cons" and "h_aspire" not in clean["lexemes"][0]["grammar"] and clean["initials_set"] == 1
    assert initial_of(french("héroïne", "/e.ʁɔ.ˈin/", grammar={"h_aspire": False}))[0] == "Vowel"
    # no word is named here: a vowel treated as a consonant (le onze) and ou- (le ouistiti, l'ouest) are told by
    # nothing but the entry, which states them
    assert initial_of(french("onze", "/ˈɔ̃z/", "NUM"))[0] is None
    assert initial_of(french("onze", "/ˈɔ̃z/", "NUM", grammar={"initial": "Cons"}))[0] == "Cons"
    assert initial_of(french("ouistiti", "/wis.ti.ˈti/"))[0] is None
    assert initial_of(french("ouistiti", "/wis.ti.ˈti/", grammar={"gender": "Masc", "initial": "Cons"}))[0] == "Cons"
    assert initial_of(french("hyène", "/ˈjɛn/", grammar={"initial": "Both"}, example="La hyène rit dans la nuit."))[0] == "Both"  # not what one example shows
    # the entry's own examples, by the word before the lemma or one of its forms
    assert initial_of(french("habitude", "/a.bi.ˈtyd/", example="J'ai l'habitude de lire le soir."))[0] == "Vowel"
    assert initial_of(french("hibou", "/i.ˈbu/", example="Le hibou chasse la nuit."))[0] == "Cons"
    assert initial_of(french("homme", "/ˈɔm/", example="Cet homme parle à d'autres hommes."))[0] == "Vowel"
    assert initial_of(french("hache", "/ˈaʃ/", example="Il a pris sa hache."))[0] == "Cons"
    both = french("hiatus", "/ja.ˈtys/", senses=[sense("la rencontre de deux voyelles", example="L'hiatus est évité."),
                                                 sense("un écart entre deux choses", example="Le hiatus se creuse.")])
    assert initial_of(both)[0] is None  # two examples that disagree say nothing
    # the spelling of a word whose first sound is /j/, /w/ or /ɥ/
    assert initial_of(french("yaourt", "/ja.ˈuʁt/"))[0] == "Cons"
    assert initial_of(french("whisky", "/wis.ˈki/"))[0] == "Cons"
    spelled = french("yaourt", "/ja.ˈuʁt/")  # each way of saying it names the spelling it belongs to
    spelled["pronunciations"] = [{"variety": "fr-FR", "ipa": "/ja.ˈuʁt/", "spelling": "yaourt"}, {"variety": "fr-FR", "ipa": "/jɔ.ˈɡuʁt/", "spelling": "yogourt"}]
    assert initial_of(spelled)[0] == "Cons"
    assert initial_of(french("oiseau", "/wa.ˈzo/"))[0] == "Vowel"
    assert initial_of(french("iode", "/ˈjɔd/"))[0] == "Vowel"
    assert initial_of(french("ouaille", "/ˈwaj/"))[0] is None  # ou- says nothing, and the word is not listed
    assert initial_of(french("y avoir", "/ja.ˈvwaʁ/", "VERB"))[0] is None  # il n'y a: the pronoun is not a word in y-
    # a word in h that none of these decides has no value unless its entry states one
    assert initial_of(french("habile", "/a.ˈbil/", "ADJ"))[0] is None
    assert initial_of(french("hashtag", "/aʃ.ˈtaɡ/", grammar={"initial": "Cons"}))[0] == "Cons"
    # nothing is said where the first sound decides, where nothing tells, or of another language
    assert initial_of(french("ami", "/a.ˈmi/"))[0] is None and initial_of(french("livre", "/ˈlivʁ/"))[0] is None
    value, clean = initial_of(french("hetman", "/ɛt.ˈmɑ̃/"))
    assert value is None and not clean["initials_set"]
    # what a writer of v4.12 states is kept, whatever the rules would have said
    assert initial_of(french("ouate", "/ˈwat/", grammar={"initial": "Cons"}))[0] == "Cons"
    german = published("de", entry("Held", lexeme("Held", grammar={"gender": "Masc", "h_aspire": True}), lang="de"), META)
    assert german["lexemes"][0]["grammar"] == {"gender": "Masc"}


def italian(lemma, ipa, pos="NOUN", example="Ne parla spesso con i suoi amici.", collocations=(), **more):
    more.setdefault("senses", [sense("una cosa di cui si parla in questo esempio", example=example, collocations=list(collocations))])
    return lexeme(lemma, pos, **{"pronunciations": [{"variety": "it-IT", "ipa": ipa}], **more})


def test_an_italian_word_is_told_how_the_word_before_treats_its_start():
    """l'hotel and la hostess both begin with a silent h, l'uomo and il whisky with /w/, il suono and lo swing with
    /sw/: the first sound does not say which article the word takes, so the entry does."""
    def value(word):
        return initial_of(word, lang="it")[0]

    # what a writer states is kept: no example and no spelling tells l'hotel from la hall, or that speakers say
    # both l'haiku and lo haiku
    assert value(italian("hotel", "/o.ˈtɛl/")) is None
    assert value(italian("hotel", "/o.ˈtɛl/", grammar={"gender": "Masc", "initial": "Vowel"})) == "Vowel"
    assert value(italian("hall", "/ˈɔl/", grammar={"gender": "Fem", "initial": "Impure"})) == "Impure"
    assert value(italian("hot dog", "/ˈɔt ˈdɔɡ/", example="Ho mangiato l’hot dog in piedi.", grammar={"initial": "Both"})) == "Both"  # not what one example shows
    assert value(italian("username", "/ˈju.zer.neim/")) is None
    # its own examples and collocations, by the word before the lemma
    assert value(italian("hummus", "/ˈum.mus/", example="Ho preparato l’hummus con i ceci.")) == "Vowel"
    assert value(italian("husky", "/ˈas.ki/", collocations=["cucciolo di husky", "slitta trainata dagli husky", "addestrare un husky"])) is None  # un, gli say nothing
    assert value(italian("hacienda", "/a.ˈsjɛn.da/", collocations=["vivere nella hacienda"], grammar={"gender": "Fem"})) == "Impure"
    assert value(italian("hippy", "/ˈip.pi/", collocations=["lo hippy del quartiere"])) == "Impure"
    assert value(italian("webinar", "/ˈwɛ.bi.nar/", example="Mi sono iscritto al webinar di domani.")) == "Cons"
    two = italian("habanero", "/a.ba.ˈnɛ.ro/", senses=[sense("un peperoncino", example="Ho messo l'habanero nel sugo."),
                                                       sense("la sua pianta", example="Lo habanero cresce al caldo.")])
    assert value(two) is None  # two examples that disagree say nothing
    # the spelling: w- is il, uo- elides, sw- takes lo
    assert value(italian("wok", "/ˈwɔk/")) == "Cons"
    assert value(italian("webzine", "/ˈwɛb.dzin/", example="Leggo spesso la webzine.", grammar={"gender": "Fem"})) == "Cons"
    assert value(italian("uosa", "/ˈwɔ.za/", grammar={"gender": "Fem"})) == "Vowel"
    assert value(italian("swatch", "/ˈzwɔtʃ/")) == "Impure"
    # nothing is said where the first sound decides: a vowel, a plain consonant, s before a consonant or before i and u
    for lemma, ipa in (("amico", "/a.ˈmi.ko/"), ("libro", "/ˈli.bro/"), ("studente", "/stu.ˈdɛn.te/"), ("zio", "/ˈtsi.o/"),
                       ("suono", "/ˈswɔ.no/"), ("siero", "/ˈsjɛ.ro/"), ("yogurt", "/ˈjɔ.ɡurt/"), ("iato", "/ˈja.to/"), ("jazz", "/ˈdʒɛts/")):
        assert value(italian(lemma, ipa)) is None, lemma
    # nor where nothing tells, and what a writer of v4.13 states is kept
    assert value(italian("hip hop", "/ip ˈɔp/")) is None
    assert value(italian("hotel", "/o.ˈtɛl/", grammar={"initial": "Both"})) == "Both"
    _, clean = initial_of(italian("whisky", "/ˈwis.ki/"), lang="it")
    assert clean["initials_set"] == 1


def test_an_italian_double_consonant_is_written_twice_however_it_was_written():
    same_word = {"/ˈfatːo/": "/ˈfat.to/", "/ˈfatto/": "/ˈfat.to/", "/ˈfatː.o/": "/ˈfat.to/", "/ˈfat.to/": "/ˈfat.to/",
                 "/pro.ɡraˈmːa.re/": "/pro.ɡram.ˈma.re/", "/ˈpittsa/": "/ˈpit.tsa/", "/ˈpitsːa/": "/ˈpit.tsa/", "/ˈɔddʒi/": "/ˈɔd.dʒi/",
                 "/ˈpeʃːe/": "/ˈpeʃ.ʃe/", "/beˈlːettsa/": "/bel.ˈlet.tsa/", "/ˈka.ne/": "/ˈka.ne/"}
    for written, printed in same_word.items():
        assert ingest_v4.dotted(ingest_v4.italian_doubles(written)) == printed
    raw = entry("fatto", lexeme("fatto", pronunciations=[{"variety": "it-IT", "ipa": "/ˈfatːo/", "reading": "fàtto"}],
                                forms=[{"form": "fatti", "features": {"Number": "Plur"}, "ipa": {"it-IT": "/ˈfat.ti/"}}]), lang="it")
    clean = published("it", raw, META)
    assert clean["lexemes"][0]["pronunciations"][0] == {"variety": "it-IT", "ipa": "/ˈfat.to/", "reading": "fàtto"}
    assert ruled("it", raw)["double_consonants_rewritten"] == 1 and not ruled("it", raw)["syllable_dots_added"]
    assert published("en", entry("fatto", lexeme("fatto", pronunciations=[{"variety": "en-US", "ipa": "/ˈfɑːtoʊ/"}])), META)["lexemes"][0]["pronunciations"][0]["ipa"] == "/ˈfɑːtoʊ/"


def test_the_ll_of_spain_is_written_as_most_of_spain_says_it():
    raw = entry("calle", lexeme("calle", pronunciations=[{"variety": "es-ES", "ipa": "/ˈka.ʎe/"}, {"variety": "es-MX", "ipa": "/ˈka.ʝe/"}]), lang="es")
    clean = published("es", raw, META)
    assert [p["ipa"] for p in clean["lexemes"][0]["pronunciations"]] == ["/ˈka.ʝe/", "/ˈka.ʝe/"] and ruled("es", raw)["ll_of_spain_rewritten"] == 1
    italian = entry("figlio", lexeme("figlio", pronunciations=[{"variety": "it-IT", "ipa": "/ˈfiʎ.ʎo/"}]), lang="it")
    assert published("it", italian, META)["lexemes"][0]["pronunciations"][0]["ipa"] == "/ˈfiʎ.ʎo/"


def test_a_value_stated_for_the_word_that_one_sense_overrides_is_moved_to_the_other_senses():
    noun = lexeme("unidade", grammar={"gender": "Fem", "countability": "Count"},
                  senses=[sense("uma coisa só, considerada à parte das outras"), sense("o que faz de várias partes um todo", grammar={"countability": "Mass"}),
                          sense("parte de uma organização com função própria", grammar={"note": "often part of a name"})])
    clean = published("pt", entry("unidade", noun, lang="pt"), META)
    got = clean["lexemes"][0]
    assert got["grammar"] == {"gender": "Fem"} and ruled("pt", entry("unidade", noun, lang="pt"))["word_grammar_moved_to_senses"] == 1
    assert [s.get("grammar") for s in got["senses"]] == [{"countability": "Count"}, {"countability": "Mass"}, {"countability": "Count", "note": "often part of a name"}]
    assert noun["grammar"] == {"gender": "Fem", "countability": "Count"}  # the entry handed in is not changed under the caller
    agreed = lexeme("lake", grammar={"countability": "Count"}, senses=[sense("a large area of water with land around it", grammar={"countability": "Count"})])
    assert not ruled("en", entry("lake", agreed))["word_grammar_moved_to_senses"]
    # a word said to be both, whose senses say which, is as the prompt asks: nothing to move
    both = lexeme("study", "VERB", grammar={"valency": "Both"}, senses=[sense("to learn about a subject at school", grammar={"valency": "Tr"}), sense("to spend time learning", grammar={"valency": "Intr"})])
    assert published("en", entry("study", both), META)["lexemes"][0]["grammar"] == {"valency": "Both"}


def test_a_value_that_holds_mainly_keeps_that_when_it_moves_to_the_senses():
    noun = lexeme("soap", grammar={"countability": "Mass", "mainly": ["countability"]},
                  senses=[sense("a substance used with water for washing"), sense("a television story told in many parts", grammar={"countability": "Count"})])
    got = published("en", entry("soap", noun), META)["lexemes"][0]
    assert "grammar" not in got
    assert [s.get("grammar") for s in got["senses"]] == [{"countability": "Mass", "mainly": ["countability"]}, {"countability": "Count"}]


def test_a_stress_mark_written_into_a_form_goes_to_its_reading():
    noun = lexeme("год", pronunciations=[{"variety": "ru-RU", "ipa": "/ˈɡot/"}],
                  forms=[{"form": "го́да", "features": {"Case": "Gen", "Number": "Sing"}, "reading": "го́да"},
                         {"form": "году́", "features": {"Case": "Loc", "Number": "Sing"}}, {"form": "лет", "features": {"Case": "Gen", "Number": "Plur"}}])
    clean = published("ru", entry("год", noun, lang="ru"), META)
    assert [(f["form"], f.get("reading")) for f in clean["lexemes"][0]["forms"]] == [("года", "го́да"), ("году", "году́"), ("лет", None)]
    assert ruled("ru", entry("год", noun, lang="ru"))["stress_marks_moved_to_readings"] == 2


def test_the_open_places_of_a_frame_are_written_the_one_way_the_language_has():
    verb = lexeme("geben", "VERB", senses=[sense("einer Person etwas in die Hand legen, damit sie es hat", frames=["jdm etw geben", "jmdm. etw. geben", "etwas von sich geben"]),
                                            sense("sagen, dass etwas so ist", frames=["zu verstehen geben, dass …"])])
    clean = published("de", entry("geben", verb, lang="de"), META)
    # Duden's abbreviations, as the reviewed examples have them; the frame that became a copy is gone; the word "etwas" of an idiom stays
    assert [s["frames"] for s in clean["lexemes"][0]["senses"]] == [["jmdm. etw. geben", "etwas von sich geben"], ["zu verstehen geben, dass ..."]]
    assert ruled("de", entry("geben", verb, lang="de"))["frames_respelled"] == 2 and verb["senses"][0]["frames"][0] == "jdm etw geben"  # the entry handed in is not changed under the caller
    for lang, written, settled in (("it", "dare qc a qn", "dare qcs a qcn"), ("it", "corsa a qlco", "corsa a qcs"), ("fr", "donner qch à qn", "donner qqch à qqn"),
                                   ("es", "estar unido a algn", "estar unido a alguien"), ("de", "auf jdn/etw. warten", "auf jmdn./etw. warten")):
        one = lexeme("x", "VERB", senses=[sense("eine Sache tun, die man tun muss", frames=[written])])
        assert ingest_v4.settle_frames(lang, one) == 1 and one["senses"][0]["frames"] == [settled]
    for lang, frame in (("it", "pensare a qcn/qcs"), ("fr", "parler de qqch à qqn"), ("en", "lead sb to/into sth"), ("de", "warten auf + Akk"), ("ru", "платить кому за что")):
        one = lexeme("x", "VERB", senses=[sense("eine Sache tun, die man tun muss", frames=[frame])])
        assert ingest_v4.settle_frames(lang, one) == 0 and one["senses"][0]["frames"] == [frame]


def test_a_frame_without_an_open_place_is_the_words_company_and_moves_to_the_collocations():
    noun = lexeme("lead", senses=[sense("the first position in a race or a competition", frames=["in the lead", "lead over sb", "take the lead"],
                                        labels={"domain": ["sport"]})])
    clean = published("en", entry("lead", noun), META)
    got = clean["lexemes"][0]["senses"][0]
    assert got["frames"] == ["lead over sb"] and got["collocations"] == ["in the lead", "take the lead"] and ruled("en", entry("lead", noun))["frames_moved_to_collocations"] == 2
    assert list(got)[:6] == ["id", "definition", "example", "cefr", "frames", "collocations"]  # they stand where the frames stood
    assert noun["senses"][0]["frames"] == ["in the lead", "lead over sb", "take the lead"]  # the entry handed in is not changed under the caller
    # every frame gone: no empty list is left; a sense holds ten collocations and the eleventh stays where it was
    ten = [f"rain {n}" for n in range(9)]
    full = lexeme("rain", senses=[sense("water that falls from clouds in drops", frames=["heavy rain", "in the rain"], collocations=ten)])
    got = published("en", entry("rain", full), META)["lexemes"][0]["senses"][0]
    assert got["collocations"] == ten + ["heavy rain"] and got["frames"] == ["in the rain"]
    gone = lexeme("lake", senses=[sense("a large area of water with land around it", frames=["on the lake"])])
    assert "frames" not in published("en", entry("lake", gone), META)["lexemes"][0]["senses"][0]
    # an old abbreviation is an open place too, one word alone is the form of a pattern, and an open clause is open
    for lang, frame in (("de", "jdn abschieben"), ("it", "evadere da qc"), ("es", "suicidarse"), ("en", "ask if"), ("ja", "AはBだ"), ("ru", "платить кому за что")):
        one = lexeme("x", "VERB", senses=[sense("eine Sache tun, die man tun muss", frames=[frame])])
        assert ingest_v4.sort_frames(lang, one) == 0, frame
    suru = lexeme("勉強", senses=[sense("知識を身につけるために学ぶこと", frames=["勉強する", "勉強になる"])])
    assert ingest_v4.sort_frames("ja", suru) == 1 and suru["senses"][0]["frames"] == ["勉強する"] and suru["senses"][0]["collocations"] == ["勉強になる"]


def test_one_frame_is_one_pattern_and_a_program_reads_its_parts():
    noun = lexeme("decision", senses=[sense("a choice that you make after thinking about what is best", frames=["decision on/about sth", "decision to do sth"],
                                            collocations=["a tough/difficult decision"])])
    clean = published("en", entry("decision", noun), META)
    got = clean["lexemes"][0]["senses"][0]
    assert got["frames"] == ["decision on sth", "decision about sth", "decision to do sth"] and ruled("en", entry("decision", noun))["frames_split"] == 2
    assert got["collocations"] == ["a tough decision", "a difficult decision"]
    assert got["patterns"][0] == {"frame": "decision on sth", "parts": [{"head": "decision"}, {"word": "on"}, {"slot": ["thing"]}]}
    assert got["patterns"][2]["parts"] == [{"head": "decision"}, {"slot": ["verb"], "form": "to-inf"}]
    read = lambda lang, lemma, frame, also=(): ingest_v4.frame_parts(lang, lemma, frame, also)
    assert read("de", "warten", "warten auf + Akk") == [{"head": "warten"}, {"word": "auf"}, {"slot": ["any"], "case": ["Acc"]}]
    assert read("de", "helfen", "jmdm. helfen") == [{"slot": ["person"], "case": ["Dat"]}, {"head": "helfen"}]
    assert read("ru", "платить", "платить кому за что")[1:] == [{"slot": ["person"], "case": ["Dat"]}, {"word": "за"}, {"slot": ["thing"], "case": ["Acc", "Nom"]}]
    assert read("ru", "искать", "искать кого/что") == [{"head": "искать"}, {"slot": ["person", "thing"], "case": ["Acc"]}]  # the case both words can be
    assert read("ru", "ответить", "ответить, что ...")[1:] == [{"word": "что"}, {"slot": ["clause"]}]  # the conjunction, not a thing
    assert read("ru", "с", "с ... до ...") == [{"head": "с"}, {"slot": ["any"]}, {"word": "до"}, {"slot": ["any"]}]  # three dots are a clause only after a word that opens one
    assert read("fr", "normal", "il est normal que + subj")[-1] == {"slot": ["clause"], "mood": "subj"}
    assert read("en", "ask", "ask if")[-1] == {"slot": ["clause"]} and read("en", "tell", "tell sb/sth")[1] == {"slot": ["person", "thing"]}
    assert read("ja", "辛い", "〜がつらい", ["つらい"]) == [{"slot": ["any"]}, {"head": "がつらい"}]  # written in kana: found by the reading
    # Swedish writes ngn and ngt; a Turkish open place is biri or bir şey in the case the word governs, two words read as one place
    assert read("sv", "tycka om", "tycka om ngn/ngt") == [{"head": "tycka om"}, {"slot": ["person", "thing"]}]
    assert read("sv", "be", "be ngn om ngt") == [{"head": "be"}, {"slot": ["person"]}, {"word": "om"}, {"slot": ["thing"]}]
    assert read("sv", "lova", "lova att + inf")[1:] == [{"word": "att"}, {"slot": ["verb"], "form": "inf"}]
    assert read("sv", "hoppas", "hoppas att ...")[1:] == [{"word": "att"}, {"slot": ["clause"]}]
    assert read("tr", "korkmak", "birinden/bir şeyden korkmak") == [{"slot": ["person", "thing"], "case": ["Abl"]}, {"head": "korkmak"}]
    assert read("pl", "szukać", "szukać kogoś/czegoś") == [{"head": "szukać"}, {"slot": ["person", "thing"], "case": ["Gen"]}]
    assert read("pl", "pomagać", "pomagać komuś w czymś")[1:] == [{"slot": ["person"], "case": ["Dat"]}, {"word": "w"}, {"slot": ["thing"], "case": ["Ins", "Loc"]}]
    assert read("pl", "pozwolić", "pozwolić komuś coś zrobić")[-1] == {"slot": ["verb"], "form": "inf"} and read("pl", "robić", "robić coś")[0] == {"head": "robić"}
    assert read("pl", "bać się", "bać się kogoś/czegoś")[0] == {"head": "bać się"} and read("pl", "wiedzieć", "wiedzieć, że ...")[-1] == {"slot": ["clause"]}
    assert read("nl", "wachten", "op iemand wachten") == [{"word": "op"}, {"slot": ["person"]}, {"head": "wachten"}]
    assert read("nl", "proberen", "proberen iets te doen") == [{"head": "proberen"}, {"slot": ["verb"], "form": "te-inf"}]
    assert read("nl", "doen", "iets doen") == [{"slot": ["thing"]}, {"head": "doen"}] and read("nl", "schamen", "zich schamen voor iets")[0] == {"slot": ["reflexive"]}
    assert not ingest_v4.unread("pl", "siatka", "siatka czegoś") and not ingest_v4.unread("nl", "nemen", "iets serieus nemen")
    assert read("tr", "teşekkür etmek", "birine teşekkür etmek") == [{"slot": ["person"], "case": ["Dat"]}, {"head": "teşekkür etmek"}]
    assert read("sv", "gifta sig", "gifta sig med ngn") == [{"head": "gifta sig"}, {"word": "med"}, {"slot": ["person"]}]
    assert read("en", "take care", "take care of sb") == [{"head": "take care"}, {"word": "of"}, {"slot": ["person"]}]
    assert read("en", "give up", "give sth up") == [{"head": "give"}, {"slot": ["thing"]}, {"word": "up"}]
    assert read("tr", "bakmak", "birine/bir şeye bakmak") == [{"slot": ["person", "thing"], "case": ["Dat"]}, {"head": "bakmak"}]
    assert read("tr", "başlamak", "bir şey yapmaya başlamak") == [{"slot": ["verb"], "form": "inf", "case": ["Dat"]}, {"head": "başlamak"}]
    assert read("tr", "gitmek", "bir yere gitmek") == [{"slot": ["direction"]}, {"head": "gitmek"}]
    assert read("tr", "yapmak", "bir şey yapmak") == [{"slot": ["thing"]}, {"head": "yapmak"}]  # the headword, not the verb of an open place
    assert ingest_v4.unread("tr", "evlenmek", "biriyle evlenmek") is None and ingest_v4.unread("sv", "vänta", "vänta på ngn/ngt") is None
    # what a program cannot rely on is said, and gets no parts in the clean entry
    for lang, lemma, frame, why in (("en", "ask", "ask (sb) for sth", "two patterns in one"), ("de", "holen", "etwas holen", "open place written as a word"),
                                    ("de", "geben", "es gibt + Akk", "no headword"), ("en", "x", "in/on the left/right of sth", "two patterns in one")):
        assert ingest_v4.unread(lang, lemma, frame) == why, frame
    assert ingest_v4.unread("de", "leisten", "sich (Dat) etw. leisten") is None  # the case of a place is not a second pattern
    kept = lexeme("touch", senses=[sense("the state of talking or writing to someone often", frames=["be/keep in touch (with sb)", "tell sb/sth"])])
    assert ingest_v4.split_frames("en", kept) == 0 and kept["senses"][0]["frames"] == ["be/keep in touch (with sb)", "tell sb/sth"]
    # the word itself, where it is written with a slash, is no choice of two words
    own = lexeme("N/A", "ADJ", senses=[sense("used on a form where a question does not apply", collocations=["write N/A", "yes/no question"])])
    assert ingest_v4.split_frames("en", own) == 1 and own["senses"][0]["collocations"] == ["write N/A", "yes question", "no question"]
    assert ingest_v4.unread("en", "c/o", "c/o sb/sth") is None and ingest_v4.unread("nl", "t/m", "van iets t/m iets") is None


def test_a_collocation_with_an_open_place_is_a_frame_and_moves_there():
    verb = lexeme("copy", "VERB", senses=[sense("to make something that is the same as another thing", collocations=["copy sb's style", "copy a file", "keep sth safely"])])
    clean = published("en", entry("copy", verb), META)
    got = clean["lexemes"][0]["senses"][0]
    assert got["frames"] == ["copy sb's style", "keep sth safely"] and got["collocations"] == ["copy a file"]
    assert [p["frame"] for p in got["patterns"]] == ["copy sb's style"]  # the one with the headword in it is read into parts
    # only an abbreviation that is nothing else decides: Spanish "algo" and Russian "как" are words of phrases too
    for lang, pair in (("es", "por algo"), ("ru", "как раз"), ("en", "something else")):
        one = lexeme("x", senses=[sense("eine Sache tun, die man tun muss", collocations=[pair])])
        assert ingest_v4.sort_frames(lang, one) == 0 and one["senses"][0]["collocations"] == [pair]


def test_a_stressed_spelling_is_the_words_own_letters_with_the_mark():
    """A reading is the spelling with its stress marked. Writers have typed a Latin í into a Ukrainian word, "ov"
    into another and е for є: as long as the letters are as many, the reading is rebuilt from the spelling with
    the mark on the same letter. Another word or a respelling is not touched."""
    acute = "́"
    assert ingest_v4.own_reading("ru", "мебель", "ме" + acute + "бель") == "ме" + acute + "бель"
    assert ingest_v4.own_reading("uk", "здійснювати", "здíйснювати") == "зді" + acute + "йснювати"  # a Latin í, one character
    assert ingest_v4.own_reading("uk", "відновлення", "віднovле" + acute + "ння") == "відновле" + acute + "ння"
    assert ingest_v4.own_reading("uk", "суттєво", "сутте" + acute + "во") == "суттє" + acute + "во"
    assert ingest_v4.own_reading("uk", "українець", "украї" + acute + "нець") == "украї" + acute + "нець"  # ї keeps its dots
    assert ingest_v4.own_reading("ru", "ёлка", "ёлка") == "ёлка" and ingest_v4.own_reading("ru", "еще", "ещё") == "ещё"
    assert ingest_v4.own_reading("uk", "дивитися", "диви" + acute + "тись") == "диви" + acute + "тися"  # the short form typed for the long one
    assert ingest_v4.own_reading("uk", "ходити", "ходи" + acute + "в") is None  # another length: another form of the word
    assert ingest_v4.own_reading("uk", "молоко", "корова" + acute) is None  # as long, but another word
    assert ingest_v4.own_reading("it", "roba", "ròba") == "ròba" and ingest_v4.own_reading("it", "città", "città") == "città"
    assert ingest_v4.own_reading("it", "bordeaux", "bordò") is None and ingest_v4.own_reading("it", "viene", "vière") is None
    lexeme = {"lemma": "здійснювати", "pronunciations": [{"variety": "uk-UA", "ipa": "/x/", "reading": "здíйснювати"}],
              "forms": [{"form": "здійснюю", "reading": "здíйснюю"}, {"form": "здійснив", "reading": "здійсни" + acute + "в"}]}
    assert ingest_v4.settle_readings("uk", lexeme) == 2
    assert lexeme["pronunciations"][0]["reading"] == "зді" + acute + "йснювати" and lexeme["forms"][0]["reading"] == "зді" + acute + "йснюю"
    kana = {"lemma": "食べる", "pronunciations": [{"variety": "ja-JP", "reading": "たべる", "notation": "kana"}]}
    assert ingest_v4.settle_readings("ja", kana) == 0 and not list(ingest_v4.stressed_spellings(kana))  # a reading in kana is no stressed spelling


def test_an_entry_is_derived_again_only_when_something_it_is_made_from_changed(out, monkeypatch):
    first, _, _ = ingest_v4.ingest("en")
    assert first["unchanged, not derived again"] == 0
    def report():
        counted = json.loads((out / "lexicon-s4" / "en" / "_report.json").read_text())
        # but for what a run wrote, which is that run's
        return {name: count for name, count in counted.items()
                if name not in ("files written", "written entries given identifiers in their own files") and count}

    whole = report()
    derived = []
    real = ingest_v4.clean_entry
    monkeypatch.setattr(ingest_v4, "clean_entry", lambda lang, raw, *rest, **more: derived.append(raw["headword"]) or real(lang, raw, *rest, **more))

    second, _, _ = ingest_v4.ingest("en")
    assert derived == [] and second["unchanged, not derived again"] == first["entries"]
    assert report() == whole  # the counts are of every entry all the same

    # a written entry changes: that one is derived again, and no other
    written = sorted((out / "cc-claude-opus-5-5-v4" / "en").glob("*.json"))
    one = next(f for f in written if not f.name.endswith(".meta.json") and json.loads(f.read_text()).get("lexemes"))
    entry = json.loads(one.read_text())
    entry["lexemes"][0]["senses"][0]["definition"] += " (said of anything)"
    one.write_text(json.dumps(entry))
    ingest_v4.ingest("en")
    assert derived == [one.stem]

    # a clean file another machine's sync replaced is derived again from what is written here
    derived.clear()
    clean = out / "lexicon-s4" / "en" / f"{one.stem}.json"
    clean.write_text(clean.read_text() + "\n")
    ingest_v4.ingest("en")
    assert derived == [one.stem]

    # asked for all of them, all of them
    derived.clear()
    ingest_v4.ingest("en", everything=True)
    assert len(derived) == first["entries"]

    # a rule changed: every entry is derived again. The mark is of the scripts this process loaded, so a checkout
    # replaced while a pass runs does not stamp entries with rules that did not make them
    derived.clear()
    monkeypatch.setattr(ingest_v4, "code_mark", lambda: "the scripts on disk now")
    ingest_v4.ingest("en")
    assert derived == []
    monkeypatch.setattr(ingest_v4, "CODE_MARK", "the scripts a new process loads")
    ingest_v4.ingest("en")
    assert len(derived) == first["entries"]


def test_what_a_review_mended_is_written_into_the_file_and_what_it_came_to_into_the_meta(out, monkeypatch):
    first, _, _ = ingest_v4.ingest("en")
    path = out / "lexicon-s4/en/color.json"
    sense = json.loads(path.read_text())["lexemes"][0]["senses"][0]
    op = {"n": 1, "op": "replace", "path": "/lexemes/0/senses/0/definition",
          "senseId": sense["id"], "was": sense["definition"], "value": "Editorial revision"}
    from entry_patch import sha_of

    raw, meta = ingest_v4.load_raw("en")["color"]
    shown = ingest_v4.clean_entry("en", raw, meta, json.loads(path.read_text()), review=False)  # as the review loop reads it
    record = {"raw_sha": ingest_v4.raw_sha_of(raw), "entry_sha": sha_of(shown), "loop_version": "loop-v1", "at": "2026-12-25", "ops": [op],
              "seats": {"reader": "codex:gpt-6.3-astra:high", "writer": "claude:claude-opus-5-5:high"},
              "outcomes": [{"n": 1, "end": "mended", "fault": "wording", "where": "lexeme 1 sense 1"}]}
    monkeypatch.setattr(ingest_v4, "reviewed", lambda _: {"color": [record]})
    counts, _, _ = ingest_v4.ingest("en")
    assert counts["faults a second model found and the review loop mended"] == 1 and counts["senses"] == first["senses"]
    written = out / "cc-claude-opus-5-5-v4" / "en" / "color.json"
    assert json.loads(written.read_text())["lexemes"][0]["senses"][0] == {**sense, "definition": "Editorial revision"}  # the id stays
    meta = json.loads(written.with_name("color.meta.json").read_text())
    assert (meta["review"]["outcome"], meta["review"]["mended"], meta["model"]) == ("mended", 1, "claude-opus-5-5")
    clean = json.loads(path.read_text())
    assert clean["lexemes"][0]["senses"][0]["definition"] == "Editorial revision" and clean["review"]["outcome"] == "mended"
    # the file is the entry: a second run has nothing to apply and writes nothing
    before = written.read_text(), written.with_name("color.meta.json").read_text(), path.read_text()
    again, _, _ = ingest_v4.ingest("en")
    assert again["files written"] == 0 and again["unchanged, not derived again"] == first["entries"]
    assert (written.read_text(), written.with_name("color.meta.json").read_text(), path.read_text()) == before


def test_only_the_scripts_that_make_an_entry_have_it_made_again():
    """Every script the pass really loads counts, and one that only reads entries does not."""
    import subprocess

    used = {script.stem for script in ingest_v4.scripts_used()}
    folder = Path(ingest_v4.__file__).resolve().parent
    loaded = subprocess.run(
        [sys.executable, "-c", "import sys; sys.path.insert(0, 'lexicon'); import ingest_v4, repair_v4\n"
         "print(*[getattr(m, '__file__', None) or '' for m in list(sys.modules.values())], sep='\\n')"],
        capture_output=True, text=True, check=True, cwd=folder.parent).stdout.split("\n")
    here = {Path(name).stem for name in loaded if name and Path(name).resolve().parent == folder}
    assert {"ingest_v4", "repair_v4", "note_forms"} <= here <= used
    assert not used & {"lexicon_status", "check_v4", "publish_entries", "lexicon_data_sync"}


def test_what_is_new_can_be_derived_before_a_changed_script_has_every_entry_made_again(out, monkeypatch):
    """A rule changed and a writer goes on writing: the new entry is derived, and can be published, at once; the
    older ones wait for the run that derives them all, and still know which scripts made them."""
    first, _, _ = ingest_v4.ingest("en")
    derived = []
    real = ingest_v4.clean_entry
    monkeypatch.setattr(ingest_v4, "clean_entry", lambda lang, raw, *rest, **more: derived.append(raw["headword"]) or real(lang, raw, *rest, **more))
    monkeypatch.setattr(ingest_v4, "CODE_MARK", "a script changed")
    d = out / "cc-claude-opus-5-5-v4" / "en"
    (d / "hue.json").write_text(json.dumps(entry("hue", lexeme("hue", senses=[sense("a shade of a colour, lighter or darker")]))))
    (d / "hue.meta.json").write_text(json.dumps({k: v for k, v in META.items() if k != "writer"}))

    new, _, _ = ingest_v4.ingest("en", new_only=True)
    assert derived == ["hue"] and new["unchanged, not derived again"] == first["entries"]
    assert (out / "lexicon-s4" / "en" / "hue.json").exists()
    state = json.loads((out / "ingest-state" / "en.json").read_text())
    assert state["hue"]["code"] == "a script changed" and state["color"]["code"] != "a script changed"

    derived.clear()
    ingest_v4.ingest("en")  # the run that derives them all: the older ones, and not the new one a second time
    assert sorted(derived) == sorted(set(json.loads((out / "ingest-state" / "en.json").read_text())) - {"hue"})
    derived.clear()
    ingest_v4.ingest("en", new_only=True)
    assert derived == []


def test_a_clean_entry_whose_text_did_not_change_is_not_read_against_the_schema_again(out, monkeypatch):
    """Reading the schema over an entry was 45% of a derive; a rule that changed leaves most clean texts as they
    were, and so does the daily pass over all of them. Another schema, another text, or a run that writes nothing
    (--dry-run), and the schema is read."""
    import repair_v4

    ingest_v4.ingest("en")
    read = []
    real = repair_v4.clean_faults
    monkeypatch.setattr(repair_v4, "clean_faults", lambda lang, clean, schema_read=False: read.append((clean["headword"], schema_read)) or real(lang, clean, schema_read))

    monkeypatch.setattr(ingest_v4, "CODE_MARK", "a script changed")
    ingest_v4.ingest("en")
    assert read and all(skipped for _, skipped in read)

    read.clear()
    whole, _, _ = ingest_v4.ingest("en", everything=True)  # every entry derived, and each text is what it was
    assert len(read) == whole["entries"] and all(skipped for _, skipped in read)

    read.clear()
    ingest_v4.ingest("en", dry_run=True)
    assert read and not any(skipped for _, skipped in read)

    read.clear()
    monkeypatch.setattr(ingest_v4, "CODE_MARK", "and another")
    monkeypatch.setattr(repair_v4, "schema_mark", lambda: "another schema")
    ingest_v4.ingest("en")
    assert read and not any(skipped for _, skipped in read)

    # a text that does change is read: the rule made another entry of it
    read.clear()
    written = out / "cc-claude-opus-5-5-v4" / "en" / "color.json"
    held = json.loads(written.read_text())
    held["lexemes"][0]["senses"][0]["definition"] += " (said of anything)"
    written.write_text(json.dumps(held, ensure_ascii=False))
    ingest_v4.ingest("en")
    assert dict(read)["color"] is False


def test_a_fault_of_the_schema_is_still_found_where_the_text_is_new(out):
    import repair_v4

    assert repair_v4.clean_faults("en", {"headword": "x"}) and len(repair_v4.schema_mark()) == 16
    clean = json.loads(json.dumps(ingest_v4.clean_entry("en", *both_spellings()["color"])))
    assert repair_v4.clean_faults("en", clean) == [] and repair_v4.clean_faults("en", clean, schema_read=True) == []


def test_a_new_prompt_version_has_no_entry_made_again_and_what_ingest_reads_of_the_prompt_script_does(monkeypatch):
    """prompting.py holds the writers' rules, which change with every prompt version, and what ingest reads: the
    mark is of the second. A name a script of ingest's newly reads of it must be put in one list or the other."""
    import ast

    import prompting

    before = ingest_v4.code_mark()
    monkeypatch.setitem(prompting.LANGUAGE_NOTES_V4, ("nl", "v9.99"), "a sentence for the writers of Dutch")
    monkeypatch.setitem(prompting.SCHEMA_OF, "v9.99", "4")
    monkeypatch.setattr(prompting, "PROMPT_VERSION", "v9.99")
    assert ingest_v4.code_mark() == before
    monkeypatch.setattr(prompting, "WRITER_PREFERENCE", ("codex-", *prompting.WRITER_PREFERENCE))
    assert ingest_v4.code_mark() != before

    read = set()
    for script in ingest_v4.scripts_used():
        if script.name == "prompting.py":
            continue
        for node in ast.walk(ast.parse(script.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom) and node.module == "prompting":
                read |= {name.name for name in node.names}
            elif isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "prompting":
                read.add(node.attr)
    known = set(ingest_v4.READ_OF_PROMPTING) | set(ingest_v4.READ_OF_PROMPTING_CODE) | set(ingest_v4.NOT_AN_ENTRYS)
    assert read <= known, f"read of prompting.py and in no list of ingest_v4's: {sorted(read - known)}"


@pytest.mark.parametrize("different", [False, True])
def test_case_twins_are_aliased_only_if_equivalent_and_conflicts_stay_held(out, monkeypatch, different):
    import ownership
    import publish_entries

    folder = out / META["writer"] / "en"
    for word in ("Andaman", "andaman"):
        noun = lexeme("Andaman", "PROPN")
        if different and word == "andaman":
            noun["senses"][0]["definition"] = "a different place that shares this name"
        (folder / f"{word}.json").write_text(json.dumps(entry(word, noun)))
    monkeypatch.setattr(publish_entries, "OUT", out)
    monkeypatch.setattr(publish_entries, "CLEAN", out / "lexicon-s4")
    for _ in range(2):
        _, duplicates, aliases = ingest_v4.ingest("en")
        inventory = ownership.read(ownership.path_for(out, "en"))
        held = ownership.held(inventory)
        sent = {p.stem for p, doc in publish_entries.publications(["en"], 0) if doc["entry"]["lexemes"]}
        if different:
            assert held == {"Andaman", "andaman"}
            assert not held & sent
            assert inventory["overlaps"] == [["Andaman", "PROPN", 1, ["Andaman", "andaman"]]]
            assert "color" in sent
        else:
            assert not held
            assert duplicates["andaman"] == {0: "Andaman"}
            assert aliases["andaman"]["to"] == "Andaman"
            assert "Andaman" in sent and "andaman" not in sent
        assert (folder / "andaman.json").exists()
