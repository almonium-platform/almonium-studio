"""Costs of plan calls recalculated at the shares measured on 25 December 2026.

A call on a flat-rate plan is stored at its list price times the plan's share
(``ai/pricing.py``, ``PLAN_SHARE_OF_LIST``). The shares had been 0.05 for Claude and 0.08 for
Codex and Google since October, and every stored cost was made with them; the plans' own meters
over two months of calls give 0.03, 0.06 and 0.03. A migration runs once on each database, so no
cost is corrected twice. Calls on an API key are billed at list price and stay as they are.

The totals a job wrote down for its page (an audit's, a probe's, a pilot's) are corrected by
what its own calls were, or by the two plans' average where the calls belong to other jobs. The
readings inside an assessment keep the figure they were written with; no page shows it.
"""

from django.db import migrations
from django.db.models import F

NEW_OVER_OLD = {"claude-code": "0.6", "codex": "0.75", "antigravity": "0.375"}
BOTH_JUDGES = "0.675"
JOB_TOTALS = (
    "{cost_usd}",
    "{review,cost_usd}",
    "{difficulty_check,cost_usd}",
    "{fidelity_audit,cost_usd}",
)


def correct(apps, schema_editor):
    from decimal import Decimal

    AIRun = apps.get_model("catalog", "AIRun")
    Configuration = apps.get_model("catalog", "ModelConfiguration")
    for provider, factor in NEW_OVER_OLD.items():
        AIRun.objects.filter(
            model_configuration__in=list(
                Configuration.objects.filter(provider=provider).values_list("pk", flat=True)
            ),
            estimated_cost_usd__gt=0,
        ).exclude(plan_account__startswith="key-").update(
            estimated_cost_usd=F("estimated_cost_usd") * Decimal(factor)
        )
    if schema_editor.connection.vendor == "postgresql":
        _job_totals(apps, schema_editor)


def _job_totals(apps, schema_editor):
    names = {
        "job": apps.get_model("catalog", "PipelineRun")._meta.db_table,
        "call": apps.get_model("catalog", "AIRun")._meta.db_table,
        "configuration": apps.get_model("catalog", "ModelConfiguration")._meta.db_table,
    }
    was = " ".join(f"WHEN '{plan}' THEN {factor}" for plan, factor in NEW_OVER_OLD.items())
    for path in JOB_TOTALS:
        schema_editor.execute(
            f"""
            WITH counted AS (
                SELECT job.id, job.summary #>> '{path}' AS usd, calls.factor, calls.metered
                FROM {names["job"]} job
                LEFT JOIN LATERAL (
                    SELECT
                        SUM(call.estimated_cost_usd) / NULLIF(SUM(
                            call.estimated_cost_usd
                            / CASE configuration.provider {was} ELSE 1 END
                        ), 0) AS factor,
                        BOOL_OR(configuration.provider = 'openai') AS metered
                    FROM {names["call"]} call
                    JOIN {names["configuration"]} configuration
                        ON configuration.id = call.model_configuration_id
                    WHERE call.pipeline_run_id = job.id
                ) calls ON TRUE
                WHERE job.stage = 'adapt' AND job.summary #>> '{path}' <> ''
            )
            UPDATE {names["job"]} job
            SET summary = jsonb_set(
                job.summary,
                '{path}',
                to_jsonb(ROUND(
                    counted.usd::numeric * COALESCE(counted.factor, {BOTH_JUDGES}), 6
                )::text)
            )
            FROM counted
            WHERE counted.id = job.id AND counted.metered IS NOT TRUE
            """
        )


class Migration(migrations.Migration):
    dependencies = [("catalog", "0099_chapter_found_title")]
    operations = [migrations.RunPython(correct, migrations.RunPython.noop, elidable=True)]
