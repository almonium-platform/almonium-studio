"""Check the editorial affix catalogue and export the dictionary service's resource."""

import json
from pathlib import Path

from jsonschema import Draft202012Validator

HERE = Path(__file__).resolve().parent
PUBLISHED = HERE.parents[1] / "almonium-lexicon/src/main/resources/lexicon/affixes.json"


def read(name):
    return json.loads((HERE / name).read_text(encoding="utf-8"))


def validate(entries, *, draft=False):
    schema = read("affix.schema.json")
    if draft:
        # Paired forms are editorial candidates until both clients can display the two sides.
        schema["properties"]["kind"]["enum"].append("circumfix")
        schema["else"] = {
            "if": {"properties": {"kind": {"const": "circumfix"}}},
            "then": {"properties": {"form": {"pattern": r"^[^\s.-]+-\.\.\.-[^\s.-]+$"}}},
            "else": schema["else"],
        }
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema)
    if not isinstance(entries, list) or not entries:
        raise ValueError("Expected affix entries")
    seen = set()
    for entry in entries:
        validator.validate(entry)
        key = entry["language"], entry["form"].casefold()
        if key in seen:
            raise ValueError(f"Repeated affix {key}. Put its uses in patterns.")
        seen.add(key)
        for pattern in entry["patterns"]:
            words = set()
            for example in pattern["examples"]:
                word = example["word"].casefold()
                if word in words or word == example["base"].casefold():
                    raise ValueError(f"Repeated or unchanged example {word} in {key}")
                words.add(word)


def text():
    entries = read("affixes.json")
    validate(entries)
    return json.dumps(entries, ensure_ascii=False, indent=2) + "\n"


if __name__ == "__main__":
    PUBLISHED.write_text(text(), encoding="utf-8")
