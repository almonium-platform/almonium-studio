"""The two manual lists in Entries use the proper name prompt and keep the regular queues unchanged."""
import hashlib
import json
import os
import runpy
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import claude_code_writer
import core_list
import lemma_gate
import lexicon_status
import prompting
import seat_writer


@pytest.mark.parametrize("lang", prompting.TARGET_LANGUAGES)
def test_name_lists_and_meters(lang, tmp_path, monkeypatch):
    # Only the main list ships with Studio. Each host makes its own book list.
    monkeypatch.setattr(lexicon_status, "HERE", tmp_path)
    main = prompting.list_path(tmp_path, "names", lang)
    main.parent.mkdir(parents=True)
    main.write_bytes(prompting.list_path(prompting.HERE, "names", lang).read_bytes())
    assert "booknames" not in {r["name"] for r in lexicon_status.list_progress(lang, set())}
    prompting.list_path(tmp_path, "booknames", lang).write_text(json.dumps([
        {"headword": "ExampleName", "zipf": 3.5, "set": f"booknames-{lang}"}]))
    names = set(prompting.NAME_LISTS)
    meters = {r["name"]: r for r in lexicon_status.list_progress(lang, {"kansas"})}
    assert set(meters).intersection(prompting.NAME_LISTS) == names
    seen = set()
    for name in names:
        path = prompting.list_path(tmp_path, name, lang)
        rows = json.loads(path.read_text(encoding="utf-8"))
        assert len(rows) == meters[name]["words"] > 0
        for row in rows:
            word = row["headword"]
            assert word.strip() and word.lower() not in seen
            seen.add(word.lower())
            assert row["set"] == path.stem and isinstance(row["zipf"], (int, float))
            if name == "names":
                assert row["zipf"] >= 3
        system = prompting.list_prompt(lang, name)
        assert f"established {prompting.LANG_NAME[lang]} uses" in system
        assert "no unrelated proper names," in system
    if lang == "en":
        assert meters["names"]["done"] == 1
        assert {"kansas", "paris", "maria", "carmen", "drew"} <= seen


def test_names_do_not_enter_the_ordinary_queue(tmp_path, monkeypatch):
    monkeypatch.setattr(core_list, "HERE", tmp_path)
    lists = tmp_path / "headwords"
    (lists / "names").mkdir(parents=True)
    for name, word in [("names", "Kansas"), ("booknames", "Funes"), ("all", "have")]:
        prompting.list_path(tmp_path, name, "en").write_text(json.dumps([{"headword": word, "zipf": 4}]))
    assert core_list.queued("en") == {"have": 4}


def test_written_names_skip_both_casings_only_for_dictionary_runs(tmp_path, monkeypatch):
    monkeypatch.setattr(prompting, "dictionary_folders", lambda lang: [tmp_path])
    (tmp_path / "matusalém.json").write_text('{"lexemes":[{"lemma":"Matusalém","pos":"PROPN"}]}')
    path = prompting.list_path(tmp_path, "booknames", "pt")
    path.parent.mkdir(parents=True)
    path.write_text('[{"headword":"Matusalém"}]')
    assert not prompting.list_rows(tmp_path, "booknames", "pt", for_dictionary=True)
    assert prompting.list_rows(tmp_path, "booknames", "pt", for_dictionary=False)


@pytest.mark.parametrize("name", ["names", "booknames", "books"])
def test_entries_claude_writer_only_opens_the_name_gate_for_name_lists(monkeypatch, tmp_path, name):
    monkeypatch.setattr(lemma_gate, "_names", False)
    monkeypatch.setattr(lemma_gate, "require", lambda languages: None)
    monkeypatch.setattr(lemma_gate, "load", lambda lang: {"Kansas": ("AN", ())})
    monkeypatch.setattr(claude_code_writer, "HERE", tmp_path)
    monkeypatch.setattr(prompting, "dictionary_folders", lambda lang: [])
    path = prompting.list_path(tmp_path, name, "en")
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps([{"headword": "Kansas", "set": path.stem, "zipf": 4.37}]))
    write = Mock()
    monkeypatch.setattr(claude_code_writer, "write_one", write)
    monkeypatch.setattr(sys, "argv", ["writer", "--headwords", name, "--langs", "en"])
    claude_code_writer.main()
    write.assert_called_once()
    system = write.call_args.args[3]
    if name == "books":
        assert lemma_gate.verdict("en", "Kansas").skip
        assert system == prompting.system_prompt("en")
    else:
        assert not lemma_gate.verdict("en", "Kansas").skip
        assert "Include PROPN" in system
        if prompting.PROMPT_VERSION == "v4.35":
            # The pilot's eight cached requests depend on the exact English instructions.
            assert hashlib.sha256(system.encode()).hexdigest() == "939fc2a08dda1189e454099d014146e0b1fb36c881cfba67a7387699787958f9"


def test_entries_seat_writer_uses_the_same_rules(monkeypatch, tmp_path):
    write = Mock(return_value="written")
    monkeypatch.setattr(seat_writer, "write_one", write)
    monkeypatch.setattr(seat_writer, "OUT", tmp_path)
    monkeypatch.setattr(sys, "argv", ["writer", "--seat", "agy:neon:medium", "--out", "review-example",
                                     "--headwords", "names", "--langs", "en", "--words", "Kansas"])
    seat_writer.main()
    write.assert_called_once()
    assert write.call_args.args[2] == prompting.list_prompt("en", "names")


def test_host_can_find_a_revised_name_list(tmp_path, monkeypatch):

    newer = runpy.run_path(str(prompting.HERE / "host/reconcile-writers"))["list_is_newer"]
    monkeypatch.setitem(newer.__globals__, "CHECKOUT", tmp_path)
    monkeypatch.setitem(newer.__globals__, "LOGS", tmp_path)
    log = tmp_path / "writer-7.log"
    log.write_text("done\n")
    os.utime(log, (100, 100))
    for name in prompting.NAME_LISTS:
        path = prompting.list_path(tmp_path / "lexicon", name, "en")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("[]")
        assert newer({"id": 7, "env": f"ARGS=--model opus --headwords {name} --langs en"})
