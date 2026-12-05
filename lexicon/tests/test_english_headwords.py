import json
import math
from pathlib import Path


def test_english_generation_list_keeps_ranked_multiword_headwords():
    path = Path(__file__).resolve().parents[1] / "headwords" / "all-en.json"
    rows = json.loads(path.read_text(encoding="utf-8"))
    by_word = {row["headword"]: row for row in rows}
    for word in ("look up", "put up with", "go the extra mile", "by the way"):
        assert by_word[word]["set"] == "all-en"
    frequencies = [row["zipf"] for row in rows]
    assert frequencies == sorted(frequencies, reverse=True)
    for source, size in (("bnc-gardner-davies", 100_000_000), ("streusle", 49_471)):
        words = [row for row in rows if row.get("source") == source]
        assert words
        for row in words:
            assert row["zipf"] == round(math.log10(row["count"] * 1e9 / size), 2)
            if source == "streusle":
                assert 2 <= row["documents"] <= row["count"]
