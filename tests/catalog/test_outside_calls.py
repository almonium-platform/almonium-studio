"""A call made for work outside the processor: through the gateway, bought once, recorded."""

from __future__ import annotations

import io
import json
from decimal import Decimal

import pytest
from django.core.management import call_command

from almonium_studio.ai.cli_calls import AllowanceUsedUp, CallFailed
from almonium_studio.catalog.models import AIRun, ProviderBudget
from almonium_studio.spending import budgets, outside_calls

pytestmark = pytest.mark.django_db(transaction=True)

SCHEMA = {
    "type": "object",
    "required": ["rulings"],
    "additionalProperties": False,
    "properties": {"rulings": {"type": "array"}},
}
REQUEST = {
    "seat": "antigravity:gemini-4-carbon:medium",
    "purpose": "lexicon_review_rule",
    "caller": "review_v4",
    "input": "The entry and its findings.",
    "schema": SCHEMA,
}
USAGE = {
    "input_tokens": 10_000,
    "output_tokens": 2_000,
    "input_tokens_details": {"cached_tokens": 4_000},
    "output_tokens_details": {"reasoning_tokens": 1_500},
}


@pytest.fixture(autouse=True)
def plans(settings):
    settings.AI_PLANS = "codex,claude-code,antigravity"


class Fake:
    def __init__(self, *, error=None):
        self.bodies, self.error = [], error

    def respond(self, body):
        self.bodies.append(body)
        if self.error:
            raise self.error
        return {
            "id": "call-1",
            "status": "completed",
            "plan_account": "antigravity-cli",
            "output": [{"content": [{"type": "output_text", "text": '{"rulings": []}'}]}],
            "usage": USAGE,
        }


def test_a_request_is_asked_on_its_seat_and_recorded_in_the_ledger():
    fake = Fake()

    said = outside_calls.ask(REQUEST, provider=fake)

    assert said["status"] == "completed" and json.loads(said["text"]) == {"rulings": []}
    assert not said["cached"] and said["plan_account"] == "antigravity-cli"
    body = fake.bodies[0]
    assert body["model"] == "gemini-4-carbon" and body["reasoning"] == {"effort": "medium"}
    assert body["text"]["format"]["schema"] == SCHEMA and "tools" not in body
    run = AIRun.objects.get()
    assert run.status == AIRun.Status.SUCCEEDED and run.edition is None
    assert run.model_configuration.provider == "antigravity"
    assert run.model_configuration.purpose == "lexicon_review_rule"
    assert (run.input_tokens, run.cached_input_tokens, run.output_tokens) == (10_000, 4_000, 2_000)
    assert run.estimated_cost_usd > 0 and said["cost_usd"] == float(run.estimated_cost_usd)
    # the caller keeps its request; the ledger keeps the answer and what the request weighed
    assert "input" not in run.request_payload and run.request_payload["caller"] == "review_v4"
    # the plan's month counts it, so the owner's cap holds the dictionary as it holds a book
    assert budgets.spent("antigravity") == run.estimated_cost_usd


def test_the_same_request_is_bought_once_whatever_it_is_called():
    fake = Fake()
    outside_calls.ask(REQUEST, provider=fake)

    again = outside_calls.ask(
        {**REQUEST, "purpose": "another_label", "caller": "someone"}, provider=fake
    )

    assert (
        again["cached"] and again["cost_usd"] == 0 and json.loads(again["text"]) == {"rulings": []}
    )
    assert len(fake.bodies) == 1 and AIRun.objects.count() == 1


@pytest.mark.parametrize(
    "change",
    [
        {"input": "Another entry."},
        {"instructions": "Other rules."},
        {"seat": "antigravity:gemini-4-carbon:high"},
        {"schema": {**SCHEMA, "required": []}},
        {"salt": "second reading"},
    ],
)
def test_what_is_asked_and_of_whom_makes_a_new_request(change):
    fake = Fake()
    outside_calls.ask(REQUEST, provider=fake)

    outside_calls.ask({**REQUEST, **change}, provider=fake)

    assert len(fake.bodies) == 2


def test_a_refused_allowance_holds_and_buys_nothing():
    said = outside_calls.ask(REQUEST, provider=Fake(error=AllowanceUsedUp("the week is used up")))

    assert said["status"] == "held" and "week is used up" in said["reason"]
    assert not AIRun.objects.exists()


def test_the_owners_cap_holds_the_dictionary_before_the_plan_is_asked(monkeypatch):
    asked = []
    monkeypatch.setattr(
        "almonium_studio.ai.antigravity_provider.AntigravityProvider._ask",
        lambda self, body: asked.append(body),
    )
    outside_calls.ask(REQUEST, provider=Fake())
    ProviderBudget.objects.create(provider="antigravity", monthly_usd=Decimal("0.00"))

    said = outside_calls.ask({**REQUEST, "input": "Another entry."})

    assert said["status"] == "held" and "cap" in said["reason"]
    assert asked == [] and AIRun.objects.count() == 1


def test_a_call_that_failed_after_it_was_paid_is_recorded_failed_and_asked_again():
    broken = CallFailed("the answer is not JSON", {"usage": USAGE})

    said = outside_calls.ask(REQUEST, provider=Fake(error=broken))

    assert said == {"status": "failed", "error": "the answer is not JSON"}
    run = AIRun.objects.get()
    assert run.status == AIRun.Status.FAILED and run.estimated_cost_usd > 0
    fake = Fake()
    assert outside_calls.ask(REQUEST, provider=fake)["status"] == "completed"
    assert len(fake.bodies) == 1


def test_a_codex_reader_may_answer_in_prose_and_search_the_web():
    fake = Fake()

    outside_calls.ask(
        {
            "seat": "codex:gpt-6-astra:medium:search",
            "purpose": "lexicon_review_read",
            "input": "Ten entries.",
        },
        provider=fake,
    )

    body = fake.bodies[0]
    assert body["model"] == "gpt-6-astra" and body["text"]["format"] == {"type": "text"}
    assert body["tools"] == [{"type": "web_search"}]


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ({"seat": "antigravity:gemini-4-carbon:medium:search"}, "seat searches the web here"),
        ({"schema": None}, "answers in a JSON schema"),
        ({"purpose": ""}, "names its purpose"),
        ({"seat": "nobody:model"}, "effort is"),
    ],
)
def test_a_request_that_cannot_be_asked_is_refused_unpaid(change, why):
    with pytest.raises(outside_calls.Refused, match=why):
        outside_calls.ask({**REQUEST, **change}, provider=Fake())
    assert not AIRun.objects.exists()


def test_the_command_reads_one_request_and_writes_one_answer(monkeypatch):
    monkeypatch.setattr(outside_calls, "ask", lambda request: {"status": "held", "reason": "cap"})
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(REQUEST)))
    out = io.StringIO()

    with pytest.raises(SystemExit) as stopped:
        call_command("ask", stdout=out)

    assert stopped.value.code == 75
    assert json.loads(out.getvalue().strip().splitlines()[-1]) == {
        "status": "held",
        "reason": "cap",
    }


CLAUDE = {**REQUEST, "seat": "claude-code:claude-sonnet-5-5:low", "purpose": "cover_choice"}


def test_a_request_with_images_is_found_again_by_what_the_files_hold_not_where_they_lie(tmp_path):
    here, there = tmp_path / "sheet.jpg", tmp_path / "moved" / "sheet.jpg"
    there.parent.mkdir()
    here.write_bytes(b"one picture")
    there.write_bytes(b"one picture")
    fake = Fake()

    first = outside_calls.ask({**CLAUDE, "images": [str(here)]}, provider=fake)
    again = outside_calls.ask({**CLAUDE, "images": [str(there)]}, provider=fake)

    assert first["status"] == "completed" and again["cached"]
    assert fake.bodies[0]["images"] == [str(here)] and len(fake.bodies) == 1
    there.write_bytes(b"another picture")
    assert not outside_calls.ask({**CLAUDE, "images": [str(there)]}, provider=fake)["cached"]
    # a request without pictures keeps the identity it always had
    assert outside_calls.identity(REQUEST) == outside_calls.identity({**REQUEST, "images": []})


def test_images_are_refused_on_a_seat_that_cannot_be_handed_a_file_or_when_they_are_not_files(
    tmp_path,
):
    picture = tmp_path / "sheet.jpg"
    picture.write_bytes(b"one picture")

    with pytest.raises(outside_calls.Refused, match="claude-code"):
        outside_calls.ask({**REQUEST, "images": [str(picture)]}, provider=Fake())
    with pytest.raises(outside_calls.Refused, match="absolute path"):
        outside_calls.ask({**CLAUDE, "images": [str(tmp_path / "missing.jpg")]}, provider=Fake())
    with pytest.raises(outside_calls.Refused, match="at most"):
        outside_calls.ask({**CLAUDE, "images": [str(picture)] * 9}, provider=Fake())
    assert not AIRun.objects.exists()


def test_a_queued_request_is_answered_by_a_plan_worker_and_read_back(client, monkeypatch, settings):
    from almonium_studio.catalog.models import OutsideRequest

    monkeypatch.setenv("ALMONIUM_STUDIO_PUBLISHER_SECRET", "s3cret")
    queued = []
    monkeypatch.setattr(
        "almonium_studio.spending.tasks.answer_outside_request.delay", queued.append
    )
    secret = {"HTTP_X_ALMONIUM_STUDIO_SECRET": "s3cret"}

    assert (
        client.post("/api/v1/internal/ai-requests/", REQUEST, "application/json").status_code == 403
    )
    handed = client.post("/api/v1/internal/ai-requests/", REQUEST, "application/json", **secret)
    assert handed.status_code == 202 and queued == [handed.json()["id"]]
    address = f"/api/v1/internal/ai-requests/{handed.json()['id']}/"
    assert client.get(address, **secret).json() == {"status": "queued"}

    monkeypatch.setattr(
        outside_calls, "ask", lambda request, **kwargs: {"status": "completed", "text": "{}"}
    )
    outside_calls.answer_queued(queued[0])

    assert client.get(address, **secret).json() == {"status": "completed", "text": "{}"}
    # the request is not kept once answered: a writer's rules are long, the ledger has the answer
    assert OutsideRequest.objects.get().request == {}


def test_a_request_somebody_waits_on_goes_to_the_worker_kept_for_it(monkeypatch, settings):
    from almonium_studio.catalog.models import OutsideRequest

    settings.LIVE_ASK_QUEUE = "asks-live"
    sent = []
    monkeypatch.setattr(
        "almonium_studio.spending.tasks.answer_outside_request.apply_async",
        lambda args, queue, **limits: sent.append((args, queue)),
    )
    monkeypatch.setattr(
        "almonium_studio.spending.tasks.answer_outside_request.delay",
        lambda request_id: sent.append(([request_id], None)),
    )

    waited_on = outside_calls.queue({**REQUEST, "live": True})
    in_its_turn = outside_calls.queue({**REQUEST, "input": "another"})

    assert sent == [([str(waited_on.id)], "asks-live"), ([str(in_its_turn.id)], None)]
    # the mark is the asker's and no part of the question: asked in its turn it is the same request
    assert OutsideRequest.objects.get(id=waited_on.id).request == REQUEST


def test_a_queued_request_that_breaks_or_is_held_says_so_to_its_caller(monkeypatch):
    monkeypatch.setattr(
        "almonium_studio.spending.tasks.answer_outside_request.delay", lambda _id: None
    )
    held = outside_calls.queue(REQUEST)
    monkeypatch.setattr(
        outside_calls, "ask", lambda r, **kwargs: {"status": "held", "reason": "Claude is off"}
    )
    outside_calls.answer_queued(str(held.id))
    assert outside_calls.answer_of(str(held.id)) == {"status": "held", "reason": "Claude is off"}

    broken = outside_calls.queue(REQUEST)

    def boom(request, **kwargs):
        raise OSError("disk")

    monkeypatch.setattr(outside_calls, "ask", boom)
    outside_calls.answer_queued(str(broken.id))
    assert outside_calls.answer_of(str(broken.id))["status"] == "failed"

    with pytest.raises(outside_calls.Refused):
        outside_calls.queue({"input": "no seat"})


def test_ask_skips_the_system_checks_that_cost_a_gigabyte_a_call():
    from almonium_studio.catalog.management.commands.ask import Command

    # each writer's call is its own process: the checks import every view and the admin
    assert Command.requires_system_checks == []


def test_a_lost_handoff_is_relayed_and_duplicate_delivery_claims_once(monkeypatch):
    from django.utils import timezone

    from almonium_studio.catalog.models import OutsideRequest
    from almonium_studio.spending.tasks import answer_outside_request

    def offline(_id):
        raise OSError("broker offline")

    monkeypatch.setattr(answer_outside_request, "delay", offline)
    row = outside_calls.queue(REQUEST)
    assert outside_calls.queue(REQUEST).pk == row.pk
    OutsideRequest.objects.filter(pk=row.pk).update(redispatch_at=timezone.now())
    sent = []
    monkeypatch.setattr(answer_outside_request, "delay", sent.append)
    outside_calls.recover_due()
    assert sent == [str(row.pk)]

    def paid(request, *, started_call):
        started_call()
        assert outside_calls.answer_of(str(row.pk)) == {"status": "queued", "phase": "GENERATING"}
        outside_calls.answer_queued(str(row.pk))
        return {"status": "completed", "text": "once"}

    monkeypatch.setattr(outside_calls, "ask", paid)
    outside_calls.answer_queued(str(row.pk))
    outside_calls.answer_queued(str(row.pk))
    assert outside_calls.answer_of(str(row.pk))["text"] == "once"


def test_rollback_does_not_send_work_and_expired_worker_cannot_overwrite_recovery(monkeypatch):
    from django.db import transaction
    from django.utils import timezone

    from almonium_studio.catalog.models import OutsideRequest
    from almonium_studio.spending.tasks import answer_outside_request

    sent = []
    monkeypatch.setattr(answer_outside_request, "delay", sent.append)
    with pytest.raises(ValueError), transaction.atomic():
        outside_calls.queue(REQUEST)
        assert sent == []
        raise ValueError("rollback")
    assert not OutsideRequest.objects.exists()

    row = outside_calls.queue(REQUEST)

    def expired_worker(request, **kwargs):
        OutsideRequest.objects.filter(pk=row.pk).update(redispatch_at=timezone.now())
        outside_calls.recover_due()
        monkeypatch.setattr(
            outside_calls, "ask", lambda *a, **kw: {"status": "completed", "text": "recovered"}
        )
        outside_calls.answer_queued(str(row.pk))
        return {"status": "failed", "error": "late result"}

    monkeypatch.setattr(outside_calls, "ask", expired_worker)
    outside_calls.answer_queued(str(row.pk))
    assert sent == [str(row.pk), str(row.pk)]
    assert outside_calls.answer_of(str(row.pk)) == {"status": "completed", "text": "recovered"}


def test_a_request_with_worker_local_images_can_be_handed_off(monkeypatch):
    from almonium_studio.spending.tasks import answer_outside_request

    sent = []
    monkeypatch.setattr(answer_outside_request, "delay", sent.append)
    row = outside_calls.queue({**CLAUDE, "images": ["/only-on-the-worker/image.jpg"]})
    assert sent == [str(row.pk)]


def test_an_identical_call_in_flight_is_held_then_reuses_the_committed_answer():
    competing = Fake()

    class First(Fake):
        def respond(self, body):
            assert outside_calls.ask(REQUEST, provider=competing)["status"] == "held"
            return super().respond(body)

    assert outside_calls.ask(REQUEST, provider=First())["status"] == "completed"
    assert outside_calls.ask(REQUEST, provider=competing)["cached"]
    assert not competing.bodies and AIRun.objects.count() == 1


def test_a_worker_lost_during_the_ledger_write_leaves_the_answer_for_the_next(monkeypatch):
    from almonium_studio.catalog.models import PurchaseReceipt, UncertainRetry

    fake = Fake()
    record = outside_calls._record

    def interrupted(*args, **kwargs):
        record(*args, **kwargs)
        raise SystemExit

    with monkeypatch.context() as patch:
        patch.setattr(outside_calls, "_record", interrupted)
        with pytest.raises(SystemExit):
            outside_calls.ask(REQUEST, provider=fake)
    assert not AIRun.objects.exists()
    assert PurchaseReceipt.objects.get().answer["id"] == "call-1"
    found = outside_calls.ask(REQUEST, provider=fake, cached_only=True)
    assert found["cached"] and found["cost_usd"] == 0
    assert len(fake.bodies) == 1 and AIRun.objects.get().estimated_cost_usd > 0
    assert not PurchaseReceipt.objects.exists() and not UncertainRetry.objects.exists()
