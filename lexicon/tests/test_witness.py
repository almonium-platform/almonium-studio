"""The witness compares what a writer wrote with what Wiktionary states. It must not cry wolf over two ways
of writing one sound, and it must not miss a stress on the wrong syllable."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import witness  # noqa: E402


def table(word, genders=(), heard=(), plurals=()):
    return {word: (set(genders), [(set(regions), ipa.lstrip("?"), ipa.startswith("?")) for regions, ipa in heard], set(plurals), {"Wiktionary"})}


def entry(lemma, pos="NOUN", grammar=None, pronunciations=(), forms=()):
    return {"lexemes": [{"lemma": lemma, "pos": pos, "grammar": grammar or {}, "pronunciations": list(pronunciations), "forms": list(forms)}]}


def verdicts(lang, written, known):
    return {(fact, verdict) for fact, verdict, *_ in witness.compare(lang, written, known)}


def test_syllables_are_counted_by_their_vowels():
    assert witness.nuclei("haʊ̯s") == 1  # a diphthong is one syllable
    assert witness.nuclei("kaˈdena") == 3
    assert witness.nuclei("ˈmɛːtçn̩") == 2  # a consonant marked as a syllable


def test_stress_place_counts_from_both_ends():
    assert witness.stress_place("/ka.ˈde.na/") == (1, 2)
    assert witness.stress_place("/ˈka.de.na/") == (0, 3)
    assert witness.stress_place("/haʊs/") == (0, 1)  # one syllable needs no mark
    assert witness.stress_place("/ka.de.na/") is None  # three syllables and no mark: the transcription does not say


def test_a_stress_on_another_syllable_differs():
    known = table("cadena", heard=[((), "/kaˈdena/"), ((), "[kaˈð̞e.na]")])
    wrong = entry("cadena", pronunciations=[{"variety": "es-ES", "ipa": "/ˈka.de.na/"}])
    right = entry("cadena", pronunciations=[{"variety": "es-ES", "ipa": "/ka.ˈde.na/"}])
    assert ("stressed syllable", "differs") in verdicts("es", wrong, known)
    assert ("stressed syllable", "agrees") in verdicts("es", right, known)
    assert ("sounds", "agrees") in verdicts("es", right, known)  # dots and the place of the mark are not sounds


def test_a_run_of_vowels_divided_differently_is_the_same_stress():
    assert witness.same_stress(witness.stress_place("/te.a.ˈtɾal/"), witness.stress_place("/teaˈtɾal/"))
    assert not witness.same_stress(witness.stress_place("/ˈkɾe.dʲit/"), witness.stress_place("[krʲɪˈdʲit]"))


def test_two_spellings_of_one_sound_agree():
    known = table("acto", heard=[((), "/ˈaɡto/")])
    assert ("sounds", "agrees") in verdicts("es", entry("acto", pronunciations=[{"variety": "es-ES", "ipa": "/ˈak.to/"}]), known)
    known = table("convertir", heard=[((), "/kombeɾˈtiɾ/")])
    assert ("sounds", "agrees") in verdicts("es", entry("convertir", "VERB", pronunciations=[{"variety": "es-MX", "ipa": "/kon.beɾ.ˈtiɾ/"}]), known)


def test_another_sound_differs_and_is_named():
    known = table("carrera", heard=[((), "/kaˈreɾa/")])
    found = witness.compare("es", entry("carrera", pronunciations=[{"variety": "es-ES", "ipa": "/ka.ˈre.ra/"}]), known)
    assert [detail.rpartition("[")[2] for fact, verdict, detail, _ in found if fact == "sounds" and verdict == "differs"] == ["r>ɾ]"]


def test_spain_is_held_against_the_transcription_with_theta():
    known = table("cena", heard=[((), "/ˈθena/"), ((), "/ˈsena/")])
    assert ("sounds", "differs") in verdicts("es", entry("cena", pronunciations=[{"variety": "es-ES", "ipa": "/ˈse.na/"}]), known)
    assert ("sounds", "agrees") in verdicts("es", entry("cena", pronunciations=[{"variety": "es-MX", "ipa": "/ˈse.na/"}]), known)


def test_a_variety_is_held_against_its_own_place():
    heard = [({"Brazil"}, "/ɡaʁˈɡɐ̃.tɐ/"), ({"São-Paulo"}, "/ɡaɾˈɡɐ̃.tɐ/"), ({"Portugal"}, "/ɡɐɾˈɡɐ̃.tɐ/")]
    known = table("garganta", ["Fem"], heard)
    lisbon_as_brazil = entry("garganta", grammar={"gender": "Fem"}, pronunciations=[{"variety": "pt-PT", "ipa": "/ɡaɾ.ˈɡɐ̃.tɐ/"}])
    assert ("sounds", "differs") in verdicts("pt", lisbon_as_brazil, known)
    assert ("gender", "agrees") in verdicts("pt", lisbon_as_brazil, known)
    brazil = entry("garganta", pronunciations=[{"variety": "pt-BR", "ipa": "/ɡaɾ.ˈɡɐ̃.tɐ/"}])
    assert ("sounds", "agrees") in verdicts("pt", brazil, known)


def test_gender_is_among_those_wiktionary_gives():
    known = table("See", ["Masc", "Fem"])
    assert ("gender", "agrees") in verdicts("de", entry("See", grammar={"gender": "Fem"}), known)
    assert ("gender", "differs") in verdicts("de", entry("See", grammar={"gender": "Neut"}), known)
    assert not verdicts("de", entry("Meer", grammar={"gender": "Neut"}), known)  # a word Wiktionary does not have is not judged


def test_plural_is_the_nominative_one():
    known = table("Haus", ["Neut"], plurals=["Häuser"])
    forms = [{"form": "Hauses", "features": {"Case": "Gen", "Number": "Sing"}}, {"form": "Häuser", "features": {"Case": "Nom", "Number": "Plur"}}]
    assert ("plural", "agrees") in verdicts("de", entry("Haus", grammar={"gender": "Neut"}, forms=forms), known)
    forms[1]["form"] = "Hause"
    assert ("plural", "differs") in verdicts("de", entry("Haus", grammar={"gender": "Neut"}, forms=forms), known)


def said(lang, variety, ours, heard):
    """The verdict on the sounds of one transcription of ours against a word's transcriptions."""
    known = table("w", heard=heard)
    found = witness.compare(lang, entry("w", "VERB", pronunciations=[{"variety": variety, "ipa": ours}]), known)
    return [verdict for fact, verdict, *_ in found if fact == "sounds"]


def test_a_sound_in_brackets_may_be_said_or_not():
    assert witness.readings_of("/ˈkʌl.ə(ɹ)/") == ["ˈkʌl.əɹ", "ˈkʌl.ə"]
    assert witness.readings_of("/twɛlfθ/ [tʰw̥ɛɫfθ]") == ["twɛlfθ", "tʰw̥ɛɫfθ"]
    assert said("en", "en-GB", "/ˈkʌl.ə/", [(("Received-Pronunciation",), "/ˈkʌl.ə(ɹ)/")]) == ["agrees"]
    assert said("en", "en-US", "/ˈkʌl.ɚ/", [(("General-American",), "/ˈkʌl.ə(ɹ)/")]) == ["agrees"]


def test_english_notation_is_brought_to_ours():
    rp, ga = ("Received-Pronunciation",), ("General-American",)
    assert said("en", "en-GB", "/ˈbɒt.əl/", [(rp, "/ˈbɒtl̩/")]) == ["agrees"]  # a consonant that is a syllable
    assert said("en", "en-GB", "/ə.ˈdɹes/", [(rp, "/əˈdɹɛs/")]) == ["agrees"]  # ɛ is our e in Britain
    assert said("en", "en-US", "/ˈʃiːp/", [(ga, "/ʃip/")]) == ["agrees"]  # length left out in America
    assert said("en", "en-US", "/ˈʃiːp/", [(ga, "/ʃɪp/")]) == ["differs"]  # but sheep is not ship
    assert said("en", "en-GB", "/ˈhæp.i/", [(rp, "/ˈhæpɪ/")]) == ["agrees"]  # the vowel of happy
    assert said("en", "en-US", "/ˈsɝ.kəl/", [(ga, "/ˈsɜɹkəl/")]) == ["agrees"]
    assert said("en", "en-US", "/ˈʃɪɹ/", [(ga, "/ʃɪɚ/")]) == ["agrees"]
    assert said("en", "en-US", "/ˈkɑːɡ/", [(ga, "/kɔɡ/")]) == ["agrees"]  # cot and caught
    assert said("en", "en-GB", "/ˈkɑːt/", [(rp, "/kɔːt/")]) == ["differs"]  # not in Britain
    assert said("en", "en-US", "/ˈfæð.ɚm/", [(ga, "/ˈfæðəm/")]) == ["differs"]


def test_a_dialect_of_wiktionary_confirms_and_does_not_contradict():
    heard = [(("General-American",), "/ˈpaʊnd/"), ((), "?/ˈpæʊ̯nd/")]  # the second is set apart: "Southern US"
    assert said("en", "en-US", "/ˈpaʊnd/", heard) == ["agrees"]
    assert said("en", "en-US", "/ˈpæʊnd/", heard) == ["agrees"]
    assert said("en", "en-US", "/ˈpɪnd/", heard) == ["differs"]
    assert said("en", "en-US", "/ˈpæʊnd/", [((), "?/ˈpæʊ̯nd/")]) == []  # nothing standard to hold it against


def test_a_place_wiktionary_does_not_name_cannot_contradict_one_variety():
    known = table("bower", heard=[((), "/ˈbaʊ.əɹ/")])
    both = entry("bower", pronunciations=[{"variety": "en-US", "ipa": "/ˈbaʊ.ɚ/"}, {"variety": "en-GB", "ipa": "/ˈbaʊ.ə/"}])
    assert [v for f, v, *_ in witness.compare("en", both, known) if f == "sounds"] == ["agrees"]
    neither = entry("bower", pronunciations=[{"variety": "en-US", "ipa": "/ˈboʊ.ɚ/"}, {"variety": "en-GB", "ipa": "/ˈbəʊ.ə/"}])
    assert [v for f, v, *_ in witness.compare("en", neither, known) if f == "sounds"] == ["differs", "differs"]


def test_german_notation_is_brought_to_ours():
    assert said("de", "de-DE", "/ˈɡeː.ɡən.zats/", [((), "/ˈɡeːɡn̩zats/")]) == ["agrees"]
    assert said("de", "de-DE", "/ˈfɔʏ.ɐ/", [((), "/ˈfɔʏ̯ər/")]) == ["agrees"]  # -er, and r after a vowel
    assert said("de", "de-DE", "/fɛɐ.ˈkeːɐ/", [((), "/fɛrˈkeːr/")]) == ["agrees"]
    assert said("de", "de-DE", "/fɛɐ.ˈaɪn/", [((), "/fɛˈʁaɪ̯n/")]) == ["agrees"]
    assert said("de", "de-DE", "/ak.ˈtsjoːn/", [((), "/akˈtsi̯oːn/")]) == ["agrees"]
    assert said("de", "de-DE", "/po.li.ˈtiːk/", [((), "/poːliˈtiːk/")]) == ["agrees"]  # length outside the stress
    assert said("de", "de-DE", "/ˈʃtat/", [((), "/ʃtaːt/")]) == ["differs"]  # Stadt is not Staat
    assert said("de", "de-DE", "/mɪ.ˈnuː.tə/", [((), "/miˈnuːtə/")]) == ["differs"]


def test_russian_narrow_transcription_is_brought_to_ours():
    assert said("ru", "ru-RU", "/mə.lɐ.ˈko/", [((), "[məɫɐˈko]")]) == ["agrees"]
    assert said("ru", "ru-RU", "/ˈtɕas.tʲi/", [((), "[ˈt͡ɕæsʲtʲɪ]")]) == ["agrees"]  # æ between soft consonants, the s softened by the t
    assert said("ru", "ru-RU", "/u.ˈvʲe.rʲɪn.nə/", [((), "[ʊˈvʲerʲɪn(ː)ə]")]) == ["agrees"]
    assert said("ru", "ru-RU", "/də.ˈvatʲ/", [((), "[dɐˈvatʲ]")]) == ["differs"]  # ɐ before the stress is our own rule
    assert said("ru", "ru-RU", "/ˈte.mə/", [((), "[ˈtʲemə]")]) == ["differs"]


def test_french_and_italian_habits_of_notation():
    assert said("fr", "fr-FR", "/o.pe.ʁa.ˈsjɔ̃/", [((), "/ɔ.pe.ʁa.sjɔ̃/")]) == ["agrees"]
    assert said("fr", "fr-FR", "/ˈkɔt/", [((), "/kot/")]) == ["differs"]  # cote is not côte: the last syllable is judged
    assert said("fr", "fr-FR", "/ab.ˈsɛ̃t/", [((), "/ap.sɛ̃t/")]) == ["agrees"]
    assert said("fr", "fr-FR", "/ta.lis.ˈman/", [((), "/ta.lis.mɑ̃/")]) == ["differs"]
    assert said("it", "it-IT", "/pre.kaw.ˈtsjo.ne/", [((), "/pre.kawtˈt͡sjo.ne/")]) == ["agrees"]
    assert said("it", "it-IT", "/ˈkau.za/", [((), "/ˈkaw.sa/")]) == ["agrees"]
    assert said("it", "it-IT", "/an.ˈtɛn.na/", [((), "/anˈten.na/")]) == ["differs"]


def test_a_transcription_of_another_spelling_is_held_against_that_spelling():
    known = {**table("из", heard=[((), "[is]")]), **table("изо", heard=[((), "[ˈizə]")])}
    written = entry("из", "ADP", pronunciations=[{"variety": "ru-RU", "ipa": "/ˈis/", "spelling": "из"},
                                                  {"variety": "ru-RU", "ipa": "/ˈi.zə/", "spelling": "изо"}])
    assert [v for f, v, *_ in witness.compare("ru", written, known) if f == "sounds"] == ["agrees", "agrees"]
    del known["изо"]  # Wiktionary without the second spelling: the second transcription is not judged
    assert [v for f, v, *_ in witness.compare("ru", written, known) if f == "sounds"] == ["agrees"]


def test_a_word_said_two_ways_is_right_when_one_way_is_wiktionarys():
    """German "unmöglich" is stressed on either syllable and Duden prints both; Wiktionary has one. An entry that
    gives both is not at fault for the one Wiktionary lacks, and one that gives neither of Wiktionary's is."""
    known = table("unmöglich", heard=[((), "/ʔʊn.ˈmøː.klɪç/")])
    both = entry("unmöglich", "ADJ", pronunciations=[{"variety": "de-DE", "ipa": "/ˈʊn.møːk.lɪç/"}, {"variety": "de-DE", "ipa": "/ʊn.ˈmøːk.lɪç/"}])
    assert verdicts("de", both, known) == {("stressed syllable", "agrees"), ("sounds", "agrees")}
    first_only = entry("unmöglich", "ADJ", pronunciations=[{"variety": "de-DE", "ipa": "/ˈʊn.møːk.lɪç/"}])
    assert ("stressed syllable", "differs") in verdicts("de", first_only, known)


def test_a_second_dictionary_adds_its_facts_and_is_counted(tmp_path, monkeypatch):
    """CMUdict, Britfone and OpenRussian stand beside Wiktionary: a word agrees when any of them has what we
    wrote, and what differs says how many dictionaries have the word."""
    folder = tmp_path / "wiktionary"
    folder.mkdir()
    (folder / "en.facts.tsv").write_text("apparatus\t\tGeneral-American:/ˌæp.əˈɹæt.əs/\tapparatuses\n", encoding="utf-8")
    (folder / "en.cmudict.facts.tsv").write_text("apparatus\t\tGeneral-American:/ˌæpɚˈætəs/|General-American:/ˌæpɚˈeɪtəs/\t\n", encoding="utf-8")
    monkeypatch.setattr(witness, "HERE", tmp_path)
    known = witness.facts("en")
    assert known["apparatus"][3] == {"the English Wiktionary", "CMUdict"} and len(known["apparatus"][1]) == 3
    long_a = entry("apparatus", pronunciations=[{"variety": "en-US", "ipa": "/ˌæp.ə.ˈɹeɪ.təs/"}])
    assert [(fact, verdict, sources) for fact, verdict, _, sources in witness.compare("en", long_a, known) if fact == "stressed syllable"] == [("stressed syllable", "agrees", 2)]
    assert witness.facts("xx") is None


def test_a_languages_own_wiktionary_gives_its_meanings_in_its_own_words(tmp_path, monkeypatch):
    """The English edition has a foreign word in a line or two ("considerate"); the word's own edition has the
    meanings a dictionary of the language numbers. The writer is shown both, and told how many the longer list holds."""
    import open_sources
    import wiktionary

    record = {"word": "considerado", "lang_code": "es", "pos": "adj", "pos_title": "Adjetivo", "senses": [
        {"glosses": ["Que obra con  reflexión."]}, {"glosses": ["Que recibe respeto."], "raw_tags": ["en\nplural"], "tags": ["formal"]},
        {"glosses": ["Participio de considerar."], "form_of": [{"word": "considerar"}]}, {"glosses": ["Definición faltante"]}, {"glosses": []}]}
    assert open_sources.meanings_of(record) == ("Adjetivo", [([], "Que obra con reflexión."), (["en plural", "formal"], "Que recibe respeto.")])
    monkeypatch.setattr(open_sources, "HERE", tmp_path)
    monkeypatch.setattr(wiktionary, "HERE", tmp_path)
    monkeypatch.setattr(wiktionary, "_own", {})
    (tmp_path / "wiktionary").mkdir()
    open_sources.write_meanings("es.native.senses.tsv", {"considerado": [open_sources.meanings_of(record)], "Top": [("Sustantivo", [([], "Prenda.")])]})
    with (tmp_path / "wiktionary" / "es.native.senses.tsv").open("a", encoding="utf-8") as f:
        f.write("roto\tSustantivo\n")  # a row another build broke is passed over
    assert wiktionary.own_meanings("es", "considerado") == [("Adjetivo", [([], "Que obra con reflexión."), (["en plural", "formal"], "Que recibe respeto.")])]
    assert wiktionary.own_meanings("es", "roto") == [] and wiktionary.own_meanings("fr", "maison") == []  # no table, no block
    assert wiktionary.render_own(wiktionary.own_meanings("es", "considerado")) == "W1 Adjetivo\n  1.1 Que obra con reflexión.\n  1.2 (en plural, formal) Que recibe respeto."
    monkeypatch.setattr(wiktionary, "evidence", lambda lang, word: {"lexemes": [{"id": "1", "pos": "ADJ", "stressed": None, "gender": [], "plural": [], "forms": [], "ipa": {},
                                                                              "senses": [{"id": "1.1", "gloss": "considerate", "topics": []}]}], "form_of": []})
    block, longest = wiktionary.shown("es", "considerado", own=True)
    assert block == "L1 ADJ\n  1.1 considerate\n\nMeanings in the Spanish Wiktionary:\nW1 Adjetivo\n  1.1 Que obra con reflexión.\n  1.2 (en plural, formal) Que recibe respeto." and longest == 2
    assert wiktionary.shown("es", "considerado") == ("L1 ADJ\n  1.1 considerate", 1)  # as the first trial showed it
    assert wiktionary.shown("en", "considerado", own=True)[0] == "L1 ADJ\n  1.1 considerate"  # English is its own edition


def test_the_official_dutch_word_list_states_gender_plural_and_stress_and_cannot_contradict_a_sound():
    import open_sources
    answer = ("<root><found_lemmata><lemma>aanbidder</lemma><lemma_id>1</lemma_id><lemma_part_of_speech>NOU-C(gender=m/f,number=sg)</lemma_part_of_speech>"
              "<pronunciation>an&apos;bɪdər; an'bɪdɛr</pronunciation><diminutives><diminutives><lemma>aanbiddertje</lemma>"
              "<lemma_part_of_speech>NOU-C(gender=n,number=sg)</lemma_part_of_speech><pronunciation>x</pronunciation><paradigm><paradigm><arch>false</arch>"
              "<part_of_speech>NOU-C(number=pl)</part_of_speech><wordform>aanbiddertjes</wordform></paradigm></paradigm></diminutives></diminutives>"
              "<paradigm><paradigm><arch>false</arch><part_of_speech>NOU-C(number=sg)</part_of_speech><wordform>aanbidder</wordform></paradigm>"
              "<paradigm><arch>false</arch><part_of_speech>NOU-C(number=pl)</part_of_speech><wordform>aanbidders</wordform></paradigm></paradigm></found_lemmata>"
              "<found_lemmata><lemma>aanbidden</lemma><lemma_part_of_speech>VRB(finiteness=inf)</lemma_part_of_speech><pronunciation>'anbɪdən</pronunciation>"
              "</found_lemmata></root>")
    # the diminutive's gender, plural and sound are its own, and a word of another spelling is another word
    assert open_sources.taalunie_of(answer, "aanbidder") == ({"Masc", "Fem"}, {"aanbidders"}, ["?:/anˈbɪdər/", "?:/anˈbɪdɛr/"])
    assert open_sources.taalunie_of(answer, "aanbidden") == (set(), set(), ["?:/ˈanbɪdən/"])  # a verb has its stress only
    table = {"aanbidder": ({"Masc", "Fem"}, [(set(), "/anˈbɪdər/", True)], {"aanbidders"}, {"the Taalunie's word list"})}
    entry = {"lexemes": [{"lemma": "aanbidder", "pos": "NOUN", "grammar": {"gender": "Masc"}, "pronunciations": [{"variety": "nl-NL", "ipa": "/ˈaːmbɪdər/"}]}]}
    assert [(f["fact"], f["verdict"]) for f in witness.findings("nl", entry, table)] == [("gender", "agrees"), ("stressed syllable", "differs")]
    entry["lexemes"][0]["pronunciations"][0]["ipa"] = "/aːmˈbɪdər/"  # the list writes a for aː and n for m: set apart, it confirms and cannot contradict
    assert [(f["fact"], f["verdict"]) for f in witness.findings("nl", entry, table)] == [("gender", "agrees"), ("stressed syllable", "agrees")]


def test_asking_the_word_list_keeps_each_answer_and_asks_no_word_twice(tmp_path):
    import open_sources
    asked = []

    def fetch(word):
        asked.append(word)
        if word == "kapot":
            raise OSError("no answer")
        return f"<root>{word}</root>"

    assert open_sources.ask_taalunie(["weg", "kapot", "c/o"], tmp_path, pause=0, fetch=fetch) == 2
    assert open_sources.ask_taalunie(["weg", "kapot", "c/o", "huis"], tmp_path, pause=0, fetch=fetch) == 1
    assert asked == ["weg", "kapot", "c/o", "kapot", "huis"]  # the one that got no answer is asked again, the others never
    assert open_sources.taalunie_file(tmp_path, "c/o").read_text(encoding="utf-8") == "<root>c/o</root>"


def test_a_source_asked_by_the_word_is_asked_for_so_many_words_a_run_and_keeps_its_answers(tmp_path, monkeypatch):
    import open_sources
    written = []
    monkeypatch.setattr(open_sources, "write_facts", lambda name, *rest, **more: written.append(name))
    asked = []
    done, waiting = open_sources.ask_by_word("nl", ["fiets", "boek", "fiets", "huis"], 2, folder=tmp_path, fetch=lambda w: asked.append(w) or "<x/>", pause=0)
    assert (done, waiting, asked, written) == (2, 1, ["fiets", "boek"], ["nl.taalunie.facts.tsv"])
    assert open_sources.asked_by_word("nl", "boek", tmp_path) and not open_sources.asked_by_word("nl", "huis", tmp_path)
    assert open_sources.asked_by_word("pl", "dom", tmp_path)  # a language with no such source waits for nothing
    assert open_sources.ask_by_word("nl", ["fiets", "boek"], 5, folder=tmp_path, fetch=asked.append, pause=0) == (0, 0) and len(asked) == 2


def test_a_compound_cmudict_gives_two_main_stresses_is_said_either_way(tmp_path):
    import open_sources
    (tmp_path / "cmudict.dict").write_text("overactive OW1 V ER0 AE1 K T IH0 V\nwater W AO1 T ER0\n", encoding="latin-1")
    said = open_sources.cmudict(tmp_path / "cmudict.dict")
    assert said["overactive"] == ["/ˈoʊvɚˌæktɪv/", "/ˌoʊvɚˈæktɪv/"] and said["water"] == ["/wˈɔːtɚ/"]


def test_the_russian_editions_mark_of_a_secondary_stress_is_no_part_of_a_plural(tmp_path):
    import gzip
    import json
    import open_sources
    record = {"word": "техпаспорт", "lang_code": "ru", "pos": "noun", "tags": ["masculine"],
              "forms": [{"form": "тѐхпаспорта́", "tags": ["plural", "nominative"]}, {"form": "тѐхпа́спорта", "tags": ["singular", "genitive"]}]}
    with gzip.open(tmp_path / "ru.gz", "wt", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
    genders, _, plurals, _ = open_sources.native("ru", tmp_path / "ru.gz")
    assert plurals["техпаспорт"] == {"техпаспорта"} and genders["техпаспорт"] == {"Masc"}


def test_polish_notation_of_both_wiktionaries_is_brought_to_ours():
    # the nasal vowel with its glide or without, sz and cz as the Polish edition writes them, its long consonant
    # for our double one, its nasal vowel before n, and ń before a soft consonant written n or ɲ
    assert said("pl", "pl-PL", "/jɛ̃.ˈzɨk/", [(set(), "/jɛw̃ˈzɘk/")]) == ["agrees"]
    assert said("pl", "pl-PL", "/bɛʂ.ˈt͡ʂɛlnɨ/", [(set(), "/bɛʃˈt͡ʃɛlnɨ/")]) == ["agrees"]
    assert said("pl", "pl-PL", "/bɛɕ.ˈɕilnɨ/", [(set(), "/bɛɕˈːilnɨ/")]) == ["agrees"]
    assert said("pl", "pl-PL", "/al.ˈbaj̃skʲi/", [(set(), "/alˈbãj̃sʲci/")]) == ["agrees"]
    assert said("pl", "pl-PL", "/ali.ˈmɛɲt͡ɕaʂ/", [(set(), "/a.liˈmɛn.t͡ɕaʂ/")]) == ["agrees"]
    assert said("pl", "pl-PL", "/ˈt͡sɛnnik/", [(set(), "/ˈt͡sɛn.ɲik/")]) == ["differs"]  # a plain n before ń is a fault
    assert said("pl", "pl-PL", "/al.ˈkalɔjt/", [(set(), "/al.kaˈlɔ.it/")]) == ["differs"]


def test_swedish_and_turkish_notation_is_brought_to_ours():
    # Swedish: the mark of the word accent stands where the stress is and is no sound; a long consonant is not written by us
    assert witness.stress_place("/²ɡamːal/") == (0, 2) and witness.stress_place("/ba¹nɑːn/") == (1, 1)
    assert said("sv", "sv-SE", "/ˈɡa.mal/", [(set(), "/²ɡamːal/")]) == ["agrees"]
    assert said("sv", "sv-SE", "/ˈflɪ.ka/", [(set(), "/ˈflɪkːˌa/")]) == ["agrees"]
    assert said("sv", "sv-SE", "/ˈtɑːk/", [(set(), "/tak/")]) == ["differs"]  # the length of a vowel is a sound
    # Turkish: narrow vowels, and k before a front vowel written c or k
    assert said("tr", "tr-TR", "/baʃ.ɫa.ˈmak/", [(set(), "[bɑʃ.ɫɑˈmɑk]")]) == ["agrees"]
    assert said("tr", "tr-TR", "/ɟi.ˈbi/", [(set(), "/ɡiˈbi/")]) == ["agrees"]
    assert said("tr", "tr-TR", "/ˈcaɾ/", [(set(), "/ˈcaːɾ/")]) == ["differs"]


def test_a_swedish_noun_is_held_to_its_common_gender_and_its_indefinite_plural():
    plural = [{"form": "böcker", "features": {"Number": "Plur", "Definite": "Ind"}}, {"form": "böckerna", "features": {"Number": "Plur", "Definite": "Def"}}]
    assert verdicts("sv", entry("bok", grammar={"gender": "Com"}, forms=plural), table("bok", genders={"Com"}, plurals={"böcker"})) == {("gender", "agrees"), ("plural", "agrees")}
    assert verdicts("sv", entry("hus", grammar={"gender": "Com"}), table("hus", genders={"Neut"})) == {("gender", "differs")}
    assert verdicts("sv", entry("bok", forms=plural[1:]), table("bok", plurals={"böcker"})) == set()  # the definite plural is no headword plural
    # a Dutch de-word is masculine or feminine to its sources: nothing to compare
    assert verdicts("nl", entry("fiets", grammar={"gender": "Com"}), table("fiets", genders={"Fem", "Masc"})) == set()


def test_a_language_without_an_edition_of_its_own_is_read_out_of_another_edition(tmp_path):
    import gzip
    import json
    import open_sources
    records = [{"word": "вода", "lang_code": "uk", "pos": "noun", "tags": ["feminine"], "sounds": [{"ipa": "\\vo.ˈdʌ\\"}],
                "forms": [{"form": "вода́", "tags": ["singular", "nominative"]}, {"form": "во́ди", "tags": ["plural", "nominative"]}, {"form": "vodá", "tags": ["transliteration"]}]},
               {"word": "абсолют", "lang_code": "uk", "pos": "noun", "forms": [{"form": "-", "tags": ["plural", "nominative"]}, {"form": "?", "tags": ["plural"]}]},
               {"word": "bok", "lang_code": "sv", "pos": "noun", "tags": ["common"], "sounds": [{"ipa": "[…]"}],
                "forms": [{"form": "böcker", "tags": ["indefinite", "plural"]}, {"form": "böckerna", "tags": ["definite", "plural"]}]},
               {"word": "estudiante", "lang_code": "es", "pos": "noun", "tags": ["common"]},
               {"word": "eau", "lang_code": "fr", "pos": "noun", "tags": ["feminine"]}]
    with gzip.open(tmp_path / "fr.gz", "wt", encoding="utf-8") as f:
        f.write("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records))
    genders, heard, plurals, stressed = open_sources.native("uk", tmp_path / "fr.gz", edition="fr")
    assert ({w: g for w, g in genders.items() if g}, dict(plurals), dict(heard)) == ({"вода": {"Fem"}}, {"вода": {"води"}}, {"вода": ["?:/vo.ˈdʌ/"]})  # set apart: it confirms, and contradicts no sound
    assert dict(stressed) == {"вода": {"вода́"}, "води": {"во́ди"}}
    genders, heard, plurals, _ = open_sources.native("sv", tmp_path / "fr.gz", edition="fr")
    assert (dict(genders), dict(plurals), dict(heard)) == ({"bok": {"Com"}}, {"bok": {"böcker"}}, {})
    assert not open_sources.native("es", tmp_path / "fr.gz", edition="fr")[0]["estudiante"]  # "common" of a Spanish noun is no gender of ours
    # the Russian edition builds a Ukrainian plural by a template that knows no vowel change: its plurals are not taken
    record = {"word": "м’ясник", "lang_code": "uk", "pos": "noun", "tags": ["masculine"], "forms": [{"form": "м’ясники́", "tags": ["plural", "nominative"]}]}
    with gzip.open(tmp_path / "ru.gz", "wt", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
    genders, _, plurals, stressed = open_sources.native("uk", tmp_path / "ru.gz", edition="ru")
    assert (dict(genders), dict(plurals), dict(stressed)) == ({"м'ясник": {"Masc"}}, {}, {"м'ясники": {"м'ясники́"}})
    assert open_sources.native("uk", tmp_path / "ru.gz", edition="fr")[2] == {"м'ясник": {"м'ясники"}}


def test_a_table_built_again_with_nothing_new_is_left_as_it_was_and_lists_no_word_it_says_nothing_of(tmp_path, monkeypatch, capsys):
    import os
    import open_sources
    monkeypatch.setattr(open_sources, "HERE", tmp_path)
    (tmp_path / "wiktionary").mkdir()
    open_sources.write_facts("xx.native.facts.tsv", genders={"dom": {"Masc"}, "okno": set()}, plurals={"dom": {"domy"}})
    path = tmp_path / "wiktionary" / "xx.native.facts.tsv"
    assert path.read_text(encoding="utf-8") == "dom\tMasc\t\tdomy\n"
    os.utime(path, (1, 1))
    open_sources.write_facts("xx.native.facts.tsv", genders={"dom": {"Masc"}}, plurals={"dom": {"domy"}})
    assert path.stat().st_mtime == 1 and "(as it was)" in capsys.readouterr().out
    open_sources.write_facts("xx.native.facts.tsv", genders={"dom": {"Masc"}, "okno": {"Neut"}})
    assert path.stat().st_mtime != 1


def test_the_swedish_word_accent_is_held_against_a_dictionary_that_marks_it_and_against_the_mark_in_a_transcription(tmp_path, monkeypatch):
    import open_sources
    source = tmp_path / "folkets.xml"
    source.write_text('<word class="nn" lang="sv" value="flicka"><translation value="girl" />\n<phonetic soundFile="flicka.swf" value="²flIk:a" />\n</word>\n'
                      '<word value="komma" lang="sv" class="vb">\n<phonetic value="kÅm:er" soundFile="kommer.swf" />\n</word>\n'
                      '<word class="nn" lang="sv" value="komma">\n<phonetic soundFile="komma.swf" value="²kÅm:a" />\n</word>\n'
                      '<word class="nn" lang="sv" value="regel">\n<phonetic value="rE:gel" />\n</word>\n<word class="nn" lang="sv" value="regel">\n<phonetic value="²rE:gel" />\n</word>\n'
                      '<word class="nn" lang="sv" value="hus">\n<phonetic value="hu:s" />\n</word>\n<word class="nn" lang="sv" value="à la carte">\n<phonetic value="alakAr+t:" />\n</word>\n',
                      encoding="utf-8")
    accents = open_sources.folkets(source)  # a verb is transcribed in its present tense there and is left out; so are one syllable and two words
    assert dict(accents) == {("flicka", "NOUN"): {2}, ("komma", "NOUN"): {2}, ("regel", "NOUN"): {1, 2}}
    monkeypatch.setattr(open_sources, "HERE", tmp_path)
    monkeypatch.setattr(witness, "HERE", tmp_path)
    (tmp_path / "wiktionary").mkdir()
    open_sources.write_accents("sv.folkets.accent.tsv", accents)

    def girl(accent=None, pos="NOUN", lemma="flicka", ipa="/ˈflɪkːa/"):
        return {"headword": lemma, "lexemes": [{"lemma": lemma, "pos": pos, "pronunciations": [{"variety": "sv-SE", "ipa": ipa, **({"accent": accent} if accent else {})}], "senses": []}]}
    of = lambda entry, table=None: [(f["verdict"], f["was"], f["sources"]) for f in witness.findings("sv", entry, table or {}) if f["fact"] == "word accent"]  # noqa: E731
    assert of(girl(2)) == [("agrees", "2", 1)] and of(girl(1)) == [("differs", "1", 1)]
    assert of(girl()) == [("differs", "none", 1)]  # left out by a writer who was not sure, and a dictionary has it
    assert of(girl(1, pos="VERB")) == []  # the noun's accent says nothing of a verb spelt so
    assert of(girl(1, lemma="regel", ipa="/ˈreːɡɛl/")) == [("agrees", "1", 1)]  # the rule and the bolt: either
    assert of(girl(1, lemma="hus", ipa="/ˈhʉːs/")) == [] and of(girl(1, lemma="gammal", ipa="/ˈɡamːal/")) == []  # one syllable; a word no source has
    wiktionary = {"gammal": (set(), [(set(), "/²ɡamːal/", False)], set(), {"the English Wiktionary"}), "flicka": (set(), [(set(), "/²flɪkːa/", False)], set(), {"the English Wiktionary"})}
    assert of(girl(1, lemma="gammal", ipa="/ˈɡamːal/"), wiktionary) == [("differs", "1", 1)]  # the mark an edition writes into its transcription
    finding, = [f for f in witness.findings("sv", girl(1), wiktionary) if f["fact"] == "word accent"]
    assert finding["sources"] == 2 and finding["detail"] == "flicka sv-SE: accent 1, Folkets lexikon and Wiktionary: 2" and finding["of"] == "/ˈflɪkːa/"

