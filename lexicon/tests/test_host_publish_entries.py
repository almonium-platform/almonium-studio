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


class Pass:
    """One pass with everything outside it stood in for; `calls` is what it ran, in order."""

    def __init__(self, host, monkeypatch, head="b", changed=("sv",), code="rules-1", heads_after=()):
        self.calls, self.heads_after = [], list(heads_after)
        monkeypatch.setattr(host, "publish_suggestions", lambda: True)
        monkeypatch.setattr(host, "spellings", lambda: True)
        monkeypatch.setattr(host, "web_container", lambda environment: None)
        monkeypatch.setattr(host, "changed_languages", lambda old, new: None if old is None else list(changed))
        monkeypatch.setattr(host, "data_head", lambda: self.heads_after.pop(0) if self.heads_after else head)
        monkeypatch.setattr(host, "send", lambda page: self.calls.append("publish") or True)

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
    one = Pass(host, monkeypatch, changed=("sv", "tr"))
    assert host.main() == 0
    assert one.calls == ["ingest --langs sv,tr", "publish"]
    assert json.loads(host.STATE.read_text())["head"] == "b"


def test_when_a_script_changed_what_is_new_is_published_first_and_between_the_languages(host, monkeypatch):
    import time

    today = time.strftime("%Y-%m-%d")
    host.STATE.write_text(json.dumps({"head": "a", "whole": today, "code": "rules-1"}))
    # Turkish entries come in while English is being derived
    one = Pass(host, monkeypatch, changed=("sv",), code="rules-2", heads_after=["c", "c", "c"])
    assert host.main() == 0
    assert one.calls == ["ingest --new-only --langs sv", "publish",
                         "ingest --langs en", "ingest --new-only --langs sv", "publish",
                         "ingest --langs sv", "ingest --langs tr", "publish"]
    assert json.loads(host.STATE.read_text()) == {"head": "c", "whole": today, "code": "rules-2"}


def test_the_first_pass_of_a_day_derives_every_entry_after_what_is_new(host, monkeypatch):
    host.STATE.write_text(json.dumps({"head": "a", "whole": "2026-12-24", "code": "rules-1"}))
    one = Pass(host, monkeypatch, changed=("sv",))
    assert host.main() == 0
    assert one.calls == ["ingest --new-only --langs sv", "publish",
                         "ingest --langs en --all", "ingest --langs sv --all", "ingest --langs tr --all", "publish"]


def test_nothing_new_and_nothing_asked_and_the_pass_does_nothing(host, monkeypatch):
    import time

    host.STATE.write_text(json.dumps({"head": "b", "whole": time.strftime("%Y-%m-%d"), "code": "rules-1"}))
    one = Pass(host, monkeypatch)
    assert host.main() == 0 and one.calls == []
