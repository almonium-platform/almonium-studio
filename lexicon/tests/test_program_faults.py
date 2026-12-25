"""A check that cannot load its own program stops the run; it never answers for the entry (22 December 2026)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import in_place  # noqa: E402
import note_pass  # noqa: E402
import repair_v4  # noqa: E402

ENTRY = {"headword": "lamp", "lexemes": [{"lemma": "lamp"}]}


def raising(error):
    def call(*args, **kwargs):
        raise error

    return call


@pytest.mark.parametrize("fault", [ImportError("a table is not there yet"), FileNotFoundError("no index"), SyntaxError("half-made")])
def test_a_program_fault_stops_the_checks_that_decide_whether_a_changed_entry_is_written(monkeypatch, tmp_path, fault):
    # the new entry and the old one would both have looked unsound, and "write unless the new one is worse" wrote
    path = tmp_path / "claude" / "en" / "lamp.json"
    monkeypatch.setattr(repair_v4, "cleaned", raising(fault))
    with pytest.raises(type(fault)):
        note_pass.healthy("en", path, ENTRY)
    monkeypatch.setattr(in_place.ingest_v4, "clean_entry", raising(fault))
    with pytest.raises(type(fault)):
        in_place.refused("en", ENTRY, {})
    assert isinstance(fault, repair_v4.PROGRAM_FAULTS)


def test_an_entry_the_rules_cannot_read_is_still_answered_for(monkeypatch, tmp_path):
    path = tmp_path / "claude" / "en" / "lamp.json"
    monkeypatch.setattr(repair_v4, "cleaned", raising(KeyError("lexemes")))
    assert note_pass.healthy("en", path, ENTRY) is False
    monkeypatch.setattr(in_place.ingest_v4, "clean_entry", raising(KeyError("lexemes")))
    assert in_place.refused("en", ENTRY, {}) is True
