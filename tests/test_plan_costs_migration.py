from __future__ import annotations

import importlib
from decimal import Decimal
from types import SimpleNamespace

import pytest
from django.apps import apps

from almonium_studio.ai.pricing import PLAN_SHARE_OF_LIST
from almonium_studio.catalog.models import AIRun, ModelConfiguration, PromptTemplate

pytestmark = pytest.mark.django_db

migration = importlib.import_module(
    "almonium_studio.catalog.migrations.0100_plan_costs_at_measured_shares"
)


def _call(provider, usd, account=""):
    configuration, _ = ModelConfiguration.objects.get_or_create(
        name=provider, defaults={"provider": provider, "model": "m", "purpose": "p"}
    )
    prompt, _ = PromptTemplate.objects.get_or_create(name="p", version=1)
    return AIRun.objects.create(
        model_configuration=configuration,
        prompt_template=prompt,
        estimated_cost_usd=usd,
        plan_account=account,
    )


def test_stored_plan_costs_move_to_the_measured_shares_and_billed_ones_stay():
    old = {"claude-code": Decimal("0.05"), "codex": Decimal("0.08"), "antigravity": Decimal("0.08")}
    # each call was ten dollars at list price
    plans = {provider: _call(provider, 10 * share) for provider, share in old.items()}
    billed = [_call("openai", Decimal("1.5")), _call("claude-code", Decimal("10"), "key-owner")]
    unknown = _call("codex", None)

    migration.correct(apps, SimpleNamespace(connection=SimpleNamespace(vendor="sqlite")))

    for provider, call in plans.items():
        call.refresh_from_db()
        assert call.estimated_cost_usd == 10 * PLAN_SHARE_OF_LIST[provider]
    for call, usd in zip([*billed, unknown], [Decimal("1.5"), Decimal("10"), None], strict=True):
        call.refresh_from_db()
        assert call.estimated_cost_usd == usd
