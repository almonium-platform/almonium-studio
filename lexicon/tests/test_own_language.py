"""The pass that says an entry's free text in the entry's own language: what it asks about, and what it writes."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import own_language  # noqa: E402


def entry(lang, lemma, pos, note=None, **more):
    lexeme = {"lemma": lemma, "pos": pos, "kind": "word", "grammar": {"note": note} if note else {},
              "pronunciations": [{"variety": {"de": "de-DE", "fr": "fr-FR", "es": "es-ES", "uk": "uk-UA"}[lang], "ipa": "/ˈa/"}],
              "senses": [{"definition": "eine Sache von irgendeiner Art", "example": "Das ist eine Sache dieser Art.", "cefr": "B1"}], **more}
    return {"language": lang, "headword": lemma, "lexemes": [lexeme]}


def test_a_piece_is_asked_about_unless_it_is_plainly_in_the_entrys_language():
    for lang, text in [("de", "usually after the verb it intensifies"), ("de", "plural also Patres, the Latin form"), ("de", "food"),
                       ("fr", "de becomes du or des before le or les: au contraire du voisin"), ("uk", "к alternates with ч in the future"),
                       ("es", "plurals faltones, faltonas"), ("de", "wind")]:
        assert not own_language.own(text, lang), text
    for lang, text in [("de", "nur in der Verbindung „vorstellig werden“"), ("fr", "se conjugue comme tenir"),
                       ("es", "misma forma para masculino y femenino"), ("uk", "стоїть після іменника: спідниця міні")]:
        assert own_language.own(text, lang), text


def test_every_piece_a_reader_is_shown_is_found_with_its_place():
    word = entry("de", "Graben", "NOUN", "often plural",
                 forms=[{"form": "Gräben", "features": {"Number": "Plur"}, "note": "after an article"}],
                 relations=[{"type": "confusable", "lemma": "Grab", "pos": "NOUN", "why": "der Graben (ditch) looks like das Grab (grave)"}])
    word["lexemes"][0]["pronunciations"][0]["context"] = "before a vowel sound"
    word["lexemes"][0]["senses"][0]["grammar"] = {"note": "only of water", "said_of": [{"role": "Subject", "words": ["a river"]}],
                                                  "beside": [{"side": "After", "words": ["um"]}]}
    found = {(kind, text): path for path, kind, about, text in own_language.pieces(word)}
    assert set(found) == {("note", "often plural"), ("note", "only of water"), ("said of", "a river"), ("form note", "after an article"),
                          ("context", "before a vowel sound"), ("why", "der Graben (ditch) looks like das Grab (grave)")}
    for path in found.values():
        assert isinstance(own_language.at(word, path), str)


def test_an_answer_that_loses_what_the_english_cites_or_stays_english_is_not_written():
    note = {"kind": "note", "text": "plural also Wässer, for kinds of water: Mineralwässer /ˈvɛsɐ/"}
    assert own_language.fault("de", note, "Plural auch Wässer, für Arten von Wasser: Mineralwässer /ˈvɛsɐ/") is None
    assert own_language.fault("de", note, "Plural auch Wasser, für Arten: Mineralwässer /ˈvɛsɐ/") == "drops what the English cites"
    assert own_language.fault("de", note, "Plural auch Wässer, für Arten: Mineralwässer /ˈvɛsər/") == "drops what the English cites"
    assert own_language.fault("de", note, "plural also Wässer, for kinds of water: Mineralwässer /ˈvɛsɐ/") == "still reads as English"
    assert own_language.fault("de", note, None) == "no answer"
    assert own_language.fault("de", {"kind": "context", "text": "before a vowel sound"}, "vor einem Vokal " + "sehr " * 20) == "longer than the schema allows"


def work(tmp_path, monkeypatch, lang, items, answers, verdicts):
    """A work folder with one batch, the first model's answers and the second model's verdicts; the written files under out/."""
    monkeypatch.setattr(own_language, "WORK", tmp_path / "work")
    monkeypatch.setattr(own_language, "OUT", tmp_path / "out")
    for folder in ("batches", "first", "second"):
        (tmp_path / "work" / folder).mkdir(parents=True)
    (tmp_path / "work" / "batches" / f"{lang}-0000.json").write_text(json.dumps({"lang": lang, "items": items}), encoding="utf-8")
    (tmp_path / "work" / "first" / f"{lang}-0000.json").write_text(
        json.dumps({"answer": {"items": [{"n": n, "text": text} for n, text in enumerate(answers, 1)]}}), encoding="utf-8")
    (tmp_path / "work" / "second" / f"{lang}-0000.json").write_text(
        json.dumps({"answer": {"items": [{"n": n, "ok": ok, "fault": None if ok else "says more"} for n, ok in enumerate(verdicts, 1)]}}), encoding="utf-8")


def written(tmp_path, lang, word):
    path = tmp_path / "out" / "w-v4" / lang / f"{word['headword']}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(word, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return path


def test_what_the_second_model_passes_is_written_into_every_entry_that_holds_the_piece(tmp_path, monkeypatch):
    monkeypatch.setattr(own_language.note_pass, "healthy", lambda lang, path, entry: True)
    first, second = entry("de", "Aa", "NOUN", "used by small children; often avoided today"), entry("de", "Pipi", "NOUN", "used by small children")
    other = entry("de", "Butte", "NOUN", "southern German form of Bütte")
    paths = [written(tmp_path, "de", word) for word in (first, second, other)]
    note = ["lexemes", 0, "grammar", "note"]
    items = [{"kind": "note", "lemma": "Pipi", "pos": "NOUN", "about": None, "text": "used by small children", "places": [["w-v4", "Pipi", note]]},
             {"kind": "note", "lemma": "Aa", "pos": "NOUN", "about": None, "text": "used by small children; often avoided today",
              "places": [["w-v4", "Aa", note]]},
             {"kind": "note", "lemma": "Butte", "pos": "NOUN", "about": None, "text": "southern German form of Bütte", "places": [["w-v4", "Butte", note]]}]
    work(tmp_path, monkeypatch, "de", items,
         ["von kleinen Kindern gebraucht", "von kleinen Kindern gebraucht ; heute oft vermieden", "süddeutsche Form von Bütte, sehr verbreitet"],
         [True, True, False])
    counts = own_language.apply()
    assert counts["pieces said in the entry's language"] == 2 and counts["the second model finds a fault"] == 1 and counts["files changed"] == 2
    notes = [json.loads(path.read_text(encoding="utf-8"))["lexemes"][0]["grammar"]["note"] for path in paths]
    assert notes == ["von kleinen Kindern gebraucht; heute oft vermieden", "von kleinen Kindern gebraucht", "southern German form of Bütte"]
    assert own_language.apply()["not in the entry any more"] == 2  # a second run finds nothing left to write


def test_a_refused_piece_is_asked_again_with_what_was_wrong(tmp_path, monkeypatch):
    note = ["lexemes", 0, "grammar", "note"]
    items = [{"kind": "note", "lemma": "Butte", "pos": "NOUN", "about": None, "text": "southern German form of Bütte", "places": [["w-v4", "Butte", note]]}]
    work(tmp_path, monkeypatch, "de", items, ["süddeutsche Form von Bütte, sehr verbreitet"], [False])
    tried = own_language.refused_before(tmp_path / "work")
    assert tried == {("de", "note", "southern German form of Bütte"): ("süddeutsche Form von Bütte, sehr verbreitet", "says more")}
    asked = own_language.shown({**items[0], "tried": "süddeutsche Form von Bütte, sehr verbreitet", "fault": "says more"}, 1)
    assert asked["tried"] == "süddeutsche Form von Bütte, sehr verbreitet" and asked["fault"] == "says more"
