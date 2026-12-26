"""Which words of our books are queued for the writers, and which are not missing words at all."""
import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import book_list  # noqa: E402
import lemma_gate  # noqa: E402
import native_index  # noqa: E402

TABLES = {
    "de": {"Schulter": ("L", (), "noun"), "Tuch": ("L", (), "noun"), "Garten": ("L", (), "noun"), "Tor": ("L", (), "noun"),
           "beklommen": ("L", (), "adj"), "vierhundert": ("L", (), "num"), "funkeln": ("L", (), "verb"), "Renate": ("N", (), "name"),
           "Buch": ("L", (), "noun"), "Rücken": ("L", (), "noun"), "Buchrücken": ("L", (), "noun")},
    "en": {"dishevelled": ("FL", ("dishevel",), "adj"), "dishevel": ("L", (), "verb"), "pastrycook": ("L", (), "noun"),
           "mumble": ("L", (), "verb"), "mumbled": ("F", ("mumble",), ""), "to-morrow": ("L", (), "adv"), "twenty-four": ("L", (), "num")},
    "it": {"salutandolo": ("L", (), "verb"), "guaire": ("L", (), "verb"), "appisolarsi": ("L", (), "verb")},
    "fr": {"dire": ("L", (), "verb"), "abat-jour": ("L", (), "noun")},
}
NATIVE = {"gutmütigkeit": ("L", (), "Gutmütigkeit"), "schultertuch": ("L", (), "Schultertuch"), "funkelnden": ("F", ("funkelnd",), "funkelnden"),
          "funkelnd": ("F", ("funkeln",), "funkelnd"), "streitigkeit": ("L", (), "Streitigkeit"), "streitigkeiten": ("F", ("Streitigkeit",), "Streitigkeiten")}


@pytest.fixture
def shelf(monkeypatch):
    monkeypatch.setattr(lemma_gate, "load", lambda lang: {w: (f, a) for w, (f, a, _) in TABLES[lang].items()})
    monkeypatch.setattr(lemma_gate, "kinds", lambda lang: {w: frozenset(p.split(",")) for w, (_, _, p) in TABLES[lang].items() if p})
    monkeypatch.setattr(lemma_gate, "covered", lambda lang, word: [])
    monkeypatch.setattr(book_list, "native", lambda: NATIVE)
    return lambda lang, *taken: book_list.Shelf(lang, set(taken))


def test_a_form_is_queued_as_its_base_word_and_not_at_all_when_that_has_an_entry(shelf):
    assert book_list.fate(shelf("en"), "mumbled", 1) == (None, "mumble")
    assert book_list.fate(shelf("en", "mumble"), "mumbled", 1) == ("form", None)
    assert book_list.fate(shelf("en", "mumble"), "mumble", 1) == ("have", None)
    assert book_list.fate(shelf("de", "funkeln"), "funkelnden", 1) == ("form", None)  # by way of funkelnd


def test_a_german_word_only_its_own_wiktionary_has_is_queued_with_its_capital(shelf):
    assert book_list.fate(shelf("de"), "gutmütigkeit", 1) == (None, "Gutmütigkeit")
    assert book_list.fate(shelf("de"), "streitigkeiten", 1) == (None, "Streitigkeit")


def test_a_german_compound_that_reads_as_its_parts_is_no_missing_word(shelf):
    german = shelf("de", "schulter", "tuch", "garten", "tor", "buch", "rücken")
    assert german.split("schultertuch") == ("schulter", "tuch")
    assert book_list.fate(german, "gartentuch", 40) == ("parts", None)  # no dictionary lists it, however often it is met
    assert book_list.fate(german, "schultertuch", 2) == ("parts", None)
    assert book_list.fate(german, "schultertuch", book_list.COMPOUND_BOOKS) == (None, "Schultertuch")
    assert book_list.fate(german, "buchrücken", 1) == (None, "Buchrücken")  # the English Wiktionary has it
    assert book_list.fate(shelf("de"), "schultertuch", 1) == (None, "Schultertuch")  # its parts have no entries


def test_names_numbers_letters_and_verbs_with_a_pronoun_are_left_out(shelf):
    assert book_list.fate(shelf("en"), "harker", 9, capitals=30, lower=0) == ("name", None)
    assert book_list.fate(shelf("de"), "renate", 9) == ("name", None)
    assert book_list.fate(shelf("en"), "twenty-four", 9) == ("number", None)
    assert book_list.fate(shelf("de"), "vierhundert", 9) == ("number", None)
    assert book_list.fate(shelf("en"), "x", 9) == ("unfit", None)
    assert book_list.fate(shelf("fr", "dire"), "dit-il", 9) == ("joined", None)
    assert book_list.fate(shelf("fr"), "abat-jour", 9) == (None, "abat-jour")
    assert book_list.fate(shelf("it"), "salutandolo", 9) == ("joined", None)
    assert book_list.fate(shelf("it"), "appisolarsi", 1) == (None, "appisolarsi")


def test_an_older_spelling_with_a_hyphen_is_the_word_without_it(shelf):
    assert book_list.fate(shelf("en", "tomorrow"), "to-morrow", 9) == ("have", None)


def test_the_list_puts_the_words_of_most_books_first_and_adds_up_the_forms(shelf):
    spellings = {"mumbled": [3, 0, 2], "Mumble": [1, 1, 1], "pastrycook": [9, 0, 1], "qwxz": [2, 0, 1]}
    rows, report = book_list.make(shelf("en"), spellings)
    assert [(r["headword"], r["uses"], r["books"]) for r in rows] == [("mumble", 4, 2), ("pastrycook", 9, 1)]
    assert all({"headword", "zipf", "set"} <= set(r) for r in rows)  # what the writers ask of a row
    assert report["left_out"]["unknown"][0]["word"] == "qwxz" and report["kinds"]["queued"]["spellings"] == 3


def test_a_held_language_and_a_machine_without_entries_make_no_list(monkeypatch, tmp_path):
    file = tmp_path / "s.json"
    for lang, said in (("pt", "held"), ("en", "no en entries")):
        file.write_text(json.dumps({"language": lang, "texts": 1, "words": {"a": [1, 0, 1]}}))
        monkeypatch.setattr(sys, "argv", ["book_list.py", "--lang", lang, "--spellings", str(file)])
        monkeypatch.setattr(book_list, "dictionary_folders", lambda *_: [])
        with pytest.raises(SystemExit, match=said):
            book_list.main()


def test_the_german_wiktionary_is_read_as_words_forms_and_names():
    lines = [json.dumps(r) for r in (
        {"word": "Streitigkeit", "pos": "noun", "senses": [{"glosses": ["Auseinandersetzung"]}],
         "forms": [{"form": "Streitigkeiten", "tags": ["nominative", "plural"]}, {"form": "die Streitigkeit", "tags": ["nominative", "singular"]}]},
        {"word": "hinunterging", "pos": "verb", "senses": [{"tags": ["form-of"], "form_of": [{"word": "hinuntergehen"}], "glosses": ["..."]}]},
        {"word": "Renate", "pos": "name", "senses": [{"glosses": ["weiblicher Vorname"]}]},
        {"word": "auf jeden Fall", "pos": "phrase", "senses": [{"glosses": ["..."]}]})]
    assert native_index.read([*lines, "{broken"]) == [
        ("Streitigkeit", "L", None), ("Streitigkeiten", "F", "Streitigkeit"), ("hinunterging", "F", "hinuntergehen"), ("Renate", "N", None)]


def host_program(name):
    loader = importlib.machinery.SourceFileLoader(name.replace("-", "_"), str(ROOT / "host" / name))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    before, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    try:
        loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = before
    return module


def test_a_finished_writer_starts_again_only_when_its_list_was_made_after_it_ended(monkeypatch, tmp_path):
    host = host_program("reconcile-writers")
    monkeypatch.setattr(host, "CHECKOUT", tmp_path)
    monkeypatch.setattr(host, "LOGS", tmp_path)
    made, log = tmp_path / "lexicon" / "headwords" / "books-de.json", tmp_path / "writer-7.log"
    writer = {"id": 7, "env": "SCRIPT=seat_writer.py\nARGS=--seat agy:x:medium --headwords books --langs de --workers 1\n"}
    assert not host.list_is_newer(writer)  # neither file is there
    made.parent.mkdir(parents=True)
    made.write_text("[]")
    log.write_text("done\n")
    os.utime(made, (100, 100)), os.utime(log, (200, 200))
    assert not host.list_is_newer(writer)
    os.utime(made, (300, 300))
    assert host.list_is_newer(writer)


def test_the_host_program_and_the_list_agree_on_the_languages():
    assert set(host_program("list-book-words").LANGUAGES) == set(book_list.LANGUAGES) - set(book_list.HELD)


def test_a_release_in_the_middle_does_not_cost_a_language_its_night(monkeypatch):
    host = host_program("list-book-words")
    asked, up = [], iter(["blue", None, "green", "green"])
    now = {"web": "blue"}

    def web():
        now["web"] = next(up, "green")
        return now["web"]

    def docker(command, **given):
        asked.append(command[2])
        gone = command[2] == "blue"
        return subprocess.CompletedProcess(command, 1 if gone else 0, "" if gone else "1 writers", "No such container")

    monkeypatch.setattr(host, "web_container", web)
    monkeypatch.setattr(host.subprocess, "run", docker)
    monkeypatch.setattr(host.time, "sleep", lambda seconds: None)
    assert host.in_the_studio("python", "manage.py", "x").stdout == "1 writers"
    assert asked == ["blue", "green"]

    # a command a standing container refuses is not asked again
    monkeypatch.setattr(host, "web_container", lambda: "blue")
    asked.clear()
    assert host.in_the_studio("python", "manage.py", "x").returncode == 1 and asked == ["blue"]
