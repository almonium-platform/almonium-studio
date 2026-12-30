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

    monkeypatch.setattr("almonium_studio.spending.outside_calls.ask_for_job", ask)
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


def _shelf_only(source):
    from almonium_studio.catalog.models import SourceDownload

    SourceDownload.objects.create(
        edition=source,
        external_id=source.work_id,
        source_kind="eltec",
        source_page_url="https://example.org/road",
        download_url="https://example.org/road.xml",
        status=SourceDownload.Status.DOWNLOADED,
        shelf_only=True,
    )
    return Edition.objects.select_related("work", "source_download").get(pk=source.pk)


def test_chapters_that_are_not_the_books_own_hold_paid_work_and_never_the_shelf(
    source, monkeypatch
):
    # Записки кирпатого Мефістофеля came from ELTeC as one chapter of 73,168 words
    from almonium_studio.difficulty.chapter_analysis import queue_analysis
    from almonium_studio.extras.book_summaries import sound
    from almonium_studio.productions.production import Held, _source
    from almonium_studio.publishing import gate

    source = _shelf_only(source)
    doubted = _answer(chapters_plausible=False, chapters_note="A novel of 23 chapters as one.")
    _said(monkeypatch, _completed(doubted))

    check_source_text(str(source_check.queue_check(source).pk))

    held = source.warnings.get(code=source_check.CHAPTERS_WARNING)
    assert held.severity == "warning" and held.resolved_at is None
    assert held.message.startswith(
        "The 4 chapter(s) are perhaps not the book's own division: A novel of 23 chapters as one."
    )
    # the text goes to the shelf: the note is no reason to keep it back
    assert gate.shelf_check_blocker(source) == ""
    assert "division" not in gate.publication_blocker(source)
    # and nothing is paid for on it: no level or translation, no level reading, no summary
    with pytest.raises(Held, match="not the book's own division"):
        _source(PipelineRun(edition=source), {"starts": {}, "log": []}, "B1")
    assert source_check.unsound(source) == held.message
    with pytest.raises(ValueError, match="The level reading is not started on this text"):
        queue_analysis(str(source.pk))
    assert not sound(Edition.objects.filter(pk=source.pk)).exists()

    # marked as resolved on the book's page, the book is held no longer
    source.warnings.filter(pk=held.pk).update(resolved_at=timezone.now())
    assert source_check.unsound(source) == "" and source_check.open_question(source) == ""
    assert sound(Edition.objects.filter(pk=source.pk)).exists()


def test_a_check_of_the_text_as_it_is_now_takes_the_old_doubt_with_it(source, monkeypatch):
    _said(monkeypatch, _completed(_answer(chapters_plausible=False, chapters_note="One chapter.")))
    check_source_text(str(source_check.queue_check(source).pk))
    assert source.warnings.filter(code=source_check.CHAPTERS_WARNING).count() == 1

    # the text changed and is checked again; this time the chapters are the book's
    ContentBlock.objects.filter(edition=source, block_id="c2.p3").update(text="THE END.")
    _said(monkeypatch, _completed(_answer(chapters_plausible=True, chapters_note="")))
    check_source_text(str(source_check.queue_check(source).pk))

    assert not source.warnings.filter(code=source_check.CHAPTERS_WARNING).exists()


def test_a_book_checked_before_the_question_about_chapters_is_not_asked_again(source, monkeypatch):
    # 172 books had been checked when the question was added (26 December 2026). Their answers
    # have no word on the chapters, as ``_answer()`` here has none.
    from almonium_studio.productions.production import _source
    from almonium_studio.publishing import gate

    old = _answer(_item("c0.p1"))
    assert "chapters_plausible" not in old
    asked = _said(monkeypatch, _completed(old))
    check_source_text(str(source_check.queue_check(source).pk))
    source = _shelf_only(source)
    checked = source.pipeline_runs.get(stage=PipelineRun.Stage.SOURCE_CHECK)
    assert checked.status == PipelineRun.Status.SUCCEEDED and len(asked) == 1
    assert checked.processor_version == source_check.VERSION == "source-check-v2"

    def never(request, *, pipeline_run=None):
        raise AssertionError("A checked book was asked again.")

    monkeypatch.setattr("almonium_studio.spending.outside_calls.ask_for_job", never)
    queued = []
    monkeypatch.setattr(source_check, "queue_check", lambda edition: queued.append(edition))

    # its check is found by the text's hash, whatever the question was when it was asked
    assert source_check.latest(source) == checked
    # nothing that waits for a check waits, and nothing asks for a new one
    assert gate.shelf_check_blocker(source) == ""
    state = {"starts": {}, "log": []}

    class PastTheCheck(Exception):
        pass

    def reading(edition_id):
        raise PastTheCheck

    # a production goes straight past the check, to the book's level reading
    monkeypatch.setattr("almonium_studio.difficulty.chapter_analysis.queue_analysis", reading)
    with pytest.raises(PastTheCheck):
        _source(PipelineRun(edition=source), state, "B1")
    assert "source check" not in state["starts"] and queued == []
    check_source_text(str(checked.pk))  # sent again by a late message: it has answered
    # and an answer without the new word says nothing against the book
    assert source_check.unsound(source) == "" and source_check.open_question(source) == ""
    assert not source.warnings.filter(code=source_check.CHAPTERS_WARNING).exists()
    assert source.pipeline_runs.filter(stage=PipelineRun.Stage.SOURCE_CHECK).count() == 1


def test_a_check_waiting_since_before_the_question_is_neither_doubled_nor_paid_twice(
    source, monkeypatch
):
    # queued before the release, under the name the old code gave it
    waiting = source_check.queue_check(source)
    digest = _edition_content_hash(source)
    assert waiting.idempotency_key == f"{source.pk}:{digest}:source-check:source-check-v2"
    assert source_check.queue_check(source) == waiting  # the new code finds it, not a second

    # one that had its answer already and was stopped before it acted on it keeps that answer
    waiting.summary = {"answer": _answer(_item("c0.p1"))}
    waiting.save(update_fields=["summary"])
    asked = _said(monkeypatch, {"status": "failed", "error": "must not be asked"})

    check_source_text(str(waiting.pk))

    waiting.refresh_from_db()
    assert asked == [] and waiting.status == PipelineRun.Status.SUCCEEDED
    assert not source.warnings.filter(code=source_check.CHAPTERS_WARNING).exists()


def test_the_model_is_asked_about_the_chapters_and_told_which_were_cut_by_length(source):
    Chapter.objects.filter(edition=source, sequence=2).update(continues=True)

    request = source_check._request(source)

    assert {"chapters_plausible", "chapters_note"} <= set(request["schema"]["required"])
    assert "chapters_plausible: false when the chapters" in request["instructions"]
    lines = request["input"].splitlines()
    assert next(line for line in lines if line.startswith("== chapter 2")).endswith(
        "| (the chapter before goes on)"
    )
    assert "goes on" not in next(line for line in lines if line.startswith("== chapter 1"))


def test_the_check_names_the_one_chapter_a_reader_is_given(source, monkeypatch):
    from almonium_studio.sources import only_chapter

    request = source_check._request(source)
    assert set(only_chapter.FIELDS) <= set(request["schema"]["required"])
    assert "if a reader is given one chapter" in request["instructions"]

    # the heading of the chapter it names goes with the publisher's lines: the next block says it
    answer = _answer(
        _item("c2.h1"),
        collection=True,
        only_chapter=2,
        only_chapter_last=2,
        only_chapter_why="A whole tale.",
    )
    _said(monkeypatch, _completed(answer))
    check_source_text(str(source_check.queue_check(source).pk))

    assert only_chapter.said(source) == {
        "collection": True,
        "block": "c2.p2",
        "last": "",
        "why": "A whole tale.",
    }


def test_an_answer_from_before_the_question_names_no_chapter(source, monkeypatch):
    from almonium_studio.sources import only_chapter

    _said(monkeypatch, _completed(_answer()))
    check_source_text(str(source_check.queue_check(source).pk))

    assert only_chapter.said(source) is None


@pytest.fixture
def both_plans(source, settings, monkeypatch, tmp_path):
    from almonium_studio.spending import plan_pause

    settings.AI_PLANS = "codex,claude-code"
    settings.CODEX_HOMES = [str(tmp_path / "codex")]
    settings.CLAUDE_CONFIG_DIRS = [str(tmp_path / "claude")]
    monkeypatch.setattr(plan_pause, "apply_to_workers", lambda: {})
    return source_check.queue_check(source)


@pytest.mark.django_db(transaction=True)
def test_source_check_uses_low_effort_and_recovers_either_seat(both_plans, monkeypatch, settings):
    from almonium_studio.ai import gateway
    from almonium_studio.ai.cli_calls import AllowanceUsedUp
    from almonium_studio.ai.models import current
    from almonium_studio.catalog.models import AIRun
    from almonium_studio.spending import outside_calls

    run = both_plans
    sent = []

    class Answer:
        def respond(self, body):
            sent.append(body)
            if body["model"] == current("sol"):
                raise AllowanceUsedUp("quota")
            return {"output": [{"content": [{"text": json.dumps(_answer())}]}]}

    def provider(seat, *, job, respect_meters):
        assert job == "source_check" and respect_meters
        return Answer()

    monkeypatch.setattr(gateway, "provider", provider)
    assert source_check.ask(run) == _answer()
    assert [r["model"] for r in sent] == [current("sol"), current("sonnet")]
    assert all(r["reasoning"] == {"effort": "low"} and "learner_text" not in r for r in sent)
    assert AIRun.objects.get().pipeline_run == run
    # A different worker can recover the older Sonnet answer with only Codex installed.
    settings.AI_PLANS = "codex"
    assert source_check.applies(run.edition)
    assert outside_calls.ask_for_job(source_check._request(run.edition), pipeline_run=run)["cached"]
    assert len(sent) == 2


def test_exhausted_models_keep_the_shelf_gate_and_wait_for_either(both_plans, monkeypatch):
    from almonium_studio.ai import gateway
    from almonium_studio.catalog.models import PlanMeterReading

    for provider, name in [("codex", "codex"), ("claude-code", "claude")]:
        PlanMeterReading.objects.create(provider=provider, account=name, week_percent=100)
    monkeypatch.setattr(gateway, "provider", lambda *a, **kw: pytest.fail("no lower tier"))
    assert source_check.applies(both_plans.edition)
    check_source_text(str(both_plans.pk))
    both_plans.refresh_from_db()
    assert both_plans.status == PipelineRun.Status.QUEUED
    assert not WaitingJob.objects.get().plan


@pytest.mark.django_db(transaction=True)
def test_unfinished_charge_keeps_its_seat_then_adopts_the_receipt(both_plans, monkeypatch):
    import uuid

    from almonium_studio.ai import gateway
    from almonium_studio.catalog.models import PlanMeterReading, PurchaseReceipt
    from almonium_studio.spending import outside_calls

    run = both_plans
    request = {**source_check._request(run.edition), "seat": "claude-code:sonnet:low"}
    receipt = PurchaseReceipt.objects.create(
        digest=outside_calls.identity(request),
        attempt=uuid.uuid4(),
        provider="claude-code",
        operation="outside",
    )
    PlanMeterReading.objects.create(provider="claude-code", account="claude", week_percent=100)
    monkeypatch.setattr(gateway, "provider", lambda *a, **kw: pytest.fail("already bought"))
    assert source_check.ask(run) is None
    receipt.answer = {"output": [{"content": [{"text": json.dumps(_answer())}]}]}
    receipt.save()
    assert source_check.ask(run) == _answer()
    assert not PurchaseReceipt.objects.exists()
    assert run.ai_runs.get().model_configuration.provider == "claude-code"


def test_source_check_can_still_be_pinned_or_disabled(source, settings):
    settings.SOURCE_CHECK_SEAT = "claude-code:sonnet:low"
    assert source_check.applies(source) and source_check.waits_for() == "claude-code"
    settings.AI_PLANS = "codex"
    assert not source_check.applies(source)
    settings.SOURCE_CHECK_SEAT = ""
    assert not source_check.applies(source)


@pytest.mark.django_db(transaction=True)
def test_check_uses_sol_when_sonnet_is_full_and_records_spent_failure(both_plans, monkeypatch):
    from almonium_studio.ai import gateway
    from almonium_studio.ai.cli_calls import AllowanceUsedUp
    from almonium_studio.ai.models import current
    from almonium_studio.catalog.models import PlanMeterReading

    PlanMeterReading.objects.create(provider="claude-code", account="claude", week_percent=100)
    attempts = []

    class PaidFailure:
        def respond(self, body):
            attempts.append(body["model"])
            raise AllowanceUsedUp("week", {"usage": {"input_tokens": 10000}})

    monkeypatch.setattr(gateway, "provider", lambda *args, **kwargs: PaidFailure())
    assert source_check.ask(both_plans) is None
    failure = both_plans.ai_runs.get()
    assert failure.status == "failed" and failure.estimated_cost_usd > 0
    assert attempts == [current("sol")]
