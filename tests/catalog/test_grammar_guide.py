import re

import pytest

from almonium_studio.languages import LANGUAGE_CODES
from almonium_studio.processing import book_senses, context_grammar, grammar_guide, word_senses


@pytest.mark.parametrize("code", sorted(LANGUAGE_CODES))
def test_every_resolver_topic_has_a_public_lesson(client, code):
    path = f"/api/v1/public/languages/grammar/{code}/"
    response = client.get(path)
    assert response.status_code == 200
    assert response["Access-Control-Allow-Origin"] == "*"
    lessons = response.json()
    assert lessons and grammar_guide.topics(code) == {
        key: value["title"] for key, value in lessons.items()
    }
    unit = book_senses.live_schema(code)["properties"]["units"]["items"]
    for schema in (word_senses.schema(code), unit):
        grammar = schema["properties"]["grammar"]
        assert grammar["properties"]["topics"]["items"]["enum"] == list(lessons)
    for key, article in lessons.items():
        assert re.fullmatch("[a-z0-9]+(-[a-z0-9]+)*", key)
        assert all(article[field].strip() for field in ("rule", "clue", "title", "pitfall"))
        assert len(article["examples"]) >= 2
        for example in article["examples"]:
            assert example["focus"].strip() and example["text"].count(example["focus"]) == 1
            assert example["why"].strip()


def test_public_guide_only_serves_known_languages(client):
    path = "/api/v1/public/languages/grammar/"
    assert client.get(path + "xx/").status_code == 404
    assert client.options(path + "uk/").status_code == 204
    assert client.post(path + "en/").status_code == 405


def test_reported_speech_and_tense_can_share_a_single_note():
    unit = {
        "grammar": {
            "topics": ["reported-speech", "past-perfect"],
            "verbForm": "participle",
            "explanation": "She had finished reading before she spoke.",
        }
    }
    note = context_grammar.annotation(unit, "en")["grammar"]
    assert note["label"] == "Reported speech"
    assert note["topics"][1] == {"id": "past-perfect", "title": "Past perfect"}
    assert note["verbForm"] == "participle"


@pytest.mark.parametrize(
    "topics",
    [
        [],
        ["verb-aspect"],
        ["invented"],
        ["past-simple", "past-simple"],
        ["past-simple", "reported-speech", "inversion"],
    ],
)
def test_rejects_unknown_or_duplicate_english_topics(topics):
    with pytest.raises(ValueError):
        context_grammar.annotation(
            {"grammar": {"topics": topics, "explanation": "Example", "verbForm": "past"}}, "en"
        )
