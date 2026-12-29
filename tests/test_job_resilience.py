"""Crashes between a commit and a send, and competing workers around paid work."""

from datetime import timedelta
from unittest.mock import Mock, patch
from uuid import uuid4

import pytest
from celery import Task, chain
from celery.exceptions import Ignore
from django.db import connection, transaction
from django.utils import timezone
from kombu.exceptions import OperationalError as BrokerAway

from almonium_studio.ai.protected import purchase
from almonium_studio.catalog.models import CallClaim, JobDispatch, ServiceOutage, WaitingJob
from almonium_studio.config.celery import app
from almonium_studio.jobs import circuits, delivery, outbox, retry, waiting
from almonium_studio.jobs.causes import StillRunning
from almonium_studio.sources.tasks import detect_edition_metadata as task
from almonium_studio.spending.claims import claim

pytestmark = pytest.mark.django_db


@pytest.fixture
def receipt():
    task.push_request(called_directly=False, id="first")
    try:
        job = delivery.Delivery(task, ("edition",), {})
        token = delivery.current.set(job)
        try:
            yield job
        finally:
            delivery.current.reset(token)
    finally:
        task.pop_request()


def test_rollback_cancels_the_send_and_a_missed_commit_callback_is_recovered_once(
    monkeypatch, django_capture_on_commit_callbacks
):
    sent = Mock()
    monkeypatch.setattr(app, "send_task", sent)
    with django_capture_on_commit_callbacks(execute=False) as callbacks:
        with transaction.atomic():
            outbox.enqueue(task, "discard")
            transaction.set_rollback(True)
        result = outbox.enqueue(task, "edition", then_on="live", queue="plans")
    assert len(callbacks) == 1
    assert JobDispatch.objects.get().pk == result.id
    assert outbox.relay(10) == 0
    JobDispatch.objects.update(created_at=timezone.now() - timedelta(minutes=1))
    assert waiting.send_due() == 1
    callbacks[0]()
    assert outbox.relay(10) == 0
    sent.assert_called_once_with(
        task.name, args=["edition"], kwargs={"then_on": "live"}, queue="plans", task_id=result.id
    )


def test_failed_commit_send_keeps_its_id_and_the_rest_of_a_chain(
    monkeypatch, django_capture_on_commit_callbacks
):
    sender = Mock(side_effect=BrokerAway())
    monkeypatch.setattr(app.conf, "task_always_eager", False)
    monkeypatch.setattr(Task, "apply_async", sender)
    with django_capture_on_commit_callbacks(execute=True):
        chain(task.si("a"), task.si("b")).apply_async()
        sender.assert_not_called()
    row = JobDispatch.objects.get()
    assert sender.call_args.kwargs["task_id"] == row.pk
    assert row.arguments == ["a"] and row.options["chain"][0]["args"] == ["b"]
    assert not WaitingJob.objects.exists()


def test_losing_a_lease_stops_writes_renewal_and_chain_progress(receipt, monkeypatch):
    WaitingJob.objects.update(due_at=timezone.now() - timedelta(seconds=1))
    assert not receipt.renew()
    with pytest.raises(delivery.LeaseLost), connection.execute_wrapper(receipt.guard_writes):
        outbox.enqueue(task, "stale")
    with pytest.raises(delivery.LeaseLost):
        receipt.checkpoint(done=True)
    monkeypatch.setattr(task, "run", lambda: None)
    with pytest.raises(Ignore):
        receipt.execute(task, (), {})
    assert WaitingJob.objects.count() == 1 and not JobDispatch.objects.exists()


def test_second_task_id_cannot_take_over_a_live_run(receipt):
    run_id = uuid4()
    receipt.watching(run_id)
    task.push_request(called_directly=False, id="second")
    try:
        duplicate = delivery.Delivery(task, (), {})
        with pytest.raises(StillRunning):
            duplicate.watching(run_id)
    finally:
        task.pop_request()
    assert receipt.renew()


def test_outages_share_a_cooldown_and_only_one_probe_can_pass(receipt):
    for _ in range(3):
        with pytest.raises(TimeoutError), circuits.call("dictionary"):
            raise TimeoutError()
    with pytest.raises(circuits.CircuitOpen) as blocked, circuits.call("dictionary"):
        pytest.fail("the service is down")
    assert blocked.value.retry_after >= 59
    with circuits.call("catalogue"):
        pass
    ServiceOutage.objects.update(retry_at=timezone.now())
    with circuits.call("dictionary"):
        assert ServiceOutage.objects.get().probe is not None
        with pytest.raises(circuits.CircuitOpen), circuits.call("dictionary"):
            pytest.fail("another worker already has the probe")
    assert not ServiceOutage.objects.exists()


def test_failed_probe_backs_off_and_a_permanent_rejection_frees_the_service(receipt):
    now = timezone.now()
    row = ServiceOutage.objects.create(service="catalogue", retry_at=now, failed_at=now, failures=3)
    with pytest.raises(ConnectionError), circuits.call(row.pk):
        raise ConnectionError()
    row.refresh_from_db()
    assert row.retry_at >= now + timedelta(seconds=120) and row.probe is None
    ServiceOutage.objects.update(retry_at=now)
    with pytest.raises(ValueError), circuits.call(row.pk):
        raise ValueError("invalid request")
    assert not ServiceOutage.objects.exists()


def test_wrapped_circuit_wait_retains_service_and_minimum_delay(receipt, monkeypatch):
    until = timezone.now() + timedelta(minutes=4)

    def work():
        raise ValueError("wrapped") from circuits.CircuitOpen("catalogue", until)

    monkeypatch.setattr(task, "run", work)
    with pytest.raises(Ignore):
        receipt.execute(task, (), {})
    note = WaitingJob.objects.get()
    assert note.reason == "circuit" and note.service == "catalogue" and note.due_at >= until


def test_claim_expiry_allows_takeover_without_the_old_owner_deleting_it():
    with pytest.raises(delivery.LeaseLost), claim("digest") as first:
        assert first
        with claim("digest") as second:
            assert not second
        CallClaim.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        replacement = uuid4()
        from almonium_studio.spending.claims import _take

        assert _take("digest", replacement)
    assert CallClaim.objects.get().owner == replacement


def test_direct_provider_defers_an_identical_purchase_without_storing_its_body(receipt):
    class Provider:
        name = "fake"

        @purchase
        def respond(self, body):
            assert "private" not in str(CallClaim.objects.values().get())
            with pytest.raises(delivery.Pause) as wait:
                self.respond(dict(reversed(list(body.items()))))
            assert wait.value.reason == "paid_call"
            return "saved"

    assert Provider().respond({"input": "private", "model": "first"}) == "saved"
    assert not CallClaim.objects.exists()


def test_jitter_is_bounded_even_at_the_ceiling(monkeypatch):
    import random

    monkeypatch.setattr(random, "randint", lambda low, high: low)
    assert retry.spread(30) == 22 and retry.spread(900) == 675
    monkeypatch.setattr(random, "randint", lambda low, high: high)
    assert retry.spread(30) == 37 and retry.spread(900) == 900


def test_wrapped_http_retry_after_is_a_floor_even_with_jitter():
    from urllib.error import HTTPError

    error = RuntimeError("adapter")
    error.__cause__ = HTTPError("https://example.test", 429, "wait", {"Retry-After": "75"}, None)
    _, minimum, _ = retry.details(error)
    assert minimum == 75
    assert 75 <= retry.spread(30, minimum=minimum) <= 94


@pytest.mark.django_db(transaction=True)
def test_another_connection_sees_the_claim_and_the_worker_context(receipt):
    from concurrent.futures import ThreadPoolExecutor

    @delivery.worker_thread
    def try_again():
        assert delivery.current.get() is receipt
        with claim("same") as acquired:
            return acquired

    with ThreadPoolExecutor(max_workers=1) as pool:
        with claim("same") as acquired:
            assert acquired
            assert not pool.submit(try_again).result(timeout=10)
        assert pool.submit(try_again).result(timeout=10)


def test_timed_holds_and_polling_are_separate_from_scheduled_work(receipt):
    from almonium_studio.jobs.queues import queues

    with pytest.raises(delivery.Pause) as held:
        waiting.hold(task, ["edition"], plan="", seconds=80)
    assert held.value.reason == "allowance"
    with pytest.raises(delivery.Pause) as poll:
        waiting.run_again(task, ["edition"], seconds=30)
    receipt.defer(poll.value.seconds, tries=poll.value.tries, reason=poll.value.reason)
    assert queues()["health"]["Retrying"] == 1


def test_paid_reply_survives_worker_loss_until_the_replacement_finishes(receipt):
    from almonium_studio.catalog.models import PurchaseReceipt, UncertainRetry

    class Provider:
        name = "test"
        calls = 0

        @purchase
        def respond(self, body):
            self.calls += 1
            assert PurchaseReceipt.objects.get().answer is None
            return {"answer": "paid"}

    provider = Provider()
    assert provider.respond({"input": "secret"}) == {"answer": "paid"}
    saved = PurchaseReceipt.objects.get()
    assert "secret" not in str(vars(saved))
    # Simulate the clock removing the first worker's receipt before redelivery.
    receipt.owned.delete()
    next_worker = delivery.Delivery(task, ("edition",), {})
    with pytest.raises(Ignore):
        receipt.finish()

    def resume():
        return provider.respond({"input": "secret"})

    with patch.object(task, "run", resume):
        assert next_worker.execute(task, (), {}) == {"answer": "paid"}
    assert provider.calls == 1
    assert not PurchaseReceipt.objects.exists() and not UncertainRetry.objects.exists()


def test_missing_reply_retries_automatically_and_reports_risk_separately(receipt):
    from almonium_studio.catalog.models import PurchaseReceipt, UncertainRetry
    from almonium_studio.spending.spend_guard import guard_report, record_report, summary_line

    class Provider:
        name = "test"
        calls = 0

        @purchase
        def respond(self, body):
            self.calls += 1
            if self.calls == 1:
                raise SystemExit
            return {"id": "replacement"}

    provider = Provider()
    with pytest.raises(SystemExit):
        provider.respond({"input": "private"})
    old = PurchaseReceipt.objects.get()
    assert old.answer is None and not UncertainRetry.objects.exists()
    assert provider.respond({"input": "private"}) == {"id": "replacement"}
    assert provider.respond({"input": "private"}) == {"id": "replacement"}
    assert provider.calls == 2
    assert PurchaseReceipt.objects.get().attempt != old.attempt
    from almonium_studio.spending import receipts

    with pytest.raises(delivery.LeaseLost):
        receipts._save(old, {"id": "late"})
    assert PurchaseReceipt.objects.get().answer["id"] == "replacement"
    receipt.finish()
    report = guard_report()
    assert report["uncertain_retries"] == 1 and report["new_duplicate_calls"] == 0
    kept = record_report(report)
    assert kept.clean and "1 call retried with the earlier charge unknown" in summary_line(kept)


def test_separate_readings_of_the_same_prompt_remain_distinct(receipt):
    from almonium_studio.ai.protected import reading

    class Provider:
        name = "test"
        count = 0

        @purchase
        def respond(self, body):
            self.count += 1
            return {"number": self.count}

    provider = Provider()
    for number in (1, 2, 3, 1):
        with reading(str(number)):
            assert provider.respond({"input": "same"}) == {"number": number}
    assert provider.count == 3


def test_circuit_and_budget_refusals_do_not_create_a_possible_second_charge(receipt):
    from almonium_studio.ai.cli_calls import BudgetReached
    from almonium_studio.catalog.models import PurchaseReceipt, UncertainRetry

    class Provider:
        name = "test"

        @purchase
        def respond(self, body):
            raise BudgetReached("cap")

    with pytest.raises(BudgetReached):
        Provider().respond({})
    now = timezone.now()
    ServiceOutage.objects.create(
        service="test", failed_at=now, retry_at=now + timedelta(minutes=2), failures=3
    )
    with pytest.raises(circuits.CircuitOpen):
        Provider().respond({})
    assert not PurchaseReceipt.objects.exists() and not UncertainRetry.objects.exists()


def test_purchases_cannot_be_erased_by_a_callers_rollback(receipt):
    class Provider:
        name = "test"

        @purchase
        def respond(self, body):
            pytest.fail("must commit the receipt before asking")

    with transaction.atomic(), pytest.raises(RuntimeError, match="durable"):
        Provider().respond({})


@pytest.mark.parametrize("match", [True, False])
def test_lost_batch_confirmation_looks_up_the_original_before_creating_again(receipt, match):
    from types import SimpleNamespace

    from almonium_studio.ai.openai_provider import OpenAIBatchProvider
    from almonium_studio.catalog.models import PurchaseReceipt, UncertainRetry

    provider = OpenAIBatchProvider.__new__(OpenAIBatchProvider)
    provider.client = Mock()
    client = provider.client
    client.files.create.return_value.id = "file"
    client.files.retrieve.return_value.status = "processed"
    create = client.with_options.return_value.batches.create
    second = SimpleNamespace(id="second", input_file_id="file", status="validating")
    create.side_effect = [TimeoutError(), second]
    requests = [{"custom_id": "first", "body": {"input": "chapter"}}]
    with pytest.raises(TimeoutError):
        provider.submit(requests, metadata={"purpose": "test"})
    original = create.call_args.kwargs["metadata"]
    assert original["studio_attempt"] == str(PurchaseReceipt.objects.get().attempt)
    assert original["purpose"] == "test"
    remote = SimpleNamespace(
        id="batch",
        input_file_id="file",
        status="running",
        metadata=original if match else {"studio_attempt": "unrelated"},
    )
    client.batches.list.side_effect = [TimeoutError(), SimpleNamespace(data=[remote])]
    with pytest.raises(TimeoutError):
        provider.submit(requests, metadata={})
    assert create.call_count == 1
    result = provider.submit(requests, metadata={})
    assert result.id == ("batch" if match else "second")
    assert provider.submit(requests, metadata={}).id == result.id
    assert create.call_count == (1 if match else 2)
    assert UncertainRetry.objects.count() == (0 if match else 1)
