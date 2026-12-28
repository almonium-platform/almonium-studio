"""Check the editorial affix catalogue and export the dictionary service's resource."""

import json
import re
from pathlib import Path

from jsonschema import Draft202012Validator

HERE = Path(__file__).resolve().parent
PUBLISHED = HERE.parents[1] / "almonium-lexicon/src/main/resources/lexicon/affixes.json"


def read(name):
    return json.loads((HERE / name).read_text(encoding="utf-8"))


def marked(part):
    return re.compile(rf"(?:{part}-|-{part}|{part}-\.\.\.-{part})")


PART = r"[^\s.-]+"
MARKED = marked(PART)
# An internal hyphen can be part of a spelling, e.g. the -a-thon variant of -athon.
VARIANT = marked(rf"{PART}(?:-{PART})*")


def kind(form, *, variant=False):
    if not (VARIANT if variant else MARKED).fullmatch(form):
        raise ValueError(f"unmarked affix {form!r}")
    return "circumfix" if "..." in form else "prefix" if form.endswith("-") else "suffix"


def validate(entries):
    schema = read("affix.schema.json")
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
        spellings = {entry["form"]}
        for variant in entry["variants"]:
            other = variant["form"]
            if kind(other, variant=True) != entry["kind"] or other in spellings:
                raise ValueError(f"invalid variant {other!r} of {entry['form']!r}")
            spellings.add(other)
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
    # One guide per line keeps unrelated edits independent.
    return "[\n" + ",\n".join(json.dumps(e, ensure_ascii=False) for e in entries) + "\n]\n"


if __name__ == "__main__":
    PUBLISHED.write_text(text(), encoding="utf-8")
