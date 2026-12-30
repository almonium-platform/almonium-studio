"""The host's publish pass (lexicon/host/publish-entries): which languages it derives, and in what order when
every entry has to be derived again. Its calls to git, ingest and the dictionary are stood in for."""

import importlib.machinery
import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "host" / "publish-entries"


@pytest.fixture
def host(tmp_path, monkeypatch):
    loader = importlib.machinery.SourceFileLoader("host_publish_entries", str(SCRIPT))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(module)
    monkeypatch.setattr(module, "STATE", tmp_path / "publish-state.json")
    return module


def git(repo, *command):
    return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.com", *command],
                          capture_output=True, text=True, check=True).stdout.strip()


def commit(repo, *paths):
    for path in paths:
        (repo / path).parent.mkdir(parents=True, exist_ok=True)
        (repo / path).write_text((repo / path).read_text() + "x" if (repo / path).exists() else "x")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "entries")
    return git(repo, "rev-parse", "HEAD")


def test_only_the_languages_whose_files_changed_are_read(host, tmp_path, monkeypatch):
    repo = tmp_path / "data"
    repo.mkdir()
    git(repo, "init", "-q")
    monkeypatch.setattr(host, "DATA_GIT", repo / ".git")
    first = commit(repo, "README.md", "cc-claude-opus-5-6-v4/en/color.json")
    swedish = commit(repo, "cc-claude-opus-5-6-v4/sv/bil.json", "cc-claude-opus-5-6-v4/sv/bil.meta.json", "repair/_mended.yoga.json")
    assert host.changed_languages(first, swedish) == ["sv"]
    more = commit(repo, "review-family-20261223/uk/світіння.json", "enrichment/fr/abc123/one.json", "repair/codex-gpt-6.1-sol-high-v4/en/x.json",
                  "cc-claude-opus-5-6-v4/tr/en.json", "README.md")
    assert host.changed_languages(swedish, more) == ["en", "fr", "tr", "uk"]  # tr/en.json is a Turkish word
    assert host.changed_languages(more, more) == []
    # a file of no one language, or no commit to compare with: every language
    marked = commit(repo, "review-family-20261223/written-for-the-dictionary")
    assert host.changed_languages(more, marked) is None
    assert host.changed_languages(None, marked) is None and host.changed_languages("0" * 40, marked) is None


class Derive:
    """A derive that was started: it has ended after it was looked at `looks` times."""

    def __init__(self, options, looks=1, returncode=0):
        self.args, self.looks, self.code, self.returncode = options, looks, returncode, None

    def poll(self):
        self.looks -= 1
        if self.looks <= 0:
            self.returncode = self.code
        return self.returncode


class Pass:
    """One pass with everything outside it stood in for; `calls` is what it ran, in order."""

    def __init__(self, host, monkeypatch, head="b", changed=(("sv",),), code="rules-1", heads_after=(), at_once=1, looks=None, fails=()):
        self.calls, self.heads_after, changed = [], list(heads_after), list(changed)
        monkeypatch.setattr(host, "publish_suggestions", lambda: True)
        monkeypatch.setattr(host, "spellings", lambda: True)
        monkeypatch.setattr(host, "web_container", lambda environment: None)
        monkeypatch.setattr(host, "changed_languages",
                            lambda old, new: None if old is None else list(changed.pop(0) if len(changed) > 1 else changed[0]))
        last = [head]
        monkeypatch.setattr(host, "data_head", lambda: last.__setitem__(0, self.heads_after.pop(0)) or last[0] if self.heads_after else last[0])
        monkeypatch.setattr(host, "send", lambda page, languages=(): self.calls.append(" ".join(["publish", *languages])) or True)
        monkeypatch.setattr(host, "places", lambda running: at_once)
        monkeypatch.setattr(host, "largest_first", list)
        monkeypatch.setattr(host.time, "sleep", lambda seconds: None)

        def start(*options):
            self.calls.append("start " + " ".join(options))
            return Derive(options, (looks or {}).get(options[1], 1), 1 if options[1] in fails else 0)

        monkeypatch.setattr(host, "start", start)
        monkeypatch.setattr(host, "ended", lambda process: subprocess.CompletedProcess(process.args, process.returncode, "", "it broke"))

        def run(*command, **more):
            if "rev-parse" in command:
                return subprocess.CompletedProcess(command, 0, head, "")
            options = command[command.index("lexicon/ingest_v4.py") + 1:] if "lexicon/ingest_v4.py" in command else ()
            if "--code-mark" in command:
                return subprocess.CompletedProcess(command, 0, code, "")
            if "--languages" in command:
                return subprocess.CompletedProcess(command, 0, "en sv tr", "")
            self.calls.append("ingest " + " ".join(options))
            return subprocess.CompletedProcess(command, 0, "", "")

        monkeypatch.setattr(host, "run", run)


def test_an_ordinary_pass_derives_the_changed_languages_and_publishes(host, monkeypatch):
    import time

    host.STATE.write_text(json.dumps({"head": "a", "whole": time.strftime("%Y-%m-%d"), "code": "rules-1"}))
    one = Pass(host, monkeypatch, changed=(("sv", "tr"),))
    assert host.main() == 0
    assert one.calls == ["ingest --langs sv,tr", "publish"]
    assert json.loads(host.STATE.read_text())["head"] == "b"


def test_when_a_script_changed_what_is_new_is_published_first_and_between_the_languages(host, monkeypatch):
    import time

    today = time.strftime("%Y-%m-%d")
    host.STATE.write_text(json.dumps({"head": "a", "whole": today, "code": "rules-1"}))
    # Swedish entries come in while English is being derived
    one = Pass(host, monkeypatch, code="rules-2", heads_after=["c"])
    assert host.main() == 0
    assert one.calls == ["ingest --new-only --langs sv", "publish",
                         "start --langs en", "ingest --new-only --langs sv", "publish sv",
                         "start --langs sv", "start --langs tr", "publish"]
    assert json.loads(host.STATE.read_text()) == {"head": "c", "whole": today, "code": "rules-2"}


def test_languages_are_derived_side_by_side_and_a_language_being_derived_waits_for_its_new_entries(host, monkeypatch):
    import time

    today = time.strftime("%Y-%m-%d")
    host.STATE.write_text(json.dumps({"head": "a", "whole": today, "code": "rules-1"}))
    # two places; English takes three looks; English and Swedish entries come in while it runs
    one = Pass(host, monkeypatch, code="rules-2", changed=(("sv",), ("en", "sv")), heads_after=["c"], at_once=2, looks={"en": 3})
    assert host.main() == 0
    assert one.calls == ["ingest --new-only --langs sv", "publish",
                         "start --langs en", "start --langs sv",
                         "ingest --new-only --langs sv", "publish sv",  # Swedish has ended; English has not, and waits
                         "start --langs tr",
                         "ingest --new-only --langs en", "publish en",
                         "publish"]
    assert json.loads(host.STATE.read_text())["head"] == "c"


def test_the_first_pass_of_a_day_derives_every_entry_after_what_is_new(host, monkeypatch):
    host.STATE.write_text(json.dumps({"head": "a", "whole": "2026-12-24", "code": "rules-1"}))
    one = Pass(host, monkeypatch)
    assert host.main() == 0
    assert one.calls == ["ingest --new-only --langs sv", "publish",
                         "start --langs en --all", "start --langs sv --all", "start --langs tr --all", "publish"]


def test_a_derive_that_fails_lets_the_others_end_and_the_pass_is_not_remembered_as_done(host, monkeypatch):
    import time

    before = {"head": "a", "whole": time.strftime("%Y-%m-%d"), "code": "rules-1"}
    host.STATE.write_text(json.dumps(before))
    one = Pass(host, monkeypatch, code="rules-2", at_once=2, looks={"en": 3}, fails=("sv",))
    assert host.main() == 1
    assert one.calls == ["ingest --new-only --langs sv", "publish", "start --langs en", "start --langs sv"]  # Turkish is not begun
    assert json.loads(host.STATE.read_text()) == before


def test_nothing_new_and_nothing_asked_and_the_pass_does_nothing(host, monkeypatch):
    import time

    host.STATE.write_text(json.dumps({"head": "b", "whole": time.strftime("%Y-%m-%d"), "code": "rules-1"}))
    one = Pass(host, monkeypatch)
    assert host.main() == 0 and one.calls == []


def test_as_many_languages_at_once_as_processors_are_idle_and_memory_allows_and_never_the_last_one(host, monkeypatch):
    monkeypatch.setattr(host.os, "cpu_count", lambda: 4)
    monkeypatch.setattr(host, "memory_places", lambda: 3)
    load = [0.4]
    monkeypatch.setattr(host.os, "getloadavg", lambda: (load[0], 0, 0))
    assert host.places(0) == 3  # an idle host: all but one processor
    load[0] = 3.3
    assert host.places(3) == 3  # our three derives are that load
    load[0] = 12.6
    assert host.places(0) == 1 and host.places(1) == 1  # a busy host: one, as before
    load[0] = 2.5
    assert host.places(1) == 2
    monkeypatch.setattr(host, "memory_places", lambda: 1)  # the unit's memory holds one derive
    load[0] = 0.2
    assert host.places(0) == 1


def test_an_idle_tick_continues_the_lookup_audit_without_publishing(host, tmp_path, monkeypatch):
    monkeypatch.setattr(host, "HOME", tmp_path)
    calls, told = [], []
    report = {"summary": "1 overlap", "details": ["Andaman, andaman"]}

    def run(*args, **kwargs):
        calls.append(args)
        return subprocess.CompletedProcess(args, 0, "Publication audit " + json.dumps(report), "")

    monkeypatch.setattr(host, "run", run)
    monkeypatch.setattr(host, "tell", lambda page, result: told.append(result))
    assert host.continue_audit("page")
    assert len(calls) == 1 and "--audit-only" in calls[0]
    assert told == [{"target": "dictionary", "audit_only": True, "audit": report}]
    path = tmp_path / "data/out/lexicon-s4/_published/lexicon-almonium-com-v1.audit.json"
    path.parent.mkdir(parents=True)
    path.write_text('{"pending": 0, "errors": []}')
    assert host.continue_audit("page") and len(calls) == 1
