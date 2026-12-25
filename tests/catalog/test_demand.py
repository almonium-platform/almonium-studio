from unittest.mock import Mock

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from almonium_studio.productions import demand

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


def test_language_counts_span_days_and_ignore_selected_language(admin_client, api):
    api.return_value["daily"].extend(
        [
            {"day": "2026-12-24", "language": "BIK", "lookups": 995, "misses": 0},
            {"day": "2026-12-24", "language": "NL", "lookups": 15, "misses": 0},
        ]
    )
    response = admin_client.get(reverse("catalog:demand"), {"language": "en"})

    assert response.context["total"] == "15"
    assert response.context["languages"][:3] == [
        ("BIK", "Bikol", "1,000"),
        ("NL", "Dutch", "15"),
        ("EN", "English", "15"),
    ]
    html = response.content.decode()
    assert "All languages (1,030)" in html
    assert "Bikol · BIK (1,000)" in html


def test_language_filter_includes_all_discover_languages_without_lookups(admin_client, api):
    api.return_value.update(rows=[], daily=[], more=False)
    response = admin_client.get(reverse("catalog:demand"), {"language": "nl", "days": "1"})

    assert response.context["languages"] == sorted(
        ((code, name, "0") for code, name in demand.DISCOVER_LANGUAGES.items()),
        key=lambda item: item[1],
    )
    html = response.content.decode()
    assert 'value="NL" selected>Dutch · NL (0)' in html
    for label in ("Ukrainian · UK", "Russian · RU", "Polish · PL"):
        assert label in html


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


def test_staff_approval_is_a_list_only(admin_client, api, monkeypatch, client):
    from almonium_studio.catalog.models import DemandHeadword, LexiconWriter
    from almonium_studio.productions import demand_lists

    check = Mock(return_value=Mock(json=lambda: []))
    monkeypatch.setattr(demand_lists.requests, "get", check)
    row = admin_client.get(reverse("catalog:demand")).context["rows"][0]
    url = reverse("catalog:demand-approve") + "?language=EN&days=30"
    payload = {"token": row["token"], "headword": " Look  UP "}
    assert client.post(url, payload).status_code == 302
    assert not DemandHeadword.objects.exists()
    assert admin_client.get(url).status_code == 405
    assert admin_client.post(url, payload).status_code == 302
    assert admin_client.post(url, payload).status_code == 302
    check.assert_called_once()
    saved = DemandHeadword.objects.get()
    assert (saved.headword, saved.language, saved.query) == ("Look UP", "EN", "look <up>")
    assert saved.approved_by
    assert not LexiconWriter.objects.exists()
    assert admin_client.get(reverse("catalog:demand")).context["rows"][0]["listed"] == "Look UP"
    assert b"Look UP" in admin_client.get(reverse("catalog:demand-lists")).content
    file = admin_client.get(reverse("catalog:demand-download", args=["EN"]))
    assert file.json() == [
        {"headword": "Look UP", "set": "demand-en", "source": "discover-demand", "zipf": None}
    ]
    assert "demand-en.json" in file["Content-Disposition"]
    monkeypatch.setenv("ALMONIUM_STUDIO_PUBLISHER_SECRET", "fixture")
    endpoint = "/api/v1/internal/demand/en/"
    assert client.get(endpoint).status_code == 403
    assert client.get(endpoint, HTTP_X_ALMONIUM_STUDIO_SECRET="fixture").json() == file.json()
    assert admin_client.post(reverse("catalog:demand-remove", args=[saved.pk])).status_code == 302
    assert not DemandHeadword.objects.exists()


def test_approval_checks_miss_and_current_status(admin_client, api, monkeypatch):
    from almonium_studio.catalog.models import DemandHeadword
    from almonium_studio.productions import demand_lists

    check = Mock(
        return_value=Mock(json=lambda: [{"headword": "shoe", "availability": "SERVED_BY_LEXICON"}])
    )
    monkeypatch.setattr(demand_lists.requests, "get", check)
    token = admin_client.get(reverse("catalog:demand")).context["rows"][0]["token"]
    url = reverse("catalog:demand-approve")
    for word in ["../bad", "a.meta", "a\\b", "--", "a" * 101, "shoe"]:
        admin_client.post(url, {"token": token, "headword": word})
    admin_client.post(url, {"token": "tampered", "headword": "safe"})
    check.assert_called_once()
    assert not DemandHeadword.objects.exists()
    for status in ["APPROVED", "SERVED"]:
        api.return_value["rows"][0]["outcome"] = status
        assert "token" not in admin_client.get(reverse("catalog:demand")).context["rows"][0]


def test_demand_list_deduplicates_canonically_per_language(monkeypatch):
    from almonium_studio.productions import demand_lists

    monkeypatch.setattr(demand_lists, "_check_index", Mock())
    for language, query, word, added in [
        ("FR", "cafe", "Cafe\u0301", True),
        ("FR", "cafés", "CAFÉ", False),
        ("EN", "café", "café", True),
    ]:
        row = {"language": language, "query": query, "outcome": "UNKNOWN"}
        demand_lists.annotate([row])
        assert demand_lists.approve(row["token"], word, "editor")[1] is added
    assert demand_lists.generation_list("fr")[0]["headword"] == "Café"
