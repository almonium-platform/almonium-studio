"""Build the shared topic and communicative function prompt from the two pilot catalogues."""

from pathlib import Path

PROMPT = Path(__file__).parent / "prompts" / "sense_classification" / "v2.md"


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
