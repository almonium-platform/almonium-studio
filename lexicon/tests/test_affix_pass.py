import json
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest
from jsonschema import ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import affix_pass as writer  # noqa: E402
import affixes  # noqa: E402


def candidate(form):
    return {"form": form, "variants": [], "hint": "A state"}


def answer(form="-lık"):
    return dict(
        form=form,
        variants=[],
        omit="",
        caution="Check vowel harmony.",
        patterns=[
            dict(
                baseClass="adjective",
                resultClass="noun",
                meaning="A state",
                productivity="Works with many adjectives.",
                firstBase="hasta",
                firstWord="hastalık",
                firstGloss="illness",
                secondBase="yalnız",
                secondWord="yalnızlık",
                secondGloss="loneliness",
            )
        ],
    )


def test_catalogue_includes_pilot_languages_and_only_open_subscriptions():
    assert set(writer.LANGS) == set(writer.prompting.LANG_NAME)
    paths = [Path(".codex-2"), Path(".codex"), Path("key-other")]
    assert writer.pinned(paths, ".codex") == [Path(".codex")]
    assert writer.pinned(paths, "key-other") == []
    assert writer.pinned(paths[1:], ".codex-2") == []


def test_inventory_excludes_published_forms_and_reads_pilot_index(tmp_path, monkeypatch):
    question, _ = writer.inventory("en")
    assert "un-" in question.split("Wiktionary candidates")[0]
    folder = tmp_path / "wiktionary" / "pilots"
    folder.mkdir(parents=True)
    (folder / "ja.tsv").write_text("-的\tLP\t\tsuffix\n猫\tL\t\tnoun\n")
    monkeypatch.setattr(affixes, "HERE", tmp_path)
    assert writer.candidates("ja") == ["-的"]


def test_spelling_variants_have_a_condition_and_the_same_direction():
    variant = {"form": "-lik", "when": "after a front unrounded vowel"}
    draft = writer.check("tr", answer() | {"variants": [variant]})
    assert draft["variants"] == [variant]
    assert draft["patterns"][0]["examples"][1]["word"] == "yalnızlık"
    for bad in ("-lık", "lik-", "lik"):
        with pytest.raises(ValueError):
            writer.check("tr", answer() | {"variants": [variant | {"form": bad}]})


def test_paired_forms_are_drafts_only():
    draft = writer.check("de", answer("ge-...-e"))
    assert draft["kind"] == "circumfix"
    draft.pop("variants")
    with pytest.raises(ValidationError):
        affixes.validate([draft])


def test_answer_is_matched_by_form_and_a_bad_member_does_not_discard_its_neighbors(
    monkeypatch, tmp_path
):
    words = [candidate(f) for f in ("-lık", "un-", "co-", "-er", "dis-")]
    bad = answer("un-")
    bad["patterns"][0]["firstWord"] = "hasta"
    result = [answer("co-"), answer("dis-") | {"omit": "Unsuitable"}, bad, answer(), answer("co-")]
    monkeypatch.setattr(writer, "paid", lambda *args: result)
    good, omitted, issues = writer.write_batch("tr", tmp_path, ".codex", words)
    assert [x["form"] for x in good] == ["-lık"]
    assert omitted == [{"form": "dis-", "reason": "Unsuitable"}]
    assert set(issues) == {"co-", "un-", "-er"}


def test_completed_groups_are_reused_after_a_hold(monkeypatch, tmp_path):
    calls = []

    def ask(account, text, schema):
        calls.append(text)
        if len(calls) == 2:
            raise writer.Held("allowance")
        return {"text": json.dumps({"items": [answer("-lık" if len(calls) == 1 else "-ci")]})}

    monkeypatch.setattr(writer, "WORK", tmp_path)
    monkeypatch.setattr(writer, "ask", ask)
    monkeypatch.setattr(writer, "BATCH", 1)
    lang = tmp_path / writer.WRITER / "tr"
    writer.save(lang / "inventory.json", [candidate("-lık"), candidate("-ci")])
    args = SimpleNamespace(step="write", langs=["tr", "tr"], workers=1, account=".codex")
    assert writer.run(args) == 75
    assert not (lang / "drafts.json").exists()
    assert writer.run(args) == 0
    assert len(calls) == 3 and calls[1] == calls[2]
    assert len(json.loads((lang / "drafts.json").read_text())["drafts"]) == 2
    writer.write("tr", lang, ".codex", threading.Event())
    assert len(calls) == 3


def test_restoration_requires_the_original_receipt(tmp_path):
    digest = writer.digest_of("prompt", writer.LIST)
    source = "a" * 64
    rows = [candidate("-lık")]
    writer.save(tmp_path / "restored" / (digest + ".json"), {"source": source, "items": rows})
    with pytest.raises(ValueError, match="original receipt"):
        writer.paid(".codex", tmp_path / "answers", "prompt", writer.LIST)
    writer.save(tmp_path / "answers" / (source + ".json"), {"text": "original answer"})
    assert writer.paid(".codex", tmp_path / "answers", "prompt", writer.LIST) == rows


def test_inventory_limit_and_existing_forms_are_checked_before_spending(tmp_path, monkeypatch):
    forms = ["un-", "invalid", "a-", "A-"] + [f"a{i}-" for i in range(24)]
    writer.save(tmp_path / "inventory.json", [candidate(form) for form in forms])
    asked = []

    def batch(lang, folder, account, items):
        asked.extend(item["form"] for item in items)
        return [], [], {}

    monkeypatch.setattr(writer, "write_batch", batch)
    writer.write("en", tmp_path, ".codex", threading.Event())
    assert len(asked) == 24
    assert set(json.loads((tmp_path / "drafts.json").read_text())["issues"]) == {
        "un-",
        "invalid",
        "A-",
        "a23-",
    }
