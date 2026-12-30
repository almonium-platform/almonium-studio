from __future__ import annotations

from collections import Counter

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.urls import reverse

from almonium_studio.catalog.models import (
    Chapter,
    ContentBlock,
    Edition,
    EditionArtifact,
    PipelineRun,
    Work,
)
from almonium_studio.catalog.tasks import analyze_edition_lexicon
from almonium_studio.processing.lexical import LexicalModelUnavailable, WordTally
from almonium_studio.processing.word_counts import count_words
from almonium_studio.publishing.gate import (
    publication_description_hash,
    publication_input_hash,
    publication_stale,
)
from almonium_studio.publishing.publication import publication_payload, vocabulary_profile
from almonium_studio.sources.tasks import process_normalized_edition

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _ranks(monkeypatch):
    """CI has no wordfreq: every word is the 100th most frequent."""

    monkeypatch.setattr(
        "almonium_studio.catalog.tasks.count_words",
        lambda tally: count_words(tally, rank_lookup=lambda zipf, language: 100),
    )


def _tally() -> WordTally:
    return WordTally(
        "en",
        counts=Counter({"lantern": 2, "harbor": 1}),
        frequencies={"lantern": 3.0, "harbor": 4.5},
    )


def _edition() -> Edition:
    work = Work.objects.create(
        slug="lexical-work",
        title="Lexical Work",
        author="Ada Author",
        original_language="en",
    )
    edition = Edition.objects.create(
        slug="lexical-work-en-original",
        work=work,
        title=work.title,
        author=work.author,
        language="en",
        edition_type=Edition.EditionType.ORIGINAL,
        source_sha256="a" * 64,
    )
    chapter = Chapter.objects.create(edition=edition, sequence=1)
    ContentBlock.objects.create(
        edition=edition,
        chapter=chapter,
        block_id="c1.p1",
        sequence=1,
        block_type=ContentBlock.BlockType.PARAGRAPH,
        text="Lantern lantern harbor.",
    )
    return edition


def test_lexical_task_persists_its_versioned_artifacts_idempotently(monkeypatch) -> None:
    edition = _edition()
    monkeypatch.setattr(
        "almonium_studio.catalog.tasks.lexical_runtime_signature",
        lambda language: {"wordfreq_version": "test"},
    )
    monkeypatch.setattr(
        "almonium_studio.catalog.tasks.analyze_lexicon",
        lambda blocks, language: (
            {
                "schema_version": 1,
                "language": language,
                "total_tokens": 3,
                "distinct_lemmas": 2,
                "type_token_ratio": 0.666667,
                "frequency_bands": {"uncommon": 3},
                "selection_policy": "lexical-v1",
            },
            {
                "schema_version": 1,
                "language": language,
                "title": "50 useful words from this book",
                "selection_policy": "lexical-v1",
                "requested_limit": 50,
                "words": [{"lemma": "lantern", "display": "Lantern"}],
            },
            _tally(),
        ),
    )

    analyze_edition_lexicon.run(str(edition.id))
    analyze_edition_lexicon.run(str(edition.id))

    assert edition.artifacts.count() == 4
    assert set(edition.artifacts.values_list("kind", flat=True)) == {
        EditionArtifact.Kind.LEXICAL_PROFILE,
        EditionArtifact.Kind.USEFUL_WORDS,
        EditionArtifact.Kind.WORD_COUNTS,
        EditionArtifact.Kind.SPELLING,
    }
    run = edition.pipeline_runs.get(stage=PipelineRun.Stage.LEXICAL)
    assert run.status == PipelineRun.Status.SUCCEEDED
    assert run.summary["useful_words"] == 1


def test_lexical_task_creates_new_artifact_versions_after_text_changes(monkeypatch) -> None:
    edition = _edition()
    monkeypatch.setattr(
        "almonium_studio.catalog.tasks.lexical_runtime_signature",
        lambda language: {"wordfreq_version": "test"},
    )
    monkeypatch.setattr(
        "almonium_studio.catalog.tasks.analyze_lexicon",
        lambda blocks, language: (
            {
                "schema_version": 1,
                "language": language,
                "total_tokens": 3,
                "distinct_lemmas": 2,
                "type_token_ratio": 0.666667,
                "frequency_bands": {},
                "selection_policy": "lexical-v1",
            },
            {
                "schema_version": 1,
                "language": language,
                "title": "50 useful words from this book",
                "selection_policy": "lexical-v1",
                "requested_limit": 50,
                "words": [],
            },
            _tally(),
        ),
    )
    analyze_edition_lexicon.run(str(edition.id))

    block = edition.blocks.get()
    block.text = "Lantern lantern voyage."
    block.save(update_fields=["text", "updated_at"])
    analyze_edition_lexicon.run(str(edition.id))

    # three lexical results and the spelling, for each of the two texts
    assert edition.artifacts.count() == 8
    assert edition.pipeline_runs.filter(stage=PipelineRun.Stage.LEXICAL).count() == 2


def test_standalone_original_becomes_ready_and_queues_enrichment(monkeypatch) -> None:
    edition = _edition()
    queued = []
    monkeypatch.setattr(
        "almonium_studio.catalog.tasks.split_sentences",
        lambda text, language: [text],
    )
    monkeypatch.setattr(
        "almonium_studio.catalog.tasks.analyze_edition_lexicon.delay",
        lambda edition_id: queued.append(("lexical", edition_id)),
    )
    monkeypatch.setattr(
        "almonium_studio.catalog.tasks.analyze_edition_source_quality.delay",
        lambda edition_id: queued.append(("source_qa", edition_id)),
    )

    process_normalized_edition.run(str(edition.id))

    edition.refresh_from_db()
    assert edition.status == Edition.Status.READY
    assert queued == [("lexical", str(edition.id)), ("source_qa", str(edition.id))]


def test_lexical_queue_failure_does_not_block_standalone_original(monkeypatch) -> None:
    edition = _edition()
    queued = []
    monkeypatch.setattr(
        "almonium_studio.catalog.tasks.split_sentences",
        lambda text, language: [text],
    )

    def fail_to_queue(edition_id: str) -> None:
        raise RuntimeError("broker unavailable")

    monkeypatch.setattr(
        "almonium_studio.catalog.tasks.analyze_edition_lexicon.delay",
        fail_to_queue,
    )
    monkeypatch.setattr(
        "almonium_studio.catalog.tasks.analyze_edition_source_quality.delay",
        queued.append,
    )

    process_normalized_edition.run(str(edition.id))

    edition.refresh_from_db()
    assert edition.status == Edition.Status.READY
    assert queued == [str(edition.id)]


def test_edition_page_displays_useful_words_artifact(client) -> None:
    edition = _edition()
    user = get_user_model().objects.create_superuser(
        username="lexical-editor",
        email="lexical@example.test",
        password="password",
    )
    client.force_login(user)
    profile = EditionArtifact.objects.create(
        edition=edition,
        kind=EditionArtifact.Kind.LEXICAL_PROFILE,
        input_hash="b" * 64,
        processor_version="lexical-v1",
        payload={"total_tokens": 3, "distinct_lemmas": 2},
    )
    EditionArtifact.objects.create(
        edition=edition,
        kind=EditionArtifact.Kind.USEFUL_WORDS,
        input_hash=profile.input_hash,
        processor_version=profile.processor_version,
        payload={
            "words": [
                {
                    "display": "lantern",
                    "count": 2,
                    "chapter_count": 1,
                    "frequency_band": "uncommon",
                    "occurrences": [{"context": "The lantern burned."}],
                }
            ]
        },
    )

    response = client.get(reverse("catalog:edition-detail", args=[edition.id]))

    assert response.status_code == 200
    assert "50 useful words from this book" in response.content.decode()
    assert "The lantern burned." in response.content.decode()


def test_lexical_task_cancels_the_run_when_no_lemmatizer_is_installed(monkeypatch) -> None:
    edition = _edition()

    def unavailable(language: str) -> dict[str, str]:
        raise LexicalModelUnavailable(f"The spaCy model for {language!r} is not installed.")

    monkeypatch.setattr("almonium_studio.catalog.tasks.lexical_runtime_signature", unavailable)

    analyze_edition_lexicon.run(str(edition.id))

    run = edition.pipeline_runs.get(stage=PipelineRun.Stage.LEXICAL)
    assert run.status == PipelineRun.Status.CANCELLED
    assert "is not installed" in run.error
    # the spelling is counted from a table and needs no lemmatizer
    assert set(edition.artifacts.values_list("kind", flat=True)) == {EditionArtifact.Kind.SPELLING}


def _counted(monkeypatch, edition) -> list[str]:
    """Run the step on this edition; returns the editions it announced again."""

    announced: list[str] = []
    monkeypatch.setattr(
        "almonium_studio.catalog.tasks.lexical_runtime_signature", lambda language: {"test": "1"}
    )
    monkeypatch.setattr(
        "almonium_studio.catalog.tasks.analyze_lexicon",
        lambda blocks, language: (
            {"total_tokens": 3, "distinct_lemmas": 2},
            {"words": []},
            _tally(),
        ),
    )
    monkeypatch.setattr("almonium_studio.publishing.gate.publication_blocker", lambda edition: "")
    monkeypatch.setattr("almonium_studio.catalog.tasks.publication_blocker", lambda edition: "")
    monkeypatch.setattr("almonium_studio.publishing.tasks.publication_blocker", lambda edition: "")
    monkeypatch.setattr(
        "almonium_studio.translations.tasks.publication_blocker", lambda edition: ""
    )
    monkeypatch.setattr("almonium_studio.publishing.tasks.publish_edition.delay", announced.append)
    analyze_edition_lexicon.run(str(edition.id))
    return announced


def _published(edition, **run) -> None:
    edition.status = Edition.Status.PUBLISHED
    edition.save(update_fields=["status"])
    PipelineRun.objects.create(
        edition=edition,
        stage=PipelineRun.Stage.PUBLISH,
        status=PipelineRun.Status.SUCCEEDED,
        idempotency_key=f"{edition.id}:publish",
        input_hash=publication_input_hash(edition),
        **run,
    )


def test_counting_a_published_book_tells_almonium_its_numbers(monkeypatch) -> None:
    edition = _edition()
    _published(edition)

    assert _counted(monkeypatch, edition) == [str(edition.id)]
    assert publication_stale(edition)
    profile = vocabulary_profile(edition)
    assert (profile["words"], profile["headwords"], profile["wordsFor98"]) == (3, 2, 100)
    assert publication_payload(edition)["vocabulary"] == profile


def test_a_waiting_correction_is_not_sent_along_with_the_counts(monkeypatch) -> None:
    edition = _edition()
    _published(edition)
    edition.title = "A corrected title"
    edition.save(update_fields=["title"])

    assert _counted(monkeypatch, edition) == []


def test_counts_replaced_after_a_text_fix_are_sent_again(monkeypatch) -> None:
    edition = _edition()
    _counted(monkeypatch, edition)
    _published(edition, summary={"description_hash": publication_description_hash(edition)})
    block = edition.blocks.get()
    block.text = "Lantern lantern voyage."
    block.save(update_fields=["text", "updated_at"])
    # the new text has other numbers than the ones Almonium was sent
    edition.artifacts.filter(kind=EditionArtifact.Kind.WORD_COUNTS).update(
        payload={"profile": {"words": 9}}
    )
    PipelineRun.objects.filter(stage=PipelineRun.Stage.PUBLISH).update(
        input_hash=publication_input_hash(edition)
    )

    assert _counted(monkeypatch, edition) == [str(edition.id)]


def test_an_unpublished_book_is_announced_by_nobody(monkeypatch) -> None:
    assert _counted(monkeypatch, _edition()) == []


def test_backfill_retries_a_cancelled_language_when_its_model_arrives(
    settings, monkeypatch, capsys
):
    edition = _edition()
    edition.language = "hu"
    edition.save(update_fields=["language"])

    def unavailable(language):
        raise LexicalModelUnavailable(language)

    monkeypatch.setattr("almonium_studio.catalog.tasks.lexical_runtime_signature", unavailable)
    settings.NLP_SPACY_MODELS = {}
    analyze_edition_lexicon.run(str(edition.id))
    call_command("count_words", "--dry-run")
    assert "0 editions to count." in capsys.readouterr().out

    settings.NLP_SPACY_MODELS = {"hu": "hu_core_news_md"}
    call_command("count_words", "--dry-run")
    assert "1 editions to count." in capsys.readouterr().out


def test_the_backfill_takes_only_what_is_not_counted(monkeypatch, capsys) -> None:
    edition = _edition()
    call_command("count_words", "--dry-run")
    assert "1 editions to count." in capsys.readouterr().out

    _counted(monkeypatch, edition)
    call_command("count_words", "--dry-run")
    assert "0 editions to count." in capsys.readouterr().out
