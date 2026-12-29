"""Cut a book stored in pieces at the chapter lines of its own text, in every edition, for good.

Effi Briest and Der Tod in Venedig came from a file that writes "Erstes Kapitel" as an ordinary
paragraph. The import of the day found no chapter and cut the text by size, and the books got a
level and translations on top of those pieces. ``sources/recut.py`` cannot mend them: it finds
a stored paragraph in the file by its exact words, and these were respelled since.

Nothing has to be found here. The lines stand in the stored text, and a level and a
translation hold every paragraph under the original's block id, so every edition is cut at the
same paragraphs. No paragraph is added, removed, retyped or reworded, and their order stays:
what is filed by the paragraph, or by the book's words in order, stands as it is.

- The text of a level and of a translation, the sentences, the findings: by paragraph.
- The sentence links: by the two paragraphs they join. Each carries the chapter it lies in
  only as a label, which is moved (``_rehome_links``).
- The book's fingerprint for sentence splitting, the source check and the pairing of two
  editions (``content_hashes._edition_content_hash``): block ids and words in order.
- The meaning check of a level and the review of a translation: each answer names the
  paragraphs it read, and a finished check is found again by a key over the chapters. The key
  is moved to the new chapters (``text_cleanup._Edition._carry_checks``), as a clean-up moves
  it; no paragraph is read again.

What is by its nature a chapter's is not carried, because the chapters are other stretches of
text now, and is made again by the jobs that make it for any book: each chapter's level and
description, their translations, a translation's level by chapter, the guide's recaps, the
word lists. The pieces' levels and descriptions are kept in the run this leaves behind.

A level that had passed stays passed: the judges read these words and passed them, and where a
chapter begins changes none of them (``adaptation_quality.passed_before_its_chapters_moved``).
Its chapters are read again for the levels and descriptions a reader is shown.

A rehearsal does all of it and takes it back, and says what the cut would ask the models for
again. It refuses a book that would lose its place on the shelf or a finished check.
"""

from __future__ import annotations

import re
import uuid
from collections import Counter, defaultdict
from dataclasses import dataclass

from django.conf import settings
from django.db import transaction
from django.db.models.functions import Length
from django.utils import timezone

from almonium_studio import ingest_processor_version
from almonium_studio.alignment.parallel_content import inherited_pairs, pair_hash
from almonium_studio.catalog import book_lock
from almonium_studio.catalog.front_matter import PROSE_WORDS, prose_words
from almonium_studio.catalog.models import (
    Chapter,
    ContentBlock,
    Edition,
    EditionArtifact,
    PipelineRun,
)
from almonium_studio.ingest.chapter_split import MAX_LABEL_CHARS, SPELLED_LABEL
from almonium_studio.jobs import outbox

REASON = "chapter-lines"
LINKS = EditionArtifact.Kind.SENTENCE_ALIGNMENT
_PER_QUERY = 500
# fewer lines than this are a part label or a chance sentence, not a book's chapters
LABELS = 2


@dataclass(frozen=True)
class NewChapter:
    id: str
    sequence: int
    title: str
    front: bool


@dataclass
class Cut:
    """One edition cut at the chapter lines: its chapters, and where each paragraph goes."""

    chapters: list[NewChapter]
    of_block: dict[str, int]  # block id -> the chapter it is in
    # chapter -> piece -> paragraphs: counted, not measured in letters, so that a translation,
    # whose paragraphs are the original's, is cut exactly as the original is
    weight: dict[int, dict[int, int]]

    def most_of(self) -> dict[int, int]:
        """The chapter that holds most of each piece."""

        held: dict[int, tuple[int, int]] = {}
        for chapter in self.chapters:
            for piece, paragraphs in self.weight.get(chapter.sequence, {}).items():
                if piece not in held or paragraphs > held[piece][0]:
                    held[piece] = (paragraphs, chapter.sequence)
        return {piece: chapter for piece, (_, chapter) in held.items()}


def _plain(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def chapter_lines(root_id) -> list[str]:
    """The block ids of the original's chapter lines, or nothing where the book has chapters.

    No stored chapter has a name (``title`` or ``found_title``), and two or more short
    paragraphs are a chapter line as the import reads one (``chapter_split.SPELLED_LABEL``).
    """

    if Chapter.objects.filter(edition_id=root_id).exclude(title="", found_title="").exists():
        return []
    rows = (
        ContentBlock.objects.filter(
            edition_id=root_id, block_type=ContentBlock.BlockType.PARAGRAPH.value
        )
        .annotate(letters=Length("text"))
        .filter(letters__lte=MAX_LABEL_CHARS)
        .order_by("chapter__sequence", "sequence")
        .values_list("block_id", "text")
    )
    labels = [block_id for block_id, text in rows if SPELLED_LABEL.match(_plain(text))]
    return labels if len(labels) >= LABELS else []


def _cut(edition: Edition, labels: list[str]) -> Cut | None:
    """The edition cut at the paragraphs it holds under the original's block ids.

    A chapter is named by the edition's own line ("Chapter One" in a translation), and its id
    is made from the edition and the line's block id, so cutting twice gives the same ids.
    What stands before the first line is a chapter named as the book is.
    """

    blocks = list(
        edition.blocks.order_by("chapter__sequence", "sequence").values_list(
            "block_id", "chapter__sequence", "text"
        )
    )
    starts = set(labels)
    if not blocks or not starts <= {block_id for block_id, _, _ in blocks}:
        return None
    sequence = blocks[0][1]
    chapters: list[NewChapter] = []
    of_block: dict[str, int] = {}
    weight: dict[int, dict[int, int]] = defaultdict(lambda: defaultdict(int))
    opening: list[str] = []
    for block_id, piece, text in blocks:
        if block_id in starts:
            if chapters or opening:
                sequence += 1
            if opening and not chapters:
                chapters.append(
                    NewChapter(
                        id=str(uuid.uuid5(edition.id, "before-the-first-chapter")),
                        sequence=blocks[0][1],
                        title=edition.title or edition.work.title,
                        front=prose_words(opening) < PROSE_WORDS,
                    )
                )
            chapters.append(
                NewChapter(
                    id=str(uuid.uuid5(edition.id, block_id)),
                    sequence=sequence,
                    title=_plain(text),
                    front=False,
                )
            )
        elif not chapters:
            opening.append(text)
        of_block[block_id] = sequence
        weight[sequence][piece] += 1
    return Cut(chapters, of_block, {chapter: dict(pieces) for chapter, pieces in weight.items()})


def _archive(edition: Edition) -> list[dict]:
    """The pieces as they were, with what was said of each: enough to read it, and to undo."""

    said: dict = defaultdict(list)
    for chapter_id, kind, payload in (
        edition.artifacts.filter(chapter__isnull=False, is_current=True)
        .exclude(kind=LINKS)
        .values_list("chapter_id", "kind", "payload")
    ):
        said[chapter_id].append({"kind": kind, "payload": payload})
    return [
        {
            "id": str(chapter.pk),
            "sequence": chapter.sequence,
            "title": chapter.title,
            "found_title": chapter.found_title,
            "analysis_role": chapter.analysis_role,
            "blocks": list(chapter.blocks.order_by("sequence").values_list("block_id", flat=True)),
            "said": said.get(chapter.pk, []),
        }
        for chapter in edition.chapters.order_by("sequence")
    ]


def _move(edition: Edition, cut: Cut) -> dict:
    """Give the edition its chapters and put every paragraph into its own, in order.

    The two books this was written for were handed out under these ids before they were
    stored so (25 December 2026), so nothing a reader's app holds points elsewhere.
    """

    old = list(edition.chapters.order_by("sequence"))
    for offset, chapter in enumerate(old):
        # out of the way of the new numbers: a chapter's number is its own in an edition
        Chapter.objects.filter(pk=chapter.pk).update(sequence=1_000_000 + offset)
    new = {
        chapter.sequence: Chapter.objects.create(
            id=uuid.UUID(chapter.id),
            edition=edition,
            sequence=chapter.sequence,
            title=chapter.title[:500],
            analysis_role=Chapter.AnalysisRole.FRONT
            if chapter.front
            else Chapter.AnalysisRole.BODY,
        )
        for chapter in cut.chapters
    }
    place: Counter = Counter()
    moved = []
    home: dict = {}
    for block in edition.blocks.order_by("chapter__sequence", "sequence").only(
        "id", "block_id", "chapter_id", "sequence"
    ):
        chapter = new[cut.of_block[block.block_id]]
        place[chapter.pk] += 1
        block.chapter_id, block.sequence = chapter.pk, place[chapter.pk]
        home[block.pk] = chapter.pk
        moved.append(block)
    # ``updated_at`` is left alone: a translation's request is filed under it
    ContentBlock.objects.bulk_update(moved, ["chapter", "sequence"], batch_size=_PER_QUERY)
    return {"old": old, "home": home, "new": new}


def _rehome_links(
    editions: list[Edition], homes: dict, cuts: dict, archives: dict, counts: Counter
) -> None:
    """Label every sentence link with the chapter its paragraph is in now.

    A link is filed by its two paragraphs (``pair_hash``) under the first edition of the pair.
    One made for an earlier wording of a paragraph is history: it goes to the chapter that
    holds most of the piece it was labelled with.
    """

    read: dict = {}
    for edition in editions:
        links = list(
            EditionArtifact.objects.filter(edition=edition, kind=LINKS, chapter__isnull=False)
            .order_by()
            .values_list("pk", "input_hash", "chapter__sequence")
        )
        if not links:
            continue
        by_hash = {}
        for other in editions:
            for first, second in inherited_pairs(edition, other, read):
                by_hash[pair_hash(first, second)] = homes[edition.pk]["home"][first.pk]
        most, new = cuts[edition.pk].most_of(), homes[edition.pk]["new"]
        # the pieces stand at a million and more while they wait to be removed
        was = {
            1_000_000 + offset: piece["sequence"]
            for offset, piece in enumerate(archives[edition.pk])
        }
        target: dict = defaultdict(list)
        for pk, revision, labelled in links:
            if revision in by_hash:
                target[by_hash[revision]].append(pk)
                counts["sentence links kept"] += 1
            else:
                piece = was.get(labelled, labelled)
                target[new[most.get(piece, min(new))].pk].append(pk)
                counts["older sentence links kept"] += 1
        for chapter_id, pks in target.items():
            for start in range(0, len(pks), _PER_QUERY):
                EditionArtifact.objects.filter(pk__in=pks[start : start + _PER_QUERY]).update(
                    chapter_id=chapter_id
                )


def _standing(state) -> set:
    """The finished paid checks of the edition's text as it stands, by run."""

    from almonium_studio.sources.text_cleanup import _checks

    return set() if state.light else set(_checks(state.edition))


@transaction.atomic
def recut_at_lines(source: Edition, *, apply: bool = False) -> Counter:
    """Cut ``source`` and everything made from it at its chapter lines. Without ``apply`` all
    of it is done and taken back, and the counts say what it would do."""

    book_lock.take(source)

    from almonium_studio.publishing.gate import publication_blocker
    from almonium_studio.sources import text_cleanup

    if source.edition_type != Edition.EditionType.ORIGINAL:
        raise ValueError(f"{source.slug} is not an original; cut its source instead.")
    editions = text_cleanup.lineage(source)
    ids = [edition.pk for edition in editions]
    list(
        ContentBlock.objects.select_for_update(no_key=True)
        .filter(edition__in=ids)
        .order_by("id")
        .only("id")
    )
    list(Edition.objects.select_for_update(no_key=True).filter(pk__in=ids).order_by("id"))
    if text_cleanup.busy(source.work_id):
        raise ValueError("The work has a queued or running job.")
    labels = chapter_lines(source.pk)
    if not labels:
        raise ValueError(f"{source.slug} has chapters of its own, or no chapter lines.")
    cuts = {edition.pk: _cut(edition, labels) for edition in editions}
    lacking = [edition.slug for edition in editions if cuts[edition.pk] is None]
    if lacking:
        raise ValueError(f"These do not hold the original's chapter lines: {', '.join(lacking)}")
    if any(edition.reader_supplements is not None for edition in editions):
        raise ValueError("A light copy holds its chapters in a snapshot; take it over first.")

    counts = Counter(editions=len(editions))
    states = [text_cleanup._Edition(edition) for edition in editions]
    stood = {state.edition.pk: _standing(state) for state in states}
    passed = {edition.pk: _level_passed(edition) for edition in editions}
    archives, homes = {}, {}
    for edition in editions:
        archives[edition.pk] = _archive(edition)
        homes[edition.pk] = _move(edition, cuts[edition.pk])
        counts["pieces"] += len(archives[edition.pk])
        counts["chapters"] += len(cuts[edition.pk].chapters)
    _rehome_links(editions, homes, cuts, archives, counts)
    for state in states:
        edition = state.edition
        gone = [chapter.pk for chapter in homes[edition.pk]["old"]]
        state.read = (
            EditionArtifact.objects.filter(chapter_id__in=gone, is_current=True)
            .exclude(kind=LINKS)
            .exists()
        )
        counts["levels and descriptions of pieces set aside"] += (
            EditionArtifact.objects.filter(chapter_id__in=gone).exclude(kind=LINKS).count()
        )
        left = EditionArtifact.objects.filter(chapter_id__in=gone, kind=LINKS).count()
        if left:
            raise ValueError(f"{edition.slug}: {left} sentence links would go with the pieces.")
        Chapter.objects.filter(pk__in=gone).delete()
        if state.content != _content(edition) or state.text != _sentences(edition):
            raise ValueError(f"{edition.slug}: the book's words or their order changed.")
        # a finished review or meaning check is found by a key over the chapters: moved
        state.grown, state.archive = set(), {"reason": REASON}
        state._carry_checks(counts)
        PipelineRun.objects.create(
            edition=edition,
            stage=PipelineRun.Stage.INGEST,
            processor_version=ingest_processor_version(),
            status=PipelineRun.Status.SUCCEEDED,
            progress=100,
            finished_at=timezone.now(),
            input_hash=state.text,
            idempotency_key=f"{edition.pk}:{REASON}:{uuid.uuid4().hex}",
            summary={
                "recut": REASON,
                "pieces": archives[edition.pk],
                # the words the level was passed for; the gate asks whether they still stand
                "content": state.content,
                "level_passed": passed[edition.pk],
            },
        )
    for state in states:
        edition = Edition.objects.select_related("work", "source_edition").get(pk=state.edition.pk)
        if edition.status != state.status:
            raise ValueError(f"{edition.slug} would change from {state.status}.")
        if not state.blocked and (blocked := publication_blocker(edition)):
            raise ValueError(f"{edition.slug} could no longer be published: {blocked}")
        counts["levels that had passed and stay passed"] += passed[edition.pk]
        state.edition = edition
        lost = stood[edition.pk] - _standing(state)
        if lost:
            raise ValueError(f"{edition.slug} would lose {len(lost)} finished checks.")
        counts["finished checks standing"] += len(stood[edition.pk])
    for state in states:
        _levels_again(state, counts, apply)
    if not apply:
        transaction.set_rollback(True)
        return counts
    for state in states:
        # the word lists are filed with the chapters' numbers: made again, by the local job
        _words_again(state, counts)
    return counts


def _level_passed(edition: Edition) -> bool:
    """Whether this is a level that is finished and holds its target as it stands."""

    from almonium_studio.levels.adaptation_quality import adaptation_quality, finished

    quality = adaptation_quality(edition)
    return bool(
        quality.get("adaptation_target")
        and not quality.get("adaptation_blocker")
        and finished(edition)
    )


def _levels_again(state, counts: Counter, apply: bool) -> None:
    """Have the chapters' levels and descriptions made for the chapters there are now.

    The only thing the cut pays for. An original and a level are read by the chapter analysis,
    which hands the descriptions to the translations when it is done; a translation's own
    level is filed by the chapter's number, so the one made for the pieces is set aside and
    asked again. The guide is made again by its timer, whose key holds the chapters' numbers.
    """

    from almonium_studio.difficulty.chapter_analysis import queue_analysis
    from almonium_studio.spending import estimates
    from almonium_studio.translations import translation_cefr

    edition = state.edition
    edition_id = str(edition.pk)
    cents = "asking again, at list price (US cents)"
    if edition.edition_type == Edition.EditionType.MACHINE_TRANSLATION:
        saved = translation_cefr.current(edition)
        if saved is None:
            return
        EditionArtifact.objects.filter(pk=saved.pk).update(is_current=False)
        rows = translation_cefr.chapters(edition)
        counts["translation levels asked again"] += 1
        counts["chapter descriptions to translate when the original's are made"] += len(rows)
        if settings.DIFFICULTY_JUDGES:
            counts["calls for translation levels"] += len(
                translation_cefr.plan(rows, translation_cefr.panel())
            )
            counts[cents] += round(translation_cefr.estimate(edition) * 100)
        if apply:
            transaction.on_commit(lambda: translation_cefr.queue(edition_id), robust=True)
        return
    if not state.read:
        return
    price = estimates.chapter_analysis(edition)
    counts["editions whose chapters are read again"] += 1
    counts[cents] += round((price.usd or 0) * 100)
    if apply:
        transaction.on_commit(lambda: queue_analysis(edition_id), robust=True)


def _content(edition: Edition) -> str:
    from almonium_studio.catalog.content_hashes import _edition_content_hash

    return _edition_content_hash(edition)


def _sentences(edition: Edition) -> str:
    from almonium_studio.sources.image_cleanup import _sentence_hash

    return _sentence_hash(edition)


def _words_again(state, counts: Counter) -> None:
    from almonium_studio.catalog.tasks import analyze_edition_lexicon

    edition_id = str(state.edition.pk)
    outbox.enqueue(analyze_edition_lexicon, edition_id)
    counts["local vocabulary jobs"] += 1
