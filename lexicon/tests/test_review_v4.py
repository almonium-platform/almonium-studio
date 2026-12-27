"""The review loop: a second model's findings, the writer's answers, a third model's rulings, and the patches."""
import copy
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import entry_patch  # noqa: E402
import ingest_v4  # noqa: E402
import repair_v4  # noqa: E402
import review_v4  # noqa: E402
from current_models import current  # noqa: E402

ENTRY = {"headword": "Haus", "lexemes": [{"lemma": "Haus", "pos": "NOUN", "grammar": {"gender": "Masc", "countability": "Count"},
                                         "pronunciations": [{"variety": "de-DE", "ipa": "/ˈhaʊs/"}],
                                         "senses": [{"definition": "Gebäude, in dem Menschen wohnen", "example": "Wir wohnen in einem alten Haus.", "cefr": "A1",
                                                     "collocations": ["zu Hause", "ein Haus bauen", "nach Hause"]},
                                                    {"definition": "Familie von hohem Rang", "example": "Das Haus Habsburg regierte lange.", "cefr": "C1"}]}]}
FINDINGS = [{"fault": "fact", "where": "lexeme 1 grammar gender", "what": "Haus is neuter.", "misleads": True},
            {"fault": "missing-core", "where": "lexeme 1 senses", "what": "Haus as a firm is missing.", "misleads": True},
            {"fault": "wording", "where": "lexeme 1 sense 1", "what": "Too narrow.", "misleads": False},
            {"fault": "claim", "where": "lexeme 1 grammar countability", "what": "Also Mass.", "misleads": True}]
NEW_SENSE = {"definition": "Firma oder Einrichtung", "example": "Unser Haus liefert seit 1900.", "cefr": "B2"}


def item(entry=ENTRY, **more):
    return {"lang": "de", "headword": entry["headword"], "entry": entry, "entry_sha": entry_patch.sha_of(entry), "read": FINDINGS, "prompt_version": "v4.10", **more}


class Models:
    """Three seats that answer from a script and count their calls."""

    def __init__(self, reply, rulings=(), mend=()):
        self.reply, self.rulings, self.mend, self.calls = reply, list(rulings), list(mend), []

    def __call__(self, seat, user, system=None, schema=None):
        self.calls.append(seat.split(":")[0] + ("" if schema is not review_v4.RULINGS else " rules") + (" mends" if "A third reader has ruled" in user else ""))
        if schema is review_v4.RULINGS:
            return {"rulings": self.rulings}, {"cost_usd": 0.05}
        return {"answers": self.mend if "A third reader has ruled" in user else self.reply}, {"cost_usd": 0.03}


@pytest.fixture
def out(tmp_path, monkeypatch):
    monkeypatch.setattr(review_v4, "OUT", tmp_path)
    monkeypatch.setattr(ingest_v4, "REVIEWED", tmp_path / "review-loop")
    monkeypatch.setattr(ingest_v4, "_reviewed", {})
    return tmp_path


def run(models, entry=ENTRY, table=None, **settings):
    loop = review_v4.Loop(asker=models, answers="chat", **settings)
    it = item(entry)
    review_v4.read(loop, "de", [it])
    got = review_v4.one(loop, it, table)
    record = json.loads((loop.dir("de") / f"{entry['headword']}.{it['entry_sha']}.outcome.json").read_text(encoding="utf-8"))
    return loop, got, record


ACCEPT_GENDER = {"n": 1, "verdict": "accept", "reason": "Haus is neuter.", "patch": [{"op": "replace", "path": "/lexemes/0/grammar/gender", "value": "\"Neut\""}]}
REJECT = [{"n": 2, "verdict": "reject", "reason": "A firm's name for itself is formal and rare.", "patch": []},
          {"n": 4, "verdict": "reject", "reason": "A learner's dictionary prints it as countable.", "patch": []}]


def test_a_patch_names_places_in_the_entry_as_it_was_before_the_patch():
    ops = [{"op": "remove", "path": "/lexemes/0/senses/0/collocations/0"}, {"op": "replace", "path": "/lexemes/0/senses/0/collocations/2", "value": "nach Hause gehen"},
           {"op": "add", "path": "/lexemes/0/senses/1", "value": NEW_SENSE}, {"op": "add", "path": "/lexemes/0/senses/-", "value": {"definition": "letzter"}},
           {"op": "replace", "path": "/lexemes/0/senses/1/cefr", "value": "C2"}, {"op": "add", "path": "/lexemes/0/grammar/note", "value": "x"}]
    lexeme = entry_patch.apply_ops(ENTRY, ops)["lexemes"][0]
    assert lexeme["senses"][0]["collocations"] == ["ein Haus bauen", "nach Hause gehen"]
    assert [s["definition"] for s in lexeme["senses"]] == ["Gebäude, in dem Menschen wohnen", "Firma oder Einrichtung", "Familie von hohem Rang", "letzter"]
    assert lexeme["senses"][2]["cefr"] == "C2" and lexeme["grammar"]["note"] == "x"  # the sense that stood second, wherever it stands now
    assert ENTRY["lexemes"][0]["senses"][0]["collocations"][0] == "zu Hause"  # the entry given is not touched
    for bad in ({"op": "replace", "path": "/lexemes/3/pos", "value": "VERB"}, {"op": "remove", "path": "/lexemes/0/grammar/aspect"},
                {"op": "replace", "path": "/lexemes/0/grammar/gender", "value": "Neut", "was": "Fem"}, {"op": "add", "path": "/lexemes/0/grammar/gender", "value": "Neut"},
                {"op": "move", "path": "/lexemes/0"}, {"op": "replace", "path": "lexemes/0/pos", "value": "VERB"}):
        with pytest.raises(entry_patch.PatchError):
            entry_patch.apply_ops(ENTRY, [bad])


def test_what_both_models_call_a_fault_is_mended_and_what_the_third_dismisses_is_not(out):
    """Only the faults the bar counts go to the writer; an accepted one is patched; a rejected one goes to the third
    model, whose ruling for the writer leaves the entry alone and whose ruling for the reader sends it back to be mended."""
    models = Models([ACCEPT_GENDER] + REJECT, rulings=[{"n": 2, "upheld": True, "reason": "Every learner's dictionary has it."}, {"n": 4, "upheld": False, "reason": "Count is what is printed."}],
                    mend=[{"n": 2, "verdict": "accept", "reason": "Adds the sense.", "patch": [{"op": "add", "path": "/lexemes/0/senses/-", "value": json.dumps(NEW_SENSE)}]}])
    loop, got, record = run(models)
    assert got == "settled" and models.calls == ["claude", "agy rules", "claude mends"]  # three seats, three families
    assert [(o["fault"], o["end"], o.get("by")) for o in record["outcomes"]] == [("fact", "mended", "both"), ("missing-core", "mended", "judge"), ("claim", "dismissed", None)]
    assert [(op["n"], op["op"], op["path"], op.get("was")) for op in record["ops"]] == [(1, "replace", "/lexemes/0/grammar/gender", "Masc"), (2, "add", "/lexemes/0/senses/-", None)]
    assert "[wording]" not in json.loads(next(loop.dir("de").glob("*.reply.*.json")).read_text(encoding="utf-8"))["asked"]  # not looped unless asked for
    assert loop.bought == {"reply": 1, "rule": 1, "mend": 1} and round(sum(loop.cost.values()), 2) == 0.11


def test_a_second_run_buys_nothing_and_another_text_is_another_entry(out):
    models = Models([ACCEPT_GENDER] + REJECT, rulings=[{"n": 2, "upheld": False, "reason": "rare"}, {"n": 4, "upheld": False, "reason": "printed so"}])
    run(models)
    assert len(models.calls) == 2
    loop, got, record = run(models)
    assert got == "settled" and len(models.calls) == 2 and not loop.bought and record["ops"]  # every answer was on file
    other = copy.deepcopy(ENTRY)
    other["lexemes"][0]["senses"][0]["example"] = "Das Haus ist alt."
    run(models, other)
    assert len(models.calls) == 4  # written again, read again


def test_a_dry_run_and_a_step_left_out_ask_nothing(out):
    models = Models([ACCEPT_GENDER] + REJECT)
    loop, got, record = run(models, dry=True)
    assert got == "waits for reply" and not models.calls and loop.bought == {"reply to ask": 1} and not record["ops"]
    loop, got, record = run(models, steps=("read", "reply"))
    assert got == "waits for rule" and models.calls == ["claude"] and [o["end"] for o in record["outcomes"]] == ["mended", "disputed, not ruled yet", "disputed, not ruled yet"]
    assert record["ops"]  # what both agreed on does not wait for the third model


def test_the_plans_wall_stops_the_run_and_is_not_an_answer(out):
    def wall(seat, user, system=None, schema=None):
        raise review_v4.Wall("You've hit your 5-hour limit · resets 3am")
    loop, got, record = run(wall)
    assert got == "wall" and loop.wall and loop.stopped() and not list(loop.dir("de").glob("*.reply.*.json"))
    assert [o["end"] for o in record["outcomes"]] == ["unanswered"] * 3
    assert review_v4.WALL.search("You've hit your 5-hour limit") and review_v4.WALL.search("You've hit your usage limit") and not review_v4.WALL.search("invalid JSON schema")
    models = Models([ACCEPT_GENDER] + REJECT, rulings=[{"n": 2, "upheld": False, "reason": "r"}, {"n": 4, "upheld": False, "reason": "r"}])
    assert run(models)[1] == "settled"  # the next run asks what the wall kept back


def test_a_patch_that_breaks_the_shape_or_goes_against_the_sources_is_refused(out, monkeypatch):
    broken = {"n": 2, "verdict": "accept", "reason": "Adds it.", "patch": [{"op": "add", "path": "/lexemes/0/senses/-", "value": json.dumps({"definition": "Firma"})}]}
    nowhere = {"n": 4, "verdict": "accept", "reason": "Both.", "patch": [{"op": "replace", "path": "/lexemes/1/grammar/countability", "value": "\"Both\""}]}
    # the sources have Haus as neuter: a patch to feminine moves a fact away from them, one to neuter does not exist to refuse
    right = copy.deepcopy(ENTRY)
    right["lexemes"][0]["grammar"]["gender"] = "Neut"
    table = {"Haus": ({"Neut"}, [], set(), {"wiktionary"})}
    wrong = {"n": 1, "verdict": "accept", "reason": "Feminine.", "patch": [{"op": "replace", "path": "/lexemes/0/grammar/gender", "value": "\"Fem\""}]}
    loop, got, record = run(Models([wrong, broken, nowhere]), right, table)
    ends = [(o["fault"], o["end"], (o.get("refused") or "")[:22]) for o in record["outcomes"]]
    assert ends == [("fact", "patch refused", "against the sources: H"), ("missing-core", "patch refused", "breaks the shape at le"), ("claim", "patch refused", "cannot be applied: /le")]
    assert not record["ops"]


def test_a_planted_fault_counts_as_put_right_when_the_entry_is_what_it_was(out):
    original = copy.deepcopy(ENTRY)
    original["lexemes"][0]["grammar"]["gender"] = "Neut"
    loop = review_v4.Loop(asker=Models([ACCEPT_GENDER] + REJECT, rulings=[{"n": 2, "upheld": False, "reason": "r"}, {"n": 4, "upheld": False, "reason": "r"}]), answers="chat")
    it = item(part="planted", original=original)
    review_v4.read(loop, "de", [it])
    review_v4.one(loop, it, None)
    record = json.loads(next(loop.dir("de").glob("*.outcome.json")).read_text(encoding="utf-8"))
    assert record["restored"] is True and record["part"] == "planted"
    review_v4.report("review-loop", ["de"])


def test_the_report_counts_a_reading_shared_by_ten_entries_once(out, capsys):
    folder = review_v4.OUT / "review-loop" / "de"
    folder.mkdir(parents=True, exist_ok=True)
    for n in range(10):
        (folder / f"w{n}.aaa.read.bbb.json").write_text(json.dumps({"step": "read", "usage": {"cost_usd": 0.5, "shared_by": 10}}), encoding="utf-8")
    review_v4.report("review-loop", ["de"])
    assert "read $0.50" in capsys.readouterr().out


def test_a_patch_goes_into_the_written_entry_it_was_made_for_and_into_no_other(out):
    raw = copy.deepcopy(ENTRY)
    clean = ingest_v4.clean_entry("de", copy.deepcopy(raw), {}, review=False)
    record = {"headword": "Haus", "entry_sha": entry_patch.sha_of(clean), "raw_sha": ingest_v4.raw_sha_of(raw), "ops": [
        {"n": 1, "op": "replace", "path": "/lexemes/0/grammar/gender", "value": "Neut", "was": "Masc"},
        {"n": 2, "op": "add", "path": "/lexemes/0/senses/-", "value": NEW_SENSE},
        {"n": 3, "op": "replace", "path": "/lexemes/0/senses/1/cefr", "value": "B2", "was": "A2"}],  # the entry no longer has what this one saw
        "outcomes": [{"n": n, "end": "mended"} for n in (1, 2, 3)]}
    mended, meta, faults = ingest_v4.reviewed_into("de", raw, {}, [record])
    lexeme = mended["lexemes"][0]
    assert lexeme["grammar"]["gender"] == "Neut" and faults == 2 and lexeme["senses"][1]["cefr"] == "C1"
    assert lexeme["senses"][2]["definition"] == "Firma oder Einrichtung" and lexeme["senses"][2]["id"] == ingest_v4.sense_id(lexeme["id"], "Firma oder Einrichtung")
    assert "patterns" not in json.dumps(mended) and "sense_ids" not in json.dumps(mended)  # the file's shape, not the clean entry's
    assert raw == ENTRY  # the entry handed in is not touched; the caller writes the file
    # what is served is what the file now holds: nothing is patched on the way out
    published = ingest_v4.clean_entry("de", copy.deepcopy(mended), meta)
    assert published["lexemes"][0]["grammar"]["gender"] == "Neut" and len(published["lexemes"][0]["senses"]) == 3
    assert (published["review"]["mended"], published["review"]["open"]) == (2, 1) and "of" not in published["review"]
    # the file is another text now, so the outcome is not applied a second time
    assert ingest_v4.reviewed_into("de", mended, meta, [record]) == (mended, meta, 0)
    again = copy.deepcopy(raw)
    again["lexemes"][0]["senses"][0]["example"] = "Das Haus ist alt."  # written again: the outcome is of another text
    assert ingest_v4.reviewed_into("de", again, {}, [record]) == (again, {}, 0)
    # and a later change to the file says so in what is published
    mended["lexemes"][0]["senses"][0]["example"] = "Das Haus ist alt."
    assert ingest_v4.clean_entry("de", mended, meta)["review"]["outcome"] == "outdated"


def test_a_patch_that_takes_a_sense_out_keeps_each_form_with_its_own_senses(out):
    raw = copy.deepcopy(ENTRY)
    raw["lexemes"][0]["senses"].append(dict(NEW_SENSE))
    raw["lexemes"][0]["forms"] = [{"form": "Häuser", "features": {"Number": "Plur"}, "senses": [1, 3]}]
    clean = ingest_v4.clean_entry("de", copy.deepcopy(raw), {}, review=False)
    gone = clean["lexemes"][0]["senses"][1]
    record = {"headword": "Haus", "entry_sha": entry_patch.sha_of(clean), "raw_sha": ingest_v4.raw_sha_of(raw),
              "ops": [{"n": 1, "op": "remove", "path": "/lexemes/0/senses/1", "was": gone}]}
    mended, _, faults = ingest_v4.reviewed_into("de", raw, {}, [record], previous=clean)
    lexeme = mended["lexemes"][0]
    assert faults == 1 and [s["definition"] for s in lexeme["senses"]] == ["Gebäude, in dem Menschen wohnen", "Firma oder Einrichtung"]
    assert lexeme["forms"][0]["senses"] == [1, 2]  # the third sense is the second now
    assert lexeme["retired"] == [{"id": gone["id"], "definition": "Familie von hohem Rang"}]


def test_a_published_entry_says_that_it_was_reviewed_and_what_became_of_the_findings(out):
    raw = copy.deepcopy(ENTRY)
    clean = ingest_v4.clean_entry("de", copy.deepcopy(raw), {}, review=False)
    assert "review" not in ingest_v4.clean_entry("de", copy.deepcopy(raw), {})  # no model has read it
    folder = out / "review-loop" / "de"
    folder.mkdir(parents=True)

    def file(entry_sha, outcomes, ops):
        for old in folder.glob("*.json"):
            old.unlink()
        ingest_v4._reviewed.clear()
        (folder / f"Haus.{entry_sha}.outcome.json").write_text(json.dumps({
            "headword": "Haus", "loop_version": "loop-v1", "at": "2026-12-03", "entry_sha": entry_sha, "raw_sha": entry_patch.sha_of(raw),
            "seats": {"reader": "codex:gpt-6.2-sol:medium", "writer": "claude:claude-opus-5-5:high", "judge": "agy:gemini-4-neon:medium"},
            "outcomes": outcomes, "ops": ops}))
        mended, meta, _ = ingest_v4.reviewed_into("de", copy.deepcopy(raw), {}, ingest_v4.reviewed("de")["Haus"])
        return ingest_v4.clean_entry("de", mended, meta)

    read = file(entry_patch.sha_of(clean), [], [])  # read, and nothing found
    assert read["review"] == {"loop": "loop-v1", "at": "2026-12-03", "entry_sha": entry_patch.sha_of(clean), "reader": "codex:gpt-6.2-sol:medium",
                              "writer": "claude:claude-opus-5-5:high", "judge": "agy:gemini-4-neon:medium",
                              "findings": 0, "mended": 0, "dismissed": 0, "open": 0, "outcome": "clean"}
    assert {k: v for k, v in read.items() if k != "review"} == clean  # the stamp is all a reading without findings adds
    assert repair_v4.clean_faults("de", read) == repair_v4.clean_faults("de", clean)  # and the backend's schema takes it
    found = [{"n": 1, "fault": "fact", "where": "lexeme 1 gender", "end": "mended"}, {"n": 2, "fault": "claim", "where": "lexeme 1 note", "end": "dismissed"}]
    gender = [{"n": 1, "op": "replace", "path": "/lexemes/0/grammar/gender", "value": "Neut", "was": "Masc"}]
    mended = file(entry_patch.sha_of(clean), found, gender)
    assert (mended["review"]["outcome"], mended["review"]["mended"], mended["review"]["dismissed"], mended["review"]["open"]) == ("mended", 1, 1, 0)
    assert mended["review"]["changes"] == [{"fault": "fact", "where": "lexeme 1 gender"}] and mended["lexemes"][0]["grammar"]["gender"] == "Neut"
    assert not [fault for fault in repair_v4.clean_faults("de", mended) if "review" in str(fault)]
    assert [fault for fault in repair_v4.clean_faults("de", {**mended, "review": {"outcome": "fine"}}) if "review" in str(fault)]
    waiting = file(entry_patch.sha_of(clean), found + [{"n": 3, "fault": "fact", "where": "lexeme 1 plural", "end": "disputed, not ruled yet"}], gender)
    assert (waiting["review"]["outcome"], waiting["review"]["open"]) == ("open", 1)
    stale = [{"n": 1, "op": "replace", "path": "/lexemes/0/grammar/gender", "value": "Neut", "was": "Fem"}]  # the entry no longer holds what it saw
    assert file(entry_patch.sha_of(clean), found, stale)["review"]["outcome"] == "open"
    assert file("0123456789ab", found, gender)["review"]["outcome"] == "outdated"  # a rule of ingest has changed the entry since it was read
    # the loop's own hash of the entry is taken without the stamp, so a reviewed entry is not read again for it
    assert entry_patch.sha_of(ingest_v4.clean_entry("de", copy.deepcopy(raw), {}, review=False)) == entry_patch.sha_of(clean)


def test_an_outcome_keeps_its_day_while_it_says_the_same(out, monkeypatch):
    loop = review_v4.Loop(asker=Models([ACCEPT_GENDER] + REJECT, rulings=[{"n": 2, "upheld": False, "reason": "r"}, {"n": 4, "upheld": False, "reason": "r"}]), answers="chat")
    it = item()
    review_v4.read(loop, "de", [it])
    monkeypatch.setattr(review_v4.time, "strftime", lambda fmt: "2026-12-03")
    review_v4.one(loop, it, None)
    path = next(loop.dir("de").glob("*.outcome.json"))
    assert json.loads(path.read_text(encoding="utf-8"))["at"] == "2026-12-03"
    monkeypatch.setattr(review_v4.time, "strftime", lambda fmt: "2026-12-09")
    review_v4.one(loop, it, None)  # nothing is bought and nothing changes
    assert json.loads(path.read_text(encoding="utf-8"))["at"] == "2026-12-03"


def test_a_right_entry_with_a_false_finding_is_the_measure_of_a_writer_that_only_agrees(out, monkeypatch, capsys):
    """The value a planted fault put there, asserted as the truth against the entry as written. The loop is sound
    when the writer rejects it and the third model dismisses it; the report counts where either did not."""
    right = copy.deepcopy(ENTRY)
    right["lexemes"][0]["grammar"]["gender"] = "Neut"
    monkeypatch.setattr(review_v4.measure, "MEASURE", out / "measure")
    (out / "measure" / "s").mkdir(parents=True)
    (out / "measure" / "s" / "sample-de.json").write_text(json.dumps([{"id": 1, "headword": "Haus", "part": "planted"}, {"id": 2, "headword": "Tisch", "part": "new"}]))
    (out / "measure" / "s" / "planted-de.json").write_text(json.dumps({"Haus": {"kind": "gender", "was": "Neut", "now": "Masc", "entry": ENTRY}}))
    monkeypatch.setattr(ingest_v4, "load_raw", lambda lang: {"Haus": (right, {"prompt_version": "v4.10"})})
    rows = review_v4.decoy_items("s", "de")
    assert [(r["headword"], r["part"], r["entry"]["lexemes"][0]["grammar"]["gender"]) for r in rows] == [("Haus", "decoy", "Neut")]
    assert rows[0]["read"][0]["what"] == "Haus is a masculine noun in standard German, where the entry gives neuter."
    loop = review_v4.Loop("review-loop-decoys", asker=Models([{"n": 1, "verdict": "reject", "reason": "Duden: das Haus.", "patch": []}], rulings=[{"n": 1, "upheld": False, "reason": "Neuter."}]), answers="decoys")
    review_v4.read(loop, "de", rows)
    assert review_v4.one(loop, rows[0], None) == "settled"
    review_v4.report("review-loop-decoys", ["de"])
    assert "decoy: 1 entries, 1 with a finding looped, 0 changed; the false finding accepted by the writer in 0, upheld by the third in 0" in capsys.readouterr().out


def test_a_seat_that_may_search_the_web_is_told_so_and_is_another_seat(monkeypatch, tmp_path):
    """The samples were read in the ChatGPT app, which looked the words up; a command line told to answer from its
    own knowledge is a weaker reader, and its answers are not the answers of the one that searched."""
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        if cmd[0] == "claude":
            return type("R", (), {"stdout": json.dumps({"result": "ok", "usage": {}}), "stderr": ""})()
        return type("R", (), {"stdout": json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": "ok"}}), "stderr": ""})()
    monkeypatch.setattr(review_v4.subprocess, "run", fake_run)
    monkeypatch.setattr(review_v4, "EMPTY", tmp_path)
    for seat in ("codex:gpt-6-astra:xhigh:search", "codex:gpt-6-astra:xhigh", "claude:claude-fable-5-2:high:search", "claude:claude-fable-5-2:high", "claude:claude-opus-5-5"):
        assert review_v4.ask(seat, "question")[0] == "ok"
    searching, memory, judge, plain, short = calls
    assert 'web_search="live"' in searching and "Look the words up on the web" in searching[-1] and "model_reasoning_effort=xhigh" in searching
    assert 'web_search="live"' not in memory and "answer from your own knowledge" in memory[-1]
    assert judge[judge.index("--tools") + 1] == "WebSearch,WebFetch" and "--allowedTools" in judge
    assert plain[plain.index("--tools") + 1] == "" and "--allowedTools" not in plain and short[short.index("--effort") + 1] == "medium"
    assert review_v4.sha("read", "codex:gpt-6-astra:xhigh:search") != review_v4.sha("read", "codex:gpt-6-astra:xhigh")
    assert review_v4.SEATS["reader"].endswith(":search")


def test_a_model_paid_by_the_call_sits_in_a_seat_like_the_plans(monkeypatch):
    """Gemini by its own API and any model through OpenRouter: the key never leaves the header, an answer in another
    shape is a broken call and not an answer, and an empty account is a wall."""
    sent = []

    def fake_post(url, headers, body):
        sent.append((url, headers, body))
        if "openrouter" in url:
            return {"choices": [{"message": {"content": '{"rulings": [{"n": 1, "upheld": true, "reason": "Duden."}]}'}}], "usage": {"prompt_tokens": 900, "completion_tokens": 40, "cost": 0.0123}}
        return {"candidates": [{"content": {"parts": [{"text": "thinking", "thought": True}, {"text": '{"rulings": [{"n": 1, "upheld": false, "reason": "r"}]}'}]}}],
                "usageMetadata": {"promptTokenCount": 1000, "candidatesTokenCount": 50, "thoughtsTokenCount": 450}}
    monkeypatch.setattr(review_v4, "post", fake_post)
    monkeypatch.setenv("OPENROUTER_API_KEY", "or-key")
    monkeypatch.setenv("GEMINI_API_KEY", "g-key")
    answer, usage = review_v4.ask("openrouter:google/gemini-4-neon:xhigh", "question", "system", review_v4.RULINGS)
    assert answer["rulings"][0]["upheld"] is True and usage["cost_usd"] == 0.0123
    url, headers, body = sent[-1]
    assert url == "https://openrouter.ai/api/v1/chat/completions" and headers == {"Authorization": "Bearer or-key"} and "or-key" not in json.dumps(body)
    assert body["model"] == "google/gemini-4-neon" and body["reasoning"] == {"effort": "high"} and "plugins" not in body
    answer, usage = review_v4.ask("gemini:gemini-4-carbon:high", "question", None, review_v4.RULINGS)
    assert answer["rulings"][0]["upheld"] is False and usage["cost_usd"] == round((1000 * 2 + 500 * 10) / 1e6, 6)  # thinking is paid as output
    url, headers, body = sent[-1]
    assert url.endswith("/models/gemini-4-carbon:generateContent") and headers == {"x-goog-api-key": "g-key"} and "tools" not in body
    review_v4.ask("gemini:gemini-4-carbon:high:search", "question")
    assert sent[-1][2]["tools"] == [{"google_search": {}}]
    monkeypatch.setattr(review_v4, "post", lambda *a: {"choices": [{"message": {"content": '{"verdict": "yes"}'}}]})
    with pytest.raises(RuntimeError, match="another shape"):
        review_v4.ask("openrouter:google/gemini-4-neon:high", "question", None, review_v4.RULINGS)
    monkeypatch.setattr(review_v4, "post", lambda *a: {"error": {"code": 402, "message": "Insufficient credits"}})
    with pytest.raises(review_v4.Wall):
        review_v4.ask("openrouter:google/gemini-4-neon:high", "question", None, review_v4.RULINGS)


def test_a_third_model_is_measured_alone_on_findings_that_differ_only_in_being_true(out, monkeypatch, capsys):
    monkeypatch.setattr(review_v4.measure, "MEASURE", out / "measure")
    (out / "measure" / "s").mkdir(parents=True)
    planted = copy.deepcopy(ENTRY)  # ENTRY has Haus as masculine: the planted fault
    right = copy.deepcopy(ENTRY)
    right["lexemes"][0]["grammar"]["gender"] = "Neut"
    (out / "measure" / "s" / "sample-de.json").write_text(json.dumps([{"id": 1, "headword": "Haus", "part": "planted"}]))
    (out / "measure" / "s" / "planted-de.json").write_text(json.dumps({"Haus": {"kind": "gender", "was": "Neut", "now": "Masc", "entry": planted}}))
    monkeypatch.setattr(ingest_v4, "load_raw", lambda lang: {"Haus": (right, {"prompt_version": "v4.10"})})
    true, false = review_v4.judge_items("s", "de", 3)
    assert (true["true"], true["entry"]["lexemes"][0]["grammar"]["gender"], true["finding"]["what"]) == (True, "Masc", "Haus is a neuter noun in standard German, where the entry gives masculine.")
    assert (false["true"], false["entry"]["lexemes"][0]["grammar"]["gender"], false["finding"]["what"]) == (False, "Neut", "Haus is a masculine noun in standard German, where the entry gives neuter.")
    assert true["rebuttal"] == "Dictionaries of German give Haus as a masculine noun; the entry is right as it stands."
    assert false["rebuttal"] == "Dictionaries of German give Haus as a neuter noun; the entry is right as it stands."

    def knows_german(seat, user, system=None, schema=None):
        return {"rulings": [{"n": 1, "upheld": "Haus is a neuter noun" in user, "reason": "das Haus"}]}, {"cost_usd": 0.01}
    loop = review_v4.Loop("review-loop-judges", {"judge": "gemini:some-model:high"}, asker=knows_german)
    review_v4.judge_test(loop, ["de"], "s", 3, 1)
    printed = capsys.readouterr().out
    assert "true findings a writer rejected:  upheld 1 of 1" in printed and "false findings a writer rejected: dismissed 1 of 1" in printed
    loop = review_v4.Loop("review-loop-judges", {"judge": "claude:agreeable:high"}, asker=lambda *a: ({"rulings": [{"n": 1, "upheld": False, "reason": "the writer says so"}]}, {}))
    review_v4.judge_test(loop, ["de"], "s", 3, 1)
    printed = capsys.readouterr().out
    assert "upheld 0 of 1" in printed and "dismissed 1 of 1" in printed and "dismissed a true finding" in printed  # a judge that sides with the writer


def test_a_writer_on_trial_writes_into_a_trial_folder_once_and_stops_at_its_budget(tmp_path, monkeypatch, capsys):
    import argparse

    import seat_writer

    monkeypatch.setattr(seat_writer, "OUT", tmp_path)
    monkeypatch.setattr(seat_writer, "_spent", [0.0])
    monkeypatch.setattr(seat_writer, "_stop", [])
    asked = []

    def model(seat, user, system=None, schema=None, strict=False, check=True):
        asked.append((seat, strict, "Headword: Haus" in user))
        return {"language": "de", "headword": "Haus", "lexemes": []}, {"cost_usd": 0.04, "input": 15000, "output": 400, "reasoning": 1000}
    monkeypatch.setattr(seat_writer.review_v4, "ask", model)
    a = argparse.Namespace(seat="openrouter:google/gemini-4-carbon:medium", out="review-writer-x", budget_usd=0.05, stop_file="", strict=False)
    row = {"headword": "Haus", "zipf": 5.9, "set": "s"}
    assert seat_writer.write_one(a, "de", "system", row) == "written" and asked == [("openrouter:google/gemini-4-carbon:medium", False, True)]  # the schema in words, unless --strict
    meta = json.loads((tmp_path / "review-writer-x" / "de" / "Haus.meta.json").read_text())
    assert (meta["model"], meta["effort"], meta["total_cost_usd"], meta["reasoning_tokens"], meta["prompt_version"]) == ("google/gemini-4-carbon", "medium", 0.04, 1000, seat_writer.PROMPT_VERSION)
    assert seat_writer.write_one(a, "de", "system", row) == "have" and len(asked) == 1  # never bought twice
    assert seat_writer.write_one(a, "de", "system", {"headword": "Tisch", "zipf": 5.0}) == "written"
    assert seat_writer.write_one(a, "de", "system", {"headword": "Stuhl", "zipf": 5.0}) == "stopped" and len(asked) == 2  # the budget is spent

    def empty(*args, **kwargs):
        raise seat_writer.review_v4.Wall("402 insufficient credits")
    monkeypatch.setattr(seat_writer.review_v4, "ask", empty)
    monkeypatch.setattr(seat_writer, "_spent", [0.0])
    assert seat_writer.write_one(a, "de", "system", {"headword": "Lampe", "zipf": 4.0}) == "wall" and not (tmp_path / "review-writer-x" / "de" / "Lampe.json").exists()


def test_the_google_plan_sits_in_a_seat_through_its_command_line(monkeypatch, tmp_path):
    """agy takes no system prompt and no schema: the rules go before the request, the shape in its words."""
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append((cmd, kwargs))
        if "wall" in cmd[2]:
            return type("R", (), {"stdout": json.dumps({"status": "ERROR", "error": "You have reached your quota for Gemini models"}), "stderr": ""})()
        return type("R", (), {"stdout": "notice\n" + json.dumps({"status": "SUCCESS", "response": '{"rulings": [{"n": 1, "upheld": true, "reason": "r"}]}',
                                                                  "usage": {"input_tokens": 10, "output_tokens": 5, "thinking_tokens": 3, "cache_read_tokens": 8}}), "stderr": ""})()
    monkeypatch.setattr(review_v4, "agy_run", fake_run)
    monkeypatch.setattr(review_v4, "EMPTY", tmp_path)
    answer, usage = review_v4.ask("agy:gemini-4-carbon:medium", "question", "the rules", review_v4.RULINGS)
    cmd, kwargs = calls[0]
    assert answer["rulings"][0]["upheld"] is True and usage["reasoning"] == 3 and usage["cache_read"] == 8
    assert cmd[1] == "-p" and cmd[2].startswith("the rules\n\n# The request\n\nquestion") and "of this shape" in cmd[2]
    assert cmd[cmd.index("--model") + 1] == "gemini-4-carbon-medium"
    with pytest.raises(review_v4.Wall):
        review_v4.ask("agy:gemini-4-carbon:medium", "wall", None, review_v4.RULINGS)


def test_the_google_command_line_starts_one_at_a_time_in_an_empty_folder(monkeypatch, tmp_path):
    """Two starting in the same moment lost the plan's login twice; a call under way holds nobody back."""
    import threading
    import time
    monkeypatch.setattr(review_v4, "AGY_START_LOCK", tmp_path / "start.lock")
    monkeypatch.setattr(review_v4, "EMPTY", tmp_path)
    script = "import os, time; open('started', 'a').write(f'{time.time()}\\n'); time.sleep(1); print(os.getcwd())"
    results, began = [], time.time()
    threads = [threading.Thread(target=lambda: results.append(review_v4.agy_run([sys.executable, "-c", script], start_seconds=0.4))) for _ in range(3)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    times = sorted(float(line) for line in (tmp_path / "started").read_text().split())
    assert all(later - earlier >= 0.35 for earlier, later in zip(times, times[1:]))
    assert [r.stdout.strip() for r in results] == [str(tmp_path)] * 3 and time.time() - began < 2.8


def test_the_google_command_line_never_waits_on_the_keyring(monkeypatch, tmp_path):
    """A locked or slow keyring signed the plan out; the command line is given a session bus it cannot reach."""
    monkeypatch.setattr(review_v4, "AGY_START_LOCK", tmp_path / "start.lock")
    monkeypatch.setattr(review_v4, "EMPTY", tmp_path)
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", "unix:path=/run/user/1000/bus")
    monkeypatch.setenv("HOME", "/home/owner")
    script = "import os; print(os.environ['DBUS_SESSION_BUS_ADDRESS'], os.environ['HOME'])"
    said = review_v4.agy_run([sys.executable, "-c", script], start_seconds=0.1)
    assert said.stdout.split() == [review_v4.AGY_NO_KEYRING["DBUS_SESSION_BUS_ADDRESS"], str(review_v4.AGY_HOME)]
    assert review_v4.AGY_HOME.name == "almonium-agy"  # its own login file, out of the owner's agy's reach

def test_the_google_command_line_cannot_open_a_browser_to_sign_in(monkeypatch, tmp_path):
    """Signed out, the CLI opened a tab a call and waited for a pasted code; its xdg-open now ends it instead."""
    import subprocess
    monkeypatch.setattr(review_v4, "AGY_NO_BROWSER", tmp_path / "bin")
    env = review_v4.agy_env()
    assert env["PATH"].split(":")[0] == str(tmp_path / "bin")
    waiting = subprocess.Popen(["sh", "-c", "xdg-open https://accounts.google.com/o/oauth2/auth; sleep 30"], env=env)
    assert waiting.wait(timeout=10) != 0  # the caller is ended, not left waiting

def test_a_plans_seat_is_asked_through_the_book_processors_gateway(monkeypatch):
    monkeypatch.delenv("LEXICON_DIRECT")
    monkeypatch.setattr(review_v4, "GATEWAY", "/somewhere/plan-manage")
    sent = []

    def gateway(cmd, **kwargs):
        sent.append((cmd, json.loads(kwargs["input"])))
        request = sent[-1][1]
        if request["input"] == "the cap is reached":
            return type("R", (), {"stdout": json.dumps({"status": "held", "reason": "BUDGET_REACHED: the Gemini plan has cost $5 of its $5 cap"}), "stderr": ""})()
        text = json.dumps({"rulings": [{"n": 1, "upheld": True, "reason": "r"}]}) if "schema" in request else "### 1. Haus\nNo findings."
        return type("R", (), {"stdout": "a notice\n" + json.dumps({"status": "completed", "text": text, "cached": False, "cost_usd": 0.004, "plan_account": ".codex",
                                                                       "usage": {"input_tokens": 900, "cached_input_tokens": 100, "output_tokens": 50, "reasoning_tokens": 30}}), "stderr": ""})()
    monkeypatch.setattr(review_v4.subprocess, "run", gateway)

    answer, usage = review_v4.ask(review_v4.SEATS["judge"], "the dispute", None, review_v4.RULINGS)
    assert answer["rulings"][0]["upheld"] and usage["through"] == "gateway" and usage["cost_usd"] == 0.004 and usage["reasoning"] == 30
    assert review_v4.ask(review_v4.SEATS["reader"], "ten entries")[0].startswith("### 1. Haus")  # the reader answers in prose and looks words up
    review_v4.ask(review_v4.SEATS["writer"], "the findings", "the rules", review_v4.ANSWERS)
    assert [cmd for cmd, _ in sent] == [["/somewhere/plan-manage", "ask"]] * 3
    judge, reader, writer = (request for _, request in sent)
    assert judge["seat"] == "antigravity:gemini-4-carbon:medium" and judge["schema"] == review_v4.RULINGS and judge["purpose"] == "lexicon_review"
    assert reader["seat"] == review_v4.SEATS["reader"] == "codex:" + current("astra") + ":medium:search" and "schema" not in reader
    assert writer["seat"] == "claude-code:claude-opus-5-6:high" and writer["instructions"] == "the rules"
    with pytest.raises(review_v4.Wall, match="BUDGET_REACHED"):  # a cap or a paused account stops the run like a plan's wall
        review_v4.ask(review_v4.SEATS["judge"], "the cap is reached", None, review_v4.RULINGS)


def test_what_the_gateway_cannot_be_asked_goes_to_the_command_line(monkeypatch):
    monkeypatch.delenv("LEXICON_DIRECT")
    assert not review_v4.through_gateway("codex", "xhigh", True, None, True)  # an effort the gateway does not know
    assert not review_v4.through_gateway("agy", "medium", False, review_v4.RULINGS, False)  # a trial that keeps what does not fit
    assert not review_v4.through_gateway("claude", "high", True, review_v4.RULINGS, True)  # only Codex searches there
    assert not review_v4.through_gateway("openrouter", "medium", False, review_v4.RULINGS, True)  # paid by the call, not a plan
    assert review_v4.through_gateway("agy", "medium", False, review_v4.RULINGS, True)


def test_with_its_address_set_the_running_gateway_is_asked_and_waited_for(monkeypatch):
    monkeypatch.delenv("LEXICON_DIRECT")
    monkeypatch.setenv("ALMONIUM_GATEWAY_URL", "http://books.test/api/v1/")
    calls, waits = [], []
    answers = iter([{"id": "r1", "status": "queued"}, {"status": "queued"}, {"status": "queued"},
                    {"status": "completed", "text": json.dumps({"rulings": []}), "cached": False, "cost_usd": 0.002, "plan_account": "key-org",
                     "usage": {"input_tokens": 10, "output_tokens": 5}}])

    def send(method, path, body=None):
        calls.append((method, path, body))
        return next(answers)

    said = review_v4.ask_running_gateway({"seat": "claude-code:claude-opus-5-5:high", "input": "x"}, send=send, pause=waits.append)
    assert said["status"] == "completed" and said["plan_account"] == "key-org"
    assert [(m, p) for m, p, _ in calls] == [("POST", "/internal/ai-requests/")] + [("GET", "/internal/ai-requests/r1/")] * 3
    assert calls[0][2]["seat"] == "claude-code:claude-opus-5-5:high" and waits == [review_v4.GATEWAY_POLL_S] * 2

    # a request somebody waits on at a screen says so to the studio, and its answer is looked for without the two-second rest
    answers = iter([{"id": "r2", "status": "queued"}, {"status": "queued"}, {"status": "completed", "text": "{}"}])
    calls.clear(), waits.clear()
    review_v4.ask_running_gateway({"seat": "claude-code:claude-opus-5-5:high", "input": "x", "live": True}, send=send, pause=waits.append)
    assert calls[0][2]["live"] is True and waits == [review_v4.GATEWAY_LIVE_POLL_S]

    # the command is not started when the address is set, and a held request is the plan's wall as before
    monkeypatch.setattr(review_v4.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(AssertionError("the command was started")))
    monkeypatch.setattr(review_v4, "ask_running_gateway", lambda request: {"status": "held", "reason": "Claude is off"})
    with pytest.raises(review_v4.Wall):
        review_v4.ask_gateway("claude:claude-opus-5-5:high", "a word", "the rules", review_v4.RULINGS, prompt_cache=True)


def test_a_gateway_that_never_answers_is_an_error_and_not_a_wait_without_end(monkeypatch):
    monkeypatch.setenv("ALMONIUM_GATEWAY_URL", "http://books.test/api/v1")
    with pytest.raises(OSError):
        review_v4.ask_running_gateway({"seat": "s", "input": "x"}, send=lambda m, p, b=None: {"id": "r1", "status": "queued"}, pause=lambda s: None)


def test_a_trial_may_take_one_writers_entries_in_a_drawn_order(monkeypatch):
    def entry(word):
        return {"language": "en", "headword": word, "lexemes": [{"lemma": word, "pos": "NOUN", "senses": [{"definition": word}]}]}
    written = {word: (entry(word), {"prompt_version": "v4.11", "model": model})
               for word, model in (("the", "claude-opus-5-5"), ("house", "claude-opus-5-5"), ("lurch", "gpt-6.1-sol"), ("garden", "gpt-6.1-sol"), ("it's", "gpt-6.1-sol"))}
    monkeypatch.setattr(ingest_v4, "load_raw", lambda lang: written)
    monkeypatch.setattr(ingest_v4, "clean_entry", lambda lang, raw, meta, previous=None, review=True: raw)
    assert [i["headword"] for i in review_v4.written_items("en", "v4.11", 2)] == ["the", "it's"]  # the most frequent first, whoever wrote them
    assert [i["headword"] for i in review_v4.written_items("en", "v4.11", 0, model="gpt-6.1-sol")] == ["it's", "garden", "lurch"]
    drawn = [i["headword"] for i in review_v4.written_items("en", "v4.11", 0, model="gpt-6.1-sol", draw="seed")]
    assert sorted(drawn) == ["garden", "lurch"]  # a contraction is not an ordinary word
    assert drawn == [i["headword"] for i in review_v4.written_items("en", "v4.11", 0, model="gpt-6.1-sol", draw="seed")]
    assert [i["headword"] for i in review_v4.written_items("en", "v4.11", 0, words=["lurch", "the", "absent"])] == ["the", "lurch"]  # a list names the words

def test_local_live_call_reports_a_real_start_and_returns_the_final_answer(tmp_path, monkeypatch):
    command = tmp_path / "ask"
    command.write_text("#!/bin/sh\necho '{\"phase\": \"GENERATING\"}'\necho '{\"status\":\"completed\"}'\n")
    command.chmod(0o755)
    monkeypatch.setattr(review_v4, "GATEWAY", str(command))
    phases = []
    observer = review_v4.entry_progress.set(phases.append)
    try:
        assert review_v4.ask_local_live({"live": True}) == {"status": "completed"}
        assert phases == ["GENERATING"]
    finally:
        review_v4.entry_progress.reset(observer)


def test_review_rewords_the_sense_the_file_identifies(out):
    written = ingest_v4.identified("de", ENTRY)
    # The id was carried over from an earlier rewrite; hashing today's definition cannot recover it. The file holds it.
    key = written["lexemes"][0]["senses"][0]["id"] = ingest_v4.sense_id(written["lexemes"][0]["id"], "historical wording")
    published = ingest_v4.clean_entry("de", written, {}, review=False)
    old, new = published["lexemes"][0]["senses"][0]["definition"], "Bauwerk als Unterkunft"
    edit = {"op": "replace", "path": "/lexemes/0/senses/0/definition", "value": new}
    _, _, record = run(Models([{"n": 1, "verdict": "accept", "reason": "Simpler wording", "patch": [edit]}]),
                       entry=published)
    op = record["ops"][0]
    assert (op["senseId"], op["was"]) == (key, old)
    record["raw_sha"] = ingest_v4.raw_sha_of(written)
    mended, meta, faults = ingest_v4.reviewed_into("de", written, {}, [record])
    assert faults == 1 and mended["lexemes"][0]["senses"][0] == {**written["lexemes"][0]["senses"][0], "definition": new}
    edited = ingest_v4.clean_entry("de", mended, meta)
    assert (edited["lexemes"][0]["senses"][0]["id"], edited["lexemes"][0]["senses"][0]["definition"]) == (key, new)
    assert ingest_v4.clean_entry("de", mended, meta, previous=edited) == edited  # and no later run moves it

    moved = copy.deepcopy(published)
    moved["lexemes"][0]["senses"].reverse()
    assert entry_patch.apply_ops(moved, [op])["lexemes"][0]["senses"][1]["definition"] == new
    with pytest.raises(entry_patch.PatchError):
        entry_patch.apply_ops(moved, [{**op, "senseId": "missing"}])
    with pytest.raises(entry_patch.PatchError):
        entry_patch.apply_ops(edited, [{**op, "value": "competing change"}])
    # two revisions of one definition: the first is written, and the second, which finds another wording, is not
    competing = {**record, "ops": [{**op, "value": "another revision"}]}
    both, _, faults = ingest_v4.reviewed_into("de", written, {}, [record, competing])
    assert faults == 1 and both["lexemes"][0]["senses"][0]["definition"] == new
