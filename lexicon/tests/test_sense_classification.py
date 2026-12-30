"""The two pilot catalogues have different leaf keys and independent rules."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sense_classification import instructions  # noqa: E402


def catalogue(axis, label):
    leaf = dict(id=label, scope="scope", examples=["one", "two"], boundary="limit")
    group = {"name": "Group", axis + "s": [leaf]}
    return {"axis": axis, "rules": f"Rules for {axis}", "groups": [group]}


def test_both_catalogues_keep_rules_examples_and_boundaries_in_the_pilot_format():
    prompt = instructions(catalogue("topic", "food"), catalogue("function", "offer"))
    assert prompt.endswith(
        "TOPIC RULES\nRules for topic\n# Group\nfood | scope | one, two | limit\n"
        "FUNCTION RULES\nRules for function\n# Group\noffer | scope | one, two | limit"
    )


def test_rejects_the_same_axis_twice():
    topics = catalogue("topic", "food")
    with pytest.raises(ValueError, match="function"):
        instructions(topics, topics)
