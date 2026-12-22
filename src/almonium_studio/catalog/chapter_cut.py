"""Take whole chapters out of an original and out of every level made from it.

A school edition brings its editor along: an introduction, notes and a vocabulary that are not
the author's and not in the book's language. A level mirrors its original block for block, so the
same chapters leave every edition at once and the paragraphs that stay keep their text, their
links and their readings. Nothing is read or written again by a model.
"""

from collections import Counter

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from almonium_studio import __version__, ingest_processor_version
from almonium_studio.catalog.chapter_projections import KINDS, apply_analysis_level
from almonium_studio.catalog.image_cleanup import (
    _alignment_runs,
    _analysis_plan,
    _carry,
    _carry_analysis,
    _sentence_hash,
)
from almonium_studio.catalog.models import (
    BlockAlignment,
    Chapter,
    ChapterAlignment,
    ContentBlock,
    Edition,
    EditionArtifact,
    GlossNote,
    PipelineRun,
    TextQualityFinding,
)
from almonium_studio.catalog.offline_sentence_alignment import (
    _digest,
    processor_version,
    queue_alignment,
)
from almonium_studio.catalog.parallel_content import inherited_pairs
from almonium_studio.catalog.reader_copy import can_work

# The matter around a book is a wrapper too: refresh_projections already knows this mark.
_CLEANUP = {"cleanup": "wrapper_cleanup", "reason": "chapters_cut"}


def _lineage(source):
    """The original and every edition made from it, at any remove, that holds any text."""

    editions, frontier = [source], [source.pk]
    while frontier:
        made = list(Edition.objects.filter(source_edition_id__in=frontier).order_by("slug"))
        editions += [edition for edition in made if edition.blocks.exists()]
        frontier = [edition.pk for edition in made]
    return editions


def _check(editions, wanted, keep):
    source = editions[0]
    if source.edition_type != Edition.EditionType.ORIGINAL:
        raise ValueError(f"{source.slug} is not an original; cut its source instead.")
    present = set(source.chapters.values_list("sequence", flat=True))
    if not wanted or not wanted < present:
        raise ValueError(f"{source.slug} has no such chapters, or nothing else.")
    cut = {edition.pk: edition.blocks.filter(chapter__sequence__in=wanted) for edition in editions}
    leaving = set(cut[source.pk].values_list("block_id", flat=True))
    if set(keep) - leaving:
        raise ValueError("A block to keep must be in a chapter that is cut.")
    for edition in editions:
        can_work(edition)
        if edition.is_parallel_translation:
            raise ValueError(f"{edition.slug}: cutting under a translation is not supported yet.")
        if (
            set(edition.chapters.values_list("sequence", flat=True)) != present
            or set(cut[edition.pk].values_list("block_id", flat=True)) != leaving
        ):
            raise ValueError(f"{edition.slug} does not mirror the chapters of {source.slug}.")
        blocks, chapters = cut[edition.pk], edition.chapters.filter(sequence__in=wanted)
        if (
            GlossNote.objects.filter(Q(block__in=blocks) | Q(chapter__in=chapters)).exists()
            or BlockAlignment.objects.filter(
                Q(source_block__in=blocks) | Q(target_block__in=blocks)
            ).exists()
            or ChapterAlignment.objects.filter(
                Q(source_chapter__in=chapters) | Q(target_chapter__in=chapters)
            ).exists()
        ):
            raise ValueError(f"{edition.slug}: a chapter to cut has an explicit gloss or link.")
    if PipelineRun.objects.filter(
        edition__work_id=source.work_id,
        status__in=(PipelineRun.Status.QUEUED, PipelineRun.Status.RUNNING),
    ).exists():
        raise ValueError("The work has a queued or running job.")


def _current_pairs(editions):
    """Each pair whose sentence links stand for the text as it is, with the model that made them."""

    pairs = {}
    for run in _alignment_runs([edition.pk for edition in editions]):
        ids = (run.edition_id, run.summary["secondary_id"])
        if ids in pairs or processor_version(run.summary["model"]) != run.processor_version:
            continue
        rows = inherited_pairs(*(Edition.objects.get(pk=pk) for pk in ids))
        if rows and _digest(rows) == run.input_hash:
            pairs[ids] = run.summary["model"]
    return pairs


def _keep_blocks(edition, wanted, keep):
    """Move each kept block to the head of the next chapter that stays."""

    for sequence in sorted(wanted):
        moving = list(
            edition.blocks.filter(chapter__sequence=sequence, block_id__in=keep).order_by(
                "sequence"
            )
        )
        if not moving:
            continue
        home = (
            edition.chapters.filter(sequence__gt=sequence)
            .exclude(sequence__in=wanted)
            .order_by("sequence")
            .first()
        )
        if home is None:
            raise ValueError("No chapter is left after the block to keep.")
        for block in home.blocks.order_by("-sequence"):  # from the end, so each place is free
            ContentBlock.objects.filter(pk=block.pk).update(sequence=block.sequence + len(moving))
        for place, block in enumerate(moving, 1):
            ContentBlock.objects.filter(pk=block.pk).update(chapter=home, sequence=place)


def _archive(edition, wanted):
    return [
        {
            "sequence": chapter.sequence,
            "title": chapter.title,
            "analysis_role": chapter.analysis_role,
            "blocks": list(
                chapter.blocks.order_by("sequence").values_list("block_id", "block_type", "text")
            ),
        }
        for chapter in edition.chapters.filter(sequence__in=wanted).order_by("sequence")
    ]


def _cut_edition(edition, wanted, keep, counts):
    from almonium_studio.catalog.tasks import analyze_edition_lexicon

    successful = edition.pipeline_runs.filter(status=PipelineRun.Status.SUCCEEDED)
    sentences = successful.filter(
        stage=PipelineRun.Stage.SENTENCES, input_hash=_sentence_hash(edition)
    ).first()
    analysis = successful.filter(stage=PipelineRun.Stage.CHAPTER_ANALYSIS).first()
    before = _analysis_plan(edition, analysis) if analysis else None

    first = edition.chapters.order_by("sequence").values_list("sequence", flat=True)[0]
    _keep_blocks(edition, wanted, keep)
    archive = _archive(edition, wanted)
    TextQualityFinding.objects.filter(
        block__edition=edition,
        block__chapter__sequence__in=wanted,
        status=TextQualityFinding.Status.OPEN,
    ).update(status=TextQualityFinding.Status.SUPERSEDED)
    edition.chapters.filter(sequence__in=wanted).delete()
    # The numbers only go down, so updating in order vacates each place.
    for sequence, chapter in enumerate(edition.chapters.order_by("sequence"), first):
        if chapter.sequence != sequence:
            Chapter.objects.filter(pk=chapter.pk).update(sequence=sequence)

    digest = _sentence_hash(edition)
    PipelineRun.objects.create(
        edition=edition,
        stage=PipelineRun.Stage.INGEST,
        processor_version=ingest_processor_version(),
        status=PipelineRun.Status.SUCCEEDED,
        progress=100,
        finished_at=timezone.now(),
        input_hash=digest,
        idempotency_key=f"{edition.pk}:chapter-cut:{digest}",
        summary={"chapters_cut": archive, "blocks_kept": sorted(keep)},
    )
    current = list(edition.blocks.values_list("text", "sentences"))
    Edition.objects.filter(pk=edition.pk).update(
        word_count=sum(len(text.split()) for text, _ in current)
    )
    if sentences:
        _carry(
            sentences,
            f"{edition.pk}:{digest}:sentences:{__version__}",
            digest,
            {
                **sentences.summary,
                "blocks": sum(bool(text) for text, _ in current),
                "sentences": sum(len(spans) for _, spans in current),
            },
            **_CLEANUP,
        )
    if analysis:
        outcome = _carry_analysis(edition, analysis, before, **_CLEANUP)
        counts[outcome] += 1
        if outcome == "analyses carried":
            _stand(edition)
    if edition.artifacts.filter(kind=EditionArtifact.Kind.USEFUL_WORDS, is_current=True).exists():
        transaction.on_commit(lambda pk=str(edition.pk): analyze_edition_lexicon.delay(pk))
        counts["local vocabulary jobs"] += 1
    counts["chapters cut"] += len(archive)
    counts["blocks cut"] += sum(len(chapter["blocks"]) for chapter in archive)


def _stand(edition):
    """The carried readings are the ones that stood; they stand still, whoever judges today."""

    run = edition.pipeline_runs.filter(stage=PipelineRun.Stage.CHAPTER_ANALYSIS).first()
    carried = edition.artifacts.filter(pipeline_run=run, kind__in=KINDS)
    edition.artifacts.filter(kind__in=KINDS, is_current=True).exclude(pipeline_run=run).update(
        is_current=False
    )
    carried.update(is_current=True)
    book = carried.get(kind=KINDS[0], chapter__isnull=True)
    apply_analysis_level(Edition.objects.get(pk=edition.pk), book.payload)


@transaction.atomic
def cut_chapters(source, sequences, *, keep=(), apply=False):
    """Cut the chapters numbered ``sequences`` from ``source`` and everything made from it.

    ``keep`` names blocks that belong to the book although they sit in a chapter that goes, such
    as the first line of a dedication the splitter left at the end of the introduction.
    """

    wanted, keep = set(sequences), set(keep)
    editions = _lineage(source)
    list(Edition.objects.select_for_update().filter(pk__in=[e.pk for e in editions]).order_by("id"))
    _check(editions, wanted, keep)
    pairs = _current_pairs(editions)
    counts = Counter(editions=len(editions))
    for edition in editions:
        _cut_edition(edition, wanted, keep, counts)
    if not apply:
        transaction.set_rollback(True)
        return counts
    for (primary, secondary), model in pairs.items():
        # the links of the paragraphs that stay are found again by their text
        queue_alignment(primary, secondary, model=model, local_only=True)
        counts["local alignment jobs"] += 1
    return counts
