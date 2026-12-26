"""What the data repository takes in: every folder of the dictionary's entries, and nothing else."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import lexicon_data_sync  # noqa: E402


def test_a_folder_written_for_the_dictionary_on_another_plan_is_shared(tmp_path, monkeypatch):
    monkeypatch.setattr(lexicon_data_sync, "OUT", tmp_path)
    for name in ("cc-claude-opus-5-5-v4", "review-writer-agy-neon-medium-healthy", "review-hard-agy-neon-medium", "logs"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "en").mkdir()
        (tmp_path / name / "en" / "word.json").write_text("{}")
    (tmp_path / "review-writer-agy-neon-medium-healthy" / lexicon_data_sync.SPOKEN_FOR).write_text("")

    assert lexicon_data_sync.entry_dirs() == ["cc-claude-opus-5-5-v4", "review-writer-agy-neon-medium-healthy"]


def test_what_a_machine_keeps_for_itself_is_not_shared(tmp_path, monkeypatch):
    monkeypatch.setattr(lexicon_data_sync, "OUT", tmp_path)
    for name in ("ingest-state", "repair-state", "repair", "cc-claude-opus-5-5-v4", "lexicon-s4"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "one.json").write_text("{}")

    assert lexicon_data_sync.entry_dirs() == ["cc-claude-opus-5-5-v4", "repair"]


def test_the_decisions_of_a_second_look_are_shared_so_that_the_machine_that_derives_has_them(tmp_path, monkeypatch):
    """The laptop asks (settle_v4.py) and the host's ingest writes the decided fact into the entry's file."""
    monkeypatch.setattr(lexicon_data_sync, "OUT", tmp_path)
    for name in ("review-settle/pl", "review-loop/pl", "cc-claude-opus-5-5-v4/pl"):
        (tmp_path / name).mkdir(parents=True)
        (tmp_path / name / "amunicja.json").write_text("{}")

    assert lexicon_data_sync.entry_dirs() == ["cc-claude-opus-5-5-v4", "review-settle"]


def test_a_folder_with_no_file_in_it_is_not_listed_since_git_carries_none_to_the_other_machine(tmp_path, monkeypatch):
    """The laptop's empty out/cc-opus-v4 had the two machines undo each other's .gitignore on every sync."""
    monkeypatch.setattr(lexicon_data_sync, "OUT", tmp_path)
    (tmp_path / "cc-opus-v4" / "en").mkdir(parents=True)
    (tmp_path / "cc-opus-v4" / "de").mkdir()
    (tmp_path / "cc-claude-opus-5-5-v4" / "en").mkdir(parents=True)
    (tmp_path / "cc-claude-opus-5-5-v4" / "en" / "word.json").write_text("{}")

    assert lexicon_data_sync.entry_dirs() == ["cc-claude-opus-5-5-v4"]


def test_a_new_record_without_a_machine_is_given_this_one(tmp_path, monkeypatch):
    import json
    import socket
    import subprocess

    monkeypatch.setattr(lexicon_data_sync, "OUT", tmp_path)
    monkeypatch.setattr(lexicon_data_sync, "DATA", tmp_path / ".git")
    monkeypatch.setattr(socket, "gethostname", lambda: "yoga")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    folder = tmp_path / "cc-claude-opus-5-5-v4" / "es"
    folder.mkdir(parents=True)
    (folder / "niñez.meta.json").write_text(json.dumps({"model": "claude-opus-5-5"}))
    (folder / "naval.meta.json").write_text(json.dumps({"model": "claude-opus-5-5", "written_on": "almonium"}))

    assert lexicon_data_sync.name_the_machine() == 1
    assert json.loads((folder / "niñez.meta.json").read_text())["written_on"] == "yoga"
    assert json.loads((folder / "naval.meta.json").read_text())["written_on"] == "almonium"


def test_a_broken_entry_written_here_is_kept_back_until_it_is_mended(tmp_path, monkeypatch):
    import json
    import socket
    import subprocess

    import repair_v4
    from test_repair_v4 import entry, silent

    monkeypatch.setattr(lexicon_data_sync, "OUT", tmp_path)
    monkeypatch.setattr(lexicon_data_sync, "DATA", tmp_path / ".git")
    monkeypatch.setattr(socket, "gethostname", lambda: "yoga")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    folder = tmp_path / "cc-claude-opus-5-5-v4" / "en"
    folder.mkdir(parents=True)

    def write(headword, doc, machine):
        (folder / f"{headword}.json").write_text(json.dumps(doc))
        (folder / f"{headword}.meta.json").write_text(json.dumps({"model": "claude-opus-5-5", "prompt_version": "v4", "written_on": machine}))

    write("lamp", entry("lamp"), "yoga")
    write("mute", silent("mute"), "yoga")  # broken, and this machine's
    write("hush", silent("hush"), "almonium")  # broken, another machine's: not this one's to judge or to hold

    def staged():
        lexicon_data_sync.git("add", "-A")
        held = lexicon_data_sync.hold_back()
        names = lexicon_data_sync.git("diff", "--cached", "--name-only").stdout.split()
        return held, sorted(name.split("/", 1)[1] for name in names)

    held, shared = staged()
    assert held == 1 and not any("mute" in name for name in shared)
    assert {"en/lamp.json", "en/lamp.meta.json", "en/hush.json", "en/hush.meta.json"} <= set(shared)
    assert not (tmp_path / "repair" / "cc-claude-opus-5-5-v4" / "en" / "hush.json").exists()

    # mended, the entry is in its own file and its record is gone: the file is shared
    record = repair_v4.record_path(tmp_path, "cc-claude-opus-5-5-v4", "en", "mute")
    repair_v4.into_file(tmp_path, json.loads(record.read_text()), entry("mute"), repair_v4.AMENDED)
    held, shared = staged()
    assert held == 0 and {"en/mute.json", "en/mute.meta.json"} <= set(shared) and not record.exists()


def test_a_merge_git_would_refuse_is_left_to_the_next_run(tmp_path, monkeypatch, capsys):
    """A failed merge makes git put every tracked file back as committed, which undoes what another job wrote
    meanwhile. So a file changed here since the commit and changed there too keeps the merge for the next run."""
    import subprocess

    there, here = tmp_path / "there.git", tmp_path / "here"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(there)], check=True)
    subprocess.run(["git", "clone", "-q", str(there), str(here)], check=True, capture_output=True)
    monkeypatch.setattr(lexicon_data_sync, "OUT", here)
    monkeypatch.setattr(lexicon_data_sync, "DATA", here / ".git")
    git = lexicon_data_sync.git
    for key, value in (("user.email", "t@t"), ("user.name", "t")):
        git("config", key, value)
    (here / "lexicon-s4").mkdir()
    (here / "lexicon-s4" / "_report.json").write_text("one\n")
    (here / "yézidi.json").write_text("old\n")
    git("add", "-A")
    git("commit", "-q", "-m", "base")
    git("push", "-q", "origin", "HEAD:main")
    other = tmp_path / "other"
    subprocess.run(["git", "clone", "-q", str(there), str(other)], check=True, capture_output=True)
    (other / "lexicon-s4" / "_report.json").write_text("theirs\n")
    subprocess.run(["git", "-C", str(other), "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-am", "theirs"], check=True)
    subprocess.run(["git", "-C", str(other), "push", "-q", "origin", "HEAD:main"], check=True, capture_output=True)
    (here / "new.json").write_text("ours\n")
    git("add", "-A")
    git("commit", "-q", "-m", "ours")
    (here / "lexicon-s4" / "_report.json").write_text("ours, after the commit\n")  # ingest, beside the sync
    (here / "yézidi.json").write_text("new\n")  # and an entry it derived
    before = (here / "yézidi.json").stat().st_mtime_ns

    assert lexicon_data_sync.take_in("main") is False
    assert "did not merge main: 1 file(s) changed here since the commit and there too (lexicon-s4/_report.json)" in capsys.readouterr().out
    assert (here / "yézidi.json").stat().st_mtime_ns == before and (here / "yézidi.json").read_text() == "new\n"

    git("add", "-A")
    git("commit", "-q", "-m", "ours again")
    assert lexicon_data_sync.take_in("main") is True
    assert (here / "lexicon-s4" / "_report.json").read_text() == "ours, after the commit\n"  # written on both sides: ours


def test_the_repair_steps_summary_is_each_machines_own_and_is_not_shared(tmp_path, monkeypatch):
    """Both machines write it every ten minutes, so shared it stopped every merge (24 December 2026)."""
    import subprocess

    here = tmp_path / "here"
    subprocess.run(["git", "init", "-q", "-b", "main", str(here)], check=True)
    monkeypatch.setattr(lexicon_data_sync, "OUT", here)
    monkeypatch.setattr(lexicon_data_sync, "DATA", here / ".git")
    git = lexicon_data_sync.git
    for key, value in (("user.email", "t@t"), ("user.name", "t")):
        git("config", key, value)
    (here / "repair").mkdir()
    (here / "repair" / "_summary.json").write_text("{}\n")
    (here / "repair" / "_mended.yoga.json").write_text("{}\n")
    git("add", "-A")
    git("commit", "-q", "-m", "as it was shared")
    monkeypatch.setattr(sys, "argv", ["lexicon_data_sync.py", "--no-push"])

    lexicon_data_sync.main()

    tracked = git("ls-files").stdout.split()
    assert "repair/_summary.json" not in tracked and "repair/_mended.yoga.json" in tracked
    assert (here / "repair" / "_summary.json").is_file()  # still on this disk, for this machine's status page
    (here / "repair" / "_summary.json").write_text('{"updated_at": "later"}\n')
    assert "repair/_summary.json" not in lexicon_data_sync.written_since_the_commit()


def test_git_has_packed_its_loose_files_when_the_command_returns(tmp_path, monkeypatch):
    """The sync is a short systemd job, and what it leaves running is ended with it."""
    import subprocess

    subprocess.run(["git", "init", "-q", "-b", "main", str(tmp_path)], check=True)
    monkeypatch.setattr(lexicon_data_sync, "OUT", tmp_path)
    monkeypatch.setattr(lexicon_data_sync, "DATA", tmp_path / ".git")
    git = lexicon_data_sync.git
    for key, value in (("user.email", "t@t"), ("user.name", "t"), ("gc.auto", "100")):
        git("config", key, value)
    for i in range(2000):
        (tmp_path / f"{i}.json").write_text(f"entry {i}\n")
    git("add", "-A")
    git("commit", "-q", "-m", "entries")
    assert git("count-objects").stdout.startswith("0 objects")


def test_commits_a_failed_push_left_here_are_owed_until_they_are_pushed(tmp_path, monkeypatch):
    """A push that failed is tried again by the next run even when that run has nothing new: on andromeda, 24
    December 2026, 25 commits stayed on the server because the run after a dropped connection said "nothing new"."""
    import subprocess

    there, here = tmp_path / "there.git", tmp_path / "here"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(there)], check=True)
    subprocess.run(["git", "clone", "-q", str(there), str(here)], check=True, capture_output=True)
    monkeypatch.setattr(lexicon_data_sync, "OUT", here)
    monkeypatch.setattr(lexicon_data_sync, "DATA", here / ".git")
    git = lexicon_data_sync.git
    for key, value in (("user.email", "t@t"), ("user.name", "t")):
        git("config", key, value)
    (here / "one.json").write_text("one\n")
    git("add", "-A")
    git("commit", "-q", "-m", "base")
    git("push", "-q", "origin", "HEAD:main")
    assert lexicon_data_sync.take_in("main") is False and lexicon_data_sync.ahead("main") is False
    (here / "two.json").write_text("two\n")
    git("add", "-A")
    git("commit", "-q", "-m", "written here, and the push failed")
    assert lexicon_data_sync.take_in("main") is False  # nothing came in
    assert lexicon_data_sync.ahead("main") is True  # and yet there is something to push
    git("push", "-q", "origin", "HEAD:main")
    assert lexicon_data_sync.ahead("main") is False


def test_the_clean_entries_leave_the_repository_and_stay_on_each_machines_disk(tmp_path, monkeypatch):
    """The ids are in the written files, so the clean entries are each machine's own. Both machines shared them
    until 25 December 2026: each takes them out of its index itself, and taking in the other's commit that did
    the same deletes nothing here, also where this machine's ingest had changed one since."""
    import subprocess

    there, here, other = tmp_path / "there.git", tmp_path / "here", tmp_path / "other"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(there)], check=True)
    subprocess.run(["git", "clone", "-q", str(there), str(here)], check=True, capture_output=True)
    monkeypatch.setattr(lexicon_data_sync, "hold_back", lambda: 0)
    monkeypatch.setattr(lexicon_data_sync, "name_the_machine", lambda: 0)
    monkeypatch.setattr(sys, "argv", ["lexicon_data_sync.py"])

    def at(machine):
        monkeypatch.setattr(lexicon_data_sync, "OUT", machine)
        monkeypatch.setattr(lexicon_data_sync, "DATA", machine / ".git")
        for key, value in (("user.email", "t@t"), ("user.name", "t")):
            lexicon_data_sync.git("config", key, value)

    at(here)
    for folder, name in (("lexicon-s4/en", "camp.json"), ("cc-claude-opus-5-5-v4/en", "camp.json")):
        (here / folder).mkdir(parents=True)
        (here / folder / name).write_text("as shared\n")
    lexicon_data_sync.git("add", "-A", "-f")
    lexicon_data_sync.git("commit", "-q", "-m", "as it was shared")
    lexicon_data_sync.git("push", "-q", "origin", "HEAD:main")
    subprocess.run(["git", "clone", "-q", str(there), str(other)], check=True, capture_output=True)
    (other / "lexicon-s4" / "en" / "camp.json").write_text("derived again on the other machine\n")
    (other / "cc-claude-opus-5-5-v4" / "en" / "tent.json").write_text("written there\n")
    # committed there while it still shared them, and pushed
    subprocess.run(["git", "-C", str(other), "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-am", "clean entries, as the old sync shared them"], check=True)
    subprocess.run(["git", "-C", str(other), "push", "-q", "origin", "HEAD:main"], check=True, capture_output=True)

    at(here)
    lexicon_data_sync.main()
    at(other)
    lexicon_data_sync.main()
    at(here)
    lexicon_data_sync.main()

    for machine in (here, other):
        at(machine)
        tracked = lexicon_data_sync.git("ls-files").stdout.split()
        assert not [name for name in tracked if name.startswith("lexicon-s4/")]
        # Still on the disk. The machine whose ingest derived it has its own untouched; the one that stopped
        # sharing first was handed the other's last shared version by git on the way, which its next ingest
        # derives again if it differs from what its files say.
        assert (machine / "lexicon-s4" / "en" / "camp.json").read_text() == "derived again on the other machine\n"
        assert (machine / "cc-claude-opus-5-5-v4" / "en" / "tent.json").read_text() == "written there\n"  # entries still travel

