"""Finish only what is started: the dashboard's setting that begins no new work.

While it is on, the factory starts no book, no production is queued from nothing (by hand, by
the factory, or for a book a reader opened), and a production under way does not begin a level
or a language that no production of its source has begun. What is begun is finished: the step a
production is on, the levels and languages held or stopped part way (a failed edition is work
started), and held productions started again with what they carry.

A level probe and the full adaptation are separate jobs. A probe can finish and keep its
verdict without starting a book. Only a full book job can resume writing the book.

A target counts as begun for a source when any of its productions has an outcome for it other
than "not attempted" or "not started", has an active paid step, has an edition for it,
or when an edition of it exists already (a level of the source's own language, or a translation).
"""

from __future__ import annotations

from django.db.models import Q

from almonium_studio.catalog.models import Edition, FactorySwitch, PipelineRun

# the outcome a level gets when the one above it was held: nothing of it was done
NOT_ATTEMPTED = "not attempted"
NOT_STARTED = "not started"


def only_started() -> bool:
    return FactorySwitch.objects.filter(pk=1, only_started=True).exists()


def set_only_started(on: bool, *, by: str = "") -> None:
    FactorySwitch.objects.update_or_create(
        pk=1, defaults={"only_started": on, "only_started_by": by[:150]}
    )


def _step_target(key: str) -> str | None:
    """The level or language a start counter is for: ``probe B2``, ``translation fr``,
    ``levels B1 after 3 changes``, ``error:fr:review``; ``None`` for a shared step."""

    if key.startswith("error:"):
        return key.split(":")[1]
    words = key.split()
    if len(words) >= 2 and words[0] in (
        "probe",
        "book",
        "levels",
        "audit",
        "translation",
        "review",
    ):
        return words[1]
    return None


def _begun_in(state: dict, target: str) -> bool:
    outcome = ((state.get("outcomes") or {}).get(target) or {}).get("outcome")
    if outcome == NOT_STARTED:
        # A completed probe can have a start counter even though the book never began.
        return False
    if outcome not in (None, NOT_ATTEMPTED):
        return True
    if target in (state.get("editions") or {}):
        return True
    return any(_step_target(key) == target for key in (state.get("starts") or {}))


def writing_begun(source: Edition, level: str, *, sample: bool = False) -> bool:
    """Look for the full book job, including a prior attempt without an assessed level.

    With ``sample``, for the job that writes its first chapter alone: neither begins the other.
    """
    return source.derived_editions.filter(
        Q(sample=True) if sample else ~Q(sample=True),
        edition_type=Edition.EditionType.ADAPTATION,
        withdrawal_requested_at__isnull=True,
        pipeline_runs__stage=PipelineRun.Stage.ADAPT,
        pipeline_runs__summary__target_level=level,
        pipeline_runs__summary__has_key="plan",
    ).exists()


def begun(run: PipelineRun, state: dict, target: str, *, is_level: bool) -> bool:
    """Whether any production of this run's source has begun ``target`` (see the module)."""

    if _begun_in(state, target):
        return True
    source = run.edition
    editions = Edition.objects.filter(source_edition=source)
    sample = bool(state.get("sample"))
    if is_level:
        made = editions.filter(language=source.language, cefr_level=target)
        if (
            writing_begun(source, target, sample=sample)
            or made.filter(Q(sample=True) if sample else ~Q(sample=True)).exists()
        ):
            return True
    elif editions.filter(language=target).exists():
        return True
    earlier = PipelineRun.objects.filter(
        edition=source, processor_version=run.processor_version
    ).exclude(pk=run.pk)
    return any(
        _begun_in(other.summary or {}, target)
        for other in earlier.only("summary")
        # a first chapter begun is not the book begun, nor the other way round
        if not is_level or bool((other.summary or {}).get("sample")) == sample
    )
