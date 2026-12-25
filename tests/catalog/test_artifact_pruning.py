import uuid

import pytest

from almonium_studio.alignment.offline_sentence_alignment import processor_version
from almonium_studio.alignment.parallel_content import pair_hash
from almonium_studio.catalog.models import (
    Chapter,
    ContentBlock,
    Edition,
    EditionArtifact,
    PipelineRun,
    TextQualityFinding,
    Work,
)
from almonium_studio.difficulty.chapter_projections import (
    BOOK_VERSION,
    DIFFICULTY_VERSION,
    SUMMARY_VERSION,
)
from almonium_studio.storage import artifact_pruning

pytestmark = pytest.mark.django_db

KIND = EditionArtifact.Kind


@pytest.fixture
def book():
    """An original and its translation, one chapter of two paragraphs each."""

    work = Work.objects.create(slug="book", title="Book")
    original = Edition.objects.create(
        work=work, slug="original", language="en", parallel_role="canonical", status="published"
    )
    translation = Edition.objects.create(
        work=work,
        slug="translation",
        language="de",
        edition_type="machine_translation",
        source_edition=original,
        parallel_role="parallel",
        status="published",
    )
    groups = [uuid.uuid4(), uuid.uuid4()]
    blocks = {}
    for edition, texts in ((original, ("One.", "Two.")), (translation, ("Eins.", "Zwei."))):
        chapter = Chapter.objects.create(edition=edition, sequence=1, title="I")
        blocks[edition.slug] = [
            ContentBlock.objects.create(
                edition=edition,
                chapter=chapter,
                block_id=f"c1.p{index + 1}",
                sequence=index + 1,
                align_group=groups[index],
                text=text,
                sentences=[{"start": 0, "end": len(text)}],
            )
            for index, text in enumerate(texts)
        ]
    return original, translation, blocks


def artifact(edition, kind, version, *, input_hash=None, current=True, chapter=None, **payload):
    return EditionArtifact.objects.create(
        edition=edition,
        kind=kind,
        processor_version=version,
        input_hash=input_hash or uuid.uuid4().hex,
        is_current=current,
        chapter=chapter,
        payload=payload,
    )


def planned(result):
    return {str(artifact_id) for artifact_id in result.ids}


def test_alignments_of_live_pairs_and_every_models_reading_stay(book):
    original, translation, blocks = book
    served = processor_version()
    live = pair_hash(blocks["original"][0], blocks["translation"][0])
    kept = [
        artifact(original, KIND.SENTENCE_ALIGNMENT, served, input_hash=live),
        # retired, but its pair still exists: a re-run serves it from cache
        artifact(
            translation,
            KIND.SENTENCE_ALIGNMENT,
            served,
            input_hash=pair_hash(blocks["original"][1], blocks["translation"][1]),
            current=False,
        ),
        artifact(
            original,
            KIND.SENTENCE_ALIGNMENT,
            "sentence-adjudication-v1:claude-sonnet-5-5",
            input_hash=live,
            adjudication={"base": served},
        ),
        artifact(
            original,
            KIND.SENTENCE_ALIGNMENT,
            "sentence-adjudication-v1:gpt-6-astra",
            input_hash=live,
            adjudication={"base": served},
        ),
        artifact(original, KIND.SENTENCE_ALIGNMENT, "sentence-pair-v2:gpt-5", input_hash="old"),
    ]
    gone = [
        artifact(original, KIND.SENTENCE_ALIGNMENT, "offline-sentence-v9:abc", input_hash=live),
        artifact(original, KIND.SENTENCE_ALIGNMENT, served, input_hash="a-pair-that-changed"),
        artifact(
            original,
            KIND.SENTENCE_ALIGNMENT,
            "sentence-adjudication-v1:claude-sonnet-5-5",
            input_hash="other",
            adjudication={"base": "offline-sentence-v9:abc"},
        ),
    ]

    result = planned(artifact_pruning.plan())

    assert result == {str(row.id) for row in gone}
    assert not result & {str(row.id) for row in kept}


def test_a_pair_is_live_whichever_side_was_aligned_first(book):
    original, translation, blocks = book
    reverse = pair_hash(blocks["translation"][1], blocks["original"][1])
    row = artifact(translation, KIND.SENTENCE_ALIGNMENT, processor_version(), input_hash=reverse)

    assert str(row.id) not in planned(artifact_pruning.plan())


def test_replaced_projections_go_and_the_ones_readers_fall_back_to_stay(book):
    original, _, _ = book
    chapter = original.chapters.get()
    replaced_book = artifact(original, KIND.DIFFICULTY, BOOK_VERSION, current=False)
    current_book = artifact(original, KIND.DIFFICULTY, BOOK_VERSION)
    older = artifact(
        original,
        KIND.DIFFICULTY,
        DIFFICULTY_VERSION,
        current=False,
        chapter=chapter,
        complete=True,
        chapter_hash="h1",
        analysis_spec_hash="s",
    )
    older_summary = artifact(
        original,
        KIND.CHAPTER_SUMMARY,
        SUMMARY_VERSION,
        current=False,
        chapter=chapter,
        complete=True,
        chapter_hash="h1",
        analysis_spec_hash="s",
    )
    # the newest complete reading of the chapter, replaced but still what readers fall back to
    fallback = artifact(
        original,
        KIND.DIFFICULTY,
        DIFFICULTY_VERSION,
        current=False,
        chapter=chapter,
        complete=True,
        chapter_hash="h2",
        analysis_spec_hash="s",
    )
    fallback_summary = artifact(
        original,
        KIND.CHAPTER_SUMMARY,
        SUMMARY_VERSION,
        current=False,
        chapter=chapter,
        complete=True,
        chapter_hash="h2",
        analysis_spec_hash="s",
    )
    # the newest of all, incomplete: the staff notes read it
    newest = artifact(
        original,
        KIND.DIFFICULTY,
        DIFFICULTY_VERSION,
        current=False,
        chapter=chapter,
        complete=False,
        chapter_hash="h3",
        analysis_spec_hash="s",
    )
    EditionArtifact.objects.filter(id=older.id).update(created_at="2026-01-01T00:00:00Z")
    EditionArtifact.objects.filter(id=older_summary.id).update(created_at="2026-01-01T00:00:00Z")
    EditionArtifact.objects.filter(id=fallback.id).update(created_at="2026-02-01T00:00:00Z")
    EditionArtifact.objects.filter(id=fallback_summary.id).update(created_at="2026-02-01T00:00:00Z")

    result = planned(artifact_pruning.plan())

    assert str(replaced_book.id) in result
    assert str(older.id) in result
    assert str(older_summary.id) in result
    for row in (current_book, fallback, fallback_summary, newest):
        assert str(row.id) not in result


def test_a_reading_a_cleanup_run_names_stays(book):
    original, _, _ = book
    chapter = original.chapters.get()
    named = artifact(
        original,
        KIND.DIFFICULTY,
        DIFFICULTY_VERSION,
        current=False,
        chapter=chapter,
        complete=True,
        chapter_hash="h0",
        analysis_spec_hash="s",
    )
    EditionArtifact.objects.filter(id=named.id).update(created_at="2025-01-01T00:00:00Z")
    artifact(
        original,
        KIND.DIFFICULTY,
        DIFFICULTY_VERSION,
        current=False,
        chapter=chapter,
        complete=True,
        chapter_hash="h1",
        analysis_spec_hash="s",
    )
    PipelineRun.objects.create(
        edition=original,
        stage=PipelineRun.Stage.CHAPTER_ANALYSIS,
        idempotency_key="cleanup",
        summary={"page_cleanup": {"chapter_artifacts": [str(named.id)]}},
    )

    assert str(named.id) not in planned(artifact_pruning.plan())


def test_replaced_local_results_go_but_a_source_qa_a_finding_points_at_stays(book):
    original, _, _ = book
    words = artifact(original, KIND.USEFUL_WORDS, "lexical-v3", current=False)
    current_words = artifact(original, KIND.USEFUL_WORDS, "lexical-v3")
    plain_qa = artifact(original, KIND.SOURCE_QA, "source-qa-v5", current=False)
    cited_qa = artifact(original, KIND.SOURCE_QA, "source-qa-v5", current=False)
    TextQualityFinding.objects.create(
        edition=original,
        artifact=cited_qa,
        stable_block_id="c1.p1",
        input_hash="e" * 64,
        fingerprint="f" * 64,
        code="detached_initial",
        confidence=0.9,
        message="Looks detached.",
    )

    result = planned(artifact_pruning.plan())

    assert {str(words.id), str(plain_qa.id)} <= result
    assert str(current_words.id) not in result
    assert str(cited_qa.id) not in result


def test_prune_deletes_exactly_the_plan(book):
    original, _, _ = book
    gone = artifact(original, KIND.LEXICAL_PROFILE, "lexical-v3", current=False)
    stays = artifact(original, KIND.LEXICAL_PROFILE, "lexical-v3")

    result = artifact_pruning.plan()
    assert artifact_pruning.sizes(result)["replaced lexical profile"][0] == 1
    assert artifact_pruning.prune(result) == 1

    assert not EditionArtifact.objects.filter(id=gone.id).exists()
    assert EditionArtifact.objects.filter(id=stays.id).exists()


def test_alignment_evidence_packs_keep_live_payloads_and_drop_removed_members(book):
    from almonium_studio.alignment import alignment_evidence
    from almonium_studio.alignment.parallel_content import served_alignments
    from almonium_studio.catalog.models import AlignmentEvidencePack

    original, translation, blocks = book
    version = processor_version()
    live_hash = pair_hash(blocks["original"][0], blocks["translation"][0])
    base = artifact(
        original,
        KIND.SENTENCE_ALIGNMENT,
        version,
        input_hash=live_hash,
        chapter=original.chapters.get(),
        groups=[{"primary": [0], "secondary": [0], "certain": True}],
    )
    gone = artifact(
        original,
        KIND.SENTENCE_ALIGNMENT,
        version,
        chapter=original.chapters.get(),
        adjudication={"base": version, "model": "judge"},
        details="obsolete",
    )
    expected = served_alignments([original, translation], [live_hash])
    planned_before = planned(artifact_pruning.plan())
    counts = alignment_evidence.pack_pending(work_slug=original.work.slug)
    assert (counts.packs, counts.artifacts) == (1, 2)
    base.refresh_from_db()
    gone.refresh_from_db()
    assert base.payload == {}
    assert gone.payload == {"adjudication": {"base": version}}
    assert base.evidence_pack_id == gone.evidence_pack_id
    assert expected == served_alignments([original, translation], [live_hash])
    assert planned(artifact_pruning.plan()) == planned_before

    gone.delete()
    assert alignment_evidence.prune_packs() == 1
    assert AlignmentEvidencePack.objects.get().entries == 1
    assert alignment_evidence.unpack() == 1
    base.refresh_from_db()
    assert base.payload == {"groups": [{"primary": [0], "secondary": [0], "certain": True}]}
    assert base.evidence_pack_id is None
    assert not AlignmentEvidencePack.objects.exists()
