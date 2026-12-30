"""Exercise Astra's name writer through the real schema and ingest checks, without a plan."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import current_models
import name_batches
import prompting
import review_v4
import seat_writer


def entry(word):
    return {"language": "en", "headword": word, "lexemes": [
        {"lemma": word, "pos": "PROPN", "kind": "word",
         "pronunciations": [{"variety": v, "ipa": "/kæn/"} for v in ("en-US", "en-GB")],
         "senses": [{"definition": "a family name of English origin", "example": f"I spoke with {word} at the meeting yesterday.", "cefr": "A2"}]}]}


@pytest.fixture
def writer(tmp_path, monkeypatch):
    monkeypatch.setattr(seat_writer, "OUT", tmp_path)
    monkeypatch.setattr(prompting, "OUT", tmp_path)
    monkeypatch.setattr(prompting, "_spoken_for", {})
    monkeypatch.setattr(seat_writer, "_spent", [0.0])
    monkeypatch.setattr(seat_writer, "_stop", [])
    calls, replies = [], []

    def ask(seat, user, system, **options):
        assert seat == current_models.seat("codex:astra:high")
        assert options == {"purpose": "lexicon_entry", "prompt_cache": True}
        assert "Include PROPN" in system
        calls.append(user)
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return json.dumps(reply), dict(input=35, output=21, reasoning=7, cost_usd=0.1, account="test")

    monkeypatch.setattr(review_v4, "ask_gateway", ask)

    def run(*args):
        monkeypatch.setattr(sys, "argv", ["seat_writer.py", "--headwords", "names", "--langs", "en",
                            "--seat", "codex:astra:high", "--workers", "1", "--out", "review-test",
                            "--batch-size", "8", "--limit", "2", "--for-dictionary", *args])
        seat_writer.main()

    return run, calls, replies, tmp_path / "review-test" / "en"


def test_exact_identity_reordered_results_and_one_charge(writer):
    run, calls, replies, path = writer
    maria = entry("Maria")
    maria["lexemes"][0]["spellings"] = [{"spelling": "Maria"}, {"spelling": "María"}]
    replies.append([maria, entry("Thames"), entry("Other")])
    run()
    run()
    assert len(calls) == 1 and seat_writer._spent == [0.1]
    assert not (path / "Other.json").exists()
    assert json.loads((path / "Maria.json").read_text())["lexemes"][0]["spellings"][1] == {"text": "María"}
    metas = [json.loads(f.read_text()) for f in path.glob("*.meta.json")]
    assert len(metas) == 2 and sum(m["input_tokens"] for m in metas) == 35
    assert sum(m["cost_usd"] for m in metas) == pytest.approx(0.1)
    assert all(m["batch_size"] == 2 and not m["faults"] for m in metas)


@pytest.mark.parametrize("bad", [[], [entry("Maria"), entry("Maria")], [entry("maria")],
                          [dict(entry("Maria"), language="de")], [dict(entry("Maria"), lexemes=[])],
                          [dict(entry("Maria"), lexemes=[{"pos": "NOUN"}])]])
def test_the_retry_buys_only_the_missing_or_broken_word(writer, bad):
    run, calls, replies, path = writer
    replies.extend([[entry("Thames"), *bad], [entry("Maria")]])
    run()
    assert len(calls) == 2 and "Headword: Thames" not in calls[1] and "Headword: Maria" in calls[1]
    assert (path / "Thames.json").exists() and (path / "Maria.json").exists()


def test_interrupted_write_recovers_the_other_answer_from_the_same_call(writer, monkeypatch):
    run, calls, replies, path = writer
    replies.append([entry("Thames"), entry("Maria")])
    save = name_batches.save
    def interrupted(target, data):
        if target.name == "Maria.json":
            raise OSError("disk full")
        save(target, data)
    monkeypatch.setattr(name_batches, "save", interrupted)
    with pytest.raises(OSError):
        run()
    monkeypatch.setattr(name_batches, "save", save)
    run()
    assert len(calls) == 1 and (path / "Maria.json").exists()


def test_missing_ipa_never_becomes_a_completed_entry(writer, capsys):
    run, calls, replies, path = writer
    bad = entry("Thames")
    bad["lexemes"][0]["pronunciations"].pop()
    replies.extend([[bad, entry("Maria")], [bad]])
    with pytest.raises(SystemExit) as stopped:
        run()
    assert stopped.value.code == 1 and len(calls) == 2
    assert not (path / "Thames.json").exists() and (path / "Maria.json").exists()
    assert "done" not in capsys.readouterr().out.splitlines()


def test_hold_stops_new_groups_and_other_writers_keep_their_words(writer, tmp_path):
    run, calls, replies, path = writer
    existing = tmp_path / "cc-other-v4/en"
    existing.mkdir(parents=True)
    (existing / "thames.json").write_text(json.dumps(entry("Thames")))
    replies.append(review_v4.Wall("paused"))
    with pytest.raises(SystemExit) as stopped:
        run("--limit", "10")
    assert stopped.value.code == 75 and len(calls) == 1 and "Headword: Thames" not in calls[0]


@pytest.mark.parametrize("extra", [["--seat", "codex:sol:high"], ["--headwords", "books"], ["--book-run", "4"],
                                   ["--batch-size", "9"], ["--strict"]])
def test_other_kinds_of_work_do_not_switch_to_batches(writer, extra):
    run, calls, _, _ = writer
    with pytest.raises(SystemExit, match="2"):
        run(*extra)
    assert not calls


def test_a_plural_is_not_the_requested_name_even_if_the_envelope_matches():
    inventories = {v: name_batches.check_v4.symbols(v) for v in prompting.VARIETIES["en"]}
    wrong = entry("Kansa")
    wrong["headword"] = "Kansas"
    assert name_batches.problem("en", [wrong], inventories)
    assert name_batches.problem("en", [entry("Kansas")], inventories) is None


def test_ingest_moves_the_article_of_a_river_without_rebuying_the_state(writer):
    run, calls, replies, path = writer
    word = entry("Thames")
    lx = word["lexemes"][0]
    lx["grammar"] = {"article": "No"}
    lx["senses"].append({"definition": "a river in the south of England",
                         "example": "Several bridges cross the Thames in central London.",
                         "cefr": "A2", "grammar": {"article": "Def"}})
    replies.append([word, entry("Maria")])
    run()
    saved = json.loads((path / "Thames.json").read_text())
    assert len(calls) == 1
    assert [s["grammar"]["article"] for s in saved["lexemes"][0]["senses"]] == ["No", "Def"]


def test_limit_stop_and_a_short_last_group(writer, tmp_path):
    run, calls, replies, path = writer
    replies.extend([[entry("Thames"), entry("Maria")], [entry("Leicester")]])
    with pytest.raises(SystemExit):
        run("--limit", "3", "--batch-size", "2", "--budget-usd", "0.10")
    assert len(calls) == 1 and not (path / "Leicester.json").exists()
    stop = tmp_path / "stop"
    stop.touch()
    with pytest.raises(SystemExit):
        run("--limit", "3", "--batch-size", "2", "--stop-file", str(stop))
    assert len(calls) == 1
    run("--limit", "3", "--batch-size", "2")
    assert len(calls) == 2 and "Headword: Leicester" in calls[1]
    assert json.loads((path / "Leicester.meta.json").read_text())["batch_size"] == 1


def test_a_sense_refers_to_declared_spellings_by_text_and_keeps_their_order():
    name = entry("Anne")
    lx = name["lexemes"][0]
    lx["spellings"] = [{"text": "Anne"}, {"text": "Ann"}]
    sense = lx["senses"][0]
    sense["spellings"] = [{"text": "Ann", "frequency": "mainly"}, {"text": "Anne"}]
    name_batches.sense_spellings(name)
    assert sense["spellings"] == ["Ann", "Anne"]
    assert lx["spellings"] == [{"text": "Anne"}, {"text": "Ann"}]
    unknown = [{"text": "Anna"}, {"text": "Ann", "varieties": ["en-US"]}]
    sense["spellings"] = list(unknown)
    name_batches.sense_spellings(name)
    assert sense["spellings"] == unknown


def test_concurrent_dictionary_batch_waits_for_another_writer_then_reuses_its_answer(writer, tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    import writer_claim

    run, calls, replies, _ = writer
    replies.append([entry("Maria")])
    other = tmp_path / "cc-other-v4/en"
    other.mkdir(parents=True)
    from threading import Event

    waiting = Event()
    original = writer_claim.fcntl.flock

    def lock(file, operation):
        if file.name == claimed:
            waiting.set()
        return original(file, operation)

    with ThreadPoolExecutor(1) as pool:
        with writer_claim.claim(tmp_path, "en", ["thames"]):
            claimed = next((tmp_path / ".writer-locks/en").iterdir()).as_posix()
            monkeypatch.setattr(writer_claim.fcntl, "flock", lock)
            task = pool.submit(run)
            assert waiting.wait(5) and not calls
            (other / "thames.json").write_text(json.dumps(entry("Thames")))
        task.result(timeout=10)
    assert len(calls) == 1 and "Headword: Thames" not in calls[0] and "Headword: Maria" in calls[0]


def test_a_case_variant_requires_evidence_of_the_same_word(tmp_path, monkeypatch):
    import writer_claim
    import lemma_gate

    folder = tmp_path / "cc-other-v4/en"
    folder.mkdir(parents=True)
    monkeypatch.setattr(lemma_gate, "index_path", lambda lang: Path(__file__))
    monkeypatch.setattr(lemma_gate, "load", lambda lang: {"Polish": (), "polish": (), "Andaman": ()})
    for word in ("Polish", "Andaman"):
        (folder / f"{word}.json").write_text(json.dumps(entry(word)))
    assert not writer_claim.existing(tmp_path, "en", "polish")
    assert writer_claim.existing(tmp_path, "en", "andaman") == "Andaman"
