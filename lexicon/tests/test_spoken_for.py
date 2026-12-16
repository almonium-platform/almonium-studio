"""A word a writer on another plan has written for the dictionary is left alone by the others."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import prompting  # noqa: E402


def test_a_word_in_a_marked_review_folder_is_spoken_for(tmp_path, monkeypatch):
    monkeypatch.setattr(prompting, "OUT", tmp_path / "out")
    monkeypatch.setattr(prompting, "_spoken_for", {})
    marked = tmp_path / "out" / "review-writer-agy-carbon-medium-healthy"
    trial = tmp_path / "out" / "review-hard-fable"
    for folder, word in ((marked, "casa"), (trial, "cane")):
        (folder / "it").mkdir(parents=True)
        (folder / "it" / f"{word}.json").write_text("{}")
    (marked / prompting.SPOKEN_FOR).write_text("")

    assert prompting.spoken_for("it", "casa")
    assert not prompting.spoken_for("it", "cane")  # a trial's words are anyone's
    assert not prompting.spoken_for("es", "casa")
    # the folder's own writer is not stopped by itself
    assert not prompting.spoken_for("it", "casa", but=marked.name)


def test_a_word_any_writer_has_finished_is_already_written(tmp_path, monkeypatch):
    monkeypatch.setattr(prompting, "OUT", tmp_path / "out")
    monkeypatch.setattr(prompting, "_spoken_for", {})
    monkeypatch.setattr(prompting, "WRITER_SUFFIX", "-v4")
    current = tmp_path / "out" / "codex-gpt-6.1-sol-high-v4" / "it"
    older = tmp_path / "out" / "codex-gpt-6.1-sol-high" / "it"
    marked = tmp_path / "out" / "review-writer-agy-carbon-medium-healthy"
    for folder, word in ((current, "casa"), (older, "cane"), (marked / "it", "gatto")):
        folder.mkdir(parents=True)
        (folder / f"{word}.json").write_text("{}")
    (marked / prompting.SPOKEN_FOR).write_text("")

    assert prompting.already_written("it", "casa")
    assert prompting.already_written("it", "gatto")
    assert not prompting.already_written("it", "cane")  # an older shape is mended, not a reason to skip here
    assert not prompting.already_written("de", "casa")



def test_the_dictionary_reads_a_marked_folder_after_its_own(tmp_path):
    out = tmp_path / "out"
    own = out / "cc-claude-opus-5-5-v4" / "it"
    marked = out / "review-writer-agy-neon-medium-healthy"
    trial = out / "review-hard-agy-neon-medium" / "it"
    for folder in (own, marked / "it", trial):
        folder.mkdir(parents=True)
    (marked / prompting.SPOKEN_FOR).write_text("")

    # the preferred writer first (Opus, then Codex, then Neon); a trial is never read
    assert prompting.dictionary_folders("it", out) == [own, marked / "it"]
    for name in ("codex-gpt-6.1-sol-high-v4", "cc-claude-fable-5-2-v4", "mend-claude-opus-5-5-v4", "aaa-new-v4"):
        (out / name / "it").mkdir(parents=True)
    assert [d.parent.name for d in prompting.dictionary_folders("it", out)] == [
        "cc-claude-opus-5-5-v4", "codex-gpt-6.1-sol-high-v4", "review-writer-agy-neon-medium-healthy",
        "cc-claude-fable-5-2-v4", "mend-claude-opus-5-5-v4", "aaa-new-v4"]
    assert prompting.dictionary_folders("de", out) == []
