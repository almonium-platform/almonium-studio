"""Unpublished word-formation analysis. See docs/LEXICON.md, Productive affixes."""

import argparse
import fcntl
import json
import math
import random
import re
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import formation_catalogue
from affix_pass import Held, save
from formation_catalogue import check_proposals, review_batches
from formation_lookup import expand, guide_patterns, published
from formation_plans import SEATS, digest, run_batches
from formation_review import (
    RULES,
    SCHEMA,
    STAGES,
    canonical,
    compact,
    disposition,
    problems,
    signature,
)

MODELS = ("opus", "astra")


def read(path):
    return json.loads(path.read_text())


def unpack(batches, catalogue):
    """Reject stale guide snapshots or mixed/duplicate target batches before spending."""
    result = {}
    names = set()
    for batch in batches:
        name = batch["name"]
        if not re.fullmatch("[a-zA-Z0-9_-]+", name) or name in names:
            raise ValueError("Bad batch name")
        names.add(name)
        payload = batch["payload"]
        guides = catalogue[payload["language"]]
        if set(payload) != {"language", "patterns", "forms", "entries"}:
            raise ValueError("Unexpected batch metadata")
        if payload["forms"] != [
            [f] + [v["form"] for v in g["variants"]] for f, g in guides.items()
        ]:
            raise ValueError("Wrong catalogue")
        for form, values in payload["patterns"].items():
            if values != guide_patterns(guides[form]):
                raise ValueError("Stale pattern")
        if not payload["entries"]:
            raise ValueError("Empty batch")
        for entry in payload["entries"]:
            i = entry["id"]
            if i in result or set(entry) != {"id", "word", "lexemes", "bases"}:
                raise ValueError("Unexpected entry metadata or duplicate ID")
            if not entry["lexemes"] or not isinstance(i, str) or not i.strip():
                raise ValueError("Missing target or entry ID")
            for values, keys in [
                (entry["lexemes"], {"lemma", "pos", "defs", "relations"}),
                (entry["bases"], {"lemma", "pos", "defs"}),
            ]:
                if any(set(x) != keys or not x["defs"] or not all(x["defs"]) for x in values):
                    raise ValueError("Missing evidence or unexpected metadata")
            result[i] = dict(payload, entries=[entry])
    return result


def regroup(inputs, ids, size, opinions=None):
    """Pack only the selected entries. Both readers always get identical evidence."""
    batches = []
    by_language = defaultdict(list)
    for i in sorted(ids):
        by_language[inputs[i]["language"]].append(i)
    for lang, group in by_language.items():
        for start in range(0, len(group), size):
            keys = group[start : start + size]
            patterns = {}
            entries = []
            for i in keys:
                p = inputs[i]
                patterns.update(p["patterns"])
                entry = p["entries"][0]
                if opinions is not None:
                    pair = [opinions[m][i] for m in MODELS]
                    if int(digest(i), 16) % 2:
                        pair.reverse()
                    entry = dict(entry, readings=pair)
                entries.append(entry)
            payload = dict(inputs[keys[0]], patterns=patterns, entries=entries)
            batches.append(dict(name=f"{lang}-{start // size:04d}", payload=payload))
    return batches


def issues(payload, answer):
    return problems(payload["entries"][0], payload["patterns"], answer)


def eligible(answer):
    return any(disposition(q, b) == "shortlist" for q in answer["links"] for b in q["meanings"])


def review_sets(inputs, answers, seed):
    disputes = []
    strata = defaultdict(list)
    for i, p in inputs.items():
        left, right = (answers[m][i] for m in MODELS)
        if issues(p, left) or issues(p, right) or signature(left) != signature(right):
            disputes.append(i)
        else:
            strata[p["language"], eligible(left)].append(i)
    rng = random.Random(seed)
    sample = []
    for key in sorted(strata):
        ids = sorted(strata[key])
        sample.extend(rng.sample(ids, math.ceil(len(ids) / 10)))
    return disputes, sample


def challenge_queue(inputs, history, catalogue):
    groups = defaultdict(list)
    for stage, answers in history.items():
        for i, answer in answers.items():
            p = inputs[i]
            entry = p["entries"][0]
            lang = p["language"]
            for q in answer["links"]:
                if q["pattern"] or not q["gap"] or q["real"] == "no":
                    continue
                forms = [
                    f
                    for f, g in catalogue[lang].items()
                    if q["form"] in [f] + [v["form"] for v in g["variants"]]
                ]
                form = q["form"] if len(forms) != 1 or q["form"] in forms else forms[0]
                groups[lang, form].append(
                    dict(
                        id=i,
                        word=entry["word"],
                        source=stage,
                        base=q["base"],
                        lexeme=q["lexeme"],
                        senses=q["senses"],
                        reason=q["gap"],
                        real=q["real"],
                        useful=q["useful"],
                    )
                )
    queue = []
    for (lang, form), claims in groups.items():
        count = len({q["word"] for q in claims})
        queue.append(
            dict(
                language=lang,
                form=form,
                inCatalogue=form in catalogue[lang],
                words=count,
                repeated=count >= 2,
                claims=claims,
            )
        )
    return sorted(queue, key=lambda g: (-g["words"], g["language"], g["form"]))


def compile_results(inputs, answers, judged, audited):
    results = []
    for i, p in inputs.items():
        entry = p["entries"][0]
        answer = judged[i] if i in judged else answers["opus"][i]
        errors = issues(p, answer)
        route = "judge" if i in judged else "audit" if i in audited else "agreement"
        if i in audited and (issues(p, audited[i]) or signature(answer) != signature(audited[i])):
            errors.append("audit disagreement")
        decisions = []
        for q in answer["links"]:
            for s, b in zip(q["senses"], q["meanings"], strict=False):
                state = "hold" if errors else disposition(q, b)
                decisions.append(dict(q, senses=[s], meanings=[b], state=state))
        results.append(
            dict(
                id=i,
                language=p["language"],
                entry=entry,
                route=route,
                errors=errors,
                reason=answer["reason"],
                decisions=decisions,
            )
        )
    return results


def run(args):
    args.work.mkdir(exist_ok=True, parents=True)
    with (args.work / "run.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        run_locked(args)


def run_locked(args):
    if min(args.opus_workers, args.astra_workers) < 1:
        raise ValueError("Both models need a positive worker count")
    root = args.work
    initial = read(args.batches)
    catalogue = read(args.catalogue)
    inputs = unpack(initial, catalogue)
    accounts = dict(opus=args.opus, astra=args.astra)
    config = dict(
        inputs=digest(compact(initial)),
        instructions=digest(
            [RULES, STAGES, SCHEMA, formation_catalogue.INSTRUCTIONS, formation_catalogue.SCHEMA]
        ),
        catalogue=digest(catalogue),
        accounts=accounts,
        seats=SEATS,
        seed=args.seed,
    )
    manifest = root / "manifest.json"
    if manifest.exists() and read(manifest) != config:
        raise ValueError("Use a new workspace for changed inputs")
    save(manifest, config)
    history = {}

    def ask(stage, model, batches):
        workers = args.opus_workers if model == "opus" else args.astra_workers
        raw = run_batches(root, model, stage, batches, accounts[model], workers)
        return {i: canonical(x) for i, x in raw.items()}

    def both(stage, batches):
        with ThreadPoolExecutor(2) as pool:
            outputs = dict(
                zip(MODELS, pool.map(lambda m: ask(stage, m, batches), MODELS), strict=True)
            )
        for m, result in outputs.items():
            history[stage + "-" + m] = result
        return outputs

    first = both("first", initial)
    snapshot = root / "lookup.json"
    if not snapshot.exists():
        index = published(args.sitemaps)
        requests = {}
        changes = {}
        for i, p in inputs.items():
            expanded, events = expand(
                p, [first[m][i] for m in MODELS], catalogue, index, args.dictionary
            )
            if events:
                requests[i] = events
            if expanded != p:
                changes[i] = expanded
        save(snapshot, dict(requests=requests, changes=changes))
    changes = read(snapshot)["changes"]
    followup = regroup(changes, changes, 10)
    inputs.update(unpack(followup, catalogue))
    extra = both("lookup", followup)
    answers = {m: {**first[m], **extra[m]} for m in MODELS}
    disputes, sample = review_sets(inputs, answers, args.seed)
    save(root / "review.json", dict(disputes=disputes, sample=sample))
    judges = regroup(inputs, disputes, 8, answers)
    audits = regroup(inputs, sample, 10)
    # An audit sees no model answers. A judge sees both arguments without model labels.
    history["judge"] = ask("judge", "opus", judges)
    history["audit"] = ask("audit", "opus", audits)
    for batch in judges + audits:
        for e in batch["payload"]["entries"]:
            inputs[e["id"]]["patterns"] = batch["payload"]["patterns"]
    results = compile_results(inputs, answers, history["judge"], history["audit"])
    queue = challenge_queue(inputs, history, catalogue)
    save(root / "challenges.json", queue)
    reviews = list(review_batches(queue, inputs, catalogue))
    assessments = run_batches(root, "opus", "catalogue", reviews, args.opus, args.opus_workers)
    save(root / "proposals.json", check_proposals(reviews, assessments))
    save(root / "results.json", results)
    print(
        "Completed", len(results), "entries,", len(disputes), "adjudicated,", len(sample), "audited"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("batches", "catalogue", "sitemaps", "dictionary", "work"):
        parser.add_argument("--" + name, required=True, type=Path)
    parser.add_argument("--astra", required=True)
    parser.add_argument("--opus", required=True)
    parser.add_argument("--astra-workers", type=int, default=2)
    parser.add_argument("--opus-workers", type=int, default=2)
    parser.add_argument("--seed", type=int, default=0)
    try:
        run(parser.parse_args())
    except Held as exc:
        print("Held", exc)
        return 75
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
