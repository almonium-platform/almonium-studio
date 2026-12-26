from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from almonium_studio.catalog.models import Edition, PipelineRun, PreparedBookQueue, Work
from almonium_studio.productions.book_queues import Goal, unfinished_sources
from almonium_studio.productions.production import VERSION

pytestmark = pytest.mark.django_db


def original(slug, **kwargs):
    work = Work.objects.create(title=slug, slug=slug, author="Writer", **kwargs)
    return Edition.objects.create(work=work, slug=slug, language="en")


def test_a_reading_copy_is_a_source_like_any_other():
    full, light = original("full"), original("light")
    # as another Studio published it: the text and what its readers are shown
    Edition.objects.filter(pk=light.pk).update(
        reader_supplements={"chapters": [], "provisional_level": False}, working_copy=False
    )

    assert unfinished_sources(Goal.FINAL) == [full.pk, light.pk]


def test_snapshot_membership_and_order():
    first, second = original("first"), original("second")
    original("already-final", adapts_to="B1")
    original("private", visibility="private")
    call_command("book_queue", "prepare", "Current", "--goal", "final")
    assert PreparedBookQueue.objects.get(name="Current").edition_ids == [
        str(first.pk),
        str(second.pk),
    ]
    original("late")
    call_command(
        "book_queue",
        "prepare",
        "My picks",
        "--goal",
        "final",
        "--pick",
        "second",
        str(first.pk),
        "second",
    )
    assert PreparedBookQueue.objects.get(name="My picks").edition_ids == [
        str(second.pk),
        str(first.pk),
    ]
    with pytest.raises(CommandError):
        call_command("book_queue", "prepare", "Current", "--goal", "final")
    with pytest.raises(CommandError):
        call_command("book_queue", "prepare", "Invalid", "--goal", "started", "--pick", "private")
    out = StringIO()
    call_command("book_queue", "show", "Current", stdout=out)
    assert "late" not in out.getvalue()
    assert not PipelineRun.objects.exists()


def test_requested_begun_and_finished_tracks():
    source = original("source")
    state = {"levels": ["B2"], "languages": ["fr"], "starts": {"book B2": 1}}
    run = PipelineRun.objects.create(edition=source, processor_version=VERSION, summary=state)
    assert unfinished_sources(Goal.STARTED) == [source.pk]
    assert unfinished_sources(Goal.ADAPTATIONS) == [source.pk]
    assert unfinished_sources(Goal.TRANSLATIONS) == [source.pk]
    run.summary["outcomes"] = {"B2": {"outcome": "not reached"}}
    run.save()
    assert unfinished_sources(Goal.STARTED) == []
    assert unfinished_sources(Goal.ADAPTATIONS) == []
    assert unfinished_sources(Goal.TRANSLATIONS) == [source.pk]
    Edition.objects.create(
        work=source.work,
        source_edition=source,
        edition_type="machine_translation",
        slug="fr",
        language="fr",
        status="review",
    )
    assert unfinished_sources(Goal.STARTED) == [source.pk]


def test_staff_picks_and_reviews_sources(admin_client, client):
    from django.urls import reverse

    path = reverse("catalog:book-queues")
    assert client.get(path).status_code == 302
    edition = original("original")
    assert admin_client.get(path).status_code == 200
    data = {"name": "Selected", "goal": "adaptations", "selection": "pick"}
    assert b"Pick at least one" in admin_client.post(path, data).content
    response = admin_client.post(path, {**data, "edition": [edition.pk]}, follow=True)
    assert response.status_code == 200
    assert b"Hand-picked" in response.content
    assert reverse("catalog:edition-detail", args=[edition.pk]).encode() in response.content
    assert not PipelineRun.objects.exists()


def test_prepare_unimported_work(admin_client, monkeypatch):
    import json
    from uuid import uuid4

    from django.urls import reverse

    from almonium_studio.catalog import book_references

    pk = str(uuid4())
    hit = {"id": pk, "title": "Unimported", "author": "Writer", "year": 1888}
    monkeypatch.setenv("ALMONIUM_API_URL", "http://product/v1")
    monkeypatch.setattr(book_references, "urlopen", lambda *a, **kw: StringIO(json.dumps([hit])))
    result = admin_client.get(reverse("catalog:book-queue-search"), {"q": "Writer"}).json()
    token = result["hits"][0]["token"]
    data = {
        "name": "Next books",
        "goal": "import",
        "selection": "pick",
        "catalogue": [token, token],
        "identifiers": "q42 Q42 gutenberg:11",
    }
    response = admin_client.post(reverse("catalog:book-queues"), data, follow=True)
    assert response.status_code == 200
    queue = PreparedBookQueue.objects.get(name="Next books")
    assert [(row["kind"], row["id"]) for row in queue.book_references] == [
        ("catalogue", pk),
        ("wikidata", "Q42"),
        ("gutenberg", "11"),
    ]
    assert queue.member_count == 3
    assert b"Unimported" in response.content
    assert not Edition.objects.exists() and not PipelineRun.objects.exists()
    with pytest.raises(ValueError):
        book_references.catalogue_picks(["tampered"])


# --- bringing an import list in for the shelf alone -------------------------------


def reservation(title="Carmilla", number=10007):
    import uuid

    return {
        "preparationId": str(uuid.uuid4()),
        "title": title,
        "author": "Sheridan Le Fanu",
        "publicationYear": 1872,
        "language": "en",
        "source": {
            "kind": "gutenberg",
            "pageUrl": f"https://www.gutenberg.org/ebooks/{number}",
            "downloadUrl": f"https://www.gutenberg.org/ebooks/{number}.epub3.images",
        },
        "fallbacks": [
            {
                "kind": "wikisource",
                "pageUrl": "https://en.wikisource.org/wiki/Carmilla",
                "downloadUrl": "https://ws-export.wmcloud.org/?lang=en&page=Carmilla&format=epub-3",
            }
        ],
    }


def import_list(*ids):
    from almonium_studio.productions.book_queues import prepare

    return prepare(
        "Short and famous",
        "import",
        [],
        books=[{"kind": "catalogue", "id": pk, "title": f"Book {pk}"} for pk in ids]
        + [{"kind": "gutenberg", "id": "84"}],
    )


@pytest.fixture
def almonium(monkeypatch):
    """Almonium's answers to the shelf reservation by catalogue id, and the downloads queued."""

    from almonium_studio.publishing import publication
    from almonium_studio.sources import tasks as sources_tasks

    answers: dict = {}
    downloads: list[str] = []

    def post(path, payload, *, failure):
        if path == "/internal/books/catalog/years":
            answer = answers.get("year:" + payload["catalogWorkId"])
            if isinstance(answer, Exception):
                raise answer
            answers.setdefault("years", []).append(payload)
            return {"publicationYear": payload["publicationYear"], "taken": True}
        assert path == "/internal/books/factory/shelf"
        answer = answers[payload["catalogWorkId"]]
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(publication, "_signed_post", post)
    monkeypatch.setattr(
        sources_tasks.download_source_edition,
        "delay",
        lambda edition_id: downloads.append(edition_id),
    )
    return answers, downloads


def test_bringing_a_list_in_starts_shelf_only_downloads_and_keeps_what_was_refused(
    almonium, django_capture_on_commit_callbacks
):
    from almonium_studio.catalog.models import SourceDownload
    from almonium_studio.productions.book_queues import bring_in, shelf_progress
    from almonium_studio.publishing.publication import PublicationRefused

    answers, downloads = almonium
    answers["a"] = reservation()
    answers["b"] = PublicationRefused("This one is on the shelf already.")
    queue = import_list("a", "b")

    with django_capture_on_commit_callbacks(execute=True):
        bring_in(queue)

    download = SourceDownload.objects.get()
    assert download.shelf_only and not download.live and download.production == {}
    assert str(download.external_id) == answers["a"]["preparationId"]
    assert [fallback["source_kind"] for fallback in download.fallbacks] == ["wikisource"]
    assert downloads == [str(download.edition_id)]
    assert [state for _, _, state in shelf_progress(queue)] == [
        "Arriving",
        "Not brought in: This one is on the shelf already.",
        "Not brought in: Only a catalogue work can be brought in this way.",
    ]

    # a second call asks Almonium about nothing it already has an answer for
    answers.clear()
    with django_capture_on_commit_callbacks(execute=True):
        bring_in(queue)
    assert SourceDownload.objects.count() == 1


def yearless_list(*ids):
    from almonium_studio.productions.book_queues import prepare

    return prepare(
        "No year in the catalogue",
        "import",
        [],
        books=[
            {
                "kind": "catalogue",
                "id": pk,
                "title": "Ревизор",
                "author": "Nikolai Gogol",
                "language": "ru",
                "year": None,
            }
            for pk in ids
        ],
    )


def test_a_work_with_no_year_waits_for_the_models_then_is_brought_in_with_theirs(
    almonium, monkeypatch, django_capture_on_commit_callbacks
):
    from almonium_studio.catalog.models import SourceDownload
    from almonium_studio.productions import publication_year
    from almonium_studio.productions.book_queues import bring_in, shelf_progress

    answers, _ = almonium
    answers["a"] = reservation()
    said = [(None, publication_year.WAITING)]
    monkeypatch.setattr(publication_year, "find", lambda ref: said[0])
    queue = yearless_list("a")

    # the models have not answered: nothing is asked of Almonium and the book is not refused
    with django_capture_on_commit_callbacks(execute=True):
        assert bring_in(queue) == {}
    assert not SourceDownload.objects.exists()
    assert [state for _, _, state in shelf_progress(queue)] == [""]

    said[0] = (1836, "")
    with django_capture_on_commit_callbacks(execute=True):
        bring_in(queue)
    assert answers["years"] == [{"catalogWorkId": "a", "publicationYear": 1836}]
    assert SourceDownload.objects.count() == 1


def test_a_year_the_models_or_almonium_do_not_stand_behind_keeps_the_book_out(
    almonium, monkeypatch, django_capture_on_commit_callbacks
):
    from almonium_studio.catalog.models import SourceDownload
    from almonium_studio.productions import publication_year
    from almonium_studio.productions.book_queues import bring_in
    from almonium_studio.publishing.publication import PublicationRefused

    answers, _ = almonium
    answers["year:b"] = PublicationRefused("The year 1952 does not fit the author's life.")
    found = {"a": (None, "The models asked disagree: 1836 and 1842."), "b": (1952, "")}
    monkeypatch.setattr(publication_year, "find", lambda ref: found[ref["id"]])
    queue = yearless_list("a", "b")

    with django_capture_on_commit_callbacks(execute=True):
        outcomes = bring_in(queue)

    assert outcomes["catalogue:a"] == {"refused": "The models asked disagree: 1836 and 1842."}
    assert outcomes["catalogue:b"] == {"refused": "The year 1952 does not fit the author's life."}
    assert not SourceDownload.objects.exists()


def test_the_year_stands_only_when_two_models_are_sure_of_the_same_one(monkeypatch):
    from almonium_studio.productions import publication_year
    from almonium_studio.productions.publication_year import WAITING, Year, find

    said = {}
    monkeypatch.setattr(
        publication_year,
        "seats",
        lambda: ["claude-code:claude-opus-5-6:medium", "codex:gpt:medium"],
    )
    monkeypatch.setattr(publication_year, "_answer", lambda request: said[request["seat"][:5]])
    ref = {"id": "a", "title": "Ревизор", "author": "Nikolai Gogol", "language": "ru", "year": None}

    said.update(claud=Year(year=1836, sure=True), codex=None)
    assert find(ref) == (None, WAITING)
    said.update(codex=Year(year=1836, sure=True))
    assert find(ref) == (1836, "")
    said.update(codex=Year(year=1842, sure=True))
    assert find(ref)[0] is None and "1836 and 1842" in find(ref)[1]
    said.update(codex=Year(year=None, sure=False))
    assert find(ref)[0] is None and "not sure" in find(ref)[1]


def test_a_question_nobody_answered_yet_is_sent_to_the_plan_workers(monkeypatch):
    from almonium_studio.productions import publication_year
    from almonium_studio.spending import outside_calls

    sent = []
    monkeypatch.setattr(outside_calls, "queue", sent.append)
    ref = {"id": "a", "title": "Ревизор", "author": "Nikolai Gogol", "language": "ru", "year": None}

    assert publication_year.find(ref) == (None, publication_year.WAITING)

    assert [request["seat"].split(":")[0] for request in sent] == ["claude-code", "codex"]
    assert all(request["purpose"] == "publication_year" for request in sent)
    assert '"Ревизор"' in sent[0]["input"] and "instructions" in sent[0]


def test_the_catalogue_import_is_started_and_read_from_a_shell(monkeypatch, capsys):
    from django.core.management import call_command

    from almonium_studio.catalog.management.commands import catalogue_import

    asked = []
    run = {
        "state": "RUNNING",
        "startedAt": "2026-12-26T03:40:00Z",
        "finishedAt": None,
        "works": 0,
        "titles": 0,
        "linked": 0,
        "error": None,
    }
    monkeypatch.setattr(
        catalogue_import,
        "_signed_post",
        lambda path, payload, *, failure: asked.append(path) or run,
    )

    call_command("catalogue_import")
    call_command("catalogue_import", "--last")

    assert asked == ["/internal/books/catalog/import", "/internal/books/catalog/import/last"]
    assert "RUNNING · started 2026-12-26T03:40:00Z · finished not yet" in capsys.readouterr().out


def test_a_call_starts_no_more_than_its_limit_and_the_next_goes_on(
    almonium, django_capture_on_commit_callbacks
):
    from almonium_studio.catalog.models import SourceDownload
    from almonium_studio.productions.book_queues import bring_in

    answers, _ = almonium
    for number, pk in enumerate("abc"):
        answers[pk] = reservation(f"Book {pk}", 100 + number)
    queue = import_list("a", "b", "c")

    with django_capture_on_commit_callbacks(execute=True):
        bring_in(queue, limit=2)
    assert SourceDownload.objects.count() == 2
    with django_capture_on_commit_callbacks(execute=True):
        bring_in(queue, limit=2)
    assert SourceDownload.objects.count() == 3


def test_a_book_almonium_could_not_be_asked_about_is_tried_again(almonium):
    from almonium_studio.catalog.models import SourceDownload
    from almonium_studio.productions.book_queues import bring_in
    from almonium_studio.publishing.publication import PublicationError

    answers, _ = almonium
    answers["a"] = PublicationError("The work could not be reserved: timed out.")
    queue = import_list("a")

    assert "catalogue:a" not in bring_in(queue)
    answers["a"] = reservation()
    assert "edition" in bring_in(queue)["catalogue:a"]
    assert SourceDownload.objects.count() == 1


def test_only_a_list_of_books_to_bring_in_is_brought_in(almonium):
    from almonium_studio.productions.book_queues import bring_in

    original("kept")
    call_command("book_queue", "prepare", "Finals", "--goal", "final")
    with pytest.raises(ValueError, match="Only a list of books to bring in"):
        bring_in(PreparedBookQueue.objects.get(name="Finals"))
    with pytest.raises(CommandError):
        call_command("book_queue", "bring-in", "Finals")


def test_the_lists_page_brings_in_and_shows_what_came_of_each_book(
    almonium, client, django_user_model, django_capture_on_commit_callbacks
):
    from django.urls import reverse

    answers, _ = almonium
    answers["a"] = reservation()
    queue = import_list("a")
    client.force_login(django_user_model.objects.create_user("editor", is_staff=True))

    page = client.get(reverse("catalog:book-queue", args=[queue.pk]))
    assert "Bring in the next 25, text only" in page.content.decode()

    with django_capture_on_commit_callbacks(execute=True):
        response = client.post(reverse("catalog:book-queue-bring-in", args=[queue.pk]))
    assert response.status_code == 302
    assert "Arriving" in client.get(reverse("catalog:book-queue", args=[queue.pk])).content.decode()


def test_a_dated_list_is_left_alone_before_its_day_and_brought_in_by_the_timer_on_it(
    almonium, monkeypatch, django_capture_on_commit_callbacks
):
    from datetime import date

    from almonium_studio.catalog.models import SourceDownload
    from almonium_studio.productions import book_queues

    answers, downloads = almonium
    answers["a"] = reservation()
    queue = import_list("a")
    book_queues.set_day(queue, "2027-01-01")
    monkeypatch.setattr(book_queues, "_today", lambda: date(2026, 12, 31))

    # Almonium would refuse a book that is not free yet, and a refusal stands: it is not asked
    with pytest.raises(ValueError, match="brought in by itself on 1 January 2027"):
        book_queues.bring_in(queue)
    with pytest.raises(CommandError):
        call_command("book_queue", "bring-in", queue.name)
    assert book_queues.bring_in_due() == {}
    assert not SourceDownload.objects.exists()

    monkeypatch.setattr(book_queues, "_today", lambda: date(2027, 1, 1))
    with django_capture_on_commit_callbacks(execute=True):
        told = book_queues.bring_in_due()

    assert list(told) == [queue.name] and "edition" in told[queue.name]["catalogue:a"]
    assert len(downloads) == 1 and SourceDownload.objects.get().shelf_only
    # the next pass finds nothing left to ask for
    answers.clear()
    with django_capture_on_commit_callbacks(execute=True):
        assert book_queues.bring_in_due() == {}
    assert SourceDownload.objects.count() == 1


def test_a_book_refused_on_its_day_is_an_error_in_the_log(almonium, monkeypatch, caplog):
    from datetime import date

    from almonium_studio.productions import book_queues
    from almonium_studio.publishing.publication import PublicationRefused

    answers, _ = almonium
    answers["a"] = PublicationRefused("That text is under copyright where we make books.")
    queue = import_list("a")
    book_queues.set_day(queue, "2027-01-01")
    monkeypatch.setattr(book_queues, "_today", lambda: date(2027, 1, 1))

    with caplog.at_level("ERROR"):
        book_queues.bring_in_due()

    # one error for each book that did not come (the list's Gutenberg number is the other)
    said = [record.getMessage() for record in caplog.records if record.levelname == "ERROR"]
    assert len(said) == 2 and all(queue.name in line for line in said)
    assert "catalogue:a was not brought in: That text is under copyright" in said[0]
    # said once: the refusal stands and the next pass does not ask or say it again
    caplog.clear()
    with caplog.at_level("ERROR"):
        assert book_queues.bring_in_due() == {}
    assert not caplog.records


def test_a_list_with_no_day_is_never_brought_in_by_the_timer(almonium):
    from almonium_studio.catalog.models import SourceDownload
    from almonium_studio.productions import book_queues

    answers, _ = almonium
    answers["a"] = reservation()
    import_list("a")

    assert book_queues.bring_in_due() == {}
    assert not SourceDownload.objects.exists()


def test_the_lists_page_sets_the_day_and_offers_no_button_before_it(
    almonium, client, django_user_model
):
    from django.urls import reverse

    queue = import_list("a")
    client.force_login(django_user_model.objects.create_user("editor", is_staff=True))
    address = reverse("catalog:book-queue", args=[queue.pk])

    client.post(reverse("catalog:book-queue-day", args=[queue.pk]), {"day": "2099-01-01"})
    page = client.get(address).content.decode()
    assert "Brought in by itself on 1 January 2099" in page
    assert "Bring in the next 25" not in page

    client.post(reverse("catalog:book-queue-day", args=[queue.pk]), {"day": ""})
    queue.refresh_from_db()
    assert queue.bring_in_from is None
    assert "Bring in the next 25" in client.get(address).content.decode()


def test_a_book_served_as_book_n_gets_an_address_from_its_title(monkeypatch):
    work = Work.objects.create(
        title="Преступление и наказание", slug="book-28", author="Writer", original_language="ru"
    )
    source = Edition.objects.create(
        work=work, slug="book-28-ru-original", language="ru", status=Edition.Status.PUBLISHED
    )
    level = Edition.objects.create(
        work=work,
        slug="book-28-ru-original-b1",
        language="ru",
        source_edition=source,
        edition_type=Edition.EditionType.ADAPTATION,
    )
    sent = []
    monkeypatch.setattr(
        "almonium_studio.catalog.management.commands.readdress.withdraw_from_almonium",
        lambda edition: sent.append(("down", edition.slug)),
    )
    monkeypatch.setattr(
        "almonium_studio.catalog.management.commands.readdress.publish_edition.run",
        lambda pk: sent.append(("up", Edition.objects.get(pk=pk).slug)),
    )

    call_command("readdress")
    assert Work.objects.get(pk=work.pk).slug == "book-28" and not sent

    call_command("readdress", "--apply")
    source.refresh_from_db(), level.refresh_from_db()
    assert Work.objects.get(pk=work.pk).slug == "prestuplenie-i-nakazanie"
    assert source.slug == "prestuplenie-i-nakazanie-ru-original"
    assert level.slug == "prestuplenie-i-nakazanie-ru-original-b1"
    assert source.status == Edition.Status.READY  # until the publication that follows
    assert sent == [
        ("down", "book-28-ru-original"),
        ("up", "prestuplenie-i-nakazanie-ru-original"),
    ]
