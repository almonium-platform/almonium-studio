from __future__ import annotations

import json
import uuid
from io import StringIO

import pytest
from django.core.management import call_command

from almonium_studio.catalog.models import (
    Chapter,
    ContentBlock,
    Edition,
    EditionArtifact,
    PipelineRun,
    QAWarning,
    Work,
)
from almonium_studio.levels.adaptation import queue_pilot, run_pilot
from almonium_studio.processing import spelling
from almonium_studio.publishing.gate import publication_input_hash, publication_stale
from almonium_studio.publishing.publication import publication_payload
from almonium_studio.spellings.spelling import measure, published_spelling, recorded, written_in

pytestmark = pytest.mark.django_db

BRITISH = "The grey colour of my neighbour's parlour was a favourite of the travellers."
AMERICAN = "The gray color of my neighbor's parlor was a favorite of the travelers."


def _edition(slug: str, texts: list[str], *, language="en", **fields) -> Edition:
    work = fields.pop("work", None) or Work.objects.create(
        slug=f"{slug}-work", title="A book", original_language=language
    )
    edition = Edition.objects.create(
        work=work, slug=slug, language=language, source_sha256="a" * 64, **fields
    )
    chapter = Chapter.objects.create(edition=edition, sequence=1, title="Chapter I")
    for sequence, text in enumerate(["Chapter I", *texts]):
        ContentBlock.objects.create(
            edition=edition,
            chapter=chapter,
            sequence=sequence,
            block_id=f"b{sequence}",
            block_type="heading" if sequence == 0 else "paragraph",
            text=text,
            align_group=uuid.uuid4(),
        )
    return edition


def test_a_text_is_counted_once_and_says_on_its_page_what_it_is():
    edition = _edition("british", [BRITISH] * 3)

    payload = measure(edition)
    measure(edition)

    assert (payload["spelling"], payload["counts"]) == ("en-GB", {"en-GB": 18, "en-US": 0})
    assert edition.artifacts.filter(kind=EditionArtifact.Kind.SPELLING).count() == 1
    assert published_spelling(edition) == "en-GB"
    note = edition.warnings.get(code="spelling")
    assert note.severity == QAWarning.Severity.INFO
    assert note.message == "Spelling: British (18 British spellings, 0 American)."


def test_a_changed_text_is_counted_again_and_the_old_count_retired():
    edition = _edition("turned", [BRITISH] * 3)
    measure(edition)
    edition.blocks.exclude(block_id="b0").update(text=AMERICAN)

    assert measure(edition)["spelling"] == "en-US"
    assert recorded(edition)["counts"]["en-US"] == 18
    counts = edition.artifacts.filter(kind=EditionArtifact.Kind.SPELLING)
    assert sorted(counts.values_list("is_current", flat=True)) == [False, True]
    assert edition.warnings.filter(code="spelling").count() == 1


def test_a_text_counted_by_two_steps_at_once_is_counted_once(monkeypatch):
    edition = _edition("at-once", [BRITISH] * 3)
    first = measure(edition)
    looked = []

    def counted(results, input_hash, version):
        # the other step keeps its count between this one's look and its insert
        looked.append(input_hash)
        return None if len(looked) == 1 else results.filter(input_hash=input_hash).first()

    monkeypatch.setattr("almonium_studio.spellings.spelling._counted", counted)

    assert measure(edition) == first
    assert len(looked) == 2
    assert edition.artifacts.filter(kind=EditionArtifact.Kind.SPELLING).count() == 1
    assert recorded(edition) == first
    assert edition.warnings.filter(code="spelling").count() == 1


def test_another_language_is_not_measured():
    assert measure(_edition("french", ["La couleur grise."] * 3, language="fr")) is None


def test_a_book_taken_in_may_be_mixed_and_a_text_of_ours_may_not():
    original = _edition("mixed", [BRITISH, BRITISH, AMERICAN, AMERICAN])
    level = _edition(
        "mixed-b1",
        [BRITISH, BRITISH, AMERICAN, AMERICAN],
        work=original.work,
        source_edition=original,
        edition_type=Edition.EditionType.ADAPTATION,
    )

    assert measure(original)["spelling"] == measure(level)["spelling"] == spelling.MIXED
    assert published_spelling(original) == spelling.MIXED
    assert "mixed (12 British spellings, 12 American; " in original.warnings.get().message
    # mixed is a fault in our own writing: nothing is said, on its page or to Almonium
    assert published_spelling(level) is None
    assert not level.warnings.exists()
    assert publication_payload(level)["spelling"] is None
    assert publication_payload(original)["spelling"] == spelling.MIXED


def test_what_we_write_follows_its_source_then_its_author_and_is_american_where_nobody_knows():
    assert written_in(_edition("gb", [BRITISH] * 3), "en") == spelling.BRITISH
    assert written_in(_edition("us", [AMERICAN] * 3), "en") == spelling.AMERICAN
    # a book that spells both ways: the English its author wrote, where Studio knows it
    both = _edition("both", [BRITISH, BRITISH, AMERICAN, AMERICAN])
    assert written_in(both, "en") == spelling.AMERICAN
    both.work.original_variety = "en-GB"
    assert written_in(both, "en") == spelling.BRITISH
    both.work.original_variety = "en-US"
    assert written_in(both, "en") == spelling.AMERICAN
    # Canada writes both, so a Canadian book says nothing
    both.work.original_variety = "en-CA"
    assert written_in(both, "en") == spelling.AMERICAN
    # a book that is one spelling is followed as it stands, whoever wrote it
    printing = _edition("printing", [BRITISH] * 3)
    printing.work.original_variety = "en-US"
    assert written_in(printing, "en") == spelling.BRITISH
    short = _edition("short", ["A grey day."])
    assert written_in(short, "en") == spelling.AMERICAN
    short.work.original_variety = "en-IE"
    assert written_in(short, "en") == spelling.BRITISH
    french = _edition("fr", ["La couleur grise."], language="fr")
    assert written_in(french, "en") == spelling.AMERICAN
    assert written_in(french, "de") == spelling.TODAYS
    assert written_in(french, "es") is None


def test_a_published_edition_keeps_its_key_until_its_spelling_says_something():
    edition = _edition("published", [BRITISH] * 3)
    short = _edition("published-short", ["A grey day."])
    for book in (edition, short):
        book.status = Edition.Status.PUBLISHED
        book.save(update_fields=["status"])
        PipelineRun.objects.create(
            edition=book,
            stage=PipelineRun.Stage.PUBLISH,
            status=PipelineRun.Status.SUCCEEDED,
            idempotency_key=f"{book.id}:publish",
            input_hash=publication_input_hash(book),
        )

    measure(edition)
    measure(short)

    assert publication_stale(edition) and publication_payload(edition)["spelling"] == "en-GB"
    assert not publication_stale(short) and publication_payload(short)["spelling"] is None


class Writer:
    """A model that adapts the first paragraph, respells the second and keeps the third."""

    def __init__(self, written: dict[str, str]):
        self.written = written

    def respond(self, body):
        source = json.loads(body["input"])
        blocks = [
            {
                "block_id": block["block_id"],
                "text": self.written.get(block["block_id"], block["text"]),
                "decision": "adapted" if block["block_id"] in self.written else "kept",
                "reason": "Simpler." if block["block_id"] in self.written else "",
            }
            for block in source["blocks"]
        ]
        return {
            "id": "test-response",
            "status": "completed",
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
            "usage": {"input_tokens": 1000, "output_tokens": 100},
        }


def _pilot(source: Edition, written: dict[str, str], settings, monkeypatch) -> dict[str, dict]:
    settings.OPENAI_API_KEY = "fake"
    settings.OPENAI_TRANSLATION_QUALITY_MODEL = "test-model"
    monkeypatch.setattr("almonium_studio.levels.tasks.adapt_chapter_pilot.delay", lambda _: None)
    source.cefr_level = "C1"
    source.status = Edition.Status.READY
    source.save(update_fields=["cefr_level", "status"])
    run = queue_pilot(source.id, source.chapters.get().id, dispatch=False)
    run_pilot(run.id, provider=Writer(written))
    run.refresh_from_db()
    assert run.status == "succeeded", run.error
    payload = run.ai_runs.get().response_payload
    return {block["block_id"]: block for block in payload["adaptation"]["blocks"]}, payload


def test_a_level_is_written_in_its_books_spelling_before_anything_reads_it(settings, monkeypatch):
    source = _edition("gatsby", [BRITISH, BRITISH, BRITISH, "Mr. Gray was not at home."])
    blocks, payload = _pilot(
        source,
        {
            "b1": "My neighbor's gray room had a color travelers liked afterward, Mr. Gray said.",
            # the model changed nothing here but the spelling
            "b2": AMERICAN,
        },
        settings,
        monkeypatch,
    )

    # the spelling, and the everyday word that goes with it
    assert blocks["b1"]["text"] == (
        "My neighbour's grey room had a colour travellers liked afterwards, Mr. Gray said."
    )
    assert blocks["b1"]["decision"] == "adapted"
    assert (blocks["b2"]["text"], blocks["b2"]["decision"]) == (BRITISH, "kept")
    assert payload["respelled_blocks"] == 2
    # the author's own paragraphs are as they were, and so is the paid answer
    assert list(source.blocks.order_by("sequence").values_list("text", flat=True))[1:4] == (
        [BRITISH] * 3
    )
    assert "neighbor's gray room" in json.dumps(payload["raw"])


def test_a_level_of_a_book_that_writes_both_is_american_and_keeps_the_authors_blocks(
    settings, monkeypatch
):
    source = _edition("bleak", [BRITISH, BRITISH, AMERICAN, AMERICAN])
    blocks, _ = _pilot(
        source,
        {"b1": "The grey colour of the parlour pleased them whilst they went towards it."},
        settings,
        monkeypatch,
    )

    assert blocks["b1"]["text"] == (
        "The gray color of the parlor pleased them while they went toward it."
    )
    assert blocks["b2"]["text"] == BRITISH and blocks["b2"]["decision"] == "kept"


def test_a_level_of_a_british_authors_book_that_writes_both_is_british(settings, monkeypatch):
    source = _edition("bleak-house", [BRITISH, BRITISH, AMERICAN, AMERICAN])
    source.work.original_variety = "en-GB"
    source.work.save(update_fields=["original_variety"])
    blocks, _ = _pilot(
        source,
        {"b1": "The gray color of the parlor pleased them afterward, while they went toward it."},
        settings,
        monkeypatch,
    )

    assert blocks["b1"]["text"] == (
        "The grey colour of the parlour pleased them afterwards, while they went toward it."
    )
    # the author's own paragraph, American spelling and all, is the author's
    assert blocks["b3"]["text"] == AMERICAN and blocks["b3"]["decision"] == "kept"


def test_an_original_we_respelled_says_so_and_is_published_again():
    original = _edition("printing", [AMERICAN] * 3)
    level = _edition(
        "printing-b1",
        [AMERICAN + " Indeed."] * 3,
        work=original.work,
        edition_type=Edition.EditionType.ADAPTATION,
        source_edition=original,
    )
    for book in (original, level):
        measure(book)
        book.status = Edition.Status.PUBLISHED
        book.save(update_fields=["status"])
        PipelineRun.objects.create(
            edition=book,
            stage=PipelineRun.Stage.PUBLISH,
            status=PipelineRun.Status.SUCCEEDED,
            idempotency_key=f"{book.id}:publish",
            input_hash=publication_input_hash(book),
        )
        assert not publication_stale(book)
        assert "spellingUpdated" not in publication_payload(book)

    Edition.objects.filter(pk__in=[original.pk, level.pk]).update(spelling_updated=True)
    original.refresh_from_db()
    level.refresh_from_db()

    # Almonium is told, so the reader can be
    assert publication_stale(original)
    assert publication_payload(original)["spellingUpdated"] is True
    # only a text we took in can say it: a level is our own writing
    assert not publication_stale(level)
    assert "spellingUpdated" not in publication_payload(level)


def test_a_translation_into_english_is_american_and_a_carried_poem_is_left(monkeypatch):
    from almonium_studio.translations.ai_translation import (
        complete_translation_batch,
        create_parallel_translation,
        submit_translation_batch,
    )
    from tests.catalog.test_ai_translation import fake_provider, output_line, translated

    poem = "She walks in beauty, like the night of cloudless climes and starry skies; grey colour."
    source = _edition(
        "rouge",
        [
            "Ce fut par une lugubre nuit de novembre que je vis enfin l'accomplissement de mes "
            "travaux, et mon cœur battait avec une anxiété qui touchait presque à l'agonie.",
            poem,
        ],
        language="fr",
        parallel_role=Edition.ParallelRole.CANONICAL,
    )
    edition = create_parallel_translation(
        source_edition=source, target_language="en", register="period-faithful", tier="quality"
    )
    sink: dict = {}
    fake_provider(monkeypatch, sink)
    ai_run = submit_translation_batch(str(edition.id), tier="quality")
    complete_translation_batch(
        ai_run,
        [
            output_line(
                sink["requests"][0]["custom_id"],
                [
                    translated("b0", "Chapter I"),
                    translated(
                        "b1",
                        "It was on a dreary November night that I saw my labours accomplished at "
                        "last, in the grey light, and my heart beat with an anxious favour.",
                    ),
                    translated("b2", poem),
                ],
            )
        ],
    )
    edition.refresh_from_db()

    assert edition.status != Edition.Status.FAILED
    assert edition.blocks.get(block_id="b1").text == (
        "It was on a dreary November night that I saw my labors accomplished at "
        "last, in the gray light, and my heart beat with an anxious favor."
    )
    assert edition.blocks.get(block_id="b2").text == poem


def test_the_command_counts_every_english_edition_and_a_dry_run_keeps_nothing():
    _edition("one", [BRITISH] * 3)
    _edition("two", [AMERICAN] * 3)
    _edition("trois", ["La couleur grise."] * 3, language="fr")

    out = StringIO()
    call_command("measure_spelling", "--dry-run", stdout=out)
    assert "one: en-GB (18 British spellings, 0 American)" in out.getvalue()
    assert "trois" not in out.getvalue()
    assert not EditionArtifact.objects.exists()

    out = StringIO()
    call_command("measure_spelling", "--only", "two", stdout=out)
    assert "two: en-US (0 British spellings, 18 American) -> Almonium: en-US" in out.getvalue()
    assert EditionArtifact.objects.get().edition.slug == "two"


OLD_GERMAN = "Er wußte, daß der Fluß naß war, und mußte gewiß lachen."
TODAYS_GERMAN = "Er wusste, dass der Fluss nass war, und musste gewiss lachen."


def test_a_german_original_printed_before_1996_says_so_and_waits_for_todays_spelling():
    original = _edition("alt-de-original", [OLD_GERMAN] * 3, language="de")
    original.work.original_variety = ""

    payload = measure(original)

    assert payload["spelling"] == spelling.BEFORE_1996
    assert payload["counts"] == {spelling.TODAYS: 0, spelling.BEFORE_1996: 18}
    assert original.warnings.get(code="spelling").message == (
        "Spelling: German before 1996 (0 words as they are spelled today, 18 as they were "
        "spelled before 1996)."
    )
    item = original.warnings.get(code="spelling_source")
    assert item.severity == QAWarning.Severity.WARNING
    assert "mend_spelling --original alt-de-original --apply" in item.message
    assert published_spelling(original) == spelling.BEFORE_1996

    # a text in today's spelling raises nothing, whoever wrote it
    today = _edition("neu-de-original", [TODAYS_GERMAN] * 3, language="de")
    assert measure(today)["spelling"] == spelling.TODAYS
    assert not today.warnings.filter(code="spelling_source").exists()
    assert published_spelling(today) == spelling.TODAYS

    # half and half is no book's own spelling in German: the item is there, and the reader,
    # who would be told British and American, is told nothing
    half = _edition("halb-de-original", [OLD_GERMAN, TODAYS_GERMAN] * 2, language="de")
    assert measure(half)["spelling"] == spelling.MIXED
    assert half.warnings.filter(code="spelling_source", resolved_at=None).exists()
    assert published_spelling(half) is None


def test_a_word_the_german_table_has_not_seen_is_named_in_the_note():
    original = _edition(
        "kuchen-de-original", [TODAYS_GERMAN + " Der Walnußkuchen war gut."] * 3, language="de"
    )

    measure(original)

    assert original.warnings.get(code="spelling").message.endswith(
        "Words with ß that the spelling table has not seen and that are left as they are: "
        "walnußkuchen."
    )


def test_what_a_model_writes_in_german_is_put_into_todays_spelling_kept_blocks_too():
    from types import SimpleNamespace

    from almonium_studio.spellings.spelling import respell_written

    source = _edition("quelle-de-original", [OLD_GERMAN] * 3, language="de")
    blocks = [
        SimpleNamespace(block_id="b1", text="Er wusste, daß es naß war."),
        # handed back as the author wrote it
        SimpleNamespace(block_id="b2", text=OLD_GERMAN),
    ]

    changed = respell_written(blocks, {"b1": OLD_GERMAN, "b2": OLD_GERMAN}, source, "de")

    assert changed == 2
    assert [block.text for block in blocks] == ["Er wusste, dass es nass war.", TODAYS_GERMAN]
