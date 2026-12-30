"""The product API asks for a public-domain text by its link on Gutenberg or Wikisource."""

from __future__ import annotations

import io
import uuid
import zipfile
from urllib.error import HTTPError, URLError

import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework.test import APIClient

from almonium_studio.catalog import content_hashes, tasks
from almonium_studio.catalog.models import (
    Edition,
    PipelineRun,
    QAWarning,
    SourceDownload,
    Work,
)
from almonium_studio.ingest.source import ingest_source
from almonium_studio.publishing import gate
from almonium_studio.publishing import tasks as publishing_tasks
from almonium_studio.sources import source_download, standard_ebooks
from almonium_studio.sources import tasks as sources_tasks
from almonium_studio.sources.source_download import (
    MAX_BYTES,
    USER_AGENT,
    DownloadRefused,
    check_download_url,
)

pytestmark = pytest.mark.django_db

SECRET = "test-shared-secret"
HEADERS = {"HTTP_X_ALMONIUM_STUDIO_SECRET": SECRET}
ENDPOINT = "/api/v1/internal/source-ingests/"
GUTENBERG_EPUB = "https://www.gutenberg.org/ebooks/84.epub3.images"
GUTENBERG_CACHE = "https://www.gutenberg.org/cache/epub/84/pg84-images-3.epub"
EXPORT = "https://ws-export.wmcloud.org/?lang=fr&page=Guerre_et_Paix&format=epub-3"
# over MIN_BYTES: a smaller file is refused as an audiobook's track list
EPUB_BYTES = b"PK\x03\x04" + b"epub body" * 3_000
ELTEC = (
    "https://raw.githubusercontent.com/COST-ELTeC/ELTeC-ukr/master/level1/"
    "UKR18831_FrankoZakharBerkut.xml"
)
ELTEC_PAGE = (
    "https://github.com/COST-ELTeC/ELTeC-ukr/blob/master/level1/UKR18831_FrankoZakharBerkut.xml"
)
UKRLIB = "https://www.ukrlib.com.ua/books/getfile.php?tid=907&type=2"
UKRLIB_PAGE = "https://www.ukrlib.com.ua/books/printit.php?tid=907"
UKRLIB_BODY = {"download_url": UKRLIB, "source_kind": "ukrlib", "source_page_url": UKRLIB_PAGE}
ILIBRARY = "https://ilibrary.ru/text/96/index.html"
ILIBRARY_BODY = {"download_url": ILIBRARY, "source_kind": "ilibrary", "source_page_url": ILIBRARY}
ELTEC_BODY = {"download_url": ELTEC, "source_kind": "eltec", "source_page_url": ELTEC_PAGE}


@pytest.fixture(autouse=True)
def shared_secret(monkeypatch, settings, tmp_path):
    monkeypatch.setenv("ALMONIUM_STUDIO_PUBLISHER_SECRET", SECRET)
    settings.MEDIA_ROOT = tmp_path


@pytest.fixture
def queued(monkeypatch):
    """The tasks queued by commit callbacks, instead of a broker."""

    log: list[tuple[str, str]] = []
    monkeypatch.setattr(
        sources_tasks.download_source_edition,
        "delay",
        lambda edition_id: log.append(("download", edition_id)),
    )
    monkeypatch.setattr(
        sources_tasks.process_book_pipeline,
        "delay",
        lambda edition_id: log.append(("pipeline", edition_id)),
    )
    return log


def body(**overrides) -> dict:
    return {
        "external_id": str(uuid.uuid4()),
        "download_url": GUTENBERG_EPUB,
        "source_kind": "gutenberg",
        "source_page_url": "https://www.gutenberg.org/ebooks/84",
        "title": "Frankenstein",
        "author": "Mary Shelley",
        "language": "en",
        "publication_year": 1818,
        **overrides,
    }


class FakeResponse:
    def __init__(self, data: bytes, headers: dict | None = None) -> None:
        self._stream = io.BytesIO(data)
        self.headers = {"Content-Type": "application/epub+zip", **(headers or {})}

    def read(self, size: int = -1) -> bytes:
        return self._stream.read(size)

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        return None


def http_error(url: str, code: int, headers: dict | None = None) -> HTTPError:
    return HTTPError(url, code, "status", headers or {}, io.BytesIO(b""))


def fake_web(monkeypatch, routes: dict[str, object]) -> list:
    """Answer each URL from ``routes``: a response, or an exception to raise."""

    seen: list = []

    def urlopen(request, timeout):
        seen.append(request)
        # an address nobody routed does not exist, as on the web
        answer = routes.get(request.full_url) or http_error(request.full_url, 404)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(source_download, "_open", urlopen)
    return seen


def create(**overrides) -> Edition:
    response = APIClient().post(ENDPOINT, body(**overrides), format="json", **HEADERS)
    assert response.status_code == 202, response.content
    return Edition.objects.select_related("source_download").get(id=response.json()["edition_id"])


# --- the request -------------------------------------------------------------


@pytest.mark.parametrize(
    ("overrides", "field"),
    [
        ({"download_url": "http://www.gutenberg.org/ebooks/84.epub3.images"}, "download_url"),
        ({"download_url": "https://evil.example/ebooks/84.epub3.images"}, "download_url"),
        (
            {"download_url": "https://www.gutenberg.org.evil.example/ebooks/84.epub3.images"},
            "download_url",
        ),
        ({"download_url": "https://www.gutenberg.org:8443/ebooks/84.epub3.images"}, "download_url"),
        ({"download_url": "https://user@www.gutenberg.org/ebooks/84.epub3.images"}, "download_url"),
        ({"download_url": "https://www.gutenberg.org/ebooks/84"}, "download_url"),
        ({"download_url": "https://www.gutenberg.org/ebooks/84.txt.utf-8"}, "download_url"),
        (
            {"download_url": "https://www.gutenberg.org/cache/epub/84/pg85-images-3.epub"},
            "download_url",
        ),
        # The kind and the host must agree.
        ({"download_url": EXPORT}, "download_url"),
        ({"source_kind": "wikisource", "download_url": GUTENBERG_EPUB}, "download_url"),
        (
            {
                "source_kind": "wikisource",
                "download_url": "https://ws-export.wmcloud.org/?lang=fr&page=X&format=pdf-a4",
                "source_page_url": "https://fr.wikisource.org/wiki/X",
            },
            "download_url",
        ),
        (
            {
                "source_kind": "wikisource",
                "download_url": "https://ws-export.wmcloud.org/?format=epub-3",
                "source_page_url": "https://fr.wikisource.org/wiki/X",
            },
            "download_url",
        ),
        ({"source_page_url": "https://evil.example/ebooks/84"}, "source_page_url"),
        ({"source_kind": "archive"}, "source_kind"),
        ({"language": "xx-not-a-language"}, "language"),
    ],
)
def test_a_link_off_the_allowlist_is_refused(overrides, field) -> None:
    response = APIClient().post(ENDPOINT, body(**overrides), format="json", **HEADERS)

    assert response.status_code == 400
    assert field in response.json()
    assert not Edition.objects.exists()


@pytest.mark.parametrize(
    ("url", "kind"),
    [
        (GUTENBERG_EPUB, "gutenberg"),
        ("https://gutenberg.org/ebooks/2600.epub.noimages", "gutenberg"),
        ("https://www.gutenberg.org/ebooks/2600.epub.images", "gutenberg"),
        (GUTENBERG_CACHE, "gutenberg"),
        ("https://www.gutenberg.org/cache/epub/84/pg84.epub", "gutenberg"),
        (EXPORT, "wikisource"),
        ("https://ws-export.wmcloud.org/?lang=en&page=The_Time_Machine&format=epub", "wikisource"),
        (ELTEC, "eltec"),
        (
            "https://raw.githubusercontent.com/COST-ELTeC/ELTeC-deu/master/level1/DEU014.xml",
            "eltec",
        ),
    ],
)
def test_the_approved_links_pass(url, kind) -> None:
    check_download_url(url, kind)


def test_the_service_token_is_required() -> None:
    response = APIClient().post(ENDPOINT, body(), format="json")

    assert response.status_code in (401, 403)
    assert not Edition.objects.exists()


def test_a_request_makes_a_public_edition_that_waits_for_its_download(
    queued, django_capture_on_commit_callbacks
) -> None:
    request = body(
        source_kind="wikisource",
        download_url=EXPORT,
        source_page_url="https://fr.wikisource.org/wiki/Guerre_et_Paix",
        title="Guerre et Paix",
        author="Léon Tolstoï",
        language="fr",
        publication_year=None,
    )
    client = APIClient()

    with django_capture_on_commit_callbacks(execute=True):
        first = client.post(ENDPOINT, request, format="json", **HEADERS)

    assert first.status_code == 202, first.content
    payload = first.json()
    edition = Edition.objects.select_related("work", "source_download").get(
        id=payload["edition_id"]
    )
    assert payload == {
        "edition_id": str(edition.id),
        "slug": edition.slug,
        "status": "queued",
        "phase": "downloading",
        "progress": 0,
        "error": "",
        "published_at": None,
        "published_book_id": None,
        "completed_stages": [],
        "current_stage": None,
        "source": {
            "kind": "wikisource",
            "page_url": "https://fr.wikisource.org/wiki/Guerre_et_Paix",
            "download_url": EXPORT,
        },
    }
    assert edition.work.visibility == Work.Visibility.PUBLIC
    assert edition.work.title == "Guerre et Paix"
    assert edition.author == "Léon Tolstoï"
    assert edition.language == "fr"
    assert edition.external_job_id == uuid.UUID(request["external_id"])
    assert not edition.source_file
    record = edition.source_download
    assert (record.source_kind, record.download_url, record.source_page_url) == (
        "wikisource",
        EXPORT,
        "https://fr.wikisource.org/wiki/Guerre_et_Paix",
    )
    assert record.status == SourceDownload.Status.PENDING
    assert queued == [("download", str(edition.id))]

    # The same id again is the same edition, whatever else the body says.
    second = client.post(ENDPOINT, {**request, "title": "Something else"}, format="json", **HEADERS)
    assert second.status_code == 200
    assert second.json()["edition_id"] == str(edition.id)
    assert Edition.objects.count() == 1

    detail = client.get(f"{ENDPOINT}{edition.id}/", **HEADERS)
    assert detail.status_code == 200
    assert detail.json() == payload


def test_an_id_that_names_another_job_is_a_conflict() -> None:
    work = Work.objects.create(slug="other", title="Other", author="A", original_language="en")
    taken = uuid.uuid4()
    Edition.objects.create(
        slug="other-en", work=work, title="Other", author="A", language="en", external_job_id=taken
    )

    response = APIClient().post(ENDPOINT, body(external_id=str(taken)), format="json", **HEADERS)

    assert response.status_code == 409
    assert Edition.objects.count() == 1


def test_the_detail_serves_only_source_ingests() -> None:
    work = Work.objects.create(slug="other", title="Other", author="A", original_language="en")
    upload = Edition.objects.create(
        slug="other-en", work=work, title="Other", author="A", language="en"
    )

    response = APIClient().get(f"{ENDPOINT}{upload.id}/", **HEADERS)

    assert response.status_code == 404


# --- the download --------------------------------------------------------------


def test_the_worker_follows_the_redirect_attaches_the_file_and_starts_the_pipeline(
    monkeypatch, queued, django_capture_on_commit_callbacks
) -> None:
    edition = create()
    seen = fake_web(
        monkeypatch,
        {
            GUTENBERG_EPUB: http_error(GUTENBERG_EPUB, 302, {"Location": GUTENBERG_CACHE}),
            GUTENBERG_CACHE: FakeResponse(EPUB_BYTES, {"Content-Length": str(len(EPUB_BYTES))}),
        },
    )

    with django_capture_on_commit_callbacks(execute=True):
        sources_tasks.download_source_edition.run(str(edition.id))

    assert [request.full_url for request in seen] == [GUTENBERG_EPUB, GUTENBERG_CACHE]
    assert all(request.get_header("User-agent") == USER_AGENT for request in seen)
    edition.refresh_from_db()
    record = edition.source_download
    record.refresh_from_db()
    with edition.source_file.open("rb") as stored:
        assert stored.read() == EPUB_BYTES
    assert edition.source_file.name.endswith(".epub")
    assert record.status == SourceDownload.Status.DOWNLOADED
    assert record.final_url == GUTENBERG_CACHE
    assert record.size_bytes == len(EPUB_BYTES)
    assert record.attempts == 1
    assert record.downloaded_at is not None
    assert queued == [("pipeline", str(edition.id))]

    status = APIClient().get(f"{ENDPOINT}{edition.id}/", **HEADERS).json()
    assert status["phase"] == "ingesting"

    # A second delivery of the same message does nothing.
    sources_tasks.download_source_edition.run(str(edition.id))
    assert len(seen) == 2


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        (
            http_error(GUTENBERG_EPUB, 302, {"Location": "https://evil.example/x.epub"}),
            "redirected off the approved hosts",
        ),
        (
            http_error(GUTENBERG_EPUB, 302, {"Location": "http://www.gutenberg.org/x.epub"}),
            "redirected off the approved hosts",
        ),
        (http_error(GUTENBERG_EPUB, 404), "HTTP 404"),
        (FakeResponse(b"<html>Not here</html>", {"Content-Type": "text/html"}), "not an EPUB"),
        (FakeResponse(EPUB_BYTES, {"Content-Length": str(MAX_BYTES + 1)}), "limit is 60 MB"),
    ],
)
def test_a_download_that_cannot_become_a_book_fails_the_edition(
    monkeypatch, queued, answer, reason
) -> None:
    edition = create()
    fake_web(monkeypatch, {GUTENBERG_EPUB: answer})

    sources_tasks.download_source_edition.run(str(edition.id))

    edition.refresh_from_db()
    assert edition.status == Edition.Status.FAILED
    assert not edition.source_file
    assert edition.source_download.status == SourceDownload.Status.FAILED
    assert reason in edition.source_download.error
    status = APIClient().get(f"{ENDPOINT}{edition.id}/", **HEADERS).json()
    assert status["phase"] == "failed"
    assert reason in status["error"]
    assert queued == []


def test_a_stream_over_the_cap_is_cut_off(monkeypatch) -> None:
    monkeypatch.setattr(source_download, "MAX_BYTES", 1000)
    fake_web(monkeypatch, {GUTENBERG_EPUB: FakeResponse(b"PK\x03\x04" + b"x" * 2000)})

    with pytest.raises(DownloadRefused, match="over the"):
        source_download.download(GUTENBERG_EPUB, "gutenberg")


def test_an_audiobook_stub_is_refused_as_too_small(monkeypatch) -> None:
    # Gutenberg 19790, Der Schimmelreiter read aloud: a 10 KB EPUB holding the track list
    fake_web(monkeypatch, {GUTENBERG_EPUB: FakeResponse(b"PK\x03\x04" + b"x" * 10_000)})

    with pytest.raises(DownloadRefused, match="too small"):
        source_download.download(GUTENBERG_EPUB, "gutenberg")


def test_one_page_of_a_copy_kept_on_several_may_be_a_story_long(monkeypatch) -> None:
    # Kafka's Ein Landarzt on Wikisource is fourteen pages, some of them a page of print
    fake_web(monkeypatch, {GUTENBERG_EPUB: FakeResponse(b"PK\x03\x04" + b"x" * 10_000)})

    fetched = source_download.download(GUTENBERG_EPUB, "gutenberg", piece=True)

    fetched.path.unlink()
    fake_web(monkeypatch, {GUTENBERG_EPUB: FakeResponse(b"PK\x03\x04" + b"x" * 500)})
    with pytest.raises(DownloadRefused, match="too small"):
        source_download.download(GUTENBERG_EPUB, "gutenberg", piece=True)


def test_a_library_outage_stays_pending_for_the_worker(monkeypatch, queued) -> None:
    edition = create()
    fake_web(monkeypatch, {GUTENBERG_EPUB: http_error(GUTENBERG_EPUB, 503)})

    with pytest.raises(source_download.DownloadUnavailable):
        sources_tasks.download_source_edition.run(str(edition.id))

    edition.refresh_from_db()
    edition.source_download.refresh_from_db()
    assert edition.status == Edition.Status.QUEUED
    assert edition.source_download.status == SourceDownload.Status.PENDING
    assert "HTTP 503" in edition.source_download.error
    assert APIClient().get(f"{ENDPOINT}{edition.id}/", **HEADERS).json()["phase"] == ("downloading")

    fake_web(monkeypatch, {GUTENBERG_EPUB: URLError(TimeoutError("timed out"))})
    with pytest.raises(source_download.DownloadUnavailable):
        sources_tasks.download_source_edition.run(str(edition.id))
    edition.refresh_from_db()
    assert edition.source_download.status == SourceDownload.Status.PENDING
    assert edition.source_download.attempts == 2


# --- the edition page ----------------------------------------------------------


@pytest.fixture
def staff_client():
    user = get_user_model().objects.create_user("editor", "editor@example.test", "pw")
    user.is_staff = True
    user.save(update_fields=["is_staff"])
    client = APIClient()
    client.force_login(user)
    return client


def test_the_edition_page_shows_where_the_text_came_from(staff_client, queued) -> None:
    edition = create()

    page = staff_client.get(reverse("catalog:edition-detail", args=[edition.id])).content.decode()

    assert "https://www.gutenberg.org/ebooks/84" in page
    assert "Project Gutenberg" in page
    assert "Downloading the text from Project Gutenberg" in page


def test_a_failed_download_is_retried_from_the_edition_page(
    monkeypatch, staff_client, queued, django_capture_on_commit_callbacks
) -> None:
    edition = create()
    fake_web(monkeypatch, {GUTENBERG_EPUB: http_error(GUTENBERG_EPUB, 404)})
    sources_tasks.download_source_edition.run(str(edition.id))
    page = staff_client.get(reverse("catalog:edition-detail", args=[edition.id])).content.decode()
    assert "The download failed" in page

    with django_capture_on_commit_callbacks(execute=True):
        staff_client.post(reverse("catalog:retry-edition", args=[edition.id]))

    edition.refresh_from_db()
    edition.source_download.refresh_from_db()
    assert edition.status == Edition.Status.QUEUED
    assert edition.source_download.status == SourceDownload.Status.PENDING
    assert edition.source_download.error == ""
    assert queued[-1] == ("download", str(edition.id))


def test_a_gutenberg_book_without_the_images_build_is_fetched_in_its_plain_build(monkeypatch):
    plain = "https://www.gutenberg.org/ebooks/84.epub.noimages"
    seen = fake_web(monkeypatch, {plain: FakeResponse(EPUB_BYTES)})

    fetched = source_download.download(GUTENBERG_EPUB, "gutenberg")

    assert fetched.final_url == plain and fetched.size == len(EPUB_BYTES)
    assert [request.full_url.rsplit(".", 2)[-2:] for request in seen] == [
        ["epub3", "images"],
        ["epub", "images"],
        ["epub", "noimages"],
    ]
    fetched.path.unlink()


def test_a_gutenberg_book_with_no_epub_at_all_is_refused_as_before(monkeypatch):
    fake_web(monkeypatch, {})

    with pytest.raises(source_download.DownloadRefused, match="HTTP 404"):
        source_download.download(GUTENBERG_EPUB, "gutenberg")


def test_a_gutenberg_images_build_too_large_for_its_pictures_falls_back_to_the_plain_build(
    monkeypatch,
):
    plain = "https://www.gutenberg.org/ebooks/84.epub.noimages"
    seen = fake_web(
        monkeypatch,
        {
            GUTENBERG_EPUB: FakeResponse(EPUB_BYTES, {"Content-Length": str(82 * 1024 * 1024)}),
            plain: FakeResponse(EPUB_BYTES),
        },
    )

    fetched = source_download.download(GUTENBERG_EPUB, "gutenberg")

    assert fetched.final_url == plain
    assert len(seen) == 3
    fetched.path.unlink()


# --- a reader waiting for the book ---------------------------------------------


@pytest.fixture
def sent(monkeypatch):
    """What went to a named queue, as (task, arguments, keyword arguments, queue)."""

    log: list[tuple[str, tuple, dict, str]] = []
    for name in ("download_source_edition", "process_book_pipeline"):
        monkeypatch.setattr(
            getattr(sources_tasks, name),
            "apply_async",
            lambda args=(), kwargs=None, *, queue, name=name: log.append(
                (name, tuple(args), kwargs or {}, queue)
            ),
        )
    return log


def test_a_live_ingest_is_fetched_on_the_live_queue(
    queued, sent, django_capture_on_commit_callbacks
) -> None:
    with django_capture_on_commit_callbacks(execute=True):
        edition = create(live=True)

    assert sent == [("download_source_edition", (str(edition.id),), {"live": True}, "live")]
    assert queued == []


def test_an_ingest_nobody_waits_for_stays_on_the_ordinary_queue(
    queued, sent, django_capture_on_commit_callbacks
) -> None:
    with django_capture_on_commit_callbacks(execute=True):
        edition = create()

    assert queued == [("download", str(edition.id))]
    assert sent == []


def test_a_live_book_is_made_readable_on_the_live_queue(
    monkeypatch, queued, sent, django_capture_on_commit_callbacks
) -> None:
    edition = create(live=True)
    timeouts: list[int] = []

    def urlopen(request, timeout):
        timeouts.append(timeout)
        return FakeResponse(EPUB_BYTES)

    monkeypatch.setattr(source_download, "_open", urlopen)

    with django_capture_on_commit_callbacks(execute=True):
        sources_tasks.download_source_edition.run(str(edition.id), live=True)

    assert timeouts == [source_download.LIVE_READ_TIMEOUT_SECONDS]
    assert sent == [("process_book_pipeline", (str(edition.id),), {}, "live")]
    assert queued == []


def test_a_library_that_is_down_fails_a_live_ingest_at_once(monkeypatch, queued, sent) -> None:
    edition = create(live=True)
    fake_web(monkeypatch, {GUTENBERG_EPUB: http_error(GUTENBERG_EPUB, 503)})

    sources_tasks.download_source_edition.run(str(edition.id), live=True)

    edition.refresh_from_db()
    edition.source_download.refresh_from_db()
    assert edition.status == Edition.Status.FAILED
    assert edition.source_download.status == SourceDownload.Status.FAILED
    assert edition.source_download.error == "www.gutenberg.org answered HTTP 503."
    assert edition.source_download.attempts == 1
    status = APIClient().get(f"{ENDPOINT}{edition.id}/", **HEADERS).json()
    assert (status["phase"], status["error"]) == ("failed", "www.gutenberg.org answered HTTP 503.")


def test_a_live_download_that_drags_is_given_up_within_the_minute(monkeypatch) -> None:
    clock = iter([0.0, source_download.LIVE_DEADLINE_SECONDS + 1.0])
    monkeypatch.setattr(source_download.time, "monotonic", lambda: next(clock))
    fake_web(monkeypatch, {GUTENBERG_EPUB: FakeResponse(EPUB_BYTES)})

    with pytest.raises(source_download.DownloadUnavailable, match="took over 60 seconds"):
        source_download.download(GUTENBERG_EPUB, "gutenberg", live=True)


# --- other free texts of the same book -------------------------------------------

STANDARD = (
    "https://standardebooks.org/ebooks/mary-shelley/frankenstein/downloads/"
    "mary-shelley_frankenstein.epub?source=download"
)
STANDARD_PAGE = "https://standardebooks.org/ebooks/mary-shelley/frankenstein"
# where the book is fetched from, whatever address of theirs names it
STANDARD_ARCHIVE = "https://codeload.github.com/standardebooks/mary-shelley_frankenstein/zip/HEAD"


def _repository(chapter: str, spine: str = "", folder: str = "src/epub") -> bytes:
    """A Standard Ebooks repository as GitHub's archive holds it."""

    held = {
        "LICENSE.md": "CC0",
        "images/cover.source.jpg": "x" * 30_000,
        "src/META-INF/container.xml": "<container/>",
        f"{folder}/content.opf": f'<spine>{spine}<itemref idref="chapter-1.xhtml"/></spine>',
        f"{folder}/text/chapter-1.xhtml": chapter,
    }
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w") as archive:
        for name, text in held.items():
            archive.writestr(f"mary-shelley_frankenstein-33e1/{name}", text)
    return packed.getvalue()


FALLBACK = {
    "download_url": STANDARD,
    "source_kind": "standard_ebooks",
    "source_page_url": STANDARD_PAGE,
}


def test_a_library_page_is_its_own_librarys(queued) -> None:
    # every kind but Gutenberg was held to a Wikisource page, so no Standard Ebooks or
    # Wolne Lektury text could be asked for over the API
    edition = create(
        download_url=STANDARD, source_kind="standard_ebooks", source_page_url=STANDARD_PAGE
    )

    assert edition.source_download.source_page_url == STANDARD_PAGE
    wrong = APIClient().post(
        ENDPOINT,
        body(download_url=STANDARD, source_kind="standard_ebooks"),
        format="json",
        **HEADERS,
    )
    assert wrong.status_code == 400 and "source_page_url" in wrong.json()


def test_a_fallback_off_the_allowlist_is_refused() -> None:
    response = APIClient().post(
        ENDPOINT,
        body(fallbacks=[{**FALLBACK, "download_url": "https://evil.example/book.epub"}]),
        format="json",
        **HEADERS,
    )

    assert response.status_code == 400
    assert "download_url" in str(response.json()["fallbacks"])


def test_a_live_ingest_takes_the_next_text_when_its_library_is_down(
    monkeypatch, queued, sent, django_capture_on_commit_callbacks
) -> None:
    edition = create(live=True, fallbacks=[FALLBACK])
    seen = fake_web(
        monkeypatch,
        {
            GUTENBERG_EPUB: http_error(GUTENBERG_EPUB, 503),
            STANDARD_ARCHIVE: FakeResponse(_repository("<p>I am by birth a Genevese.</p>")),
        },
    )

    with django_capture_on_commit_callbacks(execute=True):
        sources_tasks.download_source_edition.run(str(edition.id), live=True)

    assert [request.full_url for request in seen] == [GUTENBERG_EPUB, STANDARD_ARCHIVE]
    edition.refresh_from_db()
    record = edition.source_download
    record.refresh_from_db()
    assert record.status == SourceDownload.Status.DOWNLOADED
    assert (record.source_kind, record.download_url, record.source_page_url) == (
        "standard_ebooks",
        STANDARD,
        STANDARD_PAGE,
    )
    assert sent == [("process_book_pipeline", (str(edition.id),), {}, "live")]
    status = APIClient().get(f"{ENDPOINT}{edition.id}/", **HEADERS).json()
    assert status["source"]["kind"] == "standard_ebooks"


def test_a_text_that_cannot_become_a_book_gives_way_to_the_next(
    monkeypatch, queued, django_capture_on_commit_callbacks
) -> None:
    edition = create(fallbacks=[FALLBACK])
    # nothing routed: every Gutenberg build answers 404
    fake_web(
        monkeypatch,
        {STANDARD_ARCHIVE: FakeResponse(_repository("<p>I am by birth a Genevese.</p>"))},
    )

    with django_capture_on_commit_callbacks(execute=True):
        sources_tasks.download_source_edition.run(str(edition.id))

    edition.source_download.refresh_from_db()
    assert edition.source_download.source_kind == "standard_ebooks"
    assert queued[-1] == ("pipeline", str(edition.id))


def test_a_standard_ebook_is_packed_from_its_repository_without_what_is_theirs(monkeypatch):
    chapter = (
        '<section><hgroup><h2 epub:type="ordinal">I</h2>\n<p epub:type="title">The Escape</p>'
        "</hgroup><p>She listened\u2060—half-dazed\u2060—to him.</p></section>"
    )
    theirs = "".join(
        f'\n<itemref idref="{name}.xhtml"/>' for name in ("titlepage", "imprint", "uncopyright")
    )
    fake_web(monkeypatch, {STANDARD_ARCHIVE: FakeResponse(_repository(chapter, theirs))})

    fetched = source_download.download(STANDARD, "standard_ebooks")

    with zipfile.ZipFile(fetched.path) as book:
        assert sorted(book.namelist()) == [
            "META-INF/container.xml",
            "epub/content.opf",
            "epub/text/chapter-1.xhtml",
            "mimetype",
        ]
        page = book.read("epub/text/chapter-1.xhtml").decode()
        spine = book.read("epub/content.opf").decode()
    assert '<h2 epub:type="ordinal">I: The Escape</h2><p>She listened—half-dazed—to him.' in page
    assert spine == '<spine><itemref idref="chapter-1.xhtml"/></spine>'
    assert fetched.final_url == STANDARD_ARCHIVE
    fetched.path.unlink()


@pytest.mark.parametrize(
    "answer, reason",
    [
        (None, "HTTP 404"),
        (_repository("<p>I</p>", folder="docs"), "not a book"),
        (b"PK\x03\x04" + b"x" * 30_000, "not a book"),
    ],
    ids=["no such repository", "no pages", "a broken archive"],
)
def test_a_repository_that_is_no_book_is_refused(monkeypatch, answer, reason):
    fake_web(monkeypatch, {STANDARD_ARCHIVE: FakeResponse(answer)} if answer else {})

    with pytest.raises(source_download.DownloadRefused, match=reason):
        source_download.download(STANDARD, "standard_ebooks")


def test_a_translated_standard_ebook_is_named_with_its_translators():
    address = (
        "https://standardebooks.org/ebooks/leo-tolstoy/war-and-peace/louise-maude_aylmer-maude"
    )

    assert standard_ebooks.archive_url(f"{address}/downloads/war-and-peace.epub") == (
        "https://codeload.github.com/standardebooks/"
        "leo-tolstoy_war-and-peace_louise-maude_aylmer-maude/zip/HEAD"
    )


def test_an_english_book_that_lost_its_first_library_is_an_error_in_the_log(
    monkeypatch, queued, caplog
):
    edition = create(
        download_url=STANDARD,
        source_kind="standard_ebooks",
        source_page_url=STANDARD_PAGE,
        fallbacks=[
            {
                "download_url": GUTENBERG_EPUB,
                "source_kind": "gutenberg",
                "source_page_url": "https://www.gutenberg.org/ebooks/84",
            }
        ],
    )
    fake_web(monkeypatch, {GUTENBERG_EPUB: FakeResponse(EPUB_BYTES)})

    sources_tasks.download_source_edition.run(str(edition.id))

    assert [r.levelname for r in caplog.records if "is made from" in r.message] == ["ERROR"]


def _wrapped_epub(tmp_path) -> bytes:
    """A real EPUB whose every line of print is a paragraph, as Gutenberg 8119 is."""

    import hashlib

    from ebooklib import epub

    book = epub.EpubBook()
    book.set_identifier("urn:test:wrapped")
    book.set_title("Sklepy cynamonowe")
    book.set_language("pl")
    book.add_author("Bruno Schulz")
    items = []
    for number in range(3):
        # each line its own words, so the file does not pack down to an audiobook stub's size
        words = [hashlib.sha256(f"{number}.{line}".encode()).hexdigest() for line in range(300)]
        lines = "".join(f"<p>pałuby, która nie wie, czemu {word}</p>" for word in words)
        item = epub.EpubHtml(title=f"d{number}", file_name=f"d{number}.xhtml", lang="pl")
        item.content = f"<h2>Opowiadanie {number + 1}</h2>{lines}"
        book.add_item(item)
        items.append(item)
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav", *items]
    path = tmp_path / "wrapped.epub"
    epub.write_epub(path, book)
    data = path.read_bytes()
    assert len(data) > source_download.MIN_BYTES
    return data


def test_a_text_with_no_paragraphs_gives_way_to_the_next(
    monkeypatch, queued, django_capture_on_commit_callbacks, tmp_path
) -> None:
    # Sklepy cynamonowe was published from a file of 2,460 lines of print, and probed so
    edition = create(fallbacks=[FALLBACK])
    reported = []
    monkeypatch.setattr(
        "almonium_studio.sources.source_shape.report_shape",
        lambda url, verdict: reported.append((url, verdict)),
    )
    fake_web(
        monkeypatch,
        {
            GUTENBERG_EPUB: FakeResponse(_wrapped_epub(tmp_path)),
            STANDARD_ARCHIVE: FakeResponse(_repository("<p>I am by birth a Genevese.</p>")),
        },
    )

    with django_capture_on_commit_callbacks(execute=True):
        sources_tasks.download_source_edition.run(str(edition.id))

    edition.source_download.refresh_from_db()
    assert edition.source_download.source_kind == "standard_ebooks"
    assert queued[-1] == ("pipeline", str(edition.id))
    assert reported == [(GUTENBERG_EPUB, "suspect")]  # the catalogue ranks the file down


def _title_page_epub(tmp_path) -> bytes:
    import os

    from ebooklib import epub

    book = epub.EpubBook()
    book.set_identifier("urn:test:title-page")
    book.set_title("Contes du temps passé")
    book.set_language("fr")
    book.add_author("Charles Perrault")
    # the tales are engravings: a picture to a page, and no word of them in the file
    plate = epub.EpubItem(file_name="plate.png", media_type="image/png", content=os.urandom(60_000))
    book.add_item(plate)
    items = []
    for number, tale in enumerate(["Contes du temps passé", "Cendrillon", "Le Petit Poucet"]):
        item = epub.EpubHtml(title=tale, file_name=f"t{number}.xhtml", lang="fr")
        item.content = f"<h2>{tale}</h2><p><img src='plate.png'/></p><p></p>"
        book.add_item(item)
        items.append(item)
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav", *items]
    path = tmp_path / "title-page.epub"
    epub.write_epub(path, book)
    data = path.read_bytes()
    assert len(data) > source_download.MIN_BYTES
    return data


def test_a_stored_title_page_is_dropped_and_the_next_text_fetched(
    monkeypatch, queued, django_capture_on_commit_callbacks, tmp_path
) -> None:
    from django.core.management import call_command

    # stored and published before a file with hardly any text was refused
    edition = create(fallbacks=[FALLBACK])
    monkeypatch.setattr(
        "almonium_studio.sources.source_shape.report_shape", lambda url, verdict: None
    )
    page = _title_page_epub(tmp_path)
    real, refuses = sources_tasks._unreadable, []
    monkeypatch.setattr(
        sources_tasks, "_unreadable", lambda *args: real(*args) if refuses else None
    )
    fake_web(
        monkeypatch,
        {
            GUTENBERG_EPUB: FakeResponse(page),
            STANDARD_ARCHIVE: FakeResponse(_repository("<p>I am by birth a Genevese.</p>")),
        },
    )
    with django_capture_on_commit_callbacks(execute=True):
        sources_tasks.download_source_edition.run(str(edition.id))
    edition.refresh_from_db()
    assert edition.source_file and edition.source_download.source_kind == "gutenberg"
    Edition.objects.filter(pk=edition.pk).update(
        status="ready", keep_unpublished=True, hold_reason="incomplete", hold_note="No story."
    )
    queued.clear()
    refuses.append(True)

    with django_capture_on_commit_callbacks(execute=True):
        call_command("fetch_another_text", edition.slug)
    edition.refresh_from_db()
    assert not edition.source_file and not edition.keep_unpublished
    assert edition.hold_reason is None and edition.hold_note is None
    assert queued == [("download", str(edition.id))]
    with django_capture_on_commit_callbacks(execute=True):
        sources_tasks.download_source_edition.run(str(edition.id))

    edition.refresh_from_db()
    edition.source_download.refresh_from_db()
    assert edition.source_file and edition.source_download.source_kind == "standard_ebooks"
    assert queued[-1] == ("pipeline", str(edition.id))


def test_a_published_book_gets_another_text_in_its_place_under_the_same_address(
    monkeypatch, queued, django_capture_on_commit_callbacks
) -> None:
    from almonium_studio.sources import cross_check
    from almonium_studio.sources.source_check import NOT_WHOLE_WARNING

    monkeypatch.setattr(
        "almonium_studio.sources.source_shape.report_shape", lambda url, verdict: None
    )
    monkeypatch.setattr(cross_check, "copies_known", lambda edition: [])
    edition = create(fallbacks=[FALLBACK])
    fake_web(
        monkeypatch,
        {
            GUTENBERG_EPUB: FakeResponse(EPUB_BYTES),
            STANDARD_ARCHIVE: FakeResponse(_repository("<p>I am by birth a Genevese.</p>")),
        },
    )
    with django_capture_on_commit_callbacks(execute=True):
        sources_tasks.download_source_edition.run(str(edition.id))
    Edition.objects.filter(pk=edition.pk).update(status=Edition.Status.PUBLISHED)
    slug = Edition.objects.get(pk=edition.pk).slug
    queued.clear()

    # nothing is wrong with the file: it stays
    assert sources_tasks.replace_source_text.run(str(edition.id)).startswith("nothing")

    def found_not_whole():
        QAWarning.objects.create(
            edition=edition,
            code=NOT_WHOLE_WARNING,
            severity="warning",
            message="The file holds the work more than once.",
        )

    found_not_whole()
    with django_capture_on_commit_callbacks(execute=True):
        assert sources_tasks.replace_source_text.run(str(edition.id)) == STANDARD
    edition.refresh_from_db()
    record = SourceDownload.objects.get(edition=edition)
    assert edition.status == Edition.Status.PUBLISHED and edition.slug == slug
    assert (record.source_kind, record.fallbacks) == ("standard_ebooks", [])
    assert [text["download_url"] for text in record.refused] == [GUTENBERG_EPUB]
    assert not edition.warnings.filter(code=NOT_WHOLE_WARNING).exists()
    assert queued == [("pipeline", str(edition.id))]

    # the second text is not the book either, and there is no third: it stays, and is said
    found_not_whole()
    assert sources_tasks.replace_source_text.run(str(edition.id)) == "no other text"
    record.refresh_from_db()
    assert record.source_kind == "standard_ebooks"
    assert edition.warnings.filter(code=NOT_WHOLE_WARNING).exists()

    # a book with a level made from it is never replaced by itself
    Edition.objects.create(
        work=edition.work, source_edition=edition, slug="frankenstein-b1", edition_type="adaptation"
    )
    assert "levels or translations" in sources_tasks.replace_source_text.run(str(edition.id))


def test_a_book_takes_a_named_librarys_text_though_nothing_is_wrong_with_its_file(
    monkeypatch, queued, django_capture_on_commit_callbacks
) -> None:
    from django.core.management import call_command

    from almonium_studio.sources import cross_check

    monkeypatch.setattr(
        "almonium_studio.sources.source_shape.report_shape", lambda url, verdict: None
    )
    known: list[dict] = []
    monkeypatch.setattr(cross_check, "copies_known", lambda edition: known)
    edition = create()
    fake_web(monkeypatch, {GUTENBERG_EPUB: FakeResponse(EPUB_BYTES)})
    with django_capture_on_commit_callbacks(execute=True):
        sources_tasks.download_source_edition.run(str(edition.id))
    # published, and read: the level is the one a reading of this file's chapters gave
    Edition.objects.filter(pk=edition.pk).update(
        status=Edition.Status.PUBLISHED, cefr_level="B2", cefr_level_source="analysis"
    )
    slug = Edition.objects.get(pk=edition.pk).slug
    queued.clear()

    # the catalogue knows no text of the book there: the file stays
    assert "knows no text" in sources_tasks.take_text_from(str(edition.id), "ilibrary")
    assert sources_tasks.take_text_from(str(edition.id), "gutenberg").startswith("its text is")

    known.append({"kind": "ilibrary", "page": ILIBRARY, "url": ILIBRARY})
    _ilibrary_web(monkeypatch)
    with django_capture_on_commit_callbacks(execute=True):
        call_command("fetch_another_text", edition.slug, "--from", "ilibrary")
    edition.refresh_from_db()
    record = SourceDownload.objects.get(edition=edition)
    assert edition.slug == slug and edition.source_file.name.endswith(".epub")
    assert (record.source_kind, record.download_url) == ("ilibrary", ILIBRARY)
    # nothing was wrong with the file that went, so it is not written down as refused
    assert record.refused == []
    # the level went with the chapters it was read from: the new text is published as a
    # text nobody has judged, once its source check has answered
    assert (edition.cefr_level, edition.cefr_level_source) == (None, "")
    assert queued == [("pipeline", str(edition.id))]

    # a book that has the library's text keeps it, unless it is asked for anew
    assert sources_tasks.take_text_from(str(edition.id), "ilibrary").startswith("its text is")
    queued.clear()
    _ilibrary_web(monkeypatch)
    with django_capture_on_commit_callbacks(execute=True):
        assert sources_tasks.take_text_from(str(edition.id), "ilibrary", again=True) == ILIBRARY
    assert queued == [("pipeline", str(edition.id))]

    # a level a person chose is theirs to clear
    Edition.objects.filter(pk=edition.pk).update(cefr_level="B2", cefr_level_source="editor")
    assert "by hand" in sources_tasks.take_text_from(str(edition.id), "gutenberg")
    Edition.objects.filter(pk=edition.pk).update(cefr_level=None, cefr_level_source="")

    # and a book with a level made from it is left alone
    Edition.objects.create(
        work=edition.work, source_edition=edition, slug="frankenstein-b1", edition_type="adaptation"
    )
    assert "levels or translations" in sources_tasks.take_text_from(str(edition.id), "gutenberg")


def test_a_text_with_no_paragraphs_and_no_other_fails_with_the_reason(
    monkeypatch, queued, tmp_path
) -> None:
    edition = create()
    monkeypatch.setattr(
        "almonium_studio.sources.source_shape.report_shape", lambda url, verdict: None
    )
    fake_web(monkeypatch, {GUTENBERG_EPUB: FakeResponse(_wrapped_epub(tmp_path))})

    sources_tasks.download_source_edition.run(str(edition.id))

    edition.refresh_from_db()
    record = edition.source_download
    assert edition.status == Edition.Status.FAILED and not edition.source_file
    assert record.status == SourceDownload.Status.FAILED
    assert record.error.startswith("The file has no paragraphs: each of its 900 is a line")
    assert queued == []


def test_nobody_waiting_the_library_asked_for_is_tried_again_before_another(
    monkeypatch, queued
) -> None:
    edition = create(fallbacks=[FALLBACK])
    seen = fake_web(
        monkeypatch,
        {
            GUTENBERG_EPUB: http_error(GUTENBERG_EPUB, 503),
            STANDARD_ARCHIVE: FakeResponse(_repository("<p>I am by birth a Genevese.</p>")),
        },
    )

    with pytest.raises(source_download.DownloadUnavailable):
        sources_tasks.download_source_edition.run(str(edition.id))

    assert [request.full_url for request in seen] == [GUTENBERG_EPUB]


def test_a_live_ingest_fails_with_what_every_library_said(monkeypatch, queued, sent) -> None:
    edition = create(live=True, fallbacks=[FALLBACK])
    fake_web(
        monkeypatch,
        {
            GUTENBERG_EPUB: http_error(GUTENBERG_EPUB, 503),
            STANDARD_ARCHIVE: http_error(STANDARD_ARCHIVE, 500),
        },
    )

    sources_tasks.download_source_edition.run(str(edition.id), live=True)

    edition.refresh_from_db()
    edition.source_download.refresh_from_db()
    assert edition.status == Edition.Status.FAILED
    assert edition.source_download.error == (
        "www.gutenberg.org answered HTTP 503. codeload.github.com answered HTTP 500."
    )
    # the row still names the text that was asked for
    assert edition.source_download.source_kind == "gutenberg"


def test_the_exporter_is_waited_for_longer_while_a_reader_watches(monkeypatch) -> None:
    timeouts: list[int] = []

    def urlopen(request, timeout):
        timeouts.append(timeout)
        return FakeResponse(EPUB_BYTES)

    monkeypatch.setattr(source_download, "_open", urlopen)

    source_download.download(EXPORT, "wikisource", live=True)

    assert timeouts == [source_download.LIVE_EXPORT_READ_TIMEOUT_SECONDS]


# --- on the shelf as it arrives ---------------------------------------------------


def arrived(**overrides) -> Edition:
    """A live ingest whose text is in and split: ready, confirmed, no level."""

    edition = create(live=True)
    Edition.objects.filter(id=edition.id).update(
        slug="frankenstein-en-original", status=Edition.Status.READY, source_sha256="a" * 64
    )
    Work.objects.filter(id=edition.work_id).update(slug="frankenstein", **overrides)
    SourceDownload.objects.filter(edition=edition).update(status=SourceDownload.Status.DOWNLOADED)
    edition = Edition.objects.select_related("work", "source_download").get(id=edition.id)
    model = settings.NLP_SPACY_MODELS.get(edition.language, "blank")
    PipelineRun.objects.create(
        edition=edition,
        stage=PipelineRun.Stage.SENTENCES,
        status=PipelineRun.Status.SUCCEEDED,
        idempotency_key=f"{edition.id}:sentences",
        processor_version="test",
        input_hash=content_hashes._text_hash(edition.source_sha256, edition.language, model),
    )
    return edition


def test_a_live_text_goes_to_the_shelf_without_a_level(monkeypatch, queued) -> None:
    edition = arrived()

    assert gate.publishes_as_arrived(edition)
    assert gate.publication_blocker(edition) == ""

    Edition.objects.filter(id=edition.id).update(status=Edition.Status.REVIEW)
    edition.refresh_from_db()
    assert gate.publication_blocker(edition) == ""


def test_a_text_nobody_waited_for_still_needs_its_level(monkeypatch, queued) -> None:
    edition = arrived()
    SourceDownload.objects.filter(edition=edition).update(live=False)
    edition = Edition.objects.select_related("work", "source_download").get(id=edition.id)

    assert not gate.publishes_as_arrived(edition)
    assert gate.publication_blocker(edition) == "A CEFR level is required before publication."


def shelf_only() -> Edition:
    edition = arrived()
    SourceDownload.objects.filter(edition=edition).update(live=False, shelf_only=True)
    return Edition.objects.select_related("work", "source_download").get(id=edition.id)


def test_a_text_brought_in_for_the_shelf_alone_goes_there_without_a_level(queued) -> None:
    from almonium_studio.publishing.promotion import awaiting_levels

    edition = shelf_only()

    assert gate.publishes_as_arrived(edition)
    assert gate.publication_blocker(edition) == ""
    # and the factory, which makes the levels of a book a reader opened, leaves it alone
    Edition.objects.filter(id=edition.id).update(status=Edition.Status.PUBLISHED)
    assert awaiting_levels([edition.id]) == set()


def test_a_text_brought_in_for_the_shelf_alone_is_sent_to_the_source_check_too(
    monkeypatch, queued
) -> None:
    from almonium_studio.sources import source_check

    asked: list[str] = []
    monkeypatch.setattr(source_check, "applies", lambda edition: True)
    monkeypatch.setattr(source_check, "queue_check", lambda edition: asked.append(edition.slug))
    monkeypatch.setattr(tasks.split_edition_sentences, "run", lambda edition_id: None)
    monkeypatch.setattr(publishing_tasks.publish_edition, "run", lambda edition_id: None)
    for task in (tasks.analyze_edition_lexicon, tasks.analyze_edition_source_quality):
        monkeypatch.setattr(task, "delay", lambda edition_id: None)

    # until 26 December 2026 it was not, and 64 stood on the shelf with their chapters marked
    # by a guess from the titles: Mumu with its story as front matter
    edition = shelf_only()
    sources_tasks.process_normalized_edition.run(str(edition.id))
    assert asked == [edition.slug]
    asked.clear()

    # as a text a reader opened is
    Edition.objects.all().delete()
    Work.objects.all().delete()
    sources_tasks.process_normalized_edition.run(str(arrived().id))
    assert asked == ["frankenstein-en-original"]


def _check(edition: Edition, status: str, *, of_this_text: bool = True) -> PipelineRun:
    digest = content_hashes._edition_content_hash(edition) if of_this_text else "0" * 64
    return PipelineRun.objects.create(
        edition=edition,
        stage=PipelineRun.Stage.SOURCE_CHECK,
        status=status,
        idempotency_key=f"{edition.id}:{digest}:source-check:{uuid.uuid4().hex[:6]}",
        processor_version="test",
        input_hash=digest,
    )


def test_a_text_brought_in_for_the_shelf_alone_waits_for_its_source_check(queued) -> None:
    from almonium_studio.sources.source_check import NOT_WHOLE_WARNING

    edition = shelf_only()
    # no check was queued (an environment without the plan): as it arrives, as before
    assert gate.shelf_check_blocker(edition) == ""

    # ten Russian books stood on the shelf with their text two to four times, or without
    # their story, while the check that said so had already answered (26 December 2026)
    run = _check(edition, PipelineRun.Status.QUEUED)
    assert gate.publication_blocker(edition) == gate.CHECK_NOT_DONE
    # a check of a text that has changed since does not count
    _check(edition, PipelineRun.Status.SUCCEEDED, of_this_text=False)
    assert gate.publication_blocker(edition) == gate.CHECK_NOT_DONE

    run.status = PipelineRun.Status.SUCCEEDED
    run.save(update_fields=["status"])
    assert gate.publication_blocker(edition) == ""

    QAWarning.objects.create(
        edition=edition,
        code=NOT_WHOLE_WARNING,
        severity=QAWarning.Severity.WARNING,
        message="The file holds the work more than once.",
    )
    assert gate.publication_blocker(edition) == "The file holds the work more than once."
    # what is on the shelf already stays there
    Edition.objects.filter(id=edition.id).update(status=Edition.Status.PUBLISHED)
    edition.refresh_from_db()
    assert gate.shelf_check_blocker(edition) == ""


def test_a_text_a_reader_waits_for_does_not_wait_for_its_source_check(queued) -> None:
    edition = arrived()
    _check(edition, PipelineRun.Status.QUEUED)

    assert gate.publication_blocker(edition) == ""


@pytest.mark.parametrize("checked", [False, True])
def test_a_text_worker_leaves_publication_of_a_checked_shelf_import_on_the_disk_worker(
    monkeypatch, settings, queued, checked
):
    from almonium_studio.sources import source_check

    settings.TEXT_QUEUE = "text"
    edition = shelf_only()
    _check(edition, PipelineRun.Status.SUCCEEDED if checked else PipelineRun.Status.QUEUED)
    monkeypatch.setattr(source_check, "applies", lambda edition: True)
    monkeypatch.setattr(source_check, "queue_check", lambda edition: None)
    monkeypatch.setattr(tasks.split_edition_sentences, "run", lambda edition_id: None)
    for task in (tasks.analyze_edition_lexicon, tasks.analyze_edition_source_quality):
        monkeypatch.setattr(task, "delay", lambda edition_id: None)
    sent = []
    monkeypatch.setattr(
        sources_tasks.outbox, "enqueue", lambda task, pk: sent.append((task.name, pk))
    )
    monkeypatch.setattr(
        publishing_tasks.publish_edition, "run", lambda pk: pytest.fail("published on text worker")
    )
    task = sources_tasks.process_normalized_edition
    task.push_request(called_directly=False, delivery_info={"routing_key": "text"})
    try:
        task.run(str(edition.pk))
    finally:
        task.pop_request()
    expected = [(publishing_tasks.publish_edition.name, str(edition.pk))] if checked else []
    assert sent == expected


def test_the_pipeline_keeps_a_shelf_text_back_until_its_check_has_answered(
    monkeypatch, queued, django_capture_on_commit_callbacks
) -> None:
    from almonium_studio.sources import source_check
    from almonium_studio.sources.source_check import STORY_WARNING

    published: list[str] = []
    monkeypatch.setattr(source_check, "applies", lambda edition: True)
    monkeypatch.setattr(
        source_check, "queue_check", lambda edition: _check(edition, PipelineRun.Status.QUEUED)
    )
    monkeypatch.setattr(tasks.split_edition_sentences, "run", lambda edition_id: None)
    monkeypatch.setattr(publishing_tasks.publish_edition, "run", published.append)
    monkeypatch.setattr(publishing_tasks.publish_edition, "delay", published.append)
    for task in (tasks.analyze_edition_lexicon, tasks.analyze_edition_source_quality):
        monkeypatch.setattr(task, "delay", lambda edition_id: None)
    edition = shelf_only()

    sources_tasks.process_normalized_edition.run(str(edition.id))
    assert published == []
    # asked again before the check is done, it still stays back
    with django_capture_on_commit_callbacks(execute=True):
        assert not sources_tasks.shelve_checked(edition.id)
    assert published == []

    # the check answered and found the story: to the shelf
    PipelineRun.objects.filter(edition=edition, stage=PipelineRun.Stage.SOURCE_CHECK).update(
        status=PipelineRun.Status.SUCCEEDED
    )
    with django_capture_on_commit_callbacks(execute=True):
        assert sources_tasks.shelve_checked(edition.id)
    assert published == [str(edition.id)]

    # it answered that the story is not there: kept off the shelf
    published.clear()
    QAWarning.objects.create(
        edition=edition,
        code=STORY_WARNING,
        severity=QAWarning.Severity.WARNING,
        message="The chapters marked as the story hold 3% of the text.",
    )
    with django_capture_on_commit_callbacks(execute=True):
        assert not sources_tasks.shelve_checked(edition.id)
    assert published == []


def test_almonium_is_told_the_level_is_provisional_until_one_is_judged(monkeypatch, queued) -> None:
    from almonium_studio.publishing import publication

    edition = arrived()
    posted: list[dict] = []
    monkeypatch.setattr(
        publication,
        "_signed_post",
        lambda path, payload, failure: posted.append(payload) or {"bookId": str(uuid.uuid4())},
    )

    publication.publish_to_almonium(edition)
    edition.cefr_level = "B2"
    publication.publish_to_almonium(edition)

    assert [(sent["cefrLevel"], sent["levelProvisional"]) for sent in posted] == [
        ("C1", True),
        ("B2", False),
    ]


def test_the_pipeline_shelves_a_live_text_before_its_word_lists(monkeypatch, queued) -> None:
    edition = arrived()
    order: list[str] = []
    monkeypatch.setattr(tasks.split_edition_sentences, "run", lambda edition_id: None)
    monkeypatch.setattr(
        publishing_tasks.publish_edition, "run", lambda edition_id: order.append("publish")
    )
    for task, name in (
        (tasks.analyze_edition_lexicon, "lexical"),
        (tasks.analyze_edition_source_quality, "source_qa"),
    ):
        monkeypatch.setattr(task, "delay", lambda edition_id, name=name: order.append(name))

    sources_tasks.process_normalized_edition.run(str(edition.id))

    assert order == ["publish", "lexical", "source_qa"]


def test_a_live_text_the_shelf_refused_has_failed_its_reader(queued) -> None:
    edition = arrived()
    PipelineRun.objects.create(
        edition=edition,
        stage=PipelineRun.Stage.PUBLISH,
        status=PipelineRun.Status.FAILED,
        idempotency_key="refused",
        processor_version="test",
        input_hash="x",
        error="Under copyright in UA and DE.",
    )

    status = APIClient().get(f"{ENDPOINT}{edition.id}/", **HEADERS).json()

    assert (status["phase"], status["error"]) == ("failed", "Under copyright in UA and DE.")


def test_the_next_live_request_clears_the_tries_that_never_got_a_text(
    queued, sent, django_capture_on_commit_callbacks
) -> None:
    from datetime import timedelta

    from django.utils import timezone

    from almonium_studio.sources.intake import ABANDONED_LIVE_INGEST_AGE

    def failed(live: bool, age: timedelta) -> Edition:
        edition = create(live=live)
        SourceDownload.objects.filter(edition=edition).update(
            status=SourceDownload.Status.FAILED, updated_at=timezone.now() - age
        )
        return edition

    old = ABANDONED_LIVE_INGEST_AGE + timedelta(hours=1)
    abandoned = failed(True, old)
    recent = failed(True, timedelta(minutes=5))
    ordinary = failed(False, old)

    create(live=True)

    kept = set(Edition.objects.values_list("id", flat=True))
    # a failure Almonium may still be reading, and an ingest nobody waited for, stay
    assert abandoned.id not in kept and {recent.id, ordinary.id} <= kept
    # a work goes only with its last edition
    assert all(work.editions.exists() for work in Work.objects.all())


# --- ELTeC: a TEI file, not an EPUB ---------------------------------------------


def _novel(chapters: int = 3) -> bytes:
    """A TEI novel as ELTeC writes one, over the size a book must have."""

    line = "Сумно і непривітно тепер в нашій Тухольщині, а колись було інакше. "
    body = "".join(
        f'<div type="chapter"><head>{number}</head>' + f"<p>{line * 12}</p>" * 6 + "</div>"
        for number in range(1, chapters + 1)
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<?xml-model href="https://distantreading.github.io/Schema/eltec-1.rng"?>\n'
        '<TEI xmlns="http://www.tei-c.org/ns/1.0" xml:id="UKR18831" xml:lang="uk">'
        "<teiHeader><fileDesc><titleStmt><title>Захар Беркут</title>"
        "<author>Франко, Іван</author></titleStmt>"
        "<publicationStmt><p>ELTeC</p></publicationStmt><sourceDesc><p>1883</p></sourceDesc>"
        f"</fileDesc></teiHeader><text><body>{body}</body></text></TEI>"
    ).encode()


def test_an_eltec_novel_is_stored_as_the_tei_file_it_is(
    monkeypatch, queued, django_capture_on_commit_callbacks
) -> None:
    edition = create(**ELTEC_BODY, title="Захар Беркут", author="Іван Франко", language="uk")
    novel = _novel()
    seen = fake_web(monkeypatch, {ELTEC: FakeResponse(novel, {"Content-Type": "text/plain"})})

    with django_capture_on_commit_callbacks(execute=True):
        sources_tasks.download_source_edition.run(str(edition.id))

    assert [request.full_url for request in seen] == [ELTEC]
    edition.refresh_from_db()
    record = edition.source_download
    record.refresh_from_db()
    assert record.status == SourceDownload.Status.DOWNLOADED, record.error
    # the import chooses its reader by the file's name
    assert edition.source_file.name.endswith(".xml")
    with edition.source_file.open("rb") as stored:
        assert stored.read() == novel
    assert (record.source_kind, record.source_page_url) == ("eltec", ELTEC_PAGE)
    assert queued == [("pipeline", str(edition.id))]


def test_an_eltec_file_is_read_by_its_chapters(monkeypatch, tmp_path) -> None:
    fake_web(monkeypatch, {ELTEC: FakeResponse(_novel(), {"Content-Type": "text/plain"})})

    fetched = source_download.download(ELTEC, "eltec")
    try:
        book = ingest_source(
            fetched.path, edition_slug="zakhar-berkut-uk-orig", work_slug="zakhar-berkut"
        )
    finally:
        fetched.path.unlink(missing_ok=True)

    assert fetched.path.suffix == ".xml"
    assert {block.chapter for block in book.blocks} == {0, 1, 2}
    assert book.edition.language == "uk"


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        (FakeResponse(b"<html>404: Not Found</html>" * 2_000), "not a TEI file"),
        (FakeResponse(EPUB_BYTES), "not a TEI file"),
        (FakeResponse(b'<?xml version="1.0"?><TEI><text/></TEI>'), "too small to be a book."),
        (
            http_error(ELTEC, 302, {"Location": "https://github.com/COST-ELTeC/ELTeC-ukr"}),
            "redirected off the approved hosts",
        ),
    ],
)
def test_an_eltec_answer_that_is_no_tei_novel_is_refused(monkeypatch, answer, reason) -> None:
    fake_web(monkeypatch, {ELTEC: answer})

    with pytest.raises(DownloadRefused, match=reason):
        source_download.download(ELTEC, "eltec")


@pytest.mark.parametrize(
    "overrides",
    [
        # GitHub's host serves every repository: only the collections' own are a library
        {"download_url": ELTEC.replace("COST-ELTeC", "somebody")},
        {"download_url": ELTEC.replace("/master/", "/some-branch/")},
        # level 2 marks every word and is not a text to read
        {"download_url": ELTEC.replace("level1", "level2")},
        {"download_url": ELTEC.replace(".xml", ".epub")},
        {"download_url": ELTEC + "?token=x"},
        {"download_url": ELTEC.replace("raw.githubusercontent.com", "github.com")},
        {"source_page_url": ELTEC},
        {"source_page_url": "https://github.com/somebody/ELTeC-ukr/blob/master/level1/X.xml"},
    ],
)
def test_an_eltec_link_outside_the_collections_is_refused(overrides) -> None:
    response = APIClient().post(
        ENDPOINT, body(**{**ELTEC_BODY, **overrides}), format="json", **HEADERS
    )

    assert response.status_code == 400
    assert next(iter(overrides)) in response.json()
    assert not Edition.objects.exists()


def test_an_ukrlib_text_is_stored_as_the_epub_the_site_makes(
    monkeypatch, queued, django_capture_on_commit_callbacks
) -> None:
    edition = create(
        **UKRLIB_BODY, title="Кайдашева сім'я", author="Іван Нечуй-Левицький", language="uk"
    )
    # the site sends its EPUB as a file of no named kind
    answer = FakeResponse(EPUB_BYTES, {"Content-Type": "application/octet-stream"})
    seen = fake_web(monkeypatch, {UKRLIB: answer})

    with django_capture_on_commit_callbacks(execute=True):
        sources_tasks.download_source_edition.run(str(edition.id))

    assert [request.full_url for request in seen] == [UKRLIB]
    edition.refresh_from_db()
    record = edition.source_download
    record.refresh_from_db()
    assert record.status == SourceDownload.Status.DOWNLOADED, record.error
    assert edition.source_file.name.endswith(".epub")
    assert (record.source_kind, record.source_page_url) == ("ukrlib", UKRLIB_PAGE)
    assert queued == [("pipeline", str(edition.id))]


def test_an_ukrlib_story_far_smaller_than_other_libraries_books_is_taken(monkeypatch) -> None:
    # Камінний хрест is 15 KB: the site's EPUB has no pictures and no fonts
    story = b"PK\x03\x04" + b"x" * (15 * 1024)
    assert len(story) < source_download.MIN_BYTES
    fake_web(monkeypatch, {UKRLIB: FakeResponse(story)})

    fetched = source_download.download(UKRLIB, "ukrlib")
    try:
        assert fetched.size == len(story)
    finally:
        fetched.path.unlink(missing_ok=True)


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        # the site answers a page, not a file, for a number it does not know
        (FakeResponse(b"<html>" + b"x" * 40_000, {"Content-Type": "text/html"}), "not an EPUB"),
        (FakeResponse(b"PK\x03\x04" + b"x" * 1_000), "too small to be a book"),
        (
            http_error(UKRLIB, 302, {"Location": "https://elsewhere.example/book.epub"}),
            "redirected off the approved hosts",
        ),
    ],
)
def test_an_ukrlib_answer_that_is_no_book_is_refused(monkeypatch, answer, reason) -> None:
    fake_web(monkeypatch, {UKRLIB: answer})

    with pytest.raises(DownloadRefused, match=reason):
        source_download.download(UKRLIB, "ukrlib")


@pytest.mark.parametrize(
    "overrides",
    [
        # the page of the text, not the file
        {"download_url": UKRLIB_PAGE},
        # the site's other kinds of file: 1 is a PDF, 3 a DOCX
        {"download_url": UKRLIB.replace("type=2", "type=1")},
        {"download_url": UKRLIB.replace("tid=907", "tid=907x")},
        {"download_url": UKRLIB + "&next=https://elsewhere.example"},
        {"download_url": UKRLIB.replace("www.ukrlib.com.ua", "ukrlib.example")},
        {"source_page_url": "https://elsewhere.example/books/printit.php?tid=907"},
    ],
)
def test_an_ukrlib_link_that_is_not_a_text_of_the_site_is_refused(overrides) -> None:
    response = APIClient().post(
        ENDPOINT, body(**{**UKRLIB_BODY, **overrides}), format="json", **HEADERS
    )

    assert response.status_code == 400
    assert next(iter(overrides)) in response.json()
    assert not Edition.objects.exists()


def _ilibrary_index(pages: int) -> bytes:
    links = "".join(f'<a href="/text/96/p.{n}/index.html">p</a>' for n in range(1, pages + 1))
    page = (
        '<html><head><meta charset="windows-1251"></head><body><div id="text">'
        '<div class="author">Иван Тургенев</div><h1>Отцы и дети</h1>'
        f"{links}</div>{'<!-- pad -->' * 120}</body></html>"
    )
    return page.encode("windows-1251")


def _ilibrary_page(body: str, notes: str = "") -> bytes:
    page = (
        '<html><head><meta charset="windows-1251"></head><body><div id="text" class="t hya">'
        '<div id="thdr" class="thdr"><a href="/text/96/index.html">Отцы и дети</a></div>'
        f'{body}{notes}<iframe id="tocFrame"></iframe></div>{"<!-- pad -->" * 120}'
        "</body></html>"
    )
    return page.encode("windows-1251")


ILIBRARY_NOTES = (
    '<div class="fns"><span id="fnt1"><fnb><fnn><a id="fn1">1</a></fnn></fnb>'
    "<z><o></o>рукопожатие <i>(англ.).</i></z></span></div>"
)
ILIBRARY_PAGES = {
    ILIBRARY: _ilibrary_index(2),
    "https://ilibrary.ru/text/96/p.1/index.html": _ilibrary_page(
        '<div class="author">Иван Тургенев</div>'
        '<div class="title"><h1>Отцы и дети</h1><div class="subtitle">Роман</div></div>'
        '<span class="dedication">Посвящается памяти Белинского</span>'
        "<h3>I</h3><z><o></o></z>"
        + "<z><o></o>— Что, Петр, не видать еще? — спрашивал барин.</z>"
        * 40
    ),
    "https://ilibrary.ru/text/96/p.2/index.html": _ilibrary_page(
        "<h4>II<br>Приезд</h4>"
        "<z><o></o>Совершив «shake hands»,<fn><sup><a>1</a></sup></fn> он поцеловался.</z>"
        + "<z><o></o>Толпа дворовых не высыпала на крыльцо встречать господ.</z>" * 40
        + '<div class="letter_presignature">Раб и враг Д. Карамазов».</div>',
        ILIBRARY_NOTES,
    ),
}


def _ilibrary_web(monkeypatch, pages=None):
    routes = {
        address: FakeResponse(page, {"Content-Type": "text/html; charset=windows-1251"})
        for address, page in (pages or ILIBRARY_PAGES).items()
    }
    monkeypatch.setattr(source_download, "_pause", lambda seconds: None)
    return fake_web(monkeypatch, routes)


def test_an_ilibrary_book_is_fetched_page_by_page_and_read_by_its_chapters(monkeypatch) -> None:
    seen = _ilibrary_web(monkeypatch)
    waits: list[float] = []
    monkeypatch.setattr(source_download, "_pause", waits.append)

    fetched = source_download.download(ILIBRARY, "ilibrary")
    try:
        book = ingest_source(fetched.path, edition_slug="ottsy-ru-orig", work_slug="ottsy")
    finally:
        fetched.path.unlink(missing_ok=True)

    assert [request.full_url for request in seen] == list(ILIBRARY_PAGES)
    # an empty paragraph the site spaces its text with is not said to be skipped
    assert not [warning for warning in book.warnings if warning.code == "empty_block_skipped"]
    # one person's site: a pause between pages, none before the first
    assert waits == [source_download.ilibrary.PAGE_PAUSE_SECONDS]
    assert fetched.path.suffix == ".epub"
    assert (book.edition.title, book.edition.language) == ("Отцы и дети", "ru")
    assert {block.chapter for block in book.blocks} == {0, 1}
    texts = [block.text for block in book.blocks]
    # a chapter's number and name are one heading, and the book's title over its first
    # page is not one more
    assert "II. Приезд" in texts and "Отцы и дети" not in texts and "Роман" not in texts
    # words outside a paragraph are kept: the dedication, a letter's signature
    assert "Посвящается памяти Белинского" in texts and "Раб и враг Д. Карамазов»." in texts
    notes = [block for block in book.blocks if block.type.value == "footnote"]
    assert [(note.chapter, note.text) for note in notes] == [(1, "[1] рукопожатие (англ.).")]
    assert "Совершив «shake hands»,[1] он поцеловался." in texts


def test_an_ilibrary_stanza_is_read_as_lines_and_a_stage_direction_as_a_paragraph(
    monkeypatch,
) -> None:
    # Евгений Онегин is all stanzas: a paragraph that holds lines, not a poem of its own
    said = "<z><o></o>— Что, Петр, не видать еще? — спрашивал барин.</z>" * 40
    stanza = (
        "<h3>I</h3><z><o></o><v>«Мой дядя самых <i>честных</i> правил,</v><c></c>\n"
        "<v>Когда не в шутку занемог,</v><c></c>\n"
        '<v>Но вреден север для меня&nbsp;<sup><a href="/text/96/p.2/index.html#ac1">1</a></sup>.'
        "</v><c></c></z>"
    )
    play = (
        "<h2>Действие второе</h2><st>Та же обстановка.</st><st>Вечер. <ps>Сатин</ps> играет.</st>"
        "<z><o></o><ps>Татарин</ps>. Еще раз играю, — больше не играю...</z>"
        # the site left this paragraph open; it ends where the next block starts
        "<z><o></o><ps>Барон</ps>. А у нас — король.\n<st>Клещ отходит к Бубнову.</st>"
        "<z><o></o><ps>Анна</ps>. Помираю, вот...</z>"
        "<pm><z><o></o><v>Солнце всходит и заходит...</v><c></c></z></pm>"
    )
    pages = {
        ILIBRARY: _ilibrary_index(2),
        "https://ilibrary.ru/text/96/p.1/index.html": _ilibrary_page(stanza + said),
        "https://ilibrary.ru/text/96/p.2/index.html": _ilibrary_page(play + said),
    }
    _ilibrary_web(monkeypatch, pages)

    fetched = source_download.download(ILIBRARY, "ilibrary")
    try:
        book = ingest_source(fetched.path, edition_slug="onegin-ru-orig", work_slug="onegin")
    finally:
        fetched.path.unlink(missing_ok=True)

    lines = [block.text for block in book.blocks if block.type.value == "verse_line"]
    # words set in italics inside a line do not break it
    assert lines == [
        "«Мой дядя самых честных правил,",
        "Когда не в шутку занемог,",
        "Но вреден север для меня [1].",
        "Солнце всходит и заходит...",
    ]
    texts = [block.text for block in book.blocks]
    assert "Та же обстановка." in texts and "Вечер. Сатин играет." in texts
    assert "Татарин. Еще раз играю, — больше не играю..." in texts
    at = texts.index("Барон. А у нас — король.")
    assert texts[at + 1 : at + 4] == [
        "Клещ отходит к Бубнову.",
        "Анна. Помираю, вот...",
        "Солнце всходит и заходит...",
    ]


def test_an_ilibrary_dash_set_tight_after_a_stop_gets_its_space(monkeypatch) -> None:
    # the printed editions set "Очумелов.— Ребята"; "?" and "!" have the space in the same texts
    said = (
        "<z><o></o>&#151; Так ты кусаться? &#151; слышит вдруг Очумелов.&#151; Ребята, не пущай!"
        " Насчет дров с Митрий Митричем,&#151; и вдруг эта подлая;&#151; тоскую,&nbsp;&mdash; да."
        " В 1859—1861 годах.</z>"
    )
    pages = {
        ILIBRARY: _ilibrary_index(1),
        "https://ilibrary.ru/text/96/p.1/index.html": _ilibrary_page(
            "<h3>I</h3>" + said + "<z><o></o>Слышен собачий визг.</z>" * 40
        ),
    }
    _ilibrary_web(monkeypatch, pages)

    fetched = source_download.download(ILIBRARY, "ilibrary")
    try:
        book = ingest_source(fetched.path, edition_slug="khameleon-ru-orig", work_slug="khameleon")
    finally:
        fetched.path.unlink(missing_ok=True)

    assert (
        "— Так ты кусаться? — слышит вдруг Очумелов. — Ребята, не пущай! Насчет дров с Митрий "
        "Митричем, — и вдруг эта подлая; — тоскую, — да. В 1859—1861 годах."
    ) in [block.text for block in book.blocks]


def test_an_ilibrary_page_is_one_chapter_whatever_headings_stand_inside_it(monkeypatch) -> None:
    # Евгений Онегин has a number over every stanza; cut at them, its eight chapters were 387
    said = "<z><o></o>— Что, Петр, не видать еще? — спрашивал барин.</z>" * 40
    pages = {
        ILIBRARY: _ilibrary_index(2),
        "https://ilibrary.ru/text/96/p.1/index.html": _ilibrary_page(
            "<h2>Глава первая</h2>"
            + said
            + "".join(f"<h3>{n}</h3>{said}" for n in ("I", "II", "III"))
        ),
        # what stands over the chapter's own name is a part's label, not the chapter's title
        "https://ilibrary.ru/text/96/p.2/index.html": _ilibrary_page(
            "<h3>Часть вторая</h3><h4>Книга третья</h4><h5>I<br>В лакейской</h5>" + said
        ),
    }
    _ilibrary_web(monkeypatch, pages)

    fetched = source_download.download(ILIBRARY, "ilibrary")
    try:
        book = ingest_source(fetched.path, edition_slug="onegin-ru-orig", work_slug="onegin")
    finally:
        fetched.path.unlink(missing_ok=True)

    headings = [
        (block.chapter, block.text, bool(block.attributes.get("part")))
        for block in book.blocks
        if block.type.value == "heading"
    ]
    assert headings == [
        (0, "Глава первая", False),
        (0, "I", False),
        (0, "II", False),
        (0, "III", False),
        (1, "Часть вторая", True),
        (1, "Книга третья", True),
        (1, "I. В лакейской", False),
    ]


def test_an_ilibrary_page_whose_connection_stalls_is_asked_for_again(monkeypatch) -> None:
    # asked from the servers, about every second connection stalls on a page over 16 KB
    monkeypatch.setattr(source_download, "_pause", lambda seconds: None)
    stalls = {"https://ilibrary.ru/text/96/p.2/index.html": 3}
    seen: list[str] = []

    def urlopen(request, timeout):
        seen.append(request.full_url)
        if stalls.get(request.full_url):
            stalls[request.full_url] -= 1
            raise TimeoutError("The read operation timed out")
        return FakeResponse(ILIBRARY_PAGES[request.full_url], {"Content-Type": "text/html"})

    monkeypatch.setattr(source_download, "_open", urlopen)

    fetched = source_download.download(ILIBRARY, "ilibrary")
    fetched.path.unlink(missing_ok=True)

    assert seen.count("https://ilibrary.ru/text/96/p.2/index.html") == 4


def test_an_ilibrary_page_that_stalls_on_every_connection_gives_the_book_up(monkeypatch) -> None:
    monkeypatch.setattr(source_download, "_pause", lambda seconds: None)
    seen: list[str] = []

    def urlopen(request, timeout):
        seen.append(request.full_url)
        if request.full_url.endswith("/p.2/index.html"):
            raise TimeoutError("The read operation timed out")
        return FakeResponse(ILIBRARY_PAGES[request.full_url], {"Content-Type": "text/html"})

    monkeypatch.setattr(source_download, "_open", urlopen)

    with pytest.raises(source_download.DownloadUnavailable, match="could not be reached"):
        source_download.download(ILIBRARY, "ilibrary")
    assert len(seen) == 2 + source_download.ilibrary.PAGE_TRIES


def test_an_ilibrary_page_is_asked_for_packed_and_unpacked(monkeypatch) -> None:
    # asked from the servers the site stalls a page it sends as it is; packed it comes at once
    import gzip

    packed = {address: gzip.compress(page) for address, page in ILIBRARY_PAGES.items()}
    seen = _ilibrary_web(monkeypatch, packed)

    fetched = source_download.download(ILIBRARY, "ilibrary")
    try:
        book = ingest_source(fetched.path, edition_slug="ottsy-ru-orig", work_slug="ottsy")
    finally:
        fetched.path.unlink(missing_ok=True)

    assert {request.get_header("Accept-encoding") for request in seen} == {"gzip"}
    assert book.edition.title == "Отцы и дети"
    assert "II. Приезд" in [block.text for block in book.blocks]


def test_an_ilibrary_page_that_unpacks_to_more_than_a_page_may_be_is_refused(monkeypatch) -> None:
    import gzip

    pages = dict(ILIBRARY_PAGES)
    huge = b"<html>" + b"x" * (source_download.ilibrary.MAX_PAGE_BYTES + 10)
    pages["https://ilibrary.ru/text/96/p.2/index.html"] = gzip.compress(huge)
    _ilibrary_web(monkeypatch, pages)

    with pytest.raises(DownloadRefused, match="over the 3 MB limit"):
        source_download.download(ILIBRARY, "ilibrary")


def test_a_reader_waiting_for_an_ilibrary_book_is_not_made_to_wait_between_pages(
    monkeypatch,
) -> None:
    _ilibrary_web(monkeypatch)
    waits: list[float] = []
    monkeypatch.setattr(source_download, "_pause", waits.append)

    fetched = source_download.download(ILIBRARY, "ilibrary", live=True)
    fetched.path.unlink(missing_ok=True)

    assert waits == []


def _ilibrary_collection() -> dict[str, bytes]:
    """Миргород in small: a page of its own, a story of two chapters, a story of one page."""

    def line(depth: int, page: int, name: str) -> str:
        return (
            f'<tr><td><div class=l{depth}><div class="d2"><p>'
            f'<a href="/text/96/p.{page}/index.html" target="_top">{name}</a></p></div></div>'
            f'</td><td class=go><a href="/text/96/p.{page}/index.html">&raquo;</a></td></tr>'
        )

    lines = (
        line(0, 1, "<b>Миргород</b>")
        + line(0, 2, "Тарас Бульба")
        + line(1, 2, "I")
        + line(1, 3, "II")
        + line(0, 4, "Вий")
    )
    index = (
        '<html><body><div id="text"><div class="author">Николай Гоголь</div>'
        f'<h1>Миргород</h1><div class="toc"><table>{lines}</table></div></div>'
        f"{'<!-- pad -->' * 120}</body></html>"
    ).encode("windows-1251")
    said = "<z><o></o>— А поворотись-ка, сын! Экой ты смешной какой!</z>" * 40
    address = "https://ilibrary.ru/text/96/p.{}/index.html".format
    return {
        ILIBRARY: index,
        address(1): _ilibrary_page('<div class="title"><h1>Миргород</h1></div>' + said),
        address(2): _ilibrary_page(
            '<div class="author"><z><o></o>Николай Гоголь</z></div>'
            '<div class="title"><h1>Тарас Бульба</h1></div><h2>I</h2>' + said
        ),
        address(3): _ilibrary_page("<h2>II</h2>" + said),
        address(4): _ilibrary_page('<div class="title"><h1>Вий</h1></div>' + said),
    }


def test_a_part_of_an_ilibrary_collection_is_fetched_alone_under_its_own_name(monkeypatch) -> None:
    # Тарас Бульба is there only as pages of Миргород; the contents page says where it ends
    seen = _ilibrary_web(monkeypatch, _ilibrary_collection())
    part = "https://ilibrary.ru/text/96/p.2/index.html"

    fetched = source_download.download(part, "ilibrary")
    try:
        book = ingest_source(fetched.path, edition_slug="bulba-ru-orig", work_slug="bulba")
    finally:
        fetched.path.unlink(missing_ok=True)

    assert [request.full_url for request in seen] == [
        ILIBRARY,
        part,
        "https://ilibrary.ru/text/96/p.3/index.html",
    ]
    assert book.edition.title == "Тарас Бульба"
    headings = [block.text for block in book.blocks if block.type.value == "heading"]
    # the story's title over its first page is the book's title here, not a chapter's name
    assert headings == ["I", "II"]
    assert "Николай Гоголь" not in [block.text for block in book.blocks]


def test_a_whole_ilibrary_collection_keeps_the_title_over_each_story(monkeypatch) -> None:
    seen = _ilibrary_web(monkeypatch, _ilibrary_collection())

    fetched = source_download.download(ILIBRARY, "ilibrary")
    try:
        book = ingest_source(fetched.path, edition_slug="mirgorod-ru-orig", work_slug="mirgorod")
    finally:
        fetched.path.unlink(missing_ok=True)

    assert len(seen) == 5
    assert book.edition.title == "Миргород"
    headings = [block.text for block in book.blocks if block.type.value == "heading"]
    assert headings == ["Тарас Бульба", "I", "II", "Вий"]


def test_an_ilibrary_part_the_contents_page_does_not_list_is_refused(monkeypatch) -> None:
    _ilibrary_web(monkeypatch, _ilibrary_collection())

    with pytest.raises(DownloadRefused, match="no part that starts on page 9"):
        source_download.download("https://ilibrary.ru/text/96/p.9/index.html", "ilibrary")


def test_an_ilibrary_page_with_text_the_packer_does_not_take_is_refused(monkeypatch) -> None:
    # nothing is left out without a word: a packer that drops a kind of text refuses the page
    _ilibrary_web(monkeypatch)
    taken = source_download.ilibrary._element
    monkeypatch.setattr(
        source_download.ilibrary,
        "_element",
        lambda node: "" if node.name == "z" else taken(node),
    )

    with pytest.raises(DownloadRefused, match="page 1 holds text the import does not know"):
        source_download.download(ILIBRARY, "ilibrary")


@pytest.mark.parametrize(
    ("pages", "reason"),
    [
        ({ILIBRARY: _ilibrary_index(0)}, "lists no page of text"),
        ({ILIBRARY: _ilibrary_index(601)}, "one book has at most 600"),
        (
            {
                ILIBRARY: _ilibrary_index(1),
                "https://ilibrary.ru/text/96/p.1/index.html": b"<html>" + b"x" * 2_000,
            },
            "has no text",
        ),
        ({ILIBRARY: EPUB_BYTES}, "not a page of text"),
    ],
)
def test_ilibrary_pages_that_are_no_book_are_refused(monkeypatch, pages, reason) -> None:
    _ilibrary_web(monkeypatch, pages)

    with pytest.raises(DownloadRefused, match=reason):
        source_download.download(ILIBRARY, "ilibrary")


@pytest.mark.parametrize(
    "overrides",
    [
        {"download_url": "https://ilibrary.ru/text/96/p.1/"},
        {"download_url": "https://ilibrary.ru/author/turgenev/index.html"},
        {"download_url": ILIBRARY + "?next=x"},
        {"download_url": ILIBRARY.replace("ilibrary.ru", "ilibrary.example")},
        {"source_page_url": "https://elsewhere.example/text/96/index.html"},
    ],
)
def test_an_ilibrary_link_that_is_not_a_work_or_a_part_of_one_is_refused(overrides) -> None:
    response = APIClient().post(
        ENDPOINT, body(**{**ILIBRARY_BODY, **overrides}), format="json", **HEADERS
    )

    assert response.status_code == 400
    assert next(iter(overrides)) in response.json()
    assert not Edition.objects.exists()


def test_an_epub_is_never_followed_to_the_host_of_the_collections(monkeypatch) -> None:
    # raw.githubusercontent.com serves anybody's repository, so no other library's
    # redirect may end there
    fake_web(monkeypatch, {GUTENBERG_EPUB: http_error(GUTENBERG_EPUB, 302, {"Location": ELTEC})})

    with pytest.raises(DownloadRefused, match="redirected off the approved hosts"):
        source_download.download(GUTENBERG_EPUB, "gutenberg")
