from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from django.db.models import Count, Q, Sum

from almonium_studio.catalog.models import AIRun

# The column's own scale, so the sum reads the same whichever database summed it.
CENTS_OF_A_CENT = Decimal("0.000001")


def ai_spend(since: datetime, until: datetime) -> dict[str, Any]:
    """What the model calls in the window cost, one line per purpose and model.

    Every run counts, whatever its status: a batch that failed after the provider
    metered it still cost what the row says. The dollars are the estimates each
    pipeline stored at the time, priced with the table it had then.
    """

    rows = (
        AIRun.objects.filter(created_at__gte=since, created_at__lt=until, imported_answer=False)
        .values("model_configuration__purpose", "model_configuration__model")
        .annotate(
            runs=Count("id"),
            input_tokens=Sum("input_tokens"),
            cached_input_tokens=Sum("cached_input_tokens"),
            output_tokens=Sum("output_tokens"),
            reasoning_tokens=Sum("reasoning_tokens"),
            estimated_cost_usd=Sum("estimated_cost_usd"),
        )
        .order_by("model_configuration__purpose", "model_configuration__model")
    )
    return {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "lines": [
            {
                "purpose": row["model_configuration__purpose"],
                "model": row["model_configuration__model"],
                "runs": row["runs"],
                "input_tokens": row["input_tokens"] or 0,
                "cached_input_tokens": row["cached_input_tokens"] or 0,
                "output_tokens": row["output_tokens"] or 0,
                "reasoning_tokens": row["reasoning_tokens"] or 0,
                "estimated_cost_usd": str(
                    (row["estimated_cost_usd"] or Decimal("0")).quantize(CENTS_OF_A_CENT)
                ),
            }
            for row in rows
        ],
    }


PURPOSE_LABELS = {
    "level_adaptation": "Level adaptation",
    "adaptation_fidelity": "Fidelity audit",
    "adaptation_difficulty": "Difficulty judge",
    "literary_translation": "Translation",
    "metadata_translation": "Title page translation",
    "alignment_adjudication": "Alignment adjudication",
    "chapter-analysis": "Chapter analysis",
    "sentence_alignment": "Sentence alignment preview",
    "sentence_adjudication": "Sentence alignment adjudication",
    "import_metadata": "Metadata detection",
    "description": "Description",
    # calls asked over the gateway's outside door: the dictionary's own work, and the covers
    "lexicon_entry": "Dictionary entry",
    "lexicon_review": "Check of a dictionary entry",
    "lexicon_review_rule": "Rule for checking entries",
    "lexicon_repair": "Repair of a dictionary entry",
    "lexicon_settle": "Doubted fact in an entry",
    "lexicon_syllables": "Syllables of an entry",
    "lexicon_translation": "Translation of an entry",
    "lexicon_translation_judge": "Check of an entry's translation",
    "lexicon_book_enrichment": "Dictionary gaps of a book",
    "lexicon_book_recheck": "Second look at a book's gaps",
    "book_senses": "Senses of a book's words",
    "book_examples": "Examples from books",
    "discover_resolution": "Sense in a sentence",
    "cover_choice": "Cover choice",
    "cover_check": "Cover check",
    "cover_queries": "Cover search",
    "publication_year": "Year of publication",
    "source_check": "Source check",
    "only_chapter": "Which chapter is given first",
    "cross_check": "Comparison with other copies",
}


def purpose_label(purpose: str) -> str:
    return PURPOSE_LABELS.get(purpose, purpose.replace("_", " ").replace("-", " ").capitalize())


def format_usd(value) -> str:
    """Dollars as an operator reads them: cents, or the fraction when there are none."""

    amount = Decimal(value or 0)
    if amount == 0:
        return "$0"
    if amount < Decimal("0.01"):
        return f"${amount.quantize(Decimal('0.0001'))}"
    return f"${amount.quantize(Decimal('0.01')):,}"


def _lines(runs) -> list[dict[str, Any]]:
    rows = (
        runs.values("model_configuration__purpose", "model_configuration__model")
        .annotate(
            calls=Count("id"),
            input_tokens=Sum("input_tokens"),
            output_tokens=Sum("output_tokens"),
            usd=Sum("estimated_cost_usd"),
        )
        .order_by("-usd", "model_configuration__purpose")
    )
    return [
        {
            "purpose": purpose_label(row["model_configuration__purpose"]),
            "model": row["model_configuration__model"],
            "calls": row["calls"],
            "input_tokens": row["input_tokens"] or 0,
            "output_tokens": row["output_tokens"] or 0,
            "usd": row["usd"] or Decimal("0"),
            "usd_label": format_usd(row["usd"]),
        }
        for row in rows
    ]


def _totals(runs) -> dict[str, Any]:
    totals = runs.aggregate(calls=Count("id"), usd=Sum("estimated_cost_usd"))
    return {
        "calls": totals["calls"],
        "usd": totals["usd"] or Decimal("0"),
        "usd_label": format_usd(totals["usd"]),
    }


def edition_spend(edition) -> dict[str, Any]:
    """Every model call billed to this edition, in this environment's ledger.

    An edition promoted from another environment was processed there; its
    calls sit in that ledger, so the figure here is what this stack paid.
    """

    runs = AIRun.objects.filter(edition=edition, imported_answer=False)
    return {**_totals(runs), "lines": _lines(runs)}


def work_spend(work) -> dict[str, Any]:
    """The work's calls across its editions, purged ones included.

    A purge keeps the ledger rows and points them at a tombstone that
    remembers the work's slug, so the money spent on a removed edition still
    counts toward the book it belonged to.
    """

    runs = AIRun.objects.filter(
        Q(edition__work=work) | Q(tombstone__work_slug=work.slug), imported_answer=False
    )
    by_edition = (
        runs.values(
            "edition_id",
            "edition__slug",
            "edition__language",
            "edition__cefr_level",
            "edition__edition_type",
            "tombstone__edition_slug",
            "tombstone__language",
        )
        .annotate(calls=Count("id"), usd=Sum("estimated_cost_usd"))
        .order_by("-usd")
    )
    return {
        **_totals(runs),
        "lines": _lines(runs),
        "editions": [
            {
                "edition_id": row["edition_id"],
                "slug": row["edition__slug"] or row["tombstone__edition_slug"],
                "language": row["edition__language"] or row["tombstone__language"],
                "cefr_level": row["edition__cefr_level"],
                "edition_type": row["edition__edition_type"],
                "removed": row["edition_id"] is None,
                "calls": row["calls"],
                "usd": row["usd"] or Decimal("0"),
                "usd_label": format_usd(row["usd"]),
            }
            for row in by_edition
        ],
    }


def spend_by_work(works) -> dict[Any, str]:
    """One label per work id for a listing, from two grouped queries."""

    return {work_id: format_usd(usd) for work_id, usd in spend_totals_by_work(works).items()}


def spend_totals_by_work(works) -> dict[Any, Decimal]:
    """What each work's model calls cost, removed editions included, by work id."""

    slugs = {work.slug: work.id for work in works}
    totals: dict[Any, Decimal] = {}
    for row in (
        AIRun.objects.filter(edition__work__in=works, imported_answer=False)
        .values("edition__work_id")
        .annotate(usd=Sum("estimated_cost_usd"))
    ):
        totals[row["edition__work_id"]] = row["usd"] or Decimal("0")
    for row in (
        AIRun.objects.filter(tombstone__work_slug__in=slugs, imported_answer=False)
        .values("tombstone__work_slug")
        .annotate(usd=Sum("estimated_cost_usd"))
    ):
        work_id = slugs[row["tombstone__work_slug"]]
        totals[work_id] = totals.get(work_id, Decimal("0")) + (row["usd"] or Decimal("0"))
    return totals


def record_failed_call(
    ai_id, error: BaseException, *, provider: str, model: str, prices: dict | None = None
) -> None:
    """Add what a failed plan call had already used to its ledger row.

    A CLI call that fails after the model answered was paid for: an answer that is not the
    JSON asked for, or breaks its schema, costs what a good one does. The wrappers hand that
    usage over with the error (``ai.cli_calls.CallFailed``); an error that carries none, a
    timeout or a refusal by the API, leaves the row as it is. ``prices`` is the stage's own
    price table per million tokens, where it has one.
    """

    from almonium_studio.ai.cli_calls import spent_by
    from almonium_studio.ai.pricing import call_cost, has_price, plan_priced

    spent = spent_by(error)
    if not spent or not AIRun.objects.filter(pk=ai_id).exists():
        return
    usage = spent.get("usage") or {}
    tokens = {
        "input_tokens": usage.get("input_tokens") or 0,
        "cached_input_tokens": (usage.get("input_tokens_details") or {}).get("cached_tokens") or 0,
        "output_tokens": usage.get("output_tokens") or 0,
    }
    if prices:
        computed = (
            Decimal(max(0, tokens["input_tokens"] - tokens["cached_input_tokens"]))
            * Decimal(prices["input"])
            + Decimal(tokens["cached_input_tokens"]) * Decimal(prices["cached_input"])
            + Decimal(tokens["output_tokens"]) * Decimal(prices["output"])
        ) / Decimal(1_000_000)
    else:
        computed = call_cost(provider, model, **tokens) if has_price(model) else Decimal("0")
    ai = AIRun.objects.get(pk=ai_id)
    ai.add_attempt_usage(
        **tokens,
        reasoning_tokens=(usage.get("output_tokens_details") or {}).get("reasoning_tokens") or 0,
        estimated_cost_usd=plan_priced(spent, computed),
    )
    ai.save(update_fields=[*AIRun.USAGE_FIELDS, "updated_at"])
