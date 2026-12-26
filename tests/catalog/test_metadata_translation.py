"""A parallel translation is named and described in its own language, from its source."""

from __future__ import annotations

import json
import uuid

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from almonium_studio.ai.cli_calls import AllowanceUsedUp
from almonium_studio.catalog.models import (
    AIRun,
    Chapter,
    ContentBlock,
    Edition,
    EditionArtifact,
    PipelineRun,
    Work,
)
from almonium_studio.catalog.text_revisions import revise_block_text
from almonium_studio.difficulty.chapter_analysis import (
    _hash,
    analysis_spec,
    current_chapter_hashes,
)
from almonium_studio.difficulty.chapter_projections import (
    DIFFICULTY_VERSION,
    SUMMARY_VERSION,
)
from almonium_studio.publishing.gate import publication_blocker
from almonium_studio.publishing.public_chapters import chapter_rows, public_chapters
from almonium_studio.translations import metadata_translation
from almonium_studio.translations.metadata_translation import (
    queue_for_translations_of,
    queue_metadata_translation,
    retry_unanswered,
    run_metadata_translation,
    title_page_current,
)

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def configured(settings, monkeypatch):
    settings.OPENAI_API_KEY = "fake"
    settings.OPENAI_TRANSLATION_QUALITY_MODEL = "test-model"
    settings.ACCEPTED_TITLE_SEAT = ""  # tests/catalog/test_known_titles.py asks it
    monkeypatch.setattr(
        "almonium_studio.translations.tasks.translate_edition_metadata.delay", lambda _: None
    )


def _chapters(edition, groups):
    for sequence, (title, text) in enumerate(
        (("Letter I", "I am by birth a Genevese."), ("Letter II", "How slowly the time passes.")),
        start=1,
    ):
        chapter = Chapter.objects.create(edition=edition, sequence=sequence, title=title)
        ContentBlock.objects.create(
            edition=edition,
            chapter=chapter,
            sequence=1,
            block_id=f"c{sequence}.p1",
            text=text,
            align_group=groups[sequence],
        )


@pytest.fixture
def source():
    work = Work.objects.create(
        slug="frankenstein",
        title="Frankenstein; or, the Modern Prometheus",
        author="Mary Shelley",
        description="A young scientist creates a living being and abandons it.",
        original_language="en",
        publication_year=1818,
    )
    edition = Edition.objects.create(
        work=work,
        slug="frankenstein-en",
        title=work.title,
        author=work.author,
        language="en",
        cefr_level="C1",
        source_sha256="a" * 64,
        status=Edition.Status.PUBLISHED,
        parallel_role=Edition.ParallelRole.CANONICAL,
    )
    _chapters(edition, {1: uuid.uuid4(), 2: uuid.uuid4()})
    return edition


def analysed(source, sequence, descriptions, level="C1"):
    """A complete, current analysis of one source chapter, as the projections store it."""

    chapter = source.chapters.get(sequence=sequence)
    common = {
        "chapter_id": str(chapter.id),
        "chapter_hash": current_chapter_hashes(source)[str(chapter.id)],
        "analysis_spec_hash": _hash(analysis_spec()),
        "complete": True,
    }
    EditionArtifact.objects.create(
        edition=source,
        chapter=chapter,
        kind=EditionArtifact.Kind.DIFFICULTY,
        input_hash=_hash(["difficulty", sequence, descriptions]),
        processor_version=DIFFICULTY_VERSION,
        payload={**common, "cefr_estimate": level},
    )
    EditionArtifact.objects.create(
        edition=source,
        chapter=chapter,
        kind=EditionArtifact.Kind.CHAPTER_SUMMARY,
        input_hash=_hash(["summary", sequence, descriptions]),
        processor_version=SUMMARY_VERSION,
        payload={
            **common,
            "sections": [{"spoiler_free_description": text} for text in descriptions],
        },
    )


@pytest.fixture
def ukrainian(source):
    groups = {
        block.chapter.sequence: block.align_group
        for block in source.blocks.select_related("chapter")
    }
    edition = Edition.objects.create(
        work=source.work,
        slug="frankenstein-uk",
        source_edition=source,
        title=source.title,
        author=source.author,
        language="uk",
        cefr_level="C1",
        edition_type=Edition.EditionType.MACHINE_TRANSLATION,
        parallel_role=Edition.ParallelRole.PARALLEL,
        source_sha256="b" * 64,
        status=Edition.Status.READY,
    )
    _chapters(edition, groups)
    return edition


class Flaky(Exception):
    """An HTTP error as the OpenAI client raises it: a status, no body."""

    status_code = 404


UK_DESCRIPTIONS = {
    "Walton writes home from the far north.": "Волтон пише листа додому з далекої півночі.",
    "The expedition waits.": "Учасники експедиції чекають на можливість продовжити свою подорож.",
    "A stranger is sighted.": "Мандрівники помічають незнайомця серед крижаних просторів.",
    "Walton writes home.": "Волтон пише листа додому та розповідає про свою подорож.",
    "Walton writes to his sister.": "Волтон пише своїй сестрі про подорож та власні сподівання.",
}


class Provider:
    """Answers each request from its schema name; counts what it was asked."""

    def __init__(
        self,
        *,
        fail_chapter=None,
        flaky_calls=0,
        refuse_chapter=None,
        untranslated_chapter=None,
        untranslated_times=0,
    ):
        self.calls = []
        self.fail_chapter = fail_chapter
        self.flaky_calls = flaky_calls
        # a chapter the plan refuses, and one answered in the source's language so many times
        self.refuse_chapter = refuse_chapter
        self.untranslated_chapter = untranslated_chapter
        self.untranslated_times = untranslated_times

    def respond(self, body):
        name = body["text"]["format"]["name"]
        self.calls.append(name)
        if self.flaky_calls:
            self.flaky_calls -= 1
            raise Flaky("Error code: 404")
        if name == "title_page":
            assert "Title: Frankenstein; or, the Modern Prometheus" in body["input"]
            assert "A young scientist creates" in body["input"]
            assert "into Ukrainian" in body["instructions"]
            result = {
                "title": "Франкенштейн, або Сучасний Прометей",
                "author": "Мері Шеллі",
                "description": "Молодий науковець створює живу істоту й покидає її.",
                "note": "",
            }
        else:
            descriptions = json.loads(body["input"].split("DESCRIPTIONS\n", 1)[1])
            if self.fail_chapter and f"Chapter {self.fail_chapter}" in body["input"]:
                raise RuntimeError("provider down")
            if self.refuse_chapter and f"Chapter {self.refuse_chapter}" in body["input"]:
                raise AllowanceUsedUp("The plan's allowance is used up.")
            result = {"descriptions": [UK_DESCRIPTIONS[text] for text in descriptions]}
            if self.untranslated_times and f"Chapter {self.untranslated_chapter}" in body["input"]:
                self.untranslated_times -= 1
                result = {"descriptions": descriptions}
        return {
            "id": f"resp_{len(self.calls)}",
            "status": "completed",
            "usage": {"input_tokens": 100, "output_tokens": 50},
            "output": [
                {
                    "type": "message",
                    "content": [{"type": "output_text", "text": json.dumps(result)}],
                }
            ],
        }


def _sentence_hash(edition):
    from django.conf import settings

    from almonium_studio.catalog.content_hashes import _edition_content_hash, _text_hash

    return _text_hash(
        edition.source_sha256,
        edition.language,
        settings.NLP_SPACY_MODELS.get(edition.language, "blank"),
        _edition_content_hash(edition),
    )


def test_the_run_names_the_edition_and_translates_its_contents(source, ukrainian, monkeypatch):
    analysed(source, 1, ["Walton writes home from the far north."])
    analysed(source, 2, ["The expedition waits.", "A stranger is sighted."], level="B2")
    monkeypatch.setattr(
        "almonium_studio.translations.translation_gate.read_since_written", lambda edition: True
    )
    assert not title_page_current(ukrainian)
    PipelineRun.objects.create(
        edition=ukrainian,
        stage=PipelineRun.Stage.SENTENCES,
        status=PipelineRun.Status.SUCCEEDED,
        processor_version="test",
        input_hash=_sentence_hash(ukrainian),
        idempotency_key=f"{ukrainian.id}:sentences:test",
    )
    assert publication_blocker(ukrainian).startswith("Translate the title, author and blurb")

    run = queue_metadata_translation(str(ukrainian.id))
    provider = Provider()
    run_metadata_translation(run.id, provider=provider)

    run.refresh_from_db()
    ukrainian.refresh_from_db()
    assert run.status == PipelineRun.Status.SUCCEEDED
    assert provider.calls == ["title_page", "chapter_summary", "chapter_summary"]
    assert ukrainian.title == "Франкенштейн, або Сучасний Прометей"
    assert ukrainian.author == "Мері Шеллі"
    assert ukrainian.description == "Молодий науковець створює живу істоту й покидає її."
    assert ukrainian.public_description == ukrainian.description
    # The work is the original's: it keeps its English name and blurb.
    assert ukrainian.work.title == "Frankenstein; or, the Modern Prometheus"
    assert ukrainian.work.description.startswith("A young scientist")
    assert title_page_current(ukrainian)
    assert not publication_blocker(ukrainian).startswith("Translate the title")
    assert run.summary["chapters"] == 2 and run.summary["chapters_available"] == 2
    assert AIRun.objects.filter(pipeline_run=run, status=AIRun.Status.SUCCEEDED).count() == 3
    assert all(r.estimated_cost_usd > 0 for r in AIRun.objects.filter(pipeline_run=run))

    # The translated descriptions do not carry the source language's difficulty.
    chapters = public_chapters(ukrainian)
    assert [(c["sequence"], c["cefrEstimate"], c["analysisStatus"]) for c in chapters] == [
        (1, None, "complete"),
        (2, None, "complete"),
    ]
    assert chapters[0]["descriptions"] == ["Волтон пише листа додому з далекої півночі."]
    assert chapters[1]["descriptions"] == [
        "Учасники експедиції чекають на можливість продовжити свою подорож.",
        "Мандрівники помічають незнайомця серед крижаних просторів.",
    ]
    assert chapters[0]["id"] == str(ukrainian.chapters.get(sequence=1).id)

    # Nothing changed at the source: asking again neither runs nor pays.
    again = queue_metadata_translation(str(ukrainian.id))
    assert again.id == run.id and again.status == PipelineRun.Status.SUCCEEDED
    run_metadata_translation(run.id, provider=provider)
    assert len(provider.calls) == 3


def test_editing_the_translation_preserves_its_chapter_descriptions(source, ukrainian):
    analysed(source, 1, ["Walton writes home."])
    run = queue_metadata_translation(str(ukrainian.id))
    run_metadata_translation(run.id, provider=Provider())
    before = public_chapters(ukrainian)
    lexical = EditionArtifact.objects.create(
        edition=ukrainian,
        kind=EditionArtifact.Kind.LEXICAL_PROFILE,
        input_hash="lexical",
        processor_version="test",
        payload={},
    )

    revise_block_text(
        edition=ukrainian,
        block_id=ukrainian.blocks.get(block_id="c1.p1").id,
        revised_text="Я народився в Женеві.",
        editor=get_user_model().objects.create_user(username="editor"),
    )

    lexical.refresh_from_db()
    assert not lexical.is_current
    assert before[0]["descriptions"]
    assert public_chapters(ukrainian) == before


def test_source_edits_and_analysis_changes_keep_the_same_summary_translation(source, ukrainian):
    analysed(source, 1, ["Walton writes home."])
    analysed(source, 2, ["The expedition waits."])
    run = queue_metadata_translation(str(ukrainian.id))
    run_metadata_translation(run.id, provider=Provider())
    before = public_chapters(ukrainian)

    # A corrected chapter and a new analysis give the same summary a new provenance.
    source.blocks.filter(block_id="c1.p1").update(text="I am, by birth, a Genevese.")
    assert public_chapters(ukrainian)[0] == {**before[0], "analysisStatus": "stale"}
    chapter = source.chapters.get(sequence=1)
    new_hash = current_chapter_hashes(source)[str(chapter.id)]
    for artifact in chapter.artifacts.all():
        artifact.payload.update(chapter_hash=new_hash, analysis_spec_hash="new-rubric")
        if artifact.kind == EditionArtifact.Kind.DIFFICULTY:
            artifact.payload["cefr_estimate"] = "B2"
        artifact.save(update_fields=["payload"])

    updated = public_chapters(ukrainian)
    assert updated[0] == before[0]
    again = queue_metadata_translation(str(ukrainian.id))
    assert again.id == run.id and again.status == PipelineRun.Status.SUCCEEDED

    # A promoted book keeps the translated summaries even without the original AI ledger.
    AIRun.objects.filter(edition=ukrainian, idempotency_key__endswith=":chapter-summary").delete()
    source.artifacts.filter(chapter__sequence=2).update(is_current=False)
    analysed(source, 2, ["A stranger is sighted."])
    assert public_chapters(ukrainian)[1]["descriptions"] == []
    provider = Provider()
    rerun = queue_metadata_translation(str(ukrainian.id))
    run_metadata_translation(rerun.id, provider=provider)
    assert provider.calls == ["chapter_summary"]
    assert public_chapters(ukrainian)[0] == updated[0]
    assert public_chapters(ukrainian)[1]["descriptions"] == [
        UK_DESCRIPTIONS["A stranger is sighted."]
    ]


def test_reordering_then_restoring_sections_reuses_the_previous_translation(source, ukrainian):
    analysed(source, 1, ["The expedition waits.", "A stranger is sighted."])
    analysed(source, 2, ["Walton writes home."])
    run = queue_metadata_translation(str(ukrainian.id))
    run_metadata_translation(run.id, provider=Provider())
    before = public_chapters(ukrainian)
    AIRun.objects.filter(edition=ukrainian, idempotency_key__endswith=":chapter-summary").delete()

    # A partial refresh has only the first chapter, with its two sections swapped.
    first = chapter_rows(source)[0]
    first["descriptions"].reverse()
    source.reader_supplements = {"chapters": [first]}
    source.save(update_fields=["reader_supplements"])
    assert public_chapters(ukrainian)[0]["descriptions"] == []
    changed = queue_metadata_translation(str(ukrainian.id))
    provider = Provider()
    run_metadata_translation(changed.id, provider=provider)
    assert provider.calls == ["chapter_summary"]
    assert public_chapters(ukrainian)[0]["descriptions"] == before[0]["descriptions"][::-1]

    source.reader_supplements = None
    source.save(update_fields=["reader_supplements"])
    assert public_chapters(ukrainian)[1] == before[1]
    restored = queue_metadata_translation(str(ukrainian.id))
    provider = Provider()
    run_metadata_translation(restored.id, provider=provider)
    assert provider.calls == []
    assert public_chapters(ukrainian) == before


def test_a_translated_description_is_served_only_for_the_summary_it_came_from(source, ukrainian):
    analysed(source, 1, ["Walton writes home."])
    run = queue_metadata_translation(str(ukrainian.id))
    run_metadata_translation(run.id, provider=Provider())
    assert public_chapters(ukrainian)[0]["descriptions"] == [
        "Волтон пише листа додому та розповідає про свою подорож."
    ]

    # The source's analysis is refreshed with new wording: the old Ukrainian text
    # no longer describes it, and the chapter says so instead of showing English.
    source.artifacts.filter(chapter__sequence=1).update(is_current=False)
    analysed(source, 1, ["Walton writes to his sister."])
    chapters = public_chapters(ukrainian)
    assert chapters[0]["descriptions"] == []
    assert chapters[0]["analysisStatus"] == "pending"
    assert chapters[0]["cefrEstimate"] is None
    # An unanalysed source chapter is simply pending, with no level to borrow.
    assert (chapters[1]["descriptions"], chapters[1]["cefrEstimate"]) == ([], None)

    # Only the changed chapter is paid for again; the title page is reused.
    provider = Provider()
    rerun = queue_metadata_translation(str(ukrainian.id))
    assert rerun.id != run.id
    run_metadata_translation(rerun.id, provider=provider)
    assert provider.calls == ["chapter_summary"]
    assert public_chapters(ukrainian)[0]["descriptions"] == [
        "Волтон пише своїй сестрі про подорож та власні сподівання."
    ]


def test_a_failed_title_page_flags_the_edition_and_asks_for_no_chapter(
    source, ukrainian, monkeypatch
):
    monkeypatch.setattr(
        "almonium_studio.translations.metadata_translation.time.sleep", lambda _: None
    )
    analysed(source, 1, ["Walton writes home."])
    analysed(source, 2, ["The expedition waits."])
    run = queue_metadata_translation(str(ukrainian.id))
    provider = Provider(flaky_calls=3)

    with pytest.raises(Flaky):
        run_metadata_translation(run.id, provider=provider)

    run.refresh_from_db()
    ukrainian.refresh_from_db()
    assert run.status == PipelineRun.Status.FAILED
    assert provider.calls == ["title_page"] * 3
    assert ukrainian.title == source.title and not title_page_current(ukrainian)
    warning = ukrainian.warnings.get(code="translation_title_page", resolved_at=None)
    assert "still in the source language" in warning.message

    provider = Provider()
    retried = queue_metadata_translation(str(ukrainian.id))
    assert retried.id == run.id
    run_metadata_translation(run.id, provider=provider)
    ukrainian.refresh_from_db()
    assert provider.calls == ["title_page", "chapter_summary", "chapter_summary"]
    assert ukrainian.title == "Франкенштейн, або Сучасний Прометей"
    assert not ukrainian.warnings.filter(code="translation_title_page", resolved_at=None).exists()


def test_a_chapter_that_fails_twice_is_left_out_and_holds_nothing_else_back(source, ukrainian):
    analysed(source, 1, ["Walton writes home."])
    analysed(source, 2, ["The expedition waits."])
    run = queue_metadata_translation(str(ukrainian.id))
    provider = Provider(fail_chapter=1)

    run_metadata_translation(run.id, provider=provider)

    run.refresh_from_db()
    ukrainian.refresh_from_db()
    # the first chapter was asked once more by itself, and the second went on regardless
    assert provider.calls == ["title_page", "chapter_summary", "chapter_summary", "chapter_summary"]
    assert run.status == PipelineRun.Status.SUCCEEDED and run.error == ""
    assert run.summary["chapters"] == 1 and run.summary["chapters_available"] == 2
    assert run.summary["chapters_failed"] == [
        {"sequence": 1, "error": "RuntimeError: provider down"}
    ]
    assert ukrainian.title == "Франкенштейн, або Сучасний Прометей"
    assert title_page_current(ukrainian)
    assert not publication_blocker(ukrainian).startswith("Translate the title")
    assert not ukrainian.warnings.filter(code="translation_title_page", resolved_at=None).exists()
    chapters = public_chapters(ukrainian)
    assert chapters[0]["descriptions"] == []
    assert chapters[1]["descriptions"] == [UK_DESCRIPTIONS["The expedition waits."]]

    # Asked again, only the chapter left out is paid for.
    provider = Provider()
    retried = queue_metadata_translation(str(ukrainian.id))
    assert retried.id == run.id and retried.status == PipelineRun.Status.QUEUED
    run_metadata_translation(run.id, provider=provider)
    run.refresh_from_db()
    assert provider.calls == ["chapter_summary"]
    assert run.summary["chapters"] == 2 and "chapters_failed" not in run.summary
    assert public_chapters(ukrainian)[0]["descriptions"] == [UK_DESCRIPTIONS["Walton writes home."]]


def test_a_summary_left_in_the_source_language_is_asked_again_and_never_shown(source, ukrainian):
    analysed(source, 1, ["Walton writes home."])
    analysed(source, 2, ["The expedition waits."])
    run = queue_metadata_translation(str(ukrainian.id))
    provider = Provider(untranslated_chapter=2, untranslated_times=2)

    run_metadata_translation(run.id, provider=provider)

    run.refresh_from_db()
    assert provider.calls == ["title_page", "chapter_summary", "chapter_summary", "chapter_summary"]
    assert run.status == PipelineRun.Status.SUCCEEDED
    [failed] = run.summary["chapters_failed"]
    assert failed["sequence"] == 2 and "did not validate as uk" in failed["error"]
    chapters = public_chapters(ukrainian)
    assert chapters[0]["descriptions"] == [UK_DESCRIPTIONS["Walton writes home."]]
    assert chapters[1]["descriptions"] == []
    assert not ukrainian.artifacts.filter(
        kind=EditionArtifact.Kind.CHAPTER_SUMMARY_TRANSLATION, chapter__sequence=2
    ).exists()

    # One wrong answer is not the end of the chapter: the second answer is taken.
    source.artifacts.filter(chapter__sequence=1).update(is_current=False)
    analysed(source, 1, ["Walton writes to his sister."])
    rerun = queue_metadata_translation(str(ukrainian.id))
    provider = Provider(untranslated_chapter=1, untranslated_times=1)
    run_metadata_translation(rerun.id, provider=provider)
    rerun.refresh_from_db()
    assert provider.calls == ["chapter_summary", "chapter_summary", "chapter_summary"]
    assert "chapters_failed" not in rerun.summary
    assert [row["descriptions"] for row in public_chapters(ukrainian)] == [
        [UK_DESCRIPTIONS["Walton writes to his sister."]],
        [UK_DESCRIPTIONS["The expedition waits."]],
    ]


def test_the_title_page_is_written_before_any_chapter_is_asked_for(source, ukrainian):
    analysed(source, 1, ["Walton writes home."])
    run = queue_metadata_translation(str(ukrainian.id))
    seen = []

    class Watching(Provider):
        def respond(self, body):
            if body["text"]["format"]["name"] == "chapter_summary":
                edition = Edition.objects.get(pk=ukrainian.pk)
                seen.append((edition.title, title_page_current(edition)))
            return super().respond(body)

    run_metadata_translation(run.id, provider=Watching())

    assert seen == [("Франкенштейн, або Сучасний Прометей", True)]


def test_a_refused_plan_ends_the_asking_and_keeps_the_title_page(source, ukrainian):
    analysed(source, 1, ["Walton writes home."])
    analysed(source, 2, ["The expedition waits."])
    run = queue_metadata_translation(str(ukrainian.id))
    provider = Provider(refuse_chapter=1)

    run_metadata_translation(run.id, provider=provider)

    run.refresh_from_db()
    # a refusal says nothing about the chapter: it is not asked twice, nor is the next one
    assert provider.calls == ["title_page", "chapter_summary"]
    assert run.status == PipelineRun.Status.SUCCEEDED
    assert [row["sequence"] for row in run.summary["chapters_failed"]] == [1, 2]
    assert all("AllowanceUsedUp" in row["error"] for row in run.summary["chapters_failed"])
    assert title_page_current(ukrainian)


def test_the_timer_asks_a_day_later_for_the_chapters_a_run_left_out(source, ukrainian, settings):
    from datetime import timedelta

    from django.utils import timezone

    settings.FACTORY_ENABLED = True
    settings.FACTORY_LIVE_FROM = []
    analysed(source, 1, ["Walton writes home."])
    analysed(source, 2, ["The expedition waits."])
    run = queue_metadata_translation(str(ukrainian.id))
    run_metadata_translation(run.id, provider=Provider(fail_chapter=2))
    assert retry_unanswered() == []

    long_ago = timezone.now() - metadata_translation.RETRY_MISSING_AFTER - timedelta(minutes=1)
    PipelineRun.objects.filter(pk=run.pk).update(finished_at=long_ago)
    settings.FACTORY_ENABLED = False
    assert retry_unanswered() == []
    settings.FACTORY_ENABLED = True
    # a run a week old has had its tries: the timer does not ask for ever
    made = run.created_at
    PipelineRun.objects.filter(pk=run.pk).update(
        created_at=timezone.now() - metadata_translation.RETRY_MISSING_FOR - timedelta(hours=1)
    )
    assert retry_unanswered() == []
    PipelineRun.objects.filter(pk=run.pk).update(created_at=made)
    [queued] = retry_unanswered()
    assert queued.id == run.id and queued.status == PipelineRun.Status.QUEUED

    provider = Provider()
    run_metadata_translation(run.id, provider=provider)
    assert provider.calls == ["chapter_summary"]
    PipelineRun.objects.filter(pk=run.pk).update(finished_at=long_ago)
    assert retry_unanswered() == []


def test_the_language_check_is_told_the_language_the_text_came_from(source, ukrainian, monkeypatch):
    analysed(source, 1, ["Walton writes home."])
    told = []
    monkeypatch.setattr(
        metadata_translation,
        "validate_output_language",
        lambda texts, language, **named: told.append((language, named)),
    )
    run = queue_metadata_translation(str(ukrainian.id))
    run_metadata_translation(run.id, provider=Provider())

    assert told == [("uk", {"source_language": "en"})] * 2


def test_a_transient_provider_error_is_retried_within_the_call(source, ukrainian, monkeypatch):
    monkeypatch.setattr(
        "almonium_studio.translations.metadata_translation.time.sleep", lambda _: None
    )
    analysed(source, 1, ["Walton writes home."])
    run = queue_metadata_translation(str(ukrainian.id))
    provider = Provider(flaky_calls=2)

    run_metadata_translation(run.id, provider=provider)

    run.refresh_from_db()
    ukrainian.refresh_from_db()
    assert run.status == PipelineRun.Status.SUCCEEDED
    # Two empty 404s on the title page, then the answer; the chapter went first time.
    assert provider.calls == ["title_page", "title_page", "title_page", "chapter_summary"]
    assert ukrainian.title == "Франкенштейн, або Сучасний Прометей"

    # A third refusal is the provider's answer, not a blip. The chapter is asked once more,
    # refused three times again, and left out: the run says which chapter and why.
    source.artifacts.filter(chapter__sequence=1).update(is_current=False)
    analysed(source, 1, ["Walton writes to his sister."])
    rerun = queue_metadata_translation(str(ukrainian.id))
    provider = Provider(flaky_calls=6)
    run_metadata_translation(rerun.id, provider=provider)
    rerun.refresh_from_db()
    assert provider.calls == ["chapter_summary"] * 6
    assert rerun.status == PipelineRun.Status.SUCCEEDED
    [failed] = rerun.summary["chapters_failed"]
    assert failed["sequence"] == 1 and failed["error"].startswith("Flaky: Error code: 404")


def test_only_a_parallel_translation_is_named_from_its_source(source, ukrainian):
    adaptation = Edition.objects.create(
        work=source.work,
        slug="frankenstein-en-b2",
        source_edition=source,
        title=source.title,
        author=source.author,
        language="en",
        edition_type=Edition.EditionType.ADAPTATION,
        parallel_role=Edition.ParallelRole.PARALLEL,
        status=Edition.Status.READY,
    )
    assert not adaptation.is_parallel_translation
    with pytest.raises(ValueError, match="Only a parallel translation"):
        queue_metadata_translation(str(adaptation.id))
    with pytest.raises(ValueError, match="Only a parallel translation"):
        queue_metadata_translation(str(source.id))
    # The source's analysis finishing queues its translations, not its adaptation.
    runs = queue_for_translations_of(source)
    assert [run.edition_id for run in runs] == [ukrainian.id]


def test_the_page_offers_translation_and_explains_its_own_difficulty(client, source, ukrainian):
    client.force_login(get_user_model().objects.create_user(username="staff", is_staff=True))
    page = client.get(reverse("catalog:edition-detail", args=[ukrainian.id])).content.decode()
    assert "Translate the title page, contents and reader notes" in page
    assert "Analyze chapters with AI" not in page
    assert "Two judges read the full" in page
    source_page = client.get(reverse("catalog:edition-detail", args=[source.id])).content.decode()
    assert "Analyze chapters with AI" in source_page
    assert "Translate the title page" not in source_page

    response = client.post(
        reverse("catalog:queue-metadata-translation", args=[ukrainian.id]), follow=True
    )
    assert "Metadata translation queued" in response.content.decode()
    assert ukrainian.pipeline_runs.filter(
        stage=PipelineRun.Stage.TRANSLATE_METADATA, status=PipelineRun.Status.QUEUED
    ).exists()


def test_the_metadata_form_edits_a_derived_editions_own_blurb(client, source, ukrainian):
    client.force_login(get_user_model().objects.create_user(username="staff", is_staff=True))
    form = client.get(reverse("catalog:edition-detail", args=[ukrainian.id])).context[
        "metadata_form"
    ]
    assert form.initial["description"] == ""
    data = {name: value for name, value in form.initial.items() if value not in (None, "")}
    data["description"] = "Молодий науковець створює живу істоту."

    client.post(reverse("catalog:confirm-edition-metadata", args=[ukrainian.id]), data)

    ukrainian.refresh_from_db()
    assert ukrainian.description == "Молодий науковець створює живу істоту."
    assert ukrainian.work.description.startswith("A young scientist")


def test_the_public_api_and_publication_carry_the_editions_own_blurb(
    client, source, ukrainian, monkeypatch
):
    from almonium_studio.publishing.publication import publish_to_almonium

    sent = {}
    monkeypatch.setattr(
        "almonium_studio.publishing.publication._signed_post",
        lambda path, payload, failure: sent.update(payload) or {"bookId": "b"},
    )
    publish_to_almonium(ukrainian)
    assert sent["description"] == source.work.description

    Edition.objects.filter(id=ukrainian.id).update(
        description="Молодий науковець.", status=Edition.Status.PUBLISHED
    )
    ukrainian.refresh_from_db()
    publish_to_almonium(ukrainian)
    assert sent["description"] == "Молодий науковець."
    listed = client.get("/api/v1/public/editions/").json()
    rows = listed["results"] if isinstance(listed, dict) else listed
    assert {row["slug"]: row["description"] for row in rows} == {
        "frankenstein-en": source.work.description,
        "frankenstein-uk": "Молодий науковець.",
    }


class ReaderProvider:
    def __init__(self):
        self.inputs = []

    def respond(self, body):
        data = json.loads(body["input"])
        self.inputs.append(data)
        assert data["target_language"] == "uk"
        result = {
            "characters": [
                {
                    "index": i,
                    "name": "Волтон" if item["examples"] else "Старий",
                    "aliases": ["Віктор"],
                    "reminder": "Капітан корабля.",
                }
                for i, item in enumerate(data["characters"])
            ],
            "notes": [
                {"index": i, "quote": "Женеви", "body": "Місто у Швейцарії."}
                for i, item in enumerate(data["notes"])
                if item["scope"] == "REFERENCE"
            ],
        }
        return {
            "status": "completed",
            "usage": {"input_tokens": 100, "output_tokens": 50},
            "output": [{"content": [{"text": json.dumps(result)}]}],
        }


@pytest.fixture
def reader_material(source, ukrainian, settings):
    settings.OPENAI_TRANSLATION_QUALITY_MODEL = "gpt-5.6-terra"
    from almonium_studio.extras import glosses

    source.blocks.filter(block_id="c1.p1").update(text="Walton came from Geneva by coach.")
    source.blocks.filter(block_id="c2.p1").update(text="Walton met Victor.")
    ukrainian.blocks.filter(block_id="c1.p1").update(text="Волтон їхав із Женеви.")
    ukrainian.blocks.filter(block_id="c2.p1").update(text="Волтон зустрів Віктора.")
    ukrainian.status = Edition.Status.PUBLISHED
    ukrainian.save()
    release = source.artifacts.create(
        kind=EditionArtifact.Kind.CHARACTER_CAST,
        processor_version="test",
        input_hash="cast",
        payload={
            "cast": [
                {
                    "updates": [
                        {
                            "chapter": 1,
                            "name": "Walton",
                            "aliases": ["Robert"],
                            "reminder": "The captain.",
                        },
                        {"chapter": 2, "name": "Walton", "aliases": [], "reminder": "Met Victor."},
                    ]
                },
                {
                    "updates": [
                        {"chapter": 1, "name": "The old man", "aliases": [], "reminder": "Blind."}
                    ]
                },
            ]
        },
    )
    chapter = source.chapters.get(sequence=1)
    notes = {}
    for quote, scope in [
        ("Geneva", "REFERENCE"),
        ("coach", "MIXED"),
        ("came", "LANGUAGE"),
        ("from", ""),
        ("Walton", "REFERENCE"),
    ]:
        note = glosses.add_manual(
            chapter, block_id="c1.p1", quote=quote, body=f"Note about {quote}.", scope=scope
        )
        if quote != "Walton":
            glosses.review(note.pk, actor=None, approve=True)
        notes[quote] = note
    return release, notes


def test_reader_notes_are_queued_even_when_metadata_is_current(
    client, source, ukrainian, reader_material
):
    from almonium_studio.catalog.models import BlockAlignment
    from almonium_studio.extras import character_cast
    from almonium_studio.spending import estimates
    from almonium_studio.translations import reader_translation

    stage = PipelineRun.Stage.TRANSLATE_READER
    run = queue_metadata_translation(ukrainian.pk, dispatch=False)
    run_metadata_translation(run.id, provider=Provider())
    reader = ukrainian.pipeline_runs.get(stage=stage)
    assert estimates.metadata_translation(ukrainian).usd > 0
    provider = ReaderProvider()
    reader_translation.translate(reader.pk, provider=provider)
    assert len(provider.inputs) == 3
    first_cast, first, _ = provider.inputs
    assert not first_cast["notes"] and not first["characters"]
    assert [n["quote"] for n in first["notes"]] == ["Geneva", "coach"]
    assert "Victor" not in str(first_cast)
    assert "Віктор" not in str(first_cast)
    assert first["notes"][0]["target"] == "Волтон їхав із Женеви."
    assert estimates.metadata_translation(ukrainian).usd == 0
    assert queue_metadata_translation(ukrainian.pk, dispatch=False).id == run.id
    reader_translation.translate(reader.pk, provider=provider)
    assert len(provider.inputs) == 3
    cast = character_cast.released_rows(ukrainian)
    assert [row["chapter"] for row in cast[0]["updates"]] == [1, 2]
    assert cast[0]["updates"][0]["aliases"] == []
    url = f"/api/v1/public/editions/{ukrainian.slug}/"
    assert client.get(url + "characters/?through=0").json() == []
    assert [c["name"] for c in client.get(url + "characters/?through=1").json()] == [
        "Волтон",
        "Старий",
    ]
    first, second = client.get(url + "blocks/").json()
    assert "character_mentions" not in first
    assert second["character_mentions"][0]["name"] == "Волтон"
    assert len(first["notes"]) == 1
    note = first["notes"][0]
    assert first["text"][note["start"] : note["end"]] == note["quote"] == "Женеви"
    for original, target in zip(source.blocks.all(), ukrainian.blocks.all(), strict=True):
        BlockAlignment.objects.create(
            source_edition=source,
            target_edition=ukrainian,
            source_block=original,
            target_block=target,
            confidence=1,
            strategy="test",
        )
    pair = client.get(url + f"parallel/{source.slug}/").json()["blocks"]
    assert pair[0]["primary_notes"] == [note]
    assert pair[1]["primary_character_mentions"] == second["character_mentions"]

    # A revoked approval vanishes immediately. Refresh buys just the changed chapter.
    source.glosses.filter(quote="Geneva").update(status="rejected")
    assert client.get(url + "blocks/").json()[0]["notes"] == []
    assert queue_metadata_translation(ukrainian.pk, dispatch=False).id == run.id
    retry = ukrainian.pipeline_runs.get(stage=stage, status="queued")
    reader_translation.translate(retry.pk, provider=provider)
    assert len(provider.inputs) == 4
    assert len(provider.inputs[-1]["notes"]) == 1
    assert not provider.inputs[-1]["characters"]
    reader_material[0].delete()
    assert character_cast.released_rows(ukrainian) == []


def test_unaligned_and_ambiguous_glosses_do_not_travel(source, ukrainian, reader_material):
    from almonium_studio.extras import glosses
    from almonium_studio.translations import reader_translation

    reader_material[0].delete()
    block = ukrainian.blocks.get(block_id="c1.p1")
    group = block.align_group
    block.align_group = uuid.uuid4()
    block.save()
    assert not reader_translation.plan(ukrainian).batches
    block.align_group = group
    block.text = "Женеви та Женеви."
    block.save()
    queue_metadata_translation(ukrainian.pk, dispatch=False)
    run = ukrainian.pipeline_runs.get(stage=PipelineRun.Stage.TRANSLATE_READER)
    reader_translation.translate(run.pk, provider=ReaderProvider())
    assert glosses.public_notes(ukrainian) == {}
    ukrainian.edition_type = Edition.EditionType.HUMAN_TRANSLATION
    assert not reader_translation.plan(ukrainian).batches


def test_editorial_priority_and_stale_passages(ukrainian, reader_material):
    from almonium_studio.extras import character_cast, glosses
    from almonium_studio.translations import reader_translation

    queue_metadata_translation(ukrainian.pk, dispatch=False)
    run = ukrainian.pipeline_runs.get(stage=PipelineRun.Stage.TRANSLATE_READER)
    reader_translation.translate(run.pk, provider=ReaderProvider())
    chapter = ukrainian.chapters.get(sequence=1)
    note = glosses.add_manual(chapter, block_id="c1.p1", quote="Женеви", body="Власна примітка.")
    glosses.review(note.id, actor=None, approve=True)
    assert [n["id"] for n in glosses.public_notes(ukrainian)["c1.p1"]] == [str(note.id)]
    ukrainian.artifacts.create(
        kind=EditionArtifact.Kind.CHARACTER_CAST,
        processor_version="test",
        input_hash="cast",
        payload={"cast": []},
    )
    assert character_cast.released_rows(ukrainian) == []
    chapter.blocks.update(text="Волтон повернувся з Женеви.")
    assert glosses.public_notes(ukrainian) == {}


def test_note_job_rechecks_approvals_before_publishing(source, ukrainian, reader_material):
    from almonium_studio.translations import reader_translation

    class Changed(ReaderProvider):
        def respond(self, body):
            source.glosses.update(status="rejected")
            return super().respond(body)

    queue_metadata_translation(ukrainian.pk, dispatch=False)
    run = ukrainian.pipeline_runs.get(stage=PipelineRun.Stage.TRANSLATE_READER)
    with pytest.raises(ValueError, match="changed during translation"):
        reader_translation.translate(run.pk, provider=Changed())
    assert not ukrainian.artifacts.filter(kind=reader_translation.KIND).exists()


def test_fidelity_fixes_only_remove_affected_reader_aids(ukrainian, reader_material):
    from almonium_studio.extras import character_cast, glosses
    from almonium_studio.translations import reader_translation

    queue_metadata_translation(ukrainian.pk, dispatch=False)
    run = ukrainian.pipeline_runs.get(stage=PipelineRun.Stage.TRANSLATE_READER)
    reader_translation.translate(run.pk, provider=ReaderProvider())
    editor = get_user_model().objects.create_user(username="editor")
    revise_block_text(
        edition=ukrainian,
        block_id=ukrainian.blocks.get(block_id="c2.p1").id,
        revised_text="Тепер на кораблі було двоє людей.",
        editor=editor,
    )
    cast = character_cast.released_rows(ukrainian)
    assert [u["chapter"] for u in cast[0]["updates"]] == [1]
    assert glosses.public_notes(ukrainian)["c1.p1"][0]["quote"] == "Женеви"
    revise_block_text(
        edition=ukrainian,
        block_id=ukrainian.blocks.get(block_id="c1.p1").id,
        revised_text="Він їхав із міста.",
        editor=editor,
    )
    assert glosses.public_notes(ukrainian) == {}
    assert [c["updates"][0]["name"] for c in character_cast.released_rows(ukrainian)] == ["Старий"]


def test_plan_translation_button_needs_no_api_key(settings, client, ukrainian):
    settings.OPENAI_API_KEY = ""
    settings.DIFFICULTY_JUDGES = ""
    settings.AI_PLANS = "codex"
    settings.OPENAI_TRANSLATION_QUALITY_MODEL = "gpt-5.6-terra"
    client.force_login(get_user_model().objects.create_user(username="plan-staff", is_staff=True))
    page = client.get(reverse("catalog:edition-detail", args=[ukrainian.id])).content.decode()
    assert reverse("catalog:queue-metadata-translation", args=[ukrainian.id]) in page


def test_reader_copy_can_add_notes_without_replacing_its_supplements(ukrainian, reader_material):
    from almonium_studio.extras import character_cast, glosses
    from almonium_studio.publishing import reader_copy
    from almonium_studio.spending import estimates
    from almonium_studio.translations import reader_translation

    supplements = {"provisional_level": True, "chapters": [], "book_senses": {"kept": []}}
    ukrainian.reader_supplements = supplements
    ukrainian.working_copy = False
    ukrainian.save()
    with pytest.raises(ValueError, match="working copy"):
        reader_copy.can_work(ukrainian)
    assert estimates.metadata_translation(ukrainian).note.startswith("0 metadata calls")
    run = queue_metadata_translation(ukrainian.pk, dispatch=False)
    assert run.stage == PipelineRun.Stage.TRANSLATE_READER
    assert not ukrainian.pipeline_runs.filter(stage=PipelineRun.Stage.TRANSLATE_METADATA).exists()
    reader_translation.translate(run.pk, provider=ReaderProvider())
    ukrainian.refresh_from_db()
    assert ukrainian.reader_supplements == supplements
    assert character_cast.released_rows(ukrainian)[0]["updates"][0]["name"] == "Волтон"
    assert glosses.public_notes(ukrainian)["c1.p1"][0]["quote"] == "Женеви"
    assert estimates.metadata_translation(ukrainian).usd == 0
    assert queue_metadata_translation(ukrainian.pk, dispatch=False).pk == run.pk
    with pytest.raises(ValueError, match="working copy"):
        reader_copy.can_work(ukrainian)


def test_reader_copy_keeps_its_own_cast(ukrainian, reader_material):
    from almonium_studio.extras import character_cast
    from almonium_studio.translations import reader_translation

    cast = [{"updates": [{"chapter": 1, "name": "Волтон", "aliases": [], "reminder": "Моряк."}]}]
    ukrainian.reader_supplements = {"character_cast": cast}
    assert character_cast.released_rows(ukrainian) == cast
    assert all(not b.cards for b in reader_translation.plan(ukrainian).batches)


def test_plan_price_includes_cli_instructions(settings, ukrainian, reader_material):
    from almonium_studio.spending import estimates

    settings.AI_PLANS = "codex"
    settings.OPENAI_TRANSLATION_QUALITY_MODEL = "gpt-5.6-terra"
    # Each small request also pays a share of the CLI's cached instructions.
    assert estimates.metadata_translation(ukrainian).usd > 0.002


def test_classifying_glosses_reuses_paid_character_requests(source, ukrainian, reader_material):
    from almonium_studio.extras import character_cast, glosses
    from almonium_studio.translations import reader_translation

    source.glosses.update(scope="")
    provider = ReaderProvider()
    queue_metadata_translation(ukrainian.pk, dispatch=False)
    stage = PipelineRun.Stage.TRANSLATE_READER
    run = ukrainian.pipeline_runs.get(stage=stage)
    reader_translation.translate(run.id, provider=provider)
    assert len(provider.inputs) == 2
    cards = character_cast.released_rows(ukrainian)
    assert cards and not glosses.public_notes(ukrainian)

    source.glosses.filter(quote="Geneva").update(scope="REFERENCE")
    queue_metadata_translation(ukrainian.pk, dispatch=False)
    refresh = ukrainian.pipeline_runs.get(stage=stage, status="queued")
    reader_translation.translate(refresh.id, provider=provider)
    assert len(provider.inputs) == 3
    assert not provider.inputs[-1]["characters"]
    assert character_cast.released_rows(ukrainian) == cards
    assert glosses.public_notes(ukrainian)["c1.p1"][0]["quote"] == "Женеви"


def test_approval_queues_only_changed_reusable_notes_after_commit(
    reader_material, django_capture_on_commit_callbacks, monkeypatch
):
    from almonium_studio.extras import glosses
    from almonium_studio.extras import tasks as extras_tasks

    queued = []
    monkeypatch.setattr(
        extras_tasks.queue_approved_gloss,
        "apply_async",
        lambda *, args, countdown: queued.append((args[0], countdown)),
    )
    note = reader_material[1]["Walton"]
    with django_capture_on_commit_callbacks(execute=True):
        glosses.review(note.pk, actor=None, approve=True)
        assert not queued
    assert queued == [(str(note.pk), 45)]
    with django_capture_on_commit_callbacks(execute=True):
        glosses.review(note.pk, actor=None, approve=True)
        glosses.review(note.pk, actor=None, approve=True, scope="LANGUAGE")
        glosses.review(note.pk, actor=None, approve=True, scope="")
        glosses.review(note.pk, actor=None, approve=False)
    assert len(queued) == 1
    with django_capture_on_commit_callbacks(execute=True):
        glosses.review(note.pk, actor=None, approve=True, scope="MIXED")
        glosses.review(note.pk, actor=None, approve=True, body="New explanation.")
    assert len(queued) == 3


def test_approvals_share_a_chapter_job_and_preserve_other_chapters_and_cast(
    source, ukrainian, reader_material, django_capture_on_commit_callbacks, monkeypatch
):
    from almonium_studio.extras import character_cast, glosses
    from almonium_studio.extras import tasks as extras_tasks
    from almonium_studio.translations import reader_translation
    from almonium_studio.translations import tasks as translations_tasks

    stage = PipelineRun.Stage.TRANSLATE_READER
    provider = ReaderProvider()
    queue_metadata_translation(ukrainian.pk, dispatch=False)
    reader_translation.translate(ukrainian.pipeline_runs.get(stage=stage).pk, provider=provider)
    cast = character_cast.released_rows(ukrainian)
    first = glosses.public_notes(ukrainian)
    assert cast and first
    chapter = source.chapters.get(sequence=2)
    ukrainian.blocks.filter(block_id="c2.p1").update(text="Волтон зустрів Віктора із Женеви.")
    cast = character_cast.released_rows(ukrainian)
    for quote in ["met", "Victor"]:
        note = glosses.add_manual(
            chapter, block_id="c2.p1", quote=quote, body="A fact.", scope="REFERENCE"
        )
        glosses.review(note.pk, actor=None, approve=True)
    dispatched = []
    monkeypatch.setattr(translations_tasks.translate_reader_notes, "delay", dispatched.append)
    with django_capture_on_commit_callbacks(execute=True):
        for n in chapter.glosses.all():
            extras_tasks.queue_approved_gloss(str(n.pk))
    assert len(dispatched) == 1
    assert ukrainian.pipeline_runs.count() == 3
    assert ukrainian.pipeline_runs.get(pk=dispatched[0]).summary["gloss_chapter"] == 2
    provider.inputs.clear()
    reader_translation.translate(dispatched[0], provider=provider)
    assert len(provider.inputs) == 1 and not provider.inputs[0]["characters"]
    assert [r["quote"] for r in provider.inputs[0]["notes"]] == ["met", "Victor"]
    assert glosses.public_notes(ukrainian)["c1.p1"] == first["c1.p1"]
    assert glosses.public_notes(ukrainian)["c2.p1"][0]["quote"] == "Женеви"
    assert character_cast.released_rows(ukrainian) == cast
    with django_capture_on_commit_callbacks(execute=True):
        extras_tasks.queue_approved_gloss(str(note.pk))
    assert len(dispatched) == 1


def test_approval_skips_ineligible_editions_and_revocations(source, ukrainian, reader_material):
    from almonium_studio.extras import glosses
    from almonium_studio.extras import tasks as extras_tasks

    note = reader_material[1]["Geneva"]
    ukrainian.edition_type = Edition.EditionType.HUMAN_TRANSLATION
    ukrainian.save()
    extras_tasks.queue_approved_gloss(str(note.pk))
    ukrainian.edition_type = Edition.EditionType.MACHINE_TRANSLATION
    ukrainian.save()
    block = ukrainian.blocks.get(block_id="c1.p1")
    ukrainian.blocks.filter(pk=block.pk).update(align_group=None)
    extras_tasks.queue_approved_gloss(str(note.pk))
    block.save()
    glosses.review(note.pk, actor=None, approve=False)
    extras_tasks.queue_approved_gloss(str(note.pk))
    assert not ukrainian.pipeline_runs.exists()


def test_gloss_review_prices_only_approvals_that_can_trigger_translation(
    client, source, ukrainian, reader_material
):
    client.force_login(get_user_model().objects.create_user(username="editor", is_staff=True))
    page = client.get(reverse("catalog:gloss-review", args=[source.pk]))
    assert page.status_code == 200
    assert "automatically queues translation" in page.content.decode()
    notes = {n.quote: n for n in page.context["notes"]}
    assert notes["Geneva"].approval_estimate.usd == 0
    assert notes["Geneva"].approval_prices["REFERENCE|edited"].usd > 0
    assert notes["Walton"].approval_estimate.usd > 0
    assert notes["Walton"].approval_prices["LANGUAGE|"].usd == 0
    assert notes["came"].approval_estimate.usd == 0
    assert notes["came"].approval_prices["MIXED|"].usd > 0


def test_approval_updates_all_generated_editions_and_reuses_identical_paid_batches(
    source, ukrainian, reader_material
):
    from almonium_studio.extras import glosses
    from almonium_studio.extras import tasks as extras_tasks
    from almonium_studio.translations import reader_translation

    other = Edition.objects.get(pk=ukrainian.pk)
    other.pk = uuid.uuid4()
    other.slug = "another-uk"
    other.status = Edition.Status.REVIEW
    other.save(force_insert=True)
    _chapters(other, {b.chapter.sequence: b.align_group for b in source.blocks.all()})
    other.blocks.filter(block_id="c1.p1").update(text="Волтон їхав із Женеви.")
    extras_tasks.queue_approved_gloss(str(reader_material[1]["Geneva"].pk))
    provider = ReaderProvider()
    for edition in [ukrainian, other]:
        run = edition.pipeline_runs.get()
        assert run.stage == PipelineRun.Stage.TRANSLATE_READER
        reader_translation.translate(run.pk, provider=provider)
        assert glosses.public_notes(edition)["c1.p1"][0]["quote"] == "Женеви"
    assert len(provider.inputs) == 1 and not provider.inputs[0]["characters"]
    other.refresh_from_db()
    assert other.status == Edition.Status.REVIEW


def test_rejection_while_queued_preserves_the_other_approval(ukrainian, reader_material):
    from almonium_studio.extras import glosses
    from almonium_studio.extras import tasks as extras_tasks
    from almonium_studio.translations import reader_translation

    extras_tasks.queue_approved_gloss(str(reader_material[1]["Geneva"].pk))
    first = ukrainian.pipeline_runs.get()
    glosses.review(reader_material[1]["coach"].pk, actor=None, approve=False)
    provider = ReaderProvider()
    reader_translation.translate(first.pk, provider=provider)
    first.refresh_from_db()
    assert first.status == PipelineRun.Status.CANCELLED and not provider.inputs
    latest = ukrainian.pipeline_runs.get(status=PipelineRun.Status.QUEUED)
    reader_translation.translate(latest.pk, provider=provider)
    assert [n["quote"] for n in provider.inputs[0]["notes"]] == ["Geneva"]
    assert glosses.public_notes(ukrainian)["c1.p1"][0]["quote"] == "Женеви"


def test_cast_approval_prices_and_translates_only_changed_reminders(
    source, ukrainian, reader_material, client, django_capture_on_commit_callbacks, monkeypatch
):
    from almonium_studio.extras import character_cast as cast
    from almonium_studio.extras import glosses
    from almonium_studio.extras import tasks as extras_tasks
    from almonium_studio.translations import reader_translation
    from almonium_studio.translations import tasks as translations_tasks

    provider = ReaderProvider()
    queue_metadata_translation(ukrainian.pk, dispatch=False)
    stage = PipelineRun.Stage.TRANSLATE_READER
    reader_translation.translate(ukrainian.pipeline_runs.get(stage=stage).pk, provider=provider)
    prior = glosses.public_notes(ukrainian)
    assert prior
    provider.inputs.clear()
    release = reader_material[0]
    rows = release.payload["cast"]
    rows[0]["updates"][1]["reminder"] = "He knows Victor now."
    for card in rows:
        for update in card["updates"]:
            update["evidence"] = [{"chapter": update["chapter"], "quote": "Walton"}]
    draft = source.artifacts.create(
        kind=cast.DRAFT,
        processor_version=cast.VERSION,
        input_hash="draft",
        payload={
            "cast": rows,
            "text_key": cast._text_key(cast.reading_chapters(source), cast.edition_blocks(source)),
        },
    )
    staff = get_user_model().objects.create_user(username="cast-editor", is_staff=True)
    client.force_login(staff)
    page = client.get(reverse("catalog:character-cast", args=[source.pk]))
    assert page.context["translation_price"].usd > 0
    assert "1 new model call." in page.content.decode()
    dispatched = []
    monkeypatch.setattr(
        extras_tasks.queue_published_cast, "delay", extras_tasks.queue_published_cast.run
    )
    monkeypatch.setattr(translations_tasks.translate_reader_notes, "delay", dispatched.append)
    with django_capture_on_commit_callbacks(execute=True):
        client.post(
            reverse("catalog:save-character-cast", args=[source.pk]),
            {"action": "publish", "token": cast.review_token(draft)},
        )
    assert len(dispatched) == 1
    run = ukrainian.pipeline_runs.get(pk=dispatched[0])
    assert run.stage == stage and run.summary["cast_only"]
    reader_translation.translate(run.id, provider=provider)
    assert len(provider.inputs) == 1
    assert not provider.inputs[0]["notes"]
    assert provider.inputs[0]["characters"][0]["reminder"] == "He knows Victor now."
    assert glosses.public_notes(ukrainian) == prior
    assert [u["chapter"] for u in cast.released_rows(ukrainian)[0]["updates"]] == [1, 2]
    assert ukrainian.pipeline_runs.count() == 3


def test_cast_jobs_ignore_replaced_releases_and_protect_a_local_cast(
    source, ukrainian, reader_material
):
    from almonium_studio.extras import character_cast as cast
    from almonium_studio.extras import tasks as extras_tasks
    from almonium_studio.translations import reader_translation

    key = cast.digest(cast.released_rows(source))
    extras_tasks.queue_published_cast(str(source.pk), "outdated")
    assert not ukrainian.pipeline_runs.exists()
    extras_tasks.queue_published_cast(str(source.pk), key)
    first = ukrainian.pipeline_runs.get()
    release = reader_material[0]
    release.payload["cast"][0]["updates"][0]["reminder"] = "New version."
    release.save()
    provider = ReaderProvider()
    reader_translation.translate(first.pk, provider=provider)
    first.refresh_from_db()
    assert first.status == PipelineRun.Status.CANCELLED
    assert not provider.inputs
    ukrainian.artifacts.create(
        kind=cast.RELEASE, processor_version="local", input_hash="local", payload={"cast": []}
    )
    extras_tasks.queue_published_cast(str(source.pk), cast.digest(cast.released_rows(source)))
    assert ukrainian.pipeline_runs.count() == 1
    assert not ukrainian.artifacts.filter(kind=reader_translation.KIND).exists()


def test_cast_price_does_not_fetch_each_target_paragraph_separately(
    source, ukrainian, reader_material, django_assert_max_num_queries
):
    from almonium_studio.spending import estimates

    chapter = ukrainian.chapters.get(sequence=1)
    for i in range(2, 22):
        ContentBlock.objects.create(
            edition=ukrainian,
            chapter=chapter,
            sequence=i,
            block_id=f"c1.p{i}",
            text="More text.",
            align_group=uuid.uuid4(),
        )
    with django_assert_max_num_queries(8):
        assert estimates.cast_approval(source, reader_material[0], None).usd > 0


def test_translated_grade_is_visible_while_descriptions_are_pending(source, ukrainian):
    from almonium_studio.translations.translation_cefr import VERSION

    analysed(source, 1, ["Walton writes home."])
    EditionArtifact.objects.create(
        edition=ukrainian,
        kind=EditionArtifact.Kind.DIFFICULTY,
        input_hash="a" * 64,
        processor_version=VERSION,
        payload={"chapters": {"1": {"cefr_estimate": "B2"}}},
    )
    row = public_chapters(ukrainian)[0]
    assert (row["analysisStatus"], row["cefrEstimate"], row["descriptions"]) == (
        "complete",
        "B2",
        [],
    )
