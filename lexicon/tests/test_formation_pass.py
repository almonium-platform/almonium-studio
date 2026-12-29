import json
import sys
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import formation_catalogue as catalogue
import formation_lookup as lookup
import formation_pass as flow
import formation_plans as plans
from formation_review import canonical, disposition, problems, signature, validate_ids

PATTERN = dict(baseClass="adjective", resultClass="noun", meaning="Quality")
GUIDE = dict(patterns=[PATTERN], variants=[dict(form="-nes")])
CAT = {"en": {"-ness": GUIDE}}
BASE = dict(lemma="good", pos="ADJ", defs=["excellent"])
ENTRY = dict(
    id="a",
    word="goodness",
    lexemes=[dict(lemma="goodness", pos="NOUN", defs=["quality", "virtue"], relations=[])],
    bases=[BASE],
)
PAYLOAD = dict(
    language="en",
    forms=[["-ness", "-nes"]],
    patterns={"-ness": lookup.guide_patterns(GUIDE)},
    entries=[ENTRY],
)


def opinion(i="a", **overrides):
    link = dict(
        lexeme=1,
        senses=[1],
        base="good",
        pos="ADJ",
        baseIndex=1,
        meanings=[1],
        form="-ness",
        pattern=1,
        real="yes",
        useful="yes",
        why="test",
        gap="",
    )
    return dict(id=i, links=[dict(link, **overrides)], reason="reason")


def snapshot(tmp_path):
    (tmp_path / "sitemap-dictionary-en-1.xml").write_text(
        "<loc>https://almonium.com/dictionary/en/good</loc>"
    )
    (tmp_path / "en").mkdir()
    lexeme = dict(lemma="good", kind="word", pos="ADJ", senses=[dict(definition="excellent")])
    (tmp_path / "en/good.json").write_text(json.dumps(dict(lexemes=[lexeme, lexeme])))
    return lookup.published(tmp_path)


def test_lookup_adds_a_missing_base_and_canonical_pattern_once(tmp_path):
    index = snapshot(tmp_path)
    payload = dict(PAYLOAD, patterns={}, entries=[dict(ENTRY, bases=[])])
    request = opinion(baseIndex=0, meanings=[0], form="-nes", pattern=0, gap="missing")
    result, events = lookup.expand(payload, [request, request], CAT, index, tmp_path)
    assert result == PAYLOAD
    assert len(events) == 2
    assert not payload["patterns"] and not payload["entries"][0]["bases"]
    assert "readings" not in result["entries"][0]
    assert lookup.expand(result, [request], CAT, index, tmp_path)[0] == result


def test_lookup_rejects_unpublished_wrong_class_and_paths(tmp_path):
    index = snapshot(tmp_path)
    assert not list(lookup.requested_bases({}, tmp_path, "en", "good", "ADJ"))
    assert not list(lookup.requested_bases(index, tmp_path, "en", "good", "NOUN"))
    index["en", "../good"] = {"../good"}
    assert not list(lookup.requested_bases(index, tmp_path, "en", "../good", "ADJ"))
    with pytest.raises(ValueError):
        list(lookup.requested_bases(index, tmp_path, "..", "good", "ADJ"))


@pytest.mark.parametrize(
    ("real", "useful", "outcome"),
    [
        ("yes", "yes", "shortlist"),
        ("yes", "no", "research"),
        ("no", "yes", "reject"),
        ("no", "no", "reject"),
        ("uncertain", "yes", "uncertain"),
        ("yes", "uncertain", "uncertain"),
    ],
)
def test_axes_are_independent(real, useful, outcome):
    assert disposition(opinion(real=real, useful=useful)["links"][0], 1) == outcome


def test_per_sense_evidence_and_pattern_gate():
    answer = opinion(senses=[1, 2], meanings=[1, 0])
    results = flow.compile_results({"a": PAYLOAD}, {"opus": {"a": answer}}, {}, {})
    assert [x["state"] for x in results[0]["decisions"]] == ["shortlist", "missing evidence"]
    assert disposition(opinion(pattern=0, gap="too narrow")["links"][0], 1) == "guide gap"


@pytest.mark.parametrize(
    "bad",
    [
        dict(baseIndex=2),
        dict(baseIndex=-1),
        dict(base="great"),
        dict(pos="VERB"),
        dict(senses=[3]),
        dict(senses=[1, 1], meanings=[1, 1]),
        dict(meanings=[2]),
        dict(meanings=[]),
        dict(pattern=2),
        dict(pattern=0),
        dict(base="goodness"),
    ],
)
def test_invalid_references_are_never_shortlisted(bad):
    answer = opinion(**bad)
    assert problems(ENTRY, PAYLOAD["patterns"], answer)
    row = flow.compile_results({"a": PAYLOAD}, {}, {"a": answer}, {})[0]
    assert row["errors"]
    assert all(q["state"] == "hold" for q in row["decisions"])


def test_comparison_includes_both_axes_and_base_senses():
    a = opinion()
    assert signature(a) == signature(canonical(opinion(pos="adjective", why="other")))
    for change in [dict(real="uncertain"), dict(useful="no"), dict(meanings=[0]), dict(senses=[2])]:
        assert signature(a) != signature(opinion(**change))
    with pytest.raises(ValueError):
        validate_ids([a, a], [ENTRY, ENTRY])


def test_review_is_blind_stratified_and_reproducible():
    ids = [str(i) for i in range(41)]
    inputs = {i: dict(PAYLOAD, entries=[dict(ENTRY, id=i)]) for i in ids}
    left = {i: opinion(i, useful="yes" if int(i) < 20 else "no") for i in ids}
    right = dict(left)
    right["40"] = opinion("40")
    opinions = {"opus": left, "astra": right}
    disputes, audit = flow.review_sets(inputs, opinions, 23)
    assert disputes == ["40"] and len(audit) == 4 and "40" not in audit
    assert sum(int(i) < 20 for i in audit) == 2
    assert (disputes, audit) == flow.review_sets(inputs, opinions, 23)
    judge = flow.regroup(inputs, disputes, 10, opinions)[0]["payload"]["entries"][0]
    assert len(judge["readings"]) == 2
    assert "opus" not in str(judge) and "astra" not in str(judge)
    blind = flow.regroup(inputs, audit, 10)[0]["payload"]["entries"]
    assert all("readings" not in e for e in blind)
    row = flow.compile_results({"40": inputs["40"]}, opinions, {}, {"40": right["40"]})[0]
    assert row["errors"] and row["decisions"][0]["state"] == "hold"


def test_challenge_counts_words_not_model_votes():
    x = opinion(pattern=0, gap="too narrow")
    history = {"first-opus": {"a": x}, "first-astra": {"a": x}}
    inputs = {"a": PAYLOAD, "b": dict(PAYLOAD, entries=[dict(ENTRY, id="b", word="kindness")])}
    assert not flow.challenge_queue(inputs, history, CAT)[0]["repeated"]
    history["judge"] = {"b": opinion("b", pattern=0, gap="too narrow")}
    queue = flow.challenge_queue(inputs, history, CAT)
    assert queue[0]["words"] == 2
    batches = list(catalogue.review_batches(queue, inputs, CAT))
    assert batches[0]["payload"]["entries"][0]["guide"] == GUIDE
    proposal = dict(action="clarify", proposedMeaning="expanded", supportingIds=["a", "b"])

    def check(p):
        return catalogue.check_proposals(batches, {"en/-ness": p})[0]["valid"]

    assert check(proposal)
    assert not check(dict(proposal, supportingIds=["a", "a"]))
    assert not check(dict(proposal, supportingIds=["a", "absent"]))
    assert not check(dict(proposal, action="new_guide"))


def test_receipts_follow_content_and_resume_after_hold(tmp_path, monkeypatch):
    calls = []

    def fake(*args, **kwargs):
        calls.append(json.loads(kwargs["input"]))
        result = (
            dict(status="held", reason="cap")
            if len(calls) == 1
            else dict(
                status="completed",
                provider="codex",
                model=plans.SEATS["astra"].split(":")[1],
                plan_account=".codex-2",
                text=json.dumps(dict(items=[opinion()])),
            )
        )
        return SimpleNamespace(stdout=json.dumps(result))

    monkeypatch.setattr(plans.subprocess, "run", fake)

    def run(stage="first", payload=PAYLOAD):
        return plans.call(tmp_path, ".codex-2", "astra", stage, payload)

    with pytest.raises(plans.Held):
        run()
    assert not (tmp_path / "receipts").exists()
    a = run()
    assert run() == a and len(calls) == 2
    assert run("lookup")["receipt"] != a["receipt"]
    changed = deepcopy(PAYLOAD)
    changed["entries"][0]["bases"][0]["defs"][0] = "kind"
    assert run(payload=changed)["receipt"] != a["receipt"]
    assert len(calls) == 4


def test_complete_run_uses_same_lookup_and_merges_judge(tmp_path, monkeypatch):
    snapshot(tmp_path)
    flow.save(tmp_path / "cat", CAT)
    inputs = [dict(name="sample", payload=dict(PAYLOAD, entries=[dict(ENTRY, bases=[])]))]
    flow.save(tmp_path / "batches", inputs)
    args = SimpleNamespace(
        work=tmp_path,
        batches=tmp_path / "batches",
        catalogue=tmp_path / "cat",
        dictionary=tmp_path,
        sitemaps=tmp_path,
        opus="one",
        astra="two",
        seed=7,
        opus_workers=1,
        astra_workers=1,
    )

    def fake(root, model, stage, batches, account, workers):
        if not batches:
            return {}
        entry = batches[0]["payload"]["entries"][0]
        if stage == "first":
            return {
                "a": opinion(baseIndex=0, meanings=[0])
                if model == "opus"
                else dict(id="a", links=[], reason="none")
            }
        assert entry["bases"] == [BASE]
        assert ("readings" in entry) == (stage == "judge")
        return {"a": opinion(useful="yes" if stage == "lookup" and model == "opus" else "no")}

    monkeypatch.setattr(flow, "run_batches", fake)
    flow.run(args)
    first = flow.read(tmp_path / "results.json")
    assert first[0]["decisions"][0]["state"] == "research"
    assert first[0]["route"] == "judge"
    (tmp_path / "en/good.json").unlink()
    flow.run(args)
    assert flow.read(tmp_path / "results.json") == first
    args.seed = 23
    with pytest.raises(ValueError):
        flow.run(args)


@pytest.mark.parametrize("invalid", ["label", "missing", "duplicate", "pattern"])
def test_preflight_rejects_contaminated_and_stale_batches(invalid):
    payload = deepcopy(PAYLOAD)
    entry = payload["entries"][0]
    if invalid == "label":
        entry["lexemes"][0]["gold"] = True
    elif invalid == "missing":
        entry["bases"][0]["defs"] = []
    elif invalid == "duplicate":
        payload["entries"].append(entry)
    else:
        payload["patterns"]["-ness"] = []
    with pytest.raises(ValueError):
        flow.unpack([dict(name="a", payload=payload)], CAT)


def test_single_guide_word_ids_get_one_cached_group_correction(tmp_path, monkeypatch):
    payload = dict(language="fr", entries=[dict(id="fr/re-", cases={"fr1": [], "fr2": []})])
    requests = []

    def fake(*args, **kwargs):
        requests.append(json.loads(kwargs["input"]))
        ids = ["fr1", "fr2"] if len(requests) == 1 else ["fr/re-"]
        items = [
            dict(id=i, action="keep", supportingIds=[], proposedMeaning="", reason="ok")
            for i in ids
        ]
        result = dict(
            status="completed",
            provider="claude-code",
            model=plans.SEATS["opus"].split(":")[1],
            plan_account="plan",
            text=json.dumps(dict(items=items)),
        )
        return SimpleNamespace(stdout=json.dumps(result))

    monkeypatch.setattr(plans.subprocess, "run", fake)

    def run():
        return plans.call(tmp_path, "plan", "opus", "catalogue", payload)

    result = run()
    assert result["items"][0]["id"] == "fr/re-"
    assert result["rejectedReceipt"] != result["receipt"]
    assert run() == result and len(requests) == 2
    assert len(list((tmp_path / "receipts").glob("*.json"))) == 2
    assert requests[1]["input"] != requests[0]["input"]


def test_fixed_sense_calibration_uses_the_same_rubric_without_reanalysing_the_word():
    import jsonschema

    trial = plans.request_for("opus", "usefulness", {"entries": [{"id": "example"}]})
    for stage in ("first", "lookup", "judge", "audit"):
        request = plans.request_for("astra", stage, PAYLOAD)
        assert plans.USEFULNESS in request["instructions"]
        assert request["schema"] != trial["schema"]
    assert plans.USEFULNESS in trial["instructions"]
    for value in ("yes", "uncertain", "no"):
        item = dict(id="example", useful=value, why="The parts give a clue.")
        jsonschema.validate(dict(items=[item]), trial["schema"])
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate(dict(items=[dict(item, real="yes")]), trial["schema"])


def test_same_formation_can_help_only_one_sense():
    answer = opinion()
    answer["links"].append(opinion(senses=[2], useful="no")["links"][0])
    row = flow.compile_results({"a": PAYLOAD}, {"opus": {"a": answer}}, {}, {})[0]
    assert row["errors"] == []
    assert [(q["real"], q["state"]) for q in row["decisions"]] == [
        ("yes", "shortlist"),
        ("yes", "research"),
    ]
