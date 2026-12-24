"""The rows the backend's index of spellings is loaded with, on a hand-made index. Run from the repository root:
    scripts/.venv/bin/python -m pytest lexicon/tests -q
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import lemma_gate  # noqa: E402
import publish_spellings  # noqa: E402


@pytest.fixture
def index(tmp_path, monkeypatch):
    (tmp_path / "wiktionary").mkdir()
    (tmp_path / "wiktionary" / "en.tsv").write_text(
        "walked\tF\twalk\t\n"
        "walk\tL\t\tnoun,verb\n"
        "parking\tFL\tpark\tnoun\n"
        "paris\tF\tpari\t\n"
        "Paris\tLMN\t\tname\n"
        "pari\tA\t\t\n"
        "recieve\tX\t\t\n"
        "David\tLMN\t\tname,noun\n"
        "McDonald\tN\t\tname\n"
        "-ness\tP\t\tsuffix\n",
        encoding="utf-8")
    (tmp_path / "wiktionary" / "de.tsv").write_text(
        "haus\tF\thausen\t\n"
        "Haus\tLN\t\tname,noun\n"
        "gehst\tF\tgehen\t\n",
        encoding="utf-8")
    (tmp_path / "wiktionary" / "fr.tsv").write_text("David\tLN\t\tname\nétait\tF\têtre\t\n", encoding="utf-8")
    monkeypatch.setattr(lemma_gate, "INDEX", tmp_path / "wiktionary")
    lemma_gate.load.cache_clear()
    lemma_gate.kinds.cache_clear()
    yield tmp_path
    lemma_gate.load.cache_clear()
    lemma_gate.kinds.cache_clear()


def rows(lang):
    return {row["spelling"]: row for row in publish_spellings.rows(lang)}


def test_a_form_names_its_word_and_a_word_of_its_own_is_fit(index):
    english = rows("en")
    assert english["walked"] == {"spelling": "walked", "word": None, "flags": "F", "lemmas": ["walk"], "unfit": "form"}
    assert english["walk"]["unfit"] is None and english["walk"]["word"] == "walk"
    assert english["parking"]["unfit"] is None and english["parking"]["lemmas"] == ["park"]


def test_a_spelling_is_keyed_in_lower_case_and_keeps_how_the_word_is_written(index):
    german = rows("de")
    assert set(german) == {"haus", "gehst"}
    assert german["haus"]["word"] == "Haus" and german["haus"]["unfit"] is None
    assert german["haus"]["lemmas"] == ["hausen"] and set(german["haus"]["flags"]) == {"F", "L", "N"}


def test_a_form_that_is_a_name_with_a_capital_says_so(index):
    paris = rows("en")["paris"]
    assert paris["unfit"] == "form" and paris["lemmas"] == ["pari"] and "n" in paris["flags"]
    assert "n" not in rows("en")["walked"]["flags"]


def test_names_shortenings_and_pieces_are_named(index):
    english = rows("en")
    assert english["david"]["unfit"] == "name"
    assert english["mcdonald"]["unfit"] == "name" and english["mcdonald"]["word"] is None
    assert english["recieve"]["unfit"] == "shortened"
    assert english["-ness"]["unfit"] == "fragment"
    assert english["pari"]["unfit"] == "alternative"


def test_a_word_whose_every_sense_is_a_name_is_a_name(index):
    # the French index has David as a lemma with no person-or-place gloss; a headword list would still not write it
    assert rows("fr")["david"]["unfit"] == "name"
    assert rows("fr")["était"]["lemmas"] == ["être"]


def test_publishing_releases_each_index_before_loading_the_next(index, monkeypatch):
    original = publish_spellings.rows
    seen = []

    def checked_rows(lang):
        assert lemma_gate.load.cache_info().currsize == lemma_gate.kinds.cache_info().currsize == 0
        seen.append(lang)
        yield from original(lang)

    monkeypatch.setattr(sys, "argv", ["publish_spellings.py", "--langs", "en,de,fr", "--backend", "unused", "--dry-run"])
    monkeypatch.setattr(publish_spellings, "rows", checked_rows)
    publish_spellings.main()
    assert seen == ["en", "de", "fr"]
