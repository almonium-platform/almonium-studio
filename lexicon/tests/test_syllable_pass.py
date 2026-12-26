"""The pass that puts the syllable dots into the transcriptions written without them."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ingest_v4  # noqa: E402
import syllable_pass  # noqa: E402


def test_a_transcription_wants_dots_when_a_syllable_of_it_has_two_vowels():
    wants, whole = syllable_pass.wants, syllable_pass.whole
    assert wants("/alka.ˈlɔjdu/") and wants("/ˈaːlbɛs/") and wants("/aːn ˈdɪɣələ(n)/")
    assert not wants("/al.ka.lɔ.ˈi.du/") and whole("/al.ka.lɔ.ˈi.du/")
    assert not wants("/ˈɦɛin/") and whole("/ˌɣroː.tə ˈbeːr/")  # a diphthong is one vowel, and each word is counted by itself
    assert not wants("/ˈloː.pə(n)/") and whole("/ˈmɛl(ə)k/")  # a sound that may be left out makes no syllable
    assert whole("/v ɔ.ˈɡu.lɛ/") and not wants("/v/")  # a word without a vowel has nothing to divide
    assert not whole("/ˈstr.a.da/")  # a syllable without a vowel is not whole, and dots cannot mend it
    assert not wants(None)


def test_only_dots_can_come_in():
    accepts = syllable_pass.accepts
    assert accepts("/alka.ˈlɔjdu/", "/al.ka.ˈlɔj.du/")
    assert accepts("/aːn ˈdɪɣələ(n)/", "/aːn ˈdɪ.ɣə.lə(n)/") and accepts("/ˈmɑrktplaːts/", "/ˈmɑrkt.plaːts/")
    assert not accepts("/alka.ˈlɔjdu/", "/al.ka.lɔ.ˈi.du/")  # a sound changed and the stress moved: not this pass's to do
    assert not accepts("/alka.ˈlɔjdu/", "/al.ˈka.lɔj.du/")  # the stress mark moved
    assert not accepts("/alka.ˈlɔjdu/", "/al.kaˈlɔj.du/")  # a dot that was there is gone
    assert not accepts("/alka.ˈlɔjdu/", "/alka.ˈlɔj.du/")  # a boundary still left out
    assert not accepts("/alka.ˈlɔjdu/", "/alka.ˈlɔjdu/") and not accepts("/alka.ˈlɔjdu/", None)
    assert not accepts("/ˈat͡sɛ/", "/ˈat.͡sɛ/") and not accepts("/ˈaːla/", "/ˈa.ːla/")  # inside an affricate, before a length mark
    assert not accepts("/ˈala/", "/ˈ.a.la/") and not accepts("/ˈala/", "/.ˈa.la/") and not accepts("/ˈala/", "/ˈa.la./")
    assert not accepts("/ˈstrada/", "/ˈs.tra.da/")  # a syllable without a vowel


def test_how_many_syllables_is_a_judgement_where_two_vowel_letters_stand_together():
    judged, agree = syllable_pass.judged, syllable_pass.agree
    assert judged("/ˈaːibaːr/") and judged("/astɛ.ˈrɔit/") and judged("/ˈɦɛin/")
    assert not judged("/alka.ˈlɔjdu/") and not judged("/ˈmɔ̃ʂ/") and not judged("/ˈbeːr/")  # a length mark or a nasal is not a second vowel
    assert agree("/ˈaːi.baːr/", "/ˈaːi.baːr/") and not agree("/ˈaːi.baːr/", "/ˈaː.i.baːr/")
    assert agree("/mar.ˈkɕiz.mu/", "/mar.ˈkɕi.zmu/")  # where a consonant goes is not held against either
    assert not agree("/ˈaːi.baːr/", "/ˈaːj.baːr/") and not agree("/ˈaːi.baːr/", None)


def entry(word, ipa, forms=()):
    return {"headword": word, "lexemes": [{"lemma": word, "pos": "NOUN", "pronunciations": [{"variety": "pl-PL", "ipa": ipa}],
                                           "forms": [{"form": form, "features": {"Case": "Gen"}, "ipa": {"pl-PL": said}} for form, said in forms],
                                           "senses": [{"definition": "d", "example": "e", "cefr": "B1"}]}]}


def test_the_dots_are_written_into_every_place_that_has_the_transcription(tmp_path, monkeypatch):
    work, out = tmp_path / "work", tmp_path / "out"
    folder = out / "w-v4" / "pl"
    folder.mkdir(parents=True)
    monkeypatch.setattr(syllable_pass, "WORK", work)
    monkeypatch.setattr(syllable_pass, "OUT", out)
    monkeypatch.setattr(syllable_pass, "BATCH", 2)
    monkeypatch.setattr(ingest_v4, "dictionary_folders", lambda lang, base: [folder])
    monkeypatch.setattr(syllable_pass.in_place, "shaped", lambda lang, e: (e, {}))
    monkeypatch.setattr(syllable_pass.note_pass, "healthy", lambda lang, path, e: True)
    written = {"alkaloid": entry("alkaloid", "/al.ka.ˈlɔ.it/", [("alkaloidu", "/alka.ˈlɔjdu/")]), "asteroida": entry("asteroida", "/astɛ.ˈrɔida/"),
               "matka": entry("matka", "/ˈmatka/", [("matki", "/ˈmatki/")])}
    for word, e in written.items():
        (folder / f"{word}.json").write_text(json.dumps(e, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    monkeypatch.setattr(ingest_v4, "load_raw", lambda lang: {word: (e, {"writer": "w-v4"}) for word, e in written.items()})
    counts = syllable_pass.collect(["pl"])
    assert (counts["pl", "entries"], counts["pl", "to ask, each once"], counts["pl", "of them a judgement"]) == (3, 4, 1)  # alkaloid's own is whole
    batches = sorted((work / "batches").glob("*.json"))
    assert len(batches) == 2 and "1. alkaloidu  /alka.ˈlɔjdu/" in syllable_pass.question(json.loads(batches[0].read_text(encoding="utf-8")))
    dotted = {"/alka.ˈlɔjdu/": "/al.ka.ˈlɔj.du/", "/astɛ.ˈrɔida/": "/a.stɛ.ˈrɔi.da/", "/ˈmatka/": "/ˈmat.ka/", "/ˈmatki/": "/ˈmat.kʲi/"}  # the last changes a sound
    for kind in ("first", "second"):
        (work / kind).mkdir()
    for path in batches:
        items = json.loads(path.read_text(encoding="utf-8"))["items"]
        (work / "first" / path.name).write_text(json.dumps({"answer": {"items": [{"n": n, "ipa": dotted[i["ipa"]]} for n, i in enumerate(items, 1)]}}), encoding="utf-8")

    def result():
        return {word: [said for _, said in syllable_pass.said(json.loads((folder / f"{word}.json").read_text(encoding="utf-8")))] for word in written}
    counts = syllable_pass.apply(["pl"], dry_run=True)
    assert counts["files that would change"] == 2 and result()["matka"] == ["/ˈmatka/", "/ˈmatki/"]  # nothing written
    counts = syllable_pass.apply(["pl"])
    assert result() == {"alkaloid": ["/al.ka.ˈlɔ.it/", "/al.ka.ˈlɔj.du/"], "asteroida": ["/astɛ.ˈrɔida/"], "matka": ["/ˈmat.ka/", "/ˈmatki/"]}
    assert counts["a judgement the second model has not read yet"] == 1 and counts["transcriptions dotted"] == 2
    assert counts["refused: the answer is not the transcription with dots added, or leaves a syllable unmarked"] == 1
    # the second model has batches of its own, of the judgements only; it counts four syllables where the first counted three: asteroida stays
    (second,) = sorted((work / "batches-second").glob("*.json"))
    assert [i["word"] for i in json.loads(second.read_text(encoding="utf-8"))["items"]] == ["asteroida"]
    name, n = second.name, 1
    (work / "second" / name).write_text(json.dumps({"answer": {"items": [{"n": n, "ipa": "/a.stɛ.ˈrɔ.i.da/"}]}}), encoding="utf-8")
    assert syllable_pass.apply(["pl"])["the second model counts other syllables"] == 1 and result()["asteroida"] == ["/astɛ.ˈrɔida/"]
    (work / "second" / name).write_text(json.dumps({"answer": {"items": [{"n": n, "ipa": "/as.tɛ.ˈrɔi.da/"}]}}), encoding="utf-8")
    assert syllable_pass.apply(["pl"])["transcriptions dotted"] == 1 and result()["asteroida"] == ["/a.stɛ.ˈrɔi.da/"]  # the first model's dots
    assert syllable_pass.apply(["pl"])["files changed"] == 0  # once
    # a second round: what was asked is set aside, and only what is still without dots is collected
    written.update({word: json.loads((folder / f"{word}.json").read_text(encoding="utf-8")) for word in written})
    counts = syllable_pass.collect(["pl"])
    assert counts["pl", "to ask, each once"] == 1 and (work / "round-1" / "first").is_dir() and not (work / "first").exists()
    assert "matki" in syllable_pass.question(json.loads((work / "batches" / "pl-00000.json").read_text(encoding="utf-8")))
    assert syllable_pass.answers("first") == {}
