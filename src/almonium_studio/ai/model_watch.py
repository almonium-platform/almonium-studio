"""What tells that a line has moved and the Studio has not: said loudly, every time it is looked at.

Two things can fall behind ``ai/models.CURRENT``. A maker brings out a line's next model and
the table still names the one before; or the table moved and a setting of this environment
still spells an older model out. ``plan_meter --record`` asks ``behind`` at every reading of
the meters and logs each sentence as an error, so it is seen the day it becomes true and
goes on being said until it is put right.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from pathlib import Path

from django.conf import settings

from almonium_studio.ai.models import CURRENT, NAMED, newer, superseded


def listed_by_codex(home: Path) -> list[str]:
    """The models the Codex CLI lists for the account of this home; none where it kept no list."""

    try:
        listing = json.loads((home / "models_cache.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    models = listing.get("models") if isinstance(listing, dict) else listing
    return [
        str(model.get("slug") or model.get("id") or "")
        for model in models or []
        if isinstance(model, dict)
    ]


def _named(value) -> Iterable[str]:
    if isinstance(value, str):
        yield from NAMED.findall(value)
    elif isinstance(value, list | tuple | set | frozenset):
        for item in value:
            yield from _named(item)
    elif isinstance(value, dict):
        for item in value.values():
            yield from _named(item)


def stale_settings() -> list[str]:
    """Each setting of this environment that names a model another has taken the place of."""

    said = []
    for name in sorted(set(dir(settings))):
        if not name.isupper():
            continue
        for model in sorted(set(_named(getattr(settings, name, None)))):
            if now := superseded(model):
                said.append(
                    f"The setting {name} names {model}, and {now} has taken its place: "
                    f"write the line ({_line(now)}) in this environment's settings."
                )
    return said


def _line(model: str) -> str:
    return next(line for line, name in CURRENT.items() if name == model)


def behind(codex_homes: Iterable[Path] = ()) -> list[str]:
    """Every way the Studio's models are behind, a sentence each; empty when nothing is."""

    listed = {model for home in codex_homes for model in listed_by_codex(home)}
    said = [
        f"Codex lists {model}, later than the Studio's {line} ({CURRENT[line]}): move the line "
        "in ai/models.py and give the model a price in ai/pricing.py."
        for line, model in sorted(newer(listed).items())
    ]
    return said + stale_settings()
