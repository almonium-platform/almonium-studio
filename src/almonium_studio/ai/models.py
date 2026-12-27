"""Which model of each line is the one in use: the one place a model's version is written.

A maker sells lines (OpenAI's Astra and Sol, Anthropic's Opus, Sonnet and Fable, Google's Neon
and Carbon) and replaces the model of a line every few months. A step is given the line, never
the version: ``codex:astra:medium``, ``claude-code:opus``, ``sol``. ``current`` says which
model that is today, and every way a setting is read goes through it (``ai/seats.parse_seat``,
``ai/gateway.route``, the settings that name a model alone, the dictionary's scripts through
``lexicon/current_models.py``).

What is kept of a call holds the model's full name (a ledger row, a judge's reading, the
writer of an entry), so a record always says which model answered, and a line that moves
changes no record.

Until 27 December 2026 every setting and script spelled its version out, in some twenty-five
places, and nothing moved them: GPT-6.3 Astra had been out for days while production's writers
and the dictionary's checks still asked 6.2, and the price table, which is what lets a model
be given a seat, did not have it. The owner: "we shouldn't use 6.2 if we have 6.3".

Moving a line: change its row here and give the model a price (``ai/pricing.LIST_PRICES``);
``tests/test_current_models.py`` fails while either is missing, and while any setting or
script names an older model of a line. Answers already paid for stand: they are filed under
the line (``kept_as``), not under the version (docs/ALMONIUM_PIPELINE_DECISIONS.md, "A step
names a model's line"). ``plan_meter`` reads what each Codex account's CLI lists and logs
an error when a line has a newer model than this table names.

No imports beyond the standard library: the dictionary's scripts load this file by its path.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

CURRENT = {
    # OpenAI, as the Codex CLI lists them (27 December 2026)
    "astra": "gpt-6.3-astra",
    "sol": "gpt-6.2-sol",
    # the two cheaper lines, for the small steps (a book's metadata, a title page): until
    # 27 December 2026 they stood outside this table, and those steps still asked the 5.6
    # pair of 2025
    "terra": "gpt-6.1-terra",
    "luna": "gpt-6-luna",
    # Anthropic
    "opus": "claude-opus-5-6",
    "sonnet": "claude-sonnet-5-6",
    "fable": "claude-fable-5-2",
    # Google
    "neon": "gemini-4-neon",
    "carbon": "gemini-4-carbon",
}

_NAMES = (
    re.compile(r"gpt-(?P<version>\d+(?:\.\d+)?)-(?P<line>[a-z]+)"),
    re.compile(r"claude-(?P<line>[a-z]+)-(?P<version>\d+-\d+)"),
    re.compile(r"gemini-(?P<version>\d+(?:\.\d+)?)-(?P<line>[a-z]+)"),
)
# any model's name inside a longer text: a seat, a folder's name, a sentence
NAMED = re.compile(
    r"(?<![\w.-])(?:gpt-\d+(?:\.\d+)?-[a-z]+|claude-[a-z]+-\d+-\d+|gemini-\d+(?:\.\d+)?-[a-z]+)(?![\w])"
)


def current(name: str) -> str:
    """The model a setting names: a line's model of today, or the model as it is written."""

    return CURRENT.get(name, name)


def seat(setting: str) -> str:
    """A seat with its line read: ``codex:astra:medium:search`` names today's Astra.

    The provider comes first where there is one; a model alone is read the same way.
    """

    parts = setting.strip().split(":")
    place = 1 if len(parts) > 1 and parts[0] not in CURRENT else 0
    parts[place] = current(parts[place])
    return ":".join(parts)


def line_of(model: str) -> tuple[str, tuple[int, ...]] | None:
    """A model's line and version, ``gpt-6.3-astra`` as ("astra", (6, 3)); None for another name."""

    for pattern in _NAMES:
        match = pattern.fullmatch(model)
        if match:
            version = tuple(int(part) for part in re.split(r"[.-]", match["version"]))
            return match["line"], version + (0,) * (2 - len(version))
    return None


def superseded(model: str) -> str | None:
    """The model that took this one's place, when the table names a later one of its line."""

    named = line_of(model)
    if named is None or named[0] not in CURRENT:
        return None
    now = CURRENT[named[0]]
    return now if model != now and named[1] < line_of(now)[1] else None


def newer(listed: Iterable[str]) -> dict[str, str]:
    """Of the models a maker lists, each line's newest where it is later than the table's."""

    found: dict[str, tuple[tuple[int, ...], str]] = {}
    for model in listed:
        named = line_of(model)
        if named is None or named[0] not in CURRENT:
            continue
        line, version = named
        if version > line_of(CURRENT[line])[1] and version > found.get(line, ((), ""))[0]:
            found[line] = (version, model)
    return {line: model for line, (_, model) in found.items()}


# The name each line's model had on 27 December 2026, when an answer began to be kept under
# its line. Never changed, and never the place to move a line: every answer stored since
# was filed under these names, and is found under them whatever the line's model is by then.
# A new line is added with the name of its first model.
KEPT_AS = {
    "astra": "gpt-6.2-astra",
    "sol": "gpt-6.2-sol",
    "terra": "gpt-5.6-terra",
    "luna": "gpt-5.6-luna",
    "opus": "claude-opus-5-6",
    "sonnet": "claude-sonnet-5-6",
    "fable": "claude-fable-5-2",
    "neon": "gemini-4-neon",
    "carbon": "gemini-4-carbon",
}


def kept_as(model: str) -> str:
    """The name a stored answer is filed under: the line's, for its model of that day and later.

    GPT-6.3 Astra's answer to a question is filed where 6.2's was, so a question 6.2 answered
    is not asked again because the line moved: a paid answer is discarded by name only (a
    request's ``salt``). A model older than the line's of that day keeps its own name, as
    its answers were filed.
    """

    named = line_of(model)
    if named is None or named[0] not in KEPT_AS:
        return model
    return KEPT_AS[named[0]] if named[1] >= line_of(KEPT_AS[named[0]])[1] else model


def kept_seat(setting: str) -> str:
    """A seat as stored answers are filed under it: its model by ``kept_as``."""

    parts = seat(setting).split(":")
    place = 1 if len(parts) > 1 else 0
    parts[place] = kept_as(parts[place])
    return ":".join(parts)


def by_line(value: Any) -> Any:
    """A saved configuration with every model named by its line, to hold against another.

    ``{"model": "gpt-6.2-astra"}`` and ``{"model": "gpt-6.3-astra"}`` read alike: work that
    was begun before a line moved is the same work, and goes on with the line's model of today.
    """

    if isinstance(value, dict):
        return {key: by_line(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [by_line(item) for item in value]
    if isinstance(value, str):
        return NAMED.sub(lambda m: (line_of(m[0]) or (m[0],))[0], value)
    return value
