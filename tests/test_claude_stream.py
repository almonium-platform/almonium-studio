import json
import sys

from almonium_studio.ai.claude_stream import draft_senses, run_stream


def test_only_complete_senses_are_extracted_from_the_structured_argument():
    first = {
        "definition": 'A first "quoted" definition.',
        "example": "The first example.",
        "cefr": "B1",
    }
    second = {"definition": "A second definition.", "example": "The second example.", "cefr": "B2"}
    beginning = '{"lexemes":[{"senses":[' + json.dumps(first) + ","
    second_json = json.dumps(second)
    assert draft_senses(beginning + second_json[:-1]) == [
        {"definition": first["definition"], "example": first["example"]}
    ]
    assert draft_senses(beginning + second_json) == [
        {"definition": sense["definition"], "example": sense["example"]}
        for sense in (first, second)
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
                "delta": {"type": "input_json_delta", "partial_json": argument[:-3]},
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
    assert seen == [[], [{"definition": sense["definition"], "example": sense["example"]}]]
    assert json.loads(completed.stdout) == result
