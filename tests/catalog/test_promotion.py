from __future__ import annotations

import io
import json
import uuid
import zipfile

import pytest
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.management.base import CommandError
from django.test import Client
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from almonium_studio.catalog.models import (
    AlignmentGroupReview,
    BlockAlignment,
    Chapter,
    ChapterAlignment,
    ContentBlock,
    ContentBlockRevision,
    Edition,
    EditionArtifact,
    GlossNote,
    PipelineRun,
    QAWarning,
    ReviewDecision,
    TextQualityFinding,
    Work,
)
from almonium_studio.extras.glosses import add_manual, public_notes, review
from almonium_studio.publishing import promotion
from almonium_studio.publishing.promotion import (
    BUNDLE_SCHEMA_VERSION,
    MANIFEST_NAME,
    PromotionError,
    PromotionTarget,
    bundle_hash,
    capabilities,
    compatibility_problem,
    export_bundle,
    import_bundle,
    promotion_blocker,
    promotion_chain,
)
from almonium_studio.publishing.promotion_client import TOKEN_HEADER
from almonium_studio.publishing.tasks import promote_edition

ACCEPTED = "accepted-secret-of-this-environment"
AUTH = {"HTTP_" + TOKEN_HEADER.upper().replace("-", "_"): ACCEPTED}

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def media_root(settings, tmp_path, monkeypatch):
    settings.MEDIA_ROOT = tmp_path / "media"
    monkeypatch.setenv("ALMONIUM_STUDIO_PROMOTION_TOKEN", ACCEPTED)
    monkeypatch.delenv("ALMONIUM_STUDIO_PROMOTION_TARGETS", raising=False)


@pytest.fixture
def staging_target(monkeypatch) -> PromotionTarget:
    monkeypatch.setenv("ALMONIUM_STUDIO_PROMOTION_TARGETS", "staging=https://staging.example.test/")
    monkeypatch.setenv("ALMONIUM_STUDIO_PROMOTION_TOKEN_STAGING", "secret")
    return PromotionTarget(name="staging", base_url="https://staging.example.test", token="secret")


def make_user(username: str = "reviewer", *, staff: bool = False):
    user = get_user_model().objects.create_user(username, f"{username}@example.test", "pw")
    if staff:
        user.is_staff = True
        user.save(update_fields=["is_staff"])
    return user


def build_edition(
    *,
    slug: str,
    work: Work | None = None,
    source_edition: Edition | None = None,
    status: str = Edition.Status.READY,
    edition_type: str = Edition.EditionType.ORIGINAL,
    reviewer=None,
    with_file: bool = True,
) -> Edition:
    work = work or Work.objects.create(
        slug=f"work-{uuid.uuid4().hex[:8]}",
        title="Travelling Work",
        author="Ada Author",
        original_language="en",
        publication_year=1818,
        description="A work that goes places.",
    )
    edition = Edition.objects.create(
        slug=slug,
        work=work,
        source_edition=source_edition,
        title="Travelling Book",
        author="Ada Author",
        language="en" if source_edition is None else "uk",
        status=status,
        edition_type=edition_type,
        cefr_level=Edition.CEFRLevel.B2,
        word_count=42,
        source_sha256="a" * 64,
    )
    if with_file:
        edition.source_file.save("travelling.epub", ContentFile(b"epub bytes"), save=True)
    chapter = Chapter.objects.create(edition=edition, sequence=1, title="One")
    blocks = [
        ContentBlock.objects.create(
            edition=edition,
            chapter=chapter,
            block_id=f"b{index}",
            sequence=index,
            block_type="paragraph",
            text=f"Paragraph {index}.",
            sentences=[{"start": 0, "end": 12}],
            align_group=uuid.uuid4(),
        )
        for index in range(3)
    ]
    run = PipelineRun.objects.create(
        edition=edition,
        stage=PipelineRun.Stage.SENTENCES,
        status=PipelineRun.Status.SUCCEEDED,
        idempotency_key=f"{edition.id}:sentences",
        processor_version="0.2.0",
        input_hash="b" * 64,
        summary={"blocks": 3},
    )
    PipelineRun.objects.create(
        edition=edition,
        stage=PipelineRun.Stage.PUBLISH,
        status=PipelineRun.Status.SUCCEEDED,
        idempotency_key=f"{edition.id}:publish",
        processor_version="0.2.0",
        input_hash="c" * 64,
        summary={"almonium_book_id": str(uuid.uuid4())},
    )
    artifact = EditionArtifact.objects.create(
        edition=edition,
        chapter=chapter,
        pipeline_run=run,
        kind=EditionArtifact.Kind.LEXICAL_PROFILE,
        input_hash="d" * 64,
        processor_version="lexical-v1",
        payload={"total_tokens": 9, "block_ids": [str(block.id) for block in blocks]},
    )
    ContentBlockRevision.objects.create(
        edition=edition,
        block=blocks[0],
        stable_block_id="b0",
        editor=reviewer,
        previous_text="Paragraph 0",
        revised_text="Paragraph 0.",
        notes="Added the full stop.",
    )
    TextQualityFinding.objects.create(
        edition=edition,
        pipeline_run=run,
        artifact=artifact,
        block=blocks[1],
        stable_block_id="b1",
        input_hash="e" * 64,
        fingerprint="f" * 64,
        code="detached_initial",
        status=TextQualityFinding.Status.DISMISSED,
        confidence=0.9,
        message="Looks detached.",
        reviewed_by=reviewer,
        reviewed_at=timezone.now(),
    )
    QAWarning.objects.create(
        edition=edition,
        pipeline_run=run,
        block=blocks[2],
        code="alignment_low_confidence",
        message="Check this.",
        resolved_at=timezone.now(),
        resolved_by=reviewer,
    )
    ReviewDecision.objects.create(
        edition=edition,
        reviewer=reviewer,
        notes="Looks good.",
        source_sha256="a" * 64,
    )
    if source_edition is not None:
        source_blocks = list(source_edition.blocks.order_by("sequence"))
        source_chapter = source_edition.chapters.get()
        ChapterAlignment.objects.create(
            source_edition=source_edition,
            target_edition=edition,
            source_chapter=source_chapter,
            target_chapter=chapter,
            confidence=0.95,
            strategy="embedding",
        )
        for source_block, target_block in zip(source_blocks, blocks, strict=True):
            BlockAlignment.objects.create(
                source_edition=source_edition,
                target_edition=edition,
                source_block=source_block,
                target_block=target_block,
                confidence=0.9,
                strategy="embedding",
            )
        AlignmentGroupReview.objects.create(
            target_edition=edition,
            group_id=uuid.uuid4(),
            reviewer=reviewer,
            decision=AlignmentGroupReview.Decision.ACCEPTED,
            source_block_ids=[str(source_blocks[0].id)],
            target_block_ids=[str(blocks[0].id)],
        )
    return edition


def counts(edition_id) -> dict[str, int]:
    return {
        "chapters": Chapter.objects.filter(edition_id=edition_id).count(),
        "blocks": ContentBlock.objects.filter(edition_id=edition_id).count(),
        "runs": PipelineRun.objects.filter(edition_id=edition_id).count(),
        "artifacts": EditionArtifact.objects.filter(edition_id=edition_id).count(),
        "revisions": ContentBlockRevision.objects.filter(edition_id=edition_id).count(),
        "findings": TextQualityFinding.objects.filter(edition_id=edition_id).count(),
        "warnings": QAWarning.objects.filter(edition_id=edition_id).count(),
        "decisions": ReviewDecision.objects.filter(edition_id=edition_id).count(),
        "group_reviews": AlignmentGroupReview.objects.filter(target_edition_id=edition_id).count(),
        "chapter_alignments": ChapterAlignment.objects.filter(target_edition_id=edition_id).count(),
        "block_alignments": BlockAlignment.objects.filter(target_edition_id=edition_id).count(),
    }


def wipe(edition: Edition) -> None:
    """Forget the edition the way another environment never knew it."""

    work = edition.work
    edition.delete()
    if not work.editions.exists():
        work.delete()


def manifest_of(bundle: bytes) -> dict:
    with zipfile.ZipFile(io.BytesIO(bundle)) as archive:
        return json.loads(archive.read(MANIFEST_NAME))


def rebundle(manifest: dict, files: dict[str, bytes] | None = None) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(MANIFEST_NAME, json.dumps(manifest))
        for name, data in (files or {}).items():
            archive.writestr(name, data)
    return buffer.getvalue()


# --------------------------------------------------------------------------
# Export.


def test_the_chain_lists_sources_first_and_the_bundle_carries_them_all():
    reviewer = make_user()
    original = build_edition(slug="book-en", reviewer=reviewer)
    translation = build_edition(
        slug="book-uk",
        work=original.work,
        source_edition=original,
        edition_type=Edition.EditionType.MACHINE_TRANSLATION,
        reviewer=reviewer,
        with_file=False,
    )

    assert [item.slug for item in promotion_chain(translation)] == ["book-en", "book-uk"]
    manifest = manifest_of(export_bundle(translation))

    assert [section["edition"]["slug"] for section in manifest["editions"]] == [
        "book-en",
        "book-uk",
    ]
    assert manifest["bundle_schema_version"] == BUNDLE_SCHEMA_VERSION
    assert manifest["catalog_migration"] == promotion.catalog_migration()
    en, uk = manifest["editions"]
    assert en["edition"]["source_file"].endswith(".epub")
    assert uk["edition"]["source_file"] is None
    assert uk["block_alignments"][0]["source_edition_id"] == str(original.id)
    assert [run["stage"] for run in en["pipeline_runs"]] == ["sentences"], (
        "publication runs describe the origin's product API, not the edition"
    )
    assert en["block_revisions"][0]["editor_username"] == "reviewer"


def test_a_private_import_or_an_unreviewed_source_cannot_travel():
    private = build_edition(slug="private-book")
    private.work.visibility = Work.Visibility.PRIVATE
    private.work.save(update_fields=["visibility"])
    assert "never promoted" in promotion_blocker(private)

    draft_source = build_edition(slug="draft-en", status=Edition.Status.REVIEW)
    derived = build_edition(
        slug="derived-uk",
        work=draft_source.work,
        source_edition=draft_source,
        edition_type=Edition.EditionType.MACHINE_TRANSLATION,
    )
    assert promotion_blocker(derived) == (
        "Its source draft-en has not passed review yet (needs review); "
        "only reviewed editions travel."
    )
    with pytest.raises(PromotionError):
        export_bundle(derived)


def test_the_same_content_bundles_to_the_same_hash():
    edition = build_edition(slug="stable-en")

    assert bundle_hash(export_bundle(edition)) == bundle_hash(export_bundle(edition))


def test_approved_glosses_travel_with_their_exact_anchors():
    reviewer = make_user()
    edition = build_edition(slug="glossed-en")
    chapter = edition.chapters.get(sequence=1)
    block = chapter.blocks.order_by("sequence").first()
    quote = block.text.split()[0]
    note = add_manual(chapter, block_id=block.block_id, quote=quote, body="A short note.")
    review(note.id, actor=reviewer, approve=True)
    bundle = export_bundle(edition)
    manifest = manifest_of(bundle)
    assert manifest["editions"][0]["glosses"][0]["quote"] == quote
    wipe(edition)
    reviewer.delete()
    make_user()

    import_bundle(bundle, origin="laptop")
    landed = Edition.objects.get(slug="glossed-en")
    restored = GlossNote.objects.get(pk=note.id)
    assert restored.reviewed_by.get_username() == "reviewer"
    assert restored.status == GlossNote.Status.APPROVED
    assert public_notes(landed)[block.block_id][0]["body"] == "A short note."


# --------------------------------------------------------------------------
# Import.


@pytest.mark.parametrize("level", Edition.CEFRLevel.values)
def test_a_bundle_lands_with_the_same_ids_and_lands_again_as_a_no_op(level):
    reviewer = make_user()
    original = build_edition(slug="book-en", reviewer=reviewer, status=Edition.Status.PUBLISHED)
    translation = build_edition(
        slug="book-uk",
        work=original.work,
        source_edition=original,
        edition_type=Edition.EditionType.MACHINE_TRANSLATION,
        reviewer=reviewer,
        with_file=False,
    )
    translation.cefr_level = level
    translation.save(update_fields=["cefr_level"])
    original_id, translation_id = original.id, translation.id
    expected = {
        slug: counts(edition.id)
        for slug, edition in (("book-en", original), ("book-uk", translation))
    }
    block_created = ContentBlock.objects.filter(edition=original).earliest("created_at").created_at
    bundle = export_bundle(translation)
    wipe(translation)
    wipe(original)
    # The target knows the reviewer under the same name, but not the editor.
    reviewer.delete()
    make_user("reviewer")

    result = import_bundle(bundle, origin="laptop")

    assert result["imported"] == ["book-en", "book-uk"]
    assert result["skipped"] == []
    landed = Edition.objects.get(id=original_id)
    assert landed.slug == "book-en"
    assert landed.status == Edition.Status.READY, "publication is the target's own decision"
    assert landed.published_book_id is None
    assert landed.promoted_from == "laptop"
    assert landed.promotion_fingerprint
    assert landed.source_file.read() == b"epub bytes"
    landed_uk = Edition.objects.get(id=translation_id)
    assert landed_uk.source_edition_id == original_id
    assert landed_uk.cefr_level == level
    assert not landed_uk.source_file
    for slug, edition_id in (("book-en", original_id), ("book-uk", translation_id)):
        got = counts(edition_id)
        assert got == {**expected[slug], "runs": expected[slug]["runs"] - 1}, slug
    assert ContentBlock.objects.filter(edition=landed).earliest("created_at").created_at == (
        block_created
    )
    revision = ContentBlockRevision.objects.get(edition=landed)
    assert revision.editor.get_username() == "reviewer"
    assert ReviewDecision.objects.get(edition=landed).reviewer.get_username() == "reviewer"
    artifact = EditionArtifact.objects.get(edition=landed)
    assert artifact.payload["block_ids"] == [
        str(block.id) for block in landed.blocks.order_by("sequence")
    ]
    assert not PipelineRun.objects.filter(stage=PipelineRun.Stage.PUBLISH).exists()

    again = import_bundle(bundle, origin="laptop")

    assert again["imported"] == []
    assert again["skipped"] == ["book-en", "book-uk"]


def test_retired_artifacts_stay_behind_unless_a_finding_still_names_them():
    edition = build_edition(slug="book-en")
    chapter = edition.chapters.get()
    run = edition.pipeline_runs.get(stage=PipelineRun.Stage.SENTENCES)
    current = EditionArtifact.objects.get(edition=edition)
    retired = EditionArtifact.objects.create(
        edition=edition,
        chapter=chapter,
        pipeline_run=run,
        kind=EditionArtifact.Kind.SENTENCE_ALIGNMENT,
        input_hash="1" * 64,
        processor_version="align-v1",
        payload={"pairs": ["stale"] * 1000},
        is_current=False,
    )
    still_named = EditionArtifact.objects.create(
        edition=edition,
        chapter=chapter,
        pipeline_run=run,
        kind=EditionArtifact.Kind.SOURCE_QA,
        input_hash="2" * 64,
        processor_version="qa-v1",
        payload={"findings": 1},
        is_current=False,
    )
    finding = TextQualityFinding.objects.get(edition=edition)
    finding.artifact = still_named
    finding.save(update_fields=["artifact"])

    manifest = json.loads(zipfile.ZipFile(io.BytesIO(export_bundle(edition))).read(MANIFEST_NAME))
    carried = {row["id"] for row in manifest["editions"][0]["artifacts"]}
    assert carried == {str(current.id), str(still_named.id)}

    # Source and target share a database here, so landing the bundle shows
    # what happens to a retired artifact an earlier promotion left behind.
    result = import_bundle(export_bundle(edition), origin="laptop")

    assert result["imported"] == ["book-en"]
    assert not EditionArtifact.objects.filter(id=retired.id).exists()
    assert EditionArtifact.objects.filter(id=still_named.id).exists()
    finding.refresh_from_db()
    assert finding.artifact_id == still_named.id


def test_a_changed_edition_replaces_what_the_last_promotion_left():
    original = build_edition(slug="book-en")
    first = export_bundle(original)
    import_bundle(first, origin="laptop")
    landed = Edition.objects.get(id=original.id)
    # The target published it and ran its own publication; both must survive.
    landed.status = Edition.Status.PUBLISHED
    landed.published_book_id = uuid.uuid4()
    landed.save(update_fields=["status", "published_book_id"])
    own_publish = PipelineRun.objects.create(
        edition=landed,
        stage=PipelineRun.Stage.PUBLISH,
        status=PipelineRun.Status.SUCCEEDED,
        idempotency_key=f"{landed.id}:publish:target",
        processor_version="0.2.0",
        input_hash="c" * 64,
    )

    block = original.blocks.get(block_id="b1")
    block.text = "Paragraph 1, corrected."
    block.save(update_fields=["text"])
    original.title = "Travelling Book, second edition"
    original.save(update_fields=["title"])
    second = export_bundle(original)
    assert bundle_hash(second) != bundle_hash(first)
    # Source and target share a database here, so a row only the target has
    # is added once the bundle is sealed.
    stale_block = ContentBlock.objects.create(
        edition=landed,
        chapter=landed.chapters.get(),
        block_id="b-target-only",
        sequence=99,
        block_type="paragraph",
        text="Only the target had this.",
    )

    result = import_bundle(second, origin="laptop")

    assert result["imported"] == ["book-en"]
    landed.refresh_from_db()
    assert landed.title == "Travelling Book, second edition"
    assert landed.status == Edition.Status.PUBLISHED
    assert landed.published_book_id is not None
    assert landed.blocks.get(block_id="b1").text == "Paragraph 1, corrected."
    assert not ContentBlock.objects.filter(id=stale_block.id).exists()
    assert PipelineRun.objects.filter(id=own_publish.id).exists()


def test_a_slug_held_by_a_different_edition_refuses_the_whole_bundle():
    original = build_edition(slug="book-en")
    original_id = original.id
    bundle = export_bundle(original)
    wipe(original)
    squatter = build_edition(slug="book-en")

    with pytest.raises(PromotionError, match="already uses the slug book-en"):
        import_bundle(bundle)

    assert Edition.objects.get(slug="book-en").id == squatter.id
    assert not Edition.objects.filter(id=original_id).exists()


def test_a_bundle_from_another_schema_is_refused_before_anything_is_written():
    original = build_edition(slug="book-en")
    manifest = manifest_of(export_bundle(original))
    wipe(original)

    with pytest.raises(PromotionError, match="Bundle schema 99"):
        import_bundle(rebundle({**manifest, "bundle_schema_version": 99}))
    with pytest.raises(PromotionError, match="not an edition bundle"):
        import_bundle(b"not a zip")
    assert not Edition.objects.exists()


def test_a_bundle_from_another_catalog_migration_is_imported():
    original = build_edition(slug="book-en", with_file=False)
    original_id = original.id
    manifest = manifest_of(export_bundle(original))
    wipe(original)

    result = import_bundle(rebundle({**manifest, "catalog_migration": "0099_unrelated"}))

    assert result["imported"] == ["book-en"]
    assert Edition.objects.get(id=original_id).blocks.exists()


def test_reimport_repairs_divergent_content_even_when_the_receipt_matches(monkeypatch):
    edition = build_edition(slug="repair-en", with_file=False)
    bundle = export_bundle(edition)
    assert import_bundle(bundle)["imported"] == [edition.slug]
    block = edition.blocks.first()
    edition.blocks.filter(id=block.id).update(text="An edit made on the receiving side.")
    written = {}
    upsert = promotion._upsert

    def count_writes(model, rows, fields):
        if rows:
            written[model] = [row["id"] for row in rows]
        upsert(model, rows, fields)

    monkeypatch.setattr(promotion, "_upsert", count_writes)

    landed = import_bundle(bundle)

    assert landed["imported"] == [edition.slug]
    assert written == {ContentBlock: [str(block.id)]}
    assert edition.blocks.get(id=block.id).text == block.text
    assert import_bundle(bundle)["skipped"] == [edition.slug]


@pytest.mark.parametrize("source_changed", [False, True])
def test_a_translation_can_keep_an_existing_source_at_the_required_text_revision(source_changed):
    source = build_edition(slug="preserved-en", status=Edition.Status.PUBLISHED)
    derived = build_edition(
        slug="preserved-uk",
        work=source.work,
        source_edition=source,
        edition_type=Edition.EditionType.MACHINE_TRANSLATION,
        with_file=False,
    )
    bundle = export_bundle(derived, preserve_sources={str(source.id)})
    original_file_name = source.source_file.name
    wipe(derived)
    source.refresh_from_db()
    source.description = "An editorial change just on the receiving side."
    source.save(update_fields=["description"])
    if source_changed:
        source.blocks.update(text="A different source revision.")
        with pytest.raises(PromotionError, match="Wait for the source text"):
            import_bundle(bundle)
        assert not Edition.objects.filter(slug=derived.slug).exists()
    else:
        assert import_bundle(bundle)["imported"] == [derived.slug]
    source.refresh_from_db()
    assert source.description == "An editorial change just on the receiving side."
    assert source.source_file.name == original_file_name


def test_compatibility_requires_the_same_bundle_schema():
    ours = capabilities()

    assert compatibility_problem(ours) == ""
    assert "bundle schema 0" in compatibility_problem({**ours, "bundle_schema_version": 0})
    assert compatibility_problem({**ours, "catalog_migration": "0099_unrelated"}) == ""


def test_capabilities_describe_what_this_environment_holds():
    original = build_edition(slug="book-en")
    original.promotion_fingerprint = "f" * 64
    original.save(update_fields=["promotion_fingerprint"])

    described = capabilities(["book-en", "missing"])

    assert described["bundle_schema_version"] == BUNDLE_SCHEMA_VERSION
    assert described["catalog_migration"] == promotion.catalog_migration()
    assert described["editions"] == {
        "book-en": {
            "id": str(original.id),
            "status": "ready",
            "source_sha256": "a" * 64,
            "promotion_fingerprint": "f" * 64,
        }
    }


# --------------------------------------------------------------------------
# The target's endpoints.


def test_the_endpoints_take_the_deployed_promotion_token_only(monkeypatch):
    client = APIClient()

    assert client.get(reverse("promotion-capabilities")).status_code == 403
    wrong = {next(iter(AUTH)): "not-it"}
    assert client.get(reverse("promotion-capabilities"), **wrong).status_code == 403
    response = client.get(reverse("promotion-capabilities"), {"slug": ["book-en"]}, **AUTH)
    assert response.status_code == 200
    assert response.json()["bundle_schema_version"] == BUNDLE_SCHEMA_VERSION

    monkeypatch.setenv("ALMONIUM_STUDIO_PROMOTION_TOKEN", "")
    assert client.get(reverse("promotion-capabilities"), **AUTH).status_code == 403, (
        "an environment deployed without a token accepts nobody"
    )


def test_the_import_endpoint_lands_the_bundle_and_queues_publication_in_order(monkeypatch):
    original = build_edition(slug="book-en")
    translation = build_edition(
        slug="book-uk",
        work=original.work,
        source_edition=original,
        edition_type=Edition.EditionType.MACHINE_TRANSLATION,
        with_file=False,
    )
    original_id, translation_id = original.id, translation.id
    bundle = export_bundle(translation)
    wipe(translation)
    wipe(original)
    queued: list[list[str]] = []

    class FakeChain:
        def __init__(self, *signatures):
            self.signatures = signatures

        def apply_async(self):
            queued.append([signature.args[0] for signature in self.signatures])

    monkeypatch.setattr("celery.chain", FakeChain)
    client = APIClient()

    response = client.post(
        reverse("promotion-import"),
        {"bundle": ContentFile(bundle, name="book-uk.zip"), "publish": "true"},
        format="multipart",
        **AUTH,
    )

    assert response.status_code == 200, response.content
    body = response.json()
    assert body["imported"] == ["book-en", "book-uk"]
    assert body["publish_queued"] == ["book-en", "book-uk"]
    assert queued == [[str(original_id), str(translation_id)]]
    assert Edition.objects.get(id=translation_id).source_edition_id == original_id


def test_the_import_endpoint_explains_a_refusal():
    client = APIClient()

    missing = client.post(reverse("promotion-import"), {}, format="multipart", **AUTH)
    garbage = client.post(
        reverse("promotion-import"),
        {"bundle": ContentFile(b"nope", name="x.zip")},
        format="multipart",
        **AUTH,
    )

    assert missing.status_code == 400
    assert missing.json() == {"message": "An edition bundle is required."}
    assert garbage.status_code == 400
    assert garbage.json() == {"message": "This is not an edition bundle."}


# --------------------------------------------------------------------------
# The source's page and task.


def test_the_page_offers_promotion_and_the_form_queues_a_run(monkeypatch):
    staff = make_user("staff", staff=True)
    edition = build_edition(slug="book-en")
    client = Client()
    client.force_login(staff)

    page = client.get(reverse("catalog:edition-detail", args=[edition.id]))
    assert page.status_code == 200
    assert b"No promotion targets are configured" in page.content

    monkeypatch.setenv("ALMONIUM_STUDIO_PROMOTION_TARGETS", "staging=https://staging.example.test")
    monkeypatch.setenv("ALMONIUM_STUDIO_PROMOTION_TOKEN_STAGING", "secret")
    page = client.get(reverse("catalog:edition-detail", args=[edition.id]))
    assert b"staging \xc2\xb7 https://staging.example.test" in page.content
    assert b"Never promoted" in page.content

    queued: list[tuple] = []
    monkeypatch.setattr(
        "almonium_studio.publishing.tasks.promote_edition.delay",
        lambda run_id, publish: queued.append((run_id, publish)),
    )
    response = client.post(
        reverse("catalog:promote-edition", args=[edition.id]),
        {"target": "staging", "publish": "on"},
    )

    assert response.status_code == 302
    run = PipelineRun.objects.get(stage=PipelineRun.Stage.PROMOTE)
    assert run.edition_id == edition.id
    assert run.summary == {
        "target": "staging",
        "target_url": "https://staging.example.test",
        "publish": True,
    }
    assert queued == [(str(run.id), True)]
    page = client.get(reverse("catalog:edition-detail", args=[edition.id]))
    assert b"Last: staging" in page.content


def test_the_page_lists_promotion_runs_newest_first(staging_target):
    """The run list is an aggregate query, which drops Meta.ordering; the page
    orders it itself so "Last:" and the history are not in insertion order."""

    staff = make_user("staff", staff=True)
    edition = build_edition(slug="book-en")
    now = timezone.now()
    for hours_ago, error in ((2, "second"), (1, "newest"), (3, "oldest")):
        run = PipelineRun.objects.create(
            edition=edition,
            stage=PipelineRun.Stage.PROMOTE,
            status=PipelineRun.Status.FAILED,
            idempotency_key=f"promote-{error}",
            summary={"target": "staging", "target_url": staging_target.base_url},
            error=error,
        )
        PipelineRun.objects.filter(id=run.id).update(
            created_at=now - timezone.timedelta(hours=hours_ago)
        )
    client = Client()
    client.force_login(staff)

    page = client.get(reverse("catalog:edition-detail", args=[edition.id]))

    assert [run.error for run in page.context["promotion_runs"]] == ["newest", "second", "oldest"]
    history = page.context["recent_pipeline_runs"] + page.context["older_pipeline_runs"]
    assert [run.error for run in history if run.error] == ["newest", "second", "oldest"]


def test_the_form_refuses_a_blocked_edition_and_an_unknown_target(monkeypatch, staging_target):
    staff = make_user("staff", staff=True)
    edition = build_edition(slug="book-en", status=Edition.Status.REVIEW)
    client = Client()
    client.force_login(staff)
    monkeypatch.setattr(
        "almonium_studio.publishing.tasks.promote_edition.delay",
        lambda *args, **kwargs: pytest.fail("nothing should be queued"),
    )

    client.post(reverse("catalog:promote-edition", args=[edition.id]), {"target": "staging"})
    edition.status = Edition.Status.READY
    edition.save(update_fields=["status"])
    client.post(reverse("catalog:promote-edition", args=[edition.id]), {"target": "prod"})

    assert not PipelineRun.objects.filter(stage=PipelineRun.Stage.PROMOTE).exists()


class FakeClient:
    remote: dict = {}
    pushed: list[dict] = []
    fail_push: str = ""

    def __init__(self, target):
        self.target = target

    def capabilities(self, slugs):
        return {**capabilities(slugs), **self.remote}

    def push(self, bundle, *, file_name, publish):
        if self.fail_push:
            raise PromotionError(self.fail_push)
        self.pushed.append({"file_name": file_name, "publish": publish, "size": len(bundle)})
        return {"imported": ["book-en"], "skipped": [], "publish_queued": ["book-en"]}


def promotion_run(edition: Edition, target: PromotionTarget, *, publish=True) -> PipelineRun:
    return PipelineRun.objects.create(
        edition=edition,
        stage=PipelineRun.Stage.PROMOTE,
        processor_version="0.2.0",
        input_hash="",
        idempotency_key=f"{edition.id}:promote:{target.name}:{uuid.uuid4().hex}",
        summary={"target": target.name, "target_url": target.base_url, "publish": publish},
    )


@pytest.fixture
def fake_client(monkeypatch):
    FakeClient.remote = {}
    FakeClient.pushed = []
    FakeClient.fail_push = ""
    monkeypatch.setattr("almonium_studio.publishing.tasks.PromotionClient", FakeClient)
    return FakeClient


def test_the_task_checks_the_target_then_pushes_and_records_the_answer(fake_client, staging_target):
    fake_client.remote = {"catalog_migration": "0099_unrelated"}
    edition = build_edition(slug="book-en")
    run = promotion_run(edition, staging_target)

    promote_edition(str(run.id), publish=True)

    run.refresh_from_db()
    assert run.status == PipelineRun.Status.SUCCEEDED
    assert len(run.input_hash) == 64
    assert run.summary["result"]["imported"] == ["book-en"]
    assert run.summary["bundle_bytes"] == fake_client.pushed[0]["size"]
    assert fake_client.pushed[0] == {
        "file_name": "book-en.zip",
        "publish": True,
        "size": run.summary["bundle_bytes"],
    }
    assert run.summary_note == (
        "to staging · copied book-en · publication queued there for book-en"
    )


def test_the_task_refuses_a_target_on_another_bundle_schema_without_sending_anything(
    fake_client, staging_target
):
    fake_client.remote = {"bundle_schema_version": 99}
    edition = build_edition(slug="book-en")
    run = promotion_run(edition, staging_target)

    with pytest.raises(PromotionError):
        promote_edition(str(run.id), publish=False)

    run.refresh_from_db()
    assert run.status == PipelineRun.Status.FAILED
    assert "bundle schema 99" in run.error
    assert fake_client.pushed == []


def test_the_task_records_what_the_target_answered_when_it_refuses(fake_client, staging_target):
    fake_client.fail_push = "Promotion to staging failed with HTTP 400 (slug taken)."
    edition = build_edition(slug="book-en")
    run = promotion_run(edition, staging_target)

    with pytest.raises(PromotionError):
        promote_edition(str(run.id), publish=False)

    run.refresh_from_db()
    assert run.status == PipelineRun.Status.FAILED
    assert run.error == "Promotion to staging failed with HTTP 400 (slug taken)."


# --------------------------------------------------------------------------
# The wire.


def test_the_client_names_the_target_and_the_reason_when_the_wire_fails(monkeypatch):
    from urllib.error import HTTPError, URLError

    from almonium_studio.publishing import promotion_client

    target = PromotionTarget(name="staging", base_url="https://staging.example.test/", token="t")
    client = promotion_client.PromotionClient(target)

    def hang(request, timeout=None):
        # urllib stores header names capitalized.
        assert request.get_header(TOKEN_HEADER.capitalize()) == "t"
        raise URLError(TimeoutError("timed out"))

    monkeypatch.setattr(promotion_client, "urlopen", hang)
    with pytest.raises(PromotionError) as failure:
        client.capabilities(["book-en"])
    assert str(failure.value) == (
        "Could not ask staging what it runs: staging.example.test did not answer within 15s."
    )

    def refuse(code, body=b'{"message": "no"}'):
        def opener(request, timeout=None):
            raise HTTPError(request.full_url, code, "", {}, io.BytesIO(body))

        return opener

    monkeypatch.setattr(promotion_client, "urlopen", refuse(401))
    with pytest.raises(PromotionError, match="staging rejected the token \\(HTTP 401\\)"):
        client.push(b"zip", file_name="book-en.zip", publish=False)
    # A build without the endpoint answers with Django's own page, not JSON.
    monkeypatch.setattr(promotion_client, "urlopen", refuse(404, b"<h1>Not Found</h1>"))
    with pytest.raises(PromotionError, match="does not run a build with promotion support yet"):
        client.push(b"zip", file_name="book-en.zip", publish=False)
    monkeypatch.setattr(promotion_client, "urlopen", refuse(400))
    with pytest.raises(PromotionError, match="Promotion to staging failed with HTTP 400 \\(no\\)"):
        client.push(b"zip", file_name="book-en.zip", publish=False)


def test_the_client_posts_the_bundle_as_multipart_with_the_publish_flag(monkeypatch):
    from almonium_studio.publishing import promotion_client

    target = PromotionTarget(name="staging", base_url="https://staging.example.test", token="t")
    seen = {}

    class Answer:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self):
            return b'{"imported": ["book-en"], "skipped": []}'

    def capture(request, timeout=None):
        seen["url"] = request.full_url
        seen["content_type"] = request.get_header("Content-type")
        seen["body"] = request.data
        seen["timeout"] = timeout
        return Answer()

    monkeypatch.setattr(promotion_client, "urlopen", capture)

    answer = promotion_client.PromotionClient(target).push(
        b"PK-bytes", file_name="book-en.zip", publish=True
    )

    assert answer == {"imported": ["book-en"], "skipped": []}
    assert seen["url"] == "https://staging.example.test/api/v1/internal/promotions/"
    assert seen["content_type"].startswith("multipart/form-data; boundary=")
    assert seen["timeout"] == promotion_client.IMPORT_TIMEOUT_SECONDS
    assert b'name="publish"\r\n\r\ntrue\r\n' in seen["body"]
    assert b'name="bundle"; filename="book-en.zip"' in seen["body"]
    assert b"PK-bytes" in seen["body"]


def test_a_task_for_a_target_this_environment_no_longer_knows_fails_plainly(fake_client):
    edition = build_edition(slug="book-en")
    run = promotion_run(
        edition, PromotionTarget(name="gone", base_url="https://gone.example.test", token="x")
    )

    with pytest.raises(PromotionError, match="No promotion target named 'gone'"):
        promote_edition(str(run.id), publish=False)

    run.refresh_from_db()
    assert run.status == PipelineRun.Status.FAILED
    assert fake_client.pushed == []


def test_targets_come_from_the_environment_and_need_their_token(monkeypatch):
    from almonium_studio.publishing.promotion import promotion_target, promotion_targets

    monkeypatch.setenv(
        "ALMONIUM_STUDIO_PROMOTION_TARGETS",
        " staging = https://staging.example.test/ , prod=https://books.example.test, broken",
    )
    monkeypatch.setenv("ALMONIUM_STUDIO_PROMOTION_TOKEN_STAGING", "s")

    assert promotion_targets() == [
        PromotionTarget(name="staging", base_url="https://staging.example.test", token="s")
    ], "prod has no token here, so this environment cannot push to it"
    assert promotion_target("prod") is None
    assert promotion_target("staging").token == "s"


# --------------------------------------------------------------------------
# Pulling from an environment that cannot push here.


def test_in_flight_pipeline_runs_do_not_travel_in_a_promotion_bundle():
    edition = build_edition(slug="live-factory-en")
    done = PipelineRun.objects.create(
        edition=edition,
        stage=PipelineRun.Stage.ADAPT,
        status=PipelineRun.Status.SUCCEEDED,
        idempotency_key="done-adapt",
        processor_version="production-v1",
    )
    active = PipelineRun.objects.create(
        edition=edition,
        stage=PipelineRun.Stage.ADAPT,
        status=PipelineRun.Status.RUNNING,
        idempotency_key="live-adapt",
        processor_version="production-v1",
    )
    queued = PipelineRun.objects.create(
        edition=edition,
        stage=PipelineRun.Stage.ADAPT,
        status=PipelineRun.Status.QUEUED,
        idempotency_key="queued-adapt",
        processor_version="production-v1",
    )

    manifest, _ = promotion._read_manifest(promotion.export_bundle(edition))
    exported_ids = {row["id"] for row in manifest["editions"][0]["pipeline_runs"]}

    assert str(done.id) in exported_ids
    assert str(active.id) not in exported_ids
    assert str(queued.id) not in exported_ids


def test_the_export_listing_offers_what_may_leave_and_names_each_source():
    original = build_edition(slug="book-en")
    translation = build_edition(
        slug="book-uk",
        work=original.work,
        source_edition=original,
        edition_type=Edition.EditionType.MACHINE_TRANSLATION,
        with_file=False,
    )
    build_edition(slug="draft-fr", status=Edition.Status.REVIEW)
    private = build_edition(slug="private-de")
    private.work.visibility = Work.Visibility.PRIVATE
    private.work.save(update_fields=["visibility"])
    Edition.objects.filter(id__in=[original.id, private.id]).update(keep_unpublished=True)
    client = APIClient()

    assert client.get(reverse("promotion-exports")).status_code == 403
    response = client.get(reverse("promotion-exports"), **AUTH)

    assert response.status_code == 200
    body = response.json()
    assert body["bundle_schema_version"] == BUNDLE_SCHEMA_VERSION
    assert body["catalog_migration"] == promotion.catalog_migration()
    assert body["held_editions"] == [str(original.id)]
    assert [
        {k: v for k, v in entry.items() if k != "changed_at"} for entry in body["editions"]
    ] == [
        {
            "slug": "book-en",
            "id": str(original.id),
            "status": "ready",
            "language": "en",
            "source_edition": None,
            "awaiting_levels": False,
            "word_count": original.word_count,
        },
        {
            "slug": "book-uk",
            "id": str(translation.id),
            "status": "ready",
            "language": "uk",
            "source_edition": "book-en",
            "awaiting_levels": False,
            "word_count": translation.word_count,
        },
    ]
    assert all(entry.get("changed_at") for entry in body["editions"])


def live_arrival(slug: str) -> Edition:
    """A book a reader opened as it arrived: published, fetched live, no level yet."""

    from almonium_studio.catalog.models import SourceDownload

    edition = build_edition(slug=slug, status=Edition.Status.PUBLISHED)
    Edition.objects.filter(pk=edition.pk).update(cefr_level=None)
    SourceDownload.objects.create(
        edition=edition,
        external_id=uuid.uuid4(),
        source_kind="gutenberg",
        source_page_url=f"https://www.gutenberg.org/ebooks/{slug}",
        download_url=f"https://www.gutenberg.org/ebooks/{slug}.epub3.images",
        status=SourceDownload.Status.DOWNLOADED,
        live=True,
    )
    return edition


def test_the_listing_marks_a_book_a_reader_opened_that_nobody_has_rated():
    waiting = live_arrival("opened-en")
    settling = live_arrival("settling-en")
    PipelineRun.objects.create(
        edition=settling,
        stage=PipelineRun.Stage.LEXICAL,
        status=PipelineRun.Status.RUNNING,
        processor_version="1",
        input_hash="",
        idempotency_key="settling:lexical",
    )
    rated = live_arrival("rated-en")
    Edition.objects.filter(pk=rated.pk).update(cefr_level="B2")

    marks = {
        entry["slug"]: entry["awaiting_levels"] for entry in promotion.export_listing()["editions"]
    }

    # a job still running there would be pulled half-done; a rated book needs nothing
    assert marks == {"opened-en": True, "settling-en": False, "rated-en": False}
    assert promotion.awaiting_levels([waiting.id]) == {waiting.id}


def test_a_landed_level_republishes_a_book_already_on_the_shelf(monkeypatch):
    from almonium_studio.publishing import gate

    edition = live_arrival("opened-en")
    untouched = build_edition(slug="settled-en", status=Edition.Status.PUBLISHED)
    for published in (edition, untouched):
        # what Almonium was last told is what each holds now
        published.refresh_from_db()
        published.pipeline_runs.filter(stage=PipelineRun.Stage.PUBLISH).update(
            input_hash=gate.publication_input_hash(published)
        )
    queued = []
    monkeypatch.setattr(
        "celery.canvas._chain.apply_async", lambda self, *a, **k: queued.append(self)
    )

    assert promotion.queue_publications(["opened-en", untouched.slug]) == []

    Edition.objects.filter(pk=edition.pk).update(cefr_level="B2")

    # the level the host judged changes what Almonium is told: the stand-in goes
    assert promotion.queue_publications(["opened-en", untouched.slug]) == ["opened-en"]
    assert len(queued) == 1


def test_promotion_does_not_queue_publication_of_a_held_source_or_its_translation():
    source = build_edition(slug="held-en")
    Edition.objects.filter(id=source.id).update(keep_unpublished=True)
    translation = build_edition(
        slug="held-uk",
        source_edition=source,
        edition_type=Edition.EditionType.MACHINE_TRANSLATION,
    )

    assert promotion.queue_publications([source.slug, translation.slug]) == []


def test_a_work_correction_queues_updates_for_its_published_siblings(monkeypatch):
    from almonium_studio.publishing.gate import publication_input_hash

    original = build_edition(slug="shared-work-en", status=Edition.Status.PUBLISHED)
    sibling = build_edition(
        slug="shared-work-uk",
        work=original.work,
        source_edition=original,
        edition_type=Edition.EditionType.MACHINE_TRANSLATION,
        status=Edition.Status.PUBLISHED,
        with_file=False,
    )
    for edition in (original, sibling):
        PipelineRun.objects.create(
            edition=edition,
            stage=PipelineRun.Stage.PUBLISH,
            status=PipelineRun.Status.SUCCEEDED,
            input_hash=publication_input_hash(edition),
            idempotency_key=f"{edition.id}:publish-previous",
        )
    queued = []
    monkeypatch.setattr(
        "celery.canvas._chain.apply_async", lambda self, *a, **k: queued.append(self)
    )
    original.work.adapts_to = "B1"
    original.work.save(update_fields=["adapts_to"])
    bundle = export_bundle(original)
    Work.objects.filter(id=original.work_id).update(adapts_to=None)

    result = import_bundle(bundle)

    assert promotion.queue_publications(
        result["imported"] + result["skipped"], changed_works=result["changed_works"]
    ) == [original.slug, sibling.slug]
    assert len(queued) == 1


def test_the_export_endpoint_serves_a_bundle_that_lands_or_says_why_not():
    original = build_edition(slug="book-en")
    original_id = original.id
    build_edition(slug="draft-fr", status=Edition.Status.REVIEW)
    client = APIClient()

    assert client.get(reverse("promotion-export", args=["book-en"])).status_code == 403
    response = client.get(reverse("promotion-export", args=["book-en"]), **AUTH)
    missing = client.get(reverse("promotion-export", args=["nope"]), **AUTH)
    blocked = client.get(reverse("promotion-export", args=["draft-fr"]), **AUTH)

    assert response.status_code == 200
    assert response["Content-Type"] == "application/zip"
    assert response["Content-Disposition"] == 'attachment; filename="book-en.zip"'
    bundle = response.content
    assert manifest_of(bundle)["edition_slug"] == "book-en"
    wipe(original)
    assert import_bundle(bundle)["imported"] == ["book-en"]
    assert Edition.objects.get(id=original_id).promoted_from
    assert missing.status_code == 404
    assert missing.json() == {"message": "No edition with slug nope."}
    assert blocked.status_code == 400
    assert "has not passed review yet" in blocked.json()["message"]


def test_the_client_lists_and_pulls_exports_and_relays_a_refusal(monkeypatch):
    from urllib.error import HTTPError

    from almonium_studio.publishing import promotion_client

    target = PromotionTarget(name="staging", base_url="https://staging.example.test", token="t")
    seen: list[dict] = []

    class Answer:
        def __init__(self, body):
            self.body = body

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self):
            return self.body

    def serve(request, timeout=None):
        seen.append({"url": request.full_url, "accept": request.get_header("Accept")})
        if request.full_url.endswith("/exports/"):
            return Answer(b'{"editions": []}')
        return Answer(b"PK-bytes")

    monkeypatch.setattr(promotion_client, "urlopen", serve)
    client = promotion_client.PromotionClient(target)

    assert client.exports() == {"editions": []}
    assert client.pull("book-en") == b"PK-bytes"
    assert seen == [
        {
            "url": "https://staging.example.test/api/v1/internal/promotions/exports/",
            "accept": "application/json",
        },
        {
            "url": "https://staging.example.test/api/v1/internal/promotions/exports/book-en/",
            "accept": "application/zip, */*",
        },
    ]

    def refuse(body):
        def opener(request, timeout=None):
            raise HTTPError(request.full_url, 404, "", {}, io.BytesIO(body))

        return opener

    monkeypatch.setattr(
        promotion_client, "urlopen", refuse(b'{"message": "No edition with slug x."}')
    )
    with pytest.raises(
        PromotionError, match="Pulling x from staging failed: No edition with slug x"
    ):
        client.pull("x")
    monkeypatch.setattr(promotion_client, "urlopen", refuse(b"<h1>Not Found</h1>"))
    with pytest.raises(PromotionError, match="does not run a build with promotion support yet"):
        client.pull("x")


class FakePuller:
    """Stands in for staging: offers what this test database holds, bundles it on request."""

    listing_overrides: dict = {}
    pulled: list[str] = []

    def __init__(self, target):
        self.target = target

    def exports(self):
        return {
            **promotion.export_listing(),
            "origin": "staging.example.test",
            **self.listing_overrides,
        }

    def pull(self, slug):
        self.pulled.append(slug)
        return export_bundle(Edition.objects.get(slug=slug))


@pytest.fixture
def fake_puller(monkeypatch, staging_target):
    FakePuller.listing_overrides = {}
    FakePuller.pulled = []
    monkeypatch.setattr(
        "almonium_studio.catalog.management.commands.pull_edition_bundle.PromotionClient",
        FakePuller,
    )
    return FakePuller


def test_pulling_everything_fetches_the_leaves_and_lands_their_sources_with_them(
    fake_puller, monkeypatch, tmp_path
):
    from django.core.management import call_command

    original = build_edition(slug="book-en")
    translation = build_edition(
        slug="book-uk",
        work=original.work,
        source_edition=original,
        edition_type=Edition.EditionType.MACHINE_TRANSLATION,
        with_file=False,
    )
    standalone = build_edition(slug="other-fr")
    build_edition(slug="draft-de", status=Edition.Status.REVIEW)
    ids = {"book-en": original.id, "book-uk": translation.id, "other-fr": standalone.id}
    # The bundles are built from the same database they land in, so forget the
    # editions between the fetch and the import as a fresh laptop would.
    real_pull = fake_puller.pull

    def pull_then_forget(self, slug):
        bundle = real_pull(self, slug)
        for item in reversed(promotion_chain(Edition.objects.get(slug=slug))):
            wipe(Edition.objects.get(id=item.id))
        return bundle

    monkeypatch.setattr(FakePuller, "pull", pull_then_forget)
    queued: list[list[str]] = []

    class FakeChain:
        def __init__(self, *signatures):
            self.signatures = signatures

        def apply_async(self):
            queued.append([signature.args[0] for signature in self.signatures])

    monkeypatch.setattr("celery.chain", FakeChain)
    out = io.StringIO()
    keep = tmp_path / "bundles"

    call_command(
        "pull_edition_bundle", "staging", "--all", "--publish", "--save", str(keep), stdout=out
    )

    assert fake_puller.pulled == ["book-uk", "other-fr"], "book-en arrives inside book-uk's bundle"
    assert out.getvalue().splitlines() == [
        "book-uk: imported book-en, book-uk; already current: nothing.",
        "other-fr: imported other-fr; already current: nothing.",
        "Publication queued for book-en, book-uk, other-fr.",
    ]
    assert {slug: Edition.objects.get(slug=slug).id for slug in ids} == ids
    assert Edition.objects.get(slug="book-uk").promoted_from == "staging.example.test"
    assert queued == [[str(ids["book-en"]), str(ids["book-uk"]), str(ids["other-fr"])]]
    assert sorted(path.name for path in keep.iterdir()) == ["book-uk.zip", "other-fr.zip"]


def test_pulling_refuses_before_fetching_when_the_ask_cannot_be_met(fake_puller, monkeypatch):
    from django.core.management import call_command

    build_edition(slug="book-en")

    with pytest.raises(CommandError, match="No promotion target named 'prod'"):
        call_command("pull_edition_bundle", "prod", "--all")
    with pytest.raises(CommandError, match="Name the editions to pull, or pass --all"):
        call_command("pull_edition_bundle", "staging")
    with pytest.raises(CommandError, match="staging does not offer nope; only reviewed"):
        call_command("pull_edition_bundle", "staging", "nope")
    fake_puller.listing_overrides = {"bundle_schema_version": BUNDLE_SCHEMA_VERSION + 1}
    with pytest.raises(CommandError, match="staging.example.test writes bundle schema"):
        call_command("pull_edition_bundle", "staging", "book-en")
    assert fake_puller.pulled == []

    # An edition made here, never promoted, has no fingerprint: the pull
    # overwrites it, and naming it twice pulls it once.
    fake_puller.listing_overrides = {"catalog_migration": "0099_unrelated"}
    out = io.StringIO()
    call_command("pull_edition_bundle", "staging", "book-en", "book-en", stdout=out)
    assert fake_puller.pulled == ["book-en"]
    assert out.getvalue() == "book-en: imported book-en; already current: nothing.\n"


def test_packing_alignment_evidence_keeps_wire_payload_and_replacement_clears_pack():
    from almonium_studio.alignment.alignment_evidence import pack_pending

    edition = build_edition(slug="book-en")
    artifact = EditionArtifact.objects.create(
        edition=edition,
        kind=EditionArtifact.Kind.SENTENCE_ALIGNMENT,
        input_hash="evidence",
        processor_version="offline-sentence-v10:test",
        payload={"groups": [], "model": "test"},
        is_current=True,
    )
    before = promotion.build_manifest(edition)
    artifact.payload = {"groups": [1], "model": "test"}
    artifact.save(update_fields=["payload"])
    changed = export_bundle(edition)
    artifact.payload = {"groups": [], "model": "test"}
    artifact.save(update_fields=["payload"])
    pack_pending()
    artifact.refresh_from_db()
    assert artifact.evidence_pack_id
    after = promotion.build_manifest(edition)
    assert after["editions"] == before["editions"]
    assert after["bundle_hash"] == before["bundle_hash"]

    import_bundle(changed, origin="laptop")
    artifact.refresh_from_db()
    assert artifact.payload == {"groups": [1], "model": "test"}
    assert artifact.evidence_pack_id is None


@pytest.mark.parametrize("source_changed", [False, True])
def test_a_source_reference_reuses_matching_text_without_sending_the_source(source_changed):
    source = build_edition(slug="reference-en", status=Edition.Status.PUBLISHED)
    derived = build_edition(
        slug="reference-uk",
        work=source.work,
        source_edition=source,
        edition_type=Edition.EditionType.MACHINE_TRANSLATION,
        with_file=False,
    )
    bundle, manifest = promotion.export_bundle_with_manifest(
        derived, reference_sources={str(source.id)}
    )
    assert [item["edition"]["slug"] for item in manifest["editions"]] == [derived.slug]
    assert [item["slug"] for item in manifest["source_references"]] == [source.slug]
    with zipfile.ZipFile(io.BytesIO(bundle)) as archive:
        assert archive.namelist() == [MANIFEST_NAME]

    wipe(derived)
    if source_changed:
        source.blocks.update(text="The source's text was changed on this peer.")
        with pytest.raises(PromotionError, match="Wait for the source text"):
            import_bundle(bundle)
        assert not Edition.objects.filter(slug=derived.slug).exists()
    else:
        source_before = promotion.build_manifest(source)["editions"]
        result = import_bundle(bundle)
        assert result["imported"] == [derived.slug]
        assert promotion.build_manifest(source)["editions"] == source_before
        assert Edition.objects.get(slug=derived.slug).source_edition_id == source.id


def test_piece_bundle_reuses_installed_chapters_evidence_and_source_file():
    edition = build_edition(slug="chapter-transfer-en", status=Edition.Status.PUBLISHED)
    first = edition.chapters.get()
    second = Chapter.objects.create(edition=edition, sequence=2, title="Two")
    unchanged = ContentBlock.objects.create(
        edition=edition, chapter=second, block_id="two", sequence=1, text="Chapter two."
    )
    original = export_bundle(edition)
    inventory = promotion.piece_inventory(edition.slug)
    changed = edition.blocks.filter(chapter=first).order_by("sequence").first()
    removed = edition.blocks.filter(chapter=first).order_by("sequence").last()
    changed_id, removed_id = changed.id, removed.id
    edition.blocks.filter(id=changed_id).update(text="Revised paragraph.")
    removed.delete()

    bundle, snapshot = promotion.export_bundle_with_manifest(edition, inventory=inventory)
    wire = manifest_of(bundle)
    assert wire["bundle_schema_version"] == promotion.PIECE_BUNDLE_SCHEMA_VERSION
    assert f"chapter/{second.id}" in wire["reused_pieces"]
    assert wire["source_file_reused"]
    assert {row["chapter_id"] for row in wire["editions"][0]["blocks"]} == {str(first.id)}
    assert not wire["editions"][0]["pipeline_runs"]
    assert not wire["editions"][0]["artifacts"]
    with zipfile.ZipFile(io.BytesIO(bundle)) as archive:
        assert archive.namelist() == [MANIFEST_NAME]

    import_bundle(original)
    original_file = edition.source_file.name
    result = import_bundle(bundle)
    expected = promotion.edition_content_fingerprint(snapshot["editions"][-1])
    assert result["fingerprints"] == {str(edition.id): expected}
    assert edition.blocks.get(id=changed_id).text == "Revised paragraph."
    assert not edition.blocks.filter(id=removed_id).exists()
    assert edition.blocks.get(id=unchanged.id).text == unchanged.text
    edition.refresh_from_db()
    assert edition.source_file.name == original_file
    assert import_bundle(bundle)["skipped"] == [edition.slug]


def test_reused_piece_race_leaves_destination_unchanged():
    edition = build_edition(slug="late-edit-en", status=Edition.Status.PUBLISHED, with_file=False)
    inventory = promotion.piece_inventory(edition.slug)
    edition.title = "Title to import"
    edition.save(update_fields=["title"])
    delta, _ = promotion.export_bundle_with_manifest(edition, inventory=inventory)
    Edition.objects.filter(pk=edition.pk).update(title="Title before import")
    edition.blocks.update(text="Destination changed since inventory.")
    response = APIClient().post(
        reverse("promotion-import"),
        {"bundle": ContentFile(delta, name="edition.zip")},
        format="multipart",
        **AUTH,
    )

    assert response.status_code == 409
    assert response.json()["code"] == promotion.PieceConflict.code
    edition.refresh_from_db()
    assert edition.title == "Title before import"
    assert set(edition.blocks.values_list("text", flat=True)) == {
        "Destination changed since inventory."
    }


def test_sentence_alignment_changes_reuse_other_pairs_in_the_same_chapter():
    edition = build_edition(
        slug="alignment-pieces-en", status=Edition.Status.PUBLISHED, with_file=False
    )
    chapter = edition.chapters.get()
    artifacts = []
    for language in ("de", "es"):
        peer = Edition.objects.create(
            work=edition.work, slug=f"alignment-pieces-{language}", language=language
        )
        run = PipelineRun.objects.create(
            edition=edition,
            stage=PipelineRun.Stage.SENTENCES,
            status=PipelineRun.Status.SUCCEEDED,
            idempotency_key=f"align-{language}",
            summary={"secondary_id": str(peer.id)},
        )
        artifacts.append(
            EditionArtifact.objects.create(
                edition=edition,
                chapter=chapter,
                pipeline_run=run,
                kind=EditionArtifact.Kind.SENTENCE_ALIGNMENT,
                input_hash=language,
                processor_version="offline-sentence-v10",
                payload={"groups": [[1, 1]]},
            )
        )
    inventory = promotion.piece_inventory(edition.slug)
    changed, unchanged = artifacts
    EditionArtifact.objects.filter(id=changed.id).update(payload={"groups": [[1, 2]]})
    bundle, _ = promotion.export_bundle_with_manifest(edition, inventory=inventory)
    wire = manifest_of(bundle)

    assert [row["id"] for row in wire["editions"][0]["artifacts"]] == [str(changed.id)]
    secondary_id = unchanged.pipeline_run.summary["secondary_id"]
    assert f"sentence_alignment/{secondary_id}/{chapter.id}" in wire["reused_pieces"]


def test_piece_inventory_is_public_and_token_protected():
    edition = build_edition(slug="inventory-en", status=Edition.Status.PUBLISHED)
    url = reverse("promotion-capabilities")
    client = APIClient()
    assert client.get(url, {"piece_slug": edition.slug}).status_code == 403
    response = client.get(url, {"piece_slug": edition.slug}, **AUTH)
    assert response.status_code == 200
    assert response.json()["id"] == str(edition.id)
    edition.work.visibility = Work.Visibility.PRIVATE
    edition.work.save(update_fields=["visibility"])
    assert client.get(url, {"piece_slug": edition.slug}, **AUTH).json() == {}


def test_base_bundle_version_cannot_silently_accept_piece_references():
    edition = build_edition(slug="incompatible-pieces", with_file=False)
    manifest = manifest_of(export_bundle(edition))
    manifest["reused_pieces"] = {"chapter/1": "version"}
    with pytest.raises(PromotionError, match="require a piece bundle"):
        import_bundle(rebundle(manifest))
