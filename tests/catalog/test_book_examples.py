import json
import re
from collections import Counter
from io import StringIO
from uuid import UUID

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from almonium_studio.catalog.models import (
    BookExample,
    Chapter,
    ContentBlock,
    Edition,
    EditionArtifact,
    ExampleAsk,
    ExampleBuild,
    ExampleCandidate,
    ExampleWord,
    Work,
)
from almonium_studio.dictionary import book_examples
from almonium_studio.dictionary import tasks as dictionary_tasks

RIVER = "11111111-1111-1111-1111-111111111111"
MONEY = "22222222-2222-2222-2222-222222222222"
ENTRY = [(RIVER, "bank", "NOUN", "land beside a river"), (MONEY, "bank", "NOUN", "a money house")]
TAGS = {
    "bank": ("NOUN", "bank", "NN"),
    "banks": ("NOUN", "bank", "NNS"),
    "zebra": ("NOUN", "zebra", "NN"),
}


def common(word):
    return 5.0


@pytest.fixture
def dictionary(monkeypatch):
    """The dictionary knows "bank" (also asked for as "banks") and nothing else."""

    entries = {"bank": list(ENTRY), "banks": list(ENTRY)}

    def lookup(language, words, **_):
        return {word: entries[word] for word in words if word in entries}

    monkeypatch.setattr(book_examples.sense_candidates, "lookup", lookup)
    return entries


def book(slug, author, *paragraphs, edition_type="original", level="B1", language="en"):
    work = Work.objects.create(slug=slug, title=slug.title(), author=author, original_language="en")
    edition = Edition.objects.create(
        work=work,
        slug=f"{slug}-{language}",
        title=slug.title(),
        author=author,
        language=language,
        edition_type=edition_type,
        cefr_level=level,
        status=Edition.Status.PUBLISHED,
    )
    chapter = Chapter.objects.create(edition=edition, sequence=1)
    for number, text in enumerate(paragraphs, 1):
        ContentBlock.objects.create(
            edition=edition,
            chapter=chapter,
            block_id=f"p{number}",
            sequence=number,
            block_type=ContentBlock.BlockType.PARAGRAPH,
            text=text,
        )
    return edition


def build(edition, sentence_pipeline, **more):
    pipeline = sentence_pipeline(TAGS)
    kept = book_examples.build(edition, pipeline=pipeline, frequency=common, **more)
    return kept, pipeline


def verdict_of(sentence):
    """What the stand-in model says: 1 river, 2 money, 0 a meaning the entry lacks, -1 unsure."""

    if "river" in sentence:
        return 1
    if "money" in sentence:
        return 2
    return 0 if "sat on" in sentence else -1


class Model:
    def __init__(self):
        self.requests = []

    def __call__(self, requests):
        self.requests.extend(requests)
        return [self.answer(request) for request in requests]

    def sentences(self, request):
        return re.findall(r"^\d+\. \[\w+\] (.+)$", request["input"], flags=re.M)

    def answer(self, request):
        sentences = self.sentences(request)
        answers = [verdict_of(sentence) for sentence in sentences]
        return json.dumps(
            {
                "words": [
                    {
                        "word": "bank",
                        "answers": answers,
                        "unclear": [i for i, s in enumerate(sentences, 1) if s.startswith("He ")],
                        "missing": [
                            {"sentence": i, "meaning": "A long seat."}
                            for i, answer in enumerate(answers, 1)
                            if answer == 0
                        ],
                    }
                ]
            }
        )


def tag(model, **more):
    return book_examples.tag("en", ask=model, frequency=common, **more)


@pytest.fixture
def library(dictionary, sentence_pipeline):
    editions = [
        book(
            "one",
            "Ann Author",
            "The old man walked slowly along the bank of the river.",
            "The tired children sat on the bank and waited for him.",
        ),
        book("two", "Ben Writer", "She kept all her money in the bank near the square."),
        book("three", "Cy Penman", "The bank stood at the corner of the long street."),
    ]
    for edition in editions:
        build(edition, sentence_pipeline)
    return editions


@pytest.mark.django_db
def test_candidates_come_from_the_story_and_only_for_words_the_dictionary_has(
    dictionary, sentence_pipeline
):
    edition = book(
        "one",
        "Ann Author",
        "The old man walked slowly along the bank of the river.",
        "The striped zebra walked slowly along the wide dusty road.",
    )
    front = Chapter.objects.create(
        edition=edition, sequence=2, analysis_role=Chapter.AnalysisRole.FRONT
    )
    ContentBlock.objects.create(
        edition=edition,
        chapter=front,
        block_id="f1",
        sequence=1,
        block_type=ContentBlock.BlockType.PARAGRAPH,
        text="This edition of the bank story was printed for schools.",
    )
    ContentBlock.objects.create(
        edition=edition,
        chapter=edition.chapters.get(sequence=1),
        block_id="h1",
        sequence=9,
        block_type=ContentBlock.BlockType.HEADING,
        text="The old bank of the river was near the town.",
    )

    kept, pipeline = build(edition, sentence_pipeline)

    row = ExampleCandidate.objects.get()
    assert kept == 1 and pipeline.read == 2
    assert (row.word, row.pos, row.chapter, row.block_id) == ("bank", "NOUN", 1, "p1")
    assert ExampleWord.objects.get().word == "bank"

    # the same text again: nothing is read
    kept, pipeline = build(edition, sentence_pipeline)
    assert kept == 1 and pipeline.read == 0


@pytest.mark.django_db
def test_a_book_that_is_no_longer_open_to_all_is_forgotten(library, sentence_pipeline):
    tag(Model())
    edition = library[0]
    edition.work.visibility = Work.Visibility.PRIVATE
    edition.work.save()

    assert build(edition, sentence_pipeline)[0] == 0
    assert not ExampleCandidate.objects.filter(edition=edition).exists()
    assert not BookExample.objects.filter(edition=edition).exists()
    assert not ExampleBuild.objects.filter(edition=edition).exists()


@pytest.mark.django_db
def test_a_changed_text_drops_what_was_said_about_sentences_that_are_gone(
    library, sentence_pipeline
):
    tag(Model())
    edition = library[1]
    assert BookExample.objects.filter(edition=edition).count() == 1
    ContentBlock.objects.filter(edition=edition).update(
        text="She kept all her money in the old bank near the square."
    )

    build(edition, sentence_pipeline)

    assert not BookExample.objects.filter(edition=edition).exists()
    assert not ExampleWord.objects.get(word="bank").done


@pytest.mark.django_db
def test_one_round_asks_about_one_sentence_a_book_and_keeps_every_answer(library):
    model = Model()

    told = tag(model)

    assert told == {"words": 1, "asked": 3, "placed": 2, "closed": 0, "unanswered": 0}
    (request,) = model.requests
    assert request["seat"] == book_examples.SEAT and request["purpose"] == "book_examples"
    assert "1. (NOUN) land beside a river\n2. (NOUN) a money house" in request["input"]
    rows = {row.text: row for row in BookExample.objects.all()}
    assert Counter(row.edition_id for row in rows.values()) == {e.id: 1 for e in library}
    senses = sorted(ENTRY)
    for text, row in rows.items():
        said = verdict_of(text)
        if said > 0:
            assert row.verdict == "placed" and str(row.sense_key) == senses[said - 1][0]
        else:
            assert row.verdict == ("none" if said == 0 else "unsure") and row.sense_key is None
        assert row.round == 1 and row.clear
    state = ExampleWord.objects.get()
    assert (state.rounds, state.done) == (1, True)

    # every meaning has its sentence: nothing more is asked
    assert tag(model)["words"] == 0 and len(model.requests) == 1


@pytest.mark.django_db
def test_a_sentence_is_asked_about_once_and_a_later_round_looks_for_the_empty_meaning(
    dictionary, sentence_pipeline
):
    books = [
        ("Ann Author", "green", "of", "big", "near"),
        ("Ben Writer", "steep", "beside", "small", "behind"),
        ("Cy Penman", "muddy", "above", "grand", "beyond"),
    ]
    for number, (author, shore, by, house, at) in enumerate(books):
        build(
            book(
                f"book{number}",
                author,
                f"The old man walked slowly along the {shore} bank {by} the river.",
                # opens with a joining word: the free rules rate it lower, so it waits
                f"And she kept all her money in the {house} bank {at} the square.",
            ),
            sentence_pipeline,
        )
    model = Model()

    tag(model)
    state = ExampleWord.objects.get()
    first = set(model.sentences(model.requests[0]))
    assert (state.rounds, state.done) == (1, False)
    assert all("river" in sentence for sentence in first)

    tag(model)
    second = model.sentences(model.requests[1])
    assert not first & set(second)
    # "money" stands in the empty meaning's definition: those sentences come first
    assert all("money" in sentence for sentence in second)
    state.refresh_from_db()
    assert (state.rounds, state.done) == (2, True)
    assert set(BookExample.objects.filter(round=2).values_list("sense_key", flat=True)) == {
        UUID(MONEY)
    }


@pytest.mark.django_db
def test_an_unanswered_call_leaves_its_words_open_and_unasked(library):
    told = book_examples.tag("en", ask=lambda requests: [None], frequency=common)

    assert told["unanswered"] == 1 and told["words"] == 0
    assert not BookExample.objects.exists()
    state = ExampleWord.objects.get()
    assert (state.rounds, state.done) == (0, False)


@pytest.mark.django_db
def test_an_answer_of_the_wrong_length_places_nothing(library):
    def short(requests):
        return [json.dumps({"words": [{"word": "bank", "answers": [1], "unclear": []}]})]

    told = book_examples.tag("en", ask=short, frequency=common)

    assert told["placed"] == 0 and not BookExample.objects.exists()


@pytest.mark.django_db
def test_a_rewritten_entry_is_asked_about_afresh(library, dictionary):
    model = Model()
    tag(model)
    dictionary["bank"] = [(RIVER, "bank", "NOUN", "the ground beside a river")]
    ExampleWord.objects.update(done=False)

    tag(model)

    assert len(model.requests) == 2
    assert set(model.sentences(model.requests[0])) == set(model.sentences(model.requests[1]))
    assert set(BookExample.objects.values_list("round", flat=True)) == {1}


@pytest.mark.django_db
def test_a_sentence_from_a_translation_or_a_harder_book_ranks_lower(dictionary):
    def rank(edition_type, level):
        return book_examples._rank(
            {"score": 1.0, "edition__edition_type": edition_type, "edition__cefr_level": level}
        )

    assert rank("original", "B1") == 1.0
    assert rank("machine_translation", "B1") == book_examples.TRANSLATED
    assert rank("human_translation", "B1") == book_examples.TRANSLATED
    assert rank("adaptation", "A2") == 0.9
    assert rank("original", "B2") == 0.8
    assert rank("original", "C1") == 0.55
    assert rank("original", "") == 0.55


def row(work, author, pos="NOUN", before="the", after="of", form="bank", score=1.0):
    text = f"A sentence of {work} by {author} with {before} {form} {after} it."
    start = text.index(form)
    return {
        "edition__work_id": work,
        "edition__work__author": author,
        "pos": pos,
        "score": score,
        "before": before,
        "after": after,
        "text": text,
        "word_start": start,
        "word_end": start + len(form),
    }


def test_a_shortlist_takes_one_sentence_a_book_two_an_author_and_one_pattern_once():
    rows = [
        row("w1", "a", before="river", after="was"),
        row("w1", "a", before="steep", after="fell"),
        row("w2", "a", before="green", after="lay"),
        row("w3", "a", before="muddy", after="rose"),
        row("w4", "b", before="river", after="was"),
        row("w5", "c", before="far", after="stood"),
    ]

    chosen = book_examples.shortlist(rows, Counter({"NOUN": 2}))

    assert [r["edition__work_id"] for r in chosen] == ["w1", "w2", "w5"]


def test_a_shortlist_shares_its_places_between_the_parts_of_speech():
    nouns = [
        row(f"n{i}", f"a{i}", before=f"b{i}", after=f"c{i}", form=("bank", "banks")[i % 2])
        for i in range(20)
    ]
    verbs = [row(f"v{i}", f"d{i}", "VERB", f"e{i}", f"f{i}", "banked", 0.5) for i in range(20)]

    chosen = book_examples.shortlist(nouns + verbs, Counter({"NOUN": 2, "VERB": 1}))

    assert Counter(r["pos"] for r in chosen) == {"NOUN": 10, "VERB": 5}
    # one written form fills nine places at most
    assert len(book_examples.shortlist(nouns[::2] * 2, Counter({"NOUN": 1}))) == 9
    # a part of speech the entry does not have gets a place only when others leave one free
    assert not book_examples.shortlist(verbs[:1], Counter({"NOUN": 2}))[1:]


@pytest.mark.django_db
def test_readers_are_shown_only_placed_sentences_that_still_stand_in_open_books(
    library, client, monkeypatch
):
    tag(Model())

    answer = client.get("/api/v1/public/examples/", {"language": "EN", "word": "Banks"})

    assert answer.status_code == 200
    body = answer.json()
    assert (body["language"], body["word"]) == ("en", "banks")
    shown = {example["text"]: example for example in body["examples"]}
    assert set(shown) == {
        "The old man walked slowly along the bank of the river.",
        "She kept all her money in the bank near the square.",
    }
    river = shown["The old man walked slowly along the bank of the river."]
    assert river["senseKey"] == RIVER
    assert (river["editionSlug"], river["chapterSequence"], river["blockId"]) == ("one-en", 1, "p1")
    assert river["text"][river["wordStart"] : river["wordEnd"]] == "bank"
    assert river["clear"] is True

    # the headword itself is answered without asking the dictionary
    monkeypatch.setattr(book_examples.sense_candidates, "lookup", None)
    assert len(book_examples.public_examples("en", "Bank")["examples"]) == 2

    coverage = "/api/v1/public/languages/examples/"
    assert client.get(coverage).json() == {"one-en": 1, "two-en": 1}

    # an edited paragraph: the sentence is no longer what the book says
    ContentBlock.objects.filter(edition=library[0], block_id="p1").update(text="Rewritten.")
    # an edition taken back from the shelf
    Edition.objects.filter(pk=library[1].pk).update(status=Edition.Status.DRAFT)
    assert book_examples.public_examples("en", "bank")["examples"] == []
    # The guide counts placements in published editions until the indexer rechecks edits.
    assert client.get(coverage).json() == {"one-en": 1}


@pytest.mark.django_db
@pytest.mark.parametrize("query", [{}, {"language": "en"}, {"word": "bank"}, {"language": "xx"}])
def test_the_public_route_refuses_a_request_without_its_language_or_word(client, query):
    query = {"word": "bank", **query} if query.get("language") == "xx" else query
    assert client.get("/api/v1/public/examples/", query).status_code == 400


@pytest.mark.django_db
def test_meanings_the_entry_lacks_are_listed_most_attested_first(dictionary, sentence_pipeline):
    build(
        book("one", "Ann Author", "The tired children sat on the bank and waited for him."),
        sentence_pipeline,
    )
    build(
        book("two", "Ben Writer", "A small boy sat on a bank until the evening came."),
        sentence_pipeline,
    )
    tag(Model())

    listed = book_examples.missing_meanings("en")

    assert [(row["word"], row["meaning"], row["books"], row["sentences"]) for row in listed] == [
        ("bank", "a long seat", 2, 2)
    ]
    call_command("book_examples", "--missing", "--language", "en")
    assert not BookExample.objects.filter(verdict="placed").exists()


@pytest.mark.django_db
def test_the_command_says_where_the_examples_stand(library):
    tag(Model())
    out = StringIO()

    call_command("book_examples", stdout=out)

    assert (
        "en: 3 editions chosen from, 0 waiting; 4 candidate sentences; 1 words, 0 still open; "
        "2 sentences placed under 2 meanings; 0 calls under way." in out.getvalue()
    )


@pytest.mark.django_db
def test_a_publication_survives_a_queue_that_cannot_take_the_examples(library, monkeypatch):
    def refuse(*args):
        raise RuntimeError("broker down")

    monkeypatch.setattr(dictionary_tasks.build_book_examples, "delay", refuse)

    dictionary_tasks.queue_book_examples(library[0])


@pytest.mark.django_db
def test_a_word_that_had_its_rounds_is_asked_only_about_books_added_since(
    dictionary, sentence_pipeline
):
    def money_book(slug, author, house, at):
        return book(
            slug,
            author,
            f"The old man walked slowly along the {house} bank {at} the river.",
            f"And she kept all her money in the {house} bank {at} the square.",
        )

    old = [("one", "Ann Author", "big", "near"), ("two", "Ben Writer", "small", "behind")]
    for parts in [*old, ("three", "Cy Penman", "grand", "beyond")]:
        build(money_book(*parts), sentence_pipeline)
    model = Model()
    tag(model)
    # as after three rounds, reopened by a publication: the money sentences were never asked
    ExampleWord.objects.update(rounds=book_examples.ROUNDS, done=False)
    asked_at = ExampleWord.objects.get().updated_at

    told = tag(model)

    assert told["closed"] == 1 and len(model.requests) == 1
    state = ExampleWord.objects.get()
    assert state.done and state.updated_at == asked_at

    new = [("four", "Di Scribe", "tall", "by"), ("five", "Ed Quill", "little", "past")]
    for parts in [*new, ("six", "Flo Inker", "stone", "facing")]:
        build(money_book(*parts), sentence_pipeline)
    assert not ExampleWord.objects.get().done

    tag(model)

    assert len(model.requests) == 2
    sentences = model.sentences(model.requests[1])
    assert len(sentences) == 3 and all("money" in sentence for sentence in sentences)
    assert all(
        any(house in sentence for house in ("tall", "little", "stone")) for sentence in sentences
    )
    state.refresh_from_db()
    assert (state.rounds, state.done) == (book_examples.ROUNDS + 1, True)


def test_the_command_goes_on_past_words_that_close_without_a_question(monkeypatch):
    rounds = iter(
        [
            {"words": 0, "asked": 0, "placed": 0, "closed": 200, "unanswered": 0},
            {"words": 2, "asked": 20, "placed": 9, "closed": 0, "unanswered": 0},
            {"words": 0, "asked": 0, "placed": 0, "closed": 0, "unanswered": 10},
        ]
    )
    calls = []
    monkeypatch.setattr(
        book_examples, "tag", lambda language, **more: calls.append(more["limit"]) or next(rounds)
    )
    out = StringIO()

    call_command("book_examples", "--tag", "--language", "en", "--words", "5", stdout=out)

    assert calls == [5, 5, 3]
    assert "2 word rounds, 20 sentences asked about, 9 placed" in out.getvalue()
    assert "200 words closed without a question, 10 left unanswered" in out.getvalue()


@pytest.mark.django_db
def test_a_claude_seat_is_told_to_be_strict_and_the_default_seat_is_not(library):
    model = Model()

    book_examples.tag("en", ask=model, frequency=common, seat="claude-code:claude-sonnet-5-6:low")

    (request,) = model.requests
    assert request["seat"] == "claude-code:claude-sonnet-5-6:low"
    assert request["instructions"].startswith(book_examples.INSTRUCTIONS)
    assert "a wrong placement is worse than none" in request["instructions"]
    group = [("bank", [(RIVER, "NOUN", "land beside a river")], [])]
    assert book_examples.request_for(group)["instructions"] == book_examples.INSTRUCTIONS


def test_the_command_refuses_a_seat_it_cannot_read():
    with pytest.raises(CommandError, match="seat"):
        call_command("book_examples", "--tag", "--language", "en", "--seat", "claude")


class Queue:
    """Stands in for the plan workers' queue: a call is answered when the test says so."""

    def __init__(self):
        self.requests = {}
        self.said = {}
        self.model = Model()

    def queue(self, request):
        from types import SimpleNamespace
        from uuid import uuid4

        row = SimpleNamespace(pk=uuid4())
        self.requests[str(row.pk)] = request
        return row

    def answer_of(self, request_id):
        return self.said.get(request_id, {"status": "queued"})

    def answer_all(self, status="completed"):
        for request_id, request in self.requests.items():
            if request_id not in self.said:
                self.said[request_id] = (
                    {"status": "completed", "text": self.model.answer(request)}
                    if status == "completed"
                    else {"status": status}
                )

    def tick(self, **more):
        return book_examples.tick(
            queue=self.queue, answer_of=self.answer_of, frequency=common, **more
        )


@pytest.fixture
def shelf(dictionary, sentence_pipeline, settings, monkeypatch):
    """Three books, with the pipeline's own asking switched on for a shelf of that size."""

    settings.BOOK_EXAMPLES_AUTO = True
    settings.BOOK_EXAMPLES_SEATS = ["codex:gpt-6.2-sol:low", "claude-code:claude-sonnet-5-6:low"]
    monkeypatch.setattr(book_examples, "AUTO_MIN_EDITIONS", 3)
    books = [
        ("Ann Author", "green", "of", "big", "near"),
        ("Ben Writer", "steep", "beside", "small", "behind"),
        ("Cy Penman", "muddy", "above", "grand", "beyond"),
    ]
    for number, (author, shore, by, house, at) in enumerate(books):
        build(
            book(
                f"book{number}",
                author,
                f"The old man walked slowly along the {shore} bank {by} the river.",
                f"And she kept all her money in the {house} bank {at} the square.",
            ),
            sentence_pipeline,
        )
    return Queue()


@pytest.mark.django_db
def test_the_pipeline_asks_nothing_where_it_is_not_switched_on(shelf, settings):
    settings.BOOK_EXAMPLES_AUTO = False

    assert shelf.tick() == {}
    assert not shelf.requests and not ExampleAsk.objects.exists()


@pytest.mark.django_db
def test_a_pass_queues_and_a_later_pass_keeps_the_answers_and_asks_the_next_round(shelf):
    assert shelf.tick() == {"queued": 1}
    (request,) = shelf.requests.values()
    assert request["seat"] == "codex:gpt-6.2-sol:low"

    # no answer yet: nothing is asked twice, nothing is recorded
    assert shelf.tick() == {"waiting": 1}
    assert len(shelf.requests) == 1 and not BookExample.objects.exists()

    shelf.answer_all()
    told = shelf.tick()

    assert told["words"] == 1 and told["placed"] == 3 and told["queued"] == 1
    assert ExampleWord.objects.get().rounds == 1
    assert len(shelf.requests) == 2
    assert set(ExampleAsk.objects.values_list("status", flat=True)) == {"recorded", "pending"}

    shelf.answer_all()
    assert shelf.tick() == {"placed": 3, "words": 1}
    state = ExampleWord.objects.get()
    assert (state.rounds, state.done) == (2, True)
    assert BookExample.objects.filter(verdict="placed").count() == 6
    # every meaning has its sentence: the next pass has nothing to do
    assert shelf.tick() == {}


@pytest.mark.django_db
def test_a_refusing_plan_rests_and_the_next_seat_is_asked(shelf):
    shelf.tick()
    shelf.answer_all("held")

    told = shelf.tick()

    assert told == {"held": 1, "queued": 1}
    assert [r["seat"] for r in shelf.requests.values()] == [
        "codex:gpt-6.2-sol:low",
        "claude-code:claude-sonnet-5-6:low",
    ]
    assert (
        "a wrong placement is worse than none" in list(shelf.requests.values())[1]["instructions"]
    )
    assert not BookExample.objects.exists() and ExampleWord.objects.get().rounds == 0


def zebras(dictionary, sentence_pipeline):
    """Three more books, about a word the dictionary now knows too."""

    dictionary["zebra"] = [(RIVER, "zebra", "NOUN", "a striped horse")]
    books = [("Dee Scribe", "sun"), ("Eli Quill", "rain"), ("Flo Inkwell", "wind")]
    for number, (author, weather) in enumerate(books):
        build(
            book(
                f"zebra{number}",
                author,
                f"The tired zebra walked slowly along the river in the {weather}.",
            ),
            sentence_pipeline,
        )


@pytest.mark.django_db
def test_a_pass_tops_the_queue_up_and_leaves_alone_the_words_under_way(
    shelf, dictionary, sentence_pipeline
):
    assert shelf.tick() == {"queued": 1}
    zebras(dictionary, sentence_pipeline)

    # "bank" is still unanswered: it is not asked again, and the new word does not wait for it
    assert shelf.tick() == {"waiting": 1, "queued": 1}
    first, second = shelf.requests.values()
    assert "zebra" in second["input"] and "bank" not in second["input"]
    assert shelf.tick() == {"waiting": 2}


@pytest.mark.django_db
def test_a_plan_has_no_more_words_under_way_than_its_share(
    shelf, dictionary, sentence_pipeline, monkeypatch
):
    monkeypatch.setattr(book_examples, "AUTO_WORDS_UNDER_WAY", {"codex": 1, "claude-code": 0})
    shelf.tick()
    zebras(dictionary, sentence_pipeline)

    assert shelf.tick() == {"waiting": 1}
    assert len(shelf.requests) == 1


def test_a_claude_call_asks_about_more_words_than_a_codex_call():
    assert book_examples.batch_of("codex:gpt-6.2-sol:low") == book_examples.BATCH == 10
    assert book_examples.batch_of("claude-code:claude-sonnet-5-6:low") == 30


@pytest.mark.django_db
def test_the_plans_are_asked_at_the_same_time_each_about_other_words(
    shelf, dictionary, sentence_pipeline, monkeypatch
):
    monkeypatch.setattr(book_examples, "BATCH", 1)
    monkeypatch.setattr(book_examples, "BATCH_OF", {})
    zebras(dictionary, sentence_pipeline)

    assert shelf.tick() == {"queued": 2}
    first, second = shelf.requests.values()
    assert {first["seat"], second["seat"]} == {
        "codex:gpt-6.2-sol:low",
        "claude-code:claude-sonnet-5-6:low",
    }
    assert ("bank" in first["input"]) != ("bank" in second["input"])
    # each plan has its own share under way: one full does not stop the other
    monkeypatch.setattr(book_examples, "AUTO_WORDS_UNDER_WAY", {"codex": 1, "claude-code": 1})
    assert shelf.tick() == {"waiting": 2}


@pytest.mark.django_db
def test_a_language_is_asked_again_the_same_day_with_no_limit_by_the_day(shelf):
    shelf.tick()
    shelf.answer_all()

    told = shelf.tick()

    # the pass that keeps the first answers queues the next round at once
    assert told == {"placed": 3, "words": 1, "queued": 1}
    assert len(shelf.requests) == 2
    assert not hasattr(book_examples, "AUTO_WORD_ROUNDS_A_DAY")


@pytest.mark.django_db
def test_a_thin_shelf_waits_and_calls_that_keep_failing_are_left_alone(shelf, monkeypatch):
    monkeypatch.setattr(book_examples, "AUTO_MIN_EDITIONS", 4)
    assert shelf.tick() == {}

    monkeypatch.setattr(book_examples, "AUTO_MIN_EDITIONS", 3)
    monkeypatch.setattr(book_examples, "AUTO_FAILURES_AN_HOUR", 1)
    shelf.tick()
    shelf.answer_all("failed")
    assert shelf.tick() == {"failed": 1}
    assert len(shelf.requests) == 1


@pytest.mark.django_db
def test_a_call_given_up_for_waiting_does_not_make_its_language_wait(shelf, monkeypatch):
    from django.utils import timezone

    monkeypatch.setattr(book_examples, "AUTO_FAILURES_AN_HOUR", 1)
    shelf.tick()
    # the queue was slow: six hours on, the call has no answer yet
    ExampleAsk.objects.update(created_at=timezone.now() - book_examples.ASK_GIVEN_UP)

    assert shelf.tick() == {"failed": 1, "queued": 1}
    assert len(shelf.requests) == 2


@pytest.mark.django_db
def test_an_answer_about_an_entry_rewritten_meanwhile_is_dropped(shelf, dictionary):
    shelf.tick()
    dictionary["bank"] = [(RIVER, "bank", "NOUN", "the ground beside a river")]
    ExampleWord.objects.update(senses="another entry")
    shelf.answer_all()

    told = shelf.tick()

    assert told.get("words", 0) == 0 and not BookExample.objects.exists()
    assert told["queued"] == 1


@pytest.mark.django_db
def test_the_quarter_hour_pass_runs_the_examples_and_survives_their_failure(
    shelf, monkeypatch, settings
):
    from almonium_studio.catalog.management.commands import factory_tick

    settings.FACTORY_ENABLED = False
    for name in ("recover_due", "check_translations"):
        monkeypatch.setattr(factory_tick, name, lambda: None)
    monkeypatch.setattr(factory_tick.book_senses, "recover_due", lambda: None)
    monkeypatch.setattr(factory_tick.translation_cefr, "dispatch_due", lambda: None)
    monkeypatch.setattr(factory_tick, "record_if_due", lambda: None)
    monkeypatch.setattr(factory_tick.book_examples, "tick", lambda: {"queued": 7})
    out = StringIO()
    call_command("factory_tick", stdout=out)
    assert "book examples: queued 7" in out.getvalue()

    def broken():
        raise RuntimeError("no queue")

    monkeypatch.setattr(factory_tick.book_examples, "tick", broken)
    call_command("factory_tick", stdout=StringIO())


@pytest.mark.django_db
def test_language_guide_counts_current_public_artifacts_only(client):
    edition = book("one", "A")
    kinds = EditionArtifact.Kind
    profile = edition.artifacts.create(kind=kinds.WORD_COUNTS, payload={"profile": {"words": 1}})
    edition.artifacts.create(kind=kinds.BOOK_SUMMARY)
    url = "/api/v1/public/languages/library/"
    assert client.get(url).json() == {
        "profiles": ["one-en"],
        "summaries": ["one-en"],
    }
    profile.is_current = False
    profile.save()
    assert client.get(url).json()["profiles"] == []
    edition.status = Edition.Status.DRAFT
    edition.save()
    assert client.get(url).json()["summaries"] == []
