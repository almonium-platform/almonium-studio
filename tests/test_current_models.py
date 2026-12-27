"""A model's version is written in one place (ai/models.py), and nothing names an older one."""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path

import pytest

from almonium_studio.ai import gateway, model_watch, models
from almonium_studio.ai.pricing import has_price
from almonium_studio.ai.seats import parse_seat
from almonium_studio.spending import outside_calls

ROOT = Path(__file__).resolve().parents[1]

# Where an older model is named on purpose, and why. Anything else that names one fails.
NAMED_ON_PURPOSE = {
    "src/almonium_studio/ai/pricing.py": "the prices of models whose calls are still in the ledger",
    "src/almonium_studio/ai/models.py": "KEPT_AS: the names stored answers were filed under",
    "src/almonium_studio/dictionary/lexicon_writers.py": "the Opus that Google's plan serves",
    "lexicon/gold_candidates.py": "the folder of entries an earlier writer made",
    "lexicon/lexicon_data_sync.py": "the folder of entries an earlier writer made",
    "lexicon/review_v4.py": "examples of earlier writers in a help text",
}


def test_a_setting_names_a_line_and_the_table_says_which_model_that_is():
    assert (
        models.current("astra") == models.CURRENT["astra"]
        and models.current("gpt-5.6-terra") == "gpt-5.6-terra"
    )
    assert (
        models.seat("codex:astra:medium:search") == f"codex:{models.CURRENT['astra']}:medium:search"
    )
    assert models.seat("sol:low") == f"{models.CURRENT['sol']}:low" and models.seat("") == ""
    assert (
        models.seat("openrouter:google/gemini-4-carbon:high")
        == "openrouter:google/gemini-4-carbon:high"
    )

    seat = parse_seat("codex:astra:medium")
    assert (seat.provider, seat.model, seat.effort) == ("codex", models.CURRENT["astra"], "medium")
    assert gateway.route("claude-code:opus").model == models.CURRENT["opus"]
    assert gateway.route("sol", plans="codex").model == models.CURRENT["sol"]
    # a model written out is still that model: a trial may ask an earlier one by name
    assert parse_seat("codex:gpt-6.2-astra:low").model == "gpt-6.2-astra"


def test_a_model_has_a_line_and_a_version_and_an_older_one_is_known_as_such():
    assert models.line_of("gpt-6.3-astra") == ("astra", (6, 3)) and models.line_of(
        "gpt-6-astra"
    ) == ("astra", (6, 0))
    assert models.line_of("claude-opus-5-6") == ("opus", (5, 6)) and models.line_of(
        "gemini-4-neon"
    ) == ("neon", (4, 0))
    assert models.line_of("sentence-transformers/LaBSE") is None

    assert models.superseded("gpt-6-astra") == models.CURRENT["astra"]
    assert (
        models.superseded(models.CURRENT["astra"]) is None
        and models.superseded("gpt-9-nova") is None
    )
    listed = [
        "gpt-9.1-astra",
        "gpt-9-astra",
        models.CURRENT["sol"],
        "gpt-5.6-luna",
        "codex-auto-review",
    ]
    assert models.newer(listed) == {"astra": "gpt-9.1-astra"}


def test_every_line_has_a_model_with_a_price_and_a_name_its_answers_are_kept_under():
    for line, model in models.CURRENT.items():
        assert models.line_of(model)[0] == line, model
        assert has_price(model), (
            f"{model} has no price in ai/pricing.LIST_PRICES: no step can be given it"
        )
        assert line in models.KEPT_AS, f"{line}: add the name of its first model to KEPT_AS"
        assert models.line_of(models.KEPT_AS[line])[1] <= models.line_of(model)[1]


def test_an_answer_is_filed_under_its_line_so_the_next_model_finds_it():
    assert models.kept_as("gpt-6.3-astra") == models.kept_as("gpt-6.2-astra") == "gpt-6.2-astra"
    assert (
        models.kept_as("gpt-6-astra") == "gpt-6-astra"
        and models.kept_as("gpt-5.6-terra") == "gpt-5.6-terra"
    )
    assert models.kept_seat("codex:astra:medium:search") == "codex:gpt-6.2-astra:medium:search"

    # the identities these two requests had on 27 December 2026, before the line moved
    gap = {
        "seat": "codex:astra:low",
        "purpose": "x",
        "instructions": "Say which sense.",
        "input": '{"a": 1}',
        "schema": {"type": "object"},
    }
    assert (
        outside_calls.identity(gap)
        == "2e9522fd9710f149492cdb47b66d2222d0be173578a819204dd34a8451aad1fe"
    )
    assert outside_calls.identity(
        {**gap, "seat": "codex:gpt-6.2-astra:low"}
    ) == outside_calls.identity(gap)
    year = {
        "seat": "claude-code:opus:medium:search",
        "purpose": "x",
        "instructions": "",
        "input": "when?",
    }
    assert (
        outside_calls.identity(year)
        == "fdc09a35cfa855d5c3eccae5c048d5d0173829b8d2c9b2409b2ace3bb3720bc3"
    )
    # and an answer is thrown away by name only
    assert outside_calls.identity({**gap, "salt": "again"}) != outside_calls.identity(gap)


def test_the_cheaper_lines_file_their_answers_where_the_models_of_2025_did(settings):
    """Terra and Luna came into the table on 27 December 2026 from the 5.6 pair; what those
    wrote (title pages, sentence pairs, a book's metadata) is still what is looked for."""

    from almonium_studio.alignment.parallel_content import alignment_versions

    assert models.kept_as(models.current("terra")) == "gpt-5.6-terra"
    assert models.kept_as(models.current("luna")) == "gpt-5.6-luna"
    assert models.kept_as("gpt-5.6-terra") == "gpt-5.6-terra"
    assert models.CURRENT["terra"] == settings.OPENAI_TRANSLATION_QUALITY_MODEL
    assert models.CURRENT["luna"] == settings.OPENAI_METADATA_MODEL
    # the name production's stored sentence pairs carry, and the reader asks for
    assert alignment_versions()[1] == "sentence-pair-v2:gpt-5.6-terra"


def test_work_begun_before_a_line_moved_is_the_same_work():
    before = {
        "model": "gpt-6.2-astra",
        "provider": "codex",
        "audit_model": "claude-opus-5-5 + gpt-6.1-sol",
        "prompt_version": "v7",
    }
    after = {
        "model": "gpt-6.3-astra",
        "provider": "codex",
        "audit_model": "claude-opus-5-6 + gpt-6.2-sol",
        "prompt_version": "v7",
    }
    assert models.by_line(before) == models.by_line(after)
    assert models.by_line({**before, "prompt_version": "v8"}) != models.by_line(after)
    assert models.by_line({**before, "model": "gpt-6.2-sol"}) != models.by_line(after)
    assert models.by_line(None) is None and models.by_line({"n": [1, "gpt-6-astra"]}) == {
        "n": [1, "astra"]
    }


def _strings(path: Path):
    """Every string a script holds that is not a docstring."""

    tree = ast.parse(path.read_text(encoding="utf-8"))
    docstrings = {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Module | ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef)
        and node.body
        and isinstance(node.body[0], ast.Expr)
        and isinstance(node.body[0].value, ast.Constant)
    }
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and id(node) not in docstrings
        ):
            yield node.lineno, node.value


def test_no_script_names_a_model_another_has_taken_the_place_of():
    found = []
    scripts = [*(ROOT / "src" / "almonium_studio").rglob("*.py"), *(ROOT / "lexicon").glob("*.py")]
    for path in scripts:
        where = path.relative_to(ROOT).as_posix()
        if "/migrations/" in where or "/tests/" in where or where in NAMED_ON_PURPOSE:
            continue
        for line, text in _strings(path):
            for model in models.NAMED.findall(text):
                if now := models.superseded(model):
                    found.append(
                        f"{where}:{line} names {model}; write the line, which is {now} today"
                    )
    assert not found, "\n".join(found)


def test_the_environments_templates_name_no_older_model():
    found = []
    for name in (".env.template", "compose.yaml"):
        for number, line in enumerate((ROOT / name).read_text(encoding="utf-8").splitlines(), 1):
            if line.lstrip().startswith("#"):
                continue
            for model in models.NAMED.findall(line):
                if now := models.superseded(model):
                    found.append(
                        f"{name}:{number} names {model}; write the line, which is {now} today"
                    )
    assert not found, "\n".join(found)


def test_the_dictionarys_scripts_read_the_same_table():
    text = (ROOT / "lexicon" / "current_models.py").read_text(encoding="utf-8")
    assert re.search(r'"src" / "almonium_studio" / "ai" / "models\.py"', text)
    assert (ROOT / "src" / "almonium_studio" / "ai" / "models.py").is_file()


@pytest.mark.django_db
def test_what_is_behind_is_said_every_time_the_meters_are_read(tmp_path, settings, capsys, caplog):
    from django.core.management import call_command

    assert model_watch.listed_by_codex(tmp_path) == []
    (tmp_path / "models_cache.json").write_text(
        json.dumps(
            {
                "models": [
                    {"slug": "gpt-9-astra"},
                    {"slug": models.CURRENT["sol"]},
                    {"slug": "gpt-6-astra"},
                ]
            }
        ),
        encoding="utf-8",
    )
    assert model_watch.listed_by_codex(tmp_path) == [
        "gpt-9-astra",
        models.CURRENT["sol"],
        "gpt-6-astra",
    ]
    assert model_watch.stale_settings() == []
    settings.ADAPTATION_GENERATOR = "codex:gpt-6-astra"
    said = model_watch.behind([tmp_path])
    assert len(said) == 2, [sentence[:60] for sentence in said]
    assert said[0].startswith(
        f"Codex lists gpt-9-astra, later than the Studio's astra ({models.CURRENT['astra']})"
    )
    assert said[1].startswith(
        "The setting ADAPTATION_GENERATOR names gpt-6-astra, "
        f"and {models.CURRENT['astra']} has taken its place"
    )

    settings.CODEX_HOMES = [str(tmp_path)]
    settings.CLAUDE_CONFIG_DIRS = []
    settings.AI_PLANS = ""
    with caplog.at_level("ERROR"):
        call_command("plan_meter", "--record")
    assert (
        sum(
            "has taken its place" in r.message or "Codex lists" in r.message for r in caplog.records
        )
        == 2
    )
