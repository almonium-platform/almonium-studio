"""A fresh book is asked once whose text it is, before anything is made from it."""

import json
from datetime import timedelta

import pytest
from django.utils import timezone

from almonium_studio.catalog.content_hashes import _edition_content_hash
from almonium_studio.catalog.models import (
    Chapter,
    ContentBlock,
    Edition,
    PipelineRun,
    WaitingJob,
    Work,
)
from almonium_studio.sources import source_check
from almonium_studio.sources.tasks import check_source_text

pytestmark = pytest.mark.django_db


def story(place: int) -> str:
    """Three hundred words that stand nowhere else in the book."""

    return " ".join(f"word{place}x{number}" for number in range(300)) + "."


STORY = story(1)
BOOK = [
    ("", [("c0.p1", "THE ROAD. London: Smith & Son, 1901."), ("c0.p2", "To my mother.")]),
    ("I", [("c1.h1", "I"), ("c1.p2", STORY), ("c1.p3", "The dog"), ("c1.p4", story(2))]),
    ("II", [("c2.h1", "II"), ("c2.p2", story(3)), ("c2.p3", "THE END")]),
    ("THE ROAD AND ITS AUTHOR", [("c3.p1", "He was born in Leeds, writes his friend.")]),
]


@pytest.fixture
def source(settings, monkeypatch):
    settings.AI_PLANS = "claude-code"
    monkeypatch.setattr("almonium_studio.sources.tasks.check_source_text.delay", lambda run: None)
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

    monkeypatch.setattr("almonium_studio.spending.outside_calls.ask", ask)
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
    long.text, long.sentences = story(4), []
    long.save()
    answer = _answer(_item("c0.p1"), _item("c3.p1", kind="editor", note="An essay."))
    _said(monkeypatch, _completed(answer))

    check_source_text(str(source_check.queue_check(source).pk))

    assert source.blocks.filter(block_id="c3.p1").exists()
    question = source_check.open_question(source)
    assert "An essay." in question
    # the long item is left open; the title page beside it is not kept in the book for that
    assert not source.blocks.filter(block_id="c0.p1").exists()
    assert "Title page." not in question


def test_a_book_whose_story_is_a_small_part_of_it_was_not_read_right(source, monkeypatch, caplog):
    # Mumu stood on the shelf with the whole story as front matter and the notes as its chapter
    _said(monkeypatch, _completed(_answer(story_start="c3.p1", story_end="c3.p1")))

    check_source_text(str(source_check.queue_check(source).pk))

    assert source_check.story_share(source) < source_check.MIN_STORY_SHARE
    held = source.warnings.get(code=source_check.STORY_WARNING)
    assert held.severity == "warning" and "hold" in held.message and "% of the text" in held.message
    assert held.message in source_check.open_question(source)  # so no production starts
    assert source.slug in caplog.text
    source.refresh_from_db()
    assert source.status == Edition.Status.REVIEW


def test_a_file_that_is_not_the_book_has_another_text_fetched(
    source, monkeypatch, django_capture_on_commit_callbacks
):
    # Толстый и тонкий came from a Wikisource page that holds four editions of the story
    fetched = []
    monkeypatch.setattr(
        "almonium_studio.sources.tasks.replace_source_text.delay", lambda pk: fetched.append(pk)
    )
    trimmed = []
    trim = source_check.clean
    monkeypatch.setattr(
        source_check, "clean", lambda *given, **how: trimmed.append(1) or trim(*given, **how)
    )
    answer = _answer(repeated=True, incomplete=False, problems=["The story appears four times."])
    _said(monkeypatch, _completed(answer))

    with django_capture_on_commit_callbacks(execute=True):
        check_source_text(str(source_check.queue_check(source).pk))

    held = source.warnings.get(code=source_check.NOT_WHOLE_WARNING)
    assert held.message == "The file holds the work more than once. The story appears four times."
    assert held.message in source_check.open_question(source)  # so no production starts
    assert fetched == [str(source.pk)]
    assert not trimmed  # nothing is trimmed in a file that is not the book

    # a missing dedication is a problem to read about, not a reason to change the book's text
    source.warnings.all().delete()
    fine = _answer(repeated=False, incomplete=False, problems=["The dedication is missing."])
    _said(monkeypatch, _completed(fine))
    with django_capture_on_commit_callbacks(execute=True):
        check_source_text(str(source_check.queue_check(source).pk))
    assert not source.warnings.filter(code=source_check.NOT_WHOLE_WARNING).exists()
    assert fetched == [str(source.pk)]
    assert trimmed


def test_an_answer_that_names_no_story_changes_nothing(source, monkeypatch):
    _said(monkeypatch, _completed(_answer(_item("c0.p1"), story_start="c9.p9")))

    check_source_text(str(source_check.queue_check(source).pk))

    assert source.blocks.count() == 10
    assert "could not say where" in source_check.open_question(source)


def test_a_plan_that_is_used_up_is_asked_again_later(source, monkeypatch):
    _said(monkeypatch, {"status": "held", "reason": "The week is used up."})
    run = source_check.queue_check(source)

    check_source_text(str(run.pk))

    run.refresh_from_db()
    assert run.status == PipelineRun.Status.QUEUED
    # the wait is a row the clock sends in a quarter of an hour, not a message a worker holds
    wait = WaitingJob.objects.get()
    assert (wait.task.rsplit(".", 1)[1], wait.arguments) == ("check_source_text", [str(run.pk)])
    assert timedelta(minutes=14) < wait.due_at - timezone.now() <= timedelta(minutes=15)


def test_it_waits_for_the_books_other_jobs_and_not_for_the_production_waiting_for_it(
    source, monkeypatch
):
    from almonium_studio.productions.production import VERSION as PRODUCTION

    asked = _said(monkeypatch, _completed(_answer(_item("c0.p1"))))
    run = source_check.queue_check(source)
    PipelineRun.objects.create(
        edition=source, stage="adapt", status="running", processor_version=PRODUCTION
    )
    other = PipelineRun.objects.create(
        edition=source, stage="lexical", status="running", idempotency_key="words"
    )
    check_source_text(str(run.pk))
    assert not asked
    # it looks again in a minute
    wait = WaitingJob.objects.get()
    assert wait.arguments == [str(run.pk)]
    assert timedelta(seconds=50) < wait.due_at - timezone.now() <= timedelta(seconds=60)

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
    from almonium_studio.productions.production import Held, _source

    production = PipelineRun(edition=source)
    state = {"starts": {}, "log": []}
    assert _source(production, state, "B1")[0] == "wait"
    assert _source(production, state, "B1")[0] == "wait"
    assert state["starts"] == {"source check": 1}

    _said(monkeypatch, _completed(_answer(_item("c0.p1", sure=False, note="Who wrote it?"))))
    check_source_text(str(source_check.latest(source).pk))

    with pytest.raises(Held, match="Who wrote it"):
        _source(production, state, "B1")


def _chapter(source, number, blocks):
    chapter = Chapter.objects.create(edition=source, sequence=number, title=str(number))
    for place, (block_id, kind, text) in enumerate(blocks, 1):
        ContentBlock.objects.create(
            edition=source,
            chapter=chapter,
            block_id=block_id,
            sequence=place,
            block_type=kind,
            text=text,
        )


def test_the_model_sees_every_block_of_the_first_and_last_chapters(source):
    # Seven books kept the first half of an advertisement or a transcriber's list, because it
    # began among the blocks the outline left out (23 December 2026).
    advert = [(f"c9.p{n}", "paragraph", f"Novel {n}. " + "In cloth, 3s. " * 9) for n in range(60)]
    _chapter(source, 9, [("c9.h", "heading", "IX"), *advert])

    lines = source_check.outline(source).splitlines()

    shown = {line.split("]")[0][1:] for line in lines if line.startswith("[c9.")}
    assert shown == {"c9.h", *(block_id for block_id, _, _ in advert)}
    middle = next(line for line in lines if line.startswith("[c9.p30]"))
    assert "Novel 30." in middle and len(middle) < 90


def test_a_line_below_a_picture_is_shown_wherever_it_stands(source):
    for number in range(4, 12):
        story = [(f"c{number}.p{n}", "paragraph", STORY) for n in range(30)]
        if number == 7:
            story[14:14] = [
                ("c7.i1", "image", ""),
                ("c7.p90", "paragraph", "The dog on the road"),
                ("c7.i2", "image", ""),
                ("c7.p91", "paragraph", STORY),
            ]
        _chapter(source, number, story)

    seventh = source_check.outline(source).split("== chapter 7 ")[1].split("== chapter 8 ")[0]

    assert "[c7.p90] (after a picture) The dog on the road" in seventh
    assert "c7.p91" not in seventh and "c7.p13]" not in seventh
    assert seventh.count("…\n") >= 2


@pytest.mark.parametrize("asked_before", [False, True])
def test_a_second_copy_goes_before_the_model_is_asked(source, monkeypatch, asked_before):
    # the page brought another printing of both chapters, with a word changed here and there
    for number, text in ((4, f"{STORY} The dog {story(2)}"), (5, story(3).replace("x7 ", "x7a "))):
        chapter = Chapter.objects.create(edition=source, sequence=number, title="")
        ContentBlock.objects.create(
            edition=source,
            chapter=chapter,
            block_id=f"c{number}.p1",
            sequence=1,
            text=text,
            sentences=[{"id": f"c{number}.p1.s1", "start": 0, "end": len(text)}],
        )
    asked = _said(monkeypatch, _completed(_answer(repeated=False, incomplete=False)))
    run = source_check.queue_check(source)
    if asked_before:
        # checked before the rule: its old answer speaks of chapters that go now
        run.summary = {"answer": _answer(repeated=True, incomplete=False)}
        run.save(update_fields=["summary"])

    check_source_text(str(run.pk))

    run.refresh_from_db()
    assert run.status == "succeeded" and run.summary["copies_removed"] == 2
    assert len(asked) == 1 and not run.summary["answer"]["repeated"]
    assert list(source.chapters.order_by("sequence").values_list("sequence", flat=True)) == [
        0,
        1,
        2,
        3,
    ]
    assert "c4.p1" not in asked[0]["input"] and "c1.p4" in asked[0]["input"]
    # it is the check of the text as it is now, so nothing asks for another
    assert source_check.latest(source) == run


def test_a_long_passage_printed_twice_is_said(
    source, monkeypatch, django_capture_on_commit_callbacks
):
    monkeypatch.setattr("almonium_studio.sources.tasks.replace_source_text.delay", lambda pk: None)
    chapter = source.chapters.get(sequence=1)
    text = " ".join(story(3).split()[:200])
    ContentBlock.objects.create(
        edition=source,
        chapter=chapter,
        block_id="c1.p5",
        sequence=5,
        text=text,
        sentences=[{"id": "c1.p5.s1", "start": 0, "end": len(text)}],
    )
    _said(monkeypatch, _completed(_answer(repeated=False, incomplete=False)))

    with django_capture_on_commit_callbacks(execute=True):
        check_source_text(str(source_check.queue_check(source).pk))

    held = source.warnings.get(code=source_check.NOT_WHOLE_WARNING)
    assert "of its text twice" in held.message
