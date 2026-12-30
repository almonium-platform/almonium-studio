"""Take out of a book what its author did not write, in every edition of it at once.

A source brings along what is not the author's: title pages, advertisements, an editor's
introduction, a digitiser's notes, footnote marks, captions. Everything made from the book
(levels, translations, links, readings, reviews, word meanings) was made from that text and is
filed under its hash. So the text is cleaned in place in the original and in every edition made
from it, block for block, and what was filed under the old text is filed under the new one.
Nothing is read, written or judged again by a model.

A clean-up that would cost a book anything is refused: an edition that could be published must
still be publishable, and what a reader sees of the chapters that stay must be what it was.
Light reading copies are cleaned like the others: what they carry for the reader moves too.

Two more things an import can get wrong are put right the same way. A paragraph it read as
verse, or verse it read as paragraphs, is the other kind of block in every edition (``kinds``).
A paragraph it cut in pieces is one paragraph again (``joins``): the pieces after the first go
into it with their sentences and findings, in every edition. The sentence links of a joined
paragraph are the one thing not carried: they were made for the pieces, and the local job that
links sentences makes them again for the whole, at no cost.

A passage the book lacks, because the source file or the import left it out, goes in the same
way (``inserts``), with its words in every edition and as the kind of block it is: the readings,
levels and links of the rest stand. The new passages themselves have been read by nobody, so
both editors read them in each translation that had passed. A light copy is given its words like
the others; no paid job runs on one, so whoever writes them has them checked first.

A chapter the import left inside the one before it begins at its heading again (``splits``), and
a chapter whose heading was lost is given it back (``heads``). The other chapters keep all they
have; the two that were one are read again, and so is each translation's level.

An author's preface the book lacks is a chapter of its own, before the first (``opening``). It is
front matter: no level is held to it, and its readings are made when the book is next read. The
chapters after it move up by one, and what is filed under their numbers moves with them.
"""

from __future__ import annotations

import uuid
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from almonium_studio import __version__, ingest_processor_version
from almonium_studio.alignment.parallel_content import inherited_pairs, pair_hash
from almonium_studio.catalog import book_lock
from almonium_studio.catalog.front_matter import _same_title
from almonium_studio.catalog.models import (
    AIRun,
    Chapter,
    ContentBlock,
    Edition,
    EditionArtifact,
    GlossNote,
    PipelineRun,
    TextQualityFinding,
)
from almonium_studio.dictionary import book_senses
from almonium_studio.difficulty.chapter_projections import reckon_book
from almonium_studio.extras import character_cast
from almonium_studio.ingest.common import BLOCK_PREFIX
from almonium_studio.jobs import outbox
from almonium_studio.jobs.causes import StillRunning
from almonium_studio.processing.text_edits import (
    Edit,
    applied,
    moved,
    moved_sentences,
    moved_span,
    without_sentences,
)
from almonium_studio.sources.image_cleanup import (
    _alignment_runs,
    _analysis_plan,
    _carry,
    _carry_analysis,
    _sentence_hash,
)

KINDS = EditionArtifact.Kind
READINGS = (KINDS.DIFFICULTY, KINDS.CHAPTER_SUMMARY)
# the mark a run leaves where chapters were cut out of others (``adaptation_quality``)
SPLIT = "chapter-headings"
_ACTIVE = (PipelineRun.Status.QUEUED, PipelineRun.Status.RUNNING)
_PER_QUERY = 5000


@dataclass
class Passage:
    """A block to put into a book: its words in every edition, by the edition's primary key."""

    words: dict
    kind: str = ContentBlock.BlockType.PARAGRAPH


@dataclass
class Cleaning:
    """What to do to a book. Blocks and chapters are named as the original names them now."""

    reason: str
    # block ids that leave every edition; a chapter they leave without text goes with them
    remove: set[str] = field(default_factory=set)
    # whole chapters by number, for one that holds no text to name it by
    chapters: set[int] = field(default_factory=set)
    # blocks of a chapter that goes, which open the next chapter that stays
    keep: set[str] = field(default_factory=set)
    # edits inside a paragraph, by the primary key of the block of whichever edition
    edits: dict = field(default_factory=dict)
    # which chapters are the story, by the chapter's number
    roles: dict[int, str] = field(default_factory=dict)
    # blocks that are another kind of block than the import said, by block id
    kinds: dict[str, str] = field(default_factory=dict)
    # paragraphs the import cut in pieces: the block that stays, the blocks after it that go
    # into it, and what stands between two pieces
    joins: list[tuple[str, list[str], str]] = field(default_factory=list)
    # passages the book lacks: the block of the original they follow, and the passages in order
    inserts: list[tuple[str, list[Passage]]] = field(default_factory=list)
    # a chapter of front matter the book lacks, put before its first: a heading, which names
    # the chapter, and what stands under it
    opening: list[Passage] = field(default_factory=list)
    # headings that stand inside a chapter and begin one of their own, by block id
    splits: list[str] = field(default_factory=list)
    # chapters stored without their heading: the block each opens with, and the headings that
    # go before it, the first of which names the chapter
    heads: list[tuple[str, list[Passage]]] = field(default_factory=list)


def lineage(source: Edition) -> list[Edition]:
    """The original and every edition made from it, at any remove, that holds any text."""

    editions, frontier = [source], [source.pk]
    while frontier:
        made = list(
            Edition.objects.filter(source_edition_id__in=frontier, withdrawal_requested_at=None)
            .select_related("work", "source_edition")
            .order_by("slug")
        )
        editions += [edition for edition in made if edition.blocks.exists()]
        frontier = [edition.pk for edition in made]
    return editions


# Longer than any job is silent, one that waits on a provider's Batch (a day) among them.
NOBODYS = timedelta(days=2)


def busy(work_id, *, but: PipelineRun | None = None, own: PipelineRun | None = None) -> bool:
    """Whether a job of the work is queued or running. ``own`` is the asking job's run and
    is not counted; everything else is.

    ``but`` is the source check's own run: a production stands still until it is done, so
    neither counts against it. Source checks precede cross-checks and both precede doubts.
    Within a stage the oldest goes first. Only queued checks can yield to another job. A job silent
    for ``NOBODYS`` is nobody's, whatever its row says.
    """

    from almonium_studio.productions.production import VERSION as PRODUCTION

    active = PipelineRun.objects.filter(edition__work_id=work_id, status__in=_ACTIVE).exclude(
        status=PipelineRun.Status.RUNNING, updated_at__lt=timezone.now() - NOBODYS
    )
    if own is not None:
        active = active.exclude(pk=own.pk)
    if but is not None:
        active = active.exclude(pk=but.pk)
        if but.stage != PipelineRun.Stage.DOUBTS:
            active = active.exclude(processor_version=PRODUCTION)
    check = but or own
    order = (
        PipelineRun.Stage.SOURCE_CHECK,
        PipelineRun.Stage.CROSS_CHECK,
        PipelineRun.Stage.DOUBTS,
    )
    if check and check.stage in order:
        later = order[order.index(check.stage) + 1 :]
        younger = Q(created_at__gt=check.created_at) | Q(
            created_at=check.created_at, pk__gt=check.pk
        )
        active = active.exclude(
            Q(stage__in=later) | (Q(stage=check.stage) & younger),
            status=PipelineRun.Status.QUEUED,
        )
    return active.exists()


def _check(editions: list[Edition], cleaning: Cleaning, but: PipelineRun | None) -> None:
    source = editions[0]
    if source.edition_type != Edition.EditionType.ORIGINAL:
        raise ValueError(f"{source.slug} is not an original; clean its source instead.")
    if busy(source.work_id, but=but):
        raise StillRunning("Another job of the work")
    ours = dict(source.blocks.values_list("block_id", "chapter__sequence"))
    pieces = [block for head, tails, _ in cleaning.joins for block in (head, *tails)]
    tails = {tail for _, found, _ in cleaning.joins for tail in found}
    if (cleaning.remove | cleaning.keep | set(pieces) | set(cleaning.kinds)) - set(ours):
        raise ValueError(f"{source.slug} has no such block.")
    if set(cleaning.kinds.values()) - set(ContentBlock.BlockType.values):
        raise ValueError("No such kind of block.")
    if len(pieces) != len(set(pieces)) or set(pieces) & (cleaning.remove | cleaning.keep):
        raise ValueError("A block is joined twice, or joined and removed.")
    if tails & set(cleaning.kinds):
        raise ValueError("A piece that goes into a paragraph has no kind of its own.")
    place = {
        block: number
        for number, block in enumerate(
            source.blocks.exclude(text="")
            .order_by("chapter__sequence", "sequence")
            .values_list("block_id", flat=True)
        )
    }
    for head, found, _ in cleaning.joins:
        if not found or [place.get(block) for block in (head, *found)] != list(
            range(place.get(head, -1), place.get(head, -1) + len(found) + 1)
        ):
            raise ValueError(f"The pieces of {head} do not follow one another.")
    gone = cleaning.remove | cleaning.keep
    if _emptied_chapters(source, gone | tails) - _emptied_chapters(source, gone):
        raise ValueError("Joining would leave a chapter without text.")
    if cleaning.joins and any(edition.reader_supplements is not None for edition in editions):
        raise ValueError("A light copy cannot have its paragraphs joined.")
    if cleaning.inserts:
        _check_inserts(editions, cleaning, set(ours), tails)
    if cleaning.opening:
        if cleaning.opening[0].kind != ContentBlock.BlockType.HEADING:
            raise ValueError("A new chapter begins with its heading.")
        _check_words(editions, cleaning.opening, "in the new chapter")
    if cleaning.splits or cleaning.heads:
        _check_chapters(editions, cleaning)
    leaving = Q(block_id__in=cleaning.remove) | Q(chapter__sequence__in=cleaning.chapters)
    if not source.blocks.exclude(text="").exclude(leaving).exists():
        raise ValueError(f"Nothing would be left of {source.slug}.")
    for edition in editions[1:]:
        theirs = dict(edition.blocks.values_list("block_id", "chapter__sequence"))
        # a translation has no block for a picture or a separator; nothing else may be missing
        if any(ours.get(block) != chapter for block, chapter in theirs.items()):
            raise ValueError(f"{edition.slug} does not mirror the chapters of {source.slug}.")
        lacking = source.blocks.exclude(text="").exclude(block_id__in=theirs)
        if edition.sample and _words_only(cleaning):
            # a first chapter at a level (levels/samples.py) holds that chapter and nothing
            # else: a word corrected in another chapter is nothing to it
            lacking = lacking.filter(chapter__sequence__in=set(theirs.values()))
        if lacking.exists():
            raise ValueError(f"{edition.slug} does not mirror the chapters of {source.slug}.")
    if GlossNote.objects.filter(
        block__edition__in=editions, block__block_id__in=cleaning.remove | tails
    ).exists():
        raise ValueError("A block to remove or to join has an explicit gloss.")


def _check_inserts(editions: list[Edition], cleaning: Cleaning, ours: set, tails: set) -> None:
    after = [block for block, _ in cleaning.inserts]
    if set(after) - ours or set(after) & (cleaning.remove | cleaning.keep | tails):
        raise ValueError("A new passage has to follow a block that stays.")
    if len(after) != len(set(after)):
        raise ValueError("The passages that follow one block are given together.")
    for block, passages in cleaning.inserts:
        _check_words(editions, passages, f"after {block}")
    chapters = set(
        ContentBlock.objects.filter(edition__in=editions, block_id__in=after).values_list(
            "chapter_id", flat=True
        )
    )
    if any(str(pk) in book_senses.reader_maps(one) for one in editions for pk in chapters):
        raise ValueError("The words of the chapter were given their meanings; the new would lack.")


def _check_chapters(editions: list[Edition], cleaning: Cleaning) -> None:
    """Every edition holds the headings to cut at, and lacks the ones to put in."""

    if any(edition.reader_supplements is not None for edition in editions):
        raise ValueError("A light copy holds its chapters in a snapshot; take it over first.")
    # one at a time: what is cut out and what is cut at must not be the same paragraphs
    if any((cleaning.remove, cleaning.keep, cleaning.chapters, cleaning.joins, cleaning.edits)):
        raise ValueError("Chapters are put right apart from other changes to the text.")
    if len(cleaning.splits) != len(set(cleaning.splits)):
        raise ValueError("A chapter is cut twice at one heading.")
    touched = set()
    for edition in editions:
        opens: dict = {}
        blocks: dict = {}
        for block in edition.blocks.select_related("chapter").order_by(
            "chapter__sequence", "sequence"
        ):
            opens.setdefault(block.chapter_id, block.block_id)
            blocks[block.block_id] = block
        for name in cleaning.splits:
            block = blocks.get(name)
            if block is None or block.block_type != ContentBlock.BlockType.HEADING:
                raise ValueError(f"{edition.slug} has no heading {name}.")
            if opens[block.chapter_id] == name:
                raise ValueError(f"{edition.slug}: {name} begins its chapter already.")
            touched.add(block.chapter_id)
        for name, passages in cleaning.heads:
            block = blocks.get(name)
            if block is None or opens[block.chapter_id] != name:
                raise ValueError(f"{edition.slug} has no chapter that opens with {name}.")
            if block.chapter.title.strip():
                raise ValueError(f"{edition.slug}: the chapter at {name} has its name.")
            if any(new.kind != ContentBlock.BlockType.HEADING for new in passages) or not passages:
                raise ValueError("Only headings are put before a chapter's first paragraph.")
            touched.add(block.chapter_id)
    for _, passages in cleaning.heads:
        _check_words(editions, passages, "above a chapter")
    if any(str(pk) in book_senses.reader_maps(one) for one in editions for pk in touched):
        raise ValueError("The words of a chapter to change were given their meanings.")


def _check_words(editions: list[Edition], passages: list[Passage], where: str) -> None:
    everyone = {edition.pk for edition in editions}
    for new in passages:
        if set(new.words) != everyone or not all(text.strip() for text in new.words.values()):
            raise ValueError(f"A new passage {where} needs its words in every edition.")
        if new.kind not in ContentBlock.BlockType.values:
            raise ValueError("No such kind of block.")


def _opening(source: Edition, passages: list[Passage]) -> list[tuple]:
    """Name the blocks of a new first chapter by a chapter name no block has."""

    taken = {name.partition(".")[0] for name in source.blocks.values_list("block_id", flat=True)}
    chapter = next(name for number in range(len(taken) + 1) if (name := f"c{number}") not in taken)
    return [
        (f"{chapter}.{BLOCK_PREFIX[new.kind]}{number}", uuid.uuid4(), new)
        for number, new in enumerate(passages, 1)
    ]


def _named(source: Edition, inserts: list) -> list[tuple[list[str], list[tuple]]]:
    """Give each new passage the next free name of its chapter, and one place in the family.

    With it the blocks it may follow, nearest first: a translation has none for a picture or a
    separator, and follows what stands before that.
    """

    chapters = defaultdict(list)
    taken = defaultdict(int)
    for name, inside in source.blocks.order_by("chapter__sequence", "sequence").values_list(
        "block_id", "chapter_id"
    ):
        chapters[inside].append(name)
        chapter, _, rest = name.partition(".")
        number = rest.lstrip("abcdefghijklmnopqrstuvwxyz")
        if number.isdigit():
            taken[chapter] = max(taken[chapter], int(number))
    named = []
    for after, passages in inserts:
        chapter = after.partition(".")[0]
        found = []
        for new in passages:
            taken[chapter] += 1
            name = f"{chapter}.{BLOCK_PREFIX[new.kind]}{taken[chapter]}"
            found.append((name, uuid.uuid4(), new))
        order = next(names for names in chapters.values() if after in names)
        named.append((order[order.index(after) :: -1], found))
    return named


def _headings(source: Edition, heads: list) -> list[tuple[str, list[tuple]]]:
    """Name the headings of each chapter that gets them, by the next free names there."""

    if not heads:
        return []
    named = _named(source, heads)
    return [(first, found) for (first, _), (_, found) in zip(heads, named, strict=True)]


def _reader_view(edition: Edition) -> dict:
    """What a reader is told of each chapter, by the chapter's id."""

    from almonium_studio.publishing.public_chapters import public_chapters

    return {
        row["id"]: (row["analysisStatus"], row["cefrEstimate"], tuple(row["descriptions"]))
        for row in public_chapters(edition)
    }


def _hashes(edition: Edition) -> dict[str, tuple[str, str, str]]:
    """Each chapter's text as the readings name it, as the judges of a level name it, and
    its own words alone (``chapter_projections.words_hash``)."""

    from almonium_studio.difficulty.chapter_analysis import chapter_blocks, chapter_hash
    from almonium_studio.difficulty.chapter_projections import words_hash
    from almonium_studio.levels.adaptation_wording import text_hash

    return {
        str(chapter.pk): (
            chapter_hash(edition, chapter, blocks),
            text_hash(blocks),
            words_hash(blocks),
        )
        for chapter in edition.chapters.prefetch_related("blocks")
        for blocks in (chapter_blocks(chapter),)
    }


def _checks(edition: Edition) -> dict:
    """The plan of each finished paid check of the edition's text, by the run that made it."""

    from almonium_studio.levels.fidelity_audit import (
        AUDIT_VERSION,
        _edition_audit_hash,
        edition_plan,
    )
    from almonium_studio.translations.translation_review import REVIEW_VERSION, review_plan

    done = edition.pipeline_runs.filter(status=PipelineRun.Status.SUCCEEDED)
    plans = {}
    for run in done.filter(processor_version=REVIEW_VERSION):
        plan = plans.get("review") or review_plan(edition)
        plans["review"] = plan
        if run.input_hash == plan["hash"]:
            plans[run.pk] = (run, [plan], plan["hash"])
    for run in done.filter(processor_version=AUDIT_VERSION, summary__has_key="spec"):
        specs = run.summary.get("specs") or [run.summary["spec"]]
        try:
            whole = _edition_audit_hash(edition, specs)
        except ValueError:
            continue
        if run.input_hash == whole:
            plans[run.pk] = (run, [edition_plan(edition, spec) for spec in specs], whole)
    plans.pop("review", None)
    return plans


class _Edition:
    """One edition: what stood before the clean-up, and moving it to the text after."""

    def __init__(self, edition: Edition):
        from almonium_studio.catalog.content_hashes import _edition_content_hash
        from almonium_studio.publishing.gate import publication_blocker

        self.edition = edition
        self.light = edition.reader_supplements is not None
        self.status = edition.status
        self.blocked = publication_blocker(edition)
        self.view = _reader_view(edition)
        succeeded = edition.pipeline_runs.filter(status=PipelineRun.Status.SUCCEEDED)
        self.text = _sentence_hash(edition)
        self.content = _edition_content_hash(edition)
        self.sentences = succeeded.filter(
            stage=PipelineRun.Stage.SENTENCES, input_hash=self.text
        ).first()
        self.analysis = succeeded.filter(stage=PipelineRun.Stage.CHAPTER_ANALYSIS).first()
        self.plan = _analysis_plan(edition, self.analysis) if self.analysis else None
        self.hashes = _hashes(edition)
        self.sequences = dict(edition.chapters.values_list("pk", "sequence"))
        self.roles = dict(edition.chapters.values_list("pk", "analysis_role"))
        self.checks = {} if self.light else _checks(edition)
        self.senses = self._sense_maps()
        self.cast_key = self._cast_key()
        self.level = self._translation_level()
        self.cut = set()  # the chapters another was cut out of, and the ones cut out

    # -- before -----------------------------------------------------------------------------

    def _sense_maps(self) -> set[str]:
        """The chapters whose word meanings stand for the text as it is."""

        maps = book_senses.reader_maps(self.edition)
        if not maps:
            return set()
        return {
            str(chapter.pk)
            for chapter in self.edition.chapters.filter(pk__in=list(maps))
            if maps[str(chapter.pk)]["fingerprint"]
            == book_senses.fingerprint(chapter, book_senses.blocks(chapter))
        }

    def _translation_level(self):
        """The two readings of a translation's level, where they stand for its text."""

        from almonium_studio.translations import translation_cefr

        saved = translation_cefr.current(self.edition)
        judges = saved.pipeline_run.summary.get("judges") if saved and saved.pipeline_run else None
        if not judges:
            return None
        rows = translation_cefr.chapters(self.edition)
        if saved.input_hash != translation_cefr.fingerprint(rows, judges):
            return None
        return saved, judges, [number for number, _ in rows]

    def _cast_key(self) -> str | None:
        if not self.edition.artifacts.filter(
            kind__in=(KINDS.CHARACTER_CAST, KINDS.CHARACTER_CAST_DRAFT)
        ).exists():
            return None
        return character_cast._text_key(
            character_cast.reading_chapters(self.edition),
            character_cast.edition_blocks(self.edition),
        )

    # -- the text ---------------------------------------------------------------------------

    def change_text(
        self,
        cleaning: Cleaning,
        removed_chapters: set[int],
        edits: dict,
        joined: dict,
        new: list,
        opening: list,
        splits: list,
        heads: list,
    ) -> None:
        edition = self.edition
        self.archive = {
            "reason": cleaning.reason,
            "chapters_cut": [
                {
                    "sequence": chapter.sequence,
                    "title": chapter.title,
                    "analysis_role": chapter.analysis_role,
                    "blocks": list(
                        chapter.blocks.exclude(block_id__in=cleaning.keep)
                        .order_by("sequence")
                        .values_list("block_id", "block_type", "text")
                    ),
                }
                for chapter in edition.chapters.filter(sequence__in=removed_chapters)
            ],
            "blocks_cut": list(
                edition.blocks.filter(block_id__in=cleaning.remove)
                .exclude(chapter__sequence__in=removed_chapters)
                .order_by("chapter__sequence", "sequence")
                .values_list("chapter__sequence", "block_id", "block_type", "text")
            ),
            "blocks_kept": sorted(cleaning.keep),
            "blocks_edited": [],
            "blocks_joined": [],
            "blocks_retyped": [],
            "blocks_inserted": [],
            "titles": [],
        }
        self._keep(removed_chapters, cleaning.keep)
        leaving = edition.blocks.filter(
            Q(block_id__in=cleaning.remove) | Q(chapter__sequence__in=removed_chapters)
        )
        TextQualityFinding.objects.filter(
            block__in=leaving, status=TextQualityFinding.Status.OPEN
        ).update(status=TextQualityFinding.Status.SUPERSEDED)
        headings = set(
            leaving.filter(block_type=ContentBlock.BlockType.HEADING).values_list(
                "chapter_id", "text"
            )
        )
        for chapter in edition.chapters.exclude(sequence__in=removed_chapters):
            title = None
            if chapter.title and (chapter.pk, chapter.title) in headings:
                # the chapter was named after a heading that goes: the next one names it, and
                # a story named after the book on its title page keeps its name
                following = (
                    chapter.blocks.filter(block_type=ContentBlock.BlockType.HEADING)
                    .exclude(block_id__in=cleaning.remove)
                    .order_by("sequence")
                    .values_list("text", flat=True)
                    .first()
                )
                if following:
                    title = following[:500]
                elif not _same_title(chapter.title, edition.title):
                    title = ""
            if title is not None and title != chapter.title:
                self.archive["titles"].append([chapter.sequence, chapter.title, title])
                Chapter.objects.filter(pk=chapter.pk).update(title=title)
        leaving.delete()
        edition.chapters.filter(sequence__in=removed_chapters).delete()
        for sequence, role in cleaning.roles.items():
            edition.chapters.filter(sequence=sequence).exclude(analysis_role=role).update(
                analysis_role=role, updated_at=timezone.now()
            )
        # the numbers only go down, so updating in order vacates each place
        first = min(self.sequences.values())
        for sequence, chapter in enumerate(edition.chapters.order_by("sequence"), first):
            if chapter.sequence != sequence:
                Chapter.objects.filter(pk=chapter.pk).update(sequence=sequence)
        self._edit(edits)
        self._join(cleaning.joins, joined)
        self._retype(cleaning.kinds)
        self._insert(new)
        self.opened = bool(opening)
        if opening:
            self._open(first, opening)
        self._head(heads)
        self._split(splits)
        after = dict(edition.chapters.values_list("pk", "sequence"))
        self.numbers = {number: after[pk] for pk, number in self.sequences.items() if pk in after}
        if opening or splits:
            self._move_level()

    def _keep(self, removed_chapters: set[int], keep: set[str]) -> None:
        """Move each kept block to the head of the next chapter that stays."""

        for sequence in sorted(removed_chapters):
            moving = list(
                self.edition.blocks.filter(chapter__sequence=sequence, block_id__in=keep).order_by(
                    "sequence"
                )
            )
            if not moving:
                continue
            home = (
                self.edition.chapters.filter(sequence__gt=sequence)
                .exclude(sequence__in=removed_chapters)
                .order_by("sequence")
                .first()
            )
            if home is None:
                raise ValueError("No chapter is left after the block to keep.")
            for block in home.blocks.order_by("-sequence"):  # from the end: each place is free
                ContentBlock.objects.filter(pk=block.pk).update(
                    sequence=block.sequence + len(moving)
                )
            for place, block in enumerate(moving, 1):
                ContentBlock.objects.filter(pk=block.pk).update(chapter=home, sequence=place)

    def _edit(self, edits: dict) -> None:
        self.gone = {}  # the sentences an edit left nothing of, by block
        self.moves = {}  # the edits by block id, for what points into the paragraphs
        changed = []
        for block in self.edition.blocks.filter(pk__in=edits):
            text = applied(block.text, edits[block.pk])
            if not text.strip():
                raise ValueError(f"Nothing would be left of {self.edition.slug} {block.block_id}.")
            self.archive["blocks_edited"].append([block.block_id, block.text])
            self.moves[block.block_id] = (block.text, text, edits[block.pk])
            block.sentences, self.gone[block.pk] = moved_sentences(
                block.block_id, text, edits[block.pk], block.sentences
            )
            block.text, block.updated_at = text, timezone.now()
            if "line_count" in block.attributes:  # a stanza that was given a line it lacked
                block.attributes = {**block.attributes, "line_count": text.count("\n") + 1}
            changed.append(block)
            if block.block_type == ContentBlock.BlockType.HEADING:
                self._rename(block.chapter_id, self.moves[block.block_id][0], text)
        ContentBlock.objects.bulk_update(changed, ["text", "sentences", "attributes", "updated_at"])

    def _join(self, joins: list, joined: dict) -> None:
        """Put the pieces of each cut paragraph into its first block, which ``_edit`` gave
        their words: the sentences and the findings follow, and the pieces go."""

        self.joined = {}  # a piece's block id -> the block it went into, and where it starts
        self.rehomed = set()  # the findings that followed their piece, already where they are
        if not joins:
            return
        names = [block for head, tails, _ in joins for block in (head, *tails)]
        blocks = {block.block_id: block for block in self.edition.blocks.filter(block_id__in=names)}
        heads, leaving = [], []
        for head_id, tails, separator in joins:
            head = blocks[head_id]
            sentences, split = list(head.sentences), bool(head.sentences)
            for tail_id in tails:
                tail = blocks[tail_id]
                shift = joined[tail.pk][1]
                self.joined[tail_id] = (head_id, shift)
                sentences += [
                    {**sentence, "start": sentence["start"] + shift, "end": sentence["end"] + shift}
                    for sentence in tail.sentences
                ]
                split = split and bool(tail.sentences)
                self._rehome(tail, head, shift)
                leaving.append(tail.pk)
            # a piece that was never split leaves the whole to be split again
            head.sentences = [
                {**sentence, "id": f"{head_id}.s{number}"}
                for number, sentence in enumerate(sentences if split else [], 1)
            ]
            head.updated_at = timezone.now()
            heads.append(head)
            self.archive["blocks_joined"].append(
                [head_id, separator, [[tail, blocks[tail].text] for tail in tails]]
            )
        ContentBlock.objects.bulk_update(heads, ["sentences", "updated_at"])
        self.edition.blocks.filter(pk__in=leaving).delete()

    def _rehome(self, tail: ContentBlock, head: ContentBlock, shift: int) -> None:
        """A finding about a piece is about the paragraph the piece went into."""

        edits = self.moves[tail.block_id][2] if tail.block_id in self.moves else []
        for finding in TextQualityFinding.objects.filter(block=tail):
            self.rehomed.add(finding.pk)
            finding.block, finding.stable_block_id = head, head.block_id
            if finding.start_offset is not None:
                finding.start_offset = moved(edits, finding.start_offset) + shift
                finding.end_offset = moved(edits, finding.end_offset) + shift
                if (
                    finding.status == TextQualityFinding.Status.OPEN
                    and head.text[finding.start_offset : finding.end_offset]
                    != finding.original_text
                ):
                    finding.status = TextQualityFinding.Status.SUPERSEDED
            finding.save(
                update_fields=[
                    "block",
                    "stable_block_id",
                    "start_offset",
                    "end_offset",
                    "status",
                    "updated_at",
                ]
            )

    def _retype(self, kinds: dict[str, str]) -> None:
        self.retyped = 0
        changed = []
        for block in self.edition.blocks.filter(block_id__in=kinds):
            kind = kinds[block.block_id]
            if block.block_type == kind:
                continue
            self.archive["blocks_retyped"].append([block.block_id, block.block_type])
            block.block_type, block.updated_at = kind, timezone.now()
            if "line_count" in block.attributes:  # the import's count of a stanza's lines
                block.attributes = {
                    key: value for key, value in block.attributes.items() if key != "line_count"
                }
                if kind in ContentBlock.PROTECTED_VERSE:
                    block.attributes["line_count"] = block.text.count("\n") + 1
            changed.append(block)
        ContentBlock.objects.bulk_update(changed, ["block_type", "attributes", "updated_at"])
        self.retyped = len(changed)

    def _insert(self, new: list) -> None:
        """Put each new passage after its block, with its sentences."""

        self.grown = set()  # the chapters that hold words nobody has read yet
        ours = {
            block.block_id: block
            for block in self.edition.blocks.filter(
                block_id__in={name for names, _ in new for name in names}
            )
        }
        for names, passages in new:
            after = next((name for name in names if name in ours), None)
            if after is None:
                raise ValueError(f"{self.edition.slug} has nothing before {names[0]}.")
            before = self.edition.blocks.get(pk=ours[after].pk)
            following = self.edition.blocks.filter(
                chapter_id=before.chapter_id, sequence__gt=before.sequence
            )
            for block in following.order_by("-sequence"):  # from the end: each place is free
                ContentBlock.objects.filter(pk=block.pk).update(
                    sequence=block.sequence + len(passages)
                )
            for place, (name, group, passage) in enumerate(passages, before.sequence + 1):
                self._put(before.chapter_id, place, name, group, passage, before.source_ref, after)
            self.grown.add(str(before.chapter_id))

    def _put(self, chapter_id, place, name, group, passage, source_ref, after) -> None:
        from almonium_studio.sources.page_cleanup import _spans

        block = ContentBlock(
            edition=self.edition,
            chapter_id=chapter_id,
            block_id=name,
            sequence=place,
            block_type=passage.kind,
            text=passage.words[self.edition.pk].strip(),
            align_group=group,
            source_ref=source_ref,
        )
        if passage.kind == ContentBlock.BlockType.VERSE_STANZA:
            block.attributes = {"line_count": block.text.count("\n") + 1}
        block.sentences = _spans(block, self.edition.language)
        block.save()
        self.archive["blocks_inserted"].append([after, name, block.text])

    def _open(self, first: int, opening: list) -> None:
        """Put a chapter of front matter before the first; the others move up by one."""

        for pk, sequence in self.edition.chapters.order_by("-sequence").values_list(
            "pk", "sequence"
        ):  # from the end: each place is free
            Chapter.objects.filter(pk=pk).update(sequence=sequence + 1)
        chapter = Chapter.objects.create(
            edition=self.edition,
            sequence=first,
            title=opening[0][2].words[self.edition.pk].strip()[:500],
            analysis_role=Chapter.AnalysisRole.FRONT,
        )
        for place, (name, group, passage) in enumerate(opening, 1):
            self._put(chapter.pk, place, name, group, passage, "", None)
        self.grown.add(str(chapter.pk))

    def _head(self, heads: list) -> None:
        """Give each chapter its lost heading back, and its name."""

        for opens, passages in heads:
            home = self.edition.blocks.select_related("chapter").get(block_id=opens)
            for block in home.chapter.blocks.order_by("-sequence"):  # each place is free
                ContentBlock.objects.filter(pk=block.pk).update(
                    sequence=block.sequence + len(passages)
                )
            for place, (name, group, passage) in enumerate(passages, home.sequence):
                self._put(home.chapter_id, place, name, group, passage, home.source_ref, None)
            title = passages[0][2].words[self.edition.pk].strip()[:500]
            self.archive["titles"].append([home.chapter.sequence, "", title])
            Chapter.objects.filter(pk=home.chapter_id).update(title=title)
            self.grown.add(str(home.chapter_id))

    def _split(self, splits: list) -> None:
        """Begin a chapter at each of these headings; the ones after it move up by one."""

        self.archive["chapters_split"] = list(splits)
        for name in splits:
            heading = self.edition.blocks.select_related("chapter").get(block_id=name)
            old = heading.chapter
            for pk, sequence in (
                self.edition.chapters.filter(sequence__gt=old.sequence)
                .order_by("-sequence")
                .values_list("pk", "sequence")
            ):  # from the end: each place is free
                Chapter.objects.filter(pk=pk).update(sequence=sequence + 1)
            chapter = Chapter.objects.create(
                id=uuid.uuid5(self.edition.pk, name),
                edition=self.edition,
                sequence=old.sequence + 1,
                title=" ".join(heading.text.split())[:500],
                analysis_role=old.analysis_role,
            )
            named = " ".join(old.title.split())
            if named and named == chapter.title and not _opens_with_heading(old):
                # the import called the chapter by this heading, the first it found in it; what
                # stands above it is the end of the chapter before
                self.archive["titles"].append([old.sequence, old.title, ""])
                Chapter.objects.filter(pk=old.pk).update(title="")
            moving = old.blocks.filter(sequence__gte=heading.sequence).order_by("sequence")
            # ``updated_at`` is left alone: a translation's request is filed under it
            for place, pk in enumerate(list(moving.values_list("pk", flat=True)), 1):
                ContentBlock.objects.filter(pk=pk).update(chapter=chapter, sequence=place)
            self.cut |= {str(old.pk), str(chapter.pk)}

    def _move_level(self) -> None:
        """A translation's level names its chapters by number: they move with them."""

        from almonium_studio.translations import translation_cefr

        saved = translation_cefr.current(self.edition)
        if saved is None:
            return
        moves = {str(old): str(new) for old, new in self.numbers.items()}
        saved.payload = {
            **saved.payload,
            "chapters": {
                moves[number]: level
                for number, level in saved.payload["chapters"].items()
                if number in moves
            },
        }
        saved.save(update_fields=["payload", "updated_at"])

    def _rename(self, chapter_id, old: str, new: str) -> None:
        """A chapter named after a heading is named after it still."""

        for chapter in self.edition.chapters.filter(pk=chapter_id, title=old[:500]):
            self.archive["titles"].append([chapter.sequence, chapter.title, new[:500]])
            Chapter.objects.filter(pk=chapter_id).update(title=new[:500])

    # -- after ------------------------------------------------------------------------------

    def carry(self, counts: Counter) -> None:
        edition = self.edition
        edition.refresh_from_db()
        if self.light:
            self._carry_supplements()
        after = _sentence_hash(edition)
        current = list(edition.blocks.values_list("text", "sentences"))
        words = sum(len(text.split()) for text, _ in current)
        counts["words removed"] += edition.word_count - words if edition.word_count else 0
        Edition.objects.filter(pk=edition.pk).update(word_count=words)
        edition.word_count = words
        self.changed = (
            after != self.text
            or bool(self.archive["titles"])
            or bool(self.retyped)
            or bool(self.cut)
        )
        remarked = self.roles != dict(edition.chapters.values_list("pk", "analysis_role"))
        if self.cut:
            self.archive |= {
                "recut": SPLIT,
                # the words the level was passed for; the gate asks whether they still stand
                "content": _content(edition),
                "level_passed": self.passed,
            }
        if after != self.text or self.retyped or self.cut:
            self._record(after)
            self._carry_source_checks()
        if self.light:
            # its readings and reviews are the original's own business; it carries their results
            if remarked:
                reckon_book(edition)
            self._carry_senses(counts)
            self._carry_notes()
            return
        if self.sentences and after != self.text:
            _carry(
                self.sentences,
                f"{edition.pk}:{after}:sentences:{__version__}",
                after,
                {
                    **self.sentences.summary,
                    "blocks": sum(bool(text) for text, _ in current),
                    "sentences": sum(len(spans) for _, spans in current),
                },
                cleanup="wrapper_cleanup",
                reason=self.archive["reason"],
            )
        self._carry_readings(counts)
        self._carry_translation_level(counts)
        if remarked and not edition.is_parallel_translation:
            reckon_book(edition)
        self._carry_checks(counts)
        self._carry_senses(counts)
        self._carry_cast()
        self._carry_notes()

    def _record(self, digest: str) -> None:
        """Keep what was taken out, where it can be read again and put back."""

        # created in bulk: a light copy refuses the runs of an authoring step, which this is not
        PipelineRun.objects.bulk_create(
            [
                PipelineRun(
                    edition=self.edition,
                    stage=PipelineRun.Stage.INGEST,
                    processor_version=ingest_processor_version(),
                    status=PipelineRun.Status.SUCCEEDED,
                    progress=100,
                    finished_at=timezone.now(),
                    input_hash=digest,
                    idempotency_key=f"{self.edition.pk}:text-cleanup:{uuid.uuid4().hex}",
                    summary=self.archive,
                )
            ]
        )

    def _carry_source_checks(self) -> None:
        """The book was checked for what is not the author's, and beside other copies.

        Less of it needs no new check, and neither does a corrected word.
        """

        from almonium_studio.catalog.content_hashes import _edition_content_hash

        self.edition.pipeline_runs.filter(
            stage__in=(PipelineRun.Stage.SOURCE_CHECK, PipelineRun.Stage.CROSS_CHECK),
            input_hash=self.content,
        ).update(input_hash=_edition_content_hash(self.edition), updated_at=timezone.now())

    def _carry_supplements(self) -> None:
        """What a light copy carries for the reader, without the chapters that went."""

        chapters = {str(chapter.pk): chapter for chapter in self.edition.chapters.all()}
        data = dict(self.edition.reader_supplements)
        # the hash a description was made for stays: its translations are filed under it
        data["chapters"] = [
            {
                **row,
                "sequence": chapters[row["id"]].sequence,
                "title": chapters[row["id"]].title,
            }
            for row in data["chapters"]
            if row["id"] in chapters
        ]
        carried = {row["id"] for row in data["chapters"]}
        data["chapters"] = [
            {
                "id": pk,
                "sequence": chapter.sequence,
                "title": chapter.title,
                "analysisStatus": "pending",
                "cefrEstimate": None,
                "descriptions": [],
                "chapter_hash": None,
                "analysis_spec_hash": None,
            }
            for pk, chapter in chapters.items()
            if pk not in carried and pk in self.grown
        ] + data["chapters"]
        if data.get("character_cast"):
            data["character_cast"] = self._renumbered_cast(data["character_cast"])
        Edition.objects.filter(pk=self.edition.pk).update(reader_supplements=data)
        self.edition.reader_supplements = data

    def _carry_readings(self, counts: Counter) -> None:
        edition = self.edition
        if edition.is_parallel_translation:
            return
        if self.analysis:
            said = _carry_analysis(
                edition,
                self.analysis,
                self.plan,
                cleanup="wrapper_cleanup",
                reason=self.archive["reason"],
            )
            counts[said] += 1
        # a chapter another was cut out of is not the text its readings are of
        now = {pk: hashes for pk, hashes in _hashes(edition).items() if pk not in self.cut}
        renamed = {
            old[0]: now[pk][0] for pk, old in self.hashes.items() if pk in now and old != now[pk]
        }
        if renamed:
            # readings the run above could not take along: one whose own text had moved on
            for row in edition.artifacts.filter(
                kind__in=READINGS,
                chapter__isnull=False,
                payload__chapter_hash__in=list(renamed),
            ):
                row.payload = {
                    **row.payload,
                    "chapter_hash": renamed[row.payload["chapter_hash"]],
                    **(
                        {"words_hash": now[str(row.chapter_id)][2]}
                        if "words_hash" in row.payload
                        else {}
                    ),
                }
                row.save(update_fields=["payload", "updated_at"])
        reworded = {
            pk: (old[2], now[pk][2])
            for pk, old in self.hashes.items()
            if pk in now and old[2] != now[pk][2]
        }
        if reworded:
            # and one that stood by the chapter's words alone, the book's fingerprint or the
            # chapter's number having moved before (``made_from_these_words``)
            for row in edition.artifacts.filter(
                kind__in=READINGS, chapter_id__in=list(reworded), payload__has_key="words_hash"
            ):
                before, after = reworded[str(row.chapter_id)]
                if row.payload["words_hash"] == before:
                    row.payload = {**row.payload, "words_hash": after}
                    row.save(update_fields=["payload", "updated_at"])
        worded = {
            (pk, old[1]): now[pk][1]
            for pk, old in self.hashes.items()
            if pk in now and old[1] != now[pk][1]
        }
        if worded and edition.edition_type == Edition.EditionType.ADAPTATION:
            from almonium_studio.levels.adaptation_wording import WORDING_VERSION

            for run in edition.pipeline_runs.filter(
                processor_version=WORDING_VERSION, status=PipelineRun.Status.SUCCEEDED
            ):
                key = (run.summary.get("chapter_id"), run.summary.get("text_hash"))
                if key in worded:
                    run.summary = {
                        **run.summary,
                        "text_hash": worded[key],
                        "cleaned": self.archive["reason"],
                    }
                    run.save(update_fields=["summary", "updated_at"])

    def _carry_translation_level(self, counts: Counter) -> None:
        """File the readings of a translation's level under the cleaned text of the same
        chapters, so that they are not paid for again."""

        if self.level is None:
            return
        from almonium_studio.translations import translation_cefr

        saved, judges, chapters = self.level
        rows = translation_cefr.chapters(self.edition)
        if self.opened:
            chapters = [self.numbers.get(number) for number in chapters]
        key = translation_cefr.fingerprint(rows, judges)
        name = f"{self.edition.pk}:{translation_cefr.VERSION}:{key}"
        if (
            key == saved.input_hash
            or [number for number, _ in rows] != chapters
            or PipelineRun.objects.filter(idempotency_key=name).exists()
        ):
            return
        now = timezone.now()
        PipelineRun.objects.filter(pk=saved.pipeline_run_id, input_hash=saved.input_hash).update(
            input_hash=key, idempotency_key=name, updated_at=now
        )
        EditionArtifact.objects.filter(pk=saved.pk).update(input_hash=key, updated_at=now)
        counts["translation levels carried"] += 1

    def _carry_checks(self, counts: Counter) -> None:
        """File a finished review or audit, and each answer it was made of, under the new text."""

        if not self.checks:
            return
        from almonium_studio.levels.fidelity_audit import _edition_audit_hash, edition_plan
        from almonium_studio.translations.translation_review import REVIEW_VERSION, review_plan

        for run, before, old in self.checks.values():
            if run.processor_version == REVIEW_VERSION:
                after = [review_plan(self.edition)]
                new = after[0]["hash"]
            else:
                specs = run.summary.get("specs") or [run.summary["spec"]]
                after = [edition_plan(self.edition, spec) for spec in specs]
                new = _edition_audit_hash(self.edition, specs)
            if new == old:
                continue
            for was, now in zip(before, after, strict=True):
                for old_window, new_window in _same_windows(was, now, self.grown | self.cut):
                    AIRun.objects.filter(edition=self.edition, input_hash=old_window).update(
                        input_hash=new_window, updated_at=timezone.now()
                    )
            run.input_hash = new
            run.idempotency_key = run.idempotency_key.replace(old, new)
            if "chapter_hashes" in run.summary:
                run.summary = {
                    **run.summary,
                    "chapter_hashes": {c["id"]: c["hash"] for c in after[0]["chapters"]},
                }
            run.save(update_fields=["input_hash", "idempotency_key", "summary", "updated_at"])
            self.edition.text_quality_findings.filter(input_hash=old).update(input_hash=new)
            counts["reviews and audits carried"] += 1

    def _carry_senses(self, counts: Counter) -> None:
        if not self.senses:
            return
        maps = dict(self.edition.reader_supplements["book_senses"]) if self.light else {}
        for chapter in self.edition.chapters.filter(pk__in=self.senses):
            digest = book_senses.fingerprint(chapter, book_senses.blocks(chapter))
            key = str(chapter.pk)
            if self.light:
                maps[key] = {
                    "fingerprint": digest,
                    "blocks": self._moved_units(maps[key]["blocks"]),
                }
                continue
            row = chapter.artifacts.filter(kind=KINDS.BOOK_SENSES, is_current=True).first()
            row.payload = {**row.payload, "blocks": self._moved_units(row.payload["blocks"])}
            row.input_hash = digest
            row.save(update_fields=["payload", "input_hash", "updated_at"])
        if self.light:
            staying = {str(pk) for pk in self.edition.chapters.values_list("pk", flat=True)}
            data = {
                **self.edition.reader_supplements,
                "book_senses": {key: value for key, value in maps.items() if key in staying},
            }
            Edition.objects.filter(pk=self.edition.pk).update(reader_supplements=data)
            self.edition.reader_supplements = data
        counts["word meanings carried"] += 1

    def _moved_units(self, blocks: dict) -> dict:
        present = set(self.edition.blocks.values_list("block_id", flat=True))
        result = {}
        for block_id, units in blocks.items():
            # the words of a piece that went into a paragraph are that paragraph's words
            home, shift = self.joined.get(block_id, (block_id, 0))
            if home not in present:
                continue
            if block_id in self.moves:
                _, text, edits = self.moves[block_id]
                units = [
                    {
                        **unit,
                        "parts": [list(moved_span(text, edits, *part)) for part in unit["parts"]],
                    }
                    for unit in units
                ]
                units = [u for u in units if all(start < end for start, end in u["parts"])]
            if shift:
                units = [
                    {**unit, "parts": [[a + shift, b + shift] for a, b in unit["parts"]]}
                    for unit in units
                ]
            result.setdefault(home, []).extend(units)
        return result

    def _renumbered_cast(self, rows: list[dict]) -> list[dict]:
        """The cards with their chapters' new numbers; what a cut chapter told is told next."""

        last = max(self.numbers.values())
        numbers = {}
        for number in sorted(self.sequences.values(), reverse=True):
            last = self.numbers.get(number, last)
            numbers[number] = last
        result = []
        for card in rows:
            updates = {}
            for update in card["updates"]:
                chapter = numbers.get(update["chapter"], update["chapter"])
                evidence = [
                    {**item, "chapter": numbers.get(item["chapter"], item["chapter"])}
                    for item in update.get("evidence", [])
                ]
                updates[chapter] = {
                    **update,
                    "chapter": chapter,
                    **({"evidence": evidence} if "evidence" in update else {}),
                }
            result.append({**card, "updates": list(updates.values())})
        return result

    def _carry_cast(self) -> None:
        if self.cast_key is None:
            return
        key = self._cast_key()
        tokens = {}
        for draft in self.edition.artifacts.filter(kind=KINDS.CHARACTER_CAST_DRAFT):
            if draft.payload.get("text_key") != self.cast_key:
                continue
            before = character_cast.review_token(draft)
            draft.payload = {
                **draft.payload,
                "text_key": key,
                "cast": self._renumbered_cast(draft.payload["cast"]),
            }
            draft.save(update_fields=["payload", "updated_at"])
            tokens[before] = character_cast.review_token(draft)
        for release in self.edition.artifacts.filter(kind=KINDS.CHARACTER_CAST, is_current=True):
            token = release.payload.get("draft_token")
            release.payload = {
                **release.payload,
                "draft_token": tokens.get(token, token),
                "cast": self._renumbered_cast(release.payload["cast"]),
            }
            release.save(update_fields=["payload", "updated_at"])

    def _carry_notes(self) -> None:
        """Glosses and findings point at characters of a paragraph; move them with it."""

        if not self.moves:
            return
        from almonium_studio.extras.glosses import text_hash

        for note in GlossNote.objects.filter(
            edition=self.edition, block__block_id__in=list(self.moves)
        ).select_related("block"):
            old, text, edits = self.moves[note.block.block_id]
            if note.source_text_hash != text_hash(old):
                continue
            start, end = moved(edits, note.start_offset), moved(edits, note.end_offset)
            if note.status == GlossNote.Status.APPROVED and text[start:end] != note.quote:
                raise ValueError(f"{self.edition.slug}: an edit falls inside a glossed phrase.")
            note.start_offset, note.end_offset = start, end
            note.source_text_hash = text_hash(text)
            note.save(
                update_fields=["start_offset", "end_offset", "source_text_hash", "updated_at"]
            )
        for finding in (
            TextQualityFinding.objects.filter(
                edition=self.edition,
                status=TextQualityFinding.Status.OPEN,
                block__block_id__in=list(self.moves),
                start_offset__isnull=False,
            )
            .exclude(pk__in=self.rehomed)
            .select_related("block")
        ):
            old, text, edits = self.moves[finding.block.block_id]
            start, end = moved(edits, finding.start_offset), moved(edits, finding.end_offset)
            if text[start:end] == finding.original_text:
                finding.start_offset, finding.end_offset = start, end
            else:
                finding.status = TextQualityFinding.Status.SUPERSEDED
            finding.save(update_fields=["start_offset", "end_offset", "status", "updated_at"])

    def verify(self) -> None:
        """The clean-up cost this edition nothing, or it does not happen."""

        from almonium_studio.publishing.gate import publication_blocker

        edition = Edition.objects.select_related("work", "source_edition").get(pk=self.edition.pk)
        if edition.status != self.status:
            raise ValueError(f"{edition.slug} would change from {self.status} to {edition.status}.")
        if not self.blocked and (blocked := publication_blocker(edition)):
            raise ValueError(f"{edition.slug} could no longer be published: {blocked}")
        now = _reader_view(edition)
        lost = [
            pk
            for pk in now
            if pk in self.view
            and pk not in self.cut
            and now[pk] != self.view[pk]
            # a chapter whose reading broke off has nothing to lose: it is told as unread
            # either way, in another word
            and not (self.view[pk][:2] == ("failed", None) and self.view[pk][1:] == now[pk][1:])
        ]
        if lost:
            chapter = edition.chapters.get(pk=lost[0])
            raise ValueError(
                f"{edition.slug}: chapter {chapter.sequence} would read {now[lost[0]][:2]} and not "
                f"{self.view[lost[0]][:2]} ({len(lost)} chapters)."
            )


def _same_windows(before: dict, after: dict, grown: set[str] = frozenset()):
    """The windows of two plans of one edition that are the same stretch of it.

    Those of a chapter that was given a paragraph are not: their answers say nothing of it.
    """

    def by_place(plan):
        chapters = {row["sequence"]: row["id"] for row in plan["chapters"]}
        places = defaultdict(list)
        for window in plan["windows"]:
            places[chapters[window["data"]["chapter_sequence"]]].append(window["hash"])
        return places

    now = by_place(after)
    for chapter, windows in by_place(before).items():
        if chapter in grown:
            continue
        if len(windows) == len(now.get(chapter, ())):
            yield from zip(windows, now[chapter], strict=True)


def _family_pairs(editions: list[Edition], groups: set):
    """Every two editions' blocks of the same paragraph, for the paragraphs in ``groups``."""

    if not groups:
        return []
    by_group = defaultdict(list)
    for block in (
        ContentBlock.objects.filter(edition__in=editions, align_group__in=groups)
        .select_related("edition")
        .order_by("id")
    ):
        by_group[block.align_group].append(block)
    return [(a, b) for blocks in by_group.values() for a in blocks for b in blocks if a.pk != b.pk]


def _carry_links(editions, old_pairs: dict, gone: dict, edits: dict, counts: Counter) -> None:
    """File the sentence links of each edited paragraph under its new text."""

    now = {
        (a.pk, b.pk): (pair_hash(a, b), a, b)
        for a, b in _family_pairs(
            editions,
            {group for group, *_ in old_pairs.values()},
        )
    }
    wanted = {old: ids for ids, (_, old) in old_pairs.items() if now[ids][0] != old}
    digests, rows = list(wanted), []
    for start in range(0, len(digests), _PER_QUERY):
        rows += EditionArtifact.objects.filter(
            edition__in=editions,
            kind=KINDS.SENTENCE_ALIGNMENT,
            input_hash__in=digests[start : start + _PER_QUERY],
        )
    from almonium_studio.alignment.alignment_evidence import payloads_for

    payloads = payloads_for(rows)
    for row in rows:
        new, *blocks = now[wanted[row.input_hash]]
        payload = payloads[row.pk]
        moved_payload = payload
        for side, block in zip(("primary", "secondary"), blocks, strict=True):
            moved_payload = _moved_links(
                moved_payload, side, block, gone.get(block.pk, set()), edits.get(block.pk)
            )
        row.input_hash = new
        if moved_payload != payload:
            row.payload, row.evidence_pack = moved_payload, None
    EditionArtifact.objects.bulk_update(
        rows, ["input_hash", "payload", "evidence_pack"], batch_size=500
    )
    counts["sentence links carried"] += len(rows)


def _moved_links(payload: dict, side: str, block, gone: set[int], edits) -> dict:
    """The links of a paragraph after the edits to one side of it."""

    if not edits:
        return payload
    spans = payload.get(f"{side}_spans")
    if spans is not None:
        # links finer than sentences bring their own stretches of the paragraph
        spans, gone = moved_sentences(block.block_id, block.text, edits, spans)
        payload = {**payload, f"{side}_spans": spans}
    return {**payload, "groups": without_sentences(payload.get("groups", []), side, gone)}


def _link_runs(editions) -> list[tuple]:
    """The runs whose links stand for the text as it is, each with the two editions it linked."""

    from almonium_studio.alignment.offline_sentence_alignment import text_digest

    by_id = {str(edition.pk): edition for edition in editions}
    read, runs = {}, []
    for run in _alignment_runs([edition.pk for edition in editions]):
        two = (by_id.get(str(run.edition_id)), by_id.get(run.summary["secondary_id"]))
        if None in two:
            continue
        rows = inherited_pairs(*two, read)
        if rows and text_digest(rows) == run.input_hash:
            runs.append((run, *two))
    return runs


def _carry_link_runs(runs) -> None:
    from almonium_studio.alignment.offline_sentence_alignment import text_digest

    read = {}
    for run, primary, secondary in runs:
        rows = inherited_pairs(primary, secondary, read)
        if not rows:
            raise ValueError(f"{primary.slug} and {secondary.slug} would no longer be parallel.")
        digest = text_digest(rows)
        key = f"{run.processor_version}:{digest}"
        if (
            digest == run.input_hash
            or PipelineRun.objects.filter(idempotency_key=key).exclude(pk=run.pk).exists()
        ):
            continue
        run.input_hash, run.idempotency_key = digest, key
        run.summary = {**run.summary, "total_blocks": len(rows)}
        run.save(update_fields=["input_hash", "idempotency_key", "summary", "updated_at"])


# What a piece of a cut paragraph may begin with to stand right against the piece before it.
# No quotation mark: » opens a speech in German and closes one in French.
_CLOSING = ",.;:!?…)]"


def _joined(editions: list[Edition], joins: list, edits: dict) -> dict:
    """Give each cut paragraph's first block the words of its pieces, as one more edit to it.

    Returns, by the primary key of each piece, the block it goes into and where it starts
    there. A translator who was handed half a sentence may have begun the next half with
    its comma: such a piece stands against the one before it, with nothing between.
    """

    if not joins:
        return {}
    names = [block for head, tails, _ in joins for block in (head, *tails)]
    joined = {}
    for edition in editions:
        blocks = {block.block_id: block for block in edition.blocks.filter(block_id__in=names)}
        for head_id, tails, separator in joins:
            head = blocks[head_id]
            text = applied(head.text, edits.get(head.pk, []))
            added = ""
            for tail_id in tails:
                tail = blocks[tail_id]
                piece = applied(tail.text, edits.get(tail.pk, []))
                tight = separator == " " and piece[:1] in _CLOSING
                gap = "" if tight or not (text + added) or not piece else separator
                joined[tail.pk] = (head.pk, len(text) + len(added) + len(gap))
                added += gap + piece
            edits[head.pk] = [
                *edits.get(head.pk, []),
                Edit(len(head.text), len(head.text), added),
            ]
    return joined


def _emptied_chapters(source: Edition, remove: set[str]) -> set[int]:
    """The chapters that had text and are left with none."""

    text = defaultdict(set)
    for sequence, block_id in source.blocks.exclude(text="").values_list(
        "chapter__sequence", "block_id"
    ):
        text[sequence].add(block_id)
    return {sequence for sequence, blocks in text.items() if not blocks - remove}


@transaction.atomic
def clean(
    source: Edition,
    cleaning: Cleaning,
    *,
    apply: bool = False,
    but: PipelineRun | None = None,
) -> Counter:
    """Clean ``source`` and everything made from it. A preview does all of it and takes it back.

    Done for real, the words of each changed edition are counted again and the ones on
    Almonium's shelf are published again. ``but`` is the one job that may be running (``busy``).
    """

    book_lock.take(source)

    editions = lineage(source)
    ids = [edition.pk for edition in editions]
    list(
        ContentBlock.objects.select_for_update(no_key=True)
        .filter(edition__in=ids)
        .order_by("id")
        .only("id")
    )
    list(Edition.objects.select_for_update(no_key=True).filter(pk__in=ids).order_by("id"))
    _check(editions, cleaning, but)
    removed_chapters = cleaning.chapters | _emptied_chapters(
        source, cleaning.remove | cleaning.keep
    )
    counts = Counter(editions=len(editions))
    guide = _guide_stamp(source) if _words_only(cleaning) else None
    states = [_Edition(edition) for edition in editions]
    runs = _link_runs(editions)
    edits = {pk: [Edit(*edit) for edit in found] for pk, found in cleaning.edits.items() if found}
    joined = _joined(editions, cleaning.joins, edits)
    pieces = {block for head, tails, _ in cleaning.joins for block in (head, *tails)}
    # the links of a joined paragraph were made for its pieces: they are made again, not carried
    groups = set(
        ContentBlock.objects.filter(pk__in=edits)
        .exclude(block_id__in=cleaning.remove | pieces)
        .exclude(align_group=None)
        .values_list("align_group", flat=True)
    )
    old_pairs = {
        (a.pk, b.pk): (a.align_group, pair_hash(a, b)) for a, b in _family_pairs(editions, groups)
    }
    counts["chapters cut"] = len(removed_chapters)
    counts["blocks cut"] = (
        source.blocks.filter(
            Q(block_id__in=cleaning.remove) | Q(chapter__sequence__in=removed_chapters)
        )
        .exclude(block_id__in=cleaning.keep)
        .count()
    )
    counts["paragraphs edited"] = len(edits)
    if cleaning.joins:
        counts["paragraphs joined"] = len(cleaning.joins)
    new = _named(source, cleaning.inserts)
    if new:
        counts["paragraphs put in"] = sum(len(passages) for _, passages in new)
    opening = _opening(source, cleaning.opening)
    if opening:
        counts["chapters opened"] = 1
    heads = _headings(source, cleaning.heads)
    if heads:
        counts["chapters given their heading"] = len(heads)
    if cleaning.splits:
        counts["chapters begun at their heading"] = len(cleaning.splits)

    for state in states:
        state.passed = bool(cleaning.splits) and _level_passed(state.edition)
        state.change_text(
            cleaning, removed_chapters, edits, joined, new, opening, cleaning.splits, heads
        )
        counts["blocks of another kind"] += state.retyped
    _carry_links(
        editions,
        old_pairs,
        {pk: gone for state in states for pk, gone in state.gone.items()},
        edits,
        counts,
    )
    if cleaning.splits:
        _rehome_links(editions, states, counts)
    for state in states:
        state.carry(counts)
    # Carrying the difficulty readings can refresh the floor while the fidelity
    # audit still points at the old text. Check once both have moved for all levels.
    if any(
        state.edition.edition_type == Edition.EditionType.ADAPTATION and not state.light
        for state in states
    ):
        from almonium_studio.levels.adaptation_floor import refresh_adaptation_floor

        refresh_adaptation_floor(source.work)
    _carry_link_runs([(run, *_fresh(two)) for run, *two in runs])
    for state in states:
        state.verify()
    if guide:
        _carry_guide(source, guide, counts)
    for state in states:
        if state.cut:
            _read_again(state, counts, apply)
    if not apply:
        transaction.set_rollback(True)
        return counts
    for state in states:
        if state.changed:
            _follow_up(state, counts)
    if cleaning.joins or new or opening or heads:
        transaction.on_commit(lambda: _link_again(source))
    for state in states:
        _have_read(state, counts)
    return counts


def _words_only(cleaning: Cleaning) -> bool:
    """Whether paragraphs are only corrected where they stand: none goes, comes, joins or moves."""

    return bool(cleaning.edits) and not (
        cleaning.remove
        or cleaning.chapters
        or cleaning.keep
        or cleaning.roles
        or cleaning.kinds
        or cleaning.joins
        or cleaning.inserts
        or cleaning.opening
        or cleaning.splits
        or cleaning.heads
    )


def _guide_stamp(source: Edition) -> str | None:
    from almonium_studio.extras.book_summaries import stamps

    return stamps([source]).get(source.pk, (None,))[0]


def _carry_guide(source: Edition, before: str, counts: Counter) -> None:
    """The book's guide stands for the corrected words as it stood for the misprinted ones.

    A guide is keyed on every paragraph of its book (``book_summaries.stamps``), so one word
    put right had the whole guide written again, and then every translation of it: the lost
    words put back into thirteen books on 29 December 2026 bought their guides a second time.
    A guide being written at this moment is carried too, and is not thrown away at its end.
    """

    from almonium_studio.extras.book_summaries import STAGE

    after = _guide_stamp(source)
    guides = EditionArtifact.objects.filter(edition=source, kind=KINDS.BOOK_SUMMARY)
    if not after or after == before or guides.filter(input_hash=after).exists():
        return
    counts["guides carried"] += guides.filter(input_hash=before).update(input_hash=after)
    PipelineRun.objects.filter(edition=source, stage=STAGE, input_hash=before).update(
        input_hash=after
    )


def _content(edition: Edition) -> str:
    from almonium_studio.catalog.content_hashes import _edition_content_hash

    return _edition_content_hash(edition)


def _opens_with_heading(chapter: Chapter) -> bool:
    """Whether a chapter's first words are a heading: then its name is its own."""

    first = chapter.blocks.exclude(text="").order_by("sequence").first()
    return first is not None and first.block_type == ContentBlock.BlockType.HEADING


def _level_passed(edition: Edition) -> bool:
    """Whether this is a level that is finished and holds its target as it stands."""

    from almonium_studio.levels.adaptation_quality import adaptation_quality, finished

    quality = adaptation_quality(edition)
    return bool(
        quality.get("adaptation_target")
        and not quality.get("adaptation_blocker")
        and finished(edition)
    )


def _rehome_links(editions: list[Edition], states: list, counts: Counter) -> None:
    """Label the sentence links of each moved paragraph with the chapter it is in now."""

    moved_groups = set(
        ContentBlock.objects.filter(
            chapter_id__in=[pk for state in states for pk in state.cut], align_group__isnull=False
        ).values_list("align_group", flat=True)
    )
    homes = {
        (first.edition_id, pair_hash(first, second)): first.chapter_id
        for first, second in _family_pairs(editions, moved_groups)
    }
    digests, rows = list({digest for _, digest in homes}), []
    for start in range(0, len(digests), _PER_QUERY):
        rows += EditionArtifact.objects.filter(
            edition__in=editions,
            kind=KINDS.SENTENCE_ALIGNMENT,
            input_hash__in=digests[start : start + _PER_QUERY],
        ).only("pk", "edition_id", "input_hash", "chapter_id")
    changed = []
    for row in rows:
        home = homes.get((row.edition_id, row.input_hash))
        if home and row.chapter_id != home:
            row.chapter_id = home
            changed.append(row)
    EditionArtifact.objects.bulk_update(changed, ["chapter"], batch_size=500)
    counts["sentence links moved to a new chapter"] += len(changed)


def _read_again(state: _Edition, counts: Counter, apply: bool) -> None:
    """Have the chapters that were one read as two, and each translation's level with them.

    Only the two chapters of an original or a level are asked about. A translation's level is
    asked in batches of chapters; the old one is shown under the new numbers until the new one
    is there.
    """

    from almonium_studio.difficulty.chapter_analysis import queue_analysis
    from almonium_studio.levels.adaptation_wording import unread_chapters
    from almonium_studio.translations import translation_cefr

    edition_id = str(state.edition.pk)
    if state.edition.is_parallel_translation:
        if translation_cefr.current(state.edition) is None:
            return
        counts["translation levels asked again"] += 1
        queue = translation_cefr.queue
    elif state.analysis:
        counts["chapters read again"] += len(state.cut)
        # a book respelled since it was judged shows levels whose readings are filed under the
        # old words: the whole of it would be read again for the sake of two chapters
        only = set(state.cut) if unread_chapters(state.edition) - state.cut else None

        def queue(pk):
            queue_analysis(pk, only=only)

    else:
        return
    if apply:
        transaction.on_commit(lambda: queue(edition_id), robust=True)


def _have_read(state: _Edition, counts: Counter) -> None:
    """Send the new paragraphs of a translation that had passed to both editors.

    What they read before they are not asked again (``translation_review.read_by_both``), and a
    serious mistake they agree on is put right by the timer that looks after every translation.
    A light copy cannot be sent: a paid job would take it for the working copy.
    """

    from almonium_studio.translations.tasks import review_edition_translation
    from almonium_studio.translations.translation_gate import read_since_written

    if state.light or not state.grown or not read_since_written(state.edition):
        return
    chapters = sorted(
        state.edition.chapters.filter(pk__in=state.grown).values_list("sequence", flat=True)
    )
    edition_id = str(state.edition.pk)
    outbox.enqueue(review_edition_translation, edition_id, chapters)
    counts["translations sent to the editors"] += 1


def _link_again(source: Edition) -> None:
    """Have the sentences of the joined paragraphs linked again: the local job, nothing paid."""

    import logging

    from almonium_studio.alignment.parallel_status import refresh_sentence_alignment

    try:
        refresh_sentence_alignment(Edition.objects.get(pk=source.pk))
    except Exception:
        logging.getLogger(__name__).exception("Could not link %s again", source.slug)


def _follow_up(state: _Edition, counts: Counter) -> None:
    from celery import chain

    from almonium_studio.catalog.tasks import analyze_edition_lexicon
    from almonium_studio.publishing.tasks import publish_edition

    edition, jobs = state.edition, []
    published = state.status == Edition.Status.PUBLISHED
    if published or edition.artifacts.filter(kind=KINDS.USEFUL_WORDS, is_current=True).exists():
        jobs.append(analyze_edition_lexicon.si(str(edition.pk)))
        counts["local vocabulary jobs"] += 1
    if published:
        jobs.append(publish_edition.si(str(edition.pk)))
        counts["publications"] += 1
    if jobs:
        chain(*jobs).apply_async()


def _fresh(editions):
    return [
        Edition.objects.select_related("source_edition").get(pk=edition.pk) for edition in editions
    ]
