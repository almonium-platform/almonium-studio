"""The status page's list meters: how deep each list goes and how much of it has an entry."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import lexicon_status  # noqa: E402


def test_a_list_counts_its_words_with_an_entry_and_how_deep_it_goes(tmp_path, monkeypatch):
    monkeypatch.setattr(lexicon_status, "HERE", tmp_path)
    lists = tmp_path / "headwords"
    lists.mkdir()
    rows = [{"headword": "Haus", "zipf": 5.1}, {"headword": "Zirbeldrüse", "zipf": 2.25}, {"headword": "Wühlmaus", "zipf": 2.3}]
    (lists / "healthy-de.json").write_text(json.dumps(rows))
    (lists / "rewrite-de.json").write_text(json.dumps([{"headword": "gehen", "zipf": 6.0}]))
    (lists / "doubtful-de.json").write_text(json.dumps(rows))  # nobody runs it: no meter

    progress = lexicon_status.list_progress("de", {"haus", "gehen"})

    assert progress == [
        {"name": "healthy", "words": 3, "done": 1, "top_zipf": 5.1, "deepest_zipf": 2.25},
        {"name": "rewrite", "words": 1, "done": 1, "top_zipf": 6.0, "deepest_zipf": 6.0},
    ]


def test_reports_extra_dictionary_languages_and_separate_pilot_progress(tmp_path, monkeypatch):
    monkeypatch.setattr(lexicon_status, "HERE", tmp_path)
    monkeypatch.setattr(lexicon_status, "OUT", tmp_path / "out")
    monkeypatch.setattr(lexicon_status, "STATUS", tmp_path / "out/status")
    monkeypatch.setattr(lexicon_status, "TARGET_LANGUAGES", ("en",))
    for folder in ("test-v4/uk", "test-v4/ru", "review-pilot/nl"):
        path = tmp_path / "out" / folder
        path.mkdir(parents=True)
        (path / "word.json").write_text('{"error":"fixture"}')
    (tmp_path / "headwords").mkdir()
    for lang in ("nl","pl"):
        (tmp_path / f"headwords/pilot-{lang}.json").write_text('[{"headword":"word"}]')
    rows = {row["lang"]:row for row in lexicon_status.build("all")["languages"]}
    assert rows["uk"]["entries"] == rows["ru"]["entries"] == 1
    assert rows["nl"]["entries"] == 0 and rows["nl"]["pilot_done"] == 1
    assert rows["pl"]["entries"] == rows["pl"]["pilot_done"] == 0


def test_demand_loader_reads_only_the_selected_language(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import Mock
    import demand_list

    monkeypatch.setitem(sys.modules, "wordfreq", SimpleNamespace(
        available_languages=lambda: {"en"}, zipf_frequency=lambda word,lang: 3.14))
    monkeypatch.setenv("ALMONIUM_GATEWAY_URL", "https://example.test/api/v1")
    monkeypatch.setattr(demand_list, "publisher_secret", lambda: "fixture")
    get = Mock(return_value=Mock(json=lambda:[{"headword":"look up","zipf":None}]))
    monkeypatch.setattr(demand_list.requests, "get", get)
    assert demand_list.read_demand("en")[0]["zipf"] == 3.14
    assert get.call_args.args[0] == "https://example.test/api/v1/internal/demand/en/"
