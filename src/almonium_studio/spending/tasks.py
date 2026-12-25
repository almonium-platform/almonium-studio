"""Background jobs for calls made for work outside, and the daily reading of the ledger."""

from __future__ import annotations

from celery import shared_task


@shared_task(name="almonium_studio.catalog.tasks.answer_outside_request", bind=True, acks_late=True)
def answer_outside_request(self, request_id):
    """One model request from outside the processor (a writer's word), on a plan worker."""

    from almonium_studio.spending import outside_calls

    outside_calls.answer_queued(request_id, (self.request.timelimit or (None, None))[0])


@shared_task(name="almonium_studio.catalog.tasks.run_spend_guard")
def run_spend_guard() -> None:
    """Read the ledger for money paid twice and keep the report (spending/spend_guard.py)."""

    from almonium_studio.spending.spend_guard import record_report

    record_report()
