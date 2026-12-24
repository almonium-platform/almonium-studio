"""A broken written entry is found, mended in its own file the cheapest way that works, and kept out of the dictionary until then."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ingest_v4  # noqa: E402
import repair_v4  # noqa: E402

WRITER = "cc-claude-opus-5-5-v4"


def sense(definition="a thing of some kind that people use", **more):
    return {"definition": definition, "example": "An example sentence of some words.", "cefr": "B1", **more}


def lexeme(lemma, pos="NOUN", **more):
    return {"lemma": lemma, "pos": pos, "kind": "word", "pronunciations": [{"variety": "en-US", "ipa": "/ˈx/"}], "senses": [sense()], **more}


def entry(headword, *lexemes):
    return {"language": "en", "headword": headword, "lexemes": list(lexemes) or [lexeme(headword)]}


def silent(headword):
    """An entry no rule can mend: its lexeme has no pronunciation."""
    broken = entry(headword)
    del broken["lexemes"][0]["pronunciations"]
    return broken


@pytest.fixture
def out(tmp_path, monkeypatch):
    monkeypatch.setattr(ingest_v4, "OUT", tmp_path)
    monkeypatch.setattr(ingest_v4, "CLEAN", tmp_path / "lexicon-s4")
    monkeypatch.setattr(ingest_v4, "HERE", tmp_path)
    monkeypatch.setattr(ingest_v4, "_settled", {})
    monkeypatch.setattr(ingest_v4, "_reviewed", {})
    (tmp_path / "headwords").mkdir()
    (tmp_path / WRITER / "en").mkdir(parents=True)
    return tmp_path


def write(out, headword, doc, writer=WRITER):
    folder = out / writer / "en"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{headword}.json").write_text(json.dumps(doc, ensure_ascii=False))
    (folder / f"{headword}.meta.json").write_text(json.dumps({"model": "claude-opus-5-5", "effort": "high", "prompt_version": "v4"}))


def record(out, headword, writer=WRITER):
    return json.loads((out / "repair" / writer / "en" / f"{headword}.json").read_text())


def written(out, headword, writer=WRITER):
    return json.loads((out / writer / "en" / f"{headword}.json").read_text())


def meta(out, headword, writer=WRITER):
    return json.loads((out / writer / "en" / f"{headword}.meta.json").read_text())


def recorded(out, headword, writer=WRITER):
    return (out / "repair" / writer / "en" / f"{headword}.json").exists()


def test_a_rule_renames_and_takes_out_and_never_writes_a_value():
    old = entry("lamp", lexeme("lamp", pos="INTERJ", spellings=[{"spelling": "lamp"}, {"spelling": "lampe"}]))
    old["lexemes"][0]["senses"][0]["mood"] = "cheerful"  # no such field
    mended, done = repair_v4.by_rule("en", old)

    assert mended["lexemes"][0]["pos"] == "INTJ" and mended["lexemes"][0]["spellings"][0] == {"text": "lamp"}
    assert "mood" not in mended["lexemes"][0]["senses"][0]
    assert repair_v4.faults("en", mended) == [] and len(done) == 4

    # a lexeme without a pronunciation is not a rule's to settle, and the lexeme is not taken out for it
    still, done = repair_v4.by_rule("en", silent("mute"))
    assert done == [] and len(still["lexemes"]) == 1 and repair_v4.faults("en", still)


def test_a_scan_mends_by_rule_in_the_file_records_what_still_waits_and_reads_a_file_once(out, monkeypatch):
    write(out, "lamp", entry("lamp"))  # healthy
    write(out, "nope", {"language": "en", "headword": "nope", "lexemes": [], "reject": "not a word"})  # a refusal stands
    kept = entry("colour", lexeme("colour", spellings=[{"spelling": "colour"}, {"spelling": "color"}]))
    write(out, "colour", {"error": "not valid: 'text' is a required property", "raw": json.dumps(kept)})
    write(out, "mute", silent("mute"))
    write(out, "lost", {"error": "no agent message", "raw": "{"})

    assert dict(repair_v4.scan("en", out)) == {repair_v4.MENDED: 1, repair_v4.WAITING: 2}
    assert not (out / "repair" / WRITER / "en" / "lamp.json").exists() and not (out / "repair" / WRITER / "en" / "nope.json").exists()
    # what a rule mends is mended in the written file, which is the entry from now on: no record stands beside it
    assert written(out, "colour")["lexemes"][0]["spellings"][0] == {"text": "colour"} and "error" not in written(out, "colour")
    assert not recorded(out, "colour")
    assert meta(out, "colour")["repair"] == repair_v4.MENDED and meta(out, "colour")["model"] == "claude-opus-5-5"
    assert record(out, "mute")["state"] == repair_v4.WAITING and "pronunciations" in record(out, "mute")["left"][0]
    assert record(out, "lost")["state"] == repair_v4.WAITING and "entry" not in record(out, "lost")

    monkeypatch.setattr(repair_v4, "faults", lambda *a, **k: pytest.fail("a file not written since was read again"))
    assert dict(repair_v4.scan("en", out)) == {}


def said_by(*answers):
    """A gateway that gives these answers in turn and remembers what it was asked for."""
    asked, left = [], list(answers)

    def asking(seat, user, system, schema, purpose):
        asked.append(purpose)
        answer = left.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer, {"cost_usd": 0.004, "account": "claude-home", "output": 90}

    asking.asked = asked
    return asking


SPOKEN = {"ops": [{"op": "add", "path": "/lexemes/0/pronunciations", "value_json": json.dumps([{"variety": "en-US", "ipa": "/mjuːt/"}])}]}


def mend(out, asking, limit=9, monkeypatch=None):
    import prompting

    return repair_v4.mend("en", limit, out=out, asking=asking)


@pytest.fixture(autouse=True)
def no_prompt_files(monkeypatch):
    import prompting

    monkeypatch.setattr(prompting, "system_prompt", lambda lang, version=None: "the writer's rules")
    monkeypatch.setattr(prompting, "user_prompt", lambda lang, row, **more: f"Headword: {row['headword']}")


def test_an_amend_mends_only_what_is_named_and_is_one_call(out):
    write(out, "mute", silent("mute"))
    repair_v4.scan("en", out)
    asking = said_by(SPOKEN)

    calls, counts = mend(out, asking)

    assert calls == 1 and asking.asked == ["lexicon_repair"] and dict(counts) == {repair_v4.AMENDED: 1}
    # the amended entry is in the written file, its meta says how it came there and what that cost, and no record is left
    assert written(out, "mute")["lexemes"][0]["pronunciations"][0]["ipa"] == "/mjuːt/" and not recorded(out, "mute")
    told = meta(out, "mute")
    assert told["repair"] == repair_v4.AMENDED and told["repair_cost_usd"] == 0.004 and told["repaired_by"] == repair_v4.SEAT
    assert told["faults"] == [] and told["prompt_version"] == "v4"
    assert repair_v4.calls_today(("en",), out) == 1  # the day's allowance still counts the call

    # nothing is waiting any more, and nothing more is asked
    assert mend(out, said_by())[0] == 0


def test_a_failed_amend_is_followed_by_one_rewrite_and_then_the_word_is_given_up(out):
    write(out, "mute", silent("mute"))
    write(out, "hush", silent("hush"))
    write(out, "lost", {"error": "no agent message", "raw": "{"})  # nothing to amend: a rewrite at once
    repair_v4.scan("en", out)
    nothing = {"ops": []}
    asking = said_by(nothing, entry("hush"), entry("lost"), nothing, silent("mute"))

    calls, counts = mend(out, asking)

    assert calls == 5 and asking.asked == ["lexicon_repair", "lexicon_entry", "lexicon_entry", "lexicon_repair", "lexicon_entry"]
    assert meta(out, "hush")["repair"] == repair_v4.REWRITTEN and meta(out, "hush")["repair_cost_usd"] == 0.008  # an amend and a rewrite
    assert meta(out, "lost")["repair"] == repair_v4.REWRITTEN and meta(out, "lost")["repair_cost_usd"] == 0.004
    assert written(out, "hush") == entry("hush") and written(out, "lost") == entry("lost")
    assert not recorded(out, "hush") and not recorded(out, "lost")
    given_up = record(out, "mute")
    assert given_up["state"] == repair_v4.GIVEN_UP and "entry" not in given_up and "pronunciations" in given_up["left"][0]
    assert mend(out, said_by())[0] == 0  # a word given up is not asked for again

    told = repair_v4.summary(out, langs=("en",))
    assert told["total"] == {repair_v4.REWRITTEN: 2, repair_v4.GIVEN_UP: 1} and told["cost_usd"] == 0.02
    assert [w["headword"] for w in told["not in the dictionary"]] == ["mute"]


def test_a_run_stops_at_its_number_of_calls_and_a_held_gateway_counts_nothing(out):
    for word in ("hush", "mute"):
        write(out, word, silent(word))
    repair_v4.scan("en", out)

    class Wall(Exception):
        pass

    assert mend(out, said_by(Wall("the plan is used up")))[0] == 0
    assert record(out, "hush")["steps"] == [] and record(out, "hush")["state"] == repair_v4.WAITING

    assert mend(out, said_by(SPOKEN), limit=1)[0] == 1
    assert meta(out, "hush")["repair"] == repair_v4.AMENDED and not recorded(out, "hush")
    assert record(out, "mute")["state"] == repair_v4.WAITING


def test_ingest_reads_a_mended_entry_from_its_own_file_and_keeps_a_broken_word_out(out):
    write(out, "lamp", entry("lamp"))
    kept = entry("colour", lexeme("colour", spellings=[{"spelling": "colour"}, {"spelling": "color"}]))
    write(out, "colour", {"error": "not valid", "raw": json.dumps(kept)})
    write(out, "mute", silent("mute"))
    write(out, "hush", silent("hush"))
    write(out, "hush", entry("hush"), writer="codex-gpt-6.1-sol-high-v4")  # another writer has the word, well
    repair_v4.scan("en", out)
    clean = out / "lexicon-s4" / "en"

    counts, _, _ = ingest_v4.ingest("en")

    assert sorted(p.stem for p in clean.glob("*.json") if not p.name.startswith("_")) == ["colour", "hush", "lamp"]
    assert json.loads((clean / "colour.json").read_text())["lexemes"][0]["spellings"][0]["text"] == "colour"
    assert json.loads((clean / "hush.json").read_text())["source"]["writer"] == "codex-gpt-6.1-sol-high-v4"
    assert counts["kept out until mended"] == 1
    assert list(json.loads((out / "ingest-state" / "en.withheld.json").read_text())) == ["mute"]

    # mended, the word comes in, from its own file: no record stands between the file and the dictionary
    mend(out, said_by(SPOKEN))
    assert not recorded(out, "mute") and not recorded(out, "colour")
    ingest_v4.ingest("en")
    assert json.loads((clean / "mute.json").read_text())["lexemes"][0]["pronunciations"][0]["ipa"] == "/mjuːt/"
    # the repair step finds nothing broken in them; the one record left is the broken hush another writer covers
    assert repair_v4.scan("en", out, everything=True) == {repair_v4.WAITING: 1} and recorded(out, "hush")


def test_ingest_keeps_out_an_entry_that_would_be_refused_even_before_the_repair_step_has_seen_it(out):
    write(out, "lamp", entry("lamp"))
    write(out, "mute", silent("mute"))

    ingest_v4.ingest("en")

    assert not (out / "lexicon-s4" / "en" / "mute.json").exists() and (out / "lexicon-s4" / "en" / "lamp.json").is_file()


def test_a_program_that_does_not_load_is_not_a_fault_of_the_entry(monkeypatch):
    """What ingest cannot read is the entry's fault, and the word is kept out and mended. A missing file of the
    program is not: the scan stops, or every sound entry would be recorded as broken and paid for again."""
    def missing(lang, entry, meta=None):
        raise FileNotFoundError(2, "No such file or directory", "lexicon/wiktionary/it.tsv")

    def unreadable(lang, entry, meta=None):
        raise KeyError("lemma")

    monkeypatch.setattr(repair_v4, "cleaned", missing)
    with pytest.raises(FileNotFoundError):
        repair_v4.faults("en", entry("table", {"lemma": "table", "pos": "NOUN"}))
    monkeypatch.setattr(repair_v4, "cleaned", unreadable)
    assert repair_v4.faults("en", entry("table", {"lemma": "table", "pos": "NOUN"})) == [([], "ingest cannot read it (KeyError: 'lemma')")]


def test_the_varieties_and_areas_are_the_dictionary_services_own():
    """The checker stands in for the publication check, so its two lists are read against the code that makes it.

    That code is the dictionary service's (the almonium-lexicon repository, checked out beside this one); the test
    is skipped where it is not there.
    """
    import re

    import pytest

    java = Path(__file__).resolve().parents[3] / "almonium-lexicon" / "src" / "main" / "java" / "com" / "almonium" / "lexicon"
    if not java.is_dir():
        pytest.skip("almonium-lexicon is not checked out beside this repository")
    catalogue = (java / "model" / "enums" / "LanguageVariety.java").read_text()
    assert set(re.findall(r'"([a-z]{2}-[A-Z]{2})"', catalogue)) == repair_v4.BACKEND_VARIETIES
    schema = (java / "service" / "EntrySchema.java").read_text()
    areas = re.search(r"UN_REGIONS = Set\.of\(([^)]*)\)", schema).group(1)
    assert set(re.findall(r'"(\d{3})"', areas)) == repair_v4.BACKEND_UN_REGIONS


def test_a_variety_the_catalogue_lacks_is_a_fault_and_a_rule_takes_it_out():
    odd = entry("lamp", lexeme("lamp", grammar={"by_variety": {"en-US": {"note": "said so"}, "en-ZZ": {"note": "said so"}}}))
    assert any("en-ZZ is not a variety of en" in fault for fault in repair_v4.said(repair_v4.faults("en", odd)))

    mended, done = repair_v4.by_rule("en", odd)
    assert "en-ZZ" not in mended["lexemes"][0]["grammar"]["by_variety"] and "en-US" in mended["lexemes"][0]["grammar"]["by_variety"]
    assert not any("variety" in fault for fault in repair_v4.said(repair_v4.faults("en", mended)))


def test_every_writer_records_the_machine_and_the_same_check(monkeypatch):
    import socket

    monkeypatch.setattr(socket, "gethostname", lambda: "yoga")
    assert repair_v4.stamp("en", entry("lamp")) == {"written_on": "yoga", "faults": []}
    assert "pronunciations" in repair_v4.stamp("en", silent("mute"))["faults"][0]

    here = Path(repair_v4.__file__).parent
    for writer in ("claude_code_writer.py", "codex_writer.py", "seat_writer.py"):
        assert "meta.update(repair_v4.stamp(lang, entry))" in (here / writer).read_text(), writer


def test_a_machine_mends_only_what_it_wrote(out, monkeypatch):
    import socket

    def named(headword, machine):
        path = out / WRITER / "en" / f"{headword}.meta.json"
        path.write_text(json.dumps({**json.loads(path.read_text()), "written_on": machine}))

    for word, machine in (("mute", "yoga"), ("hush", "almonium"), ("lost", "cloud")):
        write(out, word, silent(word))
        named(word, machine)

    monkeypatch.setattr(socket, "gethostname", lambda: "almonium")
    assert dict(repair_v4.scan("en", out)) == {repair_v4.WAITING: 1}
    assert mend(out, said_by(SPOKEN))[0] == 1 and meta(out, "hush")["repair"] == repair_v4.AMENDED
    assert json.loads((out / "repair" / "_mended.almonium.json").read_text())["mended"] == {"en": {repair_v4.AMENDED: 1}}

    # the laptop has its own and what cloud sessions wrote
    monkeypatch.setattr(socket, "gethostname", lambda: "yoga")
    assert dict(repair_v4.scan("en", out, everything=True)) == {repair_v4.WAITING: 2}
    assert mend(out, said_by(SPOKEN, SPOKEN))[0] == 2
    assert json.loads((out / "repair" / "_mended.yoga.json").read_text())["mended"] == {"en": {repair_v4.AMENDED: 2}}
    assert repair_v4.summary(out, langs=("en",))["total"] == {repair_v4.AMENDED: 3}  # both machines' mends are counted
