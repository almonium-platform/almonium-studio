"""Finish only what is started: the dashboard's setting that begins no new work.

While it is on, the factory starts no book, no production is queued from nothing (by hand, by
the factory, or for a book a reader opened), and a production under way does not begin a level
or a language that no production of its source has begun. What is begun is finished: the step a
production is on, the levels and languages held or stopped part way (a failed edition is work
started), and held productions started again with what they carry.

Something counts as begun for a source when any of its productions has an outcome for it other
than "not attempted", has started one of its paid steps (``starts``), or has an edition for it,
or when an edition of it exists already (a level of the source's own language, or a translation).
"""

from __future__ import annotations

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
    if outcome not in (None, NOT_ATTEMPTED, NOT_STARTED):
        return True
    if target in (state.get("editions") or {}):
        return True
    return any(_step_target(key) == target for key in (state.get("starts") or {}))


def begun(run: PipelineRun, state: dict, target: str, *, is_level: bool) -> bool:
    """Whether any production of this run's source has begun ``target`` (see the module)."""

    if _begun_in(state, target):
        return True
    source = run.edition
    editions = Edition.objects.filter(source_edition=source)
    if is_level:
        if editions.filter(language=source.language, cefr_level=target).exists():
            return True
    elif editions.filter(language=target).exists():
        return True
    earlier = PipelineRun.objects.filter(
        edition=source, processor_version=run.processor_version
    ).exclude(pk=run.pk)
    return any(_begun_in(other.summary or {}, target) for other in earlier.only("summary"))
