from unittest.mock import Mock

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from almonium_studio.catalog import demand

pytestmark = pytest.mark.django_db


@pytest.fixture
def api(monkeypatch):
    post = Mock(
        return_value={
            "today": "2026-12-24",
            "daily": [
                {"day": "2026-12-24", "language": "EN", "lookups": 15, "misses": 3},
                {"day": "2026-12-23", "language": "BIK", "lookups": 5, "misses": 5},
            ],
            "rows": [
                {
                    "language": "EN",
                    "query": "look <up>",
                    "requesters": 2,
                    "misses": 3,
                    "outcome": "INDEX_ONLY",
                    "lastMiss": "2026-12-24T08:45:00Z",
                }
            ],
            "more": True,
        }
    )
    monkeypatch.setattr(demand, "_signed_post", post)
    return post


def test_staff_only(client, api):
    url = reverse("catalog:demand")
    assert client.get(url).status_code == 302
    client.force_login(get_user_model().objects.create_user("reader"))
    assert client.get(url).status_code == 302
    api.assert_not_called()


def test_dashboard(admin_client, api):
    response = admin_client.get(
        reverse("catalog:demand"),
        {"language": "en", "repeated": "1", "outcome": "INDEX_ONLY", "page": "2", "days": "30"},
    )
    assert response.status_code == 200
    assert "no-store" in response["Cache-Control"]
    api.assert_called_once_with(
        "/internal/studio/discover-demand",
        {"days": 30, "language": "EN", "repeated": True, "page": 2, "outcome": "INDEX_ONLY"},
        failure="Demand unavailable",
    )
    html = response.content.decode()
    assert "look &lt;up&gt;" in html and "20.0%" in html and "08:45" in html
    assert "page=3" in html and "page=1" in html and "Bikol · BIK" in html
    assert len(response.context["bars"]) == 30
    assert response.context["served"] == "12"
    assert admin_client.post(reverse("catalog:demand")).status_code == 405


def test_empty_and_unavailable(admin_client, api):
    api.return_value.update(rows=[], daily=[], more=False)
    response = admin_client.get(
        reverse("catalog:demand"), {"language": "zzz/", "days": "999", "page": "-1"}
    )
    assert "No lookups" in response.content.decode()
    assert response.context["filters"]["days"] == 7
    assert response.context["filters"]["language"] == ""
    api.side_effect = demand.PublicationError("private error")
    response = admin_client.get(reverse("catalog:demand"))
    assert response.status_code == 503
    assert "private error" not in response.content.decode()
