import json
import uuid
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from almonium_studio.catalog.models import (
    AIRun,
    Chapter,
    ContentBlock,
    Edition,
    PipelineRun,
    Work,
)
from almonium_studio.jobs import handover
from almonium_studio.jobs.causes import StillRunning
from almonium_studio.levels.book_adaptation import book_plan, queue_book, run_book

pytestmark = pytest.mark.django_db


@pytest.fixture
def source(settings, monkeypatch):
    settings.OPENAI_API_KEY = "fake"
    settings.OPENAI_TRANSLATION_QUALITY_MODEL = "test-model"
    monkeypatch.setattr("almonium_studio.levels.tasks.adapt_book.delay", lambda _: None)
    monkeypatch.setattr("almonium_studio.levels.tasks.enrich_adapted_book.delay", lambda _: None)
    work = Work.objects.create(slug="book-adapt", title="Novel", author="Author")
    edition = Edition.objects.create(
        work=work,
        slug="novel-en",
        title="Novel",
        author="Author",
        language="en",
        cefr_level="C1",
        status="ready",
    )
    for seq in (1, 2, 3, 4):
        chapter = Chapter.objects.create(edition=edition, sequence=seq, title=f"Chapter {seq}")
        ContentBlock.objects.create(
            edition=edition,
            chapter=chapter,
            sequence=1,
            block_id=f"c{seq}.p1",
            align_group=uuid.uuid4(),
            text="He opened the door.",
        )
    return edition


class Provider:
    def __init__(self, fail=None, hook=None):
        self.calls = 0
        self.fail = fail
        self.hook = hook

    def respond(self, body):
        self.calls += 1
        source = json.loads(body["input"])
        blocks = [
            {"block_id": b["block_id"], "text": b["text"], "decision": "kept", "reason": ""}
            for b in source["blocks"]
        ]
        if self.calls == self.fail:
            blocks = []
        if self.hook:
            self.hook()
        return {
            "id": "response",
            "status": "completed",
            "usage": {"input_tokens": 100, "output_tokens": 50},
            "output": [
                {
                    "type": "message",
                    "content": [
                        {
                            "type": "output_text",
                            "text": json.dumps({"blocks": blocks, "review_notes": []}),
                        }
                    ],
                }
            ],
        }


@pytest.mark.parametrize("target_level", ["B1", "B2"])
def test_complete_book_is_separate_aligned_review_only_and_idempotent(source, target_level):
    before = book_plan(source)["source_hash"]
    run = queue_book(source.id, target_level=target_level)
    assert queue_book(source.id, target_level=target_level).id == run.id
    provider = Provider()
    run_book(run.id, provider=provider)
    run_book(run.id, provider=provider)
    target = Edition.objects.get(pk=run.edition_id)
    assert provider.calls == 4
    assert target.blocks.count() == source.blocks.count()
    assert target.chapters.count() == source.chapters.count()
    assert target.cefr_level is None
    # The level is a field and a chip; the title is the work's, untouched.
    assert target.title == source.title and target.author == source.author
    assert target.status == "review"
    assert target.auto_publish is False
    assert target.edition_type == "adaptation"
    assert target.supports_parallel_reading
    assert target.source_edition_id == source.id
    assert target.warnings.filter(code="adaptation_fidelity_review", resolved_at=None).exists()
    assert target.ai_runs.count() == 4
    assert source.ai_runs.count() == 0
    assert target.pipeline_runs.filter(stage="align", status="succeeded").exists()
    for block in target.blocks.all():
        original = source.blocks.get(block_id=block.block_id)
        assert block.align_group == original.align_group
        assert block.attributes["adaptation"]["source_revision"] == before
        assert block.attributes["adaptation"]["decision"] == "kept"
        assert block.attributes["adaptation"]["target_level"] == target_level
    source.refresh_from_db()
    assert source.cefr_level == "C1" and source.status == "ready"
    assert book_plan(source)["source_hash"] == before


def test_same_level_modernisation_keeps_original_and_has_distinct_register(source):
    run = queue_book(source.id, target_level="C1")
    assert run.processor_version == "modernisation-book-v1"
    run_book(run.id, provider=Provider())
    target = Edition.objects.get(pk=run.edition_id)
    assert target.literary_register == Edition.LiteraryRegister.LIGHTLY_MODERNISED
    assert target.source_edition_id == source.id
    assert target.blocks.count() == source.blocks.count()
    assert source.blocks.count() == 4
    assert target.status == Edition.Status.REVIEW


@pytest.mark.parametrize("target_level", ["B1", "B2"])
def test_failure_never_creates_partial_book_and_retry_reuses_completed_chunks(source, target_level):
    run = queue_book(source.id, target_level=target_level)
    provider = Provider(fail=2)
    with pytest.raises(ValueError):
        run_book(run.id, provider=provider)
    assert not run.edition.blocks.exists()
    failed = AIRun.objects.get(status="failed")
    assert failed.estimated_cost_usd > 0
    run = queue_book(source.id, target_level=target_level)
    retry = Provider()
    run_book(run.id, provider=retry)
    # only the failed chapter is bought: the book was written on past it
    assert retry.calls == 1
    assert run.edition.blocks.count() == 4
    failed.refresh_from_db()
    assert failed.status == "failed"


def test_windowing_preserves_all_blocks_and_empty_chapters(source, monkeypatch):
    monkeypatch.setattr("almonium_studio.levels.book_adaptation.MAX_CHARS", 25)
    chapter = source.chapters.first()
    ContentBlock.objects.create(
        edition=source,
        chapter=chapter,
        sequence=2,
        block_id="extra",
        text="Another short line.",
        align_group=uuid.uuid4(),
    )
    Chapter.objects.create(edition=source, sequence=5, title="Empty chapter")
    blank = Chapter.objects.create(edition=source, sequence=6, title="Illustration")
    ContentBlock.objects.create(
        edition=source,
        chapter=blank,
        sequence=1,
        block_id="image",
        align_group=uuid.uuid4(),
        block_type="image",
        text="",
        attributes={"src": "cover.jpg"},
    )
    plan = book_plan(source)
    assert len(plan["windows"]) == 6
    run = queue_book(source.id)
    provider = Provider()
    run_book(run.id, provider=provider)
    assert provider.calls == 5  # The empty image block is copied, not sent to AI.
    assert run.edition.blocks.count() == 6
    assert run.edition.chapters.count() == 6
    assert run.edition.blocks.get(block_id="image").attributes["src"] == "cover.jpg"


def test_finish_only_prevents_a_new_edition_but_reuses_existing_writing(source):
    from almonium_studio.productions.only_started import set_only_started, writing_begun

    run = queue_book(source.id, target_level="B2")
    set_only_started(True)
    assert writing_begun(source, "B2")
    assert not writing_begun(source, "B1")
    assert queue_book(source.id, target_level="B2").pk == run.pk
    with pytest.raises(ValueError, match="Only work already started"):
        queue_book(source.id, target_level="B1")
    assert source.derived_editions.count() == 1


def test_source_edit_during_generation_prevents_materialization(source):
    run = queue_book(source.id)

    def edit():
        source.blocks.filter(block_id="c4.p1").update(text="Source was revised.")

    with pytest.raises(ValueError, match="Source changed"):
        run_book(run.id, provider=Provider(hook=edit))
    assert not run.edition.blocks.exists()
    # the write starts over under a new identity, into the same edition: no twin is made
    from almonium_studio.productions.only_started import set_only_started

    set_only_started(True)
    again = queue_book(source.id)
    assert again.id != run.id and again.edition_id == run.edition_id


def test_private_and_oversized_sources_fail_before_creating_target(source):
    source.work.visibility = Work.Visibility.PRIVATE
    source.work.save()
    with pytest.raises(ValueError, match="public"):
        queue_book(source.id)
    source.work.visibility = Work.Visibility.PUBLIC
    source.work.save()
    source.blocks.filter(block_id="c1.p1").update(text="x" * 40001)
    with pytest.raises(ValueError, match="window limit"):
        queue_book(source.id)
    assert Edition.objects.count() == 1
    assert AIRun.objects.count() == 0


def test_staff_route_and_failed_retry_do_not_call_translation(client, source, monkeypatch):
    url = reverse("catalog:queue-book-adaptation", args=[source.id])
    assert client.post(url).status_code == 302
    assert Edition.objects.count() == 1
    user = get_user_model().objects.create_user(username="staff", is_staff=True)
    client.force_login(user)
    assert client.get(url).status_code == 405
    response = client.post(url)
    assert response.status_code == 302
    target = source.derived_editions.get()
    run = target.pipeline_runs.get(processor_version="b2-book-v1")
    with pytest.raises(ValueError):
        run_book(run.id, provider=Provider(fail=1))

    def unexpected(*args, **kwargs):
        pytest.fail("Adaptation must not retry as translation")

    monkeypatch.setattr(
        "almonium_studio.translations.tasks.translate_edition_inline.delay", unexpected
    )
    response = client.post(reverse("catalog:retry-edition", args=[target.id]))
    assert response.status_code == 302
    run.refresh_from_db()
    assert run.status == "queued"


def test_adaptation_panel_is_collapsible_and_absent_from_the_generated_edition(client, source):
    client.force_login(get_user_model().objects.create_user(username="staff", is_staff=True))
    target = queue_book(source.id).edition
    source_page = client.get(reverse("catalog:edition-detail", args=[source.id]))
    body = source_page.content.decode()
    assert '<details class="panel collapsible-panel adaptation-panel" id="adaptation">' in body
    assert 'Generate B2 pilot<span class="cost">' in body
    assert 'Generate / resume B2 edition<span class="cost">' in body
    # The generated book must not offer to adapt itself again.
    target_page = client.get(reverse("catalog:edition-detail", args=[target.id]))
    body = target_page.content.decode()
    assert "adaptation-panel" not in body
    assert "Generate B2 pilot" not in body
    assert '<span class="summary-title">B2 adaptation</span>' in body


def test_b1_and_b2_are_siblings_with_distinct_generation_identities(source):
    from almonium_studio.levels.adaptation_quality import adaptation_target

    b1 = queue_book(source.id, target_level="B1")
    b2 = queue_book(source.id, target_level="B2")
    assert b1.id != b2.id and b1.edition_id != b2.edition_id
    assert b1.edition.source_edition_id == b2.edition.source_edition_id == source.id
    assert adaptation_target(b1.edition) == "B1"
    assert adaptation_target(b2.edition) == "B2"


def test_book_rejects_unsupported_level_before_creating_edition(source):
    with pytest.raises(ValueError, match="B1 or B2"):
        queue_book(source.id, target_level="A2")
    assert not source.derived_editions.exists()


def test_b1_failed_staff_retry_preserves_target(client, source):
    run = queue_book(source.id, target_level="B1")
    with pytest.raises(ValueError):
        run_book(run.id, provider=Provider(fail=1))
    client.force_login(get_user_model().objects.create_user("b1retry", is_staff=True))
    response = client.post(reverse("catalog:retry-edition", args=[run.edition_id]))
    assert response.status_code == 302
    run.refresh_from_db()
    assert run.status == "queued" and run.summary["target_level"] == "B1"
    assert source.derived_editions.count() == 1


def test_a_plan_change_after_a_failed_write_resumes_the_same_edition_and_its_paid_chapters(
    source,
):
    """A corrected chapter title used to give the write a new identity and a new edition."""

    run = queue_book(source.id, target_level="B2")
    with pytest.raises(ValueError):
        run_book(run.id, provider=Provider(fail=2))
    assert not run.edition.blocks.exists()
    Chapter.objects.filter(edition=source, sequence=1).update(title="Chapter One")

    again = queue_book(source.id, target_level="B2")

    assert again.id != run.id and again.edition_id == run.edition_id
    retry = Provider()
    run_book(again.id, provider=retry)
    # the chapters answered before the title changed are taken, not bought again
    assert retry.calls == 1
    assert again.edition.blocks.count() == 4
    assert AIRun.objects.filter(request_payload__reused_from__isnull=False).count() == 1
    assert Edition.objects.filter(source_edition=source).count() == 1


def test_a_text_answered_for_one_edition_of_the_source_is_not_bought_for_another(source):
    first = queue_book(source.id, target_level="B2")
    run_book(first.id, provider=Provider())
    assert first.edition.blocks.count() == 4
    source.title = "Novel, corrected"
    source.save(update_fields=["title", "updated_at"])

    second = queue_book(source.id, target_level="B2")

    assert second.edition_id != first.edition_id
    nothing = Provider()
    run_book(second.id, provider=nothing)
    assert nothing.calls == 0
    assert second.edition.blocks.count() == 4
    reused = AIRun.objects.filter(edition=second.edition)
    assert reused.count() == 4 and all(r.estimated_cost_usd in (None, 0) for r in reused)


def test_an_answer_recorded_before_the_text_identity_was_kept_is_still_taken(source):
    first = queue_book(source.id, target_level="B2")
    run_book(first.id, provider=Provider())
    for paid in AIRun.objects.filter(edition=first.edition):
        paid.request_payload.pop("text_hash")
        paid.save(update_fields=["request_payload"])
    source.title = "Novel, corrected"
    source.save(update_fields=["title", "updated_at"])

    second = queue_book(source.id, target_level="B2")
    nothing = Provider()
    run_book(second.id, provider=nothing)

    assert second.edition_id != first.edition_id
    assert nothing.calls == 0 and second.edition.blocks.count() == 4


def test_the_search_for_a_paid_answer_opens_only_this_books_adaptations(source):
    """Asked through the edition's source, it read every call of every book (26 December 2026)."""

    first = queue_book(source.id, target_level="B2")
    run_book(first.id, provider=Provider())
    source.title = "Novel, corrected"
    source.save(update_fields=["title", "updated_at"])

    with CaptureQueriesContext(connection) as queries:
        second = queue_book(source.id, target_level="B2")
        run_book(second.id, provider=Provider())

    searches = [
        q["sql"]
        for q in queries
        if 'FROM "catalog_airun"' in q["sql"] and "text_hash" in q["sql"].split(" WHERE ", 1)[-1]
    ]
    assert searches
    for sql in searches:
        assert '"catalog_airun"."edition_id" IN (' in sql
        assert '"catalog_airun"."prompt_template_id" IN (' in sql
        assert 'JOIN "catalog_edition"' not in sql


def test_a_window_the_adapter_mangles_is_asked_again_over_its_halves(source):
    """The adapter loses block ids over long windows (16 of 37 such failures were at the
    100-block cap). Instead of failing the book twice and holding it, the window is split."""

    chapter = Chapter.objects.create(edition=source, sequence=5, title="Chapter 5")
    for n in range(1, 5):
        ContentBlock.objects.create(
            edition=source,
            chapter=chapter,
            sequence=n,
            block_id=f"c5.p{n}",
            align_group=uuid.uuid4(),
            text=f"Sentence {n} of a long chapter.",
        )

    class Mangling(Provider):
        def respond(self, body):
            response = super().respond(body)
            if len(json.loads(body["input"])["blocks"]) == 4:
                # drops the block ids over the whole window, keeps them over halves
                answer = json.loads(response["output"][0]["content"][0]["text"])
                response["output"][0]["content"][0]["text"] = json.dumps(
                    {**answer, "blocks": answer["blocks"][1:]}
                )
            return response

    run = queue_book(source.id, target_level="B2")
    provider = Mangling()
    run_book(run.id, provider=provider)

    run.refresh_from_db()
    assert run.status == "succeeded"
    assert run.edition.blocks.count() == 8
    assert run.summary["split_windows"] == 1
    # four one-block chapters, one mangled whole window, two halves
    assert provider.calls == 4 + 1 + 2


def test_a_book_started_again_does_not_buy_the_mangled_window_a_second_time(source):
    """The window is answered through its halves; only what the book still lacks is asked."""

    long_chapter = Chapter.objects.create(edition=source, sequence=5, title="Chapter 5")
    for n in range(1, 5):
        ContentBlock.objects.create(
            edition=source,
            chapter=long_chapter,
            sequence=n,
            block_id=f"c5.p{n}",
            align_group=uuid.uuid4(),
            text=f"Sentence {n} of a long chapter.",
        )
    last = Chapter.objects.create(edition=source, sequence=6, title="Chapter 6")
    ContentBlock.objects.create(
        edition=source,
        chapter=last,
        sequence=1,
        block_id="c6.p1",
        align_group=uuid.uuid4(),
        text="The last chapter of the book.",
    )

    class Mangling(Provider):
        def __init__(self, breaks: bool):
            super().__init__()
            self.breaks = breaks

        def respond(self, body):
            blocks = json.loads(body["input"])["blocks"]
            if self.breaks and blocks[0]["block_id"] == "c6.p1":
                self.calls += 1
                raise ValueError("The provider broke on the last chapter.")
            response = super().respond(body)
            if len(blocks) == 4:
                answer = json.loads(response["output"][0]["content"][0]["text"])
                response["output"][0]["content"][0]["text"] = json.dumps(
                    {**answer, "blocks": answer["blocks"][1:]}
                )
            return response

    run = queue_book(source.id, target_level="B2")
    first = Mangling(breaks=True)
    with pytest.raises(ValueError, match="broke on the last chapter"):
        run_book(run.id, provider=first)
    # four one-block chapters, the mangled window, its two halves, the chapter that broke
    assert first.calls == 4 + 1 + 2 + 1

    again = queue_book(source.id, target_level="B2")
    second = Mangling(breaks=False)
    run_book(again.id, provider=second)

    again.refresh_from_db()
    assert again.status == "succeeded" and again.edition.blocks.count() == 9
    assert second.calls == 1


def _long_chapter(source, kinds):
    chapter = Chapter.objects.create(edition=source, sequence=5, title="Chapter 5")
    for n, kind in enumerate(kinds, start=1):
        ContentBlock.objects.create(
            edition=source,
            chapter=chapter,
            sequence=n,
            block_id=f"c5.b{n}",
            block_type=kind,
            align_group=uuid.uuid4(),
            text=f"Line {n} of chapter five.",
        )
    return chapter


class Touching(Provider):
    """Rewrites every block of the long chapter, the ones it may not touch among them."""

    def respond(self, body):
        response = super().respond(body)
        answer = json.loads(response["output"][0]["content"][0]["text"])
        for block in answer["blocks"]:
            if block["block_id"].startswith("c5."):
                block.update(text=block["text"] + " Rewritten.", decision="adapted", reason="x")
        response["output"][0]["content"][0]["text"] = json.dumps(answer)
        return response


def test_a_heading_the_adapter_touched_is_put_back_and_the_window_is_kept(source):
    """What a heading or a verse line must say is known: the window is not thrown away."""

    _long_chapter(source, ["heading", "paragraph", "verse_line", "paragraph"])
    run = queue_book(source.id, target_level="B2")
    provider = Touching()

    run_book(run.id, provider=provider)

    run.refresh_from_db()
    assert run.status == "succeeded" and provider.calls == 5
    written = {b.block_id: b.text for b in run.edition.blocks.filter(block_id__startswith="c5.")}
    assert written["c5.b1"] == "Line 1 of chapter five."
    assert written["c5.b3"] == "Line 3 of chapter five."
    assert written["c5.b2"] == "Line 2 of chapter five. Rewritten."
    warned = AIRun.objects.get(response_payload__adaptation__blocks__0__block_id="c5.b1")
    assert sum("put back" in w for w in warned.response_payload["warnings"]) == 2


def test_an_adapter_that_touched_many_protected_blocks_is_still_refused(source):
    _long_chapter(source, ["heading", "verse_line", "verse_line", "verse_line", "paragraph"])
    run = queue_book(source.id, target_level="B2")

    with pytest.raises(ValueError, match="Protected block changed: c5.b4"):
        run_book(run.id, provider=Touching())


def test_a_window_that_got_no_answer_in_time_is_asked_over_its_halves(source):
    """Asked whole again it timed out again, and the book was held with the rest written."""

    from almonium_studio.ai.cli_calls import NoAnswerInTime

    _long_chapter(source, ["paragraph"] * 4)

    class Slow(Provider):
        def respond(self, body):
            if len(json.loads(body["input"])["blocks"]) == 4:
                self.calls += 1
                raise NoAnswerInTime("The plan CLI gave no answer within its timeout.", None)
            return super().respond(body)

    run = queue_book(source.id, target_level="B2")
    provider = Slow()
    run_book(run.id, provider=provider)

    run.refresh_from_db()
    assert run.status == "succeeded" and run.edition.blocks.count() == 8
    # four one-block chapters, the window that got no answer, its two halves
    assert provider.calls == 4 + 1 + 2


# -- a passage its writer will not write ---------------------------------------------------


class Refusing(Provider):
    """Declines any passage that holds one of these blocks, as GPT did chapter 3 of Der Prozess:
    first by leaving the paragraphs out, then by sending them back empty, each time with a note."""

    def __init__(self, refused: dict[str, set[str]], empty: bool = False):
        super().__init__()
        self.refused, self.empty, self.asked = refused, empty, []

    def respond(self, body):
        blocks = [b["block_id"] for b in json.loads(body["input"])["blocks"]]
        self.asked.append((body["model"], blocks))
        response = super().respond(body)
        if self.refused.get(body["model"], set()) & set(blocks):
            answer = {
                "blocks": [
                    {"block_id": b, "text": "", "decision": "adapted", "reason": "Blockiert."}
                    for b in blocks
                ]
                if self.empty
                else [],
                "review_notes": ["Ein Inhaltsfilter hat die Ausgabe blockiert."],
            }
            response["output"][0]["content"][0]["text"] = json.dumps(answer)
        return response


SECOND = "claude-opus-5-6"


@pytest.fixture
def second_writer(settings):
    settings.AI_PLANS = "claude-code"
    settings.SECOND_WRITER = f"claude-code:{SECOND}"


@pytest.mark.parametrize("empty", [False, True])
def test_a_refused_passage_goes_whole_to_the_second_writer(source, second_writer, empty):
    _long_chapter(source, ["heading", "paragraph", "paragraph"])
    run = queue_book(source.id, target_level="B2")
    provider = Refusing({"test-model": {"c5.b2"}}, empty)

    run_book(run.id, provider=provider)

    run.refresh_from_db()
    assert run.status == "succeeded" and run.edition.blocks.count() == 7
    window = ["c5.b1", "c5.b2", "c5.b3"]
    # the writer that refused is not asked a second time
    assert [ask for ask in provider.asked if len(ask[1]) > 1] == [
        ("test-model", window),
        (SECOND, window),
    ]
    assert run.summary["second_writer"] == window


class LeavingNotes(Refusing):
    """Writes the passage but for these paragraphs, and leaves a line in brackets in their place."""

    def respond(self, body):
        blocks = [b["block_id"] for b in json.loads(body["input"])["blocks"]]
        self.asked.append((body["model"], blocks))
        response = Provider.respond(self, body)
        left = self.refused.get(body["model"], set())
        answer = json.loads(response["output"][0]["content"][0]["text"])
        for block in answer["blocks"]:
            if block["block_id"] in left:
                block.update(text="[Passage left out.]", decision="adapted", reason="Omitted.")
        response["output"][0]["content"][0]["text"] = json.dumps(answer)
        return response


def test_a_note_where_a_paragraph_belongs_is_a_refusal_of_the_passage(source, second_writer):
    _long_chapter(source, ["heading", "paragraph", "paragraph"])
    run = queue_book(source.id, target_level="B2")
    provider = LeavingNotes({"test-model": {"c5.b2"}})

    run_book(run.id, provider=provider)

    run.refresh_from_db()
    window = ["c5.b1", "c5.b2", "c5.b3"]
    assert run.status == "succeeded" and run.summary["second_writer"] == window
    assert [ask for ask in provider.asked if len(ask[1]) > 1] == [
        ("test-model", window),
        (SECOND, window),
    ]
    assert not run.edition.blocks.filter(text__startswith="[").exists()


def test_where_both_refuse_the_rest_is_written_and_the_paragraph_is_named(source, second_writer):
    from almonium_studio.levels.book_adaptation import UNWRITTEN

    _long_chapter(source, ["paragraph"] * 4)
    _last = Chapter.objects.create(edition=source, sequence=9, title="Chapter 9")
    ContentBlock.objects.create(
        edition=source,
        chapter=_last,
        sequence=1,
        block_id="c9.p1",
        align_group=uuid.uuid4(),
        text="The end.",
    )
    both = {"test-model": {"c5.b2"}, SECOND: {"c5.b2"}}
    run = queue_book(source.id, target_level="B2")
    provider = Refusing(both)
    with pytest.raises(ValueError, match=UNWRITTEN) as failed:
        run_book(run.id, provider=provider)

    assert "c5.b2 (" in str(failed.value) and "c5.b1" not in str(failed.value)
    # the book went on past it, and nothing with a gap in it was made
    assert ("test-model", ["c9.p1"]) in provider.asked
    run.refresh_from_db()
    assert run.status == "failed" and not run.edition.blocks.exists()

    # started again by a person, only that paragraph is asked about
    again = queue_book(source.id, target_level="B2")
    second = Refusing({"test-model": {"c5.b2"}})
    run_book(again.id, provider=second)
    again.refresh_from_db()
    assert second.asked == [(SECOND, ["c5.b2"])]
    assert again.status == "succeeded" and again.edition.blocks.count() == 9


def test_without_a_second_writer_a_refusal_is_looked_for_down_to_the_paragraph(source):
    _long_chapter(source, ["paragraph"] * 4)
    run = queue_book(source.id, target_level="B2")
    with pytest.raises(ValueError, match="No writer could write c5.b3 "):
        run_book(run.id, provider=Refusing({"test-model": {"c5.b3"}}))


def test_an_answer_that_is_no_answer_goes_to_the_second_writer(source, second_writer):
    class Chatting(Refusing):
        def respond(self, body):
            response = super().respond(body)
            if body["model"] == "test-model" and self.asked[-1][1] == ["c2.p1"]:
                response["output"][0]["content"][0]["text"] = "I cannot help with that."
            return response

    run = queue_book(source.id, target_level="B2")
    run_book(run.id, provider=Chatting({}))
    run.refresh_from_db()
    assert run.status == "succeeded" and run.summary["second_writer"] == ["c2.p1"]


def test_a_plan_that_is_used_up_still_stops_the_book_and_counts_nothing(source, second_writer):
    from almonium_studio.ai.cli_calls import AllowanceUsedUp

    class Full(Refusing):
        def respond(self, body):
            if body["model"] == SECOND:
                raise AllowanceUsedUp("Allowance used up: every open Claude account refused.")
            return super().respond(body)

    _long_chapter(source, ["paragraph"] * 2)
    run = queue_book(source.id, target_level="B2")
    with pytest.raises(AllowanceUsedUp, match="^Allowance used up"):
        run_book(run.id, provider=Full({"test-model": {"c5.b1"}}))


def test_a_chapter_written_whole_is_asked_of_the_second_writer_when_refused(source, second_writer):
    """A probe and a revision ask for a chapter in one call (``written_by_someone``)."""

    from almonium_studio.levels.adaptation import queue_pilot, run_pilot, written_by_someone

    provider = Refusing({"test-model": {"c1.p1"}}, empty=True)

    def write():
        return written_by_someone(
            lambda writer, settled: queue_pilot(
                source.id,
                source.chapters.first().id,
                target_level="B2",
                dispatch=False,
                writer=writer,
                settled=settled,
            ),
            lambda pilot: run_pilot(pilot.id, provider=provider),
        )

    pilot = write()
    assert pilot.status == "succeeded"
    assert [model for model, _ in provider.asked] == ["test-model", SECOND]
    # asked for once more, neither is paid for a second time
    assert write().id == pilot.id and len(provider.asked) == 2


def test_a_worker_told_to_finish_leaves_the_rest_of_the_book_to_the_next(source, monkeypatch):
    run = queue_book(source.id, target_level="B1")
    first = Provider()
    # the worker is told to finish while the first window is being written
    monkeypatch.setattr(handover, "asked", lambda: first.calls >= 1)

    with pytest.raises(handover.HandedOver):
        run_book(run.id, provider=first)

    # the window in hand was written and kept; no other was begun, and nothing failed
    assert first.calls == 1
    run.refresh_from_db()
    assert run.status == "running" and not run.edition.blocks.exists()
    assert not AIRun.objects.filter(status="failed").exists()

    # jobs/watch.py puts the run back for the worker the job is sent to
    PipelineRun.objects.filter(pk=run.pk).update(status="queued")
    monkeypatch.setattr(handover, "asked", lambda: False)
    second = Provider()
    run_book(run.id, provider=second)

    # which buys the three windows that were left, not the one written
    assert second.calls == 3
    run.refresh_from_db()
    assert run.status == "succeeded" and run.edition.blocks.count() == 4


def _left_running(source, monkeypatch, *, silent_for):
    """A book whose first window another worker counts as writing; its run and that one."""

    run = queue_book(source.id, target_level="B1")
    monkeypatch.setattr(
        "almonium_studio.levels.book_adaptation.run_pilot",
        lambda pk, provider=None: PipelineRun.objects.filter(pk=pk).update(status="running"),
    )
    with pytest.raises(StillRunning):
        run_book(run.id, provider=Provider())
    monkeypatch.undo()
    windows = run.edition.pipeline_runs.exclude(pk=run.pk).filter(status="running")
    assert windows.update(updated_at=timezone.now() - silent_for) == 1
    # jobs/watch.py puts the book back
    PipelineRun.objects.filter(pk=run.pk, status="running").update(status="queued")
    return run, run.edition.pipeline_runs.exclude(pk=run.pk)


def test_a_window_another_worker_writes_makes_the_book_wait_and_not_fail(source, monkeypatch):
    monkeypatch.setattr("almonium_studio.levels.tasks.enrich_adapted_book.delay", lambda _: None)
    run, windows = _left_running(source, monkeypatch, silent_for=timedelta(minutes=1))

    provider = Provider()
    with pytest.raises(StillRunning):
        run_book(run.id, provider=provider)

    run.refresh_from_db()
    # nothing was written twice, and nothing failed: the production has no start to count
    assert provider.calls == 0
    assert set(windows.values_list("status", flat=True)) == {"running"}
    assert run.status == "running" and not run.error
    run.edition.refresh_from_db()
    assert run.edition.status != "failed"


def test_a_window_its_worker_left_is_written_by_the_next_one(source, settings, monkeypatch):
    run, windows = _left_running(source, monkeypatch, silent_for=timedelta(minutes=6))
    settings.OPENAI_API_KEY = "fake"
    settings.OPENAI_TRANSLATION_QUALITY_MODEL = "test-model"
    monkeypatch.setattr("almonium_studio.levels.tasks.enrich_adapted_book.delay", lambda _: None)

    provider = Provider()
    run_book(run.id, provider=provider)

    run.refresh_from_db()
    assert provider.calls == 4 and run.status == "succeeded"
    assert set(windows.values_list("status", flat=True)) == {"succeeded"}
    assert windows.filter(summary__taken_back=1).count() == 1
