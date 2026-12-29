"""The fill of a sense's translations: what code refuses, where an answer is written, and what is drawn."""
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ingest_v4  # noqa: E402
import note_pass  # noqa: E402
import repair_v4  # noqa: E402
import translation_pass  # noqa: E402

KNOW, MEET = "11111111-1111-5111-8111-111111111111", "22222222-2222-5222-8222-222222222222"


def entry():
    return {"language": "en", "headword": "know", "lexemes": [{
        "id": "00000000-0000-5000-8000-000000000000", "homograph": 1, "lemma": "know", "pos": "VERB", "kind": "word",
        "pronunciations": [{"variety": "en-US", "ipa": "/noʊ/"}],
        "senses": [{"id": KNOW, "definition": "to have information in your mind", "example": "I know the answer.", "cefr": "A1"},
                   {"id": MEET, "definition": "to be familiar with a person or a place", "example": "I know her well.", "cefr": "A2"},
                   {"definition": "a sense ingest has not seen yet", "example": "It has no identifier.", "cefr": "A1"}]}]}


def item(*senses, **more):
    lexeme = entry()["lexemes"][0]
    return {"lang": "en", "headword": "know", "lexeme": lexeme["id"], "lemma": "know", "pos": "VERB",
            "senses": [{key: sense[key] for key in ("id", "definition", "example", "cefr")} for sense in (senses or lexeme["senses"][:2])], **more}


def to(**given):
    """An answer's "to" for one sense: every language named, the ones not given empty."""
    return {reader: [{"t": t, "w": w, "n": ""} for t, w in given.get(reader, [])] for reader in translation_pass.READERS}


def test_a_translation_is_held_to_the_form_of_the_languages_own_entries():
    verb, out = item(), translation_pass.out_of_form
    # what is only another spelling of an open place is rewritten by code
    assert translation_pass.written_as("de", "von jdm. hören") == "von jmdm. hören"
    assert translation_pass.written_as("ru", "кому-л. нужно что-л.") == "кому нужно что"
    assert translation_pass.written_as("ru", "от … до") == "от ... до" and translation_pass.written_as("en", "tell smb sth.") == "tell sb sth"
    # what no entry may hold
    assert out("uk", verb, "(не перекладається)")[0] == out("ru", verb, "крестик (знак поцелуя)")[0] == "hard"
    assert out("es", verb, "el/la")[0] == out("pl", verb, "u kogoś/do kogoś")[0] == out("en", verb, "big; large")[0] == "hard"
    assert out("en", verb, "depend on sb/sth") is None and out("ru", verb, "искать кого/что") is None and out("pl", verb, "czekać na kogoś/coś") is None
    assert out("es", {**verb, "kind": "abbreviation"}, "C/") is None
    # one place stays one: its preposition said twice, a question after it, the kinds of word a place takes
    for reader, text in (("ru", "думать о ком/о чём"), ("en", "how are things with sb/sth?"), ("fr", "traiter qqn de + nom/adj"), ("de", "jmdn./etw. suchen")):
        assert out(reader, verb, text) is None, text
    assert out("ru", verb, "думать о ком/про что")[0] == out("fr", verb, "grand/gros")[0] == "hard"
    # what is asked about once more
    assert out("en", verb, "come with someone") == ("soft", "an open place written as a full word")
    assert out("de", verb, "bei jemandem sein")[0] == out("uk", verb, "комусь потрібно")[0] == "soft"
    assert out("pl", verb, "pochodzić z") == ("soft", "a preposition left hanging: its open place is not written")
    assert out("pl", verb, "pochodzić z czegoś") is None and out("en", {**verb, "pos": "ADP"}, "next to") is None and out("en", verb, "get up") is None
    assert out("en", {**verb, "pos": "ADJ"}, "big, large")[0] == "soft"
    # and what is in form: one word, a formula said as a sentence, a pattern with a clause, a gap, an interjection's comma
    for reader, text in (("de", "etwas"), ("en", "something"), ("fr", "quelque chose"), ("en", "how are you?"), ("pl", "wiedzieć, że ..."), ("ru", "от ... до ..."), ("en", "on one's own")):
        assert out(reader, verb, text) is None, text
    assert out("fr", {**verb, "pos": "INTJ"}, "non, merci") is None


def test_no_word_is_an_item_of_its_own_and_a_list_sent_back_takes_the_place_of_the_first():
    told = Counter()
    first = to(uk=[("(не перекладається)", "")], de=[("kommen von", ""), ("stammen", "")], pl=[("pochodzić z", "")], fr=[("venir", "")])
    assert translation_pass.read("en", item(), "uk", first["uk"]) == ([], [(0, "hard", "brackets: the text holds the word, phrase or pattern alone")])
    # before anything is sent back: what no entry may hold is left out, what may be right stays
    assert translation_pass.accepted("en", item(), first, told) == {"de": [{"text": "kommen von"}, {"text": "stammen"}], "pl": [{"text": "pochodzić z"}], "fr": [{"text": "venir"}]}
    assert told == {"translations left out: brackets: the text holds the word, phrase or pattern alone": 1}
    batch = {"lang": "en", "items": [item()]}
    faults = translation_pass.at_fault(batch, {"senses": [{"l": 1, "s": 1, "to": first}]})
    assert sorted(faults[(1, 1)]) == ["de", "pl", "uk"] and "fr" not in faults[(1, 1)]
    asked = translation_pass.mend_question(batch, {"senses": [{"l": 1, "s": 1, "to": first}]}, faults)
    assert '"fault": "a preposition left hanging: its open place is not written"' in asked and "venir" not in asked and "stammen" in asked
    # the second answer: a list in form takes the first's place; one that is still at fault in a way that may be right stands;
    # one left empty keeps the first
    second = {"uk": [{"t": "", "w": "", "n": "не перекладається"}], "de": [{"t": "kommen von + Dat", "w": "", "n": ""}, {"t": "stammen", "w": "", "n": ""}],
              "pl": [{"t": "pochodzić z", "w": "", "n": ""}], "fr": [{"t": "provenir", "w": "", "n": ""}]}
    found = translation_pass.accepted("en", item(), first, told := Counter(), second)
    assert found == {"de": [{"text": "kommen von + Dat"}, {"text": "stammen"}], "uk": [{"no_word": "не перекладається"}], "pl": [{"text": "pochodzić z"}], "fr": [{"text": "venir"}]}
    assert told == {"lists given again in form": 3} and translation_pass.takes(found)
    assert translation_pass.accepted("en", item(), first, None, {"de": []})["de"] == [{"text": "kommen von"}, {"text": "stammen"}]
    # a language may have a word and no word side by side, and one no_word at most
    both = translation_pass.read("es", item(), "de", [{"t": "zu", "w": "Richtung", "n": ""}, {"t": "", "w": "", "n": "Dativ, ohne Präposition"}, {"t": "", "w": "", "n": "noch einmal"}])
    assert both == ([{"text": "zu", "when": "Richtung"}, {"no_word": "Dativ, ohne Präposition"}], [])


def test_code_refuses_what_is_no_word_of_the_language_and_nothing_else():
    refused = translation_pass.refused
    assert refused("wissen", "de") is None and refused("знати", "uk") is None and refused("manquer à qqn", "fr") is None
    assert refused("велич\ufffdий", "uk") == "a broken character" and refused("", "de") == "empty" and refused("x" * 81, "de")
    assert refused("знати", "de") == "Cyrillic letters"
    assert refused("Loa loa", "ru") == "no Cyrillic letter" and refused("DVD", "ru", "DVD") is None
    assert refused("виткá рослина", "uk") and refused("ви́кликати", "uk")  # a Latin á, a stress mark
    assert refused("этот", "uk") == "a letter the language does not have" and refused("її", "ru") == "a letter the language does not have"
    assert refused("DVD-диск", "ru") is None
    assert refused("t", "ru") is None and refused("буква ñ", "ru") is None  # a letter of another alphabet is itself
    # a when may cite the word it is about and mark a stress; only a broken character is refused there
    assert refused("для «mieć na imię»") is None and refused("доконаний вид: ви́кликати") is None and refused("про\ufffd")


def test_an_answer_becomes_one_to_three_translations_a_language_each_once_and_never_the_words_own():
    told = Counter()
    found = translation_pass.accepted("en", item(), to(
        de=[("wissen", ""), (" Wissen ", ""), ("kennen", "von Personen")], en=[("know", "")], uk=[("знати", "про\ufffd"), ("знать", "")],
        pl=[("wiedzieć", ""), ("znać", ""), ("umieć", ""), ("potrafić", "")], ru=[("Loa loa", "")]), told)
    assert found == {"de": [{"text": "wissen"}, {"text": "kennen", "when": "von Personen"}], "uk": [{"text": "знати"}, {"text": "знать"}],
                     "pl": [{"text": "wiedzieć"}, {"text": "znać"}, {"text": "umieć"}]}
    assert told == {"translations left out: no Cyrillic letter": 1, "a when left off its translation": 1}
    assert translation_pass.takes(found) and not translation_pass.takes({})
    # an abbreviation or a name may stand as it is for a reader of Russian; any other word in Latin letters was not translated
    dvd = {"lemma": "DVD", "pos": "NOUN", "kind": "abbreviation"}
    assert translation_pass.accepted("en", dvd, to(ru=[("DVD", "")])) == {"ru": [{"text": "DVD"}]}
    assert translation_pass.accepted("en", {**dvd, "kind": "word"}, to(ru=[("DVD", "")])) == {}


def test_a_sense_takes_its_translations_by_its_identifier_while_it_has_none_and_says_what_was_shown():
    said = {(1, 1): to(de=[("wissen", "")]), (1, 2): to(de=[("kennen", "")])}
    told = Counter()
    new, given, texts = translation_pass.with_translations("en", entry(), [(1, item())], said, told)
    first, second, third = new["lexemes"][0]["senses"]
    assert (first["translations"], second["translations"], given, texts) == ({"de": [{"text": "wissen"}]}, {"de": [{"text": "kennen"}]}, 2, 2)
    assert "translations" not in third and not told
    # a second run gives nothing: both have translations now
    assert translation_pass.with_translations("en", new, [(1, item())], said, told := Counter()) is None
    assert told == {"senses left: translated already": 2}
    # a sense reworded since, one that is gone, one the answer skipped, and one whose answer holds nothing usable
    reworded = entry()
    reworded["lexemes"][0]["senses"][0]["definition"] = "to hold a fact in your mind"
    del reworded["lexemes"][0]["senses"][1]
    assert translation_pass.with_translations("en", reworded, [(1, item())], said, told := Counter()) is None
    assert told == {"senses left: reworded since it was asked about": 1, "senses left: the entry no longer has the sense": 1}
    assert translation_pass.with_translations("en", entry(), [(1, item())], {(1, 1): to(ru=[("know", "")])}, told := Counter()) is None
    assert told == {"translations left out: no Cyrillic letter": 1, "senses left: the answer gives nothing an entry can hold": 1,
                    "senses left: the answer has nothing for it": 1}


def folders(tmp_path, monkeypatch):
    out, work = tmp_path / "out", tmp_path / "work"
    folder = out / "writer-v4" / "en"
    folder.mkdir(parents=True)
    (folder / "know.json").write_text(json.dumps(entry()), encoding="utf-8")
    monkeypatch.setattr(ingest_v4, "OUT", out)
    monkeypatch.setattr(ingest_v4, "load_raw", lambda lang: {"know": (json.loads((folder / "know.json").read_text(encoding="utf-8")), {"writer": "writer-v4"})})
    monkeypatch.setattr(note_pass, "healthy", lambda lang, path, new: True)
    monkeypatch.setattr(translation_pass, "WORK", work)
    return folder / "know.json", work


def test_the_fill_draws_a_sense_once_and_again_only_when_it_was_reworded(tmp_path, monkeypatch, capsys):
    path, work = folders(tmp_path, monkeypatch)
    translation_pass.fill(["en"], ("A1", "A2", "B1"))
    assert [p.name for p in sorted((work / "batches").glob("*"))] == ["a1-en-00001.json"]
    batch = json.loads((work / "batches" / "a1-en-00001.json").read_text(encoding="utf-8"))
    (only,) = batch["items"]
    assert only["file"] == "writer-v4/en/know.json" and [s["id"] for s in only["senses"]] == [KNOW, MEET]  # not the sense without an identifier
    translation_pass.fill(["en"], ("A1", "A2", "B1"))
    assert len(list((work / "batches").glob("*"))) == 1
    changed = entry()
    changed["lexemes"][0]["senses"][1]["definition"] = "to have met someone before"
    path.write_text(json.dumps(changed), encoding="utf-8")
    translation_pass.fill(["en"], ("A1", "A2", "B1"))
    again = json.loads((work / "batches" / "a2-en-00001.json").read_text(encoding="utf-8"))
    assert [s["id"] for s in again["items"][0]["senses"]] == [MEET]
    # only the levels named, and a sense that has translations is never drawn
    monkeypatch.setattr(translation_pass, "WORK", tmp_path / "other")
    translation_pass.fill(["en"], ("A2",))
    assert [p.name for p in (tmp_path / "other" / "batches").glob("*")] == ["a2-en-00001.json"]
    changed["lexemes"][0]["senses"][1]["translations"] = {"de": [{"text": "kennen"}]}
    path.write_text(json.dumps(changed), encoding="utf-8")
    monkeypatch.setattr(translation_pass, "WORK", tmp_path / "third")
    translation_pass.fill(["en"], ("A2",))
    assert not list((tmp_path / "third" / "batches").glob("*"))


def test_an_answer_is_written_into_the_file_in_its_layout_and_not_into_one_the_repair_step_holds(tmp_path, monkeypatch):
    path, work = folders(tmp_path, monkeypatch)
    batch = {"lang": "en", "items": [item(file="writer-v4/en/know.json")]}
    answer = {"senses": [{"l": 1, "s": 1, "to": to(de=[("wissen", "")], uk=[("знати", "про факти")])}, {"l": 1, "s": 2, "to": to(de=[("kennen", "")])}]}
    assert translation_pass.put(batch, answer, dry_run=True)["files changed"] == 1 and json.loads(path.read_text(encoding="utf-8")) == entry()
    record = repair_v4.record_path(tmp_path / "out", "writer-v4", "en", "know")
    record.parent.mkdir(parents=True)
    record.write_text("{}", encoding="utf-8")
    assert translation_pass.put(batch, answer) == {"senses left: the repair step has a record of the file": 2}
    assert json.loads(path.read_text(encoding="utf-8")) == entry()
    record.unlink()
    # nor into a file another job wrote between the reading and the writing: the next run does
    real, calls = Path.read_text, []

    def changing(self, *args, **kwargs):
        calls.append(self)
        return real(self, *args, **kwargs) + (" " if len(calls) == 2 else "")
    monkeypatch.setattr(Path, "read_text", changing)
    assert translation_pass.put(batch, answer) == {"senses left: the file was written meanwhile": 2}
    monkeypatch.setattr(Path, "read_text", real)
    assert json.loads(path.read_text(encoding="utf-8")) == entry()
    assert translation_pass.put(batch, answer) == {"translations": 3, "senses given translations": 2, "files changed": 1}
    written = json.loads(path.read_text(encoding="utf-8"))
    assert written["lexemes"][0]["senses"][0] == {**entry()["lexemes"][0]["senses"][0], "translations": {"de": [{"text": "wissen"}], "uk": [{"text": "знати", "when": "про факти"}]}}
    assert path.read_text(encoding="utf-8") == json.dumps(written, ensure_ascii=False, indent=1) + "\n"
    assert translation_pass.put(batch, answer) == {"senses left: translated already": 2}
    # written again over what the pass wrote, where the answer reads otherwise now (a list was sent back)
    mend = {"senses": [{"l": 1, "s": 2, "to": to(de=[("jmdn. kennen", "")])}]}
    answer["senses"][1]["to"] = to(de=[("jemanden kennen", "")])
    assert translation_pass.put(batch, answer, mend=mend, again=True) == {"lists given again in form": 1, "translations": 1, "senses given translations": 1, "files changed": 1}
    assert json.loads(path.read_text(encoding="utf-8"))["lexemes"][0]["senses"][1]["translations"] == {"de": [{"text": "jmdn. kennen"}]}
    assert translation_pass.put(batch, answer, mend=mend, again=True) == {"lists given again in form": 1}
    answer["senses"][1]["to"] = to(de=[("kennen", "")])
    path.write_text(json.dumps(written), encoding="utf-8")
    # the trial's batches name no file: the one ingest chooses for the headword is written
    del written["lexemes"][0]["senses"][0]["translations"]
    path.write_text(json.dumps(written), encoding="utf-8")
    assert translation_pass.put({"lang": "en", "items": [item()]}, answer)["senses given translations"] == 1
    # and every answer of a writer at once
    (work / "batches").mkdir(parents=True)
    (work / "written" / "opus").mkdir(parents=True)
    (work / "batches" / "a1-en-00001.json").write_text(json.dumps(batch), encoding="utf-8")
    (work / "written" / "opus" / "a1-en-00001.json").write_text(json.dumps({"answer": answer}), encoding="utf-8")
    assert translation_pass.apply() == {"batches": 1, "senses left: translated already": 2}


def test_a_language_without_entries_is_read_by_its_own_rules():
    verb = {"lemma": "help", "pos": "VERB"}
    # Persian keeps its zero-width non-joiner and gets its own letters; nobody else may hold an invisible character
    assert translation_pass.refused("می\u200cشود", "fa") is None
    assert translation_pass.refused("می\u200cشود", "en") == "a broken character"
    assert translation_pass.refused("در فارسی نمی\u200cآید", read_by="fa") is None
    assert translation_pass.written_as("fa", "به كسي کمک کردن") == "به کسی کمک کردن"
    assert translation_pass.written_as("ar", "أجـاد شيئًا") == "أجاد شيئًا"
    # a word left in Latin letters for an Arabic reader was not translated, unless it is the name or abbreviation itself
    assert translation_pass.refused("help", "ar") == "no Arabic letter"
    assert translation_pass.refused("DVD", "ar", "DVD") is None
    # the open place, the hanging preposition and the two marks of a list, in each script
    assert translation_pass.out_of_form("ar", verb, "ساعد شخصًا") is None
    assert translation_pass.out_of_form("ar", verb, "اعتمد على") == ("soft", "a preposition left hanging: its open place is not written")
    assert translation_pass.out_of_form("ar", verb, "كبير، ضخم")[0] == "soft"
    assert translation_pass.out_of_form("ar", verb, "كبير؛ ضخم")[0] == "hard"
    assert translation_pass.out_of_form("ro", verb, "depinde de")[0] == "soft"
    assert translation_pass.out_of_form("ro", verb, "depinde de cineva/ceva") is None
    assert translation_pass.out_of_form("fa", verb, "منتظر کسی/چیزی بودن") is None
    assert translation_pass.out_of_form("tr", verb, "birine yardım etmek") is None


def test_every_language_translated_into_has_a_name_and_a_rule_for_open_places():
    for reader in (*translation_pass.READERS, *translation_pass.OTHER_READERS):
        assert translation_pass.NAME[reader] and translation_pass.places(reader)


def test_a_sense_that_has_translations_takes_only_the_languages_it_lacks():
    had = entry()
    had["lexemes"][0]["senses"][0]["translations"] = {"de": [{"text": "wissen"}], "nl": [{"text": "weten"}]}
    # an answer in a new language is added; what the sense has stands, whatever the answer says for it
    said = {(1, 1): to(de=[("kennen", "")], tr=[("bilmek", "")], fa=[("دانستن", "")])}
    new, given, texts = translation_pass.with_translations("en", had, [(1, item(had["lexemes"][0]["senses"][0]))], said, told := Counter())
    assert new["lexemes"][0]["senses"][0]["translations"] == {"de": [{"text": "wissen"}], "nl": [{"text": "weten"}], "tr": [{"text": "bilmek"}],
                                                              "fa": [{"text": "دانستن"}]}
    assert (given, texts, told) == (1, 2, {})
    assert translation_pass.with_translations("en", new, [(1, item(had["lexemes"][0]["senses"][0]))], said, told := Counter()) is None
    assert told == {"senses left: translated already": 1}
    # again: the answer in the place of what the pass wrote, and a language that left the list keeps what it has
    new, given, texts = translation_pass.with_translations("en", had, [(1, item(had["lexemes"][0]["senses"][0]))], said, again=True)
    assert new["lexemes"][0]["senses"][0]["translations"] == {"nl": [{"text": "weten"}], "de": [{"text": "kennen"}], "tr": [{"text": "bilmek"}],
                                                              "fa": [{"text": "دانستن"}]}


def test_the_fill_draws_the_senses_that_lack_a_language_once_and_asks_for_those_alone(tmp_path, monkeypatch, capsys):
    path, work = folders(tmp_path, monkeypatch)
    has = entry()
    every = {reader: [{"text": "x"}] for reader in translation_pass.READERS if reader != "en"}
    has["lexemes"][0]["senses"][0]["translations"] = {reader: lists for reader, lists in every.items() if reader not in ("tr", "fa")}
    has["lexemes"][0]["senses"][1]["translations"] = every
    path.write_text(json.dumps(has), encoding="utf-8")
    translation_pass.fill(["en"], more=True)
    assert [p.name for p in sorted((work / "batches").glob("*"))] == ["a1+-en-00001.json"]  # before a1-en-…: asked first
    batch = json.loads((work / "batches" / "a1+-en-00001.json").read_text(encoding="utf-8"))
    assert batch["to"] == ["tr", "fa"] and [s["id"] for s in batch["items"][0]["senses"]] == [KNOW]
    assert translation_pass.question(batch).startswith("The words are English (en). Translate every sense into: Turkish (tr), Persian (fa). Give these languages alone.")
    readers, shape = translation_pass.asked_of(batch)
    assert readers == ["tr", "fa"] and shape["properties"]["senses"]["items"]["properties"]["to"]["required"] == ["tr", "fa"]
    translation_pass.fill(["en"], more=True)
    assert len(list((work / "batches").glob("*"))) == 1
    # the fill of senses without translations does not draw it, and a batch without "to" asks for the whole list
    translation_pass.fill(["en"])
    assert len(list((work / "batches").glob("*"))) == 1
    assert translation_pass.asked_of({"lang": "en", "items": []}) == ([r for r in translation_pass.READERS if r != "en"], translation_pass.ANSWER)
