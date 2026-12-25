"""Background jobs that write an adapted edition and check it."""

from __future__ import annotations

from celery import shared_task

from almonium_studio.catalog.tasks import analyze_edition_lexicon, split_edition_sentences


@shared_task(name="almonium_studio.catalog.tasks.adapt_book", bind=True, acks_late=True)
def adapt_book(self, run_id: str) -> None:
    from almonium_studio.jobs.watch import watched
    from almonium_studio.levels.book_adaptation import run_book

    # a batch of windows on a plan can run for an hour between saves; the run says it lives,
    # and is started again if its worker stops (jobs/watch.py)
    with watched(self, [run_id], run_id) as ours:
        if ours:
            run_book(run_id)


@shared_task(name="almonium_studio.catalog.tasks.enrich_adapted_book", acks_late=True)
def enrich_adapted_book(edition_id: str) -> None:
    from almonium_studio.difficulty.chapter_analysis import queue_analysis

    split_edition_sentences(edition_id)
    analyze_edition_lexicon(edition_id)
    queue_analysis(edition_id)


@shared_task(name="almonium_studio.catalog.tasks.adapt_chapter_pilot", bind=True, acks_late=True)
def adapt_chapter_pilot(self, run_id: str) -> None:
    from almonium_studio.jobs.watch import watched
    from almonium_studio.levels.adaptation import run_pilot
    from almonium_studio.levels.adaptation_floor import judge_standalone_pilot

    with watched(self, [run_id], run_id) as ours:
        if not ours:
            return
        run_pilot(run_id)
        # A staff pilot is evidence only once it is judged blind and audited.
        judge_standalone_pilot(run_id)


@shared_task(name="almonium_studio.catalog.tasks.modernisation_advice", bind=True, acks_late=True)
def modernisation_advice(self, run_id: str) -> None:
    from almonium_studio.jobs.watch import watched
    from almonium_studio.levels.modernisation import run_advice

    with watched(self, [run_id], run_id) as ours:
        if ours:
            run_advice(run_id)


@shared_task(name="almonium_studio.catalog.tasks.run_floor_probe", bind=True, acks_late=True)
def run_floor_probe(self, run_id: str) -> None:
    from almonium_studio.jobs.watch import watched
    from almonium_studio.levels.adaptation_floor import run_probe

    # a chapter written, judged and audited is several long calls; the probe says it lives,
    # so that silence means its worker stopped, and it is started again (jobs/watch.py)
    with watched(self, [run_id], run_id) as ours:
        if ours:
            run_probe(run_id)


@shared_task(name="almonium_studio.catalog.tasks.audit_edition_fidelity", bind=True, acks_late=True)
def audit_edition_fidelity(self, run_id: str) -> None:
    from almonium_studio.jobs.watch import watched
    from almonium_studio.levels.fidelity_audit import run_edition_audit

    # two auditors over one long chapter are silent for longer than production.STALL; a run
    # taken for dead was queued a second time beside the first and paid twice. The check says
    # it lives, and is started again if its worker stops (jobs/watch.py): on 25 December 2026
    # six checks a release stopped stood "running" until they were started by hand
    with watched(self, [run_id], run_id) as ours:
        if ours:
            run_edition_audit(run_id)


@shared_task(name="almonium_studio.catalog.tasks.reassess_applied_pilot", acks_late=True)
def reassess_applied_pilot(edition_id: str) -> None:
    from almonium_studio.difficulty.chapter_analysis import queue_analysis

    queue_analysis(edition_id)
