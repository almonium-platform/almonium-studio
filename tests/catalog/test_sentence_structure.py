import pytest

from almonium_studio.processing.sentence_structure import read


def test_groups_are_sentence_local_and_preserve_separated_parts_and_unicode():
    sentences = [
        {"text": "Yes.", "tokens": [(1, "Yes")]},
        {
            "text": "🙂 She turned the job down.",
            "tokens": list(enumerate(["She", "turned", "the", "job", "down"], 2)),
        },
    ]
    tokens = [
        ("Yes", 0, 3),
        ("She", 7, 10),
        ("turned", 11, 17),
        ("the", 18, 21),
        ("job", 22, 25),
        ("down", 26, 30),
    ]
    analyses = [
        {
            "first": 1,
            "label": "Agreement",
            "explanation": "A short answer.",
            "groups": [{"label": "Reply", "parts": [1]}],
        },
        {
            "first": 2,
            "label": "She refused the job.",
            "explanation": "The object comes inside the verb.",
            "groups": [
                {"label": "Subject", "parts": [2]},
                {"label": "Object", "parts": [4, 5]},
                {"label": "Verb", "parts": [3, 6]},
            ],
        },
    ]
    sections = read(analyses, sentences, tokens)
    assert sections[2]["groups"] == [
        {"label": "Subject", "text": "She", "parts": [[2, 5]]},
        {"label": "Verb", "text": "turned … down", "parts": [[6, 12], [21, 25]]},
        {"label": "Object", "text": "the job", "parts": [[13, 20]]},
    ]
    with pytest.raises(ValueError):
        read(analyses[:1], sentences, tokens)
    for invalid in ([1], [4], [3, 3], [6, 3], [9], []):
        analyses[1]["groups"][-1]["parts"] = invalid
        with pytest.raises(ValueError):
            read(analyses, sentences, tokens)
