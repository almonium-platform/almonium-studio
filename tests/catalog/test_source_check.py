"""A fresh book is asked once whose text it is, before anything is made from it."""

import json

import pytest
from celery.exceptions import Retry

from almonium_studio.catalog import source_check
from almonium_studio.catalog.models import (
    Chapter,
    ContentBlock,
    Edition,
    PipelineRun,
    Work,
)
from almonium_studio.catalog.tasks import _edition_content_hash, check_source_text

pytestmark = pytest.mark.django_db

STORY = "It was a long road and nobody walked it but the postman and his dog. " * 20
BOOK = [
    ("", [("c0.p1", "THE ROAD. London: Smith & Son, 1901."), ("c0.p2", "To my mother.")]),
    ("I", [("c1.h1", "I"), ("c1.p2", STORY), ("c1.p3", "The dog"), ("c1.p4", STORY)]),
    ("II", [("c2.h1", "II"), ("c2.p2", STORY), ("c2.p3", "THE END")]),
    ("THE ROAD AND ITS AUTHOR", [("c3.p1", "He was born in Leeds, writes his friend.")]),
]


@pytest.fixture
def source(settings, monkeypatch):
    settings.AI_PLANS = "claude-code"
    monkeypatch.setattr("almonium_studio.catalog.tasks.check_source_text.delay", lambda run: None)
    work = Work.objects.create(slug="road", title="The Road", author="A. Smith")
    edition = Edition.objects.create(
        work=work,
        slug="road-en-original",
        title="The Road",
        author="A. Smith",
        language="en",
        status=Edition.Status.READY,
    )
    for number, (title, blocks) in enumerate(BOOK):
        chapter = Chapter.objects.create(edition=edition, sequence=number, title=title)
        for place, (block_id, text) in enumerate(blocks, 1):
            ContentBlock.objects.create(
                edition=edition,
                chapter=chapter,
                block_id=block_id,
                sequence=place,
                block_type="heading" if ".h" in block_id else "paragraph",
                text=text,
                sentences=[{"id": f"{block_id}.s1", "start": 0, "end": len(text)}],
            )
    return edition


def _item(first, last=None, *, kind="publisher", sure=True, whole=True, note="Title page."):
    return {
        "chapter": int(first[1]),
        "first": first,
        "last": last or first,
        "note": note,
        "kind": kind,
        "sure": sure,
        "whole": whole,
    }


def _answer(*foreign, **changes):
    return {
        "story_start": "c1.h1",
        "story_end": "c2.p3",
        "author_matter": [{"chapter": 0, "first": "c0.p2", "last": "c0.p2", "note": "Dedication"}],
        "foreign": list(foreign),
        "misplaced": [],
        "problems": [],
        **changes,
    }


def _said(monkeypatch, said):
    asked = []

    def ask(request, *, pipeline_run=None):
        asked.append(request)
        return said

    monkeypatch.setattr("almonium_studio.catalog.outside_calls.ask", ask)
    return asked


def _completed(answer):
    return {"status": "completed", "text": json.dumps(answer)}


def test_what_the_check_is_sure_of_goes_and_the_story_is_marked(source, monkeypatch):
    answer = _answer(
        _item("c0.p1"),
        _item("c1.p3", kind="debris", note="A caption."),
        _item("c3.p1", kind="editor", note="An afterword by a friend."),
    )
    asked = _said(monkeypatch, _completed(answer))
    run = source_check.queue_check(source)

    check_source_text(str(run.pk))

    assert "== chapter 3 | title: THE ROAD AND ITS AUTHOR | 8 words" in asked[0]["input"]
    assert list(
        source.blocks.order_by("chapter__sequence", "sequence").values_list("block_id", flat=True)
    ) == ["c0.p2", "c1.h1", "c1.p2", "c1.p4", "c2.h1", "c2.p2", "c2.p3"]
    assert list(source.chapters.order_by("sequence").values_list("analysis_role", flat=True)) == [
        "front",
        "body",
        "body",
    ]
    run.refresh_from_db()
    assert run.status == PipelineRun.Status.SUCCEEDED
    assert run.input_hash == _edition_content_hash(source)
    assert source_check.latest(source) == run
    source.refresh_from_db()
    assert source.status == Edition.Status.READY
    assert not source_check.open_question(source)


@pytest.mark.parametrize(
    "item",
    [
        _item("c0.p2", kind="editor", sure=False, note="Perhaps the publisher's dedication."),
        _item("c0.p2", kind="editor", note="The answer itself calls it the author's elsewhere."),
        _item("c1.p2", kind="editor", note="A long stretch inside the story."),
        _item("c2.p3", kind="debris", note="The story's last block."),
    ],
)
def test_what_it_cannot_be_sure_of_is_left_to_a_person(source, monkeypatch, item):
    _said(monkeypatch, _completed(_answer(item)))
    before = _edition_content_hash(source)

    check_source_text(str(source_check.queue_check(source).pk))

    assert _edition_content_hash(source) == before
    source.refresh_from_db()
    assert source.status == Edition.Status.REVIEW
    assert item["note"] in source_check.open_question(source)


def test_a_caption_inside_a_paragraph_is_not_a_block_to_remove(source, monkeypatch):
    _said(monkeypatch, _completed(_answer(_item("c1.p2", kind="debris", whole=False))))
    before = _edition_content_hash(source)

    check_source_text(str(source_check.queue_check(source).pk))

    assert _edition_content_hash(source) == before
    assert not source_check.open_question(source)


def test_no_model_alone_takes_out_a_tenth_of_a_book(source, monkeypatch):
    long = source.blocks.get(block_id="c3.p1")
    long.text, long.sentences = STORY, []
    long.save()
    _said(monkeypatch, _completed(_answer(_item("c3.p1", kind="editor", note="An essay."))))

    check_source_text(str(source_check.queue_check(source).pk))

    assert source.blocks.filter(block_id="c3.p1").exists()
    assert "An essay." in source_check.open_question(source)


def test_an_answer_that_names_no_story_changes_nothing(source, monkeypatch):
    _said(monkeypatch, _completed(_answer(_item("c0.p1"), story_start="c9.p9")))

    check_source_text(str(source_check.queue_check(source).pk))

    assert source.blocks.count() == 10
    assert "could not say where" in source_check.open_question(source)


def test_a_plan_that_is_used_up_is_asked_again_later(source, monkeypatch):
    _said(monkeypatch, {"status": "held", "reason": "The week is used up."})
    run = source_check.queue_check(source)

    with pytest.raises(Retry):
        check_source_text(str(run.pk))

    run.refresh_from_db()
    assert run.status == PipelineRun.Status.QUEUED


def test_it_waits_for_the_books_other_jobs_and_not_for_the_production_waiting_for_it(
    source, monkeypatch
):
    from almonium_studio.catalog.production import VERSION as PRODUCTION

    asked = _said(monkeypatch, _completed(_answer(_item("c0.p1"))))
    run = source_check.queue_check(source)
    PipelineRun.objects.create(
        edition=source, stage="adapt", status="running", processor_version=PRODUCTION
    )
    other = PipelineRun.objects.create(
        edition=source, stage="lexical", status="running", idempotency_key="words"
    )
    with pytest.raises(Retry):
        check_source_text(str(run.pk))
    assert not asked

    other.delete()
    check_source_text(str(run.pk))
    assert not source.blocks.filter(block_id="c0.p1").exists()


def test_a_private_upload_and_a_level_are_not_asked_about(source, settings):
    assert source_check.applies(source)
    source.work.visibility = Work.Visibility.PRIVATE
    assert not source_check.applies(source)
    source.work.visibility = Work.Visibility.PUBLIC
    source.edition_type = Edition.EditionType.ADAPTATION
    assert not source_check.applies(source)
    source.edition_type = Edition.EditionType.ORIGINAL
    settings.AI_PLANS = ""
    assert not source_check.applies(source)


def test_a_production_waits_for_the_check_and_is_held_by_what_it_doubts(source, monkeypatch):
    from almonium_studio.catalog.production import Held, _source

    production = PipelineRun(edition=source)
    state = {"starts": {}, "log": []}
    assert _source(production, state, "B1")[0] == "wait"
    assert _source(production, state, "B1")[0] == "wait"
    assert state["starts"] == {"source check": 1}

    _said(monkeypatch, _completed(_answer(_item("c0.p1", sure=False, note="Who wrote it?"))))
    check_source_text(str(source_check.latest(source).pk))

    with pytest.raises(Held, match="Who wrote it"):
        _source(production, state, "B1")
