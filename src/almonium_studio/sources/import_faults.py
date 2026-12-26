"""The imports somebody should look at, counted by what is wrong and by the library they came from.

Every import is measured as it is stored (``source_shape``), a file that is no book is
refused, and the source check says what it doubts. Each of these was written on its own book,
where nobody read it: the Cyrillic "І" that numbers the chapters of ELTeC's Ukrainian novels
was read as a word, and the chapters of Захар Беркут came out as the matter before the story.
It was found on 26 December 2026 because someone was watching that one import; ten more
novels of the collection were waiting to come in the same way.

``faults`` reads those notes together: one row for a book and a reason. The page ("Imports to
look at") shows them by reason and, inside a reason, by library, because a reason that
several books of one library share is a fault in how that library is read, not in the books.
``tell_patterns`` logs such a pattern as one error, so the alert "Studio logging errors"
reaches a person with it; the clock asks it (``manage.py production_clock``).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta

from django.utils import timezone

from almonium_studio.catalog.models import Edition, PipelineRun, QAWarning, SourceDownload, Work
from almonium_studio.sources import source_shape
from almonium_studio.sources.source_check import NOT_WHOLE_WARNING, STORY_WARNING, WARNING_CODE

logger = logging.getLogger(__name__)

# How far back the page looks unless it is asked for more, in days.
LOOK_BACK_DAYS = 30
NAMELESS_NOTE = "chapters_without_a_name"
UPLOAD = "upload"
# What each reason is called on the page, in the order the page shows them: first the files
# that are no book, then the chapters cut wrong, then what the source check doubts.
REASONS = {
    "not_fetched": "The file could not be fetched",
    "not_read": "The file could not be read",
    "hardly_any_text": "The file holds hardly any text",
    "no_paragraph_breaks": "A chapter came as one paragraph",
    "lines_as_paragraphs": "Every line of the print came as a paragraph",
    "prose_as_verse": "Prose came as verse",
    NOT_WHOLE_WARNING: "The file is not the book: most of it is missing, or it is there twice",
    STORY_WARNING: "The story was not found among the chapters",
    "no_story_chapter": "No chapter was read as the story",
    "small_story": "The story is a small part of the text",
    "few_chapters": "A long book in one or two chapters",
    "one_big_chapter": "One chapter holds much of the book",
    "tiny_chapters": "Many chapters of a few lines",
    "matter_in_story": "A contents list or a preface counted as the story",
    NAMELESS_NOTE: "Chapters without a name",
    WARNING_CODE: "Text that is perhaps not the author's",
    "other": "Another reason",
}
# The notes a person can only wave through here: nothing else reads them. What the source
# check doubts holds paid work, and is settled on the book's own page, beside its text.
NOTES = (source_shape.SHAPE_NOTE, NAMELESS_NOTE)
DOUBTS = (WARNING_CODE, NOT_WHOLE_WARNING, STORY_WARNING, source_shape.UNREADABLE_WARNING)


@dataclass(frozen=True)
class Fault:
    """One thing wrong with one imported book."""

    edition: Edition
    library: str
    reason: str
    said: str
    at: datetime

    @property
    def label(self) -> str:
        return REASONS.get(self.reason, self.reason)


def library_of(edition: Edition) -> str:
    """The library an edition's text was fetched from, or ``UPLOAD`` for a file handed in."""

    download = getattr(edition, "source_download", None)
    return download.source_kind if download else UPLOAD


def library_label(library: str) -> str:
    return dict(SourceDownload.Kind.choices).get(library, "A file handed in")


def _imported():
    """The books this is about: public originals, as they were imported."""

    return {
        "edition__edition_type": Edition.EditionType.ORIGINAL,
        "edition__source_edition": None,
        "edition__work__visibility": Work.Visibility.PUBLIC,
    }


def _shape_faults(since: datetime) -> list[Fault]:
    """What the measurement of each import found; the latest note of a book speaks for it."""

    notes = (
        QAWarning.objects.filter(code=source_shape.SHAPE_NOTE, created_at__gte=since, **_imported())
        .select_related("edition__work", "edition__source_download")
        .order_by("edition_id", "-created_at")
    )
    found, seen = [], set()
    for note in notes:
        if note.edition_id in seen:
            continue
        seen.add(note.edition_id)
        verdict, counts, reasons = source_shape.read_note(note.message)
        if note.resolved_at or verdict != "suspect":
            continue
        for reason in reasons:
            found.append(
                Fault(
                    note.edition,
                    library_of(note.edition),
                    source_shape.reason_kind(reason),
                    f"{reason} ({counts})",
                    note.created_at,
                )
            )
    return found


def _failed(since: datetime) -> list[Fault]:
    """The files that were refused or could not be had, and the ingests that failed."""

    found = []
    downloads = SourceDownload.objects.filter(
        status=SourceDownload.Status.FAILED, updated_at__gte=since, **_imported()
    ).select_related("edition__work")
    for download in downloads:
        kind = source_shape.unreadable_kind(download.error) or "not_fetched"
        found.append(
            Fault(download.edition, download.source_kind, kind, download.error, download.updated_at)
        )
    runs = (
        PipelineRun.objects.filter(
            stage=PipelineRun.Stage.INGEST,
            status=PipelineRun.Status.FAILED,
            updated_at__gte=since,
            edition__status=Edition.Status.FAILED,
            **_imported(),
        )
        .select_related("edition__work", "edition__source_download")
        .order_by("edition_id", "-updated_at")
    )
    seen = set()
    for run in runs:
        if run.edition_id in seen:
            continue
        seen.add(run.edition_id)
        kind = source_shape.unreadable_kind(run.error) or "not_read"
        found.append(Fault(run.edition, library_of(run.edition), kind, run.error, run.updated_at))
    return found


def _noted(since: datetime) -> list[Fault]:
    """What the source check doubts, and the chapters that came without a name."""

    notes = (
        QAWarning.objects.filter(
            code__in=(*DOUBTS, NAMELESS_NOTE),
            resolved_at=None,
            created_at__gte=since,
            **_imported(),
        )
        .select_related("edition__work", "edition__source_download")
        .order_by("created_at")
    )
    found = []
    for note in notes:
        kind = note.code
        if kind == source_shape.UNREADABLE_WARNING:
            kind = source_shape.unreadable_kind(note.message) or "not_read"
        found.append(
            Fault(note.edition, library_of(note.edition), kind, note.message, note.created_at)
        )
    return found


def faults(since: datetime | None = None) -> list[Fault]:
    """Every fault recorded since then on an imported book: one row for a book and a reason.

    A book that has a reason twice (a doubt about two passages, the same file refused and
    measured) has it once, with everything that was said, at the time it was last said.
    """

    since = since or timezone.now() - timedelta(days=LOOK_BACK_DAYS)
    merged: dict[tuple, Fault] = {}
    for fault in (*_failed(since), *_shape_faults(since), *_noted(since)):
        key = (fault.edition.pk, fault.reason)
        before = merged.get(key)
        if before is None:
            merged[key] = fault
            continue
        said = before.said if fault.said in before.said else f"{before.said}\n{fault.said}"
        merged[key] = Fault(
            before.edition, before.library, before.reason, said, max(before.at, fault.at)
        )
    return list(merged.values())


def grouped(found: list[Fault]) -> list[dict]:
    """The faults by reason and, inside a reason, by library, the largest first."""

    order = list(REASONS)
    by_reason: dict[str, dict[str, list[Fault]]] = {}
    for fault in found:
        by_reason.setdefault(fault.reason, {}).setdefault(fault.library, []).append(fault)
    groups = []
    for reason in sorted(by_reason, key=lambda key: order.index(key) if key in order else 99):
        libraries = [
            {
                "library": library,
                "label": library_label(library),
                "books": sorted(books, key=lambda fault: fault.at, reverse=True),
            }
            for library, books in by_reason[reason].items()
        ]
        libraries.sort(key=lambda row: (-len(row["books"]), row["label"]))
        groups.append(
            {
                "reason": reason,
                "label": REASONS.get(reason, reason),
                "count": sum(len(row["books"]) for row in libraries),
                "libraries": libraries,
                "waved": reason in WAVED,
            }
        )
    return groups


# The reasons that come from a note nobody else reads, which ``looked_at`` can settle.
WAVED = frozenset(
    {
        kind
        for kind, _ in source_shape.REASON_KINDS
        if kind not in dict(source_shape.UNREADABLE_KINDS)
    }
    | {NAMELESS_NOTE, "other"}
)


def looked_at(edition: Edition, user=None) -> int:
    """Somebody looked at the book and its chapters are right: settle the notes that said so.

    Only the two notes nobody else reads (the measured shape, chapters without a name). What
    the source check doubts holds paid work and is settled where the text is.
    """

    return edition.warnings.filter(code__in=NOTES, resolved_at=None).update(
        resolved_at=timezone.now(), resolved_by=user if getattr(user, "pk", None) else None
    )
