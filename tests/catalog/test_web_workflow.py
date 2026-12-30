from __future__ import annotations

import uuid
from io import StringIO

import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.urls import reverse
from ebooklib import epub
from rest_framework.test import APIClient

from almonium_studio.alignment.tasks import align_edition_to_source
from almonium_studio.catalog.admin import EditionAdminForm, WorkAdminForm
from almonium_studio.catalog.content_hashes import _edition_content_hash, _text_hash
from almonium_studio.catalog.forms import EditionUploadForm
from almonium_studio.catalog.models import (
    AIRun,
    AlignmentGroupReview,
    BlockAlignment,
    Chapter,
    ChapterAlignment,
    ContentBlock,
    ContentBlockRevision,
    Edition,
    ModelConfiguration,
    PipelineRun,
    PromptTemplate,
    QAWarning,
    ReviewDecision,
    Work,
)
from almonium_studio.catalog.tasks import refresh_edition_after_revision, split_edition_sentences
from almonium_studio.extras.glosses import add_manual, review
from almonium_studio.models import (
    BlockType,
    BookArtifact,
    EditionMetadata,
    IngestionWarning,
    SourceMetadata,
)
from almonium_studio.models import (
    ContentBlock as ArtifactBlock,
)
from almonium_studio.publishing.gate import publication_blocker
from almonium_studio.publishing.tasks import publish_edition
from almonium_studio.sources import tasks as sources_tasks
from almonium_studio.sources.intake import persist_artifact
from almonium_studio.sources.tasks import (
    process_book_pipeline,
    process_normalized_edition,
    process_source_edition,
)

pytestmark = pytest.mark.django_db


def epub_bytes(tmp_path) -> bytes:
    path = tmp_path / "upload.epub"
    book = epub.EpubBook()
    book.set_identifier("upload-test")
    book.set_title("Upload Test")
    book.set_language("de")
    book.add_author("Ada Author")
    chapter = epub.EpubHtml(title="One", file_name="one.xhtml", lang="de")
    chapter.content = "<h2>Eins</h2><p>Der erste Abschnitt.</p>"
    book.add_item(chapter)
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav", chapter]
    epub.write_epub(path, book)
    return path.read_bytes()


def test_upload_form_collects_reader_metadata(tmp_path) -> None:
    form = EditionUploadForm(
        data={
            "work_slug": "upload-test",
            "work_title": "Upload Test",
            "author": "Ada Author",
            "original_language": "de",
            "publication_year": 1912,
            "cover_url": "https://example.test/public-domain-cover.jpg",
            "edition_slug": "upload-test-de-orig",
            "edition_title": "Upload Test",
            "language": "de",
            "edition_type": Edition.EditionType.ORIGINAL,
            "cefr_level": Edition.CEFRLevel.B2,
        },
        files={"source_file": SimpleUploadedFile("upload.epub", epub_bytes(tmp_path))},
    )

    assert form.is_valid(), form.errors
    assert form.cleaned_data["publication_year"] == 1912
    assert form.cleaned_data["cefr_level"] == Edition.CEFRLevel.B2


def test_upload_form_rejects_unknown_language_code(tmp_path) -> None:
    form = EditionUploadForm(
        data={
            "work_slug": "upload-test",
            "work_title": "Upload Test",
            "author": "Ada Author",
            "original_language": "zz",
            "publication_year": 1912,
            "edition_slug": "upload-test-en-orig",
            "edition_title": "Upload Test",
            "language": "en",
            "edition_type": Edition.EditionType.ORIGINAL,
            "cefr_level": Edition.CEFRLevel.B2,
        },
        files={"source_file": SimpleUploadedFile("upload.epub", epub_bytes(tmp_path))},
    )

    assert not form.is_valid()
    assert "original_language" in form.errors


def test_language_inputs_are_explicit_select_controls() -> None:
    assert EditionUploadForm.base_fields["language"].widget.__class__.__name__ == "Select"
    assert EditionAdminForm.base_fields["language"].widget.__class__.__name__ == "Select"
    assert WorkAdminForm.base_fields["original_language"].widget.__class__.__name__ == "Select"


def test_upload_form_shows_practical_examples() -> None:
    assert (
        EditionUploadForm.base_fields["work_slug"].widget.attrs["placeholder"]
        == "pride-and-prejudice"
    )
    assert (
        EditionUploadForm.base_fields["edition_slug"].widget.attrs["placeholder"]
        == "pride-and-prejudice-en-original"
    )
    assert "underlying literary work" in EditionUploadForm.base_fields["work_title"].help_text
    assert (
        "specific uploaded text/version" in EditionUploadForm.base_fields["edition_title"].help_text
    )


def test_derived_upload_requires_a_work(tmp_path) -> None:
    form = EditionUploadForm(
        data={
            "work_title": "Upload Test",
            "author": "Ada Author",
            "original_language": "de",
            "publication_year": 1912,
            "edition_slug": "upload-test-en-human",
            "edition_title": "Upload Test",
            "language": "en",
            "edition_type": Edition.EditionType.HUMAN_TRANSLATION,
            "cefr_level": Edition.CEFRLevel.B2,
        },
        files={"source_file": SimpleUploadedFile("upload.epub", epub_bytes(tmp_path))},
    )

    assert not form.is_valid()
    assert "work" in form.errors


def test_derived_upload_joins_the_selected_work_without_a_source_edition(tmp_path) -> None:
    work = Work.objects.create(
        slug="upload-test",
        title="Upload Test",
        author="Ada Author",
        original_language="de",
    )
    source = Edition.objects.create(
        slug="upload-test-de-original",
        work=work,
        title="Upload Test",
        author="Ada Author",
        language="de",
    )
    form = EditionUploadForm(
        data={
            "work_slug": work.slug,
            "work_title": work.title,
            "author": work.author,
            "original_language": "de",
            "publication_year": 1912,
            "edition_slug": "upload-test-en-human",
            "edition_title": "Upload Test",
            "language": "en",
            "edition_type": Edition.EditionType.HUMAN_TRANSLATION,
            "work": str(work.id),
            "cefr_level": Edition.CEFRLevel.B2,
        },
        files={"source_file": SimpleUploadedFile("upload.epub", epub_bytes(tmp_path))},
    )

    assert form.is_valid(), form.errors
    assert form.cleaned_data["work"] == work
    edition = form.save()
    assert edition.work == work
    assert edition.source_edition is None
    assert edition.parallel_role == Edition.ParallelRole.STANDALONE
    assert edition.inferred_alignment_source == source


def test_source_upload_queues_the_complete_pipeline(
    tmp_path, monkeypatch, django_capture_on_commit_callbacks
) -> None:
    queued: list[str] = []
    monkeypatch.setattr(
        "almonium_studio.sources.tasks.process_book_pipeline.delay",
        lambda edition_id: queued.append(edition_id),
    )
    form = EditionUploadForm(
        data={
            "work_slug": "queued-upload",
            "work_title": "Queued Upload",
            "author": "Ada Author",
            "original_language": "de",
            "publication_year": 1912,
            "edition_slug": "queued-upload-de-original",
            "edition_title": "Queued Upload",
            "language": "de",
            "edition_type": Edition.EditionType.ORIGINAL,
            "cefr_level": Edition.CEFRLevel.B2,
        },
        files={"source_file": SimpleUploadedFile("upload.epub", epub_bytes(tmp_path))},
    )

    assert form.is_valid(), form.errors
    with django_capture_on_commit_callbacks(execute=True):
        edition = form.save()

    assert queued == [str(edition.id)]


def test_complete_pipeline_runs_ingestion_before_local_nlp(monkeypatch) -> None:
    stages: list[tuple[str, str]] = []
    for name, stage in (
        ("sources.tasks.process_source_edition", "ingest"),
        ("sources.tasks.detect_edition_metadata", "metadata"),
        ("sources.tasks.process_normalized_edition", "nlp"),
    ):
        monkeypatch.setattr(
            f"almonium_studio.{name}.run",
            lambda edition_id, stage=stage: stages.append((stage, edition_id)),
        )
    edition_id = str(uuid.uuid4())

    process_book_pipeline.run(edition_id)

    assert stages == [("ingest", edition_id), ("metadata", edition_id), ("nlp", edition_id)]


METADATA_TASK = "almonium_studio.catalog.tasks.detect_edition_metadata"


@pytest.fixture
def import_steps(monkeypatch):
    """An import's steps as they ran here ("ran") or were sent to a queue ("sent")."""

    log: list[tuple] = []
    for name in ("process_source_edition", "detect_edition_metadata", "process_normalized_edition"):
        task = getattr(sources_tasks, name)
        monkeypatch.setattr(task, "run", lambda edition_id, name=name: log.append(("ran", name)))
        monkeypatch.setattr(
            task,
            "apply_async",
            lambda args=(), kwargs=None, *, queue, name=name: log.append(
                ("sent", name, kwargs or {}, queue)
            ),
        )
    return log


def _delivered(task, queue: str, *arguments, **keywords):
    """Run a task as a worker does that took it from ``queue``."""

    task.push_request(called_directly=False, delivery_info={"routing_key": queue})
    try:
        return task.run(*arguments, **keywords)
    finally:
        task.pop_request()


@pytest.mark.parametrize(("queue", "target"), [("celery", "plans-local"), ("live", "asks-live")])
def test_an_import_hands_its_metadata_step_to_the_worker_that_holds_the_plan(
    settings, import_steps, queue, target
) -> None:
    # 25 to 27 December 2026: run in place, the step found no plan program in the ordinary
    # workers and failed on every import
    settings.CELERY_TASK_ROUTES = {METADATA_TASK: {"queue": "plans-local"}}

    settings.TEXT_QUEUE = "text"
    _delivered(process_book_pipeline, queue, str(uuid.uuid4()))

    assert import_steps == [
        ("ran", "process_source_edition"),
        ("sent", "detect_edition_metadata", {"then_on": queue}, target),
    ]


@pytest.mark.parametrize(
    ("text_queue", "shelf", "expected"),
    [("text", True, "text"), ("", True, "celery"), ("text", False, "celery")],
)
def test_only_shelf_imports_share_sentence_work_after_metadata(
    settings, import_steps, text_queue, shelf, expected
):
    from almonium_studio.sources.intake import create_source_ingest

    settings.TEXT_QUEUE = text_queue
    settings.CELERY_TASK_ROUTES = {METADATA_TASK: {"queue": "plans-local"}}
    edition, _ = create_source_ingest(
        external_id=uuid.uuid4(),
        download_url="https://www.gutenberg.org/ebooks/11.epub3.images",
        source_kind="gutenberg",
        source_page_url="https://www.gutenberg.org/ebooks/11",
        title="Alice",
        author="Lewis Carroll",
        language="en",
        shelf_only=shelf,
    )
    _delivered(process_book_pipeline, "celery", str(edition.id))
    assert import_steps == [
        ("ran", "process_source_edition"),
        ("sent", "detect_edition_metadata", {"then_on": expected}, "plans-local"),
    ]


def test_an_import_runs_whole_where_the_metadata_step_is_not_sent_elsewhere(
    settings, import_steps
) -> None:
    whole = [
        ("ran", "process_source_edition"),
        ("ran", "detect_edition_metadata"),
        ("ran", "process_normalized_edition"),
    ]
    settings.CELERY_TASK_ROUTES = {}
    _delivered(process_book_pipeline, "celery", "an-edition")
    assert import_steps == whole

    # the worker that takes the step's queue runs it itself
    del import_steps[:]
    settings.CELERY_TASK_ROUTES = {METADATA_TASK: {"queue": "plans"}}
    _delivered(process_book_pipeline, "plans", "an-edition")
    assert import_steps == whole

    # a command that runs the import in place is waiting for all of it
    del import_steps[:]
    settings.CELERY_TASK_ROUTES = {METADATA_TASK: {"queue": "plans-local"}}
    process_book_pipeline.run("an-edition")
    assert import_steps == whole


@pytest.mark.parametrize("fails", [False, True])
def test_the_rest_of_an_import_follows_the_metadata_step_whatever_it_learnt(
    monkeypatch, fails
) -> None:
    sent: list[tuple] = []

    def describe(edition_id, *, rerun):
        if fails:
            raise RuntimeError("no edition of that name")

    monkeypatch.setattr(sources_tasks, "_describe_edition", describe)
    monkeypatch.setattr(
        sources_tasks.process_normalized_edition,
        "apply_async",
        lambda args=(), kwargs=None, *, queue: sent.append((tuple(args), queue)),
    )

    sources_tasks.detect_edition_metadata.run("an-edition", then_on="live")
    assert sent == [(("an-edition",), "live")]

    # asked for by itself (the editor's button), nothing follows
    del sent[:]
    sources_tasks.detect_edition_metadata.run("an-edition", rerun=True)
    assert sent == []


def test_internal_private_import_is_owner_scoped(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("ALMONIUM_STUDIO_PUBLISHER_SECRET", "test-shared-secret")
    owner_id = uuid.uuid4()
    client = APIClient()
    response = client.post(
        "/api/v1/internal/imports/",
        {
            "import_id": str(uuid.uuid4()),
            "owner_id": str(owner_id),
            "owner_label": "private-reader",
            "title": "Private Test",
            "author": "Ada Author",
            "description": "Only this reader can access it.",
            "language": "de",
            "publication_year": 1912,
            "source_file": SimpleUploadedFile("private.epub", epub_bytes(tmp_path)),
        },
        format="multipart",
        HTTP_X_ALMONIUM_STUDIO_SECRET="test-shared-secret",
    )

    assert response.status_code == 202
    edition = Edition.objects.select_related("work").get(id=response.data["id"])
    assert edition.work.visibility == Work.Visibility.PRIVATE
    assert edition.work.owner_id == owner_id
    assert edition.work.owner_label == "private-reader"
    assert edition.work.description == "Only this reader can access it."

    hidden = client.get(
        f"/api/v1/internal/imports/{edition.id}/",
        {"owner_id": str(uuid.uuid4())},
        HTTP_X_ALMONIUM_STUDIO_SECRET="test-shared-secret",
    )
    assert hidden.status_code == 404


def test_a_measurement_the_database_refuses_does_not_fail_the_ingest(
    tmp_path, settings, monkeypatch
) -> None:
    """The shape is recorded inside the ingest's transaction, behind a savepoint of its own."""

    from django.db import IntegrityError

    settings.MEDIA_ROOT = tmp_path / "media"
    work = Work.objects.create(slug="refused-shape", title="Upload Test", author="Ada Author")
    edition = Edition.objects.create(
        slug="refused-shape-de",
        work=work,
        title="Upload Test",
        language="de",
        source_file=SimpleUploadedFile("upload.epub", epub_bytes(tmp_path)),
        status=Edition.Status.QUEUED,
    )

    def refused(edition, artifact, source_hash, run=None):
        # a statement the database refuses, as a column too short or a clashing key would be
        with pytest.raises(IntegrityError):
            Work.objects.create(slug=work.slug, title="The same slug again", author="Nobody")
        raise IntegrityError("the shape could not be kept")

    monkeypatch.setattr("almonium_studio.sources.tasks.record_shape", refused)

    process_source_edition.run(str(edition.id))

    edition.refresh_from_db()
    assert edition.status == Edition.Status.READY
    assert edition.blocks.count() == 2
    assert edition.pipeline_runs.get().status == PipelineRun.Status.SUCCEEDED


def test_epub_task_persists_normalized_content(tmp_path, settings) -> None:
    settings.MEDIA_ROOT = tmp_path / "media"
    work = Work.objects.create(
        slug="upload-test",
        title="Upload Test",
        author="Ada Author",
        original_language="de",
    )
    edition = Edition.objects.create(
        slug="upload-test-de-orig",
        work=work,
        title="Upload Test",
        author="Ada Author",
        language="de",
        source_file=SimpleUploadedFile("upload.epub", epub_bytes(tmp_path)),
        status=Edition.Status.QUEUED,
    )

    process_source_edition.run(str(edition.id))

    edition.refresh_from_db()
    assert edition.status == Edition.Status.READY
    assert edition.source_sha256
    assert edition.chapters.count() == 1
    assert list(edition.blocks.values_list("text", flat=True)) == ["Eins", "Der erste Abschnitt."]
    assert edition.pipeline_runs.get().status == PipelineRun.Status.SUCCEEDED
    # every real ingest is measured like a shake-down book and the verdict kept with the source
    from almonium_studio.catalog.models import SourceShape

    shape = SourceShape.objects.get(source_url=f"upload:{edition.source_sha256}")
    # a twenty-character book is one short chapter: suspect by shape, and only a note for it
    assert shape.verdict == "suspect" and shape.source_kind == "upload"
    assert shape.metrics["chapters"] == 1 and "+cut-" in shape.processor_version
    note = edition.warnings.get(code="source_shape")
    assert note.severity == "info"
    assert note.message.startswith("Shape suspect: 1 body chapter(s) of 1; 1 of 1 body chapters")


def test_tei_task_persists_normalized_content(tmp_path, settings) -> None:
    settings.MEDIA_ROOT = tmp_path / "media"
    work = Work.objects.create(
        slug="tei-upload-test",
        title="TEI Upload Test",
        author="Ada Author",
        original_language="en",
    )
    source = b"""<TEI xmlns="http://www.tei-c.org/ns/1.0" xml:lang="en">
      <teiHeader><fileDesc><titleStmt><title>TEI Upload Test</title><author>Ada Author</author>
      </titleStmt><publicationStmt><p/></publicationStmt><sourceDesc><p/></sourceDesc></fileDesc>
      </teiHeader><text><body><div type="chapter"><head>One</head><p>First paragraph.</p>
      </div></body></text></TEI>"""
    edition = Edition.objects.create(
        slug="tei-upload-test-en-orig",
        work=work,
        title="TEI Upload Test",
        author="Ada Author",
        language="en",
        source_file=SimpleUploadedFile("upload.xml", source),
        status=Edition.Status.QUEUED,
    )

    process_source_edition.run(str(edition.id))

    edition.refresh_from_db()
    assert edition.status == Edition.Status.READY
    assert list(edition.blocks.values_list("text", flat=True)) == ["One", "First paragraph."]
    assert edition.pipeline_runs.get().summary["source_format"] == "tei"


def test_informational_import_notice_does_not_require_review() -> None:
    work = Work.objects.create(
        slug="notice-work",
        title="Notice Work",
        author="Ada Author",
        original_language="en",
    )
    edition = Edition.objects.create(
        slug="notice-work-en-orig",
        work=work,
        title="Notice Work",
        author="Ada Author",
        language="en",
        status=Edition.Status.PROCESSING,
    )
    run = PipelineRun.objects.create(
        edition=edition,
        stage=PipelineRun.Stage.INGEST,
        processor_version="test",
        input_hash="a" * 64,
        idempotency_key="notice-work",
    )
    artifact = BookArtifact(
        processor_version="test",
        edition=EditionMetadata(
            edition_slug=edition.slug,
            work_slug=work.slug,
            title=edition.title,
            author=edition.author,
            language="en",
            source=SourceMetadata(format="tei", path="notice.xml", sha256="a" * 64),
        ),
        blocks=[
            ArtifactBlock(
                edition_slug=edition.slug,
                block_id="c1.p1",
                chapter=1,
                seq=1,
                type=BlockType.PARAGRAPH,
                text="Kept text.",
            )
        ],
        warnings=[
            IngestionWarning(
                code="empty_block_skipped",
                message="Skipped empty paragraph element",
            )
        ],
    )

    persist_artifact(edition, artifact, run)

    edition.refresh_from_db()
    warning = edition.warnings.get()
    assert edition.status == Edition.Status.READY
    assert warning.severity == QAWarning.Severity.INFO


def test_staff_can_complete_review_from_the_edition_page(client) -> None:
    staff = get_user_model().objects.create_user(username="reviewer", password="safe-test-password")
    staff.is_staff = True
    staff.save(update_fields=["is_staff"])
    work = Work.objects.create(
        slug="review-work",
        title="Review Work",
        author="Ada Author",
        original_language="en",
    )
    edition = Edition.objects.create(
        slug="review-work-en-orig",
        work=work,
        title="Review Work",
        author="Ada Author",
        language="en",
        source_sha256="b" * 64,
        status=Edition.Status.REVIEW,
    )
    QAWarning.objects.create(
        edition=edition,
        code="image_without_source",
        severity=QAWarning.Severity.WARNING,
        message="Skipped image without a src attribute",
    )
    client.force_login(staff)

    page = client.get(reverse("catalog:edition-detail", args=[edition.id]))
    assert page.status_code == 200
    assert "Resolve the 1 remaining review item" in page.content.decode()
    blocked_response = client.post(
        reverse("catalog:complete-edition-review", args=[edition.id]),
        {"notes": "The missing image is decorative."},
    )
    edition.refresh_from_db()
    assert blocked_response.status_code == 302
    assert edition.status == Edition.Status.REVIEW

    client.post(reverse("catalog:resolve-warning", args=[edition.id, edition.warnings.get().id]))
    response = client.post(
        reverse("catalog:complete-edition-review", args=[edition.id]),
        {"notes": "The missing image is decorative."},
    )

    assert response.status_code == 302
    edition.refresh_from_db()
    decision = ReviewDecision.objects.get(edition=edition)
    assert edition.status == Edition.Status.READY
    assert decision.reviewer == staff
    assert decision.source_sha256 == "b" * 64
    assert decision.actionable_warning_count == 1
    assert decision.notes == "The missing image is decorative."


def test_edition_detail_collapses_long_sections_and_limits_processing_history(client) -> None:
    staff = get_user_model().objects.create_user(
        username="detail-page-editor", password="safe-test-password"
    )
    staff.is_staff = True
    staff.save(update_fields=["is_staff"])
    work = Work.objects.create(
        slug="detail-page-work",
        title="Detail Page Work",
        author="Ada Author",
        original_language="en",
    )
    edition = Edition.objects.create(
        slug="detail-page-work-en-orig",
        work=work,
        title=work.title,
        author=work.author,
        language="en",
        source_sha256="e" * 64,
        status=Edition.Status.REVIEW,
    )
    chapter = Chapter.objects.create(edition=edition, sequence=1)
    ContentBlock.objects.create(
        edition=edition,
        chapter=chapter,
        block_id="c1.p1",
        sequence=1,
        block_type=ContentBlock.BlockType.PARAGRAPH,
        text="A normalized paragraph.",
    )
    QAWarning.objects.create(
        edition=edition,
        code="source_issue",
        severity=QAWarning.Severity.WARNING,
        message="Inspect this source issue.",
    )
    runs = [
        PipelineRun.objects.create(
            edition=edition,
            stage=PipelineRun.Stage.INGEST,
            status=PipelineRun.Status.SUCCEEDED,
            processor_version="test",
            input_hash=f"{sequence + 1:064d}",
            idempotency_key=f"detail-page-run-{sequence}",
        )
        for sequence in range(5)
    ]
    configuration = ModelConfiguration.objects.create(
        name="detail-page-model", provider="openai", model="luna", purpose="chapter_analysis"
    )
    template = PromptTemplate.objects.create(
        name="detail-page-prompt",
        version=1,
        purpose="chapter_analysis",
        system_prompt="s",
        user_template="u",
    )
    for cost, input_tokens, output_tokens in (("0.0125", 4000, 1100), ("0.0100", 3500, 900)):
        AIRun.objects.create(
            edition=edition,
            pipeline_run=runs[-1],
            model_configuration=configuration,
            prompt_template=template,
            status=AIRun.Status.SUCCEEDED,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            estimated_cost_usd=cost,
        )

    client.force_login(staff)
    response = client.get(reverse("catalog:edition-detail", args=[edition.id]))
    content = response.content.decode()

    assert response.status_code == 200
    assert 'class="panel collapsible-panel review-items" id="review-items" open>' in content
    assert 'class="panel collapsible-panel processing-history" id="processing-history">' in content
    assert "Content preview" not in content  # the reader link covers it
    assert "5 runs" in content
    assert "Show 2 older runs" in content
    main = content.split('<div class="edition-main')[1]
    assert main.index("Review items") < main.index("Reading difficulty")
    assert main.index("Reading difficulty") < main.index("Processing history")
    assert main.index("Processing history") < main.index("Remove this book")
    assert "next-step-resolve" in content
    assert "Resolve the 1 remaining review item, then approve." in content
    assert "run-bar" not in content
    assert "2 AI calls · $0.02 · 7 500 in / 2 000 out" in content
    assert content.count('class="run-note run-spend"') == 1

    PipelineRun.objects.create(
        edition=edition,
        stage=PipelineRun.Stage.CHAPTER_ANALYSIS,
        status=PipelineRun.Status.RUNNING,
        progress=40,
        processor_version="test",
        input_hash="7" * 64,
        idempotency_key="detail-page-run-active",
    )
    content = client.get(reverse("catalog:edition-detail", args=[edition.id])).content.decode()

    # A running job takes over the next-step card with its stage and progress.
    assert "next-step-running" in content
    assert "Chapter analysis is running; this page follows it." in content
    assert '<span class="run-bar"><span style="width:40%"></span></span>' in content


def alignment_review_records() -> tuple:
    work = Work.objects.create(
        slug="alignment-review-work",
        title="Alignment Review Work",
        author="Ada Author",
        original_language="en",
    )
    source = Edition.objects.create(
        slug="alignment-review-work-en",
        work=work,
        title="Alignment Review Work",
        author="Ada Author",
        language="en",
        source_sha256="1" * 64,
        status=Edition.Status.READY,
    )
    target = Edition.objects.create(
        slug="alignment-review-work-fr",
        work=work,
        title="Œuvre à réviser",
        author="Ada Author",
        language="fr",
        edition_type=Edition.EditionType.HUMAN_TRANSLATION,
        source_sha256="2" * 64,
        status=Edition.Status.REVIEW,
    )
    source_chapter = Chapter.objects.create(edition=source, sequence=1, title="One")
    target_chapter = Chapter.objects.create(edition=target, sequence=1, title="Un")
    source_blocks = [
        ContentBlock.objects.create(
            edition=source,
            chapter=source_chapter,
            block_id=f"c1.p{sequence}",
            sequence=sequence,
            block_type=ContentBlock.BlockType.PARAGRAPH,
            text=text,
        )
        for sequence, text in enumerate(("First source.", "Second source."), start=1)
    ]
    target_blocks = [
        ContentBlock.objects.create(
            edition=target,
            chapter=target_chapter,
            block_id=f"c1.p{sequence}",
            sequence=sequence,
            block_type=ContentBlock.BlockType.PARAGRAPH,
            text=text,
            sentences=[{"id": f"c1.p{sequence}.s1", "start": 0, "end": len(text)}],
        )
        for sequence, text in enumerate(("Première cible.", "Deuxième cible."), start=1)
    ]
    group_id = uuid.uuid4()
    BlockAlignment.objects.create(
        source_edition=source,
        target_edition=target,
        source_block=source_blocks[0],
        target_block=target_blocks[0],
        group_id=group_id,
        confidence=0.61,
        strategy="multilingual-embedding-monotonic-v2",
    )
    warning = QAWarning.objects.create(
        edition=target,
        block=target_blocks[0],
        code="alignment_low_confidence",
        severity=QAWarning.Severity.WARNING,
        message="Review this alignment group.",
    )
    return target, source_blocks, target_blocks, group_id, warning


def test_alignment_review_shows_pairs_gaps_and_accepts_group(client) -> None:
    target, _, _, group_id, warning = alignment_review_records()
    staff = get_user_model().objects.create_user(username="aligner", password="safe-password")
    staff.is_staff = True
    staff.save(update_fields=["is_staff"])
    client.force_login(staff)

    page = client.get(reverse("catalog:alignment-review", args=[target.id]))

    content = page.content.decode()
    assert page.status_code == 200
    assert "First source." in content
    assert "Première cible." in content
    assert "Second source." in content
    assert "Deuxième cible." in content
    assert "61%" in content
    assert "Unmatched blocks" in content
    assert "Translate manually" in content

    response = client.post(
        reverse("catalog:accept-alignment-group", args=[target.id, group_id]),
        {"chapter": "1", "notes": "Meaning and paragraph boundaries match."},
    )

    assert response.status_code == 302
    warning.refresh_from_db()
    review = AlignmentGroupReview.objects.get(target_edition=target, group_id=group_id)
    assert warning.resolved_by == staff
    assert review.decision == AlignmentGroupReview.Decision.ACCEPTED
    assert review.notes == "Meaning and paragraph boundaries match."


def test_alignment_review_can_manually_translate_a_source_gap(
    client, monkeypatch, django_capture_on_commit_callbacks
) -> None:
    target, source_blocks, target_blocks, _, _ = alignment_review_records()
    target.word_count = 4
    target.save(update_fields=["word_count"])
    staff = get_user_model().objects.create_user(
        username="gap-translator", password="safe-password"
    )
    staff.is_staff = True
    staff.save(update_fields=["is_staff"])
    queued: list[str] = []
    monkeypatch.setattr(
        "almonium_studio.catalog.tasks.split_edition_sentences.delay",
        lambda edition_id: queued.append(edition_id),
    )
    client.force_login(staff)

    with django_capture_on_commit_callbacks(execute=True):
        response = client.post(
            reverse(
                "catalog:translate-alignment-gap",
                args=[target.id, source_blocks[1].id],
            ),
            {
                "chapter": "1",
                "text": "Deuxième source traduite.",
                "notes": "Filled the missing paragraph.",
            },
        )

    assert response.status_code == 302
    translated = target.blocks.get(source_ref=f"manual-translation:{source_blocks[1].id}")
    assert translated.text == "Deuxième source traduite."
    assert translated.sequence == 2
    target_blocks[1].refresh_from_db()
    assert target_blocks[1].sequence == 3
    assert translated.block_type == source_blocks[1].block_type
    alignment = BlockAlignment.objects.get(
        target_edition=target,
        source_block=source_blocks[1],
    )
    assert alignment.target_block == translated
    assert alignment.strategy == "human-translation-v1"
    review = AlignmentGroupReview.objects.get(target_edition=target, group_id=alignment.group_id)
    assert review.reviewer == staff
    assert review.notes == "Filled the missing paragraph."
    target.refresh_from_db()
    assert target.word_count == 7
    assert queued == [str(target.id)]

    page = client.get(reverse("catalog:alignment-review", args=[target.id]))
    assert source_blocks[1] not in page.context["unmatched_source"]
    assert translated not in page.context["unmatched_target"]


def test_manual_gap_translation_rejects_an_already_aligned_source(client) -> None:
    target, source_blocks, _, _, _ = alignment_review_records()
    staff = get_user_model().objects.create_user(
        username="gap-race-reviewer", password="safe-password"
    )
    staff.is_staff = True
    staff.save(update_fields=["is_staff"])
    client.force_login(staff)

    response = client.post(
        reverse(
            "catalog:translate-alignment-gap",
            args=[target.id, source_blocks[0].id],
        ),
        {"chapter": "1", "text": "Duplicate translation."},
        follow=True,
    )

    assert response.status_code == 200
    assert "already aligned" in response.content.decode()
    assert not target.blocks.filter(text="Duplicate translation.").exists()


def test_alignment_review_can_accept_a_chapter(client) -> None:
    target, _, _, group_id, warning = alignment_review_records()
    staff = get_user_model().objects.create_user(
        username="chapter-reviewer", password="safe-password"
    )
    staff.is_staff = True
    staff.save(update_fields=["is_staff"])
    client.force_login(staff)

    response = client.post(
        reverse("catalog:accept-alignment-chapter", args=[target.id]),
        {"chapter": "1", "notes": "Compared every visible group in this chapter."},
    )

    assert response.status_code == 302
    warning.refresh_from_db()
    review = AlignmentGroupReview.objects.get(target_edition=target, group_id=group_id)
    assert warning.resolved_at is not None
    assert review.reviewer == staff
    assert review.notes == "Compared every visible group in this chapter."


def test_alignment_review_explains_status_filters_issues_and_bulk_confirms_ai(client) -> None:
    target, source_blocks, target_blocks, group_id, _ = alignment_review_records()
    Chapter.objects.create(edition=target, sequence=2, title="Deux")
    AlignmentGroupReview.objects.create(
        target_edition=target,
        group_id=group_id,
        decision=AlignmentGroupReview.Decision.AI_ACCEPTED,
        source_block_ids=[str(source_blocks[0].id)],
        target_block_ids=[str(target_blocks[0].id)],
        notes="gpt-test: safe semantic match",
    )
    staff = get_user_model().objects.create_user(username="bulk-reviewer", password="safe-password")
    staff.is_staff = True
    staff.save(update_fields=["is_staff"])
    client.force_login(staff)

    page = client.get(
        reverse("catalog:alignment-review", args=[target.id]),
        {"filter": "issues", "chapter": 2},
    )

    content = page.content.decode()
    assert page.context["chapter"] == 1
    assert page.context["chapter_numbers"] == [1]
    assert "How this review works" in content
    assert "The numbered buttons are the 2 chapters" in content
    assert "Confirm all 1 AI-approved groups" in content

    response = client.post(
        reverse("catalog:confirm-ai-safe-alignments", args=[target.id]),
        {"chapter": "1", "filter": "issues"},
    )

    assert response.status_code == 302
    assert response.url.endswith("?chapter=1&filter=issues")
    review = AlignmentGroupReview.objects.get(target_edition=target, group_id=group_id)
    assert review.decision == AlignmentGroupReview.Decision.ACCEPTED
    assert review.reviewer == staff
    assert "Bulk-confirmed" in review.notes


def test_merged_chapter_coverage_does_not_report_cross_chapter_pair_as_gap(client) -> None:
    target, source_blocks, _, _, _ = alignment_review_records()
    source_chapter = source_blocks[0].chapter
    first_target_chapter = target.chapters.get(sequence=1)
    second_target_chapter = Chapter.objects.create(edition=target, sequence=2, title="Deux")
    second_target_block = ContentBlock.objects.create(
        edition=target,
        chapter=second_target_chapter,
        block_id="c2.p1",
        sequence=1,
        block_type=ContentBlock.BlockType.PARAGRAPH,
        text="Suite française.",
    )
    mapping_group_id = uuid.uuid4()
    ChapterAlignment.objects.bulk_create(
        [
            ChapterAlignment(
                source_edition=target.inferred_alignment_source,
                target_edition=target,
                source_chapter=source_chapter,
                target_chapter=target_chapter,
                group_id=mapping_group_id,
                confidence=0.9,
                strategy="test",
            )
            for target_chapter in (first_target_chapter, second_target_chapter)
        ]
    )
    BlockAlignment.objects.create(
        source_edition=target.inferred_alignment_source,
        target_edition=target,
        source_block=source_blocks[1],
        target_block=second_target_block,
        confidence=0.9,
        strategy="test",
    )
    staff = get_user_model().objects.create_user(
        username="merged-reviewer", password="safe-password"
    )
    staff.is_staff = True
    staff.save(update_fields=["is_staff"])
    client.force_login(staff)

    page = client.get(
        reverse("catalog:alignment-review", args=[target.id]),
        {"chapter": 2},
    )

    assert page.context["unmatched_source"] == []


def test_alignment_review_can_replace_groups_with_manual_pairing(client) -> None:
    target, source_blocks, target_blocks, _, _ = alignment_review_records()
    BlockAlignment.objects.create(
        source_edition=target.inferred_alignment_source,
        target_edition=target,
        source_block=source_blocks[1],
        target_block=target_blocks[1],
        group_id=uuid.uuid4(),
        confidence=0.8,
        strategy="multilingual-embedding-monotonic-v2",
    )
    staff = get_user_model().objects.create_user(username="repairer", password="safe-password")
    staff.is_staff = True
    staff.save(update_fields=["is_staff"])
    client.force_login(staff)

    response = client.post(
        reverse("catalog:repair-alignment", args=[target.id]),
        {
            "chapter": "1",
            "source_blocks": [str(block.id) for block in source_blocks],
            "target_blocks": [str(target_blocks[0].id)],
            "notes": "Two source paragraphs map to one French paragraph.",
        },
    )

    assert response.status_code == 302
    alignments = list(BlockAlignment.objects.filter(target_edition=target))
    assert len(alignments) == 2
    assert {alignment.source_block for alignment in alignments} == set(source_blocks)
    assert {alignment.target_block for alignment in alignments} == {target_blocks[0]}
    assert {alignment.strategy for alignment in alignments} == {"human-reviewed-v1"}
    review = AlignmentGroupReview.objects.get(target_edition=target)
    assert review.decision == AlignmentGroupReview.Decision.REPAIRED


def test_alignment_review_edits_target_text_with_audit(
    client, monkeypatch, django_capture_on_commit_callbacks
) -> None:
    target, _, target_blocks, _, _ = alignment_review_records()
    target.word_count = 4
    target.save(update_fields=["word_count"])
    staff = get_user_model().objects.create_user(username="editor", password="safe-password")
    staff.is_staff = True
    staff.save(update_fields=["is_staff"])
    queued: list[str] = []
    monkeypatch.setattr(
        "almonium_studio.jobs.waiting.once",
        lambda name, args, seconds: queued.append(*args),
    )
    client.force_login(staff)

    with django_capture_on_commit_callbacks(execute=True):
        response = client.post(
            reverse("catalog:edit-alignment-target", args=[target.id, target_blocks[0].id]),
            {
                "chapter": "1",
                "text": "Première cible corrigée.",
                "notes": "Corrected the translation punctuation.",
            },
        )

    assert response.status_code == 302
    target_blocks[0].refresh_from_db()
    target.refresh_from_db()
    revision = ContentBlockRevision.objects.get(edition=target)
    assert target_blocks[0].text == "Première cible corrigée."
    assert target_blocks[0].sentences == []
    assert revision.previous_text == "Première cible."
    assert revision.revised_text == "Première cible corrigée."
    assert revision.editor == staff
    assert target.word_count == 5
    assert queued == [str(target.id)]


def reader_records() -> tuple:
    """A generated parallel edition: no alignment rows, so no alignment queue."""

    work = Work.objects.create(
        slug="reader-work",
        title="Reader Work",
        author="Mary Author",
        original_language="en",
    )
    source = Edition.objects.create(
        slug="reader-work-en",
        work=work,
        title="Reader Work",
        author="Mary Author",
        language="en",
        source_sha256="3" * 64,
        parallel_role=Edition.ParallelRole.CANONICAL,
        status=Edition.Status.READY,
    )
    edition = Edition.objects.create(
        slug="reader-work-uk",
        work=work,
        source_edition=source,
        title="Reader Work",
        author="Mary Author",
        language="uk",
        edition_type=Edition.EditionType.MACHINE_TRANSLATION,
        parallel_role=Edition.ParallelRole.PARALLEL,
        source_sha256="4" * 64,
        status=Edition.Status.READY,
        word_count=6,
    )
    blocks = []
    for chapter_sequence, texts in ((1, ("Перший блок.",)), (11, ("Заголовок", "Тоєї ночі."))):
        chapter = Chapter.objects.create(
            edition=edition, sequence=chapter_sequence, title=f"Розділ {chapter_sequence}"
        )
        for sequence, text in enumerate(texts, start=1):
            blocks.append(
                ContentBlock.objects.create(
                    edition=edition,
                    chapter=chapter,
                    block_id=f"c{chapter_sequence}.p{sequence}",
                    sequence=sequence,
                    block_type=ContentBlock.BlockType.PARAGRAPH,
                    text=text,
                    sentences=[{"id": f"c{chapter_sequence}.p{sequence}.s1"}],
                )
            )
    return edition, blocks


def reader_staff(client, username: str):
    staff = get_user_model().objects.create_user(username=username, password="safe-password")
    staff.is_staff = True
    staff.save(update_fields=["is_staff"])
    client.force_login(staff)
    return staff


def test_reader_serves_a_chapter_of_an_edition_without_alignment(client) -> None:
    edition, blocks = reader_records()
    reader_staff(client, "reader")

    assert not BlockAlignment.objects.filter(target_edition=edition).exists()

    page = client.get(reverse("catalog:edition-reader", args=[edition.id]), {"chapter": 11})

    content = page.content.decode()
    assert page.status_code == 200
    assert page.context["chapter"] == 11
    assert page.context["blocks"] == blocks[1:]
    assert "Тоєї ночі." in content
    assert "Перший блок." not in content
    assert reverse("catalog:edit-block-text", args=[edition.id, blocks[2].id]) in content


def test_reader_defaults_to_the_first_chapter_and_ignores_an_unknown_one(client) -> None:
    edition, blocks = reader_records()
    reader_staff(client, "reader-default")

    for query in ({}, {"chapter": "404"}, {"chapter": "not-a-number"}):
        page = client.get(reverse("catalog:edition-reader", args=[edition.id]), query)
        assert page.context["chapter"] == 1
        assert page.context["blocks"] == blocks[:1]


def test_reader_finds_a_block_by_id_or_phrase_across_chapters(client) -> None:
    edition, blocks = reader_records()
    reader_staff(client, "reader-search")

    by_id = client.get(reverse("catalog:edition-reader", args=[edition.id]), {"q": "c11.p2"})
    assert by_id.context["blocks"] == [blocks[2]]
    assert by_id.context["match_count"] == 1

    by_phrase = client.get(reverse("catalog:edition-reader", args=[edition.id]), {"q": "Тоєї"})
    assert by_phrase.context["blocks"] == [blocks[2]]


def test_reader_corrects_a_block_with_audit_and_refresh(
    client, monkeypatch, django_capture_on_commit_callbacks
) -> None:
    edition, blocks = reader_records()
    block = blocks[2]
    staff = reader_staff(client, "reader-editor")
    queued: list[str] = []
    monkeypatch.setattr(
        "almonium_studio.jobs.waiting.once",
        lambda name, args, seconds: queued.append(*args),
    )

    with django_capture_on_commit_callbacks(execute=True):
        response = client.post(
            reverse("catalog:edit-block-text", args=[edition.id, block.id]),
            {"chapter": "11", "text": "Тієї ночі.", "notes": "Fixed a typo."},
        )

    block.refresh_from_db()
    edition.refresh_from_db()
    revision = ContentBlockRevision.objects.get(edition=edition, block=block)
    assert response.status_code == 302
    assert f"#block-{block.id}" in response["Location"]
    assert block.text == "Тієї ночі."
    assert block.sentences == []
    assert revision.previous_text == "Тоєї ночі."
    assert revision.editor == staff
    assert revision.notes == "Fixed a typo."
    assert edition.word_count == 5  # recomputed from the stale 6 stored on the fixture
    assert queued == [str(edition.id)]


def test_reader_removes_a_block_and_returns_to_its_chapter(
    client, monkeypatch, django_capture_on_commit_callbacks
) -> None:
    edition, blocks = reader_records()
    block = blocks[2]
    reader_staff(client, "reader-remover")
    queued: list[str] = []
    monkeypatch.setattr(
        "almonium_studio.jobs.waiting.once",
        lambda name, args, seconds: queued.append(*args),
    )
    page = client.get(
        reverse("catalog:edition-reader", args=[edition.id]), {"chapter": "11"}
    ).content.decode()
    assert reverse("catalog:remove-block", args=[edition.id, block.id]) in page

    with django_capture_on_commit_callbacks(execute=True):
        response = client.post(
            reverse("catalog:remove-block", args=[edition.id, block.id]),
            {"chapter": "11", "notes": "Printer's colophon."},
        )

    assert response.status_code == 302
    assert response["Location"].endswith("?chapter=11")
    assert not ContentBlock.objects.filter(id=block.id).exists()
    # The chapter keeps its heading, so it stays.
    assert edition.chapters.filter(sequence=11).exists()
    revision = ContentBlockRevision.objects.get(edition=edition, stable_block_id=block.block_id)
    assert revision.previous_text == "Тоєї ночі."
    assert revision.revised_text == ""
    assert queued == [str(edition.id)]


def test_reader_rejects_a_block_from_another_edition(client) -> None:
    edition, _ = reader_records()
    reader_staff(client, "reader-guard")
    foreign_block = ContentBlock.objects.create(
        edition=edition.source_edition,
        chapter=Chapter.objects.create(edition=edition.source_edition, sequence=1, title="One"),
        block_id="c1.p1",
        sequence=1,
        block_type=ContentBlock.BlockType.PARAGRAPH,
        text="That night.",
    )

    response = client.post(
        reverse("catalog:edit-block-text", args=[edition.id, foreign_block.id]),
        {"chapter": "1", "text": "Changed.", "notes": "Should not apply."},
    )

    foreign_block.refresh_from_db()
    assert response.status_code == 302
    assert foreign_block.text == "That night."
    assert not ContentBlockRevision.objects.exists()


def test_edition_detail_links_to_the_reader(client) -> None:
    edition, _ = reader_records()
    reader_staff(client, "reader-link")

    page = client.get(reverse("catalog:edition-detail", args=[edition.id]))

    assert reverse("catalog:edition-reader", args=[edition.id]) in page.content.decode()


def parallel_records() -> tuple:
    """A canonical edition and the parallel edition generated from it.

    Chapter 1 deliberately carries one of every pairing outcome so the reader is
    exercised against defects and not only against a clean book.
    """

    work = Work.objects.create(
        slug="parallel-work",
        title="Parallel Work",
        author="Mary Author",
        original_language="en",
    )
    canonical = Edition.objects.create(
        slug="parallel-work-en",
        work=work,
        title="Parallel Work",
        author="Mary Author",
        language="en",
        source_sha256="5" * 64,
        parallel_role=Edition.ParallelRole.CANONICAL,
        status=Edition.Status.READY,
    )
    parallel = Edition.objects.create(
        slug="parallel-work-uk",
        work=work,
        source_edition=canonical,
        title="Parallel Work",
        author="Mary Author",
        language="uk",
        edition_type=Edition.EditionType.MACHINE_TRANSLATION,
        parallel_role=Edition.ParallelRole.PARALLEL,
        source_sha256="6" * 64,
        status=Edition.Status.READY,
    )
    groups = {name: uuid.uuid4() for name in ("a", "b", "c", "orphan")}

    def seed(edition, specs):
        chapter = Chapter.objects.create(edition=edition, sequence=1, title="One")
        return [
            ContentBlock.objects.create(
                edition=edition,
                chapter=chapter,
                block_id=f"c1.p{sequence}",
                sequence=sequence,
                block_type=ContentBlock.BlockType.PARAGRAPH,
                text=text_value,
                align_group=group,
            )
            for sequence, (text_value, group) in enumerate(specs, start=1)
        ]

    source_blocks = seed(
        canonical,
        [
            ("First block.", groups["a"]),
            ("Second block.", groups["b"]),
            ("Third block.", groups["c"]),
        ],
    )
    target_blocks = seed(
        parallel,
        [
            ("Перший блок.", groups["a"]),
            ("Другий блок.", None),
            ("Зайвий блок.", groups["orphan"]),
        ],
    )
    return canonical, parallel, source_blocks, target_blocks


def test_parallel_reader_pairs_blocks_through_the_inherited_group(client) -> None:
    canonical, parallel, source_blocks, target_blocks = parallel_records()
    reader_staff(client, "parallel-reader")

    page = client.get(
        reverse("catalog:edition-reader", args=[parallel.id]),
        {"chapter": 1, "parallel": str(canonical.id)},
    )

    rows = page.context["rows"]
    assert page.context["parallel_edition"] == canonical
    assert [row["status"] for row in rows] == [
        "paired",
        "ungrouped",
        "missing",
        "extra",
        "extra",
    ]
    assert rows[0]["counterparts"] == [source_blocks[0]]
    assert rows[1]["block"] == target_blocks[1]
    assert rows[1]["counterparts"] == []
    assert rows[2]["block"] == target_blocks[2]
    assert [row["counterparts"] for row in rows[3:]] == [[source_blocks[1]], [source_blocks[2]]]
    assert [row["block"] for row in rows[3:]] == [None, None]
    assert page.context["gap_count"] == 4

    content = page.content.decode()
    assert "First block." in content and "Перший блок." in content
    assert "Missing in EN" in content and "Extra in EN" in content and "No group" in content
    # A compare option with no assessed level names only language and type.
    assert ">EN Original</option>" in content
    assert "4 unpaired rows" in content
    assert "side-level" not in content


def test_parallel_reader_labels_each_column_with_its_cefr_level(client) -> None:
    canonical, parallel, _, _ = parallel_records()
    parallel.cefr_level = Edition.CEFRLevel.B1
    parallel.save(update_fields=["cefr_level"])
    reader_staff(client, "parallel-reader-level")

    content = client.get(
        reverse("catalog:edition-reader", args=[parallel.id]),
        {"chapter": 1, "parallel": str(canonical.id)},
    ).content.decode()

    assert '<code>UK</code><span class="side-level">B1</span>' in content
    assert "<code>EN</code><span>Original</span>" in content


def test_parallel_reader_shows_word_changes_for_a_same_language_companion(client) -> None:
    canonical, parallel, source_blocks, _ = parallel_records()
    # A same-language adaptation whose first block rewrites one word.
    adaptation = Edition.objects.create(
        slug="parallel-work-b2",
        work=canonical.work,
        source_edition=canonical,
        title="Parallel Work",
        language="en",
        cefr_level=Edition.CEFRLevel.B2,
        edition_type=Edition.EditionType.ADAPTATION,
        parallel_role=Edition.ParallelRole.PARALLEL,
        source_sha256="7" * 64,
        status=Edition.Status.REVIEW,
    )
    chapter = Chapter.objects.create(edition=adaptation, sequence=1, title="One")
    texts = ["First piece.", "Second block.", "Third block."]
    for block, text in zip(source_blocks, texts, strict=True):
        ContentBlock.objects.create(
            edition=adaptation,
            chapter=chapter,
            block_id=block.block_id,
            sequence=block.sequence,
            block_type=block.block_type,
            text=text,
            align_group=block.align_group,
        )
    reader_staff(client, "parallel-reader-diff")
    url = reverse("catalog:edition-reader", args=[adaptation.id])

    # Beside a level adaptation, changes start off; the switch turns them on.
    plain = client.get(
        url, {"chapter": 1, "parallel": str(canonical.id), "diff": "0"}
    ).content.decode()
    assert 'aria-checked="false"' in plain
    assert f'&parallel={canonical.id}&diff=1">Changes' in plain
    assert "<ins>" not in plain and "<del>" not in plain
    default = client.get(url, {"chapter": 1, "parallel": str(canonical.id)}).content.decode()
    assert 'aria-checked="false"' in default and "<ins>" not in default

    shown = client.get(
        url, {"chapter": 1, "parallel": str(canonical.id), "diff": "1"}
    ).content.decode()
    assert 'aria-checked="true"' in shown
    assert "1 of 3 rows differs" in shown
    assert '<span class="side-level">B2</span>' in shown
    assert "First <ins>piece</ins>." in shown
    assert "First <del>block</del>." in shown
    # One marked word per column; unchanged rows stay plain.
    assert shown.count("<ins>") == 1 and shown.count("<del>") == 1
    # The chapter picker, search and edit forms keep the toggle on.
    assert '<input type="hidden" name="diff" value="1">' in shown

    # A different-language companion never offers word changes.
    other = client.get(
        url, {"chapter": 1, "parallel": str(parallel.id), "diff": "1"}
    ).content.decode()
    assert "toolbar-toggle" not in other and "<ins>" not in other
    # Rows carry id, language and level; the edition type sits once in the column header.
    assert 'class="reader-columns-head"' in other
    assert other.count(f"{parallel.get_edition_type_display()}</span>") == 1
    assert "Every block pairs one to one" not in other or 'class="muted">Every block' in other
    # Edit is in place and cannot save an untouched text; provenance shows only what is known.
    assert "data-editor-save>Save correction" in other and "disabled data-editor-save" in other
    assert "No recorded edits" not in other and "Not recorded" not in other
    assert "data-provenance-toggle>Provenance" in other


def test_parallel_reader_diffs_from_the_source_side_too(client) -> None:
    canonical, _, source_blocks, _ = parallel_records()
    adaptation = Edition.objects.create(
        slug="parallel-work-b2",
        work=canonical.work,
        source_edition=canonical,
        title="Parallel Work",
        language="en",
        edition_type=Edition.EditionType.ADAPTATION,
        parallel_role=Edition.ParallelRole.PARALLEL,
        source_sha256="7" * 64,
        status=Edition.Status.REVIEW,
    )
    chapter = Chapter.objects.create(edition=adaptation, sequence=1, title="One")
    ContentBlock.objects.create(
        edition=adaptation,
        chapter=chapter,
        block_id="c1.p1",
        sequence=1,
        block_type=ContentBlock.BlockType.PARAGRAPH,
        text="First piece.",
        align_group=source_blocks[0].align_group,
        attributes={"adaptation": {"target_level": "B1"}},
    )
    reader_staff(client, "parallel-reader-diff-source")

    shown = client.get(
        reverse("catalog:edition-reader", args=[canonical.id]),
        {"chapter": 1, "parallel": str(adaptation.id), "diff": "1"},
    ).content.decode()
    # Reading the original: its own column shows what the adaptation removed.
    assert "First <del>block</del>." in shown
    assert "First <ins>piece</ins>." in shown
    # The adaptation has no assessed level yet, so its column names the target as a target.
    assert '<span class="side-level side-level-target"' in shown
    assert ">B1 target</span>" in shown


def test_publication_requires_source_release_before_queueing(client, monkeypatch) -> None:
    source, target, _, _ = parallel_records()
    target.work.publication_year = 1818
    target.work.save(update_fields=["publication_year"])
    target.status = Edition.Status.READY
    target.cefr_level = Edition.CEFRLevel.B2
    target.save(update_fields=["status", "cefr_level"])
    reader_staff(client, "source-publication-gate")
    queued = []
    monkeypatch.setattr("almonium_studio.publishing.tasks.publish_edition.delay", queued.append)
    assert publication_blocker(target) == "Both editors have to read this translation first."
    monkeypatch.setattr(
        "almonium_studio.translations.translation_gate.read_since_written", lambda edition: True
    )
    assert publication_blocker(target) == f"Publish the source edition first: {source.slug}."
    response = client.post(reverse("catalog:publish-edition", args=[target.id]), follow=True)
    assert "Publish the source edition first" in response.content.decode()
    assert queued == []
    source.status = Edition.Status.PUBLISHED
    source.save(update_fields=["status"])
    target.refresh_from_db()
    # Publishing the parent unlocks this prerequisite, not the remaining NLP gates.
    assert "sentence splitting" in publication_blocker(target)


def test_parallel_reader_flags_a_group_claimed_by_two_blocks(client) -> None:
    canonical, parallel, source_blocks, _ = parallel_records()
    reader_staff(client, "parallel-duplicate")
    ContentBlock.objects.create(
        edition=canonical,
        chapter=source_blocks[0].chapter,
        block_id="c1.p4",
        sequence=4,
        block_type=ContentBlock.BlockType.PARAGRAPH,
        text="First block, again.",
        align_group=source_blocks[0].align_group,
    )

    page = client.get(
        reverse("catalog:edition-reader", args=[parallel.id]),
        {"chapter": 1, "parallel": str(canonical.id)},
    )

    rows = page.context["rows"]
    assert rows[0]["status"] == "duplicate"
    assert len(rows[0]["counterparts"]) == 2
    assert "Duplicated in EN" in page.content.decode()


def test_parallel_reader_reads_the_canonical_edition_against_its_translation(client) -> None:
    canonical, parallel, source_blocks, target_blocks = parallel_records()
    reader_staff(client, "parallel-canonical")

    page = client.get(
        reverse("catalog:edition-reader", args=[canonical.id]),
        {"chapter": 1, "parallel": str(parallel.id)},
    )

    rows = page.context["rows"]
    assert [row["status"] for row in rows] == ["paired", "missing", "missing", "extra", "extra"]
    assert rows[0]["counterparts"] == [target_blocks[0]]
    # The ungrouped and orphaned target blocks both surface from this side too.
    assert [row["counterparts"][0] for row in rows[3:]] == [target_blocks[1], target_blocks[2]]


def test_parallel_reader_offers_only_editions_that_share_the_block_tree(client) -> None:
    canonical, parallel, _, _ = parallel_records()
    reader_staff(client, "parallel-options")
    standalone = Edition.objects.create(
        slug="parallel-work-fr",
        work=canonical.work,
        title="Parallel Work",
        author="Mary Author",
        language="fr",
        edition_type=Edition.EditionType.HUMAN_TRANSLATION,
        source_sha256="7" * 64,
    )

    page = client.get(reverse("catalog:edition-reader", args=[parallel.id]), {"chapter": 1})

    assert standalone.parallel_role == Edition.ParallelRole.STANDALONE
    assert list(page.context["parallel_options"]) == [canonical]
    assert page.context["parallel_edition"] is None
    assert page.context["gap_count"] == 0


def test_parallel_reader_ignores_an_unknown_comparison_edition(client) -> None:
    canonical, parallel, _, _ = parallel_records()
    reader_staff(client, "parallel-unknown")

    for value in (str(uuid.uuid4()), "not-a-uuid", str(parallel.id)):
        page = client.get(
            reverse("catalog:edition-reader", args=[parallel.id]),
            {"chapter": 1, "parallel": value},
        )
        assert page.context["parallel_edition"] is None
        assert [row["status"] for row in page.context["rows"]] == ["paired"] * 3
    assert canonical.id != parallel.id


def test_parallel_reader_search_pairs_matches_without_inventing_extras(client) -> None:
    canonical, parallel, source_blocks, _ = parallel_records()
    reader_staff(client, "parallel-search")

    page = client.get(
        reverse("catalog:edition-reader", args=[parallel.id]),
        {"q": "Перший", "parallel": str(canonical.id)},
    )

    rows = page.context["rows"]
    assert [row["status"] for row in rows] == ["paired"]
    assert rows[0]["counterparts"] == [source_blocks[0]]
    assert page.context["gap_count"] == 0


def test_parallel_reader_correction_returns_to_the_side_by_side_view(
    client, monkeypatch, django_capture_on_commit_callbacks
) -> None:
    canonical, parallel, _, target_blocks = parallel_records()
    reader_staff(client, "parallel-editor")
    monkeypatch.setattr(
        "almonium_studio.catalog.tasks.refresh_edition_after_revision.delay",
        lambda edition_id: None,
    )

    with django_capture_on_commit_callbacks(execute=True):
        response = client.post(
            reverse("catalog:edit-block-text", args=[parallel.id, target_blocks[0].id]),
            {
                "chapter": "1",
                "parallel": str(canonical.id),
                "text": "Перший блок виправлено.",
                "notes": "Typo.",
            },
        )

    assert f"parallel={canonical.id}" in response["Location"]
    assert f"#block-{target_blocks[0].id}" in response["Location"]


@pytest.mark.parametrize("passed", [True, False])
def test_a_translation_corrected_by_hand_goes_back_to_its_editors(
    client, monkeypatch, django_capture_on_commit_callbacks, passed
) -> None:
    _, parallel, _, target_blocks = parallel_records()
    Edition.objects.filter(pk=parallel.pk).update(
        edition_type=Edition.EditionType.MACHINE_TRANSLATION
    )
    reader_staff(client, "translation-editor")
    monkeypatch.setattr("almonium_studio.jobs.waiting.once", lambda name, args, seconds: None)
    monkeypatch.setattr(
        "almonium_studio.translations.translation_gate.read_since_written", lambda edition: passed
    )
    read = []
    monkeypatch.setattr(
        "almonium_studio.translations.tasks.review_edition_translation.delay",
        lambda *args: read.append(args),
    )

    with django_capture_on_commit_callbacks(execute=True):
        client.post(
            reverse("catalog:edit-block-text", args=[parallel.id, target_blocks[0].id]),
            {"chapter": "1", "text": "Перший блок виправлено."},
        )

    # one that nobody has read yet is read whole, by its production
    chapter = target_blocks[0].chapter.sequence
    assert read == ([(str(parallel.id), [chapter])] if passed else [])


def test_edition_detail_links_to_the_parallel_reader(client) -> None:
    canonical, parallel, _, _ = parallel_records()
    reader_staff(client, "parallel-link")

    page = client.get(reverse("catalog:edition-detail", args=[parallel.id]))

    reader_url = reverse("catalog:edition-reader", args=[parallel.id])
    assert f"{reader_url}?parallel={canonical.id}" in page.content.decode()


def test_generated_parallel_edition_never_infers_alignment(monkeypatch) -> None:
    edition, blocks = reader_records()
    embedded: list[str] = []
    monkeypatch.setattr(
        "almonium_studio.alignment.tasks.embed_texts",
        lambda texts: embedded.extend(texts) or [[0.0] for _ in texts],
    )

    assert edition.parallel_role == Edition.ParallelRole.PARALLEL
    assert edition.inferred_alignment_source is None

    with pytest.raises(ValueError, match="standalone edition"):
        align_edition_to_source.run(str(edition.id))

    assert embedded == []
    assert not BlockAlignment.objects.filter(target_edition=edition).exists()
    assert not PipelineRun.objects.filter(edition=edition, stage=PipelineRun.Stage.ALIGN).exists()


def test_standalone_edition_infers_alignment_against_the_canonical_edition() -> None:
    target, _, _, _, _ = alignment_review_records()

    assert target.parallel_role == Edition.ParallelRole.STANDALONE
    assert target.source_edition is None
    assert target.inferred_alignment_source.slug == "alignment-review-work-en"


def test_an_imported_edition_cannot_claim_a_source_edition() -> None:
    target, _, _, _, _ = alignment_review_records()
    target.source_edition = target.inferred_alignment_source

    with pytest.raises(ValueError, match="only a parallel edition"):
        target.save()


def test_revision_refresh_skips_alignment_for_a_parallel_edition(client, monkeypatch) -> None:
    edition, blocks = reader_records()
    aligned: list[str] = []
    monkeypatch.setattr(
        "almonium_studio.alignment.tasks.align_edition_to_source.run",
        lambda edition_id: aligned.append(edition_id),
    )
    for name in (
        "catalog.tasks.split_edition_sentences",
        "catalog.tasks.analyze_edition_lexicon",
        "catalog.tasks.analyze_edition_source_quality",
    ):
        monkeypatch.setattr(f"almonium_studio.{name}.run", lambda edition_id: None)

    refresh_edition_after_revision.run(str(edition.id))
    assert aligned == []

    # Editing the canonical original never re-infers alignment either: an
    # inferred alignment is built on demand and kept as reviewed.
    refresh_edition_after_revision.run(str(edition.source_edition.id))
    assert aligned == []


def test_clear_inferred_alignment_reports_then_deletes() -> None:
    edition, blocks = reader_records()
    source = edition.source_edition
    source_chapter = Chapter.objects.create(edition=source, sequence=11, title="Eleven")
    source_block = ContentBlock.objects.create(
        edition=source,
        chapter=source_chapter,
        block_id="c11.p2",
        sequence=2,
        block_type=ContentBlock.BlockType.PARAGRAPH,
        text="That night.",
    )
    run = PipelineRun.objects.create(
        edition=edition,
        stage=PipelineRun.Stage.ALIGN,
        status=PipelineRun.Status.SUCCEEDED,
        idempotency_key="stale-align",
        input_hash="0" * 64,
        processor_version="align-v1",
    )
    BlockAlignment.objects.create(
        source_edition=source,
        target_edition=edition,
        source_block=source_block,
        target_block=blocks[2],
        confidence=0.62,
        strategy="multilingual-embedding-monotonic-v2",
    )
    QAWarning.objects.create(
        edition=edition,
        pipeline_run=run,
        block=blocks[2],
        code="alignment_low_confidence",
        severity=QAWarning.Severity.WARNING,
        message="Automatic alignment confidence is 62.0%.",
    )
    kept = QAWarning.objects.create(
        edition=edition,
        code="import_notice",
        severity=QAWarning.Severity.INFO,
        message="Unrelated warning.",
    )

    report = StringIO()
    call_command("clear_inferred_alignment", "--edition", str(edition.id), stdout=report)

    assert "Would delete" in report.getvalue()
    assert BlockAlignment.objects.filter(target_edition=edition).count() == 1

    applied = StringIO()
    call_command(
        "clear_inferred_alignment", "--edition", str(edition.id), "--apply", stdout=applied
    )

    assert "Deleted 3 inferred alignment rows." in applied.getvalue()
    assert not BlockAlignment.objects.filter(target_edition=edition).exists()
    assert not PipelineRun.objects.filter(edition=edition, stage=PipelineRun.Stage.ALIGN).exists()
    assert not QAWarning.objects.filter(code="alignment_low_confidence").exists()
    assert QAWarning.objects.filter(id=kept.id).exists()
    # The text and its inherited identity are untouched.
    blocks[2].refresh_from_db()
    assert blocks[2].block_id == "c11.p2"
    assert blocks[2].text == "Тоєї ночі."


def test_clear_inferred_alignment_leaves_a_standalone_edition_alone() -> None:
    target, _, _, _, _ = alignment_review_records()

    output = StringIO()
    call_command("clear_inferred_alignment", "--edition", target.slug, stdout=output)

    assert "should not have" in output.getvalue()
    assert BlockAlignment.objects.filter(target_edition=target).count() == 1


def test_dashboard_requires_staff_login(client) -> None:
    response = client.get(reverse("catalog:dashboard"))
    assert response.status_code == 302
    assert response.url.startswith("/admin/login/")

    staff = get_user_model().objects.create_user(username="editor", password="safe-test-password")
    staff.is_staff = True
    staff.save(update_fields=["is_staff"])
    client.force_login(staff)
    assert client.get(reverse("catalog:dashboard")).status_code == 200


def test_public_catalogue_and_user_imports_are_separate(client) -> None:
    staff = get_user_model().objects.create_user(username="operator", password="safe-test-password")
    staff.is_staff = True
    staff.save(update_fields=["is_staff"])
    public_work = Work.objects.create(
        slug="public-list-work",
        title="Public List Work",
        author="Ada Author",
        original_language="en",
    )
    private_work = Work.objects.create(
        slug="private-list-work",
        title="Private List Work",
        author="Private Author",
        original_language="en",
        visibility=Work.Visibility.PRIVATE,
        owner_id=uuid.uuid4(),
        owner_label="private-reader",
    )
    Edition.objects.create(
        slug="public-list-work-en",
        work=public_work,
        title="Public List Work",
        author="Ada Author",
        language="en",
        status=Edition.Status.READY,
    )
    private_edition = Edition.objects.create(
        slug="private-list-work-en",
        work=private_work,
        title="Private List Work",
        author="Private Author",
        language="en",
        status=Edition.Status.READY,
    )
    client.force_login(staff)

    public_page = client.get(reverse("catalog:dashboard")).content.decode()
    imports_page = client.get(reverse("catalog:private-imports")).content.decode()
    detail_page = client.get(
        reverse("catalog:edition-detail", args=[private_edition.id])
    ).content.decode()

    assert "Public List Work" in public_page
    # An uploaded original roots the parallel tree; it is not itself a parallel
    # edition, and the row must not read as if it were. Inside a work panel the
    # role is one word: the row already says it is an edition.
    assert 'class="role-badge role-badge-canonical">Canonical<' in public_page
    assert "role-badge-parallel" not in public_page
    assert "Private List Work" not in public_page
    assert "Private List Work" in imports_page
    assert str(private_work.owner_id) in imports_page
    assert "@private-reader" in imports_page
    assert "Available" in detail_page
    assert "Publish to Almonium" not in detail_page


def test_staff_can_release_repaired_private_content(
    client, monkeypatch, django_capture_on_commit_callbacks
) -> None:
    staff = get_user_model().objects.create_user(username="repairer", password="safe-test-password")
    staff.is_staff = True
    staff.save(update_fields=["is_staff"])
    work = Work.objects.create(
        slug="private-repair-work",
        title="Private Repair Work",
        author="Private Author",
        original_language="en",
        visibility=Work.Visibility.PRIVATE,
        owner_id=uuid.uuid4(),
    )
    edition = Edition.objects.create(
        slug="private-repair-work-en",
        work=work,
        title="Private Repair Work",
        author="Private Author",
        language="en",
        source_sha256="c" * 64,
        status=Edition.Status.FAILED,
    )
    chapter = Chapter.objects.create(edition=edition, sequence=1, title="One")
    ContentBlock.objects.create(
        edition=edition,
        chapter=chapter,
        block_id="c1.p1",
        sequence=1,
        block_type=ContentBlock.BlockType.PARAGRAPH,
        text="Repaired content.",
    )
    queued: list[str] = []
    monkeypatch.setattr(
        "almonium_studio.publishing.tasks.report_private_import_available.delay",
        lambda edition_id: queued.append(edition_id),
    )
    client.force_login(staff)

    with django_capture_on_commit_callbacks(execute=True):
        response = client.post(
            reverse("catalog:release-private-import", args=[edition.id]),
            {"notes": "Checked the repaired paragraph."},
        )

    assert response.status_code == 302
    edition.refresh_from_db()
    assert edition.status == Edition.Status.READY
    assert edition.review_decisions.get().notes == "Checked the repaired paragraph."
    assert queued == [str(edition.id)]


def test_staff_can_retry_failed_legacy_edition(client, monkeypatch) -> None:
    staff = get_user_model().objects.create_user(username="retryer", password="safe-password")
    staff.is_staff = True
    staff.save(update_fields=["is_staff"])
    work = Work.objects.create(
        slug="retry-work",
        title="Retry Work",
        author="Retry Author",
        original_language="en",
    )
    edition = Edition.objects.create(
        slug="retry-work-fr",
        work=work,
        title="Retry Work",
        author="Retry Author",
        language="fr",
        source_sha256="d" * 64,
        status=Edition.Status.FAILED,
    )
    chapter = Chapter.objects.create(edition=edition, sequence=1, title="One")
    ContentBlock.objects.create(
        edition=edition,
        chapter=chapter,
        block_id="c1.p1",
        sequence=1,
        block_type=ContentBlock.BlockType.PARAGRAPH,
        text="Contenu normalisé.",
    )
    queued: list[str] = []
    monkeypatch.setattr(
        "almonium_studio.sources.tasks.process_normalized_edition.delay",
        lambda edition_id: queued.append(edition_id),
    )
    client.force_login(staff)

    detail = client.get(reverse("catalog:edition-detail", args=[edition.id]))
    response = client.post(reverse("catalog:retry-edition", args=[edition.id]))

    assert detail.status_code == 200
    assert "Retry processing" in detail.content.decode()
    assert response.status_code == 302
    assert queued == [str(edition.id)]


def test_public_api_exposes_only_published_editions(client) -> None:
    work = Work.objects.create(
        slug="public-work",
        title="Public Work",
        author="Ada Author",
        original_language="en",
    )
    Edition.objects.create(
        slug="public-work-en-draft",
        work=work,
        title="Draft",
        author="Ada Author",
        language="en",
        status=Edition.Status.DRAFT,
    )
    Edition.objects.create(
        slug="public-work-en-orig",
        work=work,
        title="Published",
        author="Ada Author",
        language="en",
        status=Edition.Status.PUBLISHED,
    )

    response = client.get("/api/v1/public/editions/")

    assert response.status_code == 200
    assert [item["slug"] for item in response.json()] == ["public-work-en-orig"]


def test_public_parallel_api_exposes_reviewed_alignment(client) -> None:
    work = Work.objects.create(
        slug="parallel-work",
        title="Parallel Work",
        author="Ada Author",
        original_language="en",
        publication_year=1912,
    )
    source = Edition.objects.create(
        slug="parallel-work-en-orig",
        work=work,
        title="Parallel Work",
        author="Ada Author",
        language="en",
        status=Edition.Status.PUBLISHED,
    )
    target = Edition.objects.create(
        slug="parallel-work-de-human",
        work=work,
        title="Paralleles Werk",
        author="Ada Author",
        language="de",
        edition_type=Edition.EditionType.HUMAN_TRANSLATION,
        status=Edition.Status.PUBLISHED,
    )
    source_chapter = Chapter.objects.create(edition=source, sequence=1)
    target_chapter = Chapter.objects.create(edition=target, sequence=1)
    source_block = ContentBlock.objects.create(
        edition=source,
        chapter=source_chapter,
        block_id="c1.p1",
        sequence=1,
        block_type=ContentBlock.BlockType.PARAGRAPH,
        text="Original text.",
    )
    target_block = ContentBlock.objects.create(
        edition=target,
        chapter=target_chapter,
        block_id="c1.p1",
        sequence=1,
        block_type=ContentBlock.BlockType.PARAGRAPH,
        text="Übersetzter Text.",
    )
    BlockAlignment.objects.create(
        source_edition=source,
        target_edition=target,
        source_block=source_block,
        target_block=target_block,
        confidence=0.98,
        strategy="test",
    )
    reviewer = get_user_model().objects.create_user("parallel-gloss-editor", is_staff=True)
    note = add_manual(
        source_chapter,
        block_id=source_block.block_id,
        quote="Original",
        body="The source text.",
    )
    review(note.id, actor=reviewer, approve=True)

    response = client.get(
        "/api/v1/public/editions/parallel-work-de-human/parallel/parallel-work-en-orig/"
    )

    assert response.status_code == 200
    assert response.json() == {
        "primary_language": "de",
        "secondary_language": "en",
        "blocks": [
            {
                "chapter": 1,
                # its one chapter has no title: a book that is one text is called by its title
                "chapter_title": "Paralleles Werk",
                "sequence": 1,
                "block_type": "paragraph",
                "primary_text": "Übersetzter Text.",
                "secondary_text": "Original text.",
                "primary_block_id": "c1.p1",
                "secondary_block_id": "c1.p1",
                "primary_notes": [],
                "secondary_notes": [
                    {
                        "id": str(note.id),
                        "start": 0,
                        "end": 8,
                        "quote": "Original",
                        "body": "The source text.",
                    }
                ],
            }
        ],
    }


def test_offline_sentence_and_alignment_tasks(monkeypatch) -> None:
    work = Work.objects.create(
        slug="aligned-work",
        title="Aligned Work",
        author="Ada Author",
        original_language="en",
    )
    source = Edition.objects.create(
        slug="aligned-work-en-orig",
        work=work,
        title="Aligned Work",
        author="Ada Author",
        language="en",
        source_sha256="a" * 64,
    )
    target = Edition.objects.create(
        slug="aligned-work-fr-human",
        work=work,
        title="Œuvre alignée",
        author="Ada Author",
        language="fr",
        edition_type=Edition.EditionType.HUMAN_TRANSLATION,
        source_sha256="b" * 64,
    )
    source_chapter = Chapter.objects.create(edition=source, sequence=1)
    target_chapter = Chapter.objects.create(edition=target, sequence=1)
    source_block = ContentBlock.objects.create(
        edition=source,
        chapter=source_chapter,
        block_id="c1.p1",
        sequence=1,
        block_type=ContentBlock.BlockType.PARAGRAPH,
        text="One. Two.",
    )
    target_block = ContentBlock.objects.create(
        edition=target,
        chapter=target_chapter,
        block_id="c1.p1",
        sequence=1,
        block_type=ContentBlock.BlockType.PARAGRAPH,
        text="Un. Deux.",
    )
    monkeypatch.setattr(
        "almonium_studio.catalog.tasks.split_sentences",
        lambda text, language: ["One.", "Two."],
    )
    monkeypatch.setattr(
        "almonium_studio.alignment.tasks.embed_texts",
        lambda texts: [[1.0, 0.0] for _ in texts],
    )

    split_edition_sentences.run(str(source.id))
    align_edition_to_source.run(str(target.id))

    source_block.refresh_from_db()
    assert source_block.sentences == [
        {"id": "c1.p1.s1", "start": 0, "end": 4},
        {"id": "c1.p1.s2", "start": 5, "end": 9},
    ]
    alignment = BlockAlignment.objects.get()
    assert alignment.source_block == source_block
    assert alignment.target_block == target_block
    assert alignment.confidence == pytest.approx(1.0)


def test_alignment_maps_merged_chapters_before_aligning_blocks(monkeypatch) -> None:
    work = Work.objects.create(
        slug="merged-chapter-work",
        title="Merged Chapter Work",
        author="Ada Author",
        original_language="en",
    )
    source = Edition.objects.create(
        slug="merged-chapter-work-en",
        work=work,
        title=work.title,
        author=work.author,
        language="en",
        source_sha256="7" * 64,
    )
    target = Edition.objects.create(
        slug="merged-chapter-work-fr",
        work=work,
        title=work.title,
        author=work.author,
        language="fr",
        edition_type=Edition.EditionType.HUMAN_TRANSLATION,
        source_sha256="8" * 64,
    )
    for sequence in range(1, 4):
        chapter = Chapter.objects.create(edition=source, sequence=sequence)
        ContentBlock.objects.create(
            edition=source,
            chapter=chapter,
            block_id=f"c{sequence}.p1",
            sequence=1,
            block_type=ContentBlock.BlockType.PARAGRAPH,
            text=f"Source chapter {sequence}.",
        )
    for sequence in range(1, 3):
        chapter = Chapter.objects.create(edition=target, sequence=sequence)
        ContentBlock.objects.create(
            edition=target,
            chapter=chapter,
            block_id=f"c{sequence}.p1",
            sequence=1,
            block_type=ContentBlock.BlockType.PARAGRAPH,
            text=f"Target chapter {sequence}.",
        )
    vectors = iter(
        (
            [[1.0, 0.0], [0.0, 1.0], [-1.0, 0.0]],
            [[2**-0.5, 2**-0.5], [-1.0, 0.0]],
        )
    )
    monkeypatch.setattr(
        "almonium_studio.catalog.tasks.split_sentences",
        lambda text, language: [text],
    )
    monkeypatch.setattr(
        "almonium_studio.alignment.tasks.embed_texts",
        lambda texts: next(vectors),
    )

    align_edition_to_source.run(str(target.id))

    chapter_pairs = set(
        ChapterAlignment.objects.values_list("source_chapter__sequence", "target_chapter__sequence")
    )
    assert chapter_pairs == {(1, 1), (2, 1), (3, 2)}
    first_target_sources = set(
        BlockAlignment.objects.filter(target_block__chapter__sequence=1).values_list(
            "source_block__chapter__sequence", flat=True
        )
    )
    assert first_target_sources == {1, 2}


def test_inferred_alignment_is_built_on_demand_and_groups_split_blocks(monkeypatch) -> None:
    monkeypatch.setattr(
        "almonium_studio.catalog.tasks.analyze_edition_lexicon.delay",
        lambda edition_id: None,
    )
    monkeypatch.setattr(
        "almonium_studio.catalog.tasks.analyze_edition_source_quality.delay",
        lambda edition_id: None,
    )
    work = Work.objects.create(
        slug="split-alignment-work",
        title="Split Alignment Work",
        author="Ada Author",
        original_language="en",
    )
    source = Edition.objects.create(
        slug="split-alignment-work-en",
        work=work,
        title="Split Alignment Work",
        author="Ada Author",
        language="en",
        source_sha256="c" * 64,
        status=Edition.Status.READY,
    )
    target = Edition.objects.create(
        slug="split-alignment-work-fr",
        work=work,
        title="Œuvre divisée",
        author="Ada Author",
        language="fr",
        edition_type=Edition.EditionType.HUMAN_TRANSLATION,
        source_sha256="d" * 64,
        status=Edition.Status.READY,
    )
    source_chapter = Chapter.objects.create(edition=source, sequence=1)
    target_chapter = Chapter.objects.create(edition=target, sequence=1)
    ContentBlock.objects.create(
        edition=source,
        chapter=source_chapter,
        block_id="c1.p1",
        sequence=1,
        block_type=ContentBlock.BlockType.PARAGRAPH,
        text="A source paragraph.",
    )
    for sequence, text in enumerate(("Première partie.", "Deuxième partie."), start=1):
        ContentBlock.objects.create(
            edition=target,
            chapter=target_chapter,
            block_id=f"c1.p{sequence}",
            sequence=sequence,
            block_type=ContentBlock.BlockType.PARAGRAPH,
            text=text,
        )
    monkeypatch.setattr(
        "almonium_studio.catalog.tasks.split_sentences",
        lambda text, language: [text],
    )
    monkeypatch.setattr(
        "almonium_studio.alignment.tasks.embed_texts",
        lambda texts: [[1.0, 0.0] for _ in texts],
    )

    process_normalized_edition.run(str(target.id))

    # An imported text is ready on its own; nothing is inferred on ingest.
    target.refresh_from_db()
    assert target.status == Edition.Status.READY
    assert not BlockAlignment.objects.exists()

    align_edition_to_source.run(str(target.id))

    alignments = list(BlockAlignment.objects.order_by("target_block__sequence"))
    assert {alignment.source_edition for alignment in alignments} == {source}
    assert len(alignments) == 2
    assert len({alignment.group_id for alignment in alignments}) == 1
    assert not target.warnings.exists()


def test_rebuilding_inferred_alignment_keeps_every_reviewed_group(monkeypatch) -> None:
    """A review is keyed by block ids: a rebuild restores its group and re-infers the rest."""

    from almonium_studio.alignment.review import review_alignment_group

    work = Work.objects.create(slug="settled-work", title="Settled Work", author="A. Author")
    source = Edition.objects.create(
        slug="settled-work-en", work=work, title="Settled Work", language="en"
    )
    target = Edition.objects.create(
        slug="settled-work-fr",
        work=work,
        title="Œuvre réglée",
        language="fr",
        edition_type=Edition.EditionType.HUMAN_TRANSLATION,
    )
    source_chapter = Chapter.objects.create(edition=source, sequence=1)
    target_chapter = Chapter.objects.create(edition=target, sequence=1)
    source_blocks = [
        ContentBlock.objects.create(
            edition=source,
            chapter=source_chapter,
            block_id=f"c1.p{sequence}",
            sequence=sequence,
            block_type=ContentBlock.BlockType.PARAGRAPH,
            text=text,
        )
        for sequence, text in enumerate(("First.", "Second.", "Third."), start=1)
    ]
    target_blocks = [
        ContentBlock.objects.create(
            edition=target,
            chapter=target_chapter,
            block_id=f"c1.p{sequence}",
            sequence=sequence,
            block_type=ContentBlock.BlockType.PARAGRAPH,
            text=text,
        )
        for sequence, text in enumerate(("Premier.", "Deuxième.", "Troisième."), start=1)
    ]
    monkeypatch.setattr(
        "almonium_studio.catalog.tasks.split_sentences", lambda text, language: [text]
    )
    # The embeddings pair each block with its counterpart, but only weakly
    # for the second one, so it lands in the review queue.
    strong, weak, third = [1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]
    monkeypatch.setattr(
        "almonium_studio.alignment.tasks.embed_texts",
        lambda texts: [strong, [0.0, 0.6, 0.8] if "Deux" in texts[1] else weak, third][
            : len(texts)
        ],
    )
    reviewer = get_user_model().objects.create_user("aligner", is_staff=True)

    align_edition_to_source.run(str(target.id))
    weak_group = BlockAlignment.objects.get(target_block=target_blocks[1]).group_id
    assert target.warnings.filter(code="alignment_low_confidence").count() == 1
    review = review_alignment_group(edition=target, group_id=weak_group, reviewer=reviewer)
    assert review.target_block_ids == [str(target_blocks[1].id)]

    # A source correction changes the inputs; the rebuild must not undo the review.
    source_blocks[0].text = "First, corrected."
    source_blocks[0].save(update_fields=["text", "updated_at"])
    align_edition_to_source.run(str(target.id))

    kept = BlockAlignment.objects.get(target_block=target_blocks[1])
    assert kept.group_id == weak_group
    assert kept.source_block == source_blocks[1]
    assert AlignmentGroupReview.objects.get(target_edition=target).group_id == weak_group
    assert not target.warnings.filter(code="alignment_low_confidence").exists()
    assert BlockAlignment.objects.filter(target_edition=target).count() == 3
    run = target.pipeline_runs.filter(stage=PipelineRun.Stage.ALIGN).order_by("-created_at")[0]
    assert (run.summary["settled_groups"], run.summary["dropped_reviews"]) == (1, 0)

    # A review whose block was since removed no longer describes the text and goes.
    target_blocks[1].delete()
    source_blocks[2].text = "Third, corrected."
    source_blocks[2].save(update_fields=["text", "updated_at"])
    align_edition_to_source.run(str(target.id))

    assert not AlignmentGroupReview.objects.filter(target_edition=target).exists()
    run = target.pipeline_runs.filter(stage=PipelineRun.Stage.ALIGN).order_by("-created_at")[0]
    assert (run.summary["settled_groups"], run.summary["dropped_reviews"]) == (0, 1)


def test_inferred_alignment_raises_a_review_item_for_a_low_confidence_group(monkeypatch) -> None:
    monkeypatch.setattr(
        "almonium_studio.catalog.tasks.analyze_edition_lexicon.delay",
        lambda edition_id: None,
    )
    monkeypatch.setattr(
        "almonium_studio.catalog.tasks.analyze_edition_source_quality.delay",
        lambda edition_id: None,
    )
    work = Work.objects.create(
        slug="uncertain-work",
        title="Uncertain Work",
        author="Ada Author",
        original_language="en",
    )
    source = Edition.objects.create(
        slug="uncertain-work-en",
        work=work,
        title="Uncertain Work",
        author="Ada Author",
        language="en",
        source_sha256="e" * 64,
    )
    target = Edition.objects.create(
        slug="uncertain-work-fr",
        work=work,
        title="Œuvre incertaine",
        author="Ada Author",
        language="fr",
        edition_type=Edition.EditionType.HUMAN_TRANSLATION,
        source_sha256="f" * 64,
    )
    source_chapter = Chapter.objects.create(edition=source, sequence=1)
    target_chapter = Chapter.objects.create(edition=target, sequence=1)
    ContentBlock.objects.create(
        edition=source,
        chapter=source_chapter,
        block_id="c1.p1",
        sequence=1,
        block_type=ContentBlock.BlockType.PARAGRAPH,
        text="Source text.",
    )
    ContentBlock.objects.create(
        edition=target,
        chapter=target_chapter,
        block_id="c1.p1",
        sequence=1,
        block_type=ContentBlock.BlockType.PARAGRAPH,
        text="Texte cible.",
    )
    vectors = iter(([[1.0, 0.0]], [[0.5, 0.8660254]]))
    monkeypatch.setattr(
        "almonium_studio.catalog.tasks.split_sentences",
        lambda text, language: [text],
    )
    monkeypatch.setattr(
        "almonium_studio.alignment.tasks.embed_texts",
        lambda texts: next(vectors),
    )

    process_normalized_edition.run(str(target.id))
    align_edition_to_source.run(str(target.id))

    target.refresh_from_db()
    warning = target.warnings.get(code="alignment_low_confidence")
    assert warning.pipeline_run.stage == PipelineRun.Stage.ALIGN
    # The alignment is an editorial aid: it queues a review item but does not
    # take a ready edition away from readers.
    assert target.status == Edition.Status.READY


def test_publication_requires_current_cheap_nlp() -> None:
    work = Work.objects.create(
        slug="publication-gate-work",
        title="Publication Gate Work",
        author="Ada Author",
        original_language="en",
        publication_year=1912,
    )
    edition = Edition.objects.create(
        slug="publication-gate-work-en",
        work=work,
        title="Publication Gate Work",
        author="Ada Author",
        language="en",
        cefr_level=Edition.CEFRLevel.B2,
        source_sha256="1" * 64,
        status=Edition.Status.READY,
    )

    with pytest.raises(ValueError, match="sentence splitting"):
        publish_edition.run(str(edition.id))


def test_publish_view_refuses_and_names_the_blocker_instead_of_queueing(
    client, monkeypatch
) -> None:
    staff = get_user_model().objects.create_user(
        username="publisher", password="safe-test-password"
    )
    staff.is_staff = True
    staff.save(update_fields=["is_staff"])
    work = Work.objects.create(
        slug="publish-gate-work",
        title="Publish Gate Work",
        author="Ada Author",
        original_language="en",
        publication_year=1912,
    )
    edition = Edition.objects.create(
        slug="publish-gate-work-en",
        work=work,
        title="Publish Gate Work",
        author="Ada Author",
        language="en",
        source_sha256="2" * 64,
        status=Edition.Status.READY,
    )
    queued: list[str] = []
    monkeypatch.setattr(
        "almonium_studio.publishing.tasks.publish_edition.delay",
        lambda edition_id: queued.append(edition_id),
    )
    client.force_login(staff)

    page = client.get(reverse("catalog:edition-detail", args=[edition.id]))
    assert "A CEFR level is required before publication." in page.content.decode()

    response = client.post(reverse("catalog:publish-edition", args=[edition.id]), follow=True)

    assert response.status_code == 200
    assert queued == []
    assert "A CEFR level is required before publication." in response.content.decode()
    assert "Publication queued" not in response.content.decode()


def test_failed_publication_hand_off_is_shown_in_the_processing_history(
    client, monkeypatch
) -> None:
    staff = get_user_model().objects.create_user(
        username="publisher", password="safe-test-password"
    )
    staff.is_staff = True
    staff.save(update_fields=["is_staff"])
    work = Work.objects.create(
        slug="hand-off-work",
        title="Hand Off Work",
        author="Ada Author",
        original_language="en",
        publication_year=1912,
    )
    edition = Edition.objects.create(
        slug="hand-off-work-en",
        work=work,
        title="Hand Off Work",
        author="Ada Author",
        language="en",
        cefr_level=Edition.CEFRLevel.B2,
        source_sha256="3" * 64,
        status=Edition.Status.READY,
    )
    PipelineRun.objects.create(
        edition=edition,
        stage=PipelineRun.Stage.SENTENCES,
        status=PipelineRun.Status.SUCCEEDED,
        processor_version="test",
        input_hash=_text_hash(
            edition.source_sha256,
            edition.language,
            settings.NLP_SPACY_MODELS.get(edition.language, "blank"),
            _edition_content_hash(edition),
        ),
        idempotency_key="hand-off-sentences",
    )

    def refuse(_edition):
        raise RuntimeError("Almonium API returned 503 Service Unavailable")

    monkeypatch.setattr("almonium_studio.publishing.tasks.publish_to_almonium", refuse)
    client.force_login(staff)

    with pytest.raises(RuntimeError):
        publish_edition.run(str(edition.id))

    edition.refresh_from_db()
    assert edition.status == Edition.Status.READY
    page = client.get(reverse("catalog:edition-detail", args=[edition.id]))
    assert "Almonium API returned 503 Service Unavailable" in page.content.decode()


def test_a_book_taken_down_is_published_again_though_nothing_about_it_changed(monkeypatch) -> None:
    work = Work.objects.create(
        slug="back-on-the-shelf",
        title="Back On The Shelf",
        author="Ada Author",
        original_language="en",
        publication_year=1912,
    )
    edition = Edition.objects.create(
        slug="back-on-the-shelf-en",
        work=work,
        title="Back On The Shelf",
        author="Ada Author",
        language="en",
        cefr_level=Edition.CEFRLevel.B2,
        source_sha256="4" * 64,
        status=Edition.Status.READY,
    )
    PipelineRun.objects.create(
        edition=edition,
        stage=PipelineRun.Stage.SENTENCES,
        status=PipelineRun.Status.SUCCEEDED,
        processor_version="test",
        input_hash=_text_hash(
            edition.source_sha256,
            edition.language,
            settings.NLP_SPACY_MODELS.get(edition.language, "blank"),
            _edition_content_hash(edition),
        ),
        idempotency_key="back-on-the-shelf-sentences",
    )
    sent = []
    monkeypatch.setattr(
        "almonium_studio.publishing.tasks.publish_to_almonium",
        lambda _edition: sent.append(1) or "01a2ad7f-c8ad-7958-997a-966d35b2cc0f",
    )
    monkeypatch.setattr("almonium_studio.publishing.tasks.queue_cover_choice", lambda _e: None)
    monkeypatch.setattr("almonium_studio.publishing.tasks.queue_book_examples", lambda _e: None)

    publish_edition.run(str(edition.id))
    publish_edition.run(str(edition.id))
    assert sent == [1]

    # read again from its source: the same words, so the same publication key
    Edition.objects.filter(id=edition.id).update(
        status=Edition.Status.READY, keep_unpublished=True, hold_reason="other", hold_note="Why."
    )
    publish_edition.run(str(edition.id))

    edition.refresh_from_db()
    assert sent == [1, 1]
    assert edition.status == Edition.Status.PUBLISHED
    # what it was taken down for is over
    assert not edition.keep_unpublished
    assert edition.hold_reason is None and edition.hold_note is None


def test_a_publication_almonium_refuses_shows_its_reason_as_written(client, monkeypatch) -> None:
    from almonium_studio.publishing.publication import PublicationRefused

    staff = get_user_model().objects.create_user(username="refused", is_staff=True)
    work = Work.objects.create(
        slug="protected-work",
        title="Protected Work",
        author="Living Author",
        original_language="en",
        publication_year=1990,
    )
    edition = Edition.objects.create(
        slug="protected-work-en",
        work=work,
        title="Protected Work",
        author="Living Author",
        language="en",
        cefr_level=Edition.CEFRLevel.B2,
        source_sha256="4" * 64,
        status=Edition.Status.READY,
    )
    PipelineRun.objects.create(
        edition=edition,
        stage=PipelineRun.Stage.SENTENCES,
        status=PipelineRun.Status.SUCCEEDED,
        processor_version="test",
        input_hash=_text_hash(
            edition.source_sha256,
            edition.language,
            settings.NLP_SPACY_MODELS.get(edition.language, "blank"),
            _edition_content_hash(edition),
        ),
        idempotency_key="refused-sentences",
    )
    reason = "Under copyright in UA and DE until the end of 2046 (by the catalogue dates)."

    def refuse(_edition):
        raise PublicationRefused(reason)

    monkeypatch.setattr("almonium_studio.publishing.tasks.publish_to_almonium", refuse)
    client.force_login(staff)

    with pytest.raises(PublicationRefused):
        publish_edition.run(str(edition.id))

    run = edition.pipeline_runs.get(stage=PipelineRun.Stage.PUBLISH)
    assert run.status == PipelineRun.Status.FAILED
    assert run.error == f"Refused by Almonium: {reason}"
    assert run.summary == {"refused": reason}
    page = client.get(reverse("catalog:edition-detail", args=[edition.id])).content.decode()
    assert f"Almonium refused it: {reason}" in page


def test_parallel_reader_marks_a_mostly_rewritten_row_without_highlights(client) -> None:
    canonical, _, source_blocks, _ = parallel_records()
    adaptation = Edition.objects.create(
        slug="parallel-work-b1",
        work=canonical.work,
        source_edition=canonical,
        title="Parallel Work",
        language="en",
        edition_type=Edition.EditionType.ADAPTATION,
        parallel_role=Edition.ParallelRole.PARALLEL,
        source_sha256="7" * 64,
        status=Edition.Status.REVIEW,
    )
    chapter = Chapter.objects.create(edition=adaptation, sequence=1, title="ONE")
    ContentBlock.objects.create(
        edition=adaptation,
        chapter=chapter,
        block_id="c1.p1",
        sequence=1,
        block_type=ContentBlock.BlockType.PARAGRAPH,
        text="An entirely new opening line.",
        align_group=source_blocks[0].align_group,
        attributes={"adaptation": {"decision": "adapted", "reason": "Shorter words."}},
    )
    reader_staff(client, "parallel-reader-rewritten")

    shown = client.get(
        reverse("catalog:edition-reader", args=[adaptation.id]),
        {"chapter": 1, "parallel": str(canonical.id), "diff": "1"},
    ).content.decode()

    assert ">Rewritten</span>" in shown
    # Highlighting most of a paragraph says less than the chip does.
    assert "<ins>" not in shown and "<del>" not in shown
    # The decision is a verdict and a reason, never the raw attribute dict.
    assert "<strong>Adapted</strong>" in shown and "· Shorter words." in shown
    assert "'decision'" not in shown
    # A source heading in capitals is title-cased for display.
    assert "<h2>One " in shown


def test_titles_are_sentence_cased_outside_english_and_keep_the_books_names() -> None:
    from types import SimpleNamespace

    from almonium_studio.sources.titles import display_title, proper_names, short_title

    text = [
        "Ми прийшли до Пондічеррі-Лодж. Там стояв Шерлок Голмс, і Голмс мовчав.",
        "Трагедія була страшна. Вночі в будинку сталася трагедія.",
    ]
    edition = SimpleNamespace(language="uk", _proper_names=proper_names(text))
    title = display_title("РОЗДІЛ V. ТРАГЕДІЯ В ПОНДІЧЕРРІ-ЛОДЖ.", edition)
    assert title == "Розділ V. Трагедія в Пондічеррі-Лодж"
    assert display_title("РОЗДІЛ VI. ШЕРЛОК ГОЛМС ДАЄ УРОК.", edition) == (
        "Розділ VI. Шерлок Голмс дає урок"
    )
    assert short_title(title) == "Розділ V"
    english = SimpleNamespace(language="en")
    assert display_title("CHAPTER V. THE TRAGEDY OF PONDICHERRY LODGE.", english) == (
        "Chapter V. The Tragedy of Pondicherry Lodge"
    )
    assert display_title("CHAPTER VI. SHERLOCK HOLMES GIVES A DEMONSTRATION", english) == (
        "Chapter VI. Sherlock Holmes Gives a Demonstration"
    )
    assert display_title("Lettre II", edition) == "Lettre II"
