"""A translated title is looked up in the national library before it is stored."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from almonium_studio.catalog.models import Edition, Work
from almonium_studio.translations import known_titles
from almonium_studio.translations.metadata_translation import (
    queue_metadata_translation,
    run_metadata_translation,
    title_page_current,
)


def shelf(monkeypatch, counts):
    """A library with so many records under each title; the queries it was sent."""

    asked = []

    def get(address, params, **kwargs):
        asked.append((address, params["query"]))
        number = next((n for title, n in counts.items() if f'"{title}"' in params["query"]), 0)
        return SimpleNamespace(
            text=f"<numberOfRecords>{number}</numberOfRecords>", raise_for_status=lambda: None
        )

    monkeypatch.setattr(known_titles.requests, "get", get)
    return asked


@pytest.mark.parametrize(
    ("author", "name"),
    [
        ("G. K. Chesterton", "Chesterton"),
        ("Alejandro Dumas (hijo)", "Dumas"),
        ("Alexandre Dumas fils", "Dumas"),
        ("Alexandre Dumas der Jüngere", "Dumas"),
        ("Alain-Fournier", "Alain-Fournier"),
        ("Voltaire", "Voltaire"),
    ],
)
def test_the_name_a_catalogue_files_an_author_under(author, name):
    assert known_titles.surname(author) == name


@pytest.mark.parametrize(
    ("ours", "counts", "expected"),
    [
        # nobody published it so, and a single book has another title
        (0, {"El conventillo": 1}, ("El conventillo", 1)),
        (1, {"El conventillo": 42}, ("El conventillo", 42)),
        (3, {"El conventillo": 6}, ("El conventillo", 6)),
        # too close to say
        (3, {"El conventillo": 4}, None),
        (1, {"El conventillo": 3}, None),
        (0, {}, None),
        # the longer title's books are found under the shorter one as well
        (2, {"El cortijo": 90}, None),
    ],
)
def test_another_title_wins_only_with_a_clear_lead(monkeypatch, ours, counts, expected):
    shelf(monkeypatch, counts)
    others = ["El cortijo", "El conventillo", "El cortijo de Botafogo"]

    found = known_titles.better_title(
        "es", "Aluísio Azevedo", "El cortijo de Botafogo", ours, others
    )

    assert found == expected


def test_a_library_that_does_not_answer_says_nothing():
    # tests/conftest.py refuses every call
    assert known_titles.records("es", "Aluísio Azevedo", "El cortijo") is None
    assert known_titles.records("uk", "Aluísio Azevedo", "Трущоби") is None


@pytest.fixture
def spanish(db, settings, monkeypatch):
    settings.OPENAI_API_KEY = "fake"
    settings.OPENAI_TRANSLATION_QUALITY_MODEL = "test-model"
    monkeypatch.setattr(
        "almonium_studio.translations.tasks.translate_edition_metadata.delay", lambda _: None
    )
    work = Work.objects.create(
        slug="o-cortico", title="O Cortiço", author="Aluísio Azevedo", original_language="pt"
    )
    common = {"work": work, "author": work.author, "title": work.title}
    source = Edition.objects.create(
        slug="o-cortico-pt",
        language="pt",
        status=Edition.Status.PUBLISHED,
        parallel_role=Edition.ParallelRole.CANONICAL,
        **common,
    )
    return Edition.objects.create(
        slug="o-cortico-es",
        language="es",
        source_edition=source,
        edition_type=Edition.EditionType.MACHINE_TRANSLATION,
        parallel_role=Edition.ParallelRole.PARALLEL,
        status=Edition.Status.READY,
        **common,
    )


class Provider:
    def __init__(self, others=("El conventillo",)):
        self.asked, self.others = [], list(others)

    def respond(self, body):
        name = body["text"]["format"]["name"]
        self.asked.append(name)
        if name == "other_titles":
            if not self.others:
                raise RuntimeError("provider down")
            assert "Proposed title: El cortijo" in body["input"]
            assert "Original title: O Cortiço" in body["input"]
            result = {"titles": self.others}
        else:
            result = {
                "title": "El cortijo",
                "author": "Aluísio Azevedo",
                "description": "",
                "note": "",
            }
        return {
            "id": f"resp_{len(self.asked)}",
            "status": "completed",
            "usage": {"input_tokens": 100, "output_tokens": 50},
            "output": [
                {
                    "type": "message",
                    "content": [{"type": "output_text", "text": json.dumps(result)}],
                }
            ],
        }


def named(edition, provider):
    run = queue_metadata_translation(str(edition.id))
    run_metadata_translation(str(run.id), provider=provider)
    run.refresh_from_db()
    edition.refresh_from_db()
    assert run.status == "succeeded", run.error
    return run


def test_the_title_the_book_was_published_under_replaces_the_models(monkeypatch, spanish):
    shelf(monkeypatch, {"El conventillo": 7})
    provider = Provider()

    run = named(spanish, provider)

    assert spanish.title == "El conventillo"
    assert "7 under this title and 0 under “El cortijo”" in spanish.title_settled
    assert run.summary["title_check"] == "replaced"
    assert provider.asked == ["title_page", "other_titles"]
    assert title_page_current(spanish)


def test_a_title_the_library_knows_is_asked_about_no_further(monkeypatch, spanish):
    asked = shelf(monkeypatch, {"El cortijo": known_titles.KNOWN_TITLE_RECORDS})
    provider = Provider()

    run = named(spanish, provider)

    assert spanish.title == "El cortijo"
    assert not spanish.title_settled
    assert run.summary["title_check"] == "known"
    assert (len(asked), provider.asked) == (1, ["title_page"])


@pytest.mark.parametrize("silent", ["library", "model"])
def test_a_check_that_cannot_be_made_keeps_the_translation_going(monkeypatch, spanish, silent):
    if silent == "model":
        shelf(monkeypatch, {})

    run = named(spanish, Provider(others=()))

    assert spanish.title == "El cortijo"
    assert run.summary["title_check"] == "not answered"


def test_a_settled_title_and_author_stay_when_the_title_page_is_made_again(client, spanish):
    client.force_login(get_user_model().objects.create_user(username="staff", is_staff=True))
    page = reverse("catalog:edition-detail", args=[spanish.id])
    form = client.get(page).context["metadata_form"]
    data = {name: value for name, value in form.initial.items() if value not in (None, "")}
    data["edition_title"] = "El conventillo"
    client.post(reverse("catalog:confirm-edition-metadata", args=[spanish.id]), data)
    spanish.refresh_from_db()
    assert spanish.title_settled == "Set by hand."
    assert "Title settled: Set by hand." in client.get(page).content.decode()

    provider = Provider()
    named(spanish, provider)

    assert (spanish.title, provider.asked) == ("El conventillo", ["title_page"])


def test_saving_the_form_with_the_same_title_settles_nothing(client, spanish):
    client.force_login(get_user_model().objects.create_user(username="staff", is_staff=True))
    page = reverse("catalog:edition-detail", args=[spanish.id])
    form = client.get(page).context["metadata_form"]
    data = {name: value for name, value in form.initial.items() if value not in (None, "")}

    client.post(reverse("catalog:confirm-edition-metadata", args=[spanish.id]), data)

    spanish.refresh_from_db()
    assert not spanish.title_settled
