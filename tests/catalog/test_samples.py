"""A level published as its first chapter, and the whole book in its place when it is asked for."""

import uuid

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from almonium_studio.catalog.models import Chapter, ContentBlock, Edition, PipelineRun, Work
from almonium_studio.levels import samples
from almonium_studio.levels.book_adaptation import queue_book, run_book
from almonium_studio.productions import rest_requests
from almonium_studio.productions.only_started import set_only_started, writing_begun
from almonium_studio.productions.production import VERSION, queue_production
from almonium_studio.publishing.public_chapters import chapter_outline
from almonium_studio.publishing.publication import PublicationError, publication_payload
from tests.catalog.test_book_adaptation import Provider

pytestmark = pytest.mark.django_db
LONG = "He opened the door. " * 100


@pytest.fixture
def source(settings, monkeypatch):
    """A novel of a preface and six chapters, the first of them stored in two pieces."""

    settings.OPENAI_API_KEY = "fake"
    settings.OPENAI_TRANSLATION_QUALITY_MODEL = "test-model"
    monkeypatch.setattr("almonium_studio.levels.tasks.adapt_book.delay", lambda _: None)
    monkeypatch.setattr("almonium_studio.levels.tasks.enrich_adapted_book.delay", lambda _: None)
    monkeypatch.setattr("almonium_studio.productions.tasks.produce_edition.delay", lambda _: None)
    work = Work.objects.create(slug="novel", title="Novel", author="Author")
    edition = Edition.objects.create(
        work=work,
        slug="novel-en",
        title="Novel",
        author="Author",
        language="en",
        cefr_level="C1",
        status="ready",
    )
    titles = ["Preface", "One", "One (part 2)", "Two", "Three", "Four", "Five", "Six"]
    for seq, title in enumerate(titles, start=1):
        chapter = Chapter.objects.create(
            edition=edition,
            sequence=seq,
            title=title,
            continues=seq == 3,
            analysis_role="front_matter" if seq == 1 else "body",
        )
        ContentBlock.objects.create(
            edition=edition,
            chapter=chapter,
            sequence=1,
            block_id=f"c{seq}.p1",
            align_group=uuid.uuid4(),
            text=LONG,
        )
    return edition


def written_sample(source, level="B1", status="published") -> Edition:
    run = queue_book(source.id, target_level=level, sample=True)
    run_book(run.id, provider=Provider())
    Edition.objects.filter(pk=run.edition_id).update(status=status, cefr_level=level)
    return Edition.objects.get(pk=run.edition_id)


def test_the_first_chapter_of_the_story_is_written_and_nothing_else(source):
    run = queue_book(source.id, target_level="B1", sample=True)
    provider = Provider()
    run_book(run.id, provider=provider)

    sample = Edition.objects.get(pk=run.edition_id)
    # both pieces of chapter one, not the preface before it
    assert list(sample.chapters.values_list("sequence", flat=True)) == [2, 3]
    assert provider.calls == 2
    assert sample.sample and sample.status == "review"
    assert chapter_outline(sample) == [[2, 3]]
    assert samples.place(sample) == {"chapters": 1, "of": 6, "next": 4}
    # it begins no whole book, and a whole book begins no sample
    assert writing_begun(source, "B1", sample=True) and not writing_begun(source, "B1")


def test_a_first_chapter_of_a_few_words_takes_the_next_one_with_it(source):
    source.blocks.filter(block_id__in=["c2.p1", "c3.p1"]).update(text="It rained.")

    assert [c[0].sequence for c in samples.opening(source)] == [2, 4]


def test_a_book_of_four_chapters_is_written_whole(source):
    source.chapters.filter(sequence__gt=6).delete()

    with pytest.raises(ValueError, match="written whole"):
        queue_production(source.id, ["B1"], sample=True)


def test_a_translation_is_not_made_as_a_first_chapter(source):
    with pytest.raises(ValueError, match="made whole"):
        queue_production(source.id, ["B1"], languages=["uk"], sample=True)


def test_the_payload_says_how_much_of_the_book_it_is_and_a_whole_one_says_nothing(source):
    sample = written_sample(source)

    assert publication_payload(sample)["sample"] == {"chapters": 1, "of": 6, "next": 4}
    assert "sample" not in publication_payload(source)


def test_the_whole_book_takes_the_checked_chapter_in_and_does_not_buy_it_again(source):
    sample = written_sample(source)
    # what the auditors had put right in the sample
    sample.blocks.filter(block_id="c2.p1").update(text="She put it right.")

    run = queue_book(source.id, target_level="B1")
    assert run.edition_id != sample.id
    provider = Provider()
    run_book(run.id, provider=provider)

    whole = Edition.objects.get(pk=run.edition_id)
    assert not whole.sample and whole.chapters.count() == 8
    assert provider.calls == 6
    assert whole.blocks.get(block_id="c2.p1").text == "She put it right."


def test_a_sample_of_a_text_changed_since_is_written_again(source):
    written_sample(source)
    source.blocks.filter(block_id="c2.p1").update(text="Another opening. " * 100)

    assert samples.written_text(source, "B1") == {}


def test_the_whole_book_is_published_at_the_address_of_its_sample(source):
    sample = written_sample(source)
    address = sample.slug
    run = queue_book(source.id, target_level="B1")
    run_book(run.id, provider=Provider())
    whole = Edition.objects.get(pk=run.edition_id)
    own = whole.slug

    assert samples.take_place(whole).pk == sample.pk

    whole.refresh_from_db()
    sample.refresh_from_db()
    assert whole.slug == address and sample.slug == own
    assert sample.status == "ready" and sample.keep_unpublished
    assert sample.hold_reason == Edition.HoldReason.REPLACED
    # done once: nothing is left to take
    assert samples.take_place(whole) is None


def test_a_production_of_a_first_chapter_buys_no_probe_and_does_not_open_the_ladder(source):
    from almonium_studio.levels.adaptation_floor import ladder
    from almonium_studio.productions.production import _probe

    run = queue_production(source.id, ["B1"], sample=True)
    state = {**run.summary, "editions": {}, "starts": {}}

    step = _probe(run, state, "B1")
    assert step[:2] == ("goto", "write")
    sample = written_sample(source, status="review")
    assert _probe(run, state, "B1")[:2] == ("goto", "levels")
    assert state["editions"]["B1"] == str(sample.id)
    assert not PipelineRun.objects.filter(processor_version__startswith="floor-probe").exists()
    row = next(r for r in ladder(source) if r["level"] == "B1")
    assert row["state"] == "untried" and row["editions"] == []


@pytest.fixture
def asked(source, monkeypatch):
    sample = written_sample(source)
    answer = [
        {"editionSlug": sample.slug, "readers": 3, "firstAskedAt": "2026-12-29T10:00:00Z"},
        {"editionSlug": "gone", "readers": 9, "firstAskedAt": "2026-12-29T10:00:00Z"},
    ]
    monkeypatch.setattr(rest_requests, "_signed_post", lambda *a, **k: answer)
    return sample


def test_the_rest_readers_asked_for_is_started_once(source, asked):
    assert rest_requests.start_requested() == asked

    run = source.pipeline_runs.get(processor_version=VERSION)
    assert run.summary["levels"] == ["B1"] and run.summary["origin"] == rest_requests.REST
    assert not run.summary["sample"]
    # one that ended, however it ended, is a person's to look at
    PipelineRun.objects.filter(pk=run.pk).update(status="failed")
    assert rest_requests.start_requested() is None


def test_the_rest_is_not_started_past_the_owners_rules(source, asked, settings):
    set_only_started(True)
    assert rest_requests.start_requested() is None
    set_only_started(False)
    source.work.no_spending = True
    source.work.save()
    assert rest_requests.start_requested() is None
    source.work.no_spending = False
    source.work.save()
    settings.LONG_BOOK_WORDS = 1
    Edition.objects.filter(pk=source.pk).update(word_count=50)
    assert rest_requests.start_requested() is None
    assert not source.pipeline_runs.filter(processor_version=VERSION).exists()


def test_requests_that_cannot_be_read_stop_nothing(source, monkeypatch):
    def refuse(*args, **kwargs):
        raise PublicationError("The readers' requests could not be read with HTTP 404.")

    monkeypatch.setattr(rest_requests, "_signed_post", refuse)
    assert rest_requests.start_requested() is None


def test_the_queues_page_lists_the_requests_and_starts_one(client, source, asked):
    client.force_login(get_user_model().objects.create_user("staff", is_staff=True))
    page = client.get(reverse("catalog:book-queues")).content.decode()
    assert "Write the whole B1" in page and "Novel" in page

    client.post(
        reverse("catalog:queue-production", args=[source.id]), {"levels": ["B1"], "confirm": "on"}
    )
    page = client.get(reverse("catalog:book-queues")).content.decode()
    assert "Write the whole B1" not in page


def test_the_form_asks_for_the_first_chapter(client, source):
    client.force_login(get_user_model().objects.create_user("staff", is_staff=True))
    page = client.get(reverse("catalog:edition-detail", args=[source.id])).content.decode()
    assert "the first chapter only" in page

    client.post(
        reverse("catalog:queue-production", args=[source.id]),
        {"levels": ["B1"], "extent": "first", "confirm": "on"},
    )
    assert source.pipeline_runs.get(processor_version=VERSION).summary["sample"] is True


def _chosen(source, block="c5.p1", collection=True, last=""):
    """The source check said which one chapter of the book a reader is given."""

    return PipelineRun.objects.create(
        edition=source,
        stage=PipelineRun.Stage.SOURCE_CHECK,
        status="succeeded",
        processor_version="source-check-v2",
        idempotency_key=uuid.uuid4().hex,
        summary={
            "only_chapter": {
                "collection": collection,
                "block": block,
                "last": last,
                "why": "A tale.",
            }
        },
    )


def test_a_collection_opens_with_the_story_chosen_for_it(source):
    _chosen(source)
    run = queue_book(source.id, target_level="B1", sample=True)
    run_book(run.id, provider=Provider())

    sample = Edition.objects.get(pk=run.edition_id)
    assert list(sample.chapters.values_list("sequence", flat=True)) == [5]
    assert samples.chosen_title(source) == "Three"
    assert samples.place(sample) == {"chapters": 1, "of": 6, "next": 6, "oneStory": True}


def test_a_tale_its_author_divided_is_given_whole_and_counts_as_one_story(source):
    _chosen(source, "c5.p1", last="c7.p1")
    run = queue_book(source.id, target_level="B1", sample=True)
    run_book(run.id, provider=Provider())

    sample = Edition.objects.get(pk=run.edition_id)
    assert list(sample.chapters.values_list("sequence", flat=True)) == [5, 6, 7]
    assert samples.holds_the_opening(sample)
    assert samples.place(sample) == {"chapters": 1, "of": 6, "next": 8, "oneStory": True}


def test_a_tale_in_several_chapters_that_opens_the_book_is_named_on_its_page(source):
    _chosen(source, "c2.p1", last="c4.p1")

    assert [c[0].sequence for c in samples.opening(source)] == [2, 4]
    assert samples.chosen_title(source) == "One"


@pytest.mark.parametrize("last", ["cut away", "c4.p1"])
def test_a_tale_without_its_end_or_ending_before_it_begins_is_not_chosen(source, last):
    _chosen(source, "c5.p1", last=last)

    assert [c[0].sequence for c in samples.opening(source)] == [2]
    assert samples.chosen_title(source) == ""


def test_a_tale_too_long_to_give_away_leaves_the_first_chapter(source, monkeypatch):
    monkeypatch.setattr("almonium_studio.sources.only_chapter.LONGEST_TALE", 1000)
    _chosen(source, "c5.p1", last="c7.p1")
    assert [c[0].sequence for c in samples.opening(source)] == [2]


def test_an_answer_that_ends_nowhere_chooses_nothing():
    from almonium_studio.sources.only_chapter import kept

    answer = {"collection": True, "only_chapter": 5, "only_chapter_last": 9, "only_chapter_why": ""}
    assert kept(answer, {5: "c5.p1"})["block"] == ""


@pytest.mark.parametrize(
    ("block", "collection"), [("c5.p1", False), ("", True), ("cut away", True)]
)
def test_a_novel_and_a_choice_that_is_gone_open_at_the_first_chapter(source, block, collection):
    _chosen(source, block, collection)

    assert [c[0].sequence for c in samples.opening(source)] == [2]
    assert samples.chosen_title(source) == ""


def test_another_chapter_is_written_beside_the_one_an_earlier_sample_holds(source):
    from almonium_studio.productions.production import _written

    first = written_sample(source, status="ready")
    address = first.slug
    assert _written(source, "B1", sample=True) == first
    _chosen(source)
    assert _written(source, "B1", sample=True) is None

    second = written_sample(source, status="ready")
    first.refresh_from_db()
    assert second.pk != first.pk and second.slug == address
    assert first.keep_unpublished and first.hold_reason == Edition.HoldReason.REPLACED
    # the whole book takes in what was checked of both
    whole = queue_book(source.id, target_level="B1")
    provider = Provider()
    run_book(whole.id, provider=provider)
    assert provider.calls == 5


def test_a_published_sample_keeps_its_readers_until_another_chapter_takes_its_address(source):
    first = written_sample(source)
    address = first.slug
    _chosen(source)
    second = written_sample(source, status="ready")
    first.refresh_from_db()
    assert first.slug == address and first.status == "published"

    assert samples.take_place(second) == first
    second.refresh_from_db()
    first.refresh_from_db()
    assert second.slug == address and first.keep_unpublished


def test_books_checked_before_the_question_are_asked_it_alone_and_once(source, monkeypatch):
    from django.core.management import call_command

    from almonium_studio.sources import only_chapter, source_check
    from almonium_studio.spending import outside_calls

    monkeypatch.setattr(source_check, "applies", lambda edition: True)
    assert only_chapter.missing([source]) == []  # not checked yet: the check will ask it
    PipelineRun.objects.create(
        edition=source,
        stage=PipelineRun.Stage.SOURCE_CHECK,
        status="succeeded",
        processor_version="source-check-v2",
        idempotency_key="old",
        summary={"story": {"start": "c2.p1", "end": "c8.p1"}},
    )
    asked = []

    def ask(request, *, pipeline_run=None):
        asked.append(request)
        text = (
            '{"collection": true, "only_chapter": 5, "only_chapter_last": 6, '
            '"only_chapter_why": "The first tale."}'
        )
        return {"status": "completed", "text": text}

    monkeypatch.setattr(outside_calls, "ask_for_job", ask)
    call_command("only_chapter")
    assert not asked
    assert only_chapter.missing([source]) == [source]

    only_chapter.ask(source)
    assert only_chapter.said(source)["block"] == "c5.p1"
    assert only_chapter.said(source)["last"] == "c6.p1"
    assert only_chapter.missing([source]) == []
    assert only_chapter.missing([source], again=True) == [source]
    assert "Preface" not in asked[0]["input"] and "== chapter 5 | title: Three" in asked[0]["input"]
    # what the check had said before stands
    assert source.pipeline_runs.get(idempotency_key="old").summary["story"]["start"] == "c2.p1"


def test_a_plan_that_cannot_be_asked_leaves_the_question_open(source, monkeypatch):
    from almonium_studio.sources import only_chapter
    from almonium_studio.spending import outside_calls

    run = _chosen(source)
    run.summary = {}
    run.save()
    monkeypatch.setattr(
        outside_calls,
        "ask_for_job",
        lambda *a, **k: {"status": "held", "reason": "the week is used up"},
    )
    assert only_chapter.ask(source) is None and only_chapter.said(source) is None
