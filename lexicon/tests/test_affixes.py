import sys
from pathlib import Path

import pytest
from jsonschema import ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import affixes  # noqa: E402


def test_catalogue_and_service_agree():
    checked = affixes.text()
    if affixes.PUBLISHED.exists():
        assert affixes.PUBLISHED.read_text(encoding="utf-8") == checked


def test_one_form_can_have_multiple_uses_but_only_one_entry():
    entry = next(e for e in affixes.read("affixes.json") if e["form"] == "un-")
    assert {p["baseClass"] for p in entry["patterns"]} == {"verb", "adjective"}
    with pytest.raises(ValueError, match="Repeated affix"):
        affixes.validate([entry, entry])


@pytest.mark.parametrize(
    "patch", [{"form": "un"}, {"form": "-un"}, {"kind": "suffix"}, {"lexemes": []}]
)
def test_affixes_have_a_direction_and_their_own_shape(patch):
    entry = next(e for e in affixes.read("affixes.json") if e["form"] == "un-")
    with pytest.raises(ValidationError):
        affixes.validate([entry | patch])


def test_productivity_and_distinct_examples_are_required_for_each_use():
    entry = affixes.read("affixes.json")[0]
    pattern = entry["patterns"][0]
    pattern["productivity"] = " "
    with pytest.raises(ValidationError):
        affixes.validate([entry])
    pattern["productivity"] = "Works with many adjectives."
    pattern["examples"][1]["word"] = pattern["examples"][0]["word"]
    with pytest.raises(ValueError, match="Repeated or unchanged"):
        affixes.validate([entry])


def test_review_levels_belong_to_individual_patterns():
    entries = affixes.read("affixes.json")
    assert len({e["language"] for e in entries}) >= 15
    paired = next(e for e in entries if e["language"] == "de" and e["form"] == "ge-...-t")
    assert paired["kind"] == "circumfix"
    assert paired["patterns"][0]["level"] in {"productive", "restricted", "recognition"}
    paired["patterns"][0]["level"] = "frequent"
    with pytest.raises(ValidationError):
        affixes.validate([paired])


def test_reviewed_patterns_distinguish_result_classes_and_directions():
    entries = {(e["language"], e["form"]): e for e in affixes.read("affixes.json")}

    def uses(language, form):
        return {(p["baseClass"], p["resultClass"]) for p in entries[language, form]["patterns"]}

    assert {("verb", "verb"), ("noun", "noun"), ("noun", "adverb")} <= uses("en", "under-")
    assert {("verb", "noun"), ("verb", "adjective")} <= uses("en", "-ing")
    assert ("verb", "adjective") in uses("en", "-ed")
    assert any(
        base.startswith("noun") and result == "adjective" for base, result in uses("en", "-ed")
    )
    assert ("verb", "noun") in uses("en", "-or")
    assert ("verbe", "adjectif") in uses("fr", "-eur")
    assert ("существительное", "прилагательное") in uses("ru", "-ист")
    assert ("глагол совершенного вида", "глагол несовершенного вида") in uses("ru", "-ва")
    assert ("дієслово доконаного виду", "дієслово недоконаного виду") in uses("uk", "-увати")
    countable = next(
        p
        for p in entries["de", "-heit"]["patterns"]
        if any(e["word"] == "Peinlichkeit" for e in p["examples"])
    )
    assert countable["level"] == "restricted"
