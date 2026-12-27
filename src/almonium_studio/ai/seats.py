"""A seat names who does a step: the provider, the model and, when it matters, the effort.

Written as ``provider:model`` or ``provider:model:effort``. The provider is ``openai`` for the
metered API, or ``codex``, ``claude-code`` or ``antigravity`` (Google's plan, its Gemini models)
for a CLI signed in to one of the owner's plans. The model is written as its line
(``codex:astra:medium``, ``claude-code:opus``), which ``ai/models.py`` reads as the line's
model of today; the seat that comes back holds that model's full name.
A plan seat works only on the machine where that CLI is signed in, so deployed settings name
API seats and the owner's machine names plan seats for the same steps. A setting may also name
the model alone and leave the provider to ``ai/gateway.route``, which builds every caller.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from almonium_studio.ai.models import current
from almonium_studio.ai.pricing import has_price

PROVIDERS = ("openai", "codex", "claude-code", "antigravity")
PLAN_PROVIDERS = ("codex", "claude-code", "antigravity")
EFFORTS = ("low", "medium", "high")

# A seat and a record hold a Claude model in full, with its version, so that a judge cannot
# change under a reading: ``claude-opus-5-5``. A setting's ``opus`` is read by ``ai/models.py``
# and never handed to the CLI, whose own ``opus`` follows the newest without a word.
# Pages print it the short way the GPT names read: ``opus-5.5`` beside ``gpt-6.1-sol``.
_CLAUDE = re.compile(r"\bclaude-([a-z]+)-(\d+)-(\d+)\b")


def versioned(names: str) -> str:
    """Model names as pages print them: ``claude-opus-5-5`` as ``opus-5.5``."""

    return _CLAUDE.sub(r"\1-\2.\3", names)


@dataclass(frozen=True)
class Seat:
    provider: str
    model: str
    effort: str = ""

    @property
    def on_plan(self) -> bool:
        return self.provider in PLAN_PROVIDERS


def parse_seat(setting: str) -> Seat:
    provider, _, rest = setting.strip().partition(":")
    model, _, effort = rest.partition(":")
    model = current(model)
    if provider not in PROVIDERS or not model:
        raise ValueError(f"A seat is <{'|'.join(PROVIDERS)}>:<model>[:<effort>], not {setting!r}")
    if effort and effort not in EFFORTS:
        raise ValueError(f"A seat's effort is {', '.join(EFFORTS)}, not {effort!r}")
    if provider in PLAN_PROVIDERS and not has_price(model):
        # refused before any call is made, not after one used up part of the plan
        raise ValueError(f"No price is known for {model}; add it to ai/pricing.py")
    return Seat(provider, model, effort)
