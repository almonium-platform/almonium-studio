import json
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from almonium_studio.catalog.models import Chapter, ContentBlock, Edition, EditionArtifact, Work
from almonium_studio.extras import character_cast as cast
from almonium_studio.publishing.reader_copy import supplements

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
        "passage_ids": ["p7.0"] if invalid_quote else ["p4.0", "p4.0"],
    }
    second = {
        "chapter": 7,
        "name": "Victor",
        "aliases": ["The stranger"],
        "reminder": "The stranger has introduced himself.",
        "passage_ids": ["p7.0"],
    }
    return {
        "status": "completed",
        "model": "gpt-6.2-sol",
        "cached": False,
        "cost_usd": 0.01,
        "text": json.dumps({"cast": [{"updates": [first, second]}]}),
    }


def generate(edition, *, invalid_quote=False, source="The stranger entered."):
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
    assert f"[p4.0] {source}" in request["input"]
    assert ask.call_args.kwargs["pipeline_run"].id == run.id
    return cast.get_artifact(edition, cast.DRAFT)


def test_draft_is_private_and_only_approval_releases_a_chapter_snapshot(client, staff, edition):
    draft = generate(edition)
    assert draft.payload["cast"][0]["updates"][0]["evidence"] == [
        {"chapter": 4, "quote": "The stranger entered."}
    ]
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
    assert "Add an exact quote for this update." in client.get(review).content.decode()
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


@pytest.mark.parametrize("passage_ids", [[], [""], ["not-a-passage"], ["p4.0", "not-a-passage"]])
def test_unsupported_passage_selections_leave_an_update_without_evidence(edition, passage_ids):
    example = result()
    received = json.loads(example["text"])
    received["cast"][0]["updates"][0]["passage_ids"] = passage_ids
    example["text"] = json.dumps(received)
    chapters = cast.reading_chapters(edition)
    blocks = cast.edition_blocks(edition)
    _, passages = cast.build_request(edition, chapters, blocks)
    draft = cast._draft_payload(example, chapters, passages)
    assert cast.quote_issues(draft["cast"], chapters, blocks) == {
        (0, 0): ["Add an exact quote for this update."]
    }
    assert draft["cast"][0]["updates"][1]["evidence"] == [
        {"chapter": 7, "quote": "The stranger said his name was Victor."}
    ]


def test_passage_resolution_preserves_the_edition_punctuation(edition):
    source = "“Look there! The stranger entered,” she said."
    edition.blocks.filter(chapter__sequence=4).update(text=source)
    draft = generate(edition, source=source)
    assert draft.payload["cast"][0]["updates"][0]["evidence"] == [{"chapter": 4, "quote": source}]


def test_publish_schedules_only_new_reader_content_after_commit(
    edition, staff, django_capture_on_commit_callbacks
):
    from almonium_studio.catalog.tasks import queue_published_cast

    draft = generate(edition)
    with patch.object(queue_published_cast, "delay") as send:
        with django_capture_on_commit_callbacks(execute=True):
            cast.review_cast(edition.id, cast.review_token(draft), publish=True, actor=staff)
            send.assert_not_called()
        send.assert_called_once_with(str(edition.pk), cast.digest(cast.released_rows(edition)))
        send.reset_mock()
        with django_capture_on_commit_callbacks(execute=True):
            cast.review_cast(edition.id, cast.review_token(draft), publish=True, actor=staff)
            card = draft.payload["cast"][0]
            card["updates"][0]["evidence"][0]["quote"] = "stranger entered."
            draft.refresh_from_db()
            cast.review_cast(edition.pk, cast.review_token(draft), index=0, replacement=card)
            draft.refresh_from_db()
            cast.review_cast(edition.id, cast.review_token(draft), publish=True, actor=staff)
            card["updates"][0]["reminder"] = "The man just arrived."
            cast.review_cast(edition.pk, cast.review_token(draft), index=0, replacement=card)
        send.assert_not_called()
        draft.refresh_from_db()
        with django_capture_on_commit_callbacks(execute=True):
            cast.review_cast(edition.id, cast.review_token(draft), publish=True, actor=staff)
        send.assert_called_once_with(str(edition.pk), cast.digest(cast.released_rows(edition)))
