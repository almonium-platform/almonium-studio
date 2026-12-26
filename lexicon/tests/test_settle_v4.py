"""The second look at a fact the sources contradict: what is asked, what is kept of the answer, where it lands."""
import json
from collections import Counter
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import in_place  # noqa: E402
import ingest_v4  # noqa: E402
import settle_v4  # noqa: E402

TABLE = {"palabra": ({"Fem"}, [(set(), "/paˈlabɾa/", False), (set(), "[paˈla.β̞ɾa]", False)], {"palabras"}, {"the English Wiktionary"})}


def word(ipa="/ˈpa.la.bɾa/", gender="Fem"):
    return {"headword": "palabra", "lexemes": [{"lemma": "palabra", "pos": "NOUN", "grammar": {"gender": gender},
                                               "pronunciations": [{"variety": "es-ES", "ipa": ipa}],
                                               "senses": [{"definition": "sonido o grupo de sonidos con significado", "example": "e", "cefr": "A1"}]}]}


def test_one_question_to_a_transcription_and_one_to_a_gender():
    leads = settle_v4.leads_of("es", word(gender="Masc"), TABLE)
    assert [(lead["fact"], lead["was"]) for lead in leads] == [("gender", "Masc"), ("stressed syllable", "/ˈpa.la.bɾa/")]
    asked = settle_v4.question("es", "palabra", word(gender="Masc"), leads)
    assert "Word 1: palabra, NOUN; gender Masc" in asked and "1. Word 1, the gender. The entry has Masc." in asked
    assert "2. Word 1, the stressed syllable of the es-ES transcription. The entry has /ˈpa.la.bɾa/. The sources (the English Wiktionary) have /paˈlabɾa/" in asked
    assert settle_v4.leads_of("es", word("/pa.ˈla.bɾa/"), TABLE) == []  # nothing differs: nothing is asked, nothing paid


def test_a_change_stands_only_if_the_sources_then_agree():
    entry = word(gender="Masc")
    leads = settle_v4.leads_of("es", entry, TABLE)
    answer = {"decisions": [{"n": 1, "verdict": "change", "value": "Fem", "why": "la palabra"},
                            {"n": 2, "verdict": "change", "value": "/pa.la.ˈbɾa/", "why": "moved the wrong way"}]}
    gender, stress = settle_v4.decide("es", entry, leads, answer, TABLE)
    assert gender["verified"] is True and gender["now"] == "Fem" and gender["was"] == "Masc"
    assert stress["verified"] is False  # still not where the sources have it: on file as disputed, applied nowhere
    kept = settle_v4.decide("es", entry, leads, {"decisions": [{"n": 1, "verdict": "keep", "why": "both genders"}]}, TABLE)
    assert kept[0]["verdict"] == "keep" and "now" not in kept[0] and kept[1]["why"] == "no answer"
    assert entry["lexemes"][0]["grammar"]["gender"] == "Masc"  # deciding changes nothing


def test_a_decision_lands_only_where_the_entry_still_says_what_it_was_about(tmp_path, monkeypatch):
    change = {"fact": "sounds", "lexeme": 0, "variety": "es-ES", "was": "/ˈpa.la.bɾa/", "verdict": "change", "now": "/pa.ˈla.bɾa/", "verified": True}
    entry = word()
    assert ingest_v4.apply_decisions("es", entry, [change]) == 1 and entry["lexemes"][0]["pronunciations"][0]["ipa"] == "/pa.ˈla.bɾa/"
    rewritten = word("/pa.ˈla.βɾa/")  # the word was written again since: the old decision is about nothing
    assert ingest_v4.apply_decisions("es", rewritten, [change]) == 0 and rewritten["lexemes"][0]["pronunciations"][0]["ipa"] == "/pa.ˈla.βɾa/"
    monkeypatch.setattr(ingest_v4, "SETTLED", tmp_path)
    monkeypatch.setattr(ingest_v4, "_settled", {})
    (tmp_path / "es").mkdir()
    disputed = {**change, "variety": "es-MX", "now": "/pa.la.ˈbɾa/", "verified": False}
    (tmp_path / "es" / "palabra.abc.json").write_text(json.dumps({"headword": "palabra", "decisions": [change, disputed, {"fact": "gender", "lexeme": 0, "was": "Fem", "verdict": "keep"}]}))
    raw = {**word(), "language": "es"}
    # the verified decision goes into the word's own file (in_place.current, as ingest calls it); the disputed one
    # and the "keep" change nothing, and the step that derives the clean entry sets nothing by itself
    told = Counter()
    in_file = in_place.current("es", raw, decisions=ingest_v4.settled("es")["palabra"], told=told)
    assert in_file["lexemes"][0]["pronunciations"][0]["ipa"] == "/pa.ˈla.bɾa/" and told["facts_settled"] == 1
    assert in_place.current("es", in_file, decisions=ingest_v4.settled("es")["palabra"]) is None  # set once
    assert ingest_v4.clean_entry("es", json.loads(json.dumps(in_file)), {})["lexemes"][0]["pronunciations"][0]["ipa"] == "/pa.ˈla.bɾa/"
    assert ingest_v4.clean_entry("es", json.loads(json.dumps(raw)), {})["lexemes"][0]["pronunciations"][0]["ipa"] == "/ˈpa.la.bɾa/"
    assert ingest_v4.kept("es")["palabra"] == {("gender", 0, None, "Fem", 1)}


def test_a_second_accepted_plural_is_added_beside_the_first_and_a_later_answer_replaces_an_earlier(tmp_path, monkeypatch):
    entry = {"headword": "caméraman", "lexemes": [{"lemma": "caméraman", "pos": "NOUN", "forms": [{"form": "cameramen", "features": {"Number": "Plur"}}], "senses": []}]}
    added = {"fact": "plural", "lexeme": 0, "was": "cameramen", "verdict": "add", "now": "caméramans", "verified": True}
    assert ingest_v4.apply_decisions("fr", entry, [added]) == 1
    assert [f["form"] for f in entry["lexemes"][0]["forms"]] == ["cameramen", "caméramans"]
    assert ingest_v4.apply_decisions("fr", entry, [added]) == 0  # once
    assert "third answer" in settle_v4.system_prompt("fr", plural=True) and "third answer" not in settle_v4.system_prompt("fr")
    monkeypatch.setattr(ingest_v4, "SETTLED", tmp_path)
    monkeypatch.setattr(ingest_v4, "_settled", {})
    (tmp_path / "fr").mkdir()
    replaced = {**added, "verdict": "change"}
    (tmp_path / "fr" / "caméraman.aaa.json").write_text(json.dumps({"headword": "caméraman", "settle_version": "settle-v1", "decisions": [replaced]}))
    (tmp_path / "fr" / "caméraman.bbb.json").write_text(json.dumps({"headword": "caméraman", "settle_version": "settle-v2", "decisions": [added]}))
    assert ingest_v4.settled("fr")["caméraman"] == [added]


def test_of_two_answers_about_one_fact_the_one_made_against_more_sources_stands_whatever_the_files_are_called(tmp_path, monkeypatch):
    monkeypatch.setattr(ingest_v4, "SETTLED", tmp_path)
    (tmp_path / "pl").mkdir()
    fact = {"fact": "stressed syllable", "lexeme": 0, "variety": "pl-PL", "was": "/ˈtɛxɲikum/"}
    left = {**fact, "verdict": "keep", "sources": 1}
    changed = {**fact, "verdict": "change", "now": "/tɛx.ˈɲi.kum/", "sources": 2, "verified": True}
    record = {"headword": "technikum", "settle_version": "settle-v2"}
    for first, second in (("aaa", "zzz"), ("zzz", "aaa")):  # the later answer in the file read first, then in the one read last
        for path in (tmp_path / "pl").glob("*.json"):
            path.unlink()
        (tmp_path / "pl" / f"technikum.{first}.json").write_text(json.dumps({**record, "decisions": [left]}))  # a hand run, before "at" was written
        (tmp_path / "pl" / f"technikum.{second}.json").write_text(json.dumps({**record, "at": "2026-12-26T08:14:00Z", "decisions": [changed]}))
        monkeypatch.setattr(ingest_v4, "_settled", {})
        assert ingest_v4.settled("pl")["technikum"] == [changed]
    # with the same sources the later hour decides, and a later "keep" takes an earlier change back out
    (tmp_path / "pl" / "technikum.000.json").write_text(json.dumps({**record, "at": "2026-12-27T00:00:00Z", "decisions": [{**left, "sources": 2}]}))
    monkeypatch.setattr(ingest_v4, "_settled", {})
    assert "technikum" not in ingest_v4.settled("pl")


def test_the_same_entry_asks_the_same_question_in_every_run():
    """A question is paid for by its text. The sounds that differ are part of it, and were once picked from a set in
    whatever order the run happened to have: three questions were bought twice."""
    import subprocess
    code = ("import sys; sys.path.insert(0, 'lexicon'); import witness; "
            "print(witness.differences('pt', {'admiravew', 'admirabew'}, {'adʒimiravew', 'adʒmiravew', 'adimiravew'}))")
    seen = {subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env={"PYTHONHASHSEED": str(seed), "PATH": "/usr/bin:/bin"},
                           cwd=Path(__file__).resolve().parents[2]).stdout for seed in (1, 2, 3, 4, 5)}
    assert len(seen) == 1 and seen != {""}


def test_a_run_can_ask_about_the_stress_alone_and_then_holds_a_change_to_no_new_quarrel_about_a_sound(monkeypatch, tmp_path):
    """Polish, Dutch and Ukrainian, 26 December 2026: their sounds still differ from the sources in notation, so the
    first run asked about gender, plural and stress. A sound that differs is then no finding and no reason to
    dispute a change, but the change may not leave the sources with more to say against the sounds than before."""
    entry = word("/ˈpa.le.bɾa/")  # stressed on the first syllable, and with e where the source has a
    assert [lead["fact"] for lead in settle_v4.leads_of("es", entry, TABLE)] == ["transcription"]
    monkeypatch.setattr(settle_v4, "FACTS", {"gender", "plural", "stressed syllable"})
    leads = settle_v4.leads_of("es", entry, TABLE)
    assert [(lead["fact"], "  [" in lead["detail"]) for lead in leads] == [("stressed syllable", False)]
    moved, = settle_v4.decide("es", entry, leads, {"decisions": [{"n": 1, "verdict": "change", "value": "/pa.ˈle.bɾa/", "why": "llana"}]}, TABLE)
    assert moved["verified"] is True and moved["fact"] == "stressed syllable"
    nearer, = settle_v4.decide("es", entry, leads, {"decisions": [{"n": 1, "verdict": "change", "value": "/pa.ˈla.bɾa/", "why": "llana"}]}, TABLE)
    assert nearer["verified"] is True  # it changed a sound too, to the one the sources have
    other, = settle_v4.decide("es", entry, leads, {"decisions": [{"n": 1, "verdict": "change", "value": "/pa.ˈle.bɾo/", "why": "llana"}]}, TABLE)
    assert other["verified"] is False  # a second sound the sources do not have, which nobody asked about
    # German: the length mark goes with the stress, so a change that moves the stress moves it too, and stands
    german = {"Unteroffizier": (set(), [(set(), "[ˈʊntɐʔɔfiˌt͡siːɐ̯]", False)], set(), {"the English Wiktionary"})}
    officer = {"headword": "Unteroffizier", "lexemes": [{"lemma": "Unteroffizier", "pos": "NOUN", "pronunciations": [{"variety": "de-DE", "ipa": "/ˌʊn.tɐ.ɔ.fi.ˈtsiːɐ/"}],
                                                        "senses": [{"definition": "d", "example": "e", "cefr": "B2"}]}]}
    lead, = settle_v4.leads_of("de", officer, german)
    change = {"decisions": [{"n": 1, "verdict": "change", "value": "/ˈʊn.tɐ.ɔ.fi.ˌtsiːɐ/", "why": "Duden"}]}
    stands, = settle_v4.decide("de", officer, [lead], change, german)
    assert lead["fact"] == "stressed syllable" and stands["verified"] is True
    # one such change on file as disputed, by the rule of before, is held to today's once, without a question
    monkeypatch.setattr(ingest_v4, "SETTLED", tmp_path)
    monkeypatch.setattr(settle_v4, "raw_of", lambda lang, headword: (officer, {}))
    monkeypatch.setattr(ingest_v4, "clean_entry", lambda lang, entry, meta, duplicates=None: entry)
    (tmp_path / "de").mkdir()
    record = tmp_path / "de" / "Unteroffizier.abc.json"
    record.write_text(json.dumps({"headword": "Unteroffizier", "decisions": [{**stands, "verified": False}, {**stands, "now": "/ˌʊn.tɐ.ˈɔ.fi.tsiːɐ/", "verified": False}]}), encoding="utf-8")
    assert settle_v4.reverify("de", german) == 1
    first, second = json.loads(record.read_text(encoding="utf-8"))["decisions"]
    assert first["verified"] is True and first["verified_by_rule"] == settle_v4.RULE and second["verified"] is False  # the other is still where no source has it
    assert settle_v4.reverify("de", german) == 0  # once
    assert settle_v4.made_with("de") == settle_v4.made_with("de") and len(settle_v4.LEADS_MADE_BY) == 64
    assert settle_v4.leads_of("es", word("/pa.ˈle.bɾa/"), TABLE) == []  # the sounds alone are not asked about
    monkeypatch.setattr(settle_v4, "FACTS", {"gender"})
    assert [lead["fact"] for lead in settle_v4.leads_of("es", word("/ˈpa.le.bɾa/", gender="Masc"), TABLE)] == ["gender"]


def test_a_fact_decided_once_is_not_asked_about_again_until_another_dictionary_contradicts_it_too():
    lead = settle_v4.leads_of("es", word(gender="Masc"), TABLE)[0]
    kept = {"fact": "gender", "lexeme": 0, "variety": None, "was": "Masc", "verdict": "keep", "sources": 1}
    assert settle_v4.still_open([lead], [kept]) == []  # however the question would be worded today
    assert settle_v4.still_open([lead], [{**kept, "was": "Neut"}]) == [lead]  # the entry says something else now
    assert settle_v4.still_open([{**lead, "sources": 2}], [kept]) == [{**lead, "sources": 2}]  # new evidence: asked once more
    stress = {"fact": "stressed syllable", "lexeme": 0, "variety": "es-ES", "was": "/ˈpa.la.bɾa/", "sources": 1}
    whole = {**stress, "fact": "transcription"}
    assert settle_v4.still_open([stress], [{**stress, "fact": "sounds", "verdict": "keep"}]) == []  # the whole transcription was asked about
    assert settle_v4.still_open([whole], [{**stress, "verdict": "keep"}]) == [whole]  # the stress alone said nothing of the sounds


def test_a_decision_about_a_transcription_stands_when_the_transcription_has_its_syllable_dots_since():
    kept = {"fact": "stressed syllable", "lexeme": 0, "variety": "pl-PL", "was": "/abdɨ.ˈkat͡sja/", "verdict": "keep", "sources": 1}
    lead = {"fact": "stressed syllable", "lexeme": 0, "variety": "pl-PL", "was": "/ab.dɨ.ˈka.t͡sja/", "sources": 1}
    assert settle_v4.answers(kept, lead) and settle_v4.still_open([lead], [kept]) == []
    assert not settle_v4.answers(kept, {**lead, "was": "/ab.ˈdɨ.ka.t͡sja/"})  # another stress is another value
    assert not settle_v4.answers({**kept, "fact": "plural", "was": "a.b"}, {**lead, "fact": "plural", "was": "ab"})  # only of a transcription


def test_a_form_spelt_as_the_word_is_transcribed_as_the_word_is_after_a_change():
    forms = lambda: [{"form": "technikum", "features": {"Number": "Sing"}, "ipa": {"pl-PL": "/ˈtɛxɲikum/"}},  # noqa: E731
                     {"form": "technika", "features": {"Number": "Plur"}, "ipa": {"pl-PL": "/ˈtɛxɲika/"}}]
    changed = {"fact": "stressed syllable", "lexeme": 0, "variety": "pl-PL", "was": "/ˈtɛxɲikum/", "verdict": "change", "now": "/tɛx.ˈɲi.kum/", "verified": True}
    for said in ("/ˈtɛxɲikum/", "/tɛx.ˈɲi.kum/"):  # the word's own line still as it was, and corrected by an earlier run
        entry = {"headword": "technikum", "lexemes": [{"lemma": "technikum", "pos": "NOUN", "pronunciations": [{"variety": "pl-PL", "ipa": said}],
                                                      "forms": forms(), "senses": []}]}
        assert ingest_v4.apply_decisions("pl", entry, [changed]) == (2 if said == changed["was"] else 1)
        lexeme = entry["lexemes"][0]
        assert lexeme["pronunciations"][0]["ipa"] == "/tɛx.ˈɲi.kum/"
        assert [f["ipa"]["pl-PL"] for f in lexeme["forms"]] == ["/tɛx.ˈɲi.kum/", "/ˈtɛxɲika/"]  # another spelling is another transcription
        assert ingest_v4.apply_decisions("pl", entry, [changed]) == 0  # once


def test_a_form_transcribed_as_the_word_was_is_carried_to_the_words_new_stress_or_left_alone():
    carried = settle_v4.carried
    assert carried("/ˈal.ɡə.maɪn.haɪt/", "/al.ɡə.ˈmaɪn.haɪt/", "/ˈal.ɡə.maɪn.haɪ.tən/") == "/al.ɡə.ˈmaɪn.haɪ.tən/"  # the ending has its own syllable
    assert carried("/a.tseːt.al.de.ˈhyːt/", "/a.ˈtseːt.al.de.ˌhyːt/", "/a.tseːt.al.de.ˈhyː.də/") == "/a.ˈtseːt.al.de.ˌhyː.də/"  # the word's last sound is another in the form
    assert carried("/kə.ˈlɛn.dʒɪn/", "/ˈkæl.ən.dʒɪn/", "/kə.ˈlɛn.dʒɪnz/") == "/ˈkæl.ən.dʒɪnz/"  # the word's sounds changed too
    assert carried("/ˈpɔ.ni/", "/pɔ.ˈniː/", "/ˈpɔ.nis/") == "/pɔ.ˈniːs/"  # also at its end
    assert carried("/a.ˈmuɲit͡sja/", "/a.mu.ˈɲi.t͡sja/", "/a.ˈmuɲit͡sji/") == "/a.mu.ˈɲi.t͡sji/"  # the word's syllables, where the form had none
    assert carried("/vʲid.ˈnɔ.ʋɪ.tɪ/", "/vʲid.nɔ.ˈʋɪ.tɪ/", "/vʲid.ˈnɔ.ʋɪʃ/") == "/vʲid.nɔ.ˈʋɪʃ/"  # no syllable where the form has none
    assert carried("/bi.ˈvɑk/", "/ˈbi.vɑk/", "/bi.ˈvɑkə(n)/") == "/ˈbi.vɑkə(n)/"
    assert carried("/ʋɪ.pɛ.ˈrɛ.dʒɛ.nʲːa/", "/ˈʋɪ.pɛ.rɛ.dʒɛ.nʲːa/", "/ʋɪ.pɛ.ˈrɛ.dʒɛnʲ/") == "/ˈʋɪ.pɛ.rɛ.dʒɛnʲ/"  # no syllable without a vowel
    assert carried("/ˈmɔʎ.ʎe/", "/ˈmoʎ.ʎe/", "/ˈmɔʎ.ʎi/") == "/ˈmoʎ.ʎi/"  # a sound alone
    assert carried("/di.ʁɛk.ˈtoːɐ/", "/di.ˈʁɛk.toːɐ/", "/di.ʁɛk.ˈtoː.ʁən/") == "/di.ˈʁɛk.toː.ʁən/"  # worked out all the same: whether Direktoren is said so is asked
    for was, now, form in (("/ɪn.hi.ˈbiː.toːɐ/", "/ɪn.ˈhiː.bi.toːɐ/", "/ɪn.hi.bi.ˈtoː.ʁən/"),  # the form was stressed elsewhere than the word
                           ("/ɦɛr.ˈɪnvuːrə(n)/", "/ˈɦɛr.ɪn.ˌvuː.rə(n)/", "/ɦɛr.ˈɪnɣəvuːrt/"),  # it parts from the word in the middle
                           ("/ˈtaː.lɪp/", "/ta.ˈliːp/", "/ˈtaː.li.baːn/"),  # the change reaches into the part where the form is not the word
                           ("/ˈpax.ʋa/", "/pax.ˈʋa/", "/ˈpaxʋ/"),  # the stressed syllable is not in the form
                           ("/kɔ.ˈmi.rɛtsʲ/", "/kɔ.mi.ˈrɛtsʲ/", "/kɔ.ˈmir.tsʲi/"),  # nor is its vowel
                           ("/ˈpa.la.bɾa/", "/ˈpa.la.bɾa/", "/ˈpa.la.bɾas/"),  # nothing changed
                           ("/ˈpa.la.bɾa/", "/pa.ˈla.bɾa/", "/ˈpa.la.bɾas/ ~ /pa.la.ˈbɾas/")):
        assert carried(was, now, form) is None, form


def general():
    """Allgemeinheit as it is in its file once its own transcription has been corrected: the plural still as the word was."""
    return {"headword": "Allgemeinheit", "lexemes": [{"lemma": "Allgemeinheit", "pos": "NOUN", "grammar": {"gender": "Fem"},
                                                     "pronunciations": [{"variety": "de-DE", "ipa": "/al.ɡə.ˈmaɪn.haɪt/"}],
                                                     "forms": [{"form": "Allgemeinheiten", "features": {"Number": "Plur"}, "ipa": {"de-DE": "/ˈal.ɡə.maɪn.haɪ.tən/"}},
                                                               {"form": "Allgemeinheit", "features": {"Case": "Gen"}, "ipa": {"de-DE": "/al.ɡə.ˈmaɪn.haɪt/"}}],
                                                     "senses": [{"definition": "alle", "example": "e", "cefr": "B2"}]}]}


def test_a_form_the_corrected_word_left_behind_is_asked_about_and_only_the_carried_transcription_can_be_put_in(monkeypatch):
    changed = {"fact": "stressed syllable", "lexeme": 0, "variety": "de-DE", "was": "/ˈal.ɡə.maɪn.haɪt/", "verdict": "change", "now": "/al.ɡə.ˈmaɪn.haɪt/", "verified": True}
    monkeypatch.setattr(ingest_v4, "_settled", {"de": {"Allgemeinheit": [changed]}})
    entry = general()
    lead, = settle_v4.leads_of("de", entry, {})
    assert (lead["fact"], lead["was"], lead["proposal"], lead["form"]) == ("transcription of a form", "/ˈal.ɡə.maɪn.haɪ.tən/", "/al.ɡə.ˈmaɪn.haɪ.tən/", "Allgemeinheiten")
    asked = settle_v4.question("de", "Allgemeinheit", entry, [lead])
    assert ("1. Word 1, the de-DE transcription of the form Allgemeinheiten (Number Plur). The entry has /ˈal.ɡə.maɪn.haɪ.tən/: the word's own transcription as it "
            "was, /ˈal.ɡə.maɪn.haɪt/, with the form's ending. The word's has since been corrected to /al.ɡə.ˈmaɪn.haɪt/. Said with the word's stress the form is "
            "/al.ɡə.ˈmaɪn.haɪ.tən/.") in asked
    assert "Direktoren" in settle_v4.system_prompt("de", follows=True) and "Direktoren" not in settle_v4.system_prompt("de", forms=True)
    # the answer is yes or no: whatever value comes with a yes, the carried transcription is what is put in
    right, = settle_v4.decide("de", entry, [lead], {"decisions": [{"n": 1, "verdict": "change", "value": "/something.ˈelse/", "why": "same stem stress"}]}, {})
    assert (right["now"], right["verified"], right["form"]) == ("/al.ɡə.ˈmaɪn.haɪ.tən/", True, "Allgemeinheiten")
    left, = settle_v4.decide("de", entry, [lead], {"decisions": [{"n": 1, "verdict": "keep", "why": "its own stress"}]}, {})
    assert left["verdict"] == "keep" and "now" not in left
    assert settle_v4.still_open([lead], [left]) == [] and settle_v4.still_open([lead], [right]) == []  # asked once, either way
    assert ingest_v4.apply_decisions("de", entry, [right]) == 1
    assert [f["ipa"]["de-DE"] for f in entry["lexemes"][0]["forms"]] == ["/al.ɡə.ˈmaɪn.haɪ.tən/", "/al.ɡə.ˈmaɪn.haɪt/"]
    assert settle_v4.leads_of("de", entry, {}) == [] and ingest_v4.apply_decisions("de", entry, [right]) == 0  # once
    # nothing is asked while the word's correction is not in the entry yet, nor in a run that asks about other facts only
    before = general()
    before["lexemes"][0]["pronunciations"][0]["ipa"] = "/ˈal.ɡə.maɪn.haɪt/"
    assert settle_v4.leads_of("de", before, {}) == []
    monkeypatch.setattr(settle_v4, "FACTS", {"gender"})
    assert settle_v4.leads_of("de", general(), {}) == []
    monkeypatch.setattr(settle_v4, "FACTS", set(settle_v4.AUTO_FACTS))
    assert len(settle_v4.leads_of("de", general(), {})) == 1


def test_a_form_whose_own_stressed_spelling_says_otherwise_is_not_carried(monkeypatch):
    changed = {"fact": "stressed syllable", "lexeme": 0, "variety": "uk-UA", "was": "/ˈtsu.kɔr/", "verdict": "change", "now": "/tsu.ˈkɔr/", "verified": True}
    monkeypatch.setattr(ingest_v4, "_settled", {"uk": {"цукор": [changed]}})
    entry = sugar(plural="цу́кри", ipa="/ˈtsu.krɪ/")
    entry["lexemes"][0]["pronunciations"] = [{"variety": "uk-UA", "ipa": "/tsu.ˈkɔr/", "reading": "цуко́р"}]
    entry["lexemes"][0]["forms"][0]["form"], entry["lexemes"][0]["forms"][0]["ipa"] = "цукор", {"uk-UA": "/ˈtsu.kɔr/"}  # spelt as the word: ingest's, not a question
    assert settle_v4.leads_of("uk", entry, {}) == []
    entry["lexemes"][0]["forms"][0].update(form="цукору", reading="цу́кору", ipa={"uk-UA": "/ˈtsu.kɔ.ru/"})
    assert settle_v4.leads_of("uk", entry, {}) == []  # цу́кору is its own word for where the stress is
    entry["lexemes"][0]["forms"][0]["reading"] = "цуко́ру"
    assert [lead["proposal"] for lead in settle_v4.leads_of("uk", entry, {})] == ["/tsu.ˈkɔ.ru/"]


def test_the_sounds_of_a_form_follow_the_words_correction_as_far_as_the_form_is_the_word():
    resounded = settle_v4.resounded
    assert resounded("/al.ˈkalɔjt/", "/al.ka.ˈlɔ.it/", "/alka.ˈlɔjdu/") == "alkalɔidu"  # whatever the form's own stress and dots
    assert resounded("/bu.ˈlijiŋk/", "/ˈbu.liŋk/", "/buli.ˈjiŋɡu/") == "buliŋɡu"  # sounds dropped
    assert resounded("/pɛtɛrs.ˈburski/", "/pɛ.tɛrz.ˈbur.skʲi/", "/pɛtɛrs.ˈburst͡sɨ/") == "pɛtɛrzburst͡sɨ"  # only the change that lies where the form is the word
    assert resounded("/bɛxa.ˈvjɔrɨsm/", "/bɛ.xa.ˈvjɔ.rɨzm/", "/bɛxavjɔ.ˈrɨzmu/") == "bɛxavjɔrɨzmu"  # the form had the sound already
    assert resounded("/la.ˈzaɲa/", "/la.ˈzaɲ.ja/", "/la.ˈzaɲ.ji/") == "lazaɲji"  # a sound added just where the form parts from the word: it has it
    assert resounded("/tɛrɔ.ˈrɨsta/", "/tɛr.rɔ.ˈrɨ.sta/", "/tɛr.rɔ.ˈrɨɕt͡ɕɛ/") == "tɛrrɔrɨɕt͡ɕɛ"  # one of two r added: the form had both
    assert resounded("/tʂʂɛ.ˈpɔtat͡ɕ/", "/tʂɛ.ˈpɔ.tat͡ɕ/", "/tʂɛ.ˈpɔ.t͡ʂɛ/") == "tʂɛpɔt͡ʂɛ"  # one of two ʂ dropped: the form had one
    assert resounded("/tʂʂɛ.ˈpɔtat͡ɕ/", "/tʂɛ.ˈpɔ.tat͡ɕ/", "/ˈtʂʂɛpɔt͡ʂ/") == "tʂɛpɔt͡ʂ"  # and this one had two
    assert resounded("/t͡sɛllu.ˈlitis/", "/t͡sɛ.lu.ˈli.tis/", "/t͡sɛlluli.ˈtisu/") == "t͡sɛlulitisu"
    assert resounded("/ˈpa.la.bɾa/", "/pa.ˈla.bɾa/", "/ˈpa.la.bɾas/") == "palabɾas"  # the stress alone: the sounds stay
    assert resounded("/ˈabkd/", "/ˈaxyd/", "/ˈabz/") is None  # a change half in the form's own part
    assert resounded("/ˈpa.la.bɾa/", "/pa.ˈla.bɾa/", "/ˈpa.la.bɾas/ ~ /pa.la.ˈbɾas/") is None


def alkaloid():
    """alkaloid as it is in its file once its own transcription has been corrected: the genitive still with the old sound."""
    return {"headword": "alkaloid", "lexemes": [{"lemma": "alkaloid", "pos": "NOUN", "grammar": {"gender": "Masc"},
                                                "pronunciations": [{"variety": "pl-PL", "ipa": "/al.ka.ˈlɔ.it/"}],
                                                "forms": [{"form": "alkaloidu", "features": {"Case": "Gen"}, "ipa": {"pl-PL": "/alka.ˈlɔjdu/"}},
                                                          {"form": "alkaloidy", "features": {"Number": "Plur"}, "ipa": {"pl-PL": "/al.ka.lɔ.ˈi.dɨ/"}}],
                                                "senses": [{"definition": "związek", "example": "e", "cefr": "C1"}]}]}


def test_a_form_with_a_stress_of_its_own_is_written_by_a_model_and_kept_only_where_a_second_writes_it_so(tmp_path, monkeypatch):
    import argparse
    import review_v4
    changed = {"fact": "sounds", "lexeme": 0, "variety": "pl-PL", "was": "/al.ˈkalɔjt/", "verdict": "change", "now": "/al.ka.ˈlɔ.it/", "verified": True}
    monkeypatch.setattr(ingest_v4, "_settled", {"pl": {"alkaloid": [changed]}})
    monkeypatch.setattr(ingest_v4, "SETTLED", tmp_path)
    entry = alkaloid()
    lead, = settle_v4.leads_of("pl", entry, {})  # alkaloidy has the word's sounds: nothing to ask
    assert (lead["fact"], lead["was"], lead["proposal"], lead["must"], lead["form"]) == ("transcription of a form", "/alka.ˈlɔjdu/", None, "alkalɔidu", "alkaloidu")
    asked = settle_v4.question("pl", "alkaloid", entry, [lead])
    assert ("1. Word 1, the pl-PL transcription of the form alkaloidu (Case Gen). The entry has /alka.ˈlɔjdu/. It was written when the word's own transcription "
            "was /al.ˈkalɔjt/, which has since been corrected to /al.ka.ˈlɔ.it/. With that correction the form's sounds are, in order: alkalɔidu.") in asked
    assert "whose finding lists the form's sounds" in settle_v4.system_prompt("pl", written=True) and "lists the form's sounds" not in settle_v4.system_prompt("pl", follows=True)
    # the second model sees the word as corrected and the sounds, not what the entry had
    blind = settle_v4.second_question("pl", entry, [lead])
    assert blind == "1. The word alkaloid, NOUN, said /al.ka.ˈlɔ.it/ (pl-PL). Its form alkaloidu (Case Gen). The form's sounds, in order: alkalɔidu."
    # code first: the sounds it worked out and no other, one vowel to a syllable, one stress
    decide = lambda value: settle_v4.decide("pl", entry, [lead], {"decisions": [{"n": 1, "verdict": "change", "value": value, "why": "penultimate"}]}, {})[0]  # noqa: E731
    assert (decide("/al.ka.lɔ.ˈi.du/")["verified"], decide("/al.ka.lɔ.ˈi.du/")["written"]) == (True, True)
    assert decide("/al.ˈka.lɔj.du/")["verified"] is False  # the old sound
    assert decide("/alka.lɔ.ˈi.du/")["verified"] is False  # a syllable boundary left out
    assert decide("/al.ka.lɔ.i.du/")["verified"] is False  # no stress
    assert decide("/alka.ˈlɔjdu/")["verdict"] == "keep" and decide("/al.ka.ˈlɔj.du/")["verdict"] == "keep"  # the entry's own given back, also with other dots, is no change

    # then the second model, through the gateway: kept where it puts the stress on the same syllable of as many
    a = argparse.Namespace(dry=False, model="m", effort="medium")
    monkeypatch.setenv("ALMONIUM_GATEWAY_URL", "http://studio.test/api/v1")
    monkeypatch.setattr(settle_v4, "SECOND_HELD", [])
    seats = []

    def gateway(second):
        def ask(seat, user, system=None, schema=None, **_):
            seats.append(seat)
            if seat.startswith("claude:"):
                return {"decisions": [{"n": 1, "verdict": "change", "value": "/al.ka.lɔ.ˈi.du/", "why": "penultimate"}]}, {"cost_usd": 0.02}
            if isinstance(second, Exception):
                raise second
            return {"forms": [{"n": 1, "ipa": second}]}, {"cost_usd": 0.01, "account": "codex"}
        return ask

    def run(second):
        for old in tmp_path.glob("pl/*.json"):
            old.unlink()
        monkeypatch.setattr(review_v4, "ask_gateway", gateway(second))
        outcome = settle_v4.settle_one(a, "pl", {}, "alkaloid", entry, [lead])
        records = [json.loads(f.read_text(encoding="utf-8")) for f in tmp_path.glob("pl/*.json")]
        return outcome, (records[0] if records else None)
    outcome, record = run("/al.ka.lɔ.ˈi.du/")
    decision, = record["decisions"]
    assert outcome == "asked" and seats == ["claude:m:medium", settle_v4.SECOND]
    assert (decision["now"], decision["second"], decision["verified"]) == ("/al.ka.lɔ.ˈi.du/", "/al.ka.lɔ.ˈi.du/", True)
    assert record["total_cost_usd"] == 0.03 and record["second"]["seat"] == settle_v4.SECOND
    assert run("/al.ka.ˈlɔ.i.du/")[1]["decisions"][0]["verified"] is False  # another syllable stressed
    assert run("/al.ka.ˈlɔi.du/")[1]["decisions"][0]["verified"] is False  # a syllable fewer
    assert run("/al.ka.lɔj.ˈi.du/")[1]["decisions"][0]["verified"] is False  # other sounds
    assert run("")[1]["decisions"][0]["verified"] is False  # the sounds are not the form's, says the second
    assert run("/a.lka.lɔ.ˈi.du/")[1]["decisions"][0]["verified"] is True  # where a consonant goes is the first model's to say
    assert run(RuntimeError("no answer"))[0] == "error" and not list(tmp_path.glob("pl/*.json"))  # nothing written down: asked again, the first answer found again
    # the gateway holds the second model: nothing is written down, and no other written form is asked about in the run
    assert run(review_v4.Wall("codex is used up"))[0] == "later" and settle_v4.SECOND_HELD
    del seats[:]
    assert settle_v4.settle_one(a, "pl", {}, "alkaloid", entry, [lead]) == "later" and seats == []
    # an agreed transcription is written into the form by ingest, and the form is then no finding
    monkeypatch.setattr(settle_v4, "SECOND_HELD", [])
    decision = run("/al.ka.lɔ.ˈi.du/")[1]["decisions"][0]
    assert ingest_v4.apply_decisions("pl", entry, [decision]) == 1 and entry["lexemes"][0]["forms"][0]["ipa"] == {"pl-PL": "/al.ka.lɔ.ˈi.du/"}
    assert settle_v4.leads_of("pl", entry, {}) == []
    # without a gateway there is no second model to ask: the form waits
    monkeypatch.delenv("ALMONIUM_GATEWAY_URL")
    monkeypatch.delenv("ALMONIUM_GATEWAY", raising=False)
    assert settle_v4.settle_one(a, "pl", {}, "alkaloid", alkaloid(), [lead]) == "later"


def test_a_form_stressed_as_the_word_was_is_asked_about_unless_it_has_one_syllable_or_a_stressed_spelling(monkeypatch):
    changed = {"fact": "stressed syllable", "lexeme": 0, "variety": "de-DE", "was": "/ˌmɪs.fɛɐ.ˈʃteː.ən/", "verdict": "change", "now": "/ˈmɪs.fɛɐ.ˌʃteː.ən/", "verified": True}
    monkeypatch.setattr(ingest_v4, "_settled", {"de": {"missverstehen": [changed]}})
    entry = {"headword": "missverstehen", "lexemes": [{"lemma": "missverstehen", "pos": "VERB", "pronunciations": [{"variety": "de-DE", "ipa": "/ˈmɪs.fɛɐ.ˌʃteː.ən/"}],
                                                       "forms": [{"form": "missverstand", "features": {"Tense": "Past"}, "ipa": {"de-DE": "/ˌmɪs.fɛɐ.ˈʃtant/"}}],
                                                       "senses": [{"definition": "falsch auffassen", "example": "e", "cefr": "B1"}]}]}
    lead, = settle_v4.leads_of("de", entry, {})
    assert (lead["proposal"], lead["must"]) == (None, "mɪsfɛɐʃtant")  # its own sounds: the stress is the question
    same = settle_v4.decide("de", entry, [lead], {"decisions": [{"n": 1, "verdict": "change", "value": "/ˌmɪs.fɛɐ.ˈʃtant/", "why": "?"}]}, {})[0]
    assert same["verdict"] == "keep"
    moved = settle_v4.decide("de", entry, [lead], {"decisions": [{"n": 1, "verdict": "change", "value": "/ˈmɪs.fɛɐ.ˌʃtant/", "why": "as the verb"}]}, {})[0]
    assert (moved["verdict"], moved["verified"]) == ("change", True)
    entry["lexemes"][0]["forms"][0]["reading"] = "missverstánd"  # a stressed spelling of its own says where the stress is
    assert settle_v4.leads_of("de", entry, {}) == []
    del entry["lexemes"][0]["forms"][0]["reading"]
    entry["lexemes"][0]["forms"][0]["ipa"] = {"de-DE": "/ˌmɪs.fɛɐ.ʃtɛ.ˈheː/"}  # stressed elsewhere than the word was: its own
    assert settle_v4.leads_of("de", entry, {}) == []
    one = {"fact": "stressed syllable", "lexeme": 0, "variety": "uk-UA", "was": "/ˈpax.ʋa/", "verdict": "change", "now": "/pax.ˈʋa/", "verified": True}
    monkeypatch.setattr(ingest_v4, "_settled", {"uk": {"пахва": [one]}})
    armpit = {"headword": "пахва", "lexemes": [{"lemma": "пахва", "pos": "NOUN", "pronunciations": [{"variety": "uk-UA", "ipa": "/pax.ˈʋa/"}],
                                               "forms": [{"form": "пахв", "features": {"Case": "Gen"}, "ipa": {"uk-UA": "/ˈpaxʋ/"}}],
                                               "senses": [{"definition": "заглибина", "example": "e", "cefr": "B2"}]}]}
    assert settle_v4.leads_of("uk", armpit, {}) == []  # one syllable: its stress is nowhere else


def test_a_word_published_under_its_other_spelling_is_not_looked_at_and_a_lexeme_has_the_place_ingest_gives_it(tmp_path, monkeypatch):
    out = tmp_path / "out"
    folder = out / "cc-claude-opus-5-6-v4" / "es"
    folder.mkdir(parents=True)
    said = lambda lemma, gender, spellings=(): {"lemma": lemma, "pos": "NOUN", "grammar": {"gender": gender}, "pronunciations": [],  # noqa: E731
                                               "spellings": [{"text": text} for text in spellings],
                                               "senses": [{"definition": "sonido o grupo de sonidos con significado", "example": "e", "cefr": "A1"}]}
    # palavra is another spelling of palabra and is written under both: one of the two is published, the other is its alias
    (folder / "palabra.json").write_text(json.dumps({"headword": "palabra", "lexemes": [said("palabra", "Masc", ["palavra"])]}), encoding="utf-8")
    (folder / "palavra.json").write_text(json.dumps({"headword": "palavra", "lexemes": [said("palavra", "Masc", ["palabra"]), said("palavra", "Neut")]}), encoding="utf-8")
    monkeypatch.setattr(ingest_v4, "OUT", out)
    monkeypatch.setattr(settle_v4, "STATE_FOLDER", tmp_path / "own")
    monkeypatch.setattr(ingest_v4, "zipf_of", lambda lang: {"palabra": 5.0, "palavra": 1.0})
    table = {**TABLE, "palavra": TABLE["palabra"]}
    monkeypatch.setattr(settle_v4.witness, "facts", lambda lang: table)
    settle_v4._tables.clear()
    monkeypatch.setattr(settle_v4, "_copies", {})
    found = {headword: (entry, leads) for headword, entry, leads in settle_v4.current("es")}
    assert settle_v4.copies_of("es", "palavra") == {0: "palabra"} and settle_v4.copies_of("es", "palabra") == {}
    assert [lead["fact"] for lead in found["palabra"][1]] == ["gender"]  # the published one is asked about
    # the copy is not: what is left of palavra is its second word, at the place in_place.current counts it at
    entry, leads = found["palavra"]
    assert [lexeme["grammar"]["gender"] for lexeme in entry["lexemes"]] == ["Neut"] and [(lead["fact"], lead["lexeme"], lead["was"]) for lead in leads] == [("gender", 0, "Neut")]
    monkeypatch.setattr(settle_v4, "_copies", {})  # another run: the copies are remembered with what was found
    assert settle_v4.copies_of("es", "palavra") == {0: "palabra"}


def test_a_swedish_word_accent_no_source_has_is_asked_about_and_set_on_the_pronunciation_it_was_asked_of(tmp_path, monkeypatch):
    import witness
    monkeypatch.setattr(witness, "HERE", tmp_path)
    (tmp_path / "wiktionary").mkdir()
    (tmp_path / "wiktionary" / "sv.folkets.accent.tsv").write_text("flicka\tNOUN\t2\n", encoding="utf-8")
    entry = {"headword": "flicka", "lexemes": [{"lemma": "flicka", "pos": "NOUN", "grammar": {"gender": "Com"}, "senses": [{"definition": "ung kvinna", "example": "e", "cefr": "A1"}],
                                              "pronunciations": [{"variety": "sv-SE", "ipa": "/ˈflɪkːa/", "accent": 1}]}]}
    lead, = settle_v4.leads_of("sv", entry, {})
    assert (lead["fact"], lead["was"], lead["of"], lead["sources"]) == ("word accent", "1", "/ˈflɪkːa/", 1)
    asked = settle_v4.question("sv", "flicka", entry, [lead])
    assert "1. Word 1, the word accent of the sv-SE pronunciation /ˈflɪkːa/. The entry has 1. The sources (Folkets lexikon) have 2." in asked
    assert "Svensk ordbok" in settle_v4.system_prompt("sv", accent=True) and "the acute accent" not in settle_v4.system_prompt("sv")
    right, = settle_v4.decide("sv", entry, [lead], {"decisions": [{"n": 1, "verdict": "change", "value": "2", "why": "flicka has the grave accent"}]}, {})
    assert (right["now"], right["of"], right["verified"]) == ("2", "/ˈflɪkːa/", True)
    wrong, = settle_v4.decide("sv", entry, [lead], {"decisions": [{"n": 1, "verdict": "change", "value": "3", "why": "?"}]}, {})
    assert wrong["verified"] is False  # no such accent: nothing is set, and the record is on file as disputed
    assert ingest_v4.apply_decisions("sv", entry, [right]) == 1 and entry["lexemes"][0]["pronunciations"][0]["accent"] == 2
    assert ingest_v4.apply_decisions("sv", entry, [right]) == 0 and settle_v4.leads_of("sv", entry, {}) == []
    # a word said two ways: the accent of one is verified by itself, whatever stands of the other
    two = json.loads(json.dumps(entry))
    two["lexemes"][0]["pronunciations"] = [{"variety": "sv-SE", "ipa": "/ˈflɪkːa/"}, {"variety": "sv-SE", "ipa": "/flɪ.ˈkːa/", "accent": 1}]
    first, second = settle_v4.leads_of("sv", two, {})
    one, other = settle_v4.decide("sv", two, [first, second], {"decisions": [{"n": 1, "verdict": "change", "value": "2", "why": "grave"}, {"n": 2, "verdict": "keep", "why": "final stress"}]}, {})
    assert (one["of"], one["verified"], other["verdict"]) == ("/ˈflɪkːa/", True, "keep")
    del entry["lexemes"][0]["pronunciations"][0]["accent"]  # none given: asked about too, and filled
    missing, = settle_v4.leads_of("sv", entry, {})
    assert missing["was"] == "none" and "The entry has none." in settle_v4.question("sv", "flicka", entry, [missing])
    filled, = settle_v4.decide("sv", entry, [missing], {"decisions": [{"n": 1, "verdict": "change", "value": "2", "why": "grave"}]}, {})
    assert filled["verified"] is True and ingest_v4.apply_decisions("sv", entry, [filled]) == 1 and entry["lexemes"][0]["pronunciations"][0]["accent"] == 2


def test_an_entry_whose_very_question_is_on_file_is_not_waiting_for_an_answer(tmp_path, monkeypatch):
    monkeypatch.setattr(ingest_v4, "SETTLED", tmp_path)
    (tmp_path / "es").mkdir()
    entry = word(gender="Masc")
    lead = {**settle_v4.leads_of("es", entry, TABLE)[0], "sources": 2}  # another dictionary contradicts the gender too
    kept = {"fact": "gender", "lexeme": 0, "variety": None, "was": "Masc", "verdict": "keep"}  # a record of before "sources" was written
    record = {"headword": "palabra", "settle_version": "settle-v2", "question": "another question", "decisions": [kept]}
    (tmp_path / "es" / "palabra.aaa.json").write_text(json.dumps(record))
    counts, jobs, _, _ = settle_v4.standing("es", [("palabra", entry, [lead])])
    assert counts["waiting"] == 1 and [headword for headword, _, _ in jobs] == ["palabra"]  # new evidence, a new question
    asked = settle_v4.question("es", "palabra", entry, [lead])
    (tmp_path / "es" / "palabra.aaa.json").write_text(json.dumps({**record, "question": asked}))
    counts, jobs, _, _ = settle_v4.standing("es", [("palabra", entry, [lead])])
    assert (counts["waiting"], counts["kept"], jobs) == (0, 1, []) and "no answer" not in counts  # it was put in these words: answered
    (tmp_path / "es" / "palabra.aaa.json").write_text(json.dumps({**record, "question": asked, "decisions": []}))
    counts, jobs, _, _ = settle_v4.standing("es", [("palabra", entry, [lead])])
    assert (counts["waiting"], counts["no answer"], jobs) == (0, 1, [])  # asked, and the answer passed the finding over


def automatic(tmp_path, monkeypatch, entries, answer=None):
    """A run of --auto over the given written entries of Spanish, with a model that answers `answer`."""
    import argparse
    monkeypatch.setattr(ingest_v4, "SETTLED", tmp_path)
    monkeypatch.setattr(settle_v4, "STATE_FOLDER", tmp_path / "own")
    looked, asked = [], []
    monkeypatch.setattr(settle_v4.witness, "facts", lambda lang: TABLE)
    monkeypatch.setattr(settle_v4, "current", lambda lang, keep=True: [(h, e, leads) for h, e in entries if (leads := settle_v4.leads_of(lang, e, TABLE))])

    def model(a, question, system, headword):
        asked.append(headword)
        return (answer or {"decisions": [{"n": 1, "verdict": "change", "value": "Fem", "why": "la palabra"}]}), {"total_cost_usd": 0.02}
    monkeypatch.setattr(settle_v4, "by_command", model)
    monkeypatch.delenv("ALMONIUM_GATEWAY_URL", raising=False)
    a = argparse.Namespace(langs="es", calls=2, day=3, lookups=0, workers=1, dry=False, model="m", effort="medium")
    return a, looked, asked


def test_the_automatic_run_asks_within_its_limits_and_never_twice(tmp_path, monkeypatch):
    entries = [(f"palabra{n}", word("/pa.ˈla.bɾa/", gender="Masc")) for n in range(5)]
    a, looked, asked = automatic(tmp_path, monkeypatch, entries)
    first = settle_v4.auto(a, today="2026-12-26")
    assert asked == ["palabra0", "palabra1"] and first["asked_today"] == 2  # two a run
    assert first["languages"]["es"] == {"differ": 5, "being written": 2, "corrected": 2, "waiting": 3, "unasked": 0}
    assert first["facts"] == ["gender", "plural", "stress of a form", "stressed syllable", "transcription of a form", "word accent"] and first["cost_usd"] == 0.04
    second = settle_v4.auto(a, today="2026-12-26")
    assert asked == ["palabra0", "palabra1", "palabra2"] and second["asked_today"] == 3  # three a day
    assert settle_v4.auto(a, today="2026-12-26")["total"]["waiting"] == 2 and len(asked) == 3
    settle_v4.auto(a, today="2026-12-27")
    assert asked[3:] == ["palabra3", "palabra4"]  # the day after, the rest
    done = settle_v4.auto(a, today="2026-12-27")
    assert len(asked) == 5 and done["total"]["waiting"] == 0 and done["total"]["corrected"] == 5  # nothing waits: nothing is asked
    assert json.loads((tmp_path / "own" / "summary.json").read_text(encoding="utf-8"))["total"] == done["total"]


def test_only_an_entry_whose_own_file_changed_is_read_again(tmp_path, monkeypatch):
    out = tmp_path / "out"
    one, other = out / "cc-claude-opus-5-6-v4" / "es", out / "codex-gpt-6.1-sol-high-v4" / "es"
    for folder in (one, other):
        folder.mkdir(parents=True)

    def write(folder, headword, entry):
        (folder / f"{headword}.json").write_text(json.dumps(entry, ensure_ascii=False), encoding="utf-8")
    write(one, "palabra", word("/pa.ˈla.bɾa/", gender="Masc"))
    (one / "palabra.meta.json").write_text(json.dumps({"model": "m"}), encoding="utf-8")
    write(other, "palabra", {"headword": "palabra", "reject": "not a word"})  # a refusal beside an entry: the entry stands
    write(one, "casa", {"headword": "casa", "reject": "not here"})
    write(other, "casa", {**word("/pa.ˈla.bɾa/", gender="Masc"), "headword": "casa"})
    write(other, "roto", {"error": "no answer"})
    monkeypatch.setattr(ingest_v4, "OUT", out)
    monkeypatch.setattr(settle_v4, "STATE_FOLDER", tmp_path / "own")
    monkeypatch.setattr(ingest_v4, "clean_entry", lambda lang, raw, meta, duplicates=None: raw)
    monkeypatch.setattr(settle_v4.witness, "facts", lambda lang: TABLE)
    settle_v4._tables.clear()
    whole, single = [], []
    look, raw_of = settle_v4.look, settle_v4.raw_of
    monkeypatch.setattr(settle_v4, "look", lambda lang, table: (whole.append(lang), look(lang, table))[1])
    monkeypatch.setattr(settle_v4, "raw_of", lambda lang, headword: (single.append(headword), raw_of(lang, headword))[1])
    for headword in ("palabra", "casa", "roto", "nada"):  # one word is taken out of the folders as the whole language is
        assert raw_of("es", headword) == ingest_v4.load_raw("es").get(headword)
    found = settle_v4.current("es")
    assert [headword for headword, _, _ in found] == ["casa", "palabra"] and whole == ["es"]  # the first time, all of it
    assert settle_v4.current("es") == found and (whole, single) == (["es"], [])  # nothing changed: nothing is read
    write(one, "palabra", word("/pa.ˈla.bɾa/", gender="Fem"))  # the correction is written into the file
    write(one, "nueva", {**word("/pa.ˈla.bɾa/", gender="Masc"), "headword": "nueva"})
    assert [headword for headword, _, _ in settle_v4.current("es")] == ["casa", "nueva"]
    assert (whole, single) == (["es"], ["nueva", "palabra"])  # those two words, not the language
    monkeypatch.setattr(settle_v4, "made_with", lambda lang: "another table")
    assert len(settle_v4.current("es")) == 2 and whole == ["es", "es"]  # a table changed: every entry again


def test_a_disputed_change_is_named_for_the_page_and_a_question_without_an_answer_is_given_up(tmp_path, monkeypatch):
    a, _, asked = automatic(tmp_path, monkeypatch, [("palabra", word("/pa.ˈla.bɾa/", gender="Masc"))],
                            answer={"decisions": [{"n": 1, "verdict": "change", "value": "Neut", "why": "el palabra"}]})
    said = settle_v4.auto(a, today="2026-12-26")
    assert said["disputed"] == [{"language": "es", "headword": "palabra", "fact": "gender", "was": "Masc", "now": "Neut", "why": "el palabra"}]
    assert said["total"]["disputed"] == 1 and said["total"]["waiting"] == 0
    for path in (tmp_path / "es").glob("*"):
        path.unlink()
    (tmp_path / "own" / "state.json").unlink()
    monkeypatch.setattr(settle_v4, "by_command", lambda *_: "error")
    for _ in range(settle_v4.TRIES):
        said = settle_v4.auto(a, today="2026-12-26")
    assert said["total"]["no answer"] == 1 and said["total"]["waiting"] == 0  # left alone, and counted


def test_a_held_gateway_ends_the_asking_of_the_run(tmp_path, monkeypatch):
    import review_v4
    a, _, _ = automatic(tmp_path, monkeypatch, [(f"palabra{n}", word("/pa.ˈla.bɾa/", gender="Masc")) for n in range(2)])
    calls = []

    def held(*args, **kwargs):
        calls.append(kwargs.get("purpose"))
        raise review_v4.Wall("the plan's week is used up")
    monkeypatch.setenv("ALMONIUM_GATEWAY_URL", "http://studio.test/api/v1")
    monkeypatch.setattr(review_v4, "ask_gateway", held)
    said = settle_v4.auto(a, today="2026-12-26")
    assert calls == ["lexicon_settle"] and said["held"] == "the plan's week is used up"  # asked once, then nothing more
    assert said["total"]["waiting"] == 2 and said["asked_today"] == 0


def test_a_word_is_not_put_to_a_model_before_the_source_asked_by_the_word_has_answered(tmp_path, monkeypatch):
    a, _, asked = automatic(tmp_path, monkeypatch, [("palabra", word("/pa.ˈla.bɾa/", gender="Masc"))])
    answered = set()
    monkeypatch.setattr(settle_v4.open_sources, "BY_WORD", {"es": "taalunie"})
    monkeypatch.setattr(settle_v4.open_sources, "asked_by_word", lambda lang, w, folder=None: w in answered)
    monkeypatch.setattr(settle_v4.open_sources, "ask_by_word", lambda lang, words, most, **_: (answered.update(words[:most]), (min(most, len(words)), len(words) - min(most, len(words))))[1])
    said = settle_v4.auto(a, today="2026-12-26")
    assert asked == [] and said["languages"]["es"]["unasked"] == 1 and said["total"]["waiting"] == 1
    a.lookups = 5
    assert settle_v4.auto(a, today="2026-12-26")["languages"]["es"]["unasked"] == 0 and asked == ["palabra"]


def test_an_american_source_alone_says_nothing_against_a_british_stress():
    american = {"nearsighted": (set(), [({"General-American"}, "/nˈɪɹsˌaɪtɪd/", False)], set(), {"CMUdict"})}
    entry = {"headword": "nearsighted", "lexemes": [{"lemma": "nearsighted", "pos": "ADJ", "senses": [{"definition": "d"}], "pronunciations": [
        {"variety": "en-US", "ipa": "/ˌnɪɹ.ˈsaɪ.tɪd/"}, {"variety": "en-GB", "ipa": "/ˌnɪə.ˈsaɪ.tɪd/"}]}]}
    assert [(lead["variety"], lead["fact"]) for lead in settle_v4.leads_of("en", entry, american)] == [("en-US", "stressed syllable")]
    unnamed = {"nearsighted": (set(), [(set(), "/ˈnɪəsaɪtɪd/", False)], set(), {"the English Wiktionary"})}
    assert [lead["variety"] for lead in settle_v4.leads_of("en", entry, unnamed)] == ["en-US", "en-GB"]  # named for no place: of either


def test_a_run_starts_no_question_once_its_time_is_up(tmp_path, monkeypatch):
    import review_v4
    a, _, _ = automatic(tmp_path, monkeypatch, [(f"palabra{n}", word("/pa.ˈla.bɾa/", gender="Masc")) for n in range(3)])
    a.minutes, a.calls, clock, asked = 10, 3, [1000.0], []

    def answer(seat, user, system, schema, **_):
        asked.append(seat)
        clock[0] += 601  # the first answer takes the run past its ten minutes
        return {"decisions": [{"n": 1, "verdict": "keep", "why": "w"}]}, {"cost_usd": 0.001}
    monkeypatch.setenv("ALMONIUM_GATEWAY_URL", "http://studio.test/api/v1")
    monkeypatch.setattr(review_v4, "ask_gateway", answer)
    monkeypatch.setattr(settle_v4.time, "time", lambda: clock[0])
    said = settle_v4.auto(a, today="2026-12-26")
    assert asked == ["claude:m:medium"] and said["asked_today"] == 1 and said["total"]["waiting"] == 2  # the rest at the next run
    # and it reads no other language: one the last run looked at keeps its numbers, and what was asked is on file
    read = []
    monkeypatch.setattr(settle_v4, "current", lambda lang, keep=True: (read.append(lang), clock.__setitem__(0, clock[0] + 700))[0] or [])  # a slow read
    a.langs = "es,es"
    late = settle_v4.auto(a, today="2026-12-26")
    assert read == ["es"] and late["languages"]["es"]["waiting"] == 0  # the second was not read: the time was up
    assert json.loads((tmp_path / "own" / "state.json").read_text(encoding="utf-8"))["calls"] == {"2026-12-26": 1}


def sugar(plural="цукри́", ipa=None):
    form = {"form": "цукри", "reading": plural, "features": {"Case": "Nom", "Number": "Plur"}, **({"ipa": {"uk-UA": ipa}} if ipa else {})}
    return {"headword": "цукор", "lexemes": [{"lemma": "цукор", "pos": "NOUN", "grammar": {"gender": "Masc"}, "pronunciations": [],
                                             "forms": [form, {"form": "цукру", "reading": "цу́кру", "features": {"Case": "Gen", "Number": "Sing"}}],
                                             "senses": [{"definition": "солодка речовина", "example": "e", "cefr": "A1"}]}]}


def test_the_stress_of_a_form_no_source_prints_is_asked_about_and_a_change_is_held_to_what_they_print(tmp_path, monkeypatch):
    import witness
    monkeypatch.setattr(witness, "HERE", tmp_path)
    (tmp_path / "wiktionary").mkdir()
    (tmp_path / "wiktionary" / "uk.stress.tsv").write_text("цукри\tцу́кри\nцукру\tцу́кру́\nвода\tвода́\n", encoding="utf-8")
    (tmp_path / "wiktionary" / "uk.frwiktionary.stress.tsv").write_text("цукри\tцу́кри\n", encoding="utf-8")
    stress = settle_v4.stress_of("uk", [sugar()])
    assert stress == {"цукри": ({"цу́кри"}, {"the English Wiktionary", "the French Wiktionary"}), "цукру": ({"цу́кру", "цукру́"}, {"the English Wiktionary"})}  # two marks: either
    assert settle_v4.stress_of("es", [word()]) is None  # a language that writes its stress has no such table
    entry = sugar(ipa="/tsu.ˈkrɪ/")
    lead, = settle_v4.leads_of("uk", entry, {}, stress)
    assert (lead["fact"], lead["was"], lead["known"], lead["sources"]) == ("stress of a form", "цукри́", ["цу́кри"], 2)
    asked = settle_v4.question("uk", "цукор", entry, [lead])
    assert ("1. Word 1, the stress of the form цукри (Case Nom, Number Plur). The entry has цукри́, transcribed /tsu.ˈkrɪ/. "
            "For a form spelt so the sources (the English Wiktionary and the French Wiktionary) print цу́кри.") in asked
    assert "inflected form" in settle_v4.system_prompt("uk", forms=True) and "inflected form" not in settle_v4.system_prompt("uk")
    right, = settle_v4.decide("uk", entry, [lead], {"decisions": [{"n": 1, "verdict": "change", "value": "цу́кри", "ipa": "/ˈtsu.krɪ/", "why": "цу́кри"}]}, {})
    assert right["verified"] is True and (right["now"], right["ipa"]) == ("цу́кри", "/ˈtsu.krɪ/")
    # not what any source prints, another word, or a transcription left on the old syllable: on file as disputed
    for value, ipa in (("цукри́", None), ("цу́кра", None), ("цу́кри", "/tsu.ˈkrɪ/")):
        wrong, = settle_v4.decide("uk", entry, [lead], {"decisions": [{"n": 1, "verdict": "change", "value": value, **({"ipa": ipa} if ipa else {}), "why": "?"}]}, {})
        assert wrong["verified"] is False, (value, ipa)
    assert ingest_v4.apply_decisions("uk", entry, [right]) == 1
    assert entry["lexemes"][0]["forms"][0] == {"form": "цукри", "reading": "цу́кри", "features": {"Case": "Nom", "Number": "Plur"}, "ipa": {"uk-UA": "/ˈtsu.krɪ/"}}
    assert settle_v4.leads_of("uk", entry, {}, stress) == [] and ingest_v4.apply_decisions("uk", entry, [right]) == 0  # set once
    bare = sugar(ipa="/tsu.ˈkrɪ/")  # no new transcription given: the old one goes, it was said with the old stress
    assert ingest_v4.apply_decisions("uk", bare, [{**right, "ipa": None}]) == 1 and "ipa" not in bare["lexemes"][0]["forms"][0]
    assert settle_v4.answers(right, lead) and "stress of a form" in settle_v4.AUTO_FACTS
