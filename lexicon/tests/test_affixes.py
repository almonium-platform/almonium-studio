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


@pytest.mark.parametrize("patch", [{"form": "un"}, {"form": "-un"}, {"kind": "suffix"}, {"lexemes": []}])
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
