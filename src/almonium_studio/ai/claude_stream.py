"""Read the Claude Code structured-output stream for live dictionary entries."""

import json
import re
import subprocess
import tempfile
from threading import Timer

# Consume strings as a unit, including a trailing string that has not closed yet.
_TOKEN = re.compile(r'"(?:[^"\\]|\\[\s\S])*(?:"|\\?\Z)|[{}\[\]]')


def draft_senses(source):
    """The first 32 complete senses, with only the copy that the reader can see."""
    opened = []
    previous = None
    senses = []
    for token in _TOKEN.finditer(source):
        value = token.group()
        if value == "[":
            is_senses = (
                previous is not None
                and previous.group() == '"senses"'
                and source[previous.end() : token.start()].strip() == ":"
            )
            opened.append((value, token.start(), is_senses))
        elif value == "{":
            is_sense = bool(opened and opened[-1][0] == "[" and opened[-1][2])
            opened.append((value, token.start(), is_sense))
        elif value in ("}", "]") and opened:
            kind, start, preview = opened.pop()
            if value == "}" and kind == "{" and preview:
                try:
                    sense = json.loads(source[start : token.end()])
                except ValueError:
                    continue
                line = {key: sense.get(key) for key in ("definition", "example")}
                if "cefr" in sense and all(
                    isinstance(text, str)
                    and len(text.strip()) >= 10
                    and len(text) <= 2000
                    and "\0" not in text
                    for text in line.values()
                ):
                    senses.append(line)
                    if len(senses) == 32:
                        break
        previous = token
    return senses


def run_stream(command, *, input, timeout, cwd, env, preview):
    """Emit sense snapshots and hand the provider the same final result as JSON mode."""
    command = list(command)
    command[command.index("--output-format") + 1] = "stream-json"
    command += ["--verbose", "--include-partial-messages"]
    preview([])
    blocks = {}
    last_preview = []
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
                            preview([])
                            last_preview = []
                    if kind != "content_block_delta" or index not in blocks:
                        continue
                    delta = event.get("delta", {})
                    if delta.get("type") != "input_json_delta":
                        continue
                    fragment = delta.get("partial_json", "")
                    blocks[index] += fragment
                    if len(blocks[index]) > 256_000:
                        del blocks[index]
                    elif "}" in fragment and len(last_preview) < 32:
                        senses = draft_senses(blocks[index])
                        if senses != last_preview:
                            preview(senses)
                            last_preview = senses
                code = process.wait()
            finally:
                deadline.cancel()
                if process.poll() is None:
                    process.kill()
            if code == -9:
                raise subprocess.TimeoutExpired(command, timeout)
        errors.seek(0)
        return subprocess.CompletedProcess(command, code, result, errors.read())
