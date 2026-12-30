"""Build the shared topic and communicative function prompt from the two versioned catalogues."""

from pathlib import Path

PROMPT = Path(__file__).parent / "v2.md"


def _catalogue(axis, catalogue):
    if catalogue["axis"] != axis:
        raise ValueError(f"Expected the {axis} catalogue")
    lines = [axis.upper() + " RULES", catalogue["rules"]]
    for group in catalogue["groups"]:
        lines.append("# " + group["name"])
        for label in group[axis + "s"]:
            examples = ", ".join(label["examples"])
            lines.append(" | ".join((label["id"], label["scope"], examples, label["boundary"])))
    return "\n".join(lines)


def instructions(topics, functions):
    """Use the same text for every language and batch. Supply the numbered senses as input."""
    return "\n".join(
        (
            PROMPT.read_text(encoding="utf-8").rstrip(),
            _catalogue("topic", topics),
            _catalogue("function", functions),
        )
    )


def _load(name):
    import json

    return json.loads(PROMPT.with_name(name).read_text(encoding="utf-8"))


TOPICS = _load("topics.json")
FUNCTIONS = _load("functions.json")
INSTRUCTIONS = instructions(TOPICS, FUNCTIONS)


def _labels(catalogue):
    ids = sorted(
        item["id"] for group in catalogue["groups"] for item in group[catalogue["axis"] + "s"]
    )
    if ids != sorted(catalogue["definitionSha256"]):
        raise ValueError("Classification IDs do not match the revision")
    return {
        "type": "array",
        "items": {"type": "string", "enum": ids},
        "maxItems": catalogue["maxPerSense"],
    }


def _record(**fields):
    return {
        "type": "object",
        "properties": fields,
        "required": list(fields),
        "additionalProperties": False,
    }


SCHEMA = _record(
    rows={
        "type": "array",
        "items": _record(i={"type": "integer"}, t=_labels(TOPICS), f=_labels(FUNCTIONS)),
    }
)
