import json
from types import SimpleNamespace

import pytest

from almonium_studio.ai import gateway
from almonium_studio.ai.cli_calls import AllowanceUsedUp
from almonium_studio.dictionary import classification as decks
from almonium_studio.spending import outside_calls

BATCH = {
    "id": "test",
    "language": "en",
    "senses": [
        {
            "key": "old",
            "sha": "0",
            "needed": False,
            "fields": ["arm", "NOUN", "C1", "of a chair", "", ""],
        },
        {
            "key": "new",
            "sha": "1",
            "needed": True,
            "fields": ["arm", "NOUN", "A1", "a limb", "", ""],
        },
        {
            "key": "more",
            "sha": "2",
            "needed": True,
            "fields": ["thank you", "INTJ", "A1", "express thanks", "", ""],
        },
    ],
}
ANSWER = '{"rows":[{"i":1,"t":["body_parts"],"f":[]},{"i":2,"t":[],"f":["thank"]}]}'


def test_matches_the_full_sol_v2_run_and_keeps_unnumbered_context():
    targets, request = decks.question(BATCH)
    assert request["input"].splitlines() == [
        "Language en",
        '["-","arm","NOUN","C1","of a chair","",""]',
        '[1,"arm","NOUN","A1","a limb","",""]',
        '[2,"thank you","INTJ","A1","express thanks","",""]',
    ]
    assert decks.decisions(targets, ANSWER) == {
        "fingerprint": "c8084f20a26d0cc60abf98abcdef80830e18e4eb3151e993a18610d5a3a1fb86",
        "topic": {
            "version": 2,
            "sha": "60e695cc21c0e08012e09e655a1da7302420e1a3a75c1aa2408ac93db6fcad46",
        },
        "function": {
            "version": 1,
            "sha": "88a264f40093952d6a5e02f30db3bb778bcf35f20ce83f6dd69abe78fc57460c",
        },
        "rows": [
            {"key": "new", "sha": "1", "topics": ["body_parts"], "functions": []},
            {"key": "more", "sha": "2", "topics": [], "functions": ["thank"]},
        ],
    }


@pytest.mark.parametrize(
    "row",
    [
        {"i": True, "t": [], "f": []},
        {"i": 2, "t": [], "f": []},
        {"i": 1, "t": ["body_parts", "body_parts"], "f": []},
        {"i": 1, "t": ["space", "garden", "household_items", "school"], "f": []},
        {"i": 1, "t": ["greet"], "f": []},
        {"i": 1, "t": [], "f": ["no_such_id"]},
        {"i": 1, "t": [], "f": [], "extra": 1},
        {"i": 1, "t": []},
    ],
)
def test_refuses_invalid_answers(row):
    with pytest.raises(ValueError):
        decks.decisions([("key", "sha")], json.dumps({"rows": [row]}))


@pytest.mark.parametrize(
    ("factory", "targets"),
    [(False, ["dictionary"]), (True, []), (True, ["local"]), (True, ["local", "dictionary"])],
)
def test_disabled_clock_never_takes_work(settings, monkeypatch, factory, targets):
    settings.FACTORY_ENABLED = factory
    settings.LEXICON_PUBLISH_TARGETS = targets
    settings.LEXICON_URL = "https://dictionary.invalid"
    settings.AI_PLANS = "codex"
    monkeypatch.setenv("ALMONIUM_STUDIO_PUBLISHER_SECRET", "test")
    monkeypatch.setattr(decks, "post", lambda *args: pytest.fail("no calls"))
    decks.advance()


@pytest.mark.django_db(transaction=True)
def test_queue_recovers_after_allowance_wait_and_reuses_answer_after_lost_ack(
    settings, monkeypatch
):
    settings.LEXICON_PUBLISH_TARGETS = ["dictionary"]
    settings.FACTORY_ENABLED = True
    settings.LEXICON_URL = "https://dictionary.invalid"
    settings.AI_PLANS = "codex"
    monkeypatch.setenv("ALMONIUM_STUDIO_PUBLISHER_SECRET", "test")
    finished, queued, attempts = [], [], []

    def post(secret, path, data):
        assert secret == "test"
        if path == "classifications/take":
            return [BATCH]
        assert path == "classifications/finish/test"
        finished.append(data)
        return {"accepted": True}

    def provider(seat, *, job, subscriptions_only):
        assert job == "lexicon_classification" and subscriptions_only
        assert seat.provider == "codex" and seat.effort == "medium"

        def respond(body):
            attempts.append(body)
            if len(attempts) == 1:
                raise AllowanceUsedUp("test")
            return {
                "status": "completed",
                "id": "id",
                "plan_account": "plan",
                "output": [{"content": [{"type": "output_text", "text": ANSWER}]}],
                "usage": {"input_tokens": 5, "output_tokens": 2},
            }

        return SimpleNamespace(respond=respond)

    monkeypatch.setattr(decks, "post", post)
    monkeypatch.setattr(
        "almonium_studio.spending.tasks.answer_outside_request.delay", queued.append
    )
    monkeypatch.setattr(gateway, "provider", provider)
    for _ in range(2):
        decks.advance()
        decks.advance()
        assert len(queued) == 1 and not finished
        outside_calls.answer_queued(queued.pop())
    decks.advance()
    decks.advance()
    assert len(attempts) == 2 and not queued
    assert len(finished) == 2 and finished[0] == finished[1]
    assert finished[0]["rows"][1]["functions"] == ["thank"]


def test_bad_cached_answer_is_held_without_blocking_next_batch(settings, monkeypatch):
    settings.LEXICON_PUBLISH_TARGETS = ["dictionary"]
    settings.FACTORY_ENABLED = True
    settings.LEXICON_URL = "https://dictionary.invalid"
    settings.AI_PLANS = "codex"
    monkeypatch.setenv("ALMONIUM_STUDIO_PUBLISHER_SECRET", "test")
    finished = []

    def post(secret, path, payload):
        if path == "classifications/take":
            return [BATCH, dict(BATCH, id="next")]
        finished.append(path)
        return {"accepted": True}

    responses = iter(['{"rows":[]}', ANSWER])
    monkeypatch.setattr(decks, "post", post)
    monkeypatch.setattr(
        outside_calls,
        "ask",
        lambda request, cached_only: {"status": "completed", "text": next(responses)},
    )
    monkeypatch.setattr(outside_calls, "queue", lambda request: pytest.fail("already paid"))
    decks.advance()
    assert finished == ["classifications/finish/next"]


def test_clock_sends_expiring_work_every_two_minutes(settings, monkeypatch):
    from almonium_studio.catalog.management.commands import production_clock

    class End(Exception):
        pass

    now = [0]
    sent = []
    settings.LEXICON_PUBLISH_TARGETS = ["dictionary"]
    settings.FACTORY_ENABLED = True
    clock = production_clock.Command()
    monkeypatch.setattr(production_clock, "time", SimpleNamespace(monotonic=lambda: now[0]))
    monkeypatch.setattr(
        production_clock.advance_classifications,
        "apply_async",
        lambda expires: sent.append((now[0], expires)),
    )
    monkeypatch.setattr(
        clock, "_sent", lambda label, fn: fn() if "classifications" in label else None
    )

    def step(end):
        now[0] = end
        if end > 240:
            raise End

    monkeypatch.setattr(clock, "_look_until", step)
    with pytest.raises(End):
        clock.handle(once=False)
    assert sent == [(0, 120), (120, 120), (240, 120)]
