import json
import sys
from io import StringIO
from types import SimpleNamespace

from almonium_studio.ai.claude_stream import run_stream
from almonium_studio.ai.codex_stream import read_turn
from almonium_studio.ai.fluency_stream import draft_feedback


def test_only_full_fields_are_published():
    prefix = r'{"natural":"Say \"hello\"'
    assert draft_feedback(prefix) == {}
    prefix += '","fixes":[{"before":"hi","after":"hello","kind":"word","why":"more'
    assert draft_feedback(prefix) == {"natural": 'Say "hello"', "fixes": []}
    draft = draft_feedback(prefix + ' formal"}],"casual":{"text":"Hey"},"note":"Nice!"')
    assert draft["fixes"][0]["why"] == "more formal"
    assert draft["note"] == "Nice!"
    assert "casual" not in draft


def test_codex_emits_before_turn_end_and_keeps_usage():
    drafts = []
    answer = '{"natural":"Hello!","fixes":[]}'

    def events():
        yield '{"id":1}'
        yield '{"id":2,"result":{"thread":{"id":"t"}}}'

        def event(method, **params):
            return json.dumps({"method": method, "params": {"threadId": "t", **params}})

        yield event("item/reasoning/textDelta", delta='{"natural":"ignore"}')
        yield event("item/agentMessage/delta", delta=answer[:12])
        assert not drafts
        yield event("item/agentMessage/delta", delta=answer[12:-2])
        assert drafts == [{"natural": "Hello!", "fixes": []}]
        yield event("item/agentMessage/delta", delta=answer[-2:])
        yield event("item/completed", item={"type": "agentMessage", "text": answer})
        yield event(
            "thread/tokenUsage/updated",
            tokenUsage={
                "total": {
                    "inputTokens": 5,
                    "cachedInputTokens": 1,
                    "reasoningOutputTokens": 2,
                    "outputTokens": 6,
                }
            },
        )
        yield event("turn/completed", turn={"status": "completed"})

    process = SimpleNamespace(stdin=StringIO(), stdout=events())
    text, usage, error = read_turn(
        process,
        model="model",
        instructions="Coach",
        prompt="check",
        effort="low",
        schema={},
        preview=drafts.append,
    )
    assert text == answer and not error
    assert len(drafts) == 1 and usage["output_tokens"] == 6
    assert json.loads(process.stdin.getvalue().splitlines()[2])["params"]["ephemeral"]


def test_claude_feedback_only_uses_structured_output(tmp_path):
    events = [
        {"type": "content_block_start", "index": 0, "content_block": {"name": "StructuredOutput"}},
        {
            "type": "content_block_delta",
            "index": 0,
            "delta": {
                "type": "input_json_delta",
                "partial_json": '{"natural":"Hello","note":"Unfinished',
            },
        },
    ]
    lines = [json.dumps({"type": "stream_event", "event": event}) for event in events]
    lines.append('{"type":"result"}')
    script = tmp_path / "stream.py"
    script.write_text(f"for line in {lines!r}: print(line)")
    seen = []
    completed = run_stream(
        [sys.executable, str(script), "--output-format", "json"],
        input="check",
        timeout=5,
        cwd=tmp_path,
        env=None,
        preview=seen.append,
        parse=draft_feedback,
    )
    assert seen == [{}, {"natural": "Hello", "fixes": []}]
    assert json.loads(completed.stdout) == {"type": "result"}
