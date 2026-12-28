import uuid

import pytest
from django.urls import reverse
from django.utils import timezone

from almonium_studio.catalog.coverage import coverage
from almonium_studio.catalog.models import Edition, EditionArtifact, PipelineRun, Work
from almonium_studio.extras import book_subjects

pytestmark = pytest.mark.django_db


def publish(title, level="C1", language="en", **kwargs):
    work, _ = Work.objects.get_or_create(
        slug=title.lower(), defaults={"title": title, "author": "Writer", "original_language": "en"}
    )
    kwargs.setdefault("status", Edition.Status.PUBLISHED)
    return Edition.objects.create(
        work=work,
        slug=str(uuid.uuid4()),
        title=title,
        author=work.author,
        language=language,
        cefr_level=level,
        **kwargs,
    )


def describe(edition, codes, status=PipelineRun.Status.SUCCEEDED, current=True):
    run = PipelineRun.objects.create(
        edition=edition, stage=book_subjects.STAGE, status=status, idempotency_key=str(edition.id)
    )
    EditionArtifact.objects.create(
        edition=edition,
        pipeline_run=run,
        kind=book_subjects.KIND,
        is_current=current,
        payload={"codes": codes},
    )


def row(data, key):
    return next(item for item in data["rows"] if item["key"] == key)


def counts(data, key):
    return {cell["level"]: cell["count"] for cell in row(data, key)["cells"]}


def test_a_work_counts_once_per_cell_across_editions_and_related_codes(django_assert_num_queries):
    describe(publish("Scarlet"), ["FFC", "FFH", "FXD"])
    publish("Scarlet", "B1", edition_type="adaptation")
    publish("Scarlet", "B1", edition_type="adaptation")
    publish("Scarlet", "B1", "fr", edition_type="machine_translation")
    describe(publish("Valley"), ["FF"])
    with django_assert_num_queries(2):
        data = coverage({"lang": "en", "cell": "crime-B1"})
    assert (data["works"], data["editions"], data["classified"]) == (2, 4, 2)
    assert counts(data, "crime") == dict(A1=0, A2=0, B1=1, B2=0, C1=2, C2=0, Unrated=0, Total=2)
    assert counts(data, "historical")["Total"] == 1
    assert row(data, "crime")["present"][0]["title"] == "Scarlet"
    assert row(data, "crime")["missing"][0]["title"] == "Valley"
    data = coverage({"by": "theme", "lang": "fr", "kind": "machine_translation"})
    assert counts(data, "love")["B1"] == 1
    assert coverage({"lang": "fr", "kind": "original"})["works"] == 0
    data = coverage({"by": "language"})
    assert counts(data, "fr")["B1"] == counts(data, "en")["B1"] == counts(data, "all")["B1"] == 1
    assert data["works"] == 2


def test_only_public_published_editions_and_approved_subjects_count():
    publish("Draft", status="ready")
    publish("Removed", withdrawal_requested_at=timezone.now())
    private = publish("Private")
    Work.objects.filter(pk=private.work_id).update(visibility="private", owner_id=uuid.uuid4())
    describe(publish("Old", None), ["FF"], current=False)
    describe(
        publish("Failed", reader_supplements={"provisional_level": True}), ["FF"], status="failed"
    )
    describe(publish("Other"), ["QD"])
    data = coverage({"lang": ""})
    assert data["works"] == 3
    assert counts(data, "unknown")["Unrated"] == 2
    assert counts(data, "all")["C1"] == counts(data, "other")["Total"] == 1
    assert counts(data, "crime")["Total"] == 0


def test_staff_can_inspect_empty_cells_without_starting_work(admin_client, client):
    url = reverse("catalog:coverage")
    assert client.get(url).status_code == 302
    assert admin_client.post(url).status_code == 405
    assert "No public editions" in admin_client.get(url).content.decode()
    edition = publish("Scarlet")
    assert "coverage is unknown" in admin_client.get(url).content.decode()
    describe(edition, ["FFC"])
    page = admin_client.get(url, {"cell": "crime-A2"}).content.decode()
    assert "without A2" in page
    assert reverse("catalog:edition-detail", args=[edition.id]) in page
    assert PipelineRun.objects.count() == 1
