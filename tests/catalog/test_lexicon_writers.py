"""Entry writers are set up and switched on the Operations page and run by the host's timer."""

from __future__ import annotations

import subprocess

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from almonium_studio.catalog.models import LexiconWriter
from almonium_studio.dictionary import lexicon_writers


@pytest.fixture(autouse=True)
def every_backend_offered(settings):
    """These tests are of the passes themselves; which backends a machine offers has its own."""

    settings.LEXICON_PUBLISH_TARGETS = ["local", "dictionary"]


pytestmark = pytest.mark.django_db


@pytest.fixture
def accounts(settings):
    settings.CLAUDE_CONFIG_DIRS = ["/home/me/.claude", "/home/me/.claude-2"]


def _add(**overrides):
    fields = {
        "account": ".claude-2",
        "language": "en",
        "word_list": "en-deep",
        "workers": 4,
        "pause_at_percent": 100,
        "model": "claude-opus-5-6",
        "effort": "high",
        "by": "editor",
        **overrides,
    }
    return lexicon_writers.add_writer(**fields)


def test_all_four_new_languages_can_be_written_and_published(accounts):
    for language in ("uk", "ru", "pl", "nl"):
        assert _add(language=language).language == language
    request = lexicon_writers.request_publish(target="dictionary", languages="uk,ru,pl,nl")
    assert request.languages == "uk,ru,pl,nl"


def test_a_writer_is_added_off_and_checked(accounts):
    writer = _add()
    assert not writer.running and writer.account == ".claude-2"

    with pytest.raises(ValueError, match="Entries are written for"):
        _add(language="ja", word_list="v4-new")
    with pytest.raises(ValueError, match="would write the same words"):
        _add(account=".claude")
    with pytest.raises(ValueError, match="one of the accounts"):
        _add(account=".codex", word_list="other")
    with pytest.raises(ValueError, match="list"):
        _add(word_list="../etc/passwd")


def test_the_page_adds_starts_pauses_and_removes_a_writer(client, accounts):
    user = get_user_model().objects.create_user("editor", password="x", is_staff=True)
    client.force_login(user)
    url = reverse("catalog:lexicon-writer")

    client.post(
        url,
        {
            "action": "add",
            "account": ".claude-2",
            "language": "de",
            "word_list": "v4-new",
            "workers": "2",
            "pause_at_percent": "90",
            "model": "claude-opus-5-6",
            "effort": "high",
            "start": "1",
        },
    )
    writer = LexiconWriter.objects.get()
    assert writer.running and writer.pause_at_percent == 90

    client.post(url, {"action": "pause", "writer": writer.id})
    writer.refresh_from_db()
    assert not writer.running

    page = client.get(reverse("catalog:operations"), {"show": "entries"}).content.decode()
    assert "v4-new" in page and "Start" in page

    client.post(url, {"action": "remove", "writer": writer.id})
    assert not LexiconWriter.objects.exists()


def test_only_staff_may_switch_writers(client):
    assert client.post(reverse("catalog:lexicon-writer"), {"action": "add"}).status_code == 302
    assert not LexiconWriter.objects.exists()


class FakeSystemd:
    """systemctl --user as the reconcile calls it, with units that are active or not."""

    def __init__(self, active=(), listed=()):
        self.active = set(active)
        self.listed = set(listed) | set(active)
        self.calls = []

    def __call__(self, command, **kwargs):
        args = command[2:]
        self.calls.append(" ".join(args))
        out = ""
        if args[0] == "is-active":
            out = "active" if args[1] in self.active else "inactive"
        elif args[0] in ("start", "restart"):
            self.active.add(args[1])
            self.listed.add(args[1])
        elif args[0] == "stop":
            self.active.discard(args[1])
        elif args[0] == "list-units":
            out = "\n".join(f"{unit} loaded active running x" for unit in sorted(self.listed))
        return subprocess.CompletedProcess(command, 0, stdout=out, stderr="")


@pytest.fixture
def host(tmp_path, monkeypatch, settings, accounts):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    backend = tmp_path / "almonium-studio"
    (backend / "lexicon" / "out" / "logs").mkdir(parents=True)
    settings.LEXICON_CHECKOUT_DIR = str(backend)
    return tmp_path


def test_the_host_starts_a_writer_that_is_on_and_reports_it(host):
    writer = _add()
    lexicon_writers.set_running(writer, True, by="editor")
    systemd = FakeSystemd()

    done = lexicon_writers.reconcile(runner=systemd)

    unit = f"almonium-lexicon-writer@{writer.id}.service"
    assert f"start {unit}" in systemd.calls
    assert any(line.startswith(unit) for line in done)
    env = (host / "home" / ".config" / "almonium" / f"lexicon-writer-{writer.id}.env").read_text()
    assert "CLAUDE_CONFIG_DIR=" in env and env.count(".claude-2") == 1
    assert "SCRIPT=claude_code_writer.py" in env
    assert "--headwords en-deep --workers 4 --pause-session" in env
    template = host / "home" / ".config" / "systemd" / "user" / "almonium-lexicon-writer@.service"
    assert "systemd-inhibit --what=sleep:idle" in template.read_text()
    writer.refresh_from_db()
    assert writer.state == "active" and writer.checked_at

    # nothing changed since: the next pass leaves it alone
    systemd.calls.clear()
    lexicon_writers.reconcile(runner=systemd)
    assert not any(call.startswith(("start", "restart", "stop")) for call in systemd.calls)


def test_the_host_stops_a_paused_writer_and_one_removed_from_the_page(host):
    paused = _add()
    stale = "almonium-lexicon-writer@999.service"
    systemd = FakeSystemd(active={f"almonium-lexicon-writer@{paused.id}.service", stale})

    lexicon_writers.reconcile(runner=systemd)

    assert f"stop almonium-lexicon-writer@{paused.id}.service" in systemd.calls
    assert f"stop {stale}" in systemd.calls


def test_a_writer_at_the_end_of_its_list_switches_itself_off(host):
    writer = _add()
    lexicon_writers.set_running(writer, True, by="editor")
    lexicon_writers.log_path(writer.id).write_text(
        "cc-claude-opus-5-5-v4 en zymurgy 1 lexemes\ndone\n"
    )

    lexicon_writers.reconcile(runner=FakeSystemd())

    writer.refresh_from_db()
    assert not writer.running and writer.state == "finished" and writer.last_line == "done"


def test_a_finished_writer_given_another_list_starts_on_it(host):
    writer = _add()
    lexicon_writers.set_running(writer, True, by="editor")
    lexicon_writers.log_path(writer.id).write_text("done\n")
    lexicon_writers.reconcile(runner=FakeSystemd())
    writer.refresh_from_db()
    assert writer.state == "finished"

    writer.word_list, writer.running = "es-deep", True
    writer.save()
    systemd = FakeSystemd()
    lexicon_writers.reconcile(runner=systemd)

    writer.refresh_from_db()
    assert f"start almonium-lexicon-writer@{writer.id}.service" in systemd.calls
    assert writer.running and writer.state == "active"


def test_the_dashboard_has_the_writers_and_its_buttons_come_back_to_it(client, accounts):
    user = get_user_model().objects.create_user("staff", password="x", is_staff=True)
    client.force_login(user)
    writer = LexiconWriter.objects.create(
        account=".claude-2", language="en", word_list="healthy", running=True, state="active"
    )
    LexiconWriter.objects.create(account=".claude", language="de", word_list="healthy")

    page = client.get(reverse("catalog:dashboard")).content.decode()

    assert "Entries · 1 writer on" in page and "· 1 off" in page
    assert 'name="back" value="dashboard"' in page
    response = client.post(
        reverse("catalog:lexicon-writer"),
        {"action": "pause", "writer": writer.id, "back": "dashboard"},
    )
    assert response.url == reverse("catalog:dashboard") + "#entries"
    writer.refresh_from_db()
    assert not writer.running


def test_a_writer_stops_when_its_claude_account_is_paused_and_resumes_when_lifted(host):
    from almonium_studio.catalog.models import PlanAccountPause

    writer = _add(account=".claude")
    lexicon_writers.set_running(writer, True, by="editor")
    unit = f"almonium-lexicon-writer@{writer.id}.service"
    systemd = FakeSystemd(active={unit})

    PlanAccountPause.objects.create(provider="claude-code", account=".claude", note="Paused by app")
    done = lexicon_writers.reconcile(runner=systemd)

    assert f"stop {unit}" in systemd.calls
    assert any("account paused" in line for line in done)
    writer.refresh_from_db()
    assert writer.running and writer.state == "account paused"

    # unpausing the account in the AI panel brings the writer back up on the next pass
    systemd.calls.clear()
    PlanAccountPause.objects.filter(provider="claude-code", account=".claude").delete()
    lexicon_writers.reconcile(runner=systemd)

    assert f"start {unit}" in systemd.calls
    writer.refresh_from_db()
    assert writer.running and writer.state == "active"


def test_archiving_a_claude_account_hides_it_from_choices_and_stops_its_writer(host, settings):
    from almonium_studio.catalog.models import PlanAccount

    settings.CLAUDE_CONFIG_DIRS = ["/home/me/.claude", "/home/me/.claude-2"]
    writer = _add(account=".claude-2")
    lexicon_writers.set_running(writer, True, by="editor")
    unit = f"almonium-lexicon-writer@{writer.id}.service"
    systemd = FakeSystemd(active={unit})

    PlanAccount.objects.create(provider="claude-code", account=".claude-2", archived=True)
    assert lexicon_writers.claude_accounts() == [".claude"]

    done = lexicon_writers.reconcile(runner=systemd)
    assert f"stop {unit}" in systemd.calls
    assert any("account archived" in line for line in done)
    writer.refresh_from_db()
    assert writer.running and writer.state == "account archived"

    # restoring brings it back to choices and restarts the writer
    systemd.calls.clear()
    PlanAccount.objects.filter(provider="claude-code", account=".claude-2").update(archived=False)
    assert lexicon_writers.claude_accounts() == [".claude", ".claude-2"]
    lexicon_writers.reconcile(runner=systemd)
    assert f"start {unit}" in systemd.calls
    writer.refresh_from_db()
    assert writer.running and writer.state == "active"


def test_lexicon_publish_queues_ingests_and_publishes_on_the_host(client, host):
    from almonium_studio.catalog.models import LexiconPublishRun

    user = get_user_model().objects.create_user("staff", password="x", is_staff=True)
    client.force_login(user)

    response = client.post(
        reverse("catalog:lexicon-publish"),
        {"target": "dictionary", "languages": "en", "back": "dashboard"},
    )
    assert response.url == reverse("catalog:dashboard") + "#entries"
    run = LexiconPublishRun.objects.get()
    assert (run.target, run.languages, run.status) == ("dictionary", "en", "queued")

    # duplicate request while queued is refused
    client.post(
        reverse("catalog:lexicon-publish"),
        {"target": "dictionary", "languages": "en", "back": "dashboard"},
    )
    assert LexiconPublishRun.objects.count() == 1

    # configure the dictionary target in host-side env file
    cfg = host / "home" / ".config" / "almonium"
    cfg.mkdir(parents=True, exist_ok=True)
    (cfg / "lexicon-targets.env").write_text(
        "LEXICON_DICTIONARY_URL=https://lexicon.almonium.com/v1\n"
        "LEXICON_DICTIONARY_SECRET=super-secret\n",
        encoding="utf-8",
    )

    calls = []

    def fake_runner(command, **kwargs):
        calls.append((command, kwargs.get("env") or {}))
        if command[0] == "systemctl":
            return subprocess.CompletedProcess(command, 0, stdout="", stderr="")
        if "publish_entries.py" in command[1]:
            return subprocess.CompletedProcess(
                command,
                0,
                stdout="42 accepted, 0 rejected (0 whole batches failed) in 3s\n",
                stderr="",
            )
        return subprocess.CompletedProcess(command, 0, stdout="ingested\n", stderr="")

    done = lexicon_writers.reconcile(runner=fake_runner)

    run.refresh_from_db()
    assert run.status == LexiconPublishRun.Status.SUCCEEDED
    assert (run.accepted, run.rejected) == (42, 0)
    assert any("lexicon publish -> dictionary: 42 accepted, 0 rejected" in line for line in done)
    script_calls = [c for c in calls if c[0][0] != "systemctl"]
    assert len(script_calls) == 2
    assert "ingest_v4.py" in script_calls[0][0][1] and "--langs" in script_calls[0][0]
    assert "publish_entries.py" in script_calls[1][0][1]
    assert "--backend" in script_calls[1][0]
    assert "https://lexicon.almonium.com/v1" in script_calls[1][0]
    assert script_calls[1][1].get("ALMONIUM_STUDIO_PUBLISHER_SECRET") == "super-secret"

    page = client.get(reverse("catalog:dashboard")).content.decode()
    assert "Publish to Dictionary" in page and "42 accepted" in page


def test_lexicon_publish_syncs_cached_audio_clips_after_publishing(host, monkeypatch):
    monkeypatch.setenv("LEXICON_LOCAL_URL", "http://localhost:9996/v1")  # a scratch dictionary
    from almonium_studio.catalog.models import LexiconPublishRun

    audio_dir = host / "almonium-studio" / "lexicon" / "out" / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    run = LexiconPublishRun.objects.create(
        target=LexiconPublishRun.Target.LOCAL,
        languages="en,it",
        requested_by="editor",
    )

    calls = []

    def fake_runner(command, **kwargs):
        calls.append((command, kwargs.get("env") or {}))
        if command[0] == "systemctl":
            return subprocess.CompletedProcess(command, 0, stdout="", stderr="")
        if "publish_entries.py" in command[1]:
            return subprocess.CompletedProcess(
                command,
                0,
                stdout="10 accepted, 0 rejected (0 whole batches failed) in 1s\n",
                stderr="",
            )
        if "render_clips.py" in command[1]:
            return subprocess.CompletedProcess(
                command,
                0,
                stdout=(
                    "| Language | Pending | Rendered | Verified |\n"
                    "|---|---|---|---|\n"
                    "| en | 10 | 6 | 6 |\n"
                ),
                stderr="",
            )
        return subprocess.CompletedProcess(command, 0, stdout="ingested\n", stderr="")

    done = lexicon_writers.reconcile(runner=fake_runner)

    run.refresh_from_db()
    assert run.status == LexiconPublishRun.Status.SUCCEEDED
    assert "6 cached clips synced" in run.last_line
    assert any("6 cached clips synced" in line for line in done)
    script_calls = [c[0] for c in calls if c[0][0] != "systemctl"]
    assert len(script_calls) == 3
    assert "render_clips.py" in script_calls[2][1]
    assert "--cached-only" in script_calls[2]
    # "it" has no voice yet, so only "en" is passed to render_clips.py
    assert script_calls[2][script_calls[2].index("--langs") + 1] == "en"


def test_a_writer_on_googles_plan_runs_the_seat_writer_for_the_dictionary(host):
    with pytest.raises(ValueError, match="antigravity-cli serves"):
        _add(
            account="antigravity-cli", language="it", word_list="healthy", model="claude-fable-5-2"
        )
    writer = _add(
        account="antigravity-cli",
        language="it",
        word_list="healthy",
        model="gemini-4-carbon",
        effort="medium",
    )
    lexicon_writers.set_running(writer, True, by="editor")
    systemd = FakeSystemd()

    lexicon_writers.reconcile(runner=systemd)

    assert f"start almonium-lexicon-writer@{writer.id}.service" in systemd.calls
    env = (host / "home" / ".config" / "almonium" / f"lexicon-writer-{writer.id}.env").read_text()
    assert "SCRIPT=seat_writer.py" in env and "CLAUDE_CONFIG_DIR" not in env
    assert "--seat agy:gemini-4-carbon:medium --headwords healthy --langs it" in env
    assert "--out review-writer-agy-carbon-medium-healthy --for-dictionary" in env
    writer.model, writer.effort = "claude-opus-5-5", "high"
    assert lexicon_writers.gemini_folder(writer) == "review-writer-agy-opus-high-healthy"
    writer.model, writer.effort = "gemini-4-neon", "medium"
    assert lexicon_writers.gemini_folder(writer) == "review-writer-agy-neon-medium-healthy"
    assert "--seat agy:gemini-4-neon:medium" in lexicon_writers.env_text(writer)


def test_a_writer_on_googles_plan_stops_while_that_plan_is_paused(host):
    from almonium_studio.catalog.models import PlanAccountPause

    writer = _add(
        account="antigravity-cli", language="it", word_list="healthy", model="gemini-4-carbon"
    )
    lexicon_writers.set_running(writer, True, by="editor")
    PlanAccountPause.objects.create(provider="antigravity", account="antigravity-cli")
    systemd = FakeSystemd(active={f"almonium-lexicon-writer@{writer.id}.service"})

    done = lexicon_writers.reconcile(runner=systemd)

    assert any("account paused" in line for line in done)
    writer.refresh_from_db()
    assert writer.state == "account paused" and writer.running


def test_a_host_without_this_code_is_told_what_the_page_wants_and_says_what_it_found(
    accounts, settings, monkeypatch
):
    import io
    import json

    from django.core.management import call_command

    from almonium_studio.catalog.models import PlanAccountPause

    monkeypatch.setenv("ALMONIUM_STUDIO_PUBLISHER_SECRET", "s3cret")
    settings.LEXICON_GATEWAY_URL = "https://books.test/api/v1"
    on = _add(language="en")
    off = _add(language="de")
    held = _add(language="fr", account=".claude")
    LexiconWriter.objects.filter(id__in=[on.id, held.id]).update(running=True)
    PlanAccountPause.objects.create(provider="claude-code", account=".claude")

    out = io.StringIO()
    call_command("lexicon_writers", "--desired", stdout=out)
    wanted = {one["id"]: one for one in json.loads(out.getvalue())}

    assert wanted[on.id]["run"] and not wanted[off.id]["run"]
    assert not wanted[held.id]["run"] and wanted[held.id]["held"] == "account paused"
    # the writer's file tells it where the running gateway is
    assert "ALMONIUM_GATEWAY_URL=https://books.test/api/v1" in wanted[on.id]["env"]
    assert "--langs en" in wanted[on.id]["env"]

    found = [
        {"id": on.id, "state": "active", "last_line": "cc-claude-opus-5-5-v4 en earn 1 lexemes"},
        {"id": held.id, "state": "finished", "last_line": "done", "finished": True},
        {"id": 999_999, "state": "active"},
    ]
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(found)))
    call_command("lexicon_writers", "--report", stdout=io.StringIO())

    on.refresh_from_db()
    held.refresh_from_db()
    assert on.state == "active" and on.last_line.endswith("1 lexemes") and on.checked_at
    assert held.state == "finished" and not held.running


@pytest.mark.django_db
def test_a_host_without_this_code_runs_the_publish_passes_and_says_how_each_went():
    from almonium_studio.catalog.models import LexiconPublishRun

    asked = lexicon_writers.request_publish(target="dictionary", languages="en,de", by="owner")
    lexicon_writers.request_publish(target="local", by="owner")  # the laptop's own, not a host's

    assert lexicon_writers.publishes_wanted() == [
        {"id": asked.id, "target": "dictionary", "languages": "en,de"}
    ]

    lexicon_writers.record_publish({"id": asked.id, "status": "running"})
    asked.refresh_from_db()
    assert asked.status == "running" and asked.started_at and asked.finished_at is None
    assert lexicon_writers.publishes_wanted() == []

    lexicon_writers.record_publish(
        {
            "id": asked.id,
            "status": "failed",
            "accepted": 40,
            "rejected": 2,
            "last_line": "40 accepted, 2 rejected",
        }
    )
    asked.refresh_from_db()
    assert (asked.status, asked.accepted, asked.rejected) == ("failed", 40, 2)
    assert asked.finished_at

    # a pass the host's timer started by itself gets a row of its own
    audit = {"summary": "1 overlap", "details": ["Andaman, andaman"]}
    own = lexicon_writers.record_publish(
        {"target": "dictionary", "status": "succeeded", "accepted": 12, "audit": audit}
    )
    row = LexiconPublishRun.objects.get(id=own)
    assert row.audit == audit
    update = {"target": "dictionary", "audit_only": True, "audit": {"summary": "checked"}}
    assert lexicon_writers.record_publish(update) == own
    row.refresh_from_db()
    assert row.audit == update["audit"]
    assert (row.target, row.status, row.accepted, row.requested_by) == (
        "dictionary",
        "succeeded",
        12,
        "the host's timer",
    )

    with pytest.raises(ValueError):
        lexicon_writers.record_publish({"target": "dictionary", "status": "queued"})


@pytest.mark.django_db
def test_a_machine_offers_only_the_backends_it_is_to_fill(settings):
    settings.LEXICON_PUBLISH_TARGETS = ["local"]  # the owner's machine
    assert [t["name"] for t in lexicon_writers.publish_summary()["targets"]] == ["local"]
    assert lexicon_writers.publish_summary()["automatic"] is False
    with pytest.raises(ValueError, match="filled from the Oracle host"):
        lexicon_writers.request_publish(target="dictionary", by="owner")

    settings.LEXICON_PUBLISH_TARGETS = ["dictionary"]  # production's page
    summary = lexicon_writers.publish_summary()
    assert [t["name"] for t in summary["targets"]] == ["dictionary"]
    assert summary["automatic"] is True

    settings.LEXICON_PUBLISH_TARGETS = []  # staging's page: nothing to press
    assert lexicon_writers.publish_summary() == {}


def test_a_writer_that_finished_its_list_goes_on_when_the_list_grew(accounts):
    finished, stopped = (
        _add(language="de", word_list="books"),
        _add(language="fr", word_list="books"),
    )
    LexiconWriter.objects.filter(id=finished.id).update(last_line="done")
    LexiconWriter.objects.filter(id=stopped.id).update(last_line="fr maison 3 lexemes")
    assert lexicon_writers.list_grew("de", "books") == 1
    assert lexicon_writers.list_grew("fr", "books") == 0  # the owner stopped it on the way
    assert lexicon_writers.list_grew("de", "healthy") == 0
    finished.refresh_from_db()
    stopped.refresh_from_db()
    assert finished.running and not stopped.running


@pytest.mark.django_db
def test_a_publish_whose_program_stopped_does_not_stop_the_ones_after_it():
    from datetime import timedelta

    from django.utils import timezone

    from almonium_studio.catalog.models import LexiconPublishRun
    from almonium_studio.dictionary.lexicon_writers import publishes_wanted, request_publish

    def started(minutes):
        return LexiconPublishRun.objects.create(
            target="dictionary",
            status="running",
            started_at=timezone.now() - timedelta(minutes=minutes),
        )

    slow, stopped = started(40), started(200)
    assert publishes_wanted() == []
    slow.refresh_from_db()
    stopped.refresh_from_db()
    assert (slow.status, stopped.status) == ("running", "failed") and stopped.finished_at

    LexiconPublishRun.objects.filter(pk=slow.pk).update(
        started_at=timezone.now() - timedelta(hours=4)
    )
    assert request_publish(target="dictionary").status == "queued"


@pytest.fixture
def server_codex(settings, monkeypatch):
    settings.LEXICON_PUBLISH_TARGETS = ["dictionary"]
    settings.AI_PLANS = "codex"
    settings.LEXICON_GATEWAY_URL = "https://studio.example/api/v1"
    settings.CODEX_HOMES = ["/plans/home", "/plans/family"]
    monkeypatch.setenv("ALMONIUM_STUDIO_PUBLISHER_SECRET", "test-studio")


@pytest.mark.parametrize("word_list", ["names", "booknames"])
def test_astra_name_lists_use_the_server_queue_in_eights(server_codex, word_list, client):
    user = get_user_model().objects.create_user("names-editor", is_staff=True)
    client.force_login(user)
    page = client.get(reverse("catalog:operations"), {"show": "entries"}).content.decode()
    assert "codex" in page and lexicon_writers.ASTRA in page
    client.post(
        reverse("catalog:lexicon-writer"),
        dict(
            action="add",
            language="en",
            word_list=word_list,
            account="codex",
            model=lexicon_writers.ASTRA,
            workers=46,
            start="1",
        ),
    )
    (row,) = lexicon_writers.desired()
    assert row["run"]
    env = row["env"]
    assert "ALMONIUM_GATEWAY_URL=https://studio.example/api/v1" in env
    assert "SCRIPT=seat_writer.py" in env
    assert f"--seat codex:{lexicon_writers.ASTRA}:high --headwords {word_list}" in env
    assert "--out review-writer-codex-astra-high-names --for-dictionary --workers 46 " in env
    assert "--batch-size 8" in env and "--book-run" not in env
    assert "CLAUDE_CONFIG_DIR" not in env


def test_only_server_name_lists_can_use_astra_and_the_larger_worker_limit(server_codex, settings):
    args = dict(account="codex", model=lexicon_writers.ASTRA, word_list="names")
    with pytest.raises(ValueError, match="names or booknames"):
        _add(**{**args, "word_list": "healthy"})
    with pytest.raises(ValueError, match="codex serves"):
        _add(account="codex", word_list="names")
    with pytest.raises(ValueError, match="workers"):
        _add(**args, workers=73)
    with pytest.raises(ValueError, match="workers"):
        _add(account="antigravity-cli", model=lexicon_writers.GEMINI_MODELS[0], workers=7)
    settings.LEXICON_PUBLISH_TARGETS = []
    assert "codex" not in lexicon_writers.accounts()
    with pytest.raises(ValueError, match="accounts"):
        _add(**args)


def test_astra_writer_waits_for_a_gateway_and_an_open_plan(server_codex, settings, host):
    from almonium_studio.catalog.models import PlanAccount, PlanAccountPause

    writer = _add(account="codex", model=lexicon_writers.ASTRA, word_list="booknames")
    lexicon_writers.set_running(writer, True, by="editor")
    PlanAccountPause.objects.create(provider="codex", account="home")
    assert lexicon_writers.desired()[0]["run"]
    plan = PlanAccount.objects.create(provider="codex", account="family", archived=True)
    row = lexicon_writers.desired()[0]
    assert not row["run"] and row["held"] == "account paused"
    plan.delete()
    settings.LEXICON_GATEWAY_URL = ""
    row = lexicon_writers.desired()[0]
    assert not row["run"] and row["held"] == "gateway unavailable" and not row["env"]
    systemd = FakeSystemd()
    lexicon_writers.reconcile(runner=systemd)
    assert not any("start " in command for command in systemd.calls)
