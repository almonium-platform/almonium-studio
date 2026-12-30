import json
import sys
from io import StringIO
from types import SimpleNamespace

from almonium_studio.ai import codex_stream
from almonium_studio.ai.claude_stream import run_stream
from almonium_studio.ai.live_drafts import draft_feedback, draft_reply, parser_for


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
    thread = codex_stream._prepare(process, "model", {})
    assert "turn/start" not in process.stdin.getvalue()
    text, usage, error = codex_stream.read_turn(
        process,
        thread,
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


def test_empty_session_is_single_use_and_bound_to_the_chosen_account(tmp_path, monkeypatch):
    from unittest.mock import Mock

    (tmp_path / "config.toml").write_text("[mcp_servers.editor]\ncommand='editor'\n")
    started = []

    def start(binary, env, cwd):
        process = Mock()
        process.poll.return_value = None
        process.stdout = StringIO('{"id":1}\n{"id":2,"result":{"thread":{"id":"empty"}}}\n')
        process.stdin = StringIO()
        started.append(process)
        return process

    def turn(process, thread, **kwargs):
        assert thread == "empty"
        return process

    monkeypatch.setattr(codex_stream, "_start", start)
    monkeypatch.setattr(codex_stream, "read_turn", turn)
    monkeypatch.setattr(
        codex_stream, "Thread", lambda target, daemon: SimpleNamespace(start=target)
    )
    config = dict(binary="codex", env={"CODEX_HOME": str(tmp_path)}, cwd=tmp_path, model="example")
    try:
        codex_stream.prime(**config)
        frames = [json.loads(line) for line in started[0].stdin.getvalue().splitlines()]
        assert [f["method"] for f in frames] == ["initialize", "initialized", "thread/start"]
        assert frames[-1]["params"]["config"]["mcp_servers"] == {"editor": {"enabled": False}}
        assert codex_stream.stream_turn(**config, timeout=5) is started[0]
        started[0].kill.assert_called_once()
        assert len(started) == 2
        config["env"] = {"CODEX_HOME": str(tmp_path / "another")}
        assert codex_stream.stream_turn(**config, timeout=5) is started[2]
        started[1].kill.assert_called_once()
        started[2].kill.assert_called_once()
    finally:
        codex_stream.shutdown()
    started[3].kill.assert_called_once()


def test_only_the_live_worker_registers_for_startup(settings, monkeypatch):
    from celery.signals import worker_process_init, worker_process_shutdown

    from almonium_studio.ai import live
    from almonium_studio.config.celery import _prepare_live_workers

    connected = []
    monkeypatch.setattr(worker_process_init, "connect", connected.append)
    monkeypatch.setattr(worker_process_shutdown, "connect", connected.append)
    queues = SimpleNamespace(consume_from={"jobs"})
    worker = SimpleNamespace(app=SimpleNamespace(amqp=SimpleNamespace(queues=queues)))
    _prepare_live_workers(instance=worker)
    assert not connected
    queues.consume_from = {settings.LIVE_ASK_QUEUE}
    _prepare_live_workers(instance=worker)
    assert connected == [live.prepare_live_session, codex_stream.shutdown]


def test_chat_draft_only_exposes_a_complete_in_scope_reply():
    parse = parser_for({"properties": {"intent": {}, "reply": {}}})
    assert parse is draft_reply
    assert parse('{"intent":"practice","reply":"wait') == {}
    assert parse('{"intent":"redirect","reply":"not allowed"}') == {}
    assert parse('{"reply":"missing intent"}') == {}
    assert parse(
        '{"intent":"conversation","memory_suggestion":"private","reply":"Hello?","translation":"'
    ) == {"intent": "conversation", "reply": "Hello?"}
    assert parse(json.dumps({"intent": "practice", "reply": "a" * 501})) == {}
