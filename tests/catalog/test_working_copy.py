from decimal import Decimal

import pytest
from django.core.management import call_command
from django.utils import timezone

from almonium_studio.catalog.models import (
    AIRun,
    AlignmentJudgment,
    Edition,
    EditionArtifact,
    ModelConfiguration,
    PipelineRun,
    PromptTemplate,
    ReviewDecision,
)
from almonium_studio.publishing import promotion, reader_copy, sync
from almonium_studio.publishing.gate import publication_blocker
from almonium_studio.publishing.public_chapters import public_chapters
from almonium_studio.publishing.working_copy import export_working_copy, import_working_copy
from almonium_studio.spending.spend import edition_spend
from tests.catalog.test_promotion import build_edition, manifest_of, wipe

pytestmark = pytest.mark.django_db


def paid_answer(edition):
    model = ModelConfiguration.objects.create(
        name="test-paid", provider="openai", model="test", purpose="adaptation"
    )
    prompt = PromptTemplate.objects.create(name="test", version=1, system_prompt="Test prompt")
    return AIRun.objects.create(
        edition=edition,
        pipeline_run=edition.pipeline_runs.filter(stage=PipelineRun.Stage.SENTENCES).first(),
        idempotency_key="paid-before-handoff",
        status=AIRun.Status.SUCCEEDED,
        model_configuration=model,
        prompt_template=prompt,
        request_payload={"source": ["Paid text"]},
        response_payload={"response": ["Paid answer"]},
        input_tokens=300,
        output_tokens=100,
        estimated_cost_usd=Decimal("1.24"),
        finished_at=timezone.now(),
    )


def test_reader_sync_sends_a_publishable_copy_without_internal_evidence(tmp_path, settings):
    settings.MEDIA_ROOT = tmp_path
    edition = build_edition(slug="reader-en", status=Edition.Status.PUBLISHED)
    original_chapters = public_chapters(edition)
    before = sync.compute_fingerprint(edition)
    archive = promotion.export_bundle(edition, reader=True)
    wire = manifest_of(archive)
    assert wire["bundle_schema_version"] == reader_copy.READER_SCHEMA
    section = wire["editions"][0]
    for key in (
        "pipeline_runs",
        "text_quality_findings",
        "warnings",
        "block_revisions",
        "review_decisions",
    ):
        assert section[key] == []
    assert section["edition"]["source_file"] is None
    assert section["artifacts"] == []
    wipe(edition)
    result = promotion.import_bundle(archive)
    copy = Edition.objects.get(slug="reader-en")
    assert result["fingerprints"] == {str(copy.id): before}
    assert copy.status == Edition.Status.READY
    assert sync.compute_fingerprint(copy) == before
    assert publication_blocker(copy) == ""
    assert public_chapters(copy) == original_chapters
    with pytest.raises(ValueError, match="working copy"):
        paid_answer(copy)


def test_reader_update_preserves_existing_local_staff_data(tmp_path, settings):
    settings.MEDIA_ROOT = tmp_path
    edition = build_edition(slug="keep-evidence", status=Edition.Status.PUBLISHED)
    answer = paid_answer(edition)
    archive = promotion.export_bundle(edition, reader=True)
    promotion.import_bundle(archive)
    assert AIRun.objects.filter(id=answer.id, response_payload=answer.response_payload).exists()
    assert ReviewDecision.objects.filter(edition=edition).exists()
    assert edition.artifacts.filter(kind=EditionArtifact.Kind.LEXICAL_PROFILE).exists()


def test_explicit_handoff_restores_paid_answers_and_allows_work_without_billing_again(
    tmp_path, settings
):
    settings.MEDIA_ROOT = tmp_path / "media"
    edition = build_edition(slug="working-en", status=Edition.Status.PUBLISHED)
    answer = paid_answer(edition)
    AlignmentJudgment.objects.create(
        identity="known-judgment",
        processor_version="test-v1",
        ai_run=answer,
        groups=[{"primary": [0], "secondary": [0], "certain": True}],
    )
    draft = build_edition(
        slug="working-draft",
        work=edition.work,
        source_edition=edition,
        edition_type=Edition.EditionType.ADAPTATION,
        status=Edition.Status.DRAFT,
    )
    work_slug = edition.work.slug
    reader = promotion.export_bundle(edition, reader=True)
    path = tmp_path / "hand-off.zip"
    call_command("export_working_copy", work_slug, path)
    assert path.stat().st_mode & 0o077 == 0
    with pytest.raises(FileExistsError):
        export_working_copy(work_slug, path)
    with pytest.raises(promotion.PromotionError, match="dedicated working-copy"):
        promotion.import_bundle(path.read_bytes())

    answer.delete()
    wipe(draft)
    wipe(edition)
    # this environment has never asked with the prompt or the model the answer came from
    PromptTemplate.objects.all().delete()
    ModelConfiguration.objects.all().delete()
    promotion.import_bundle(reader)
    copy = Edition.objects.get(slug="working-en")
    assert copy.reader_supplements is not None
    with pytest.raises(ValueError, match="working copy"):
        reader_copy.can_work(copy)

    call_command("import_working_copy", path)
    copy.refresh_from_db()
    reader_copy.can_work(copy)
    assert Edition.objects.get(slug="working-draft").status == Edition.Status.DRAFT
    restored = AIRun.objects.get(idempotency_key="paid-before-handoff")
    assert restored.response_payload == {"response": ["Paid answer"]}
    assert restored.imported_answer and restored.estimated_cost_usd is None
    assert restored.prompt_template.active and restored.model_configuration.enabled
    assert restored.pipeline_run.stage == PipelineRun.Stage.SENTENCES
    assert edition_spend(copy)["calls"] == 0
    assert AlignmentJudgment.objects.get(identity="known-judgment").ai_run_id == restored.id
    assert import_working_copy(path)["answers_imported"] == 0

    promotion.import_bundle(reader)
    copy.refresh_from_db()
    assert copy.reader_supplements is not None
    assert copy.working_copy
    # a production filed under it only reads it; work on its own readings takes it over
    PipelineRun.objects.create(
        edition=copy, stage=PipelineRun.Stage.ADAPT, idempotency_key="read-for-a-level"
    )
    copy.refresh_from_db()
    assert copy.reader_supplements is not None
    PipelineRun.objects.create(
        edition=copy, stage=PipelineRun.Stage.CHAPTER_ANALYSIS, idempotency_key="work-continues"
    )
    copy.refresh_from_db()
    assert copy.reader_supplements is None


def test_an_archive_does_not_put_older_words_over_a_reading_copy_corrected_here(tmp_path, settings):
    settings.MEDIA_ROOT = tmp_path / "media"
    edition = build_edition(slug="cleaned-en", status=Edition.Status.PUBLISHED)
    reader = promotion.export_bundle(edition, reader=True)
    path = tmp_path / "hand-off.zip"
    export_working_copy(edition.work.slug, path)
    wipe(edition)
    promotion.import_bundle(reader)
    copy = Edition.objects.get(slug="cleaned-en")
    block = copy.blocks.order_by("chapter__sequence", "sequence").first()
    archived = block.text
    # the library's copy was corrected after the archive was made
    type(block).objects.filter(pk=block.pk).update(text="Corrected here.")

    with pytest.raises(promotion.PromotionError, match="reads differently here"):
        import_working_copy(path)
    block.refresh_from_db()
    copy.refresh_from_db()
    assert block.text == "Corrected here." and copy.reader_supplements is not None

    import_working_copy(path, replace_text=True)
    block.refresh_from_db()
    assert block.text == archived


def test_active_work_is_held_only_for_the_explicit_handoff(tmp_path):
    edition = build_edition(slug="active-en", status=Edition.Status.PUBLISHED, with_file=False)
    PipelineRun.objects.create(
        edition=edition,
        stage=PipelineRun.Stage.ADAPT,
        status=PipelineRun.Status.RUNNING,
        idempotency_key="work-in-flight",
    )
    assert manifest_of(promotion.export_bundle(edition, reader=True))["bundle_schema_version"] == (
        reader_copy.READER_SCHEMA
    )
    with pytest.raises(promotion.PromotionError, match="queued or running"):
        export_working_copy(edition.work.slug, tmp_path / "hand-off.zip")


def test_reader_vocabulary_keeps_the_selected_words_without_its_pipeline_run(settings):
    from almonium_studio.dictionary.public_vocabulary import lexical_input_hash, public_vocabulary
    from almonium_studio.processing.lexical import LEXICAL_PROCESSOR_VERSION, LEXICAL_SCHEMA_VERSION

    settings.NLP_SPACY_MODELS = {"en": "en_core_web_sm"}
    edition = build_edition(
        slug="reader-words-en", status=Edition.Status.PUBLISHED, with_file=False
    )
    chapter = edition.chapters.get()
    block = chapter.blocks.get(sequence=0)
    runtime = {
        "spacy_model": "en_core_web_sm",
        "spacy_model_version": "test",
        "spacy_pipeline": ["lemmatizer"],
    }
    digest = lexical_input_hash(edition, runtime)
    run = PipelineRun.objects.create(
        edition=edition,
        stage=PipelineRun.Stage.LEXICAL,
        status=PipelineRun.Status.SUCCEEDED,
        idempotency_key="reader-proof",
        input_hash=digest,
        summary={"runtime": runtime},
    )
    EditionArtifact.objects.create(
        edition=edition,
        pipeline_run=run,
        kind=EditionArtifact.Kind.USEFUL_WORDS,
        input_hash=digest,
        processor_version=LEXICAL_PROCESSOR_VERSION,
        schema_version=LEXICAL_SCHEMA_VERSION,
        payload={
            "provenance": runtime,
            "words": [
                {
                    "lemma": "paragraph",
                    "frequency_band": "common",
                    "chapter_occurrences": [
                        {
                            "chapter": chapter.sequence,
                            "block_id": block.block_id,
                            "start": 0,
                            "end": 9,
                            "surface": "Paragraph",
                            "lemma_source": "spacy_model",
                        }
                    ],
                }
            ],
        },
    )
    expected = public_vocabulary(edition, chapter)
    assert expected["status"] == "ready" and len(expected["words"]) == 1

    data = promotion.export_bundle(edition, reader=True)
    wipe(edition)
    promotion.import_bundle(data)
    replica = Edition.objects.get(slug="reader-words-en")
    assert not replica.pipeline_runs.exists()
    assert public_vocabulary(replica, replica.chapters.get()) == expected
