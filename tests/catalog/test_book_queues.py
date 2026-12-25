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
