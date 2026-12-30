"""Read the Claude Code structured-output stream for live entries and fluency feedback."""

import json
import re
import subprocess
import tempfile
from threading import Timer
from time import monotonic

# Consume strings as a unit, including a trailing string that has not closed yet.
_TOKEN = re.compile(r'"(?:[^"\\]|\\[\s\S])*(?:"|\\?\Z)|[{}\[\]]')
_PARTIAL_ESCAPE = re.compile(r"(?:[^\\]|\\[\s\S])*?(?P<escape>\\(?:u[0-9a-fA-F]{0,3})?)\Z")
_PREVIEW_INTERVAL = 0.12
_PREVIEW_SCAN_INTERVAL = 0.025


def _string_prefix(token):
    try:
        decoded = json.loads(token)
    except ValueError:
        body = token[1:]
        if ending := _PARTIAL_ESCAPE.fullmatch(body):
            body = body[: ending.start("escape")]
        try:
            decoded = json.loads('"' + body + '"')
        except ValueError:
            return ""
    # A Unicode escape for a supplementary character can arrive in two halves.
    return decoded.encode("utf-8", errors="ignore").decode("utf-8")


def draft_senses(source):
    """Read definition and example prefixes from the first 32 senses."""
    opened = []
    previous = None
    senses = []
    for token in _TOKEN.finditer(source):
        value = token.group()
        in_senses, draft = opened[-1] if opened else (False, None)
        key = None
        if previous and source[previous.end() : token.start()].strip() == ":":
            key = previous.group()
        if value == "[":
            opened.append((key == '"senses"', None))
        elif value == "{":
            sense = None
            if in_senses:
                if len(senses) == 32:
                    break
                sense = {"definition": "", "example": ""}
                senses.append(sense)
            opened.append((False, sense))
        elif value in ("}", "]") and opened:
            opened.pop()
        elif draft is not None and key in ('"definition"', '"example"') and value.startswith('"'):
            text = _string_prefix(value).replace("\0", "")
            if text.strip():
                draft[key[1:-1]] = text[:2000]
        previous = token
    return [sense for sense in senses if sense["definition"] or sense["example"]]


def run_stream(command, *, input, timeout, cwd, env, preview, parse=draft_senses):
    """Emit parsed snapshots and hand the provider the same final result as JSON mode."""
    command = list(command)
    command[command.index("--output-format") + 1] = "stream-json"
    command += ["--verbose", "--include-partial-messages"]
    empty = parse("")
    preview(empty)
    blocks = {}
    last_preview = empty
    next_preview_at = 0.0
    result = ""
    with (
        tempfile.TemporaryFile(mode="w+", encoding="utf-8") as prompt,
        tempfile.TemporaryFile(mode="w+", encoding="utf-8") as errors,
    ):
        prompt.write(input)
        prompt.seek(0)
        with subprocess.Popen(
            command,
            stdin=prompt,
            stdout=subprocess.PIPE,
            stderr=errors,
            encoding="utf-8",
            cwd=cwd,
            env=env,
        ) as process:
            deadline = Timer(timeout, process.kill)
            deadline.start()
            try:
                for line in process.stdout:
                    try:
                        message = json.loads(line)
                    except ValueError:
                        continue
                    if message.get("type") == "result":
                        result = line
                    if message.get("type") != "stream_event":
                        continue
                    event = message["event"]
                    kind = event.get("type")
                    index = event.get("index")
                    if kind == "message_start":
                        blocks.clear()
                    if (
                        kind == "content_block_start"
                        and event.get("content_block", {}).get("name") == "StructuredOutput"
                    ):
                        blocks[index] = ""
                        if last_preview:
                            preview(empty)
                            last_preview = empty
                    if kind != "content_block_delta" or index not in blocks:
                        continue
                    delta = event.get("delta", {})
                    if delta.get("type") != "input_json_delta":
                        continue
                    fragment = delta.get("partial_json", "")
                    blocks[index] += fragment
                    if len(blocks[index]) > 256_000:
                        del blocks[index]
                    elif monotonic() >= next_preview_at:
                        snapshot = parse(blocks[index])
                        next_preview_at = monotonic() + _PREVIEW_SCAN_INTERVAL
                        if snapshot != last_preview:
                            preview(snapshot)
                            last_preview = snapshot
                            next_preview_at = monotonic() + _PREVIEW_INTERVAL
                code = process.wait()
            finally:
                deadline.cancel()
                if process.poll() is None:
                    process.kill()
            if code == -9:
                raise subprocess.TimeoutExpired(command, timeout)
        errors.seek(0)
        return subprocess.CompletedProcess(command, code, result, errors.read())
