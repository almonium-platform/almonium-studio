"""The switch between a plan and the API (ai/switch.py): how a kind of job's calls are paid."""

from __future__ import annotations

import ast
import json
import logging
from decimal import Decimal
from io import StringIO
from pathlib import Path
from types import SimpleNamespace

import pytest
from django.core.management import call_command
from django.urls import reverse

from almonium_studio.ai import gateway, switch
from almonium_studio.ai.cli_calls import AllowanceUsedUp
from almonium_studio.ai.codex_provider import CodexProvider
from almonium_studio.ai.pricing import LIST_COST, PLAN_SHARE_OF_LIST, list_cost, plan_priced
from almonium_studio.ai.seats import Seat
from almonium_studio.catalog.models import PlanAccountPause, PlanOrApi
from almonium_studio.spending import api_keys, outside_calls, plan_pause

pytestmark = pytest.mark.django_db

SOURCE = Path(__file__).resolve().parents[1] / "src" / "almonium_studio"
KEY = "sk-test-0000000000000000000000000000000000wxyz"
BODY = {
    "model": "gpt-6-luna",
    "input": "Say yes.",
    "instructions": "Answer.",
    "text": {"format": {"schema": {"type": "object", "properties": {"ok": {"type": "boolean"}}}}},
}


@pytest.fixture(autouse=True)
def _one_plan_account_each(settings, tmp_path, monkeypatch):
    settings.AI_PLANS = "codex,claude-code"
    settings.CODEX_HOMES = [str(tmp_path / "codex-main")]
    settings.CLAUDE_CONFIG_DIRS = [str(tmp_path / "claude-main")]
    monkeypatch.setattr(plan_pause, "apply_to_workers", lambda: {})


def codex_said(text='{"ok": true}', *, tokens=(1000, 400, 50), error=""):
    fresh_and_cached, cached, output = tokens
    lines = [
        {"type": "item.completed", "item": {"type": "agent_message", "text": text}},
        {
            "type": "turn.completed",
            "usage": {
                "input_tokens": fresh_and_cached,
                "cached_input_tokens": cached,
                "output_tokens": output,
            },
        },
    ]
    if error:
        lines = [{"type": "error", "message": error}]
    return SimpleNamespace(
        returncode=0, stderr="", stdout="\n".join(json.dumps(line) for line in lines)
    )


def names(accounts):
    return [account.name for account in accounts]


# The levels.


def test_with_nothing_set_every_job_is_on_its_plan():
    assert all(switch.decided(job.key) == (switch.PLAN, "") for job in switch.JOBS)
    assert switch.via("a purpose no table holds") == switch.PLAN


def test_the_narrowest_level_that_is_set_decides():
    switch.set_position(switch.EVERYTHING, switch.API)
    assert switch.decided("book_summary") == (switch.API, switch.EVERYTHING)
    assert switch.via("a purpose no table holds") == switch.API

    switch.set_position("group:books", switch.PLAN)
    assert switch.decided("book_summary") == (switch.PLAN, "group:books")
    assert switch.via("level_adaptation") == switch.API

    switch.set_position("book_summary", switch.API)
    assert switch.decided("book_summary") == (switch.API, "book_summary")
    assert switch.via("book_pitch") == switch.PLAN

    # unset leaves the choice to the level above
    switch.set_position("book_summary", None)
    switch.set_position("group:books", None)
    assert switch.decided("book_summary") == (switch.API, switch.EVERYTHING)
    switch.set_position(switch.EVERYTHING, None)
    assert switch.via("book_summary") == switch.PLAN and not PlanOrApi.objects.exists()


def test_a_script_s_own_purpose_follows_the_dictionary_s_group():
    switch.set_position("group:dictionary", switch.API)
    assert switch.via("lexicon_a_pass_written_tomorrow") == switch.API
    assert switch.via("a purpose no table holds") == switch.PLAN


def test_a_level_that_does_not_exist_or_a_third_position_is_refused():
    for scope, position in (("group:poems", switch.API), ("", switch.API), ("book_pitch", "both")):
        with pytest.raises(ValueError):
            switch.set_position(scope, position)


# Who a call asks.


def test_on_the_api_a_job_asks_the_keys_alone_and_on_the_plan_the_keys_last():
    api_keys.add("codex", "credit", KEY, "200")
    accounts = gateway.accounts_for("level_adaptation", "codex")

    assert names(accounts()) == ["codex-main", "key-credit"]
    switch.set_position("level_adaptation", switch.API)
    # the same caller, asked afresh at its next call: a flip needs no restart
    assert names(accounts()) == ["key-credit"]
    assert names(gateway.accounts_for("book_summary", "codex")()) == ["codex-main", "key-credit"]
    switch.set_position("level_adaptation", None)
    assert names(accounts()) == ["codex-main", "key-credit"]


def test_a_job_on_the_api_with_no_key_open_goes_on_as_on_the_plan_and_says_so(caplog):
    switch.set_position(switch.EVERYTHING, switch.API)
    assert names(gateway.accounts_for("level_adaptation", "codex")()) == ["codex-main"]
    assert not gateway.on_keys("level_adaptation", "codex")
    missing = switch.keys_missing()
    assert len(missing) == 2 and "no OpenAI key is open" in missing[0]

    row = api_keys.add("codex", "credit", KEY, "200")
    assert gateway.on_keys("level_adaptation", "codex")
    assert len(switch.keys_missing()) == 1 and "Anthropic" in switch.keys_missing()[0]
    # a key at its month's budget, or paused, is not open
    api_keys.record_spend("codex", row.account, "200")
    assert names(gateway.accounts_for("level_adaptation", "codex")()) == ["codex-main"]
    assert len(switch.keys_missing()) == 2

    # the reading of the meters says it as an error, every time
    with caplog.at_level(logging.ERROR):
        call_command("plan_meter", "--record", stdout=StringIO())
    assert sum("no OpenAI key is open" in record.message for record in caplog.records) == 1


def test_nothing_is_said_about_keys_while_nothing_is_set_to_the_api():
    switch.set_position("group:books", switch.PLAN)
    assert switch.keys_missing() == []


def test_the_switch_never_changes_a_seat_or_what_an_answer_is_filed_under():
    request = {
        "seat": "codex:astra:low",
        "purpose": "lexicon_book_recheck",
        "input": "word",
        "schema": {"type": "object"},
    }
    seat, filed = gateway.route("codex:astra:low"), outside_calls.identity(request)

    switch.set_position(switch.EVERYTHING, switch.API)
    api_keys.add("codex", "credit", KEY, "200")

    assert gateway.route("codex:astra:low") == seat == Seat("codex", seat.model, "low")
    assert outside_calls.identity(request) == filed


# A call on a Codex key.


def test_a_codex_call_on_a_key_carries_it_and_costs_its_list_price(monkeypatch):
    row = api_keys.add("codex", "credit", KEY, "200")
    seen = []

    def runner(command, **kwargs):
        seen.append(kwargs["env"])
        return codex_said()

    answer = CodexProvider(accounts=lambda: [api_keys.home(row.account)], runner=runner).respond(
        BODY
    )

    assert seen[0]["CODEX_API_KEY"] == KEY
    assert seen[0]["CODEX_HOME"] == str(api_keys.home(row.account))
    assert answer["plan_account"] == "key-credit"
    listed = list_cost("gpt-6-luna", input_tokens=1000, cached_input_tokens=400, output_tokens=50)
    assert Decimal(answer[LIST_COST]) == listed
    row.refresh_from_db()
    assert row.month_usd == listed.quantize(Decimal("0.000001"))
    # every step prices a call through plan_priced: on a key the list price, on a plan its share
    computed = listed * PLAN_SHARE_OF_LIST["codex"]
    assert plan_priced(answer, computed) == listed.quantize(Decimal("0.000001"))
    assert gateway.cost(
        Seat("codex", "gpt-6-luna"),
        input_tokens=1000,
        cached_input_tokens=400,
        output_tokens=50,
        response=answer,
    ) == listed.quantize(Decimal("0.000001"))
    on_plan = {**answer, "plan_account": "codex-main"}
    assert plan_priced(on_plan, computed) == computed


def test_a_codex_plan_call_carries_no_key_whatever_the_worker_holds(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEX_API_KEY", KEY)
    seen = []

    def runner(command, **kwargs):
        seen.append(kwargs["env"])
        return codex_said()

    answer = CodexProvider(accounts=lambda: [tmp_path / "codex-main"], runner=runner).respond(BODY)

    assert "CODEX_API_KEY" not in seen[0] and LIST_COST not in answer


def test_a_refused_codex_key_is_paused_and_the_call_waits(monkeypatch):
    row = api_keys.add("codex", "credit", KEY, "200")
    asked = []

    def runner(command, **kwargs):
        asked.append(kwargs["env"]["CODEX_HOME"])
        return codex_said(error="unexpected status 401 Unauthorized: Incorrect API key provided")

    provider = CodexProvider(
        accounts=lambda: [api_keys.home(row.account)], runner=runner, pause=lambda seconds: None
    )
    with pytest.raises(AllowanceUsedUp):
        provider.respond(BODY)

    # asked once, not twice: the provider will not take this key
    assert len(asked) == 1
    assert PlanAccountPause.objects.filter(provider="codex", account=row.account).exists()
    assert names(gateway.accounts_for("level_adaptation", "codex")()) == ["codex-main"]


# The small calls of an import.


def test_a_small_call_goes_to_the_api_in_a_worker_that_has_no_cli(settings, monkeypatch):
    settings.OPENAI_API_KEY = "test-key"

    class Caller:
        def __init__(self, seat, **_):
            self.seat = seat

        def respond(self, body):
            if self.seat.on_plan:
                raise FileNotFoundError(2, "No such file or directory", "/opt/bin/codex")
            return {"output": []}

    monkeypatch.setattr(gateway, "provider", Caller)

    answer = gateway.SmallCall(Seat("codex", "gpt-6-luna"), job="import_metadata").respond({})
    assert answer[gateway.SERVED_BY_API]
    # OpenAI's API has no twin of a Claude model
    with pytest.raises(FileNotFoundError):
        gateway.SmallCall(Seat("claude-code", "claude-sonnet-5-6"), job="x").respond({})


def test_an_api_call_is_priced_by_its_model_and_a_step_s_table_only_for_one_with_no_price():
    old_table = {"input": "0.20", "cached_input": "0.02", "output": "1.20"}
    tokens = {"input_tokens": 1_000_000, "cached_input_tokens": 0, "output_tokens": 0}

    assert gateway.cost(Seat("openai", "gpt-6-luna"), api_table=old_table, **tokens) == Decimal(
        "0.1"
    )
    assert gateway.cost(Seat("openai", "gpt-9-nova"), api_table=old_table, **tokens) == Decimal(
        "0.2"
    )


# Every call says what it is for.


def _jobs_named():
    """Every ``job=`` a call of ``gateway.provider`` or ``gateway.SmallCall`` is given."""

    found = []
    for path in sorted(SOURCE.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
                continue
            if node.func.attr not in ("provider", "SmallCall"):
                continue
            if not (isinstance(node.func.value, ast.Name) and node.func.value.id == "gateway"):
                continue
            job = next((k.value for k in node.keywords if k.arg == "job"), None)
            found.append((f"{path.relative_to(SOURCE)}:{node.lineno}", job))
    return found


def test_every_call_names_a_job_the_switch_knows():
    calls = _jobs_named()
    assert len(calls) >= 20
    unnamed = [where for where, job in calls if job is None]
    assert not unnamed, f"a call that names no job cannot be switched: {unnamed}"
    unknown = [
        (where, job.value)
        for where, job in calls
        if isinstance(job, ast.Constant) and job.value not in switch.JOB
    ]
    assert not unknown, f"add the job to ai/switch.JOBS: {unknown}"


def test_every_job_has_a_group_and_no_two_share_a_name():
    assert len(switch.JOB) == len(switch.JOBS)
    assert {job.group for job in switch.JOBS} == set(switch.GROUPS)


# The dashboard and the command.


def test_the_dashboard_sets_a_level_and_shows_what_is_on_the_api(admin_client):
    url = reverse("catalog:plan-or-api")
    admin_client.post(url, {"scope": "group:dictionary", "position": "api"})
    admin_client.post(url, {"scope": "lexicon_review", "position": "plan"})

    assert switch.via("lexicon_entry") == switch.API
    assert switch.via("lexicon_review") == switch.PLAN
    page = admin_client.get(reverse("catalog:dashboard")).content.decode()
    assert "Plan or API" in page and "no OpenAI key is open" in page
    dictionary = next(g for g in switch.levels()["groups"] if g["scope"] == "group:dictionary")
    assert dictionary["own"] == switch.API
    assert dictionary["on_api"] == len(dictionary["jobs"]) - 1

    # an empty position leaves the level to the one above
    admin_client.post(url, {"scope": "group:dictionary", "position": ""})
    assert switch.via("lexicon_entry") == switch.PLAN
    refused = admin_client.post(url, {"scope": "group:poems", "position": "api"}, follow=True)
    assert "no level called" in refused.content.decode()


def test_the_command_shows_and_sets_the_switch():
    out = StringIO()
    call_command("plan_or_api", "everything", "api", stdout=out)
    assert switch.via("level_adaptation") == switch.API
    said = out.getvalue()
    assert "everything: api" in said and "  level_adaptation: api" in said

    call_command("plan_or_api", "everything", "unset", stdout=StringIO())
    assert switch.via("level_adaptation") == switch.PLAN
