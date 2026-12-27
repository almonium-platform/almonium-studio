from io import BytesIO

import pytest

from almonium_studio.catalog.models import MuseumIndex
from almonium_studio.extras import museums

pytestmark = pytest.mark.django_db


def test_date_lifetime_and_relevance_filter_before_judging():
    count, records = museums.pack(
        [
            ("1", "Lake Geneva", "Painter", 1800, 1821, ""),
            ("2", "Lake Geneva", "Painter", 1820, 1821, ""),
            ("3", "Lake Geneva", "Painter", 1800, 2000, ""),
            ("4", "Geneva", "Painter", 1810, 1821, ""),
            ("5", "Oil Painting", "Painter", 1810, 1821, ""),
        ]
    )
    assert count == 4
    assert [r[0] for r in museums.ranked(records, ["Lake Geneva painting"], 1818)] == ["1", "4"]


def test_chicago_remains_available_when_met_throttles(monkeypatch):
    for source in museums.DUMPS:
        count, records = museums.pack([("193", "Mountain", "Artist", 1800, 1810, "")])
        MuseumIndex.objects.create(source=source, records=records, count=count)

    def failed(number):
        raise OSError("down")

    monkeypatch.setattr(museums, "met_image", failed)
    hits, retry = museums.candidates(["mountain"], 1818, set())
    assert retry and len(hits) == 1
    assert hits[0]["imageUrl"].endswith("/3/193.jpg") and hits[0]["licence"] == "CC0"
    assert not museums.candidates(["mountain"], 1818, {hits[0]["pageUrl"]})[0]


def test_failed_import_keeps_previous_index():
    MuseumIndex.objects.create(source="met", count=5000, records=b"old")
    with pytest.raises(ValueError, match="short"):
        museums.install("met", BytesIO(b"Title\n"))
    assert MuseumIndex.objects.get().records == b"old"


def test_partial_response_is_never_cached():
    assert museums.cached(["test"], lambda: {"retryAfterSeconds": 90})["retryAfterSeconds"]
    assert museums.cached(["test"], lambda: {"done": True})["done"]
    assert museums.cached(["test"], lambda: pytest.fail("already cached"))["done"]
