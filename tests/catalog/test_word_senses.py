import json
import re
from uuid import uuid4

import pytest

from almonium_studio.catalog.models import LexiconGap, PassageResolution
from almonium_studio.dictionary import book_senses
from almonium_studio.dictionary import passage_resolution as passages
from almonium_studio.dictionary import tasks as dictionary_tasks
from almonium_studio.processing import word_senses

TEXT = "🙂 She turned the offer down."
UNIT = dict(parts=[2, 5], headword="turn down", meaning="refuse", choice=0)


@pytest.fixture(autouse=True)
def tokenizer(monkeypatch):
    def windows(text, language):
        tokens = [(m.group(), m.start(), m.end()) for m in re.finditer(r"\w+", text)]
        yield [{"text": text, "tokens": list(enumerate([w for w, _, _ in tokens], 1))}], tokens

    monkeypatch.setattr(word_senses, "windows", windows)


@pytest.mark.django_db
def test_paid_target_is_resumable_and_shared_by_component(
    client, monkeypatch, django_capture_on_commit_callbacks
):
    monkeypatch.setenv("ALMONIUM_STUDIO_PUBLISHER_SECRET", "test")
    jobs = []
    monkeypatch.setattr(dictionary_tasks.resolve_passage, "delay", jobs.append)

    def request(entry=None, read=False):
        return client.post(
            "/api/v1/internal/resolve/" + ("cached/" if read else ""),
            {"language": "en", "text": TEXT, "entry": entry},
            content_type="application/json",
            HTTP_X_ALMONIUM_STUDIO_SECRET="test",
        )

    assert request(33).status_code == 400
    assert request("down", True).json() == {"status": "unresolved"}
    assert not PassageResolution.objects.exists()
    with django_capture_on_commit_callbacks(execute=True):
        assert request("down").status_code == 202
        assert request("Down").status_code == 202
    (key,) = jobs
    queries = []
    sense = str(uuid4())

    def lookup(lang, terms):
        queries.append(terms)
        bank = {
            "turned": [("a", "turn", "verb", "rotate")],
            "down": [("b", "down", "adv", "below")],
            "turn down": [(sense, "turn down", "verb", "refuse")],
        }
        return {k: bank[k] for k in terms if k in bank}

    def answer(req, state):
        assert req["tier"] == "balanced" and "seat" not in req
        assert req["purpose"] == "discover_resolution"
        data = json.loads(req["input"])
        assert data["tap"] == [5]
        if not state.get("waiting"):
            state["waiting"] = True
            raise book_senses.Waiting(15)
        n = next(i for i, lemma, *_ in data["candidates"] if lemma == "turn down")
        return json.dumps(dict(UNIT, choice=n))

    monkeypatch.setattr(passages.sense_candidates, "lookup", lookup)
    monkeypatch.setattr(book_senses, "queued_answer", answer)
    assert passages.advance(key) == 2
    assert passages.advance(key) is None
    assert len(queries) == 2
    assert "turn down" in queries[1]
    result = request("down").json()
    assert result["sentences"] == [
        dict(
            text=TEXT,
            start=0,
            units=[
                dict(
                    parts=[[6, 12], [23, 27]], headword="turn down", status="matched", senseId=sense
                )
            ],
        )
    ]
    assert request("turned", True).json() == request("turned").json() == result
    assert request("offer", True).json() == request(read=True).json() == {"status": "unresolved"}
    assert PassageResolution.objects.count() == 1
    assert not LexiconGap.objects.exists()
    PassageResolution.objects.create(
        key=passages._key("en", TEXT), language="en", text=TEXT, status="completed"
    )
    assert request("offer").json() == request(read=True).json()
    assert PassageResolution.objects.count() == 2


@pytest.mark.django_db
@pytest.mark.parametrize("existing", [True, False])
def test_only_verified_gaps_are_queued_and_pick_up_published_sense(monkeypatch, existing):
    calls = []

    def answer(req, _):
        calls.append(req)
        return json.dumps(UNIT)

    monkeypatch.setattr(book_senses, "queued_answer", answer)
    monkeypatch.setattr(
        passages.sense_candidates,
        "lookup",
        lambda *_: {"turn down": [("x", "turn down", "verb", "lower volume")]} if existing else {},
    )
    passages.submit("en", TEXT, "turned")
    job = PassageResolution.objects.get()
    passages.advance(job.key)
    assert len(calls) == 2
    assert word_senses.VERIFY in calls[1]["instructions"]
    result = passages.cached("en", TEXT, "down")
    unit = result["sentences"][0]["units"][0]
    assert unit["status"] == ("missing_sense" if existing else "missing_entry")
    gap = job.gaps.get()
    assert gap.headword == "turn down"
    gap.sense_id = uuid4()
    gap.save()
    assert passages.cached("en", TEXT, "turned")["sentences"][0]["units"][0]["senseId"] == str(
        gap.sense_id
    )


def test_disagreement_on_components_abstains():
    answers = iter([UNIT, dict(UNIT, parts=[2], headword="turn")])
    rows = word_senses.resolve(
        "en",
        TEXT,
        "turned",
        ask=lambda _: json.dumps(next(answers)),
        lookup=lambda *_: {},
        state={},
    )
    assert rows[0]["units"][0]["status"] == "uncertain"


def test_separable_verb_recovered_from_canonical_lookup():
    def ask(req):
        data = json.loads(req["input"])
        return json.dumps(
            dict(
                parts=[2, 4],
                headword="aufstehen",
                meaning="sich erheben",
                choice=int(bool(data["candidates"])),
            )
        )

    def lookup(language, terms):
        return (
            {"aufstehen": [("abc", "aufstehen", "VERB", "sich erheben")]}
            if "aufstehen" in terms
            else {}
        )

    rows = word_senses.resolve("de", "Sie stand früh auf.", "auf", ask=ask, lookup=lookup, state={})
    assert rows[0]["units"] == [
        dict(parts=[(4, 9), (15, 18)], headword="aufstehen", status="matched", senseId="abc")
    ]


@pytest.mark.parametrize(
    "bad", [dict(parts=[2]), dict(parts=[5, 2]), dict(choice=12), dict(choice=True)]
)
def test_rejects_invalid_model_output(bad):
    with pytest.raises(ValueError, match="Invalid resolver"):
        word_senses.resolve(
            "en", TEXT, "down", ask=lambda _: json.dumps(UNIT | bad), lookup=lambda *_: {}, state={}
        )


def test_ambiguous_or_absent_target_never_spends():
    for target in ["down", "up"]:
        assert (
            word_senses.resolve("en", "Down and down", target, ask=None, lookup=None, state={})
            == []
        )


@pytest.mark.django_db
def test_same_surface_at_two_positions_has_independent_answers(client, monkeypatch):
    monkeypatch.setenv("ALMONIUM_STUDIO_PUBLISHER_SECRET", "test")
    text = "🙂 Bank by the river bank."

    def request(start, read=False):
        return client.post(
            "/api/v1/internal/resolve/" + ("cached/" if read else ""),
            {"language": "en", "text": text, "entry": "bank", "wordStart": start},
            content_type="application/json",
            HTTP_X_ALMONIUM_STUDIO_SECRET="test",
        )

    def answer(req, _):
        tap = json.loads(req["input"])["tap"]
        choice = {(1,): 1, (5,): 2}[tuple(tap)]
        return json.dumps(dict(parts=tap, choice=choice, headword="bank", meaning=""))

    monkeypatch.setattr(book_senses, "queued_answer", answer)
    monkeypatch.setattr(
        passages.sense_candidates,
        "lookup",
        lambda *_: {"bank": [("a", "bank", "noun", "lender"), ("b", "bank", "noun", "shore")]},
    )
    for bad in [True, -1, 3, len(text)]:
        assert request(bad).status_code == 400
    for start in [2, text.rindex("bank")]:
        assert request(start, True).json() == {"status": "unresolved"}
        assert request(start).status_code == request(start).status_code == 202
        passages.advance(PassageResolution.objects.get(target_start=start).key)
    assert request(None, True).json() == {"status": "unresolved"}
    for start, expected in [(2, "a"), (text.rindex("bank"), "b")]:
        assert request(start, True).json()["sentences"][0]["units"][0]["senseId"] == expected


def test_long_expression_competes_with_a_common_component():
    idiom = "with a grain of salt"

    def lookup(language, terms):
        if idiom in terms:
            return {idiom: [("z", idiom, "ADV", "skeptically")]}
        return {"salt": [(str(i), "salt", "NOUN", "mineral") for i in range(101)]}

    def answer(request):
        assert json.loads(request["input"])["candidates"][0][1] == idiom
        return json.dumps(
            dict(parts=[4, 5, 6, 7, 8], headword=idiom, choice=1, meaning="", grammar=None)
        )

    rows = word_senses.resolve(
        "en", "Take the news with a grain of salt.", "salt", ask=answer, lookup=lookup, state={}
    )
    assert rows[0]["units"][0]["senseId"] == "z"


def test_same_sense_different_tenses_and_readings():
    def answer(request):
        first = json.loads(request["input"])["tap"] == [2]
        grammar = dict(
            topics=["past-simple" if first else "present-simple"],
            explanation="Yesterday places this in the past." if first else "Usually marks a habit.",
            verbForm="past" if first else "present",
        )
        return json.dumps(
            dict(parts=[2 if first else 7], headword="read", choice=1, meaning="", grammar=grammar)
        )

    text = "I read yesterday what I usually read on Sundays."
    for offset, form in [(2, "past"), (text.rindex("read"), "present")]:
        rows = word_senses.resolve(
            "en",
            text,
            "read",
            word_start=offset,
            ask=answer,
            lookup=lambda *_: {"read": [("same", "read", "VERB", "understand writing")]},
            state={},
        )
        unit = rows[0]["units"][0]
        assert unit["senseId"] == "same"
        assert unit["grammar"]["verbForm"] == form
        assert unit["grammar"]["topics"][0]["id"] == form + "-simple"


def test_full_analysis_sees_published_expressions_and_keeps_grammar():
    from almonium_studio.processing import book_senses as resolver

    text = "Take it with a grain of salt."
    sentences, tokens = next(word_senses.windows(text, "en"))
    idiom = "with a grain of salt"
    note = dict(topics=["imperative"], explanation="Take gives an instruction.", verbForm="base")

    def lookup(language, terms):
        assert idiom in terms
        return {idiom: [("adv", idiom, "ADV", "skeptically")]}

    def ask(request):
        if request["schema"] == resolver.live_schema("en"):
            assert json.loads(request["input"])["publishedExpressions"] == [idiom]
            return json.dumps(
                {
                    "analyses": [
                        {
                            "first": 1,
                            "label": "Be skeptical.",
                            "explanation": "The idiom qualifies the instruction.",
                            "groups": [
                                {"label": "Instruction", "parts": [1, 2]},
                                {"label": "Manner", "parts": [3, 4, 5, 6, 7]},
                            ],
                        }
                    ],
                    "units": [
                        dict(
                            parts=[1],
                            headword="take",
                            meaning="receive",
                            kind="lexical",
                            grammar=note,
                        ),
                        dict(
                            parts=[2],
                            headword="it",
                            meaning="the news",
                            kind="lexical",
                            grammar=None,
                        ),
                        dict(
                            parts=[3, 4, 5, 6, 7],
                            headword=idiom,
                            meaning="skeptically",
                            kind="lexical",
                            grammar=None,
                        ),
                    ],
                }
            )
        return json.dumps({"choices": [1]})

    summaries = {}
    rows = resolver.resolve_window(
        "en", sentences, tokens, ask=ask, lookup=lookup, live_state={}, analysis_by_start=summaries
    )
    assert summaries[1]["groups"][1]["text"] == idiom
    assert rows[0]["grammar"]["topics"][0]["id"] == "imperative"
    assert rows[2]["senseId"] == "adv"
