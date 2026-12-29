"""The schema of an entry as it is published: what a writer returns (entry.schema.v4.json) and what ingest adds.

The dictionary service (the almonium-lexicon repository) takes the clean entry ingest_v4.py derives, not the written
one: it carries the ids of its lexemes and senses, the frames read into parts, the spellings it covers and what was
dropped. The service validates every publication against the file this module writes,
src/main/resources/lexicon/entry.schema.json in its repository, so the two cannot drift: the file is derived from
the writers' schema by code, and a test fails when it is stale.

Usage: published_schema.py   (needs almonium-lexicon checked out beside this repository; rewrites the service's three
       files: the schema it validates a publication against, the one it serves for download beside the Lexicon
       API page, see public(), and pronunciation-guide.json, what tells a learner how a word of each language is said)
"""
import json, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from prompting import PRONUNCIATION_GUIDE, writer_schema  # noqa: E402

WRITTEN = HERE / "entry.schema.v4.json"
# the dictionary service's repository, checked out beside this one
SERVICE = HERE.resolve().parents[1] / "almonium-lexicon"
PUBLISHED = SERVICE / "src" / "main" / "resources" / "lexicon" / "entry.schema.json"
# what the service serves at /public/lexicon/schema, for the Lexicon API page's download: see public()
PUBLIC = PUBLISHED.with_name("entry.public.schema.json")

# what tells a learner how a word of each language is said (prompting.PRONUNCIATION_GUIDE): the service names it in
# every answer, so that an app leads with the right thing without a list of languages of its own
GUIDE = PUBLISHED.with_name("pronunciation-guide.json")

UUID = {"type": "string", "pattern": "^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"}
TEXT = {"type": "string", "minLength": 1}
MAYBE_TEXT = {"type": ["string", "null"]}


def closed(required, properties):
    return {"type": "object", "required": required, "additionalProperties": False, "properties": properties}


def published():
    # from what a writer returns: the identifiers are said here as the published entry has them, every one required
    schema = writer_schema(json.loads(WRITTEN.read_text(encoding="utf-8")))
    schema["title"] = ("Lexicon entry as it is published, schema version 4: the entry a writer returned "
                       "(lexicon/entry.schema.v4.json) as ingest_v4.py cleans it. "
                       "Derived by published_schema.py; never edited by hand")
    schema["required"] += ["schema", "source"]
    schema["properties"].update({
        "schema": {"const": "4"},
        "aliases": {"type": "array", "minItems": 1, "items": TEXT,
                    "description": "Spellings that are not entries themselves and are answered by this one: an "
                                   "inflected form, another or an older spelling, a common misspelling."},
        "dropped": {"type": "array", "items": closed(["reason"], {"lemma": MAYBE_TEXT, "pos": MAYBE_TEXT, "reason": TEXT})},
        "retired_lexemes": {"type": "array", "items": closed(["id"], {"id": UUID, "lemma": MAYBE_TEXT, "pos": MAYBE_TEXT})},
        "source": closed([], {key: MAYBE_TEXT for key in ("writer", "model", "effort", "prompt_version", "prompt_sha")}),
        "review": closed(["loop", "entry_sha", "findings", "mended", "dismissed", "open", "outcome"], {
            "loop": TEXT, "at": MAYBE_TEXT, "entry_sha": TEXT, "reader": MAYBE_TEXT, "writer": MAYBE_TEXT, "judge": MAYBE_TEXT,
            **{key: {"type": "integer", "minimum": 0} for key in ("findings", "mended", "dismissed", "open")},
            "outcome": {"enum": ["clean", "mended", "open", "outdated"]},
            "changes": {"type": "array", "minItems": 1, "items": closed(["fault"], {"fault": TEXT, "where": MAYBE_TEXT})},
        }) | {"description": "The review loop's reading of this written text (review_v4.py): who read, answered and "
                             "ruled, the findings and what became of them. Absent when no model has read it."},
    })
    # every other key of the entry is a count of what ingest put right (syllable_dots_added, frames_split)
    schema["additionalProperties"] = {"type": "integer", "minimum": 0}
    defs = schema["$defs"]
    lexeme = defs["lexeme"]
    lexeme["required"] += ["id", "homograph"]
    del lexeme["properties"]["grammar"]["properties"]["h_aspire"]  # ingest reads it into "initial" (initial.settle)
    lexeme["properties"].update({
        "id": UUID,
        "homograph": {"type": "integer", "minimum": 1},
        "retired": {"type": "array", "items": closed(["id"], {"id": UUID, "definition": MAYBE_TEXT}),
                    "description": "Senses an earlier version of the lexeme had and this one has not."},
    })
    defs["relation"]["properties"].pop("affix", None)  # private writer hint
    defs["relation"]["properties"]["target"] = closed(["id", "homograph"], {
        "id": UUID, "homograph": {"type": "integer", "minimum": 1},
    })
    sense = defs["sense"]
    sense["required"] += ["id"]
    del sense["properties"]["from"]  # a note of the evidence pipeline's; ingest drops it
    sense["properties"].update({
        "id": UUID,
        # no writer is asked for them (prompting.SET_BY_INGEST); the translation pass writes them into the file
        "translations": json.loads(WRITTEN.read_text(encoding="utf-8"))["$defs"]["sense"]["properties"]["translations"],
        "patterns": {"type": "array", "minItems": 1, "items": closed(["frame", "parts"], {
            "frame": {"type": "string", "minLength": 2},
            "parts": {"type": "array", "minItems": 1, "items": {"$ref": "#/$defs/part"}}}),
            "description": "Each frame a program can read, as its parts in order."},
    })
    defs["part"] = {
        "type": "object", "additionalProperties": False,
        "description": "One part of a frame: the headword, a word fixed beside it, or an open place.",
        "properties": {"head": TEXT, "word": TEXT, "slot": {"type": "array", "minItems": 1, "items": TEXT},
                       "case": {"type": "array", "minItems": 1, "items": TEXT}, "form": TEXT, "mood": TEXT, "label": TEXT},
        "oneOf": [{"required": ["head"]}, {"required": ["word"]}, {"required": ["slot"]}],
    }
    form = defs["form"]
    del form["properties"]["senses"]  # ingest names the senses of a form by id
    form["properties"]["sense_ids"] = {"type": "array", "items": UUID}
    return schema


# what ingest keeps for the pipeline's own use: who wrote the entry and what ingest did to it
INTERNAL = ("source", "review", "dropped", "retired_lexemes")


def public():
    """The schema the service serves for download beside the Lexicon API page: an entry's content, and nothing of how it was made.

    The published schema without the keys that are the pipeline's own (which writer, model and prompt; what ingest
    dropped or retired; its counts), so the file says what a reader of entries needs and no more.
    """
    schema = published()
    schema["title"] = "Almonium Lexicon entry, schema version 4"
    schema.pop("description", None)
    for key in INTERNAL:
        schema["properties"].pop(key, None)
    schema["required"] = [key for key in schema["required"] if key not in INTERNAL]
    schema["additionalProperties"] = False
    schema["$defs"]["lexeme"]["properties"].pop("retired", None)
    return schema


def text():
    return json.dumps(published(), ensure_ascii=False, indent=1) + "\n"


def public_text():
    return json.dumps(public(), ensure_ascii=False, indent=1) + "\n"


def guide_text():
    return json.dumps(PRONUNCIATION_GUIDE, ensure_ascii=False, indent=1, sort_keys=True) + "\n"


if __name__ == "__main__":
    if not PUBLISHED.parent.is_dir():
        raise SystemExit(f"{SERVICE} is not checked out: the schema is written into the dictionary service's repository")
    for path, written in ((PUBLISHED, text()), (PUBLIC, public_text()), (GUIDE, guide_text())):
        path.write_text(written, encoding="utf-8")
        print(f"wrote {path}")
