"""A translated edition bears the title its published translations have."""

from __future__ import annotations

import json
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from almonium_studio.catalog.models import AIRun, Edition, PipelineRun, Work
from almonium_studio.translations import known_titles
from almonium_studio.translations.metadata_translation import (
    queue_metadata_translation,
    retry_unanswered,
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


@pytest.mark.parametrize(
    ("counts", "expected"),
    [
        # the library knows neither: what the model remembers goes before a translation
        ({}, ("El conventillo", 0)),
        ({"El conventillo": 9}, ("El conventillo", 9)),
        # the model remembers one book, and everybody else calls it as we do
        ({"El conventillo": 1, "El cortijo": 30}, ("El cortijo", 30)),
        ({"El conventillo": 8, "El cortijo": 30}, ("El cortijo", 30)),
        # a lead that is not clear leaves ours
        ({"El conventillo": 9, "El cortijo": 6}, ("El cortijo", 6)),
        ({"El conventillo": 12, "El cortijo": 6}, ("El conventillo", 12)),
        # another of the titles it names has the books, and the first has hardly any
        ({"Las casas de vecindad": 5}, ("Las casas de vecindad", 5)),
        ({"Las casas de vecindad": 9, "El conventillo": 1}, ("Las casas de vecindad", 9)),
        # a side title never goes before the one that was named, however many it has
        ({"Las casas de vecindad": 90, "El conventillo": 4}, ("El conventillo", 4)),
    ],
)
def test_the_library_decides_between_what_is_remembered_and_ours(monkeypatch, counts, expected):
    shelf(monkeypatch, counts)

    found = known_titles.accepted(
        "es", "Aluísio Azevedo", "El cortijo", "El conventillo", ["Las casas de vecindad"]
    )

    assert found == expected


def test_a_title_both_agree_on_is_not_weighed_against_the_others(monkeypatch):
    asked = shelf(monkeypatch, {"El cortijo": 2, "Las casas de vecindad": 90})

    found = known_titles.accepted(
        "es", "Aluísio Azevedo", "El cortijo", "El Cortijo", ["Las casas de vecindad"]
    )

    assert (found, len(asked)) == (("El cortijo", 2), 1)


def test_a_silent_library_settles_nothing():
    # tests/conftest.py refuses every call
    assert known_titles.accepted("es", "Aluísio Azevedo", "El cortijo", "Otro", []) is None


def test_without_a_library_what_is_remembered_stands():
    def title(named):
        return known_titles.accepted("uk", "Aluísio Azevedo", "Хутір", named, [])[0]

    assert (title("Трущоби"), title("")) == ("Трущоби", "Хутір")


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
    def __init__(self, named="El conventillo", certainty="likely", others=(), published=()):
        self.asked, self.named = [], named
        self.certainty, self.others = certainty, list(others)
        # what the web search finds: nothing, a title, or None when it does not answer
        self.published = published

    def respond(self, body):
        name = body["text"]["format"]["name"]
        self.asked.append(name)
        if name == "accepted_title":
            if self.named is None:
                raise RuntimeError("provider down")
            assert "Work: O Cortiço" in body["input"]
            # it is not shown the title it would otherwise agree with
            assert "cortijo" not in body["input"] + body["instructions"]
            result = {
                "title": self.named,
                "other_titles": self.others,
                "certainty": self.certainty,
            }
        elif name == "published_title":
            if self.published is None:
                raise RuntimeError("provider down")
            assert body["tools"] == [{"type": "web_search"}]
            assert "cortijo" not in body["input"] + body["instructions"]
            result = dict(
                zip(("title", "edition", "source"), self.published or ("", "", ""), strict=True)
            )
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


@pytest.fixture(autouse=True)
def asked_on_the_api(settings):
    settings.ACCEPTED_TITLE_SEAT = "openai:other-model:low"
    settings.TITLE_SEARCH_SEAT = "openai:searching-model:low"


def test_the_title_readers_know_replaces_the_translated_one(monkeypatch, spanish):
    shelf(monkeypatch, {"El conventillo": 7})
    provider = Provider()

    run = named(spanish, provider)

    assert spanish.title == "El conventillo"
    assert "not “El cortijo”: the national library of Spain has 7" in spanish.title_settled
    assert run.summary["title_check"] == "replaced"
    assert provider.asked == ["title_page", "accepted_title"]
    assert title_page_current(spanish)
    asked = AIRun.objects.get(prompt_template__name="literary-accepted-title")
    assert asked.model_configuration.model == "other-model"
    assert asked.request_payload["body"]["reasoning"] == {"effort": "low"}


def test_a_remembered_title_no_library_was_asked_about_says_who_is_sure_of_it(spanish):
    Edition.objects.filter(pk=spanish.pk).update(language="uk")
    run = named(spanish, Provider(certainty="sure"))

    assert spanish.title == "El conventillo"
    assert "other-model is sure of it" in spanish.title_settled
    assert run.summary["title_records"] is None


@pytest.mark.parametrize(
    ("provider", "check"),
    [
        # the same words: the title page's stay as they are written
        (Provider(named="El Cortijo", certainty="sure"), "known"),
        # it knows of no translation, or only guesses
        (Provider(named="", certainty="unsure"), "no published title"),
        (Provider(certainty="unsure"), "no published title"),
    ],
)
def test_a_title_nothing_speaks_against_stays(monkeypatch, spanish, provider, check):
    shelf(monkeypatch, {})
    run = named(spanish, provider)

    assert spanish.title == "El cortijo"
    assert not spanish.title_settled
    assert run.summary["title_check"] == check


def test_a_question_nobody_answered_holds_nothing_back_and_is_asked_again(
    monkeypatch, settings, spanish
):
    run = named(spanish, Provider(named=None))
    assert (spanish.title, run.summary["title_check"]) == ("El cortijo", "not answered")

    settings.FACTORY_ENABLED, settings.FACTORY_LIVE_FROM = True, ""
    assert retry_unanswered() == []  # not the same day
    PipelineRun.objects.filter(pk=run.pk).update(
        finished_at=run.finished_at - timedelta(days=1, hours=1)
    )
    assert [again.pk for again in retry_unanswered()] == [run.pk]
    # the library is silent this time: what the model said is kept, and nothing is settled
    provider = Provider()
    run_metadata_translation(str(run.id), provider=provider)
    spanish.refresh_from_db()
    run.refresh_from_db()
    assert (spanish.title, run.summary["title_check"]) == ("El cortijo", "not answered")

    shelf(monkeypatch, {"El conventillo": 7})
    run_metadata_translation(str(queue_metadata_translation(str(spanish.id)).id), provider=provider)
    spanish.refresh_from_db()
    assert spanish.title == "El conventillo"
    # neither the title page nor the title was paid for twice
    assert provider.asked == ["accepted_title"]
    assert queue_metadata_translation(str(spanish.id)).status == "succeeded"


FOUND = ("El conventillo", "Nova, 1943", "https://example.org/conventillo")


@pytest.mark.parametrize(
    ("language", "counts", "certainty", "searched"),
    [
        # no library for the language: the model's own doubt decides
        ("uk", {}, "sure", False),
        ("uk", {}, "likely", True),
        ("uk", {}, "unsure", True),
        # the library has the title, or has neither it nor ours
        ("es", {"El conventillo": 1}, "likely", False),
        ("es", {}, "sure", True),
    ],
)
def test_a_title_is_looked_up_only_where_it_is_unclear(
    monkeypatch, spanish, language, counts, certainty, searched
):
    shelf(monkeypatch, counts)
    Edition.objects.filter(pk=spanish.pk).update(language=language)
    provider = Provider(certainty=certainty, published=FOUND)

    named(spanish, provider)

    assert ("published_title" in provider.asked) is searched
    assert spanish.title == "El conventillo"


def test_a_published_title_found_on_the_web_goes_before_what_the_model_remembers(spanish):
    Edition.objects.filter(pk=spanish.pk).update(language="uk")
    run = named(spanish, Provider(named="La colmena", published=FOUND))

    assert spanish.title == "El conventillo"
    assert "Nova, 1943 (https://example.org/conventillo)" in spanish.title_settled
    assert run.summary["title_check"] == "replaced"
    assert run.summary["title_found_in"] == "Nova, 1943 (https://example.org/conventillo)"
    asked = AIRun.objects.get(prompt_template__name="literary-published-title")
    assert asked.model_configuration.model == "searching-model"


@pytest.mark.parametrize("published", [(), ("El conventillo", "Nova, 1943", "")])
def test_a_title_no_page_shows_is_not_a_published_one(spanish, published):
    Edition.objects.filter(pk=spanish.pk).update(language="uk")
    run = named(spanish, Provider(named="", certainty="unsure", published=published))

    assert (spanish.title, run.summary["title_check"]) == ("El cortijo", "no published title")


def test_our_title_found_on_a_published_book_is_a_known_one(spanish):
    Edition.objects.filter(pk=spanish.pk).update(language="uk")
    ours = ("El cortijo", *FOUND[1:])
    run = named(spanish, Provider(named="", certainty="unsure", published=ours))

    assert (spanish.title, run.summary["title_check"]) == ("El cortijo", "known")
    assert not spanish.title_settled


def test_a_search_that_did_not_answer_is_made_again_and_the_first_answer_kept(spanish):
    Edition.objects.filter(pk=spanish.pk).update(language="uk")
    run = named(spanish, Provider(published=None))
    assert (spanish.title, run.summary["title_check"]) == ("El cortijo", "not answered")

    provider = Provider(published=FOUND)
    named(spanish, provider)

    assert spanish.title == "El conventillo"
    assert provider.asked == ["published_title"]


def test_with_no_model_to_search_the_remembered_title_stands(settings, spanish):
    settings.TITLE_SEARCH_SEAT = ""
    Edition.objects.filter(pk=spanish.pk).update(language="uk")
    provider = Provider()
    named(spanish, provider)

    assert spanish.title == "El conventillo"
    assert "published_title" not in provider.asked


def test_with_no_model_named_nothing_is_asked(settings, spanish):
    settings.ACCEPTED_TITLE_SEAT = ""
    provider = Provider()

    run = named(spanish, provider)

    assert (spanish.title, provider.asked) == ("El cortijo", ["title_page"])
    assert "title_check" not in run.summary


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
