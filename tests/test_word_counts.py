from __future__ import annotations

from collections import Counter

import pytest

from almonium_studio.processing import word_counts
from almonium_studio.processing.lexical import WordTally
from almonium_studio.processing.word_counts import count_words

RANKS = {"the": 1, "count": 900, "go": 40, "lantern": 7000, "london": 600}


def _count(counts, *, proper=None, capitalised=None, sentences=0):
    tally = WordTally(
        "en",
        sentences=sentences,
        counts=Counter(counts),
        proper=Counter(proper or {}),
        capitalised=Counter(capitalised or {}),
        frequencies={word: float(index) for index, word in enumerate(counts)},
    )
    words = list(counts)
    return count_words(tally, rank_lookup=lambda zipf, language: RANKS.get(words[int(zipf)]))


def test_each_headword_keeps_its_count_and_rank() -> None:
    result = _count({"the": 6, "go": 3, "lantern": 1}, sentences=2)

    assert result["counts"] == {"the": [6, 1], "go": [3, 40], "lantern": [1, 7000]}
    profile = result["profile"]
    assert (profile["words"], profile["headwords"], profile["sentenceWords"]) == (10, 3, 5.0)


def test_the_share_grows_with_the_vocabulary() -> None:
    profile = _count({"the": 95, "count": 3, "lantern": 2})["profile"]
    shares = {row["words"]: row["share"] for row in profile["coverage"]}

    assert (shares[500], shares[1000], shares[8000]) == (0.95, 0.98, 1.0)
    assert (profile["wordsFor95"], profile["wordsFor98"]) == (1, 900)


def test_a_name_is_nobodys_vocabulary() -> None:
    profile = _count(
        {"the": 5, "harker": 5, "count": 5},
        proper={"harker": 4},
        # "Count" is written with a capital all through Dracula and is still a word to know
        capitalised={"harker": 5, "count": 5},
    )["profile"]

    assert (profile["words"], profile["names"], profile["headwords"]) == (15, 5, 2)


def test_a_place_the_frequency_list_knows_well_is_still_a_name() -> None:
    result = _count({"the": 5, "london": 5}, proper={"london": 5})
    assert "london" not in result["counts"]


def test_a_compound_is_as_hard_as_its_hardest_part(monkeypatch) -> None:
    listed = {"gericht": 4.6, "sache": 5.0, "gerichts": 4.0}
    monkeypatch.setattr(word_counts, "_frequency_list", lambda language: (listed, []))

    assert word_counts.compound_frequency("gerichtssache", "de") == 4.6
    assert word_counts.compound_frequency("gerichtsdiener", "de") == 0.0
    # English writes its compounds apart
    assert word_counts.compound_frequency("gerichtssache", "en") == 0.0


def test_words_no_list_has_leave_the_target_unanswered() -> None:
    profile = _count({"the": 90, "wutherin": 10})["profile"]
    assert (profile["wordsFor95"], profile["wordsFor98"]) == (None, None)
    assert profile["coverage"][-1]["share"] == 0.9


def test_a_text_without_words_has_no_shares() -> None:
    profile = _count({})["profile"]
    assert profile["coverage"] == [] and profile["wordsFor98"] is None


def test_ranks_come_from_the_whole_language() -> None:
    pytest.importorskip("wordfreq")
    pytest.importorskip("simplemma")
    from almonium_studio.processing.word_counts import frequency_rank

    assert frequency_rank(7.7, "en") <= 5 < frequency_rank(4.0, "en") < frequency_rank(3.0, "en")
    assert frequency_rank(0.0, "en") is None
