"""One ephemeral, tool-free Codex turn. Only agent message deltas feed previews."""

import json
import subprocess
from threading import Timer

from almonium_studio.ai.fluency_stream import draft_feedback


def read_turn(process, *, model, instructions, prompt, effort, schema, preview):
    def send(method, request_id=None, **params):
        request = {"method": method, "params": params}
        if request_id is not None:
            request["id"] = request_id
        process.stdin.write(json.dumps(request) + "\n")
        process.stdin.flush()

    send("initialize", 1, clientInfo={"name": "almonium-studio", "version": "1"})
    thread = None
    usage = {}
    answer = ""
    partial = ""
    last = {}
    error = "No completed turn"
    for line in process.stdout:
        event = json.loads(line)
        if event.get("error"):
            error = event["error"].get("message", "Codex request failed")
            break
        if "id" in event and "method" in event:
            # No server-initiated tools or permission requests are part of this protocol.
            error = "Unexpected Codex request"
            break
        if event.get("id") == 1:
            send("initialized")
            send(
                "thread/start",
                2,
                model=model,
                baseInstructions=instructions,
                ephemeral=True,
                sandbox="read-only",
                approvalPolicy="never",
            )
            continue
        if event.get("id") == 2:
            thread = event["result"]["thread"]["id"]
            send(
                "turn/start",
                3,
                threadId=thread,
                input=[{"type": "text", "text": prompt}],
                effort=effort,
                outputSchema=schema,
            )
            continue
        params = event.get("params") or {}
        if not thread or params.get("threadId") != thread:
            continue
        method = event.get("method")
        if method == "item/started" and params["item"]["type"] == "agentMessage":
            partial = ""
        elif method == "item/agentMessage/delta":
            if len(partial) <= 64_000:
                partial += params["delta"]
                draft = draft_feedback(partial)
                if draft and draft != last:
                    preview(draft)
                    last = draft
        elif method == "item/completed":
            item = params["item"]
            if item["type"] == "agentMessage":
                answer = item["text"]
        elif method == "thread/tokenUsage/updated":
            tokens = params["tokenUsage"]["total"]
            usage = {
                "input_tokens": tokens["inputTokens"],
                "cached_input_tokens": tokens["cachedInputTokens"],
                "output_tokens": tokens["outputTokens"],
                "reasoning_output_tokens": tokens["reasoningOutputTokens"],
            }
        elif method == "turn/completed":
            turn = params["turn"]
            if turn["status"] == "completed":
                return answer, usage, ""
            error = (turn.get("error") or {}).get("message", "Codex turn failed")
            break
    return "", usage, error[:500]


def stream_turn(binary, *, env, cwd, timeout, **turn):
    command = [binary, "-c", "mcp_servers={}", "-c", 'web_search="disabled"']
    for feature in ("shell_tool", "unified_exec", "apps", "plugins", "multi_agent"):
        command += ["-c", f"features.{feature}=false"]
    command += ["app-server", "--listen", "stdio://"]
    with subprocess.Popen(
        command,
        cwd=cwd,
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        encoding="utf-8",
    ) as process:
        deadline = Timer(timeout, process.kill)
        deadline.start()
        try:
            result = read_turn(process, **turn)
            if process.poll() == -9:
                raise subprocess.TimeoutExpired(command, timeout)
            return result
        finally:
            deadline.cancel()
            if process.poll() is None:
                process.kill()
