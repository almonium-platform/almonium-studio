"""What the data repository takes in: every folder of the dictionary's entries, and nothing else."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import lexicon_data_sync  # noqa: E402


def test_a_folder_written_for_the_dictionary_on_another_plan_is_shared(tmp_path, monkeypatch):
    monkeypatch.setattr(lexicon_data_sync, "OUT", tmp_path)
    for name in ("cc-claude-opus-5-5-v4", "review-writer-agy-neon-medium-healthy", "review-hard-agy-neon-medium", "logs"):
        (tmp_path / name).mkdir()
    (tmp_path / "review-writer-agy-neon-medium-healthy" / lexicon_data_sync.SPOKEN_FOR).write_text("")

    assert lexicon_data_sync.entry_dirs() == ["cc-claude-opus-5-5-v4", "review-writer-agy-neon-medium-healthy"]


def test_what_a_machine_keeps_for_itself_is_not_shared(tmp_path, monkeypatch):
    monkeypatch.setattr(lexicon_data_sync, "OUT", tmp_path)
    for name in ("ingest-state", "repair-state", "repair", "cc-claude-opus-5-5-v4"):
        (tmp_path / name).mkdir()

    assert lexicon_data_sync.entry_dirs() == ["cc-claude-opus-5-5-v4", "repair"]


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

    record = repair_v4.record_path(tmp_path, "cc-claude-opus-5-5-v4", "en", "mute")
    mended = json.loads(record.read_text())
    record.write_text(json.dumps({**mended, "state": repair_v4.AMENDED, "entry": entry("mute")}))
    held, shared = staged()
    assert held == 0 and {"en/mute.json", "en/mute.meta.json", "cc-claude-opus-5-5-v4/en/mute.json"} <= set(shared)
