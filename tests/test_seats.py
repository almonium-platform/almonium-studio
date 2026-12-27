from __future__ import annotations

import pytest

from almonium_studio.ai.claude_code_provider import ClaudeCodeProvider
from almonium_studio.ai.codex_provider import CodexProvider
from almonium_studio.ai.gateway import provider
from almonium_studio.ai.openai_provider import OpenAIBatchProvider
from almonium_studio.ai.seats import Seat, parse_seat


def test_a_seat_names_provider_model_and_optionally_effort():
    assert parse_seat("codex:gpt-6-astra") == Seat("codex", "gpt-6-astra", "")
    assert parse_seat(" claude-code:claude-opus-5-5:high ") == Seat(
        "claude-code", "claude-opus-5-5", "high"
    )
    assert parse_seat("codex:gpt-6.1-sol:medium").on_plan
    assert not parse_seat("openai:gpt-5.6-terra").on_plan


@pytest.mark.parametrize(
    ("setting", "message"),
    [
        ("gemini:pro", "A seat is"),
        ("codex:", "A seat is"),
        ("codex:gpt-6-astra:extreme", "effort"),
        # a plan model must have a price before it is used, or its calls would be recorded free
        ("codex:gpt-9-nova", "No price"),
    ],
)
def test_a_malformed_seat_is_refused_before_any_call(setting, message):
    with pytest.raises(ValueError, match=message):
        parse_seat(setting)


def test_each_provider_gets_its_own_caller(settings):
    pytest.importorskip(
        "openai"
    )  # a worker dependency; the build's test image has only the dev extras
    settings.OPENAI_API_KEY = "test-key"
    job = "level_adaptation"
    assert isinstance(provider(Seat("codex", "gpt-6-astra"), job=job), CodexProvider)
    assert isinstance(provider(Seat("openai", "gpt-5.6-terra"), job=job), OpenAIBatchProvider)
    claude = provider(Seat("claude-code", "claude-fable-5-1"), job=job)
    assert isinstance(claude, ClaudeCodeProvider) and claude.model == "claude-fable-5-1"


def test_pages_print_a_claude_model_the_short_way_the_gpt_names_read():
    from almonium_studio.ai.seats import versioned

    assert versioned("claude-opus-5-5 + gpt-6.1-sol") == "opus-5.5 + gpt-6.1-sol"
    assert versioned("claude-fable-5-1 and gpt-6-astra") == "fable-5.1 and gpt-6-astra"
    assert versioned("gpt-6.1-sol") == "gpt-6.1-sol"
