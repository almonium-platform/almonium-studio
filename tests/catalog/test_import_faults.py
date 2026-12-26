from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from almonium_studio.catalog.models import Edition, PipelineRun, QAWarning, SourceDownload, Work
from almonium_studio.sources import import_faults

pytestmark = pytest.mark.django_db

NO_TEXT = (
    "The file holds hardly any text: 105 characters, where the shortest book has over 2,000. "
    "It is a title page or a list of editions, or its pages are pictures of the print."
)


def book(slug, library="eltec", *, failed="", language="uk"):
    """A public original, fetched from ``library`` (or handed in, with an empty one)."""

    work = Work.objects.create(title=slug.title(), slug=slug, author="Writer")
    edition = Edition.objects.create(work=work, slug=f"{slug}-{language}", language=language)
    if library:
        SourceDownload.objects.create(
            edition=edition,
            external_id=work.pk,
            source_kind=library,
            source_page_url=f"https://example.org/{slug}",
            download_url=f"https://example.org/{slug}.xml",
            status=SourceDownload.Status.FAILED if failed else SourceDownload.Status.DOWNLOADED,
            error=failed,
        )
    return edition


def note(edition, message, code="source_shape", severity=QAWarning.Severity.INFO):
    return QAWarning.objects.create(edition=edition, code=code, severity=severity, message=message)


def rows(found):
    return sorted((fault.edition.slug, fault.library, fault.reason) for fault in found)


def test_a_book_is_listed_once_under_each_reason_it_has():
    berkut = book("berkut")
    note(berkut, "Shape suspect: 5 body chapter(s) of 12; the story is 49% of the text")
    carol = book("carol", "gutenberg", language="en")
    note(
        carol,
        "Shape suspect: 2 body chapter(s) of 2; 157,000 characters in 2 body chapter(s); "
        "one body chapter is 91% of the body",
    )
    sound = book("zemlia")
    note(sound, "Shape ok: 34 body chapter(s) of 36")
    handed = book("handed", "", language="en")
    note(handed, "Chapters 3 and 4 have no name.", code="chapters_without_a_name")
    for message in ("Perhaps not the author's text (editor): b1 to b2.", "Perhaps: b8 to b9."):
        note(handed, message, code="source_not_the_authors", severity=QAWarning.Severity.WARNING)
    title_page = book("intermezzo", "wikisource", failed=NO_TEXT)
    gone = book(
        "herz", "wikisource", failed="ws-export.wmcloud.org answered HTTP 404", language="de"
    )
    # a level of a book, a private upload and a note that was settled are not imports to look at
    level = Edition.objects.create(
        work=sound.work, slug="zemlia-b1", language="uk", source_edition=sound,
        edition_type=Edition.EditionType.ADAPTATION,
    )  # fmt: skip
    note(level, "Shape suspect: 1 body chapter(s) of 1; no body chapter")
    private = book("private")
    Work.objects.filter(pk=private.work_id).update(visibility=Work.Visibility.PRIVATE)
    note(private, "Shape suspect: 1 body chapter(s) of 1; no body chapter")

    found = import_faults.faults()

    assert rows(found) == [
        ("berkut-uk", "eltec", "small_story"),
        ("carol-en", "gutenberg", "few_chapters"),
        ("carol-en", "gutenberg", "one_big_chapter"),
        ("handed-en", "upload", "chapters_without_a_name"),
        ("handed-en", "upload", "source_not_the_authors"),
        ("herz-de", "wikisource", "not_fetched"),
        ("intermezzo-uk", "wikisource", "hardly_any_text"),
    ]
    said = {(fault.edition.slug, fault.reason): fault.said for fault in found}
    # the measured numbers stand with the book
    assert said["berkut-uk", "small_story"] == (
        "the story is 49% of the text (5 body chapter(s) of 12)"
    )
    assert said["intermezzo-uk", "hardly_any_text"] == NO_TEXT
    assert said["handed-en", "source_not_the_authors"].count("\n") == 1  # both doubts, one row
    assert title_page.pk and gone.pk


def test_the_latest_measurement_of_a_book_speaks_for_it():
    berkut = book("berkut")
    old = note(berkut, "Shape suspect: 5 body chapter(s) of 12; the story is 49% of the text")
    QAWarning.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(hours=3))
    assert rows(import_faults.faults()) == [("berkut-uk", "eltec", "small_story")]

    # read again after the rule was mended: the book is sound and leaves the list
    note(berkut, "Shape ok: 10 body chapter(s) of 12")

    assert import_faults.faults() == []


def test_an_ingest_that_failed_is_listed_with_what_it_said():
    broken = book("broken", "")
    Edition.objects.filter(pk=broken.pk).update(status=Edition.Status.FAILED)
    for at, error in ((5, "An older failure"), (1, "The file is not an EPUB.")):
        run = PipelineRun.objects.create(
            edition=broken,
            stage=PipelineRun.Stage.INGEST,
            status=PipelineRun.Status.FAILED,
            idempotency_key=f"broken:{at}",
            error=error,
        )
        PipelineRun.objects.filter(pk=run.pk).update(
            updated_at=timezone.now() - timedelta(hours=at)
        )

    (fault,) = import_faults.faults()

    assert (fault.library, fault.reason, fault.said) == (
        "upload",
        "not_read",
        "The file is not an EPUB.",
    )


def test_only_what_was_found_in_the_span_asked_for_is_listed():
    old = note(book("berkut"), "Shape suspect: 1 body chapter(s) of 3; no body chapter")
    QAWarning.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(days=40))

    assert import_faults.faults() == []
    assert len(import_faults.faults(timezone.now() - timedelta(days=365))) == 1


def test_the_page_groups_by_reason_and_library_and_a_look_takes_a_book_off(admin_client, client):
    for slug in ("berkut", "tini", "zemlia"):
        note(book(slug), "Shape suspect: 5 body chapter(s) of 12; the story is 49% of the text")
    carol = book("carol", "gutenberg", language="en")
    note(carol, "Shape suspect: 4 body chapter(s) of 9; the story is 31% of the text")
    doubted = book("doubted", "wikisource", language="ru")
    note(
        doubted, "The file holds the work more than once.", code="source_not_whole",
        severity=QAWarning.Severity.WARNING,
    )  # fmt: skip
    url = reverse("catalog:imports-to-look-at")

    assert client.get(url).status_code == 302
    groups = import_faults.grouped(import_faults.faults())
    assert [(group["reason"], group["count"]) for group in groups] == [
        ("source_not_whole", 1),
        ("small_story", 4),
    ]
    assert [(row["library"], len(row["books"])) for row in groups[1]["libraries"]] == [
        ("eltec", 3),
        ("gutenberg", 1),
    ]
    page = admin_client.get(url).content.decode()
    assert "5 books in the last 30 days" in page
    assert (
        "The story is a small part of the text</a>: 4 books (ELTeC 3, Project Gutenberg 1)" in page
    )
    assert reverse("catalog:edition-detail", args=[carol.pk]) in page
    assert "the story is 31% of the text (4 body chapter(s) of 9)" in page
    # what the source check doubts is settled on the book's page, not waved through here
    assert reverse("catalog:import-looked-at", args=[doubted.pk]) not in page

    looked = admin_client.post(reverse("catalog:import-looked-at", args=[carol.pk]), {"days": 7})

    assert looked.status_code == 302 and looked.url.endswith("?days=7")
    settled = carol.warnings.get()
    assert settled.resolved_at is not None and settled.resolved_by is not None
    assert "carol-en" not in {fault.edition.slug for fault in import_faults.faults()}
    assert doubted.warnings.get().resolved_at is None
    assert (
        "No import of the last 1 day has anything"
        not in admin_client.get(url, {"days": 1}).content.decode()
    )


SMALL = "Shape suspect: 5 body chapter(s) of 12; the story is 49% of the text"


def errors(caplog):
    return [record.getMessage() for record in caplog.records if record.levelname == "ERROR"]


def test_three_books_of_one_library_with_one_reason_are_said_once(caplog):
    from almonium_studio.catalog.models import ImportPattern

    first, second = book("berkut"), book("tini")
    note(first, SMALL), note(second, SMALL)
    note(book("carol", "gutenberg", language="en"), SMALL)  # another library's book
    assert import_faults.tell_patterns() == [] and errors(caplog) == []  # two can be chance

    third = book("zemlia")
    note(third, SMALL)
    (pattern,) = import_faults.tell_patterns()

    assert (pattern.library, pattern.reason) == ("eltec", "small_story")
    assert set(pattern.books) == {str(first.pk), str(second.pk), str(third.pk)}
    (said,) = errors(caplog)
    assert said.startswith(
        'Import pattern: 3 books from ELTeC in a day with one fault, "The story is a small '
        'part of the text": berkut-uk, tini-uk, zemlia-uk.'
    )
    assert "/imports-to-look-at/?days=1#small_story" in said

    # the fourth book of the day, and a book read again, say nothing more
    note(book("stezhky"), SMALL), note(first, SMALL)
    assert import_faults.tell_patterns() == []
    assert len(errors(caplog)) == 1 and ImportPattern.objects.count() == 1


def test_books_already_said_are_not_counted_again_on_a_later_day(caplog):
    now = timezone.now()
    known = [book(slug) for slug in ("berkut", "tini", "zemlia")]
    for edition in known:
        note(edition, SMALL)
    assert len(import_faults.tell_patterns(now)) == 1

    # the next day the three are read again and are still wrong, and one new book comes in
    tomorrow = now + timedelta(hours=30)
    for edition in (*known, book("stezhky")):
        fresh = note(edition, SMALL)
        QAWarning.objects.filter(pk=fresh.pk).update(created_at=tomorrow - timedelta(hours=1))
    assert import_faults.tell_patterns(tomorrow) == []

    # two more new ones make three that were never said
    for slug in ("voly", "zillia"):
        fresh = note(book(slug), SMALL)
        QAWarning.objects.filter(pk=fresh.pk).update(created_at=tomorrow - timedelta(hours=1))
    (again,) = import_faults.tell_patterns(tomorrow)

    assert len(again.books) == 3 and len(errors(caplog)) == 2
    assert errors(caplog)[1].startswith("Import pattern: 3 books from ELTeC")


def test_a_doubt_about_a_passage_is_about_its_book_and_no_pattern(caplog):
    for slug in ("one", "two", "three"):
        note(
            book(slug, "gutenberg", language="en"), "Perhaps not the author's text (editor).",
            code="source_not_the_authors", severity=QAWarning.Severity.WARNING,
        )  # fmt: skip

    assert import_faults.tell_patterns() == [] and errors(caplog) == []


def test_title_pages_from_one_library_are_a_pattern_and_the_page_shows_it(admin_client, caplog):
    for slug in ("intermezzo", "marusia", "khrest"):
        book(slug, "wikisource", failed=NO_TEXT)

    (pattern,) = import_faults.tell_patterns()

    assert (pattern.library, pattern.reason) == ("wikisource", "hardly_any_text")
    page = admin_client.get(reverse("catalog:imports-to-look-at")).content.decode()
    assert "Said as a pattern" in page
    assert "Import pattern: 3 books from Wikisource in a day with one fault" in page


def test_a_fault_asks_for_one_look_however_many_books_have_one(monkeypatch):
    from almonium_studio.catalog.models import WaitingJob
    from almonium_studio.sources import tasks

    for slug in ("intermezzo", "marusia", "khrest"):
        edition = book(slug, "wikisource")
        tasks._fail_download(edition, edition.source_download, NO_TEXT)

    wait = WaitingJob.objects.get()
    assert wait.task == import_faults.PATTERN_TASK == tasks.tell_import_patterns.name
    assert wait.due_at > timezone.now() + timedelta(seconds=import_faults.PATTERN_WAIT_SECONDS - 5)
    # the job the clock then sends says the pattern
    assert tasks.tell_import_patterns.run() == 1 and tasks.tell_import_patterns.run() == 0
    # a count that cannot be asked for never costs the import
    monkeypatch.setattr(
        "almonium_studio.jobs.waiting.once", lambda *a, **k: (_ for _ in ()).throw(RuntimeError())
    )
    import_faults.look_for_patterns()


def test_chapters_the_source_check_doubts_are_listed_and_counted_as_a_pattern(admin_client, caplog):
    doubted = [book(slug) for slug in ("mefistofel", "zillia", "tini")]
    for edition in doubted:
        note(
            edition, "The 1 chapter(s) are perhaps not the book's own division: one chapter.",
            code="chapters_doubted", severity=QAWarning.Severity.WARNING,
        )  # fmt: skip

    assert {fault.reason for fault in import_faults.faults()} == {"chapters_doubted"}
    (pattern,) = import_faults.tell_patterns()
    assert (pattern.library, pattern.reason, len(pattern.books)) == ("eltec", "chapters_doubted", 3)
    page = admin_client.get(reverse("catalog:imports-to-look-at")).content.decode()
    assert "The source check doubts the chapter division</a>: 3 books (ELTeC 3)" in page
    # it holds paid work, so it is settled on the book's page and not waved through here
    assert reverse("catalog:import-looked-at", args=[doubted[0].pk]) not in page
