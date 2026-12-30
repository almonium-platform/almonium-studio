import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import lemma_gate
import prepare_writer
import prompting
import repair_v4


@pytest.mark.parametrize(("lang", "headword", "pronunciation"), [
    ("nl", "huis", {"variety": "nl-NL", "ipa": "/ɦœys/"}),
    ("pl", "kot", {"variety": "pl-PL", "ipa": "/kɔt/"}),
    ("ko", "집", {"variety": "ko-KR", "ipa": "/tɕip/"}),
    ("zh", "學生", {"variety": "zh-TW", "reading": "xuéshēng", "notation": "pinyin"}),
])
def test_pilot_inputs_and_publication_shape(lang, headword, pronunciation, tmp_path, monkeypatch):
    index = tmp_path / "pilots"
    index.mkdir()
    rows = json.loads((prompting.HERE / "headwords" / f"pilot-{lang}.json").read_text())
    (index / f"{lang}.tsv").write_text("".join(f"{row['headword']}\tL\t\tnoun\n" for row in rows))
    monkeypatch.setattr(lemma_gate, "INDEX", tmp_path)
    lemma_gate.load.cache_clear()
    try:
        assert prepare_writer.prepare(lang)["headwords"] == len(rows) > 0
    finally:
        lemma_gate.load.cache_clear()
    assert (lang in prompting.PILOT_LANGUAGES) == (lang in {"ko", "zh"})
    assert set(prompting.VARIETIES[lang]) <= repair_v4.BACKEND_VARIETIES
    entry = {"language": lang, "headword": headword, "lexemes": [{"lemma": headword, "pos": "NOUN",
             "kind": "word", "pronunciations": [pronunciation],
             "senses": [{"definition": "fixture definition", "example": "fixture example", "cefr": "A1"}]}]}
    assert repair_v4.faults(lang, entry) == []


def test_dictionary_languages_match_through_publication():
    import ingest_v4
    from almonium_studio.dictionary import lexicon_writers

    targets = prompting.TARGET_LANGUAGES
    assert set(targets) == set("en de fr es it pt uk ru pl nl sv tr".split())
    assert targets == ingest_v4.LANGS == repair_v4.LANGS == lexicon_writers.LANGUAGES
    assert prompting.PILOT_LANGUAGES == lexicon_writers.PILOT_LANGUAGES
    prompting.require_pilot_folder(targets, "", for_dictionary=True)


def test_pilot_cannot_write_to_a_published_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(prompting, "OUT", tmp_path / "out")
    folder = tmp_path / "out" / "review-existing"
    folder.mkdir(parents=True)
    (folder / prompting.SPOKEN_FOR).touch()
    for name in ("", "review-existing", "review-test/../published"):
        with pytest.raises(SystemExit):
            prompting.require_pilot_folder(["zh"], name)
    with pytest.raises(SystemExit):
        prompting.require_pilot_folder(["ko"], "review-new", for_dictionary=True)
    prompting.require_pilot_folder(["zh"], "review-new")
