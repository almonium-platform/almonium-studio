import json
import sys

from almonium_studio.ai.claude_code_provider import ClaudeCodeProvider
from almonium_studio.ai.claude_stream import draft_senses, run_stream


def test_sense_text_is_extracted_before_strings_and_objects_close():
    first = {
        "definition": 'A first "quoted" definition.',
        "example": "The first example.",
        "cefr": "B1",
    }
    second = {"definition": "A second definition.", "example": "The second example.", "cefr": "B2"}
    beginning = '{"lexemes":[{"senses":[' + json.dumps(first) + ","
    second_json = json.dumps(second)
    assert draft_senses(beginning + '{"definition":"A second') == [
        {"definition": first["definition"], "example": first["example"]},
        {"definition": "A second", "example": ""},
    ]
    assert draft_senses(beginning + second_json) == [
        {"definition": sense["definition"], "example": sense["example"]}
        for sense in (first, second)
    ]


def test_split_escapes_and_nested_fields_do_not_leak_into_the_preview():
    opened = '{"lexemes":[{"senses":[{"frames":[{"example":"Nested example."}],"definition":"'
    assert draft_senses(opened + r"A quote: \" and an emoji: \uD83D\uD") == [
        {"definition": 'A quote: " and an emoji: ', "example": ""}
    ]
    assert draft_senses(opened + r"A quote: \" and an emoji: \uD83D\uDE42") == [
        {"definition": 'A quote: " and an emoji: 🙂', "example": ""}
    ]


def test_live_schema_lists_senses_before_grammar_without_changing_validation():
    schema = {
        "$defs": {
            "lexeme": {
                "properties": {key: {} for key in ("lemma", "pos", "grammar", "senses")},
                "required": ["lemma", "grammar", "senses"],
            }
        }
    }
    ordinary = json.loads(ClaudeCodeProvider._cli_schema(schema))
    live = json.loads(ClaudeCodeProvider._cli_schema(schema, preview=True))
    assert live == ordinary
    assert list(live["definitions"]["lexeme"]["properties"]) == [
        "lemma",
        "pos",
        "senses",
        "grammar",
    ]


def test_stream_publishes_senses_before_final_result_and_ignores_other_events(tmp_path):
    sense = {"definition": "A first definition.", "example": "The first example.", "cefr": "B1"}
    structured = {"lexemes": [{"senses": [sense]}]}
    argument = json.dumps(structured)
    result = {"type": "result", "structured_output": structured}
    events = [
        {
            "type": "stream_event",
            "event": {
                "type": "content_block_delta",
                "index": 0,
                "delta": {"type": "text_delta", "text": argument},
            },
        },
        {
            "type": "stream_event",
            "event": {
                "type": "content_block_start",
                "index": 1,
                "content_block": {"name": "StructuredOutput"},
            },
        },
        {
            "type": "stream_event",
            "event": {
                "type": "content_block_delta",
                "index": 1,
                "delta": {
                    "type": "input_json_delta",
                    "partial_json": argument[: argument.index(" definition.")],
                },
            },
        },
        result,
    ]
    script = tmp_path / "claude.py"
    fired = tmp_path / "preview-was-sent"
    script.write_text(
        "from pathlib import Path\n"
        f"for line in {list(map(json.dumps, events[:-1]))!r}:\n"
        "    print(line, flush=True)\n"
        "import time\n"
        f"while not Path({str(fired)!r}).exists():\n"
        "    time.sleep(0.01)\n"
        f"print({json.dumps(result)!r}, flush=True)\n"
    )
    seen = []

    def preview(draft):
        seen.append(draft)
        if draft:
            fired.touch()

    completed = run_stream(
        [sys.executable, str(script), "--output-format", "json"],
        input="entry",
        timeout=5,
        cwd=tmp_path,
        env=None,
        preview=preview,
    )
    assert seen == [[], [{"definition": "A first", "example": ""}]]
    assert json.loads(completed.stdout) == result
