"""What a model call cost, whether it was metered or ran on a flat-rate plan.

A call through the API costs its tokens at the list price. A call through the Claude Code or
Codex CLI runs on a plan the owner pays for by the month, and it is not free: it uses up part of
a weekly allowance that was paid for. Its cost is that share of the plan's price.

The share is measured, not published. The Codex CLI records the plan's weekly meter, in whole
percent, in its session log; reading it before and after runs of known token counts gives the
plan dollars that one list-price dollar of tokens consumed. The figures below are from such
readings and are coarse, because the meter moves in whole points. ``plan_meter`` reads the meter,
and the plan commands store the readings around each run, so the figures can be kept current.
"""

from __future__ import annotations

from decimal import Decimal

MILLION = Decimal(1_000_000)

# USD per million tokens at list price on 2026-10-04: input, cached input, output. Cached input
# is a tenth of input at both vendors.
LIST_PRICES = {
    "gpt-5.6-terra": ("2", "0.2", "12"),
    "gpt-5.6-luna": ("0.2", "0.02", "1.2"),
    "gpt-6-astra": ("10", "1", "50"),
    "gpt-6.1-sol": ("2", "0.2", "10"),
    "gpt-6-sol": ("2", "0.2", "10"),
    # the 6.2 pair of 17 November 2026 and Fable 5.2, as price listings reported them on
    # 3 December 2026 (not read from the vendors' own pages); cached input is a twentieth
    # of input for the two GPT models and a fortieth for Fable
    "gpt-6.2-astra": ("8", "0.4", "40"),
    "gpt-6.2-sol": ("2", "0.1", "10"),
    # GPT-6.3 Astra, priced as 6.2 was, as price listings reported it on 26 December 2026 (a
    # request over 272,000 input tokens costs twice that; not counted here)
    "gpt-6.3-astra": ("8", "0.4", "40"),
    # the cheaper pair of today, as price listings reported them on 27 December 2026 (not read
    # from OpenAI's own page; through Batch half of this)
    "gpt-6.1-terra": ("1", "0.05", "5"),
    "gpt-6-luna": ("0.1", "0.01", "0.5"),
    "claude-fable-5-1": ("10", "1", "50"),
    "claude-fable-5-2": ("8", "0.2", "40"),
    # the 5.6 pair as listed on 10 December 2026: cached input is a twentieth of input
    "claude-opus-5-6": ("4", "0.2", "20"),
    "claude-sonnet-5-6": ("2", "0.1", "10"),
    "claude-opus-5-5": ("4", "0.4", "20"),
    "claude-sonnet-5-5": ("2", "0.2", "10"),
    # Google's, as listed on 20 November 2026; cached input is a twentieth of input there
    "gemini-4-carbon": ("2", "0.1", "10"),
    "gemini-4-argon": ("2", "0.1", "10"),
    "gemini-4-neon": ("3", "0.15", "15"),
    "gemini-4-hydrogen": ("1.5", "0.075", "7.5"),
}

# Default weekly allocation in USD: twelve monthly payments over fifty-two weeks.
PLAN_WEEK_USD = {
    # kuzanoleg's ChatGPT Pro 100 (`.codex-2` on the laptop, `codex-home` on the server)
    "codex": Decimal(100) * 12 / 52,
    # almonium's Claude (`.claude-2` / `claude-almo`): $200 since 25 December 2026, $100 before
    "claude-code": Decimal(200) * 12 / 52,
    # Google: the $20 plan at a discount, since the end of December 2026 (AI Ultra before)
    "antigravity": Decimal("4.46") * 12 / 52,
}

# Accounts whose plan differs from their provider's default above, as the invoices of
# 23 December 2026 show them. familsubs is mounted under different directory names locally
# and on the server. Only the current price is kept: the meter readings store percent, and a
# call's stored cost is its list price times the plan's share, so neither depends on it.
ACCOUNT_PLAN_MONTH_USD = {
    # familsubs Claude: $200 since 30 August 2026 (only November 2026 was $100); Verified
    # Ultra since 1 December 2026
    ("claude-code", "claude-family"): Decimal(200),
    ("claude-code", ".claude"): Decimal(200),
    # familsubs ChatGPT: Pro 100 from 4 October 2026, Plus ($20) from 4 December 2026, Pro 100
    # again from 25 December 2026, when both Codex accounts had used up their week
    ("codex", "codex-family"): Decimal(100),
    ("codex", ".codex"): Decimal(100),
}

# Plan dollars consumed per list-price dollar of tokens, measured on 2026-10-04.
# codex, Pro $100: 15 meter points (USD 3.46 of the plan) for USD 43.8 of tokens at list price.
#   gpt-6-astra alone (entries, cross-checks, a whole book translated) came to 0.081 and a
#   review that was mostly gpt-6.1-sol to 0.077, so the meter follows the list price and one
#   figure serves every model.
# claude-code, Max $200, measured again on 2026-10-05 with the meter read in code
#   (``claude_code_provider.claude_meter``): 160 Opus dictionary entries, USD 8.67 at the
#   CLI's own list price, written by eight processes in nine minutes, moved the week from 44%
#   to 45% and the five-hour session from 30% to 34%; with the 121 entries before them, USD
#   16.6 of list price moved the week by under three points while other sessions of the
#   account were also at work. That puts the share between 0.03 and 0.08. The first figure,
#   0.19 (a point per forty entries, read by eye from the /usage screen), had this session's
#   own usage in it. The meter is whole points and shared by every Claude Code session of the
#   account, so the figure is coarse; it is multiplied by the CLI's own price of each call
#   (``plan_priced``), not by the table above. One point of the week is about 160 entries,
#   and a five-hour session holds about 4,000.
# antigravity, Google AI Ultra 20x ($200), read on 2026-11-20 over 276 dictionary entries by
#   the Gemini 4 models, USD 22.4 at list price (6.1M input tokens, almost none of them cached,
#   0.73M output and thinking): the Gemini models' week went from 100% to 96% left and the
#   five-hour session from 99% to 90%. So a week holds some USD 560 of list price and one
#   session some USD 230 of it, two fifths of the week. USD 46.15 of plan for USD 560 of tokens
#   is 0.08, the Codex plan's figure. The first 24 entries alone had read 0.3: the meter moves in
#   whole points and late, so nothing under a hundred calls says anything.
#
# All three measured again on 2026-12-25, over two months of stored calls beside the readings
# the plan commands kept of each account's meter: Claude at most 0.03, Codex about 0.06, Google
# about 0.03 (its Ultra plan; the plan since the end of December has not been measured). The
# figures above came from a few hundred calls and a meter that moves in whole points. What was
# stored at 0.05, 0.08 and 0.08 until then was recalculated once (migration 0100). A figure
# changed here needs such a migration too, or the old costs and the new cannot be added up.
PLAN_SHARE_OF_LIST = {
    "codex": Decimal("0.06"),
    "claude-code": Decimal("0.03"),
    "antigravity": Decimal("0.03"),
}


# An account whose name starts so is an API key the owner added (spending/api_keys.py): its
# calls are billed at list price, not drawn from a plan's allowance.
KEY_ACCOUNT_PREFIX = "key-"


def plan_week_usd(provider: str, account: str) -> Decimal | None:
    """Current weekly allocation for the worker account that served the call."""
    if account.startswith(KEY_ACCOUNT_PREFIX):
        return None
    month = ACCOUNT_PLAN_MONTH_USD.get((provider, account))
    if month is not None:
        return month * 12 / 52
    return PLAN_WEEK_USD.get(provider)


def has_price(model: str) -> bool:
    return model in LIST_PRICES


def seat_prices(provider: str, model: str) -> dict[str, str]:
    """A seat's price table per million tokens, for stages that price a call from one.

    An API seat's is the list price; a plan seat's is the list price times the plan's share.
    """

    share = PLAN_SHARE_OF_LIST.get(provider, Decimal(1))
    fresh, cached, output = (Decimal(price) * share for price in LIST_PRICES[model])
    return {"input": str(fresh), "cached_input": str(cached), "output": str(output)}


def list_cost(
    model: str, *, input_tokens: int, cached_input_tokens: int, output_tokens: int
) -> Decimal:
    """The tokens at the provider's list price."""

    fresh, cached, output = (Decimal(price) for price in LIST_PRICES[model])
    return (
        Decimal(max(0, input_tokens - cached_input_tokens)) * fresh
        + Decimal(cached_input_tokens) * cached
        + Decimal(output_tokens) * output
    ) / MILLION


def call_cost(
    provider: str, model: str, *, input_tokens: int, cached_input_tokens: int, output_tokens: int
) -> Decimal:
    """What the call cost the owner: the list price, or the share of the plan it used up."""

    cost = list_cost(
        model,
        input_tokens=input_tokens,
        cached_input_tokens=cached_input_tokens,
        output_tokens=output_tokens,
    )
    return (cost * PLAN_SHARE_OF_LIST.get(provider, Decimal(1))).quantize(Decimal("0.000001"))


# Where a response says what its tokens come to at list price, for a call that went out on an
# API key through a CLI that names no price of its own (the Codex CLI).
LIST_COST = "list_cost_usd"


def plan_priced(response: dict, computed: Decimal) -> Decimal:
    """A call's cost from the CLI's own price of it, where the CLI gives one.

    The Claude Code CLI prices every call at list. The price table above cannot reproduce
    that figure: what the CLI writes to its prompt cache is charged above the input price, and
    on 102 audit calls the table came to USD 8.76 where the CLI said USD 12.40. A call that
    carries the CLI's figure costs that figure times the plan's share; any other keeps the
    cost computed from its tokens.

    A call that went out on an API key (an account ``key-…``) cost its list price whichever
    step made it: the CLI's figure for Claude, the provider's count of the tokens at list
    (``LIST_COST``) for Codex. Every step prices a call through here, so none of them has to
    know which account answered.
    """

    on_key = str(response.get("plan_account") or "").startswith(KEY_ACCOUNT_PREFIX)
    listed = (response.get("claude_code") or {}).get("api_equivalent_cost_usd")
    if listed is None and on_key:
        listed = response.get(LIST_COST)
    if listed is None:
        return computed
    if on_key:
        # the call went out on an API key: the list price is what it cost
        return Decimal(str(listed)).quantize(Decimal("0.000001"))
    return (Decimal(str(listed)) * PLAN_SHARE_OF_LIST["claude-code"]).quantize(Decimal("0.000001"))
