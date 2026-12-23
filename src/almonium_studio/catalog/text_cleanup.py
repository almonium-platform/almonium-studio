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
"""

from __future__ import annotations

import uuid
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from almonium_studio import __version__, ingest_processor_version
from almonium_studio.catalog import book_senses, character_cast
from almonium_studio.catalog.chapter_projections import reckon_book
from almonium_studio.catalog.front_matter import _same_title
from almonium_studio.catalog.image_cleanup import (
    _alignment_runs,
    _analysis_plan,
    _carry,
    _carry_analysis,
    _sentence_hash,
)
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
from almonium_studio.catalog.parallel_content import inherited_pairs, pair_hash
from almonium_studio.processing.text_edits import (
    Edit,
    applied,
    moved,
    moved_sentences,
    moved_span,
    without_sentences,
)

KINDS = EditionArtifact.Kind
READINGS = (KINDS.DIFFICULTY, KINDS.CHAPTER_SUMMARY)
_ACTIVE = (PipelineRun.Status.QUEUED, PipelineRun.Status.RUNNING)
_PER_QUERY = 5000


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


def busy(work_id, *, but: PipelineRun | None = None) -> bool:
    """Whether a job of the work is queued or running.

    ``but`` is the source check's own run: a production stands still until it is done, so
    neither of the two counts against it.
    """

    from almonium_studio.catalog.production import VERSION as PRODUCTION

    active = PipelineRun.objects.filter(edition__work_id=work_id, status__in=_ACTIVE)
    if but is not None:
        active = active.exclude(pk=but.pk).exclude(processor_version=PRODUCTION)
    return active.exists()


def _check(editions: list[Edition], cleaning: Cleaning, but: PipelineRun | None) -> None:
    source = editions[0]
    if source.edition_type != Edition.EditionType.ORIGINAL:
        raise ValueError(f"{source.slug} is not an original; clean its source instead.")
    if busy(source.work_id, but=but):
        raise ValueError("The work has a queued or running job.")
    ours = dict(source.blocks.values_list("block_id", "chapter__sequence"))
    if (cleaning.remove | cleaning.keep) - set(ours):
        raise ValueError(f"{source.slug} has no such block.")
    leaving = Q(block_id__in=cleaning.remove) | Q(chapter__sequence__in=cleaning.chapters)
    if not source.blocks.exclude(text="").exclude(leaving).exists():
        raise ValueError(f"Nothing would be left of {source.slug}.")
    for edition in editions[1:]:
        theirs = dict(edition.blocks.values_list("block_id", "chapter__sequence"))
        # a translation has no block for a picture or a separator; nothing else may be missing
        if any(ours.get(block) != chapter for block, chapter in theirs.items()):
            raise ValueError(f"{edition.slug} does not mirror the chapters of {source.slug}.")
        if source.blocks.exclude(text="").exclude(block_id__in=theirs).exists():
            raise ValueError(f"{edition.slug} does not mirror the chapters of {source.slug}.")
    if GlossNote.objects.filter(
        block__edition__in=editions, block__block_id__in=cleaning.remove
    ).exists():
        raise ValueError("A block to remove has an explicit gloss.")


def _reader_view(edition: Edition) -> dict:
    """What a reader is told of each chapter, by the chapter's id."""

    from almonium_studio.catalog.public_chapters import public_chapters

    return {
        row["id"]: (row["analysisStatus"], row["cefrEstimate"], tuple(row["descriptions"]))
        for row in public_chapters(edition)
    }


def _hashes(edition: Edition) -> dict[str, tuple[str, str]]:
    """Each chapter's text as the readings name it, and as the judges of a level name it."""

    from almonium_studio.catalog.adaptation_wording import text_hash
    from almonium_studio.catalog.chapter_analysis import chapter_blocks, chapter_hash

    return {
        str(chapter.pk): (chapter_hash(edition, chapter, blocks), text_hash(blocks))
        for chapter in edition.chapters.prefetch_related("blocks")
        for blocks in (chapter_blocks(chapter),)
    }


def _checks(edition: Edition) -> dict:
    """The plan of each finished paid check of the edition's text, by the run that made it."""

    from almonium_studio.catalog.fidelity_audit import (
        AUDIT_VERSION,
        _edition_audit_hash,
        edition_plan,
    )
    from almonium_studio.catalog.translation_review import REVIEW_VERSION, review_plan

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
        from almonium_studio.catalog.tasks import _edition_content_hash, publication_blocker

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

    def change_text(self, cleaning: Cleaning, removed_chapters: set[int], edits: dict) -> None:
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
        after = dict(edition.chapters.values_list("pk", "sequence"))
        self.numbers = {number: after[pk] for pk, number in self.sequences.items() if pk in after}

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
            changed.append(block)
            if block.block_type == ContentBlock.BlockType.HEADING:
                self._rename(block.chapter_id, self.moves[block.block_id][0], text)
        ContentBlock.objects.bulk_update(changed, ["text", "sentences", "updated_at"])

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
        self.changed = after != self.text or bool(self.archive["titles"])
        remarked = self.roles != dict(edition.chapters.values_list("pk", "analysis_role"))
        if after != self.text:
            self._record(after)
            self._carry_source_check()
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

    def _carry_source_check(self) -> None:
        """The book was checked for what is not the author's; less of it needs no new check."""

        from almonium_studio.catalog.tasks import _edition_content_hash

        self.edition.pipeline_runs.filter(
            stage=PipelineRun.Stage.SOURCE_CHECK, input_hash=self.content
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
        now = _hashes(edition)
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
                }
                row.save(update_fields=["payload", "updated_at"])
        worded = {
            (pk, old[1]): now[pk][1]
            for pk, old in self.hashes.items()
            if pk in now and old[1] != now[pk][1]
        }
        if worded and edition.edition_type == Edition.EditionType.ADAPTATION:
            from almonium_studio.catalog.adaptation_wording import WORDING_VERSION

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

    def _carry_checks(self, counts: Counter) -> None:
        """File a finished review or audit, and each answer it was made of, under the new text."""

        if not self.checks:
            return
        from almonium_studio.catalog.fidelity_audit import _edition_audit_hash, edition_plan
        from almonium_studio.catalog.translation_review import REVIEW_VERSION, review_plan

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
                for old_window, new_window in _same_windows(was, now):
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
            if block_id not in present:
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
            result[block_id] = units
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
        from almonium_studio.catalog.glosses import text_hash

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
        for finding in TextQualityFinding.objects.filter(
            edition=self.edition,
            status=TextQualityFinding.Status.OPEN,
            block__block_id__in=list(self.moves),
            start_offset__isnull=False,
        ).select_related("block"):
            old, text, edits = self.moves[finding.block.block_id]
            start, end = moved(edits, finding.start_offset), moved(edits, finding.end_offset)
            if text[start:end] == finding.original_text:
                finding.start_offset, finding.end_offset = start, end
            else:
                finding.status = TextQualityFinding.Status.SUPERSEDED
            finding.save(update_fields=["start_offset", "end_offset", "status", "updated_at"])

    def verify(self) -> None:
        """The clean-up cost this edition nothing, or it does not happen."""

        from almonium_studio.catalog.tasks import publication_blocker

        edition = Edition.objects.select_related("work", "source_edition").get(pk=self.edition.pk)
        if edition.status != self.status:
            raise ValueError(f"{edition.slug} would change from {self.status} to {edition.status}.")
        if not self.blocked and (blocked := publication_blocker(edition)):
            raise ValueError(f"{edition.slug} could no longer be published: {blocked}")
        now = _reader_view(edition)
        lost = [pk for pk in now if now[pk] != self.view[pk]]
        if lost:
            chapter = edition.chapters.get(pk=lost[0])
            raise ValueError(
                f"{edition.slug}: chapter {chapter.sequence} would read {now[lost[0]][:2]} and not "
                f"{self.view[lost[0]][:2]} ({len(lost)} chapters)."
            )


def _same_windows(before: dict, after: dict):
    """The windows of two plans of one edition that are the same stretch of it."""

    def by_place(plan):
        chapters = {row["sequence"]: row["id"] for row in plan["chapters"]}
        places = defaultdict(list)
        for window in plan["windows"]:
            places[chapters[window["data"]["chapter_sequence"]]].append(window["hash"])
        return places

    now = by_place(after)
    for chapter, windows in by_place(before).items():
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
    from almonium_studio.catalog.alignment_evidence import payloads_for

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

    from almonium_studio.catalog.offline_sentence_alignment import _digest

    by_id = {str(edition.pk): edition for edition in editions}
    read, runs = {}, []
    for run in _alignment_runs([edition.pk for edition in editions]):
        two = (by_id.get(str(run.edition_id)), by_id.get(run.summary["secondary_id"]))
        if None in two:
            continue
        rows = inherited_pairs(*two, read)
        if rows and _digest(rows) == run.input_hash:
            runs.append((run, *two))
    return runs


def _carry_link_runs(runs) -> None:
    from almonium_studio.catalog.offline_sentence_alignment import _digest

    read = {}
    for run, primary, secondary in runs:
        rows = inherited_pairs(primary, secondary, read)
        if not rows:
            raise ValueError(f"{primary.slug} and {secondary.slug} would no longer be parallel.")
        digest = _digest(rows)
        key = f"{run.processor_version}:{digest}"
        if (
            digest == run.input_hash
            or PipelineRun.objects.filter(idempotency_key=key).exclude(pk=run.pk).exists()
        ):
            continue
        run.input_hash, run.idempotency_key = digest, key
        run.summary = {**run.summary, "total_blocks": len(rows)}
        run.save(update_fields=["input_hash", "idempotency_key", "summary", "updated_at"])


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

    editions = lineage(source)
    ids = [edition.pk for edition in editions]
    list(ContentBlock.objects.select_for_update().filter(edition__in=ids).order_by("id").only("id"))
    list(Edition.objects.select_for_update().filter(pk__in=ids).order_by("id"))
    _check(editions, cleaning, but)
    removed_chapters = cleaning.chapters | _emptied_chapters(
        source, cleaning.remove | cleaning.keep
    )
    counts = Counter(editions=len(editions))
    states = [_Edition(edition) for edition in editions]
    runs = _link_runs(editions)
    edits = {pk: [Edit(*edit) for edit in found] for pk, found in cleaning.edits.items() if found}
    groups = set(
        ContentBlock.objects.filter(pk__in=edits)
        .exclude(block_id__in=cleaning.remove)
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

    for state in states:
        state.change_text(cleaning, removed_chapters, edits)
    _carry_links(
        editions,
        old_pairs,
        {pk: gone for state in states for pk, gone in state.gone.items()},
        edits,
        counts,
    )
    for state in states:
        state.carry(counts)
    _carry_link_runs([(run, *_fresh(two)) for run, *two in runs])
    for state in states:
        state.verify()
    if not apply:
        transaction.set_rollback(True)
        return counts
    for state in states:
        if state.changed:
            _follow_up(state, counts)
    return counts


def _follow_up(state: _Edition, counts: Counter) -> None:
    from celery import chain

    from almonium_studio.catalog.tasks import analyze_edition_lexicon, publish_edition

    edition, jobs = state.edition, []
    published = state.status == Edition.Status.PUBLISHED
    if published or edition.artifacts.filter(kind=KINDS.USEFUL_WORDS, is_current=True).exists():
        jobs.append(analyze_edition_lexicon.si(str(edition.pk)))
        counts["local vocabulary jobs"] += 1
    if published:
        jobs.append(publish_edition.si(str(edition.pk)))
        counts["publications"] += 1
    if jobs:
        transaction.on_commit(lambda: chain(*jobs).apply_async())


def _fresh(editions):
    return [
        Edition.objects.select_related("source_edition").get(pk=edition.pk) for edition in editions
    ]
