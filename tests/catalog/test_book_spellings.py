"""The spellings of the published books, as the host's nightly word list asks for them."""

import json
from io import StringIO

import pytest
from django.core.management import call_command

from almonium_studio.catalog.management.commands.book_spellings import spellings
from almonium_studio.catalog.models import Chapter, ContentBlock, Edition, Work


def test_a_capital_that_opens_a_sentence_is_told_from_one_inside_it():
    found = spellings(["Harker left. “Dreary Harker!” said he.", "The half-open door"])
    assert found["Harker"] == [2, 1] and found["Dreary"] == [1, 1] and found["The"] == [1, 1]
    assert found["half-open"] == [1, 0] and found["left"] == [1, 0]


def _edition(slug, text, *, work=None, status=Edition.Status.PUBLISHED, visibility="public"):
    work = work or Work.objects.create(
        slug=slug, title=slug, author="A", original_language="en", visibility=visibility
    )
    edition = Edition.objects.create(
        work=work, slug=slug, title=slug, author="A", language="en", status=status
    )
    for sequence, (role, words) in enumerate(
        ((Chapter.AnalysisRole.BODY, text), ("back", "Notes")), 1
    ):
        chapter = Chapter.objects.create(edition=edition, sequence=sequence, analysis_role=role)
        ContentBlock.objects.create(
            edition=edition,
            chapter=chapter,
            block_id=f"p{sequence}",
            sequence=1,
            block_type=ContentBlock.BlockType.PARAGRAPH,
            text=words,
        )
    return work


@pytest.mark.django_db
def test_only_the_story_of_published_public_books_is_counted_and_a_book_counts_once():
    work = _edition("one", "a lamp and a lamp")
    _edition("one-b1", "a lamp", work=work)
    _edition("two", "a lamp")
    _edition("draft", "a candle", status=Edition.Status.DRAFT)
    _edition("mine", "a secret", visibility="private")
    out = StringIO()
    call_command("book_spellings", language="en", stdout=out)
    told = json.loads(out.getvalue())
    assert told["texts"] == 3 and told["words"]["lamp"] == [4, 0, 2]
    assert not {"candle", "secret", "Notes"} & set(told["words"])


@pytest.fixture
def book_setup(client, monkeypatch):
    from django.contrib.auth import get_user_model

    monkeypatch.setenv("ALMONIUM_STUDIO_PUBLISHER_SECRET", "book-test")
    _edition("oz", "In Kansas lived Dorothy. Aunt Em called Dorothy.")
    client.force_login(get_user_model().objects.create_user("editor", is_staff=True))
    return Edition.objects.get(slug="oz")


@pytest.mark.django_db
def test_sync_is_one_public_book_not_a_language_and_does_not_start_a_full_list(client, book_setup):
    from django.urls import reverse

    from almonium_studio.catalog.models import BookDictionaryRun, LexiconWriter
    from almonium_studio.dictionary import lexicon_writers

    _edition("other", "Alice in Wonderland.")
    writer = LexiconWriter.objects.create(
        language="en", account="one", word_list="books", last_line="done"
    )
    url = reverse("catalog:sync-book-dictionary", args=[book_setup.id])
    assert client.get(url).status_code == 405
    assert client.post(url).status_code == 302
    assert client.post(url).status_code == 302
    run = BookDictionaryRun.objects.get()
    assert run.words and run.names and not run.resume_list
    assert f"--book-run {run.pk}" in lexicon_writers.desired()[0]["env"]
    assert lexicon_writers.desired()[0]["run"]
    endpoint = f"/api/v1/internal/book-dictionary/{run.pk}/"
    assert client.get(endpoint).status_code == 403
    headers = {"HTTP_X_ALMONIUM_STUDIO_SECRET": "book-test"}
    result = client.get(endpoint, **headers)
    assert result.status_code == 200
    assert result.json()["spellings"]["Dorothy"] == [2, 0, 1]
    assert not {"Notes", "Alice"} & result.json()["spellings"].keys()
    payload = dict(candidates=2, refused=0, failed=1)
    for _ in range(2):
        assert (
            client.post(endpoint, payload, content_type="application/json", **headers).status_code
            == 200
        )
    writer.refresh_from_db()
    assert not writer.running and writer.last_line == "done"
    run.refresh_from_db()
    assert run.finished_at and "1 failed" in run.summary
    assert not client.get(endpoint, **headers).json()["active"]


@pytest.mark.django_db
def test_book_sync_keeps_writer_switches_and_quota_limits(book_setup):
    from almonium_studio.catalog.models import BookDictionaryRun, LexiconWriter, PlanAccountPause
    from almonium_studio.dictionary import book_sync, lexicon_writers

    books = LexiconWriter.objects.create(
        language="en", account="one", word_list="books", running=True
    )
    names = LexiconWriter.objects.create(language="en", account="two", word_list="booknames")
    PlanAccountPause.objects.create(provider="claude-code", account="one", note="weekly limit")
    assert book_sync.request_sync(book_setup, "editor") == 1
    run = BookDictionaryRun.objects.get()
    assert run.writer == books and run.words and not run.names
    assert not any(w["run"] for w in lexicon_writers.desired())
    assert not names.book_runs.exists()
    book_sync.finish(run, "ok")
    books.refresh_from_db()
    assert books.running and "--book-run" not in lexicon_writers.env_text(books)


@pytest.mark.django_db
def test_books_queue_in_order_and_a_finished_names_writer_returns_to_idle(book_setup):
    from almonium_studio.catalog.models import LexiconWriter
    from almonium_studio.dictionary import book_sync, lexicon_writers

    _edition("other", "Alice in Wonderland.")
    writer = LexiconWriter.objects.create(
        language="en", account="antigravity-cli", word_list="names", last_line="done"
    )
    assert book_sync.request_sync(book_setup, "editor") == 1
    assert book_sync.request_sync(Edition.objects.get(slug="other"), "editor") == 1
    first, second = writer.book_runs.order_by("pk")
    assert not first.words and first.names and not second.resume_list
    assert f"--book-run {first.pk}" in lexicon_writers.desired()[0]["env"]
    book_sync.finish(first, "ok")
    assert f"--book-run {second.pk}" in lexicon_writers.desired()[0]["env"]
    book_sync.finish(second, "ok")
    assert not lexicon_writers.desired()[0]["run"]


@pytest.mark.django_db
def test_private_unpublished_and_anonymous_book_sync_requests_are_refused(client, book_setup):
    from django.urls import reverse

    from almonium_studio.catalog.models import BookDictionaryRun

    _edition("mine", "Someone else's text", visibility="private")
    _edition("draft", "Wait", status=Edition.Status.DRAFT)
    for edition in Edition.objects.exclude(pk=book_setup.pk):
        assert (
            client.post(reverse("catalog:sync-book-dictionary", args=[edition.id])).status_code
            == 404
        )
    client.logout()
    assert (
        client.post(reverse("catalog:sync-book-dictionary", args=[book_setup.id])).status_code
        == 302
    )
    assert not BookDictionaryRun.objects.exists()


@pytest.mark.django_db
def test_removing_a_queued_book_cannot_start_an_entire_language(client, book_setup):
    from almonium_studio.catalog.models import LexiconWriter
    from almonium_studio.dictionary import book_sync, lexicon_writers

    writer = LexiconWriter.objects.create(
        language="en", account="one", word_list="books", last_line="done"
    )
    assert book_sync.request_sync(book_setup, "editor") == 1
    run = writer.book_runs.get()
    book_setup.delete()
    assert f"--book-run {run.pk}" in lexicon_writers.desired()[0]["env"]
    endpoint = f"/api/v1/internal/book-dictionary/{run.pk}/"
    headers = {"HTTP_X_ALMONIUM_STUDIO_SECRET": "book-test"}
    assert client.get(endpoint, **headers).json() == {"active": False, "empty": True}
    client.post(endpoint, {"empty": True}, content_type="application/json", **headers)
    assert not lexicon_writers.desired()[0]["run"]


@pytest.mark.django_db
def test_astra_book_request_keeps_the_edition_separate_from_the_batch_list(book_setup, settings):
    from almonium_studio.catalog.models import LexiconWriter
    from almonium_studio.dictionary import book_sync, lexicon_writers

    settings.LEXICON_PUBLISH_TARGETS = ["dictionary"]
    settings.AI_PLANS = "codex"
    settings.LEXICON_GATEWAY_URL = "https://studio.example/api/v1"
    settings.CODEX_HOMES = ["/plans/home"]
    writer = LexiconWriter.objects.create(
        language="en",
        account="codex",
        model=lexicon_writers.ASTRA,
        word_list="booknames",
        running=True,
    )
    assert book_sync.request_sync(book_setup, "editor") == 1
    run = writer.book_runs.get()
    row = lexicon_writers.desired()[0]
    assert row["run"] and f"--book-run {run.pk}" in row["env"]
    assert "--batch-size" not in row["env"]
    book_sync.finish(run, "ok")
    assert "--batch-size 8" in lexicon_writers.desired()[0]["env"]
