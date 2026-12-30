from uuid import uuid4

import pytest
from django.urls import reverse

from almonium_studio.catalog.models import PassageResolution
from almonium_studio.dictionary import passage_resolution as passages

pytestmark = pytest.mark.django_db


def test_staff_only_and_no_spending_on_page_open_or_cache_check(client, admin_client, monkeypatch):
    url = reverse("catalog:resolver")
    activity = reverse("catalog:resolver-activity")
    assert client.get(url).status_code == client.get(activity).status_code == 302
    assert admin_client.get(url).status_code == 200
    data = dict(text="🙂 bank and bank.", part="11-15", language="en")
    admin_client.post(url, data)
    admin_client.post(url, dict(data, action="run", part="99-100"))
    assert not PassageResolution.objects.exists()
    admin_client.post(url, dict(data, action="run"))
    job = PassageResolution.objects.get()
    assert (job.target, job.target_start) == ("bank", 11)
    assert admin_client.get(activity).json()["active"]
    assert b"Resolving" in admin_client.get(url).content
    sense = str(uuid4())
    job.status = "completed"
    job.sentences = [
        {
            "text": data["text"],
            "start": 0,
            "units": [dict(headword="bank", parts=[[11, 15]], status="matched", senseId=sense)],
        }
    ]
    job.save()
    monkeypatch.setattr(
        passages.sense_candidates,
        "lookup",
        lambda *_a, **_kw: {"bank": [(sense, "bank", "noun", "shore")]},
    )
    assert not admin_client.get(activity).json()["active"]
    page = admin_client.get(url).content.decode()
    assert "🙂 bank and <mark>bank</mark>" in page and "shore" in page
    assert PassageResolution.objects.count() == 1


def test_tap_reuses_the_phrase_and_excludes_other_rows(admin_client, monkeypatch):
    text = "She turned the job down."
    PassageResolution.objects.create(
        key=passages._key("en", text),
        language="en",
        text=text,
        status="completed",
        sentences=[
            dict(
                text=text,
                start=0,
                units=[
                    dict(
                        headword="turn down",
                        parts=[[4, 10], [19, 23]],
                        status="missing_sense",
                        meaning="decline",
                    ),
                    dict(headword="job", parts=[[15, 18]], status="uncertain"),
                ],
            )
        ],
    )
    monkeypatch.setattr(passages.sense_candidates, "lookup", lambda *_a, **_kw: {})
    url = reverse("catalog:resolver")
    admin_client.post(url, dict(language="en", text=text, part="19-23", action="run"))
    page = admin_client.get(url).content.decode()
    assert "<mark>turned</mark> the job <mark>down</mark>" in page
    assert "decline" in page and "uncertain" not in page
    assert PassageResolution.objects.count() == 1
