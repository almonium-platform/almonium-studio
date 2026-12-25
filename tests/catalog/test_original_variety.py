import json

import pytest
from django.core.management import call_command

from almonium_studio.catalog.models import (
    AIRun,
    Chapter,
    ContentBlock,
    Edition,
    QAWarning,
    Work,
)
from almonium_studio.catalog.review_items import review_items
from almonium_studio.spellings import original_variety
from almonium_studio.spellings.spelling import (
    SOURCE_CODE,
    check_source,
    learn_variety,
    measure,
)

pytestmark = pytest.mark.django_db

BRITISH = "The colour of the harbour pleased the neighbours. " * 6
AMERICAN = "The color of the harbor pleased the neighbors. " * 6


def original(text=BRITISH, *, language="en", slug="gatsby", variety="") -> Edition:
    work = Work.objects.create(
        slug=slug,
        title="The Great Gatsby",
        author="F. Scott Fitzgerald",
        original_language=language,
        publication_year=1925,
        original_variety=variety,
    )
    edition = Edition.objects.create(
        work=work,
        slug=f"{slug}-{language}-original",
        title=work.title,
        author=work.author,
        language=language,
        edition_type=Edition.EditionType.ORIGINAL,
        status=Edition.Status.READY,
    )
    chapter = Chapter.objects.create(edition=edition, sequence=1, title="I")
    ContentBlock.objects.create(
        edition=edition,
        chapter=chapter,
        block_id="b1",
        sequence=1,
        block_type=ContentBlock.BlockType.PARAGRAPH,
        text=text,
    )
    return edition


def answers(monkeypatch, settings, variety="en-US", *, error=None) -> dict:
    settings.OPENAI_API_KEY = "test-key"
    settings.OPENAI_METADATA_MODEL = "gpt-test"
    calls: dict = {"count": 0}
    monkeypatch.setattr(
        "almonium_studio.ai.openai_provider.OpenAIBatchProvider.__init__", lambda self: None
    )

    def respond(self, body):
        calls["count"] += 1
        calls["body"] = body
        if error is not None:
            raise error
        answer = {"variety": variety, "evidence": "Scribner's, New York, 1925."}
        return {
            "output": [
                {
                    "type": "message",
                    "content": [{"type": "output_text", "text": json.dumps(answer)}],
                }
            ],
            "usage": {"input_tokens": 300, "output_tokens": 30},
        }

    monkeypatch.setattr("almonium_studio.ai.openai_provider.OpenAIBatchProvider.respond", respond)
    return calls


def items(edition: Edition) -> list[QAWarning]:
    return list(edition.warnings.filter(code=SOURCE_CODE))


def test_a_british_printing_of_an_american_book_is_a_review_item(monkeypatch, settings) -> None:
    edition = original()
    calls = answers(monkeypatch, settings)
    measure(edition)
    assert items(edition) == []  # nobody has said what English it was written in

    run = learn_variety(edition)

    assert run.status == AIRun.Status.SUCCEEDED
    assert "Title: The Great Gatsby" in calls["body"]["input"]
    assert "Year: 1925" in calls["body"]["input"]
    edition.work.refresh_from_db()
    assert edition.work.original_variety == "en-US"
    [item] = items(edition)
    assert item.severity == QAWarning.Severity.WARNING
    assert "spelled the British way" in item.message
    assert "American English (en-US)" in item.message
    assert "Look for an American source" in item.message
    [card] = review_items(edition)
    assert card["warning"] == item
    assert card["links"] == [{"label": "Import notices", "url": "#import-notices"}]
    assert "Resolve this item if this is the text to keep" in card["guidance"]


def test_the_question_is_asked_once_a_work(monkeypatch, settings) -> None:
    edition = original()
    calls = answers(monkeypatch, settings)

    learn_variety(edition)
    learn_variety(edition)
    assert calls["count"] == 1  # the work knows now

    # the same work asked again from scratch finds the paid answer
    Work.objects.filter(pk=edition.work_id).update(original_variety="")
    edition.work.refresh_from_db()
    learn_variety(edition)
    assert calls["count"] == 1
    assert edition.work.original_variety == "en-US"
    assert AIRun.objects.filter(prompt_template__name=original_variety.PROMPT_NAME).count() == 1


def test_a_text_spelled_as_it_was_written_raises_nothing(monkeypatch, settings) -> None:
    edition = original(AMERICAN)
    answers(monkeypatch, settings)
    measure(edition)
    learn_variety(edition)
    assert edition.work.original_variety == "en-US"
    assert items(edition) == []


@pytest.mark.parametrize("variety", ["", "en-CA", "fr-FR", "American", "en"])
def test_an_answer_that_expects_no_spelling_raises_nothing(monkeypatch, settings, variety) -> None:
    edition = original()
    answers(monkeypatch, settings, variety)
    measure(edition)
    learn_variety(edition)
    edition.work.refresh_from_db()
    # Canada writes both; a tag of another language, or no tag at all, is not kept
    assert edition.work.original_variety == ("en-CA" if variety == "en-CA" else "")
    assert items(edition) == []


def test_a_mixed_text_raises_nothing() -> None:
    edition = original(BRITISH + AMERICAN, variety="en-US")
    assert measure(edition)["spelling"] == "mixed"
    assert items(edition) == []


def test_an_editor_who_keeps_the_text_is_not_asked_again() -> None:
    edition = original(variety="en-US")
    measure(edition)
    [item] = items(edition)
    edition.warnings.filter(pk=item.pk).update(resolved_at=item.created_at)

    # a typo is corrected: the counts move, the answer stands
    block = edition.blocks.get()
    block.text = BRITISH + " And the colour stayed."
    block.save(update_fields=["text", "updated_at"])
    measure(edition)
    check_source(edition)

    assert [warning.pk for warning in items(edition)] == [item.pk]
    assert review_items(edition) == []


def test_the_item_goes_when_the_text_is_replaced_by_one_spelled_as_written() -> None:
    edition = original(variety="en-US")
    measure(edition)
    assert len(items(edition)) == 1

    block = edition.blocks.get()
    block.text = AMERICAN
    block.save(update_fields=["text", "updated_at"])
    measure(edition)

    assert items(edition) == []


def test_a_light_reading_copy_is_asked_and_stays_one(monkeypatch, settings) -> None:
    answers(monkeypatch, settings)
    edition = original()
    edition.reader_supplements = {"chapters": []}
    edition.save(update_fields=["reader_supplements"])
    measure(edition)

    run = learn_variety(edition)

    assert run.status == AIRun.Status.SUCCEEDED
    # a call that belongs to an edition is refused by a reading copy, or takes it over
    assert run.edition_id is None
    edition.refresh_from_db()
    assert edition.reader_supplements == {"chapters": []}
    assert edition.work.original_variety == "en-US"
    assert [item.code for item in items(edition)] == [SOURCE_CODE]


def test_only_a_public_english_original_is_asked(monkeypatch, settings) -> None:
    calls = answers(monkeypatch, settings)
    french = original("La couleur du port.", language="fr", slug="french")
    private = original(slug="private")
    Work.objects.filter(pk=private.work_id).update(visibility=Work.Visibility.PRIVATE)
    private.work.refresh_from_db()
    level = original(slug="level")
    level.edition_type = Edition.EditionType.ADAPTATION
    level.save(update_fields=["edition_type"])

    for edition in (french, private, level):
        assert learn_variety(edition) is None
    assert calls["count"] == 0


def test_no_model_here_asks_nothing_and_a_failed_call_keeps_the_book(monkeypatch, settings) -> None:
    edition = original()
    settings.OPENAI_API_KEY = ""
    settings.OPENAI_METADATA_MODEL = "gpt-test"
    assert learn_variety(edition) is None

    answers(monkeypatch, settings, error=RuntimeError("provider down"))
    run = learn_variety(edition)
    assert run.status == AIRun.Status.FAILED
    edition.work.refresh_from_db()
    assert edition.work.original_variety == ""

    # the next ask tries the same run again
    calls = answers(monkeypatch, settings)
    assert learn_variety(edition).pk == run.pk
    assert calls["count"] == 1
    assert edition.work.original_variety == "en-US"


def test_command_asks_what_is_missing_and_checks_what_is_known(
    monkeypatch, settings, capsys
) -> None:
    calls = answers(monkeypatch, settings)
    unknown = original(slug="gatsby")
    known = original(slug="fang", variety="en-US")
    measure(unknown)
    measure(known)
    known.warnings.filter(code=SOURCE_CODE).delete()

    call_command("ask_original_variety", dry_run=True)
    assert calls["count"] == 0
    assert items(known) == []
    assert "gatsby-en-original: not asked yet (F. Scott Fitzgerald)" in capsys.readouterr().out

    call_command("ask_original_variety")
    out = capsys.readouterr().out
    assert calls["count"] == 1
    assert (
        "gatsby-en-original: written en-US, spelled en-GB REVIEW ITEM | Scribner's, New York" in out
    )
    assert "fang-en-original: written en-US, spelled en-GB REVIEW ITEM" in out
    assert len(items(unknown)) == len(items(known)) == 1


def test_an_import_spelled_the_other_way_waits_in_review(monkeypatch, settings) -> None:
    """The whole path of an import: the question after the metadata, the count before the
    status is decided."""

    from almonium_studio.sources.tasks import detect_edition_metadata, process_normalized_edition

    edition = original()
    Edition.objects.filter(pk=edition.pk).update(source_sha256="a" * 64)
    answers(monkeypatch, settings)
    # the metadata step itself is not what is tried here
    monkeypatch.setattr("almonium_studio.sources.tasks.detect_metadata", lambda *a, **k: None)
    monkeypatch.setattr("almonium_studio.catalog.tasks.split_sentences", lambda text, lang: [text])
    for task in (
        "catalog.tasks.analyze_edition_lexicon",
        "catalog.tasks.analyze_edition_source_quality",
    ):
        monkeypatch.setattr(f"almonium_studio.{task}.delay", lambda edition_id: None)

    detect_edition_metadata.run(str(edition.id))
    process_normalized_edition.run(str(edition.id))

    edition.refresh_from_db()
    assert edition.work.original_variety == "en-US"
    assert edition.status == Edition.Status.REVIEW
    assert [warning.code for warning in edition.warnings.exclude(severity="info")] == [SOURCE_CODE]

    # an American text of the same book is ready as before
    twin = original(AMERICAN, slug="twin")
    detect_edition_metadata.run(str(twin.id))
    process_normalized_edition.run(str(twin.id))
    twin.refresh_from_db()
    assert twin.status == Edition.Status.READY
