"""Studio's buttons act on the open page: no form loads it again (static/catalog/page.js)."""

import re
from pathlib import Path

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from almonium_studio.catalog.models import Edition, Work

CATALOG = Path(__file__).parents[2] / "src/almonium_studio/catalog"

pytestmark = pytest.mark.django_db


@pytest.fixture
def editor(client):
    client.force_login(get_user_model().objects.create_user("editor", password="pw", is_staff=True))
    return client


def test_a_form_sent_by_the_page_is_told_where_the_view_leads(editor):
    answer = editor.post(
        reverse("catalog:factory-switch"), {"action": "pause"}, headers={"X-Studio-In-Place": "1"}
    )
    assert answer.status_code == 204
    assert answer["X-Studio-Location"] == reverse("catalog:dashboard")
    assert "Location" not in answer
    # The message was not spent on the answer: the refreshed page still shows it.
    assert "The factory is paused" in editor.get(reverse("catalog:dashboard")).content.decode()


def test_the_ai_entry_is_drawn_alone_for_its_own_buttons(editor):
    editor.post(
        reverse("catalog:plan-account-pause"),
        {"action": "pause-all"},
        headers={"X-Studio-In-Place": "1"},
    )
    alone = editor.get(reverse("catalog:plans")).content.decode()
    assert "Every plan account is paused" in alone
    assert 'id="plans"' in alone and "data-part" in alone
    assert "catalogue-results" not in alone
    # The entry names the address that draws it, so page.js can ask for it.
    assert f'data-refresh="{reverse("catalog:plans")}"' in alone


def test_a_form_sent_by_the_browser_is_redirected(editor):
    answer = editor.post(reverse("catalog:factory-switch"), {"action": "pause"})
    assert answer.status_code == 302
    assert "X-Studio-Location" not in answer


def test_the_sign_in_page_is_reached_when_the_session_ended(client):
    answer = client.post(
        reverse("catalog:factory-switch"), {"action": "pause"}, headers={"X-Studio-In-Place": "1"}
    )
    assert answer.status_code == 204
    assert "login" in answer["X-Studio-Location"]


@pytest.mark.parametrize(("sent", "stays"), [({"next": "dashboard"}, True), ({}, False)])
def test_retry_in_the_list_stays_in_the_list(editor, sent, stays):
    work = Work.objects.create(slug="w", title="W", author="A", original_language="en")
    edition = Edition.objects.create(
        work=work, slug="w-en", title="W", language="en", status="failed", source_sha256="a" * 64
    )
    answer = editor.post(reverse("catalog:retry-edition", args=[edition.id]), sent)
    page = reverse("catalog:edition-detail", args=[edition.id])
    assert answer["Location"] == (reverse("catalog:dashboard") if stays else page)


def test_every_page_has_the_script_and_no_script_goes_round_it():
    assert "catalog/page.js" in (CATALOG / "templates/catalog/base.html").read_text()
    for path in (CATALOG / "templates/catalog").glob("*.html"):
        text = path.read_text()
        if "<html" in text:
            assert path.name == "base.html", f"{path.name} is a page without page.js"
    # form.submit() skips the submit event; only the reader's two lists may use it.
    calls = [
        path.name
        for path in [*CATALOG.rglob("*.js"), *CATALOG.rglob("*.html")]
        for _ in re.findall(r"\.submit\(\)", path.read_text())
    ]
    assert calls == ["reader.js"]
