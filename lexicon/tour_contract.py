"""Audit schema coverage without the private corpus or running services."""

import argparse
import json
import re
from pathlib import Path

LEXICON = Path(__file__).resolve().parent
HERE = LEXICON / "tests/discover"
SCHEMA = LEXICON / "entry.schema.v4.json"


def properties(schema):
    """Include inline objects in arrays, unions and regional maps as well as named definitions."""

    def visit(node, prefix):
        if isinstance(node, list):
            for item in node:
                yield from visit(item, prefix)
        elif isinstance(node, dict):
            for key, value in node.items():
                if key == "properties":
                    for name, child in value.items():
                        path = f"{prefix}.{name}"
                        yield path
                        yield from visit(child, path)
                elif key == "$defs":
                    for name, child in value.items():
                        yield from visit(child, name)
                else:
                    yield from visit(value, prefix)

    return set(visit(schema, "entry"))


def read_cases(name):
    return [json.loads(line) for line in (HERE / name).read_text().splitlines()]


def evidence(path, value):
    """An exact object assertion also pins its nonempty children."""
    if value is None or value in ("", [], {}):
        return
    yield path
    if isinstance(value, (dict, list)):
        for key, item in value.items() if isinstance(value, dict) else enumerate(value):
            yield from evidence(f"{path}.{key}", item)


def audit(schema, policy, cases):
    declared = set()
    for group in ("tested", "internal", "unsupported"):
        for field, reason in policy[group].items():
            if field in declared or not reason.strip():
                raise ValueError(f"Duplicate or unexplained classification: {field}")
            declared.add(field)
    actual = properties(schema)
    if actual != declared:
        raise ValueError(
            f"Unclassified fields: {sorted(actual - declared)}. "
            f"Stale fields: {sorted(declared - actual)}"
        )
    assertions = set()
    for case in cases:
        if not case["api"] or not any(
            scope and text.strip() and not text.startswith("!") for scope, text in case["ui"]
        ):
            raise ValueError(f"Missing API or shared UI assertion: {case['word']}")
        for path, value in case["api"].items():
            assertions.update(f"{case['word']} / {key}" for key in evidence(path, value))
    for field, proof in policy["tested"].items():
        if proof not in assertions:
            raise ValueError(f"{field} lost its API and UI test: {proof}")


def load():
    policy = json.loads((HERE / "fields.json").read_text())
    cases = read_cases("checks.jsonl")
    additional = read_cases("additional.jsonl")
    audit(json.loads(SCHEMA.read_text()), policy, cases + additional)
    doc = (LEXICON.parent / "docs/LEXICON_TOUR.md").read_text()
    features = [
        name
        for line in doc.splitlines()
        if re.match(r"^\| \d+ \|", line)
        for name in re.findall(r"\*\*(.*?)\*\*", line)
    ]
    if sorted(features) != sorted(case["feature"] for case in cases) or len(set(features)) != len(
        features
    ):
        raise ValueError("Each Studio tour feature needs one Discover assertion in checks.jsonl")
    return cases, additional, policy


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--json", action="store_true", help="emit the checked contract for the Discover runner"
    )
    cases, additional, policy = load()
    if parser.parse_args().json:
        print(json.dumps(dict(cases=cases, additional=additional, fields=policy)))
    else:
        for status, fields in policy.items():
            print(status, len(fields))
