import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ownership
import publication_audit as audit


def test_the_key_preserves_case_pos_and_homographs():
    records = {word: [[[lemma, pos, n]], []] for word, lemma, pos, n in [
        ("Polish", "Polish", "ADJ", 1), ("polish", "polish", "ADJ", 1),
        ("other", "Polish", "NOUN", 1), ("another", "Polish", "ADJ", 2)]}
    assert ownership.report(records)["overlaps"] == []


def test_a_hidden_name_is_new_once_retried_and_cleared_only_by_a_real_lookup(tmp_path, monkeypatch):
    path = tmp_path / "audit.json"
    inventory = {"en": {"names": {"Kansas": [["Kansas", 1, []]]},
                        "overlaps": [["Andaman", "PROPN", 1, ["Andaman", "andaman"]]]}}
    replies = iter([{("Kansa", 1)}, None, set(), {("Kansas", 1)}, set()])
    monkeypatch.setattr(audit, "lookup", lambda backend, key: next(replies))

    def check():
        summary, details = audit.check("example", path, inventory, {"en/Kansas": "hash"}, set(), {})
        assert "1 overlap" in summary and "Andaman" in details[-1]
        return ownership.read(path)

    assert check()["new"] == ["en/Kansas"]
    failed = check()
    assert failed["errors"] and failed["hidden"] and not failed["new"]
    assert not check()["new"]
    assert not check()["hidden"]
    inventory["en"]["names"] = {}
    assert check()["new"] == ["en/Kansas"]


def test_changed_form_gets_priority_in_the_bounded_sweep(tmp_path, monkeypatch):
    looked = []
    monkeypatch.setattr(audit, "lookup", lambda backend, key: looked.append(key) or {(key[1], 1)})
    names = {word: [[word, 1, []]] for word in ("Alabama", "Kansas")}
    taken = {"en/" + word: "hash" for word in names}
    inventory = {"en": {"names": names, "overlaps": []}}
    changed = audit.touched({"headword": "Kansa", "lexemes": [{"lemma": "Kansa", "forms": [{"form": "Kansas"}]}]})
    for keys in ({f"en/{w}" for w in changed}, set()):
        audit.check("example", tmp_path / "audit.json", inventory, taken, keys, {}, limit=1)
    assert looked == [("en", "Kansas"), ("en", "Alabama")]


def test_an_ownership_hold_does_not_hide_a_previously_published_name_from_the_audit():
    inventory = {"names": {"Pashto": [["Pashto", 1, ["Pushto"]]], "Unsent": [["Unsent", 1, []]]},
                 "overlaps": [["Pashto", "ADJ", 1, ["Pashto", "pashto"]]]}
    assert ownership.held(inventory) == {"Pashto", "pashto"}
    assert ownership.expected("en", inventory, {"en/Pashto": "hash"}) == {
        ("en", "Pashto"): {("Pashto", 1)}, ("en", "Pushto"): {("Pashto", 1)}}
