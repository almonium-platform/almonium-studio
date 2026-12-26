from __future__ import annotations

import importlib.metadata
import logging
import uuid

from celery import shared_task
from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from almonium_studio import __version__
from almonium_studio.catalog import book_lock
from almonium_studio.catalog.content_hashes import _edition_content_hash, _text_hash
from almonium_studio.catalog.models import (
    ContentBlock,
    Edition,
    EditionArtifact,
    PipelineRun,
    TextQualityFinding,
    Work,
)
from almonium_studio.jobs.heartbeat import heartbeat
from almonium_studio.processing.lexical import (
    LEXICAL_PROCESSOR_VERSION,
    LEXICAL_SCHEMA_VERSION,
    LexicalBlock,
    LexicalModelUnavailable,
    analyze_lexicon,
    lexical_runtime_signature,
)
from almonium_studio.processing.nlp import split_sentences
from almonium_studio.processing.punctuation import fold_punctuation
from almonium_studio.processing.source_qa import (
    SOURCE_QA_PROCESSOR_VERSION,
    SOURCE_QA_SCHEMA_VERSION,
    SourceQABlock,
    analyze_source_quality,
)
from almonium_studio.processing.word_counts import (
    WORD_COUNTS_SCHEMA_VERSION,
    WORD_COUNTS_VERSION,
    count_words,
)
from almonium_studio.publishing.gate import (
    publication_blocker,
    publication_description_hash,
    publication_stale,
)
from almonium_studio.publishing.tasks import publish_edition
from almonium_studio.spellings.spelling import measure as measure_spelling

logger = logging.getLogger(__name__)


@shared_task(acks_late=True)
def split_edition_sentences(edition_id: str) -> None:
    edition = Edition.objects.get(id=edition_id)
    spacy_model = settings.NLP_SPACY_MODELS.get(edition.language, "blank")
    input_hash = _text_hash(
        edition.source_sha256,
        edition.language,
        spacy_model,
        _edition_content_hash(edition),
    )
    run, _ = PipelineRun.objects.get_or_create(
        idempotency_key=f"{edition.id}:{input_hash}:sentences:{__version__}",
        defaults={
            "edition": edition,
            "stage": PipelineRun.Stage.SENTENCES,
            "processor_version": __version__,
            "input_hash": input_hash,
        },
    )
    if run.status == PipelineRun.Status.SUCCEEDED:
        return

    run.status = PipelineRun.Status.RUNNING
    run.started_at = timezone.now()
    run.error = ""
    run.save(update_fields=["status", "started_at", "error", "updated_at"])
    try:
        blocks = list(edition.blocks.exclude(text=""))
        sentence_count = 0
        updated_at = timezone.now()
        with heartbeat(run.id):  # a long book takes minutes (janitor.TEXT_JOB_SILENT)
            for block in blocks:
                offset = 0
                found = []
                for sentence in split_sentences(block.text, edition.language):
                    start = block.text.find(sentence, offset)
                    if start < 0:
                        start = offset
                    end = start + len(sentence)
                    found.append({"start": start, "end": end})
                    offset = end
                # spaCy gives a lone «, » or dialogue dash a sentence of its own (14% of French
                # sentences): each joins the sentence it belongs to (processing/punctuation.py).
                spans = [
                    {"id": f"{block.block_id}.s{sequence}", **span}
                    for sequence, span in enumerate(
                        fold_punctuation(block.text, found, edition.language), start=1
                    )
                ]
                sentence_count += len(spans)
                block.sentences = spans
                block.updated_at = updated_at
        with transaction.atomic():
            book_lock.take(edition)
            # Every writer of an edition's blocks takes them in id order first
            # (refresh_projections, the clean-ups). An UPDATE locks rows in the order it
            # finds them, so without this the two met half way and one was aborted: 73
            # deadlocks on 25 December 2026. A block whose text changed since it was read
            # keeps its sentences; the revision that changed it runs this again.
            current = dict(
                ContentBlock.objects.select_for_update(no_key=True)
                .filter(edition=edition)
                .order_by("id")
                .values_list("id", "text")
            )
            ContentBlock.objects.bulk_update(
                [block for block in blocks if current.get(block.id) == block.text],
                ["sentences", "updated_at"],
                batch_size=1000,
            )
        run.status = PipelineRun.Status.SUCCEEDED
        run.progress = 100
        run.finished_at = timezone.now()
        run.summary = {
            "blocks": len(blocks),
            "sentences": sentence_count,
            "spacy_model": spacy_model,
        }
        run.save(update_fields=["status", "progress", "finished_at", "summary", "updated_at"])
    except Exception as error:
        run.status = PipelineRun.Status.FAILED
        run.finished_at = timezone.now()
        run.error = str(error)[:10000]
        run.save(update_fields=["status", "finished_at", "error", "updated_at"])
        raise
    # The sentences are final: align this edition with its original (or, for an original,
    # every edition made from it). Its own queue and worker; never a reason to fail here.
    try:
        from almonium_studio.alignment.sentence_alignment_queue import queue_for

        queue_for(edition)
    except Exception:
        logger.exception("Could not queue sentence alignment for edition %s", edition.id)


@shared_task(acks_late=True)
def analyze_edition_lexicon(edition_id: str) -> None:
    """Persist non-blocking lexical artifacts for any normalized edition."""

    edition = Edition.objects.get(id=edition_id)
    from almonium_studio.dictionary.public_vocabulary import lexical_input_hash

    # Its spelling is counted here because this step follows every change of text; it needs
    # no lemmatizer, and a fault in it must not cost the edition its word counts.
    try:
        measure_spelling(edition)
    except Exception:
        logger.exception("Could not measure the spelling of edition %s", edition.id)
    try:
        runtime_signature = lexical_runtime_signature(edition.language)
    except LexicalModelUnavailable as error:
        _record_unanalyzable_lexicon(edition, error)
        return
    input_hash = lexical_input_hash(edition, runtime_signature)
    idempotency_key = f"{edition.id}:{input_hash}:lexical:{LEXICAL_PROCESSOR_VERSION}"
    run, _ = PipelineRun.objects.get_or_create(
        idempotency_key=idempotency_key,
        defaults={
            "edition": edition,
            "stage": PipelineRun.Stage.LEXICAL,
            "processor_version": LEXICAL_PROCESSOR_VERSION,
            "input_hash": input_hash,
        },
    )
    # The word counts have a version of their own: counting them differently must not
    # retire the useful words a reader is being served.
    versions = {
        EditionArtifact.Kind.LEXICAL_PROFILE: (LEXICAL_PROCESSOR_VERSION, LEXICAL_SCHEMA_VERSION),
        EditionArtifact.Kind.USEFUL_WORDS: (LEXICAL_PROCESSOR_VERSION, LEXICAL_SCHEMA_VERSION),
        EditionArtifact.Kind.WORD_COUNTS: (WORD_COUNTS_VERSION, WORD_COUNTS_SCHEMA_VERSION),
    }
    results = edition.artifacts.filter(kind__in=versions)
    of_this_text = Q()
    for kind, (version, _) in versions.items():
        of_this_text |= Q(kind=kind, processor_version=version, input_hash=input_hash)
    if run.status == PipelineRun.Status.SUCCEEDED and set(
        results.filter(of_this_text).values_list("kind", flat=True)
    ) == set(versions):
        with transaction.atomic():
            results.filter(is_current=True).exclude(of_this_text).update(is_current=False)
            results.filter(of_this_text, is_current=False).update(is_current=True)
        _announce_word_counts(edition)
        return

    run.status = PipelineRun.Status.RUNNING
    run.started_at = timezone.now()
    run.progress = 10
    run.error = ""
    run.save(update_fields=["status", "started_at", "progress", "error", "updated_at"])
    try:
        blocks = [
            LexicalBlock(
                block_id=block.block_id,
                chapter=block.chapter.sequence,
                text=block.text,
            )
            for block in edition.blocks.exclude(text="")
            .select_related("chapter")
            .order_by("chapter__sequence", "sequence")
        ]
        with heartbeat(run.id):  # a long book takes minutes (janitor.TEXT_JOB_SILENT)
            profile, useful_words, tally = analyze_lexicon(blocks, edition.language)
        payloads = {
            EditionArtifact.Kind.LEXICAL_PROFILE: profile,
            EditionArtifact.Kind.USEFUL_WORDS: useful_words,
            EditionArtifact.Kind.WORD_COUNTS: count_words(tally),
        }
        with transaction.atomic():
            results.filter(is_current=True).update(is_current=False)
            for kind, payload in payloads.items():
                version, schema_version = versions[kind]
                EditionArtifact.objects.update_or_create(
                    edition=edition,
                    kind=kind,
                    input_hash=input_hash,
                    processor_version=version,
                    defaults={
                        "pipeline_run": run,
                        "schema_version": schema_version,
                        "payload": payload,
                        "is_current": True,
                    },
                )
            run.status = PipelineRun.Status.SUCCEEDED
            run.progress = 100
            run.finished_at = timezone.now()
            run.summary = {
                "total_tokens": profile["total_tokens"],
                "distinct_lemmas": profile["distinct_lemmas"],
                "useful_words": len(useful_words["words"]),
                "runtime": runtime_signature,
            }
            run.save(
                update_fields=[
                    "status",
                    "progress",
                    "finished_at",
                    "summary",
                    "updated_at",
                ]
            )
    except Exception as error:
        run.status = PipelineRun.Status.FAILED
        run.finished_at = timezone.now()
        run.error = str(error)[:10000]
        run.save(update_fields=["status", "finished_at", "error", "updated_at"])
        raise
    _announce_word_counts(edition)


def _announce_word_counts(edition: Edition) -> None:
    """Tell Almonium the word counts and the spelling of a book that is already on its shelf.

    A live book is published before its words are counted, and a backfill counts books
    published long ago. The edition is sent again only when what was measured is all
    Almonium lacks: where an editor's correction waits for "Update in Almonium", so does this.
    The owner of an upload is told as soon as they are counted.
    """

    if edition.work.visibility == Work.Visibility.PRIVATE:
        if edition.status == Edition.Status.READY:
            from almonium_studio.sources.import_events import send_private_import_event

            try:
                send_private_import_event(edition, progress=100)
            except Exception:
                logger.exception("Could not report the words of private import %s", edition.id)
        return
    if edition.status != Edition.Status.PUBLISHED or not publication_stale(edition):
        return
    sent = (
        edition.pipeline_runs.filter(
            stage=PipelineRun.Stage.PUBLISH, status=PipelineRun.Status.SUCCEEDED
        )
        .order_by("-finished_at")
        .first()
    )
    # a run from before the counts existed was keyed by the description alone
    if (sent.summary or {}).get("description_hash", sent.input_hash) != (
        publication_description_hash(edition)
    ) or publication_blocker(edition):
        return
    try:
        publish_edition.delay(str(edition.id))
    except Exception:
        logger.exception("Could not queue the word counts of edition %s", edition.id)


def _record_unanalyzable_lexicon(edition: Edition, error: Exception) -> None:
    """Record the missing lemmatizer instead of retrying or guessing at words."""

    run, _ = PipelineRun.objects.get_or_create(
        idempotency_key=f"{edition.id}:unavailable:lexical:{LEXICAL_PROCESSOR_VERSION}",
        defaults={
            "edition": edition,
            "stage": PipelineRun.Stage.LEXICAL,
            "processor_version": LEXICAL_PROCESSOR_VERSION,
            "input_hash": "",
        },
    )
    run.status = PipelineRun.Status.CANCELLED
    run.finished_at = timezone.now()
    run.error = str(error)[:10000]
    run.save(update_fields=["status", "finished_at", "error", "updated_at"])
    logger.warning("Skipped lexical analysis for edition %s: %s", edition.id, error)


@shared_task(acks_late=True)
def analyze_edition_source_quality(edition_id: str) -> None:
    """Persist conservative source-text findings without editing content."""

    edition = Edition.objects.get(id=edition_id)
    content_hash = _edition_content_hash(edition)
    wordfreq_version = importlib.metadata.version("wordfreq")
    input_hash = _text_hash(
        content_hash,
        edition.language,
        wordfreq_version,
        SOURCE_QA_PROCESSOR_VERSION,
    )
    idempotency_key = f"{edition.id}:{input_hash}:source-qa:{SOURCE_QA_PROCESSOR_VERSION}"
    run, _ = PipelineRun.objects.get_or_create(
        idempotency_key=idempotency_key,
        defaults={
            "edition": edition,
            "stage": PipelineRun.Stage.SOURCE_QA,
            "processor_version": SOURCE_QA_PROCESSOR_VERSION,
            "input_hash": input_hash,
        },
    )
    existing_artifact = edition.artifacts.filter(
        kind=EditionArtifact.Kind.SOURCE_QA,
        input_hash=input_hash,
        processor_version=SOURCE_QA_PROCESSOR_VERSION,
    ).first()
    if run.status == PipelineRun.Status.SUCCEEDED and existing_artifact:
        with transaction.atomic():
            edition.artifacts.filter(
                kind=EditionArtifact.Kind.SOURCE_QA,
                is_current=True,
            ).update(is_current=False)
            existing_artifact.is_current = True
            existing_artifact.save(update_fields=["is_current", "updated_at"])
            # Only this scan's own findings: an audit's or a translation review's findings
            # belong to their own run and outlive a rescan of the text.
            edition.text_quality_findings.filter(status=TextQualityFinding.Status.OPEN).exclude(
                input_hash=input_hash
            ).exclude(code__startswith="fidelity_").update(
                status=TextQualityFinding.Status.SUPERSEDED
            )
        return

    run.status = PipelineRun.Status.RUNNING
    run.started_at = timezone.now()
    run.progress = 10
    run.error = ""
    run.save(update_fields=["status", "started_at", "progress", "error", "updated_at"])
    try:
        blocks = [
            SourceQABlock(
                id=str(block.id),
                block_id=block.block_id,
                chapter=block.chapter.sequence,
                text=block.text,
            )
            for block in edition.blocks.exclude(text="")
            .select_related("chapter")
            .order_by("chapter__sequence", "sequence")
        ]
        with heartbeat(run.id):
            findings = analyze_source_quality(blocks, edition.language)
        payload = {
            "schema_version": SOURCE_QA_SCHEMA_VERSION,
            "language": edition.language,
            "processor_version": SOURCE_QA_PROCESSOR_VERSION,
            "wordfreq_version": wordfreq_version,
            "finding_count": len(findings),
            "findings": [finding.payload() for finding in findings],
        }
        with transaction.atomic():
            edition.artifacts.filter(
                kind=EditionArtifact.Kind.SOURCE_QA,
                is_current=True,
            ).update(is_current=False)
            artifact, _ = EditionArtifact.objects.update_or_create(
                edition=edition,
                kind=EditionArtifact.Kind.SOURCE_QA,
                input_hash=input_hash,
                processor_version=SOURCE_QA_PROCESSOR_VERSION,
                defaults={
                    "pipeline_run": run,
                    "schema_version": SOURCE_QA_SCHEMA_VERSION,
                    "payload": payload,
                    "is_current": True,
                },
            )
            # Only this scan's own findings: an audit's or a translation review's findings
            # belong to their own run and outlive a rescan of the text.
            edition.text_quality_findings.filter(status=TextQualityFinding.Status.OPEN).exclude(
                input_hash=input_hash
            ).exclude(code__startswith="fidelity_").update(
                status=TextQualityFinding.Status.SUPERSEDED
            )
            blocks_by_id = {block.id: block for block in edition.blocks.all()}
            for finding in findings:
                TextQualityFinding.objects.update_or_create(
                    edition=edition,
                    input_hash=input_hash,
                    fingerprint=finding.fingerprint(),
                    defaults={
                        "pipeline_run": run,
                        "artifact": artifact,
                        "block": blocks_by_id.get(uuid.UUID(finding.block_id))
                        if finding.block_id
                        else None,
                        "stable_block_id": finding.stable_block_id,
                        "code": finding.code,
                        "start_offset": finding.start_offset,
                        "end_offset": finding.end_offset,
                        "original_text": finding.original_text,
                        "suggested_text": finding.suggested_text,
                        "confidence": finding.confidence,
                        "message": finding.message,
                        "evidence": finding.evidence,
                    },
                )
            run.status = PipelineRun.Status.SUCCEEDED
            run.progress = 100
            run.finished_at = timezone.now()
            run.summary = {
                "blocks": len(blocks),
                "findings": len(findings),
                "wordfreq_version": wordfreq_version,
            }
            run.save(
                update_fields=[
                    "status",
                    "progress",
                    "finished_at",
                    "summary",
                    "updated_at",
                ]
            )
    except Exception as error:
        run.status = PipelineRun.Status.FAILED
        run.finished_at = timezone.now()
        run.error = str(error)[:10000]
        run.save(update_fields=["status", "finished_at", "error", "updated_at"])
        raise


@shared_task(acks_late=True)
def refresh_edition_after_revision(edition_id: str) -> None:
    """Rebuild text-dependent local artifacts after a human correction."""

    split_edition_sentences.run(edition_id)
    for task, label in (
        (analyze_edition_lexicon, "lexical analysis"),
        (analyze_edition_source_quality, "source-text QA"),
    ):
        try:
            task.run(edition_id)
        except Exception:
            logger.exception("Could not refresh %s for edition %s", label, edition_id)

    # Inferred alignment is not refreshed: it is built on demand against the
    # canonical text, blocks keep their ids through a revision, and rebuilding
    # would discard the groups an editor or a paid adjudication had settled.
    edition = Edition.objects.get(id=edition_id)

    # Inherited pairs keep their paragraph groups, but the offline sentence
    # highlights are keyed by text and were retired with the other artifacts.
    # Re-queue the pairs that had them; the job is local, so nothing is paid,
    # and unchanged blocks come back from cache.
    from almonium_studio.alignment.parallel_status import refresh_sentence_alignment

    try:
        refresh_sentence_alignment(edition)
    except Exception:
        logger.exception("Could not refresh sentence alignment after revision to %s", edition_id)
