import json
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from almonium_studio.catalog import character_cast as cast
from almonium_studio.catalog.models import Chapter, ContentBlock, Edition, EditionArtifact, Work
from almonium_studio.catalog.reader_copy import supplements

pytestmark = pytest.mark.django_db


@pytest.fixture
def edition(settings):
    settings.AI_PLANS = "codex"
    work = Work.objects.create(slug="cast-book", title="Book", author="Author")
    edition = Edition.objects.create(
        title="Book", work=work, slug="cast-book-en", language="en", status=Edition.Status.PUBLISHED
    )
    for sequence, text in [
        (4, "The stranger entered."),
        (7, "The stranger said his name was Victor."),
    ]:
        chapter = Chapter.objects.create(
            edition=edition, sequence=sequence, title=f"Chapter {sequence}"
        )
        ContentBlock.objects.create(
            edition=edition, chapter=chapter, sequence=0, block_id=f"p-{sequence}", text=text
        )
        EditionArtifact.objects.create(
            edition=edition,
            chapter=chapter,
            kind=EditionArtifact.Kind.CHAPTER_SUMMARY,
            processor_version="fixture",
            input_hash=str(sequence),
            payload={
                "complete": True,
                "sections": [{"characters": ["The stranger", "Victor"], "recap": text}],
            },
        )
    return edition


@pytest.fixture
def staff(client):
    user = get_user_model().objects.create_user(username="cast-editor", is_staff=True)
    client.force_login(user)
    return user


def result(*, invalid_quote=False):
    first = {
        "chapter": 4,
        "name": "The stranger",
        "aliases": [],
        "reminder": "The man who just entered.",
        "evidence": [
            {
                "chapter": 7 if invalid_quote else 4,
                "quote": "The stranger said his name was Victor."
                if invalid_quote
                else "The stranger entered.",
            }
        ],
    }
    second = {
        "chapter": 7,
        "name": "Victor",
        "aliases": ["The stranger"],
        "reminder": "The stranger has introduced himself.",
        "evidence": [{"chapter": 7, "quote": "The stranger said his name was Victor."}],
    }
    return {
        "status": "completed",
        "model": "gpt-6.2-sol",
        "cached": False,
        "cost_usd": 0.01,
        "text": json.dumps({"cast": [{"updates": [first, second]}]}),
    }


def generate(edition, *, invalid_quote=False):
    run = cast.queue_cast(edition.id, dispatch=False)
    assert cast.queue_cast(edition.id, dispatch=False).id == run.id
    with patch.object(
        cast.outside_calls, "ask", return_value=result(invalid_quote=invalid_quote)
    ) as ask:
        cast.run_cast(run.id)
        cast.run_cast(run.id)
    ask.assert_called_once()
    request = ask.call_args.args[0]
    assert "Names: The stranger; Victor" in request["input"]
    assert "Block 0: The stranger entered." in request["input"]
    assert ask.call_args.kwargs["pipeline_run"].id == run.id
    return cast.get_artifact(edition, cast.DRAFT)


def test_draft_is_private_and_only_approval_releases_a_chapter_snapshot(client, staff, edition):
    draft = generate(edition)
    review = reverse("catalog:character-cast", args=[edition.id])
    approve = reverse("catalog:save-character-cast", args=[edition.id])
    public = reverse("published-edition-characters", args=[edition.slug])
    assert client.get(review, {"through": 4}).context["preview"][0]["name"] == "The stranger"
    assert client.get(public, {"through": 7}).json() == []
    assert (
        client.post(approve, {"action": "publish", "token": cast.review_token(draft)}).status_code
        == 302
    )
    assert client.get(public).status_code == 400
    assert client.get(public, {"through": 3}).status_code == 404
    assert client.get(public, {"through": 0}).json() == []
    assert client.get(public, {"through": 4}).json() == [
        {"name": "The stranger", "aliases": [], "reminder": "The man who just entered."}
    ]
    assert client.get(public, {"through": 7}).json()[0]["aliases"] == ["The stranger"]
    published = supplements(edition)["character_cast"]
    assert "evidence" not in published[0]["updates"][0]
    assert len(published[0]["updates"]) == 2

    draft.payload["cast"][0]["updates"][0]["name"] = "Guest"
    draft.save(update_fields=["payload"])
    assert client.get(public, {"through": 4}).json()[0]["name"] == "The stranger"
    edition.status = Edition.Status.REVIEW
    edition.save(update_fields=["status"])
    assert client.get(public, {"through": 4}).status_code == 404


def test_editor_can_replace_a_future_quote_and_approve(client, staff, edition):
    draft = generate(edition, invalid_quote=True)
    token = cast.review_token(draft)
    with pytest.raises(ValueError, match="highlighted source quotes"):
        cast.review_cast(edition.id, token, publish=True, actor=staff)
    review = reverse("catalog:character-cast", args=[edition.id])
    assert "outside this update" in client.get(review).content.decode()
    save = reverse("catalog:save-character-cast", args=[edition.id])
    response = client.post(
        save,
        {
            "action": "save",
            "index": "0",
            "token": token,
            "chapter": ["4", "7", ""],
            "name": ["The guest", "Victor", ""],
            "aliases": ["The stranger", "The guest\nThe stranger", ""],
            "reminder": ["He has just arrived.", "He introduces himself.", ""],
            "quote_chapter": ["4", "", "", "7", "", "", "", "", ""],
            "quote_text": [
                "The stranger entered.",
                "",
                "",
                "said his name was Victor.",
                "",
                "",
                "",
                "",
                "",
            ],
        },
        follow=True,
    )
    assert response.context["issue_count"] == 0
    with pytest.raises(ValueError, match="draft changed"):
        cast.review_cast(edition.id, token, publish=True, actor=staff)
    draft.refresh_from_db()
    cast.review_cast(edition.id, cast.review_token(draft), publish=True, actor=staff)
    public = reverse("published-edition-characters", args=[edition.slug])
    assert client.get(public, {"through": 4}).json()[0]["name"] == "The guest"


def test_text_change_blocks_approval_and_unfinished_analysis_blocks_generation(edition, staff):
    draft = generate(edition)
    edition.blocks.filter(sequence=0, chapter__sequence=4).update(text="The visitor entered.")
    with pytest.raises(ValueError, match="book changed"):
        cast.review_cast(edition.id, cast.review_token(draft), publish=True, actor=staff)
    edition.artifacts.filter(
        kind=EditionArtifact.Kind.CHAPTER_SUMMARY, chapter__sequence=4
    ).delete()
    with pytest.raises(ValueError, match="Complete chapter analysis"):
        cast.queue_cast(edition.id, dispatch=False)


def test_staff_authentication_is_required(client, edition):
    url = reverse("catalog:character-cast", args=[edition.id])
    assert client.get(url).status_code == 302
    assert (
        client.post(reverse("catalog:generate-character-cast", args=[edition.id])).status_code
        == 302
    )


def test_retired_draft_can_be_restored_when_the_exact_text_returns(edition):
    draft = generate(edition)
    draft.payload["cast"][0]["updates"][0]["name"] = "The visitor"
    draft.is_current = False
    draft.save(update_fields=["payload", "is_current"])
    run = cast.queue_cast(edition.id, dispatch=False)
    assert run.id == draft.pipeline_run_id
    assert run.status == "queued"
    reused = {**result(), "cached": True, "cost_usd": 0}
    with patch.object(cast.outside_calls, "ask", return_value=reused):
        cast.run_cast(run.id)
    draft.refresh_from_db()
    assert draft.is_current
    assert draft.payload["cast"][0]["updates"][0]["name"] == "The visitor"
    assert cast.get_artifact(edition, cast.RELEASE) is None
