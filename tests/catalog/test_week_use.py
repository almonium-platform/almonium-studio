"""Where each plan account's week went: the meter's weeks, the ledger's jobs, the owner's chats."""

from __future__ import annotations

import importlib.machinery
import importlib.util
import io
import json
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.urls import reverse

from almonium_studio.catalog.models import (
    AIRun,
    ChatUse,
    JobUse,
    ModelConfiguration,
    PlanMeterReading,
    PromptTemplate,
)
from almonium_studio.spending import chat_use, job_use, week_use

NOW = datetime(2026, 12, 26, 12, 0, tzinfo=UTC)
MONDAY = datetime(2026, 12, 14, 20, 0, tzinfo=UTC)


def reading(account, at, percent, resets, provider="claude-code", fable=None):
    row = PlanMeterReading.objects.create(
        provider=provider,
        account=account,
        week_percent=percent,
        fable_week_percent=fable,
        resets_at=resets,
    )
    PlanMeterReading.objects.filter(pk=row.pk).update(created_at=at)


def call(
    account, at, cost, purpose="lexicon_entry", provider="claude-code", model="claude-opus-5-6"
):
    configuration, _ = ModelConfiguration.objects.get_or_create(
        name=f"{provider}-{purpose}-{model}",
        defaults={"provider": provider, "model": model, "purpose": purpose},
    )
    prompt, _ = PromptTemplate.objects.get_or_create(
        name="p", version=1, defaults={"purpose": "p", "system_prompt": "s", "user_template": "u"}
    )
    run = AIRun.objects.create(
        model_configuration=configuration,
        prompt_template=prompt,
        idempotency_key=uuid.uuid4().hex,
        estimated_cost_usd=Decimal(cost),
        plan_account=account,
    )
    AIRun.objects.filter(pk=run.pk).update(created_at=at)


def job(account, hour, plan_usd, provider="claude-code", model="claude-opus-5-6", **more):
    return {
        "provider": provider,
        "account": account,
        "hour": hour.isoformat(),
        "purpose": "lexicon_entry",
        "model": model,
        "calls": 1,
        "plan_usd": plan_usd,
        **more,
    }


def chat(account, hour, model="claude-fable-5-2", provider="claude-code", **tokens):
    return {
        "provider": provider,
        "account": account,
        "hour": hour.isoformat(),
        "model": model,
        "replies": 10,
        **tokens,
    }


def test_a_week_starts_where_the_meter_falls_or_its_reset_moves():
    week = timedelta(days=7)
    readings = [
        # under way when the readings begin: nobody saw its start
        (MONDAY - timedelta(days=2), 42, None, MONDAY),
        (MONDAY - timedelta(hours=1), 66, None, MONDAY),
        (MONDAY + timedelta(minutes=13), 0, 0, MONDAY + week),
        (MONDAY + timedelta(days=3), 100, 4, MONDAY + week),
        # a point of wobble is not a new week
        (MONDAY + timedelta(days=4), 99, 4, MONDAY + week),
        # reset early: the percent fell and the reset time did not move
        (MONDAY + timedelta(days=5, minutes=20), 2, 0, MONDAY + week),
        (MONDAY + timedelta(days=6), 30, 9, MONDAY + week),
        # the reset time moved while the percent stood near nothing
        (MONDAY + week + timedelta(minutes=5), 0, 0, MONDAY + 2 * week),
    ]
    weeks = week_use.meter_weeks(readings)
    assert [(w.start, w.end, w.percent, w.fable_percent) for w in weeks] == [
        (MONDAY, MONDAY + timedelta(days=5), 100, 4),
        (MONDAY + timedelta(days=5), MONDAY + week, 30, 9),
        (MONDAY + week, None, 0, 0),
    ]


@pytest.mark.django_db
def test_jobs_and_chats_stand_under_the_week_and_account_they_drew_on():
    week = timedelta(days=7)
    reading("claude-family", MONDAY + timedelta(minutes=5), 0, MONDAY + week)
    reading("claude-family", MONDAY + timedelta(days=6), 100, MONDAY + week)
    reading("claude-family", MONDAY + week + timedelta(minutes=5), 0, MONDAY + 2 * week)
    reading("claude-family", MONDAY + week + timedelta(days=2), 40, MONDAY + 2 * week)
    reading("claude-almo", MONDAY + timedelta(minutes=5), 0, MONDAY + week)
    reading("claude-almo", MONDAY + timedelta(days=6), 12, MONDAY + week)
    # an API key's month is not a plan's week
    reading("key-openai", MONDAY + timedelta(days=1), 3, None, provider="openai")

    # stored at the plan's share of the list price: 0.03 of a dollar is a dollar of tokens
    call("claude-family", MONDAY + timedelta(days=1), "9.00")  # $300
    call("claude-family", MONDAY + timedelta(days=2), "3.00", purpose="translation_cefr")  # $100
    call("claude-family", MONDAY + week + timedelta(days=1), "1.50")  # next week
    # the laptop's question worker names the same account by its folder there
    call(".claude", MONDAY + timedelta(days=3), "3.30")  # $110, the same account
    call("claude-almo", MONDAY + timedelta(days=1), "0.60", model="claude-opus-5-5")
    call("", MONDAY + timedelta(days=1), "5.00")  # no account answered: nobody's week

    chat_use.record(
        {
            "machine": "yoga",
            "since": (MONDAY - week).isoformat(),
            "rows": [
                # 10M output tokens of Fable at $40 a million
                chat(".claude", MONDAY + timedelta(days=4), output_tokens=10_000_000),
                chat(".claude", MONDAY + timedelta(days=4), model="gpt-9-nova", output_tokens=5),
                chat(".claude", MONDAY + week + timedelta(hours=3), output_tokens=1_000_000),
            ],
        }
    )

    # the laptop's own Studio wrote entries on the same account, in its own ledger
    job_use.record(
        {
            "machine": "yoga",
            "since": (MONDAY - week).isoformat(),
            "rows": [
                job("claude-family", MONDAY + timedelta(days=2), "4.50", calls=30),  # $150
                job("claude-family", MONDAY + timedelta(days=2, hours=5), "1.50", calls=20),
                job("claude-family", MONDAY - timedelta(days=1), "9.00"),  # before the week
            ],
        }
    )

    accounts = {a["account"]: a for a in week_use.report(NOW)}
    assert list(accounts) == ["claude-almo", "claude-family"]
    assert accounts["claude-family"]["provider"] == "Claude"

    this, last = accounts["claude-family"]["weeks"]
    assert (last.start, last.end, last.percent) == (MONDAY, MONDAY + week, 100)
    assert [
        (line.label, line.where, line.model, line.calls, line.usd, line.share)
        for line in last.lines
    ] == [
        ("Chats", "yoga", "claude-fable-5-2", 10, Decimal(400), 36),
        ("Dictionary entry", "server", "claude-opus-5-6", 1, Decimal(300), 27),
        ("Dictionary entry", "yoga", "claude-opus-5-6", 50, Decimal(200), 18),
        ("Dictionary entry", "laptop worker", "claude-opus-5-6", 1, Decimal(110), 10),
        ("Translation cefr", "server", "claude-opus-5-6", 1, Decimal(100), 9),
        ("Chats", "yoga", "gpt-9-nova", 10, None, None),
    ]
    assert (last.jobs_usd, last.chats_usd, last.usd) == (Decimal(710), Decimal(400), Decimal(1110))
    assert last.usd_a_point == Decimal("11.1")
    # where the week's use came from: the server first, then each machine, then the chats
    assert last.split == [
        {"name": "server jobs", "share": 36},
        {"name": "yoga jobs", "share": 18},
        {"name": "laptop worker jobs", "share": 10},
        {"name": "chats", "share": 36},
    ]
    assert last.unpriced

    assert (this.end, this.percent, this.usd) == (None, 40, Decimal(90))
    assert [(line.label, line.where) for line in this.lines] == [
        ("Dictionary entry", "server"),
        ("Chats", "yoga"),
    ]

    (almo,) = accounts["claude-almo"]["weeks"]
    assert (almo.percent, almo.usd) == (12, Decimal(20))
    assert almo.split == [{"name": "server jobs", "share": 100}]


@pytest.mark.django_db
def test_a_machines_ledger_hours_are_kept_at_list_price_and_replaced_when_sent_again():
    hour = MONDAY + timedelta(days=1)
    first = {
        "machine": "yoga",
        "since": MONDAY.isoformat(),
        "rows": [
            job("claude-family", hour, "0.30", calls=40),
            # Codex is stored at 0.06 of its list price
            job(".codex-2", hour, "0.30", provider="codex", model="gpt-6.2-sol"),
        ],
    }
    assert job_use.record(first) == 2
    job_use.record({**first, "machine": "desk", "rows": first["rows"][:1]})
    again = {**first, "rows": [job("claude-family", hour, "0.60", calls=90)]}
    assert job_use.record(again) == 1
    assert job_use.record(again) == 1
    kept = {(row.machine, row.account): (row.calls, row.list_usd) for row in JobUse.objects.all()}
    assert kept == {
        ("yoga", "claude-family"): (90, Decimal(20)),
        ("desk", "claude-family"): (40, Decimal(10)),
    }
    for change in (
        {"rows": [job("claude-family", hour, "0.30", provider="openai")]},
        {"rows": [job("key-openai", hour, "0.30")]},
        {"rows": [job("claude-family", hour, "a lot")]},
        {"rows": [job("claude-family", hour, "-1")]},
        {"rows": [job("claude-family", hour, "0.30", purpose="")]},
        {"rows": [job("claude-family", MONDAY - timedelta(hours=1), "0.30")]},
        {"rows": [job("claude-family", hour, "0.30"), job("claude-family", hour, "0.30")]},
    ):
        with pytest.raises(chat_use.Refused):
            job_use.record({**first, **change})
    assert JobUse.objects.count() == 2


@pytest.mark.django_db
def test_an_earlier_week_can_be_picked_by_day_or_stepped_back_to():
    week = timedelta(days=7)
    # six weeks of one account, and three of another that began later
    for n in range(6):
        start = MONDAY - 5 * week + n * week
        reading("claude-family", start + timedelta(minutes=5), 0, start + week)
        reading("claude-family", start + timedelta(days=6), 10 + n, start + week)
        call("claude-family", start + timedelta(days=2), "3.00")
    for n in range(3):
        start = MONDAY - 2 * week + n * week + timedelta(days=2)
        reading("codex-home", start + timedelta(minutes=5), 0, start + week, provider="codex")
        reading("codex-home", start + timedelta(days=4), 50 + n, start + week, provider="codex")
    now = MONDAY + timedelta(days=6, hours=12)

    def shown(page, account):
        weeks = [a["weeks"] for a in page["accounts"] if a["account"] == account]
        return [week.percent for week in weeks[0]] if weeks else []

    latest = week_use.page(None, now)
    assert shown(latest, "claude-family") == [15, 14, 13, 12]
    assert shown(latest, "codex-home") == [52, 51, 50]
    assert (latest["until"], latest["day"], latest["later"]) == (None, None, None)
    # one step back stops where the account that reaches back least stops
    assert latest["earlier"] == (MONDAY - 2 * week + timedelta(days=2)).isoformat()

    back = week_use.page(latest["earlier"], now)
    assert shown(back, "claude-family") == [13, 12, 11, 10]
    assert shown(back, "codex-home") == []
    # the week picked is read whole, to its end, with its calls
    newest = back["accounts"][0]["weeks"][0]
    assert (newest.start, newest.end, newest.usd) == (MONDAY - 2 * week, MONDAY - week, 100)
    assert back["earlier"] is None  # the readings begin with the oldest week shown
    # four weeks on would be past today: "Latest" is the way forward
    assert back["later"] is None
    long_ago = week_use.page("2026-11-12", now)
    assert week_use.picked(long_ago["later"]) == long_ago["until"] + 4 * week

    # a day names the week it lies in, for every account
    day = week_use.page("2026-12-10", now)
    assert shown(day, "claude-family") == [14, 13, 12, 11]
    assert shown(day, "codex-home") == [51, 50]
    assert str(day["day"]) == "2026-12-10" and day["later"] is None

    # nonsense, or a day still to come, is the latest weeks
    assert week_use.page("soon", now)["until"] is None
    assert week_use.page("2027-03-01", now)["until"] is None


@pytest.mark.django_db
def test_a_machine_sending_again_replaces_its_hours_and_no_one_elses():
    hour = MONDAY + timedelta(days=1)
    first = {
        "machine": "yoga",
        "since": MONDAY.isoformat(),
        "rows": [chat(".claude", hour, output_tokens=100), chat(".codex", hour, provider="codex")],
    }
    assert chat_use.record(first) == 2
    chat_use.record({"machine": "desk", "since": MONDAY.isoformat(), "rows": first["rows"][:1]})
    # an hour before `since` is kept as it was; the hours since are replaced
    early = {**first, "since": (MONDAY - timedelta(days=1)).isoformat()}
    early["rows"] = [chat(".claude", MONDAY - timedelta(hours=2), output_tokens=7)]
    chat_use.record(early)
    again = {**first, "rows": [chat(".claude", hour, output_tokens=250)]}
    assert chat_use.record(again) == 1
    assert chat_use.record(again) == 1
    kept = {
        (row.machine, row.account, row.hour): row.output_tokens for row in ChatUse.objects.all()
    }
    assert kept == {
        ("yoga", ".claude", MONDAY - timedelta(hours=2)): 7,
        ("yoga", ".claude", hour): 250,
        ("desk", ".claude", hour): 100,
    }


@pytest.mark.django_db
@pytest.mark.parametrize(
    "change",
    [
        {"machine": ""},
        {"since": "yesterday"},
        {"since": "2026-12-14T20:00:00"},
        {"rows": "none"},
        {"rows": [{"provider": "openai"}]},
        {"rows": [chat(".claude", MONDAY + timedelta(minutes=5))]},
        {"rows": [chat(".claude", MONDAY - timedelta(hours=1))]},
        {"rows": [chat(".claude", MONDAY, output_tokens=-1)]},
        {"rows": [chat(".claude", MONDAY, output_tokens="many")]},
        {"rows": [chat(".claude", MONDAY), chat(".claude", MONDAY)]},
    ],
)
def test_a_sending_that_cannot_be_kept_changes_nothing(change):
    good = {"machine": "yoga", "since": MONDAY.isoformat(), "rows": [chat(".claude", MONDAY)]}
    chat_use.record(good)
    with pytest.raises(chat_use.Refused):
        chat_use.record({**good, **change})
    assert ChatUse.objects.count() == 1


def test_chats_are_priced_by_what_was_read_written_and_answered():
    tokens = {
        "input_tokens": 1_000_000,
        "cached_input_tokens": 10_000_000,
        "cache_write_tokens": 1_000_000,
        "cache_write_hour_tokens": 1_000_000,
        "output_tokens": 1_000_000,
    }
    # Opus 5.6: $4 input, $0.20 cached, $20 output; a cache write is 1.25 and 2 times input
    assert chat_use.list_usd("claude-opus-5-6", **tokens) == Decimal("39")
    assert chat_use.list_usd("claude-opus-5-6-20261201", **tokens) == Decimal("39")
    assert chat_use.list_usd("gpt-6.3-astra", **tokens) is not None
    assert chat_use.list_usd("gpt-9-nova", **tokens) is None


@pytest.mark.django_db
def test_the_command_keeps_the_chats_and_the_jobs_a_machine_pipes_in(monkeypatch):
    def piped(payload):
        monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(payload)))
        out = io.StringIO()
        call_command("record_machine_use", stdout=out)
        return out.getvalue()

    head = {"machine": "yoga", "since": MONDAY.isoformat()}
    both = {**head, "chats": [chat(".claude", MONDAY)], "jobs": [job("claude-family", MONDAY, "1")]}
    assert "1 hours of chats and 1 hours of jobs kept for yoga" in piped(both)
    # a list left out is left as it was: the ledger could not be read that hour
    assert "0 hours of chats kept for yoga" in piped({**head, "chats": []})
    assert (ChatUse.objects.count(), JobUse.objects.count()) == (0, 1)
    # one list refused keeps neither
    bad = {**both, "jobs": [job("key-openai", MONDAY, "1")]}
    with pytest.raises(CommandError, match="Not a plan account"):
        piped(bad)
    assert (ChatUse.objects.count(), JobUse.objects.count()) == (0, 1)
    with pytest.raises(CommandError, match="chats or jobs"):
        piped(head)


@pytest.mark.django_db
def test_the_spending_page_shows_each_accounts_weeks(client):
    client.force_login(
        get_user_model().objects.create_user(username="staff", password="x", is_staff=True)
    )
    now = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    start = now - timedelta(days=3)
    reading("claude-family", start, 0, start + timedelta(days=7))
    reading("claude-family", now - timedelta(hours=1), 55, start + timedelta(days=7), fable=20)
    call("claude-family", now - timedelta(days=1), "3.00")
    page = client.get(reverse("catalog:spending")).content.decode()
    assert "Where each account's week went" in page
    assert "claude-family" in page and "<strong>55%</strong> of the week" in page
    assert "Fable 20%" in page and "Dictionary entry" in page and "$100.00" in page
    assert "· server jobs 100%" in page and '<th scope="col">Where</th>' in page
    assert 'name="until"' in page and "Latest" not in page
    yesterday = str((now - timedelta(days=1)).date())
    picked = client.get(reverse("catalog:spending"), {"until": yesterday})
    assert "<strong>55%</strong> of the week" in picked.content.decode()
    assert "Latest" in picked.content.decode()
    before = client.get(
        reverse("catalog:spending"), {"until": str((start - timedelta(days=2)).date())}
    )
    assert "No meter readings for these weeks." in before.content.decode()


# The laptop's counter ------------------------------------------------------------------------


def counter():
    path = str(Path(__file__).resolve().parents[2] / "chat-use-for-production")
    loader = importlib.machinery.SourceFileLoader("chat_use_for_production", path)
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(module)
    return module


def write(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row) + "\n" for row in rows))


def reply(at, reply_id, model="claude-fable-5-2", session="s1", **usage):
    return {
        "type": "assistant",
        "timestamp": at,
        "sessionId": session,
        "requestId": f"req-{reply_id}",
        "message": {"id": reply_id, "model": model, "usage": usage},
    }


def owner(account, session="s1"):
    return {"type": "session-owner", "accountUuid": account, "sessionId": session}


def test_the_counter_tells_two_sign_ins_apart_in_one_log_folder(tmp_path):
    home = tmp_path
    # two sign-ins; the second one's logs are the first one's folder
    (home / ".claude").mkdir()
    (home / ".claude.json").write_text(json.dumps({"oauthAccount": {"accountUuid": "aaa-family"}}))
    (home / ".claude-2").mkdir()
    (home / ".claude-2" / ".claude.json").write_text(
        json.dumps({"oauthAccount": {"accountUuid": "bbb-almo"}})
    )
    (home / ".claude-2" / "projects").symlink_to(home / ".claude" / "projects")
    project = home / ".claude" / "projects" / "-home-me-book"
    write(
        project / "s1.jsonl",
        [
            owner("aaa-family"),
            reply(
                "2026-12-24T10:05:00.000Z",
                "m1",
                input_tokens=10,
                cache_read_input_tokens=1000,
                cache_creation_input_tokens=300,
                cache_creation={"ephemeral_5m_input_tokens": 100, "ephemeral_1h_input_tokens": 200},
                output_tokens=50,
            ),
            # written again as the reply streams: one reply
            reply("2026-12-24T10:05:01.000Z", "m1", input_tokens=10, output_tokens=50),
            # the chat goes on under the other sign-in
            owner("bbb-almo"),
            reply("2026-12-24T10:40:00.000Z", "m2", input_tokens=5, output_tokens=7),
            reply("2026-12-24T11:10:00.000Z", "m3", model="<synthetic>", output_tokens=9),
            {"type": "user", "timestamp": "2026-12-24T11:11:00.000Z", "message": {"usage": {}}},
        ],
    )
    # a helper's log has no owner line of its own: it ran on its session's account
    write(
        project / "s2" / "subagents" / "agent-1.jsonl",
        [reply("2026-12-24T10:50:00.000Z", "m4", session="s2", output_tokens=11)],
    )
    write(project / "s2.jsonl", [owner("cccother", session="s2")])
    # too old to count
    write(project / "s3.jsonl", [owner("aaa-family"), reply("2026-11-01T10:00:00.000Z", "m0")])

    rows = counter().count(home, datetime(2026, 12, 20, tzinfo=UTC))
    assert rows == [
        {
            "provider": "claude-code",
            "account": ".claude",
            "hour": "2026-12-24T10:00:00+00:00",
            "model": "claude-fable-5-2",
            "replies": 1,
            "input_tokens": 10,
            "cached_input_tokens": 1000,
            "cache_write_tokens": 100,
            "cache_write_hour_tokens": 200,
            "output_tokens": 50,
        },
        {
            "provider": "claude-code",
            "account": ".claude-2",
            "hour": "2026-12-24T10:00:00+00:00",
            "model": "claude-fable-5-2",
            "replies": 1,
            "input_tokens": 5,
            "cached_input_tokens": 0,
            "cache_write_tokens": 0,
            "cache_write_hour_tokens": 0,
            "output_tokens": 7,
        },
        {
            "provider": "claude-code",
            "account": "account-cother",
            "hour": "2026-12-24T10:00:00+00:00",
            "model": "claude-fable-5-2",
            "replies": 1,
            "input_tokens": 0,
            "cached_input_tokens": 0,
            "cache_write_tokens": 0,
            "cache_write_hour_tokens": 0,
            "output_tokens": 11,
        },
    ]


def test_the_counter_takes_a_codex_reply_as_what_the_running_total_grew_by(tmp_path):
    def total(at, read, cached, written):
        usage = {"input_tokens": read, "cached_input_tokens": cached, "output_tokens": written}
        return {
            "type": "event_msg",
            "timestamp": at,
            "payload": {"type": "token_count", "info": {"total_token_usage": usage}},
        }

    write(
        tmp_path / ".codex-2" / "sessions" / "2026" / "12" / "24" / "rollout-2026-12-24-a.jsonl",
        [
            {"type": "turn_context", "payload": {"model": "gpt-6.3-astra"}},
            total("2026-12-24T09:10:00.000Z", 1000, 600, 40),
            # the same total, written again with the meter
            total("2026-12-24T09:10:05.000Z", 1000, 600, 40),
            {"type": "event_msg", "payload": {"type": "token_count", "info": None}},
            total("2026-12-24T09:50:00.000Z", 3000, 2500, 100),
            {"type": "turn_context", "payload": {"model": "gpt-6.2-sol"}},
            total("2026-12-24T10:20:00.000Z", 3500, 2500, 130),
        ],
    )
    rows = counter().count(tmp_path, datetime(2026, 12, 20, tzinfo=UTC))
    assert [
        (
            row["account"],
            row["hour"][11:13],
            row["model"],
            row["replies"],
            row["input_tokens"],
            row["cached_input_tokens"],
            row["output_tokens"],
        )
        for row in rows
    ] == [
        (".codex-2", "09", "gpt-6.3-astra", 2, 500, 2500, 100),
        (".codex-2", "10", "gpt-6.2-sol", 1, 500, 0, 30),
    ]


def test_the_counter_sends_no_jobs_when_the_ledger_cannot_be_read(monkeypatch):
    module = counter()
    since = datetime(2026, 12, 20, tzinfo=UTC)

    class Answer:
        def __init__(self, code, out="", err=""):
            self.returncode, self.stdout, self.stderr = code, out, err

    asked = []

    def run(command, **given):
        asked.append((command, given["input"]))
        return answers.pop(0)

    monkeypatch.setattr(module.subprocess, "run", run)
    answers = [
        Answer(0, '[{"hour": "2026-12-24T10:00:00+00:00", "calls": 3}]\n'),
        Answer(1, err="No such container"),
        Answer(0, "not json"),
    ]
    assert module.ledger_hours("studio-db", since) == [
        {"hour": "2026-12-24T10:00:00+00:00", "calls": 3}
    ]
    assert module.ledger_hours("studio-db", since) is None
    assert module.ledger_hours("studio-db", since) is None
    command, sql = asked[0]
    assert command[:4] == ["docker", "exec", "-i", "studio-db"]
    # only what a plan here was asked: nothing carried in, no blank account, no API key
    assert "created_at >= '2026-12-20T00:00:00+00:00'" in sql
    assert "not r.imported_answer" in sql and "not like 'key-%'" in sql
