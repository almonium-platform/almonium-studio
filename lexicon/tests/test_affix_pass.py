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


@pytest.fixture
def initial_catalogue(monkeypatch):
    # Keep simulated writing batches independent of the growing catalogue.
    monkeypatch.setattr(writer, "existing", lambda lang: [candidate("un-")] if lang == "en" else [])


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


def test_paired_forms_require_both_sides():
    draft = writer.check("de", answer("ge-...-e"))
    assert draft["kind"] == "circumfix"
    affixes.validate([draft])
    draft["form"] = "ge-...-"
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


@pytest.mark.usefixtures("initial_catalogue")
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


@pytest.mark.usefixtures("initial_catalogue")
def test_writer_skips_duplicates_and_invalid_forms_but_has_no_language_limit(tmp_path, monkeypatch):
    forms = ["un-", "invalid", "a-", "A-"] + [f"a{i}-" for i in range(50)]
    writer.save(tmp_path / "inventory.json", [candidate(form) for form in forms])
    asked = []

    def batch(lang, folder, account, items):
        asked.extend(item["form"] for item in items)
        return [], [], {}

    monkeypatch.setattr(writer, "write_batch", batch)
    writer.write("en", tmp_path, ".codex", threading.Event())
    assert asked == ["a-", *forms[4:]]
    assert set(json.loads((tmp_path / "drafts.json").read_text())["issues"]) == {
        "un-",
        "invalid",
        "A-",
    }


@pytest.mark.usefixtures("initial_catalogue")
def test_extend_inventory_preserves_guides_and_checks_suggestions_and_discoveries(
    tmp_path, monkeypatch
):
    variant = {"form": "-lik", "when": "vowel harmony"}
    old = writer.check("tr", answer() | {"variants": [variant]})
    writer.save(tmp_path / "prior.json", dict(language="tr", writer=writer.WRITER, drafts=[old]))
    new = candidate("-ci") | {"variants": ["-çi"]}
    writer.save(tmp_path / "suggestions.json", [new])
    monkeypatch.setattr(writer, "candidates", lambda lang: [])

    def respond(account, path, prompt, schema):
        if schema == writer.LIST:
            assert "-lık, -lik" in prompt
            assert "-ci/-çi" in prompt
            return [candidate(form) for form in ("-lik", "-çi", "-siz")]
        batch = json.loads(prompt.split("Candidates: ")[1])
        if batch[0]["form"] == "-lik":
            assert [row["form"] for row in batch] == ["-lik", "-çi"]
            assert "possible spelling of -lık" in batch[0]["hint"]
            assert "possible spelling of -ci" in batch[1]["hint"]
            return [answer("-lik") | {"omit": "Same morpheme"}, answer("-çi")]
        assert [r["form"] for r in batch] == ["-ci", "-siz"]
        return [answer("-ci"), answer("-siz")]

    monkeypatch.setattr(writer, "paid", respond)
    writer.run_inventory("tr", tmp_path, ".codex")
    writer.write("tr", tmp_path, ".codex", threading.Event())
    result = json.loads((tmp_path / "drafts.json").read_text())
    assert result["drafts"][0] == old
    assert [r["form"] for r in result["drafts"]] == ["-lık", "-ci", "-çi", "-siz"]
    assert result["omitted"] == [{"form": "-lik", "reason": "Same morpheme"}]
    assert not result["issues"]


def test_no_extra_forms_is_a_valid_discovery_result(tmp_path, monkeypatch):
    monkeypatch.setattr(writer, "candidates", lambda lang: [])
    monkeypatch.setattr(writer, "paid", lambda *args: [])
    writer.run_inventory("tr", tmp_path, ".codex")
    assert json.loads((tmp_path / "inventory.json").read_text()) == []
    writer.save(tmp_path / "prior.json", dict(language="ja", writer=writer.WRITER, drafts=[]))
    with pytest.raises(ValueError, match="language"):
        writer.write("tr", tmp_path, ".codex", threading.Event())


def test_a_changed_selection_cannot_replace_a_paid_inventory(tmp_path, monkeypatch):
    calls = []

    def ask(account, text, schema):
        calls.append(text)
        return {"text": json.dumps({"items": [candidate("-li")]})}

    monkeypatch.setattr(writer, "ask", ask)
    monkeypatch.setattr(writer, "candidates", lambda lang: [])
    writer.run_inventory("tr", tmp_path, ".codex")
    writer.run_inventory("tr", tmp_path, ".codex")
    writer.save(tmp_path / "suggestions.json", [candidate("-ci")])
    with pytest.raises(FileExistsError, match="fresh"):
        writer.run_inventory("tr", tmp_path, ".codex")
    assert len(calls) == 1
    assert json.loads((tmp_path / "inventory.json").read_text()) == [candidate("-li")]


@pytest.mark.usefixtures("initial_catalogue")
def test_spare_workers_write_concurrently_and_keep_inventory_order(tmp_path, monkeypatch):
    folder = tmp_path / writer.WRITER / "tr"
    writer.save(folder / "inventory.json", [candidate("-lık"), candidate("-ci")])
    monkeypatch.setattr(writer, "WORK", tmp_path)
    monkeypatch.setattr(writer, "BATCH", 1)
    joined = threading.Barrier(2)

    def batch(lang, folder, account, items):
        joined.wait(timeout=10)
        return [writer.check(lang, answer(items[0]["form"]))], [], {}

    monkeypatch.setattr(writer, "write_batch", batch)
    args = SimpleNamespace(step="write", langs=["tr"], workers=2, account=".codex")
    assert writer.run(args) == 0
    output = json.loads((folder / "drafts.json").read_text())
    assert [g["form"] for g in output["drafts"]] == ["-lık", "-ci"]


def test_keep_distinct_spellings_even_if_full_case_folding_merges_them():
    swiss = {"form": "-mässig", "when": "Schweizer Schreibweise"}
    draft = writer.check("de", answer("-mäßig") | {"variants": [swiss]})
    assert draft["variants"] == [swiss]
    lower = {"form": "franken-", "when": "Informal lowercase spelling"}
    english = writer.check("en", answer("Franken-") | {"variants": [lower]})
    assert english["variants"] == [lower]
    with pytest.raises(ValueError, match="invalid variant"):
        writer.check("en", answer("Franken-") | {"variants": [lower, lower]})


def test_internal_hyphens_are_valid_only_inside_variant_spellings():
    spelling = {"form": "-a-thon", "when": "In event names"}
    draft = writer.check("en", answer("-athon") | {"variants": [spelling]})
    assert draft["variants"] == [spelling]
    with pytest.raises(ValueError):
        writer.kind("-a-thon")
    for form in ("--athon", "-a--thon", "-a-thon-", "a-thon", "a-thon-"):
        with pytest.raises(ValueError):
            writer.check("en", answer("-athon") | {"variants": [spelling | {"form": form}]})
