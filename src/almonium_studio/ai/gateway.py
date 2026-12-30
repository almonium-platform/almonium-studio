"""The one way into a model: which provider runs a step's model here, and the caller for it.

Every step names its model in a setting, written one of two ways:

    terra                      the model alone: on the owner's plan that serves it, where this
    terra:high                 environment has that plan, else on the metered API
    openai:terra               a seat (ai/seats.py): the provider is named and always used
    codex:astra:medium

A model is written as its line (astra, sol, terra, luna, opus, sonnet, fable), and
``ai/models.py`` says which model that is today; a version is spelled out nowhere else.

Who pays for a call is not the seat's to say. A plan's CLI makes the call on one of the plan's
accounts or on an API key the owner added, and ``ai/switch.py`` says which for each kind of
job: ``provider`` is told the job and takes its accounts from the switch at every call.

Which plans an environment has is ``AI_PLANS``: the owner's machine names codex and
claude-code, whose CLIs are signed in there; a deployed environment names none, so every bare
model runs on the API there exactly as before. A plan is a flat fee, its calls a small share of
the API's price, so a bare model goes to a plan whenever one serves it. A plan has no Batch
service: a step that batches on the API makes the same requests one by one on a plan.

Nothing outside this package builds a provider; every call comes through ``provider`` (or
``batch`` for the Batch service's own operations), so moving a step to another provider is a
setting, never code. ``tests/test_gateway.py`` holds that line.
"""

from __future__ import annotations

from almonium_studio.ai.models import current
from almonium_studio.ai.pricing import has_price
from almonium_studio.ai.seats import EFFORTS, PROVIDERS, Seat, parse_seat

# Which plan serves a vendor's models: the Codex CLI runs OpenAI's, Claude Code Anthropic's,
# the Antigravity CLI Google's. A bare Gemini model with no such plan here has no API to fall
# back on: ``unavailable`` says so before anything is asked.
_PLAN_BY_PREFIX = (("gpt-", "codex"), ("claude-", "claude-code"), ("gemini-", "antigravity"))


def plan_for(model: str) -> str | None:
    """The plan whose CLI serves this model, if any does."""

    return next((plan for prefix, plan in _PLAN_BY_PREFIX if model.startswith(prefix)), None)


def plans_here(plans: str | None = None) -> set[str]:
    """The plans this environment can call (``AI_PLANS``)."""

    if plans is None:
        from django.conf import settings

        plans = settings.AI_PLANS
    return {plan.strip() for plan in plans.split(",") if plan.strip()}


def route(setting: str, *, plans: str | None = None) -> Seat:
    """Who runs a step here: a seat as written, or a bare model on a plan that serves it.

    ``plans`` is ``AI_PLANS`` as written, for callers (the settings module) that run before
    Django's settings exist.
    """

    setting = setting.strip()
    if setting.partition(":")[0] in PROVIDERS:
        return parse_seat(setting)
    model, _, effort = setting.partition(":")
    model = current(model)
    if not model:
        raise ValueError("A step names a model, or a seat <provider>:<model>[:<effort>]")
    if effort and effort not in EFFORTS:
        raise ValueError(f"A step's effort is {', '.join(EFFORTS)}, not {effort!r}")
    plan = plan_for(model)
    # a plan model must have a price, or its calls would be recorded free; an unpriced model
    # stays on the API, which reports what it cost
    if plan in plans_here(plans) and has_price(model):
        return Seat(plan, model, effort)
    if plan == "antigravity":
        # Google's models are served here by the plan alone; never sent to OpenAI's API
        return Seat(plan, model, effort)
    return Seat("openai", model, effort)


def on_plan(*settings_values: str, plans: str | None = None) -> bool:
    """Whether any of these settings (each one model or seat, or several by commas) is a plan."""

    return any(
        route(value, plans=plans).on_plan
        for setting in settings_values
        for value in setting.split(",")
        if value.strip()
    )


def unavailable(seat: Seat) -> str:
    """Why this seat cannot be called here, or "" when it can."""

    from django.conf import settings

    if seat.provider == "openai":
        return "" if settings.OPENAI_API_KEY else "Configure an OpenAI key to call the API."
    if seat.provider in plans_here():
        return ""
    return f"The {seat.provider} plan is not signed in here (AI_PLANS)."


def _open_accounts(provider: str) -> list:
    from almonium_studio.spending import plan_pause

    opened = {
        "claude-code": plan_pause.open_claude_accounts,
        "codex": plan_pause.open_codex_accounts,
    }.get(provider)
    return opened() if opened else []


def open_keys(provider: str) -> list:
    """The provider's API keys a call may use now: added, not paused, with budget left."""

    from almonium_studio.ai.pricing import KEY_ACCOUNT_PREFIX

    return [
        account
        for account in _open_accounts(provider)
        if account.name.startswith(KEY_ACCOUNT_PREFIX)
    ]


def on_keys(job: str, provider: str) -> bool:
    """Whether this job's calls to the provider are paid by an API key now: the switch sends
    the job to the API (``ai/switch.py``) and the provider has a key open."""

    from almonium_studio.ai import switch

    return switch.via(job) == switch.API and bool(open_keys(provider))


def accounts_for(job: str, provider: str):
    """The accounts a job's call tries, asked afresh for every call: the open ones as they
    stand, or the API keys alone where the switch sends the job to the API.

    A job set to the API whose provider has no key open (none added, the key paused, or its
    month's budget spent) is not left without anybody to ask: it goes on as the list stands,
    plans first, and ``switch.keys_missing`` says so on the dashboard and in the log.
    """

    def accounts():
        from almonium_studio.ai import switch

        if switch.via(job) == switch.API and (keys := open_keys(provider)):
            return keys
        return _open_accounts(provider)

    return accounts


def provider(
    seat: Seat,
    *,
    job: str,
    claude_plans: set[str] | None = None,
    subscriptions_only: bool = False,
    live_timeout: float | None = None,
    respect_meters: bool = False,
):
    """The caller for a seat. Every one answers ``respond(body)`` with a Responses-shaped body
    and checks the owner's monthly cap for its provider first (spending/budgets.py).

    ``job`` is the kind of job the call is for, by the name the ledger knows it (a
    ``ModelConfiguration``'s purpose). It has no default: the switch between a plan and the
    API is set by job, so a call that did not say what it is for could not be switched.
    """

    if subscriptions_only and seat.provider not in {"claude-code", "codex"}:
        raise ValueError("Subscription reviews require a Claude Code or Codex seat.")
    if claude_plans is not None and seat.provider != "claude-code":
        raise ValueError("A Claude plan request requires a Claude Code seat.")
    # imported here: the CLI providers read settings when they are built
    options = {}
    if live_timeout is not None or respect_meters:
        from almonium_studio.ai import tiers

        def available():
            allowed = tiers.room(seat, job)
            return [a for a in accounts_for(job, seat.provider)() if a.name in allowed]

        if live_timeout is not None:
            options = dict(timeout_seconds=live_timeout, pause=None)
    else:
        available = accounts_for(job, seat.provider)
    if seat.provider == "claude-code":
        from almonium_studio.ai.claude_code_provider import ClaudeCodeProvider
        from almonium_studio.spending.plan_pause import open_claude_accounts

        if claude_plans is not None or subscriptions_only:
            from almonium_studio.ai.pricing import KEY_ACCOUNT_PREFIX

            def subscriptions():
                return [
                    account
                    for account in open_claude_accounts()
                    if (claude_plans is None or account.name in claude_plans)
                    and not account.name.startswith(KEY_ACCOUNT_PREFIX)
                ]

            return ClaudeCodeProvider(model=seat.model, accounts=subscriptions, plan_only=True)
        return ClaudeCodeProvider(model=seat.model, accounts=available, **options)
    if seat.provider == "codex":
        from almonium_studio.ai.codex_provider import CodexProvider

        if subscriptions_only:
            from almonium_studio.ai.pricing import KEY_ACCOUNT_PREFIX

            def codex_plans():
                return [
                    a for a in _open_accounts("codex") if not a.name.startswith(KEY_ACCOUNT_PREFIX)
                ]

            return CodexProvider(accounts=codex_plans)
        return CodexProvider(accounts=available, **options)
    if seat.provider == "antigravity":
        from almonium_studio.ai.antigravity_provider import AntigravityProvider
        from almonium_studio.spending.plan_pause import open_antigravity_accounts

        return AntigravityProvider(accounts=open_antigravity_accounts)
    return batch()


def batch():
    """The API's Batch service, for what only it does: submit, retrieve, cancel, read output."""

    from almonium_studio.ai.openai_provider import OpenAIBatchProvider

    return OpenAIBatchProvider()


def batches(seat: Seat) -> bool:
    """Whether a step that can batch does so on this seat: only the API has a Batch service."""

    return seat.provider == "openai"


def prices(seat: Seat, api_table: dict[str, str] | None = None) -> dict[str, str]:
    """A seat's price per million tokens: on a plan the share of the plan the list price
    uses up; on the API the model's list price, and the step's own table only for a model
    the price list does not hold.

    The steps' tables were written for the models of 2025 and name a tier, not a model:
    until 27 December 2026 an API call was priced from them whatever model made it, so a
    title page on today's Terra would have been counted at twice its price.
    """

    from almonium_studio.ai.pricing import has_price, seat_prices

    if seat.provider == "openai" and api_table is not None and not has_price(seat.model):
        return api_table
    return seat_prices(seat.provider, seat.model)


def cost(
    seat: Seat,
    *,
    input_tokens: int,
    cached_input_tokens: int,
    output_tokens: int,
    api_table: dict[str, str] | None = None,
    batch: bool = False,
    response: dict | None = None,
):
    """What a call cost the owner: on a plan its share of the plan, the CLI's own figure where
    it gives one; on the API the model's list price (the step's table for a model the list
    does not hold), halved through Batch."""

    from decimal import Decimal

    from almonium_studio.ai.pricing import MILLION, call_cost, plan_priced

    if seat.on_plan:
        computed = call_cost(
            seat.provider,
            seat.model,
            input_tokens=input_tokens,
            cached_input_tokens=cached_input_tokens,
            output_tokens=output_tokens,
        )
        return plan_priced(response or {}, computed)
    table = prices(seat, api_table)
    standard = (
        Decimal(max(0, input_tokens - cached_input_tokens)) * Decimal(table["input"])
        + Decimal(cached_input_tokens) * Decimal(table["cached_input"])
        + Decimal(output_tokens) * Decimal(table["output"])
    ) / MILLION
    return standard * Decimal("0.5") if batch else standard


def direct_line(caller, request: dict) -> dict:
    """One Batch-shaped request answered directly, as a Batch output line.

    A call that failed is a failed line, with what it was paid for; an allowance or cap that
    refused, or a network that is down, is no answer at all and is raised, so the run holds.
    """

    from almonium_studio.ai.cli_calls import AllowanceUsedUp, NetworkDown, spent_by

    try:
        body = caller.respond(request["body"])
    except (AllowanceUsedUp, NetworkDown):
        raise
    except Exception as error:
        # a CLI call that failed after the model answered was paid for all the same
        from almonium_studio.jobs import retry

        spent = (spent_by(error) or {}).get("usage") or {}
        if not spent and retry.cause(error):
            raise NetworkDown("The provider did not answer") from error
        return {
            "custom_id": request["custom_id"],
            "response": {"status_code": 502, "body": {"error": str(error)[:500], "usage": spent}},
        }
    return {"custom_id": request["custom_id"], "response": {"status_code": 200, "body": body}}


SERVED_BY_API = "served_by_api"


class SmallCall:
    """A small step's caller: its plan, and the API when the plan has no allowance left.

    For steps of one cheap call (a book's metadata, its translated title page, advice) a
    wait for the plan's week to turn over costs more than the call. A plan that refuses
    (``AllowanceUsedUp``, the owner's cap among them) is not charged, so the same request goes
    to the API once, and the answer says so (``SERVED_BY_API``) for the step to move its run
    to the API's ledger (``api_configuration``). Long work never takes this path.
    """

    def __init__(self, seat: Seat, *, job: str):
        self.seat = seat
        self.job = job

    def respond(self, body: dict) -> dict:
        from almonium_studio.ai.cli_calls import AllowanceUsedUp

        try:
            return provider(self.seat, job=self.job).respond(body)
        except (AllowanceUsedUp, FileNotFoundError):
            # FileNotFoundError: this process has no CLI of the plan (a command run in the web
            # container, a step run in place). An import hands its metadata step to the worker
            # that holds one (sources/tasks.process_book_pipeline); this is for the rest.
            api = Seat("openai", self.seat.model, self.seat.effort)
            # the API here is OpenAI's: it has no twin of a Gemini model
            if not self.seat.on_plan or self.seat.provider != "codex" or unavailable(api):
                raise
            return {**provider(api, job=self.job).respond(body), SERVED_BY_API: True}


def api_configuration(configuration):
    """The API's twin of a plan step's model configuration, for a call the API answered."""

    from almonium_studio.catalog.models import ModelConfiguration

    if configuration.provider == "openai":
        return configuration
    twin, _ = ModelConfiguration.objects.get_or_create(
        name=f"{configuration.name}-api",
        defaults={
            "provider": "openai",
            "model": configuration.model,
            "purpose": configuration.purpose,
            # the plan's prices are not the API's; the step prices the call from its own table
            "parameters": {
                key: value
                for key, value in configuration.parameters.items()
                if key != "pricing_per_million"
            },
        },
    )
    return twin
