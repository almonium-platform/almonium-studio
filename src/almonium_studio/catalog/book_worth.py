"""Why each book is on the shelf, what it is worth, and the owner's no to spending on it.

By 25 December 2026 the shelf held almost two hundred books and nobody could say of most of
them why they were there: some were a country's school reading, some came with an overnight
batch, seven were there so that a learner of a smaller language finds one book. Levels and
translations had been paid for on books that nobody would have chosen for them.

So a work carries its reasons (``shelf_tags``, from ``TAGS``), a score from 1 to 5 of what it
can bring in readers and search traffic (``shelf_score``, the owner's to change), a second
reader's score beside it (``shelf_second_score``), and one line saying why (``shelf_note``).
The score is an estimate and stops nothing. What stops spending is ``no_spending``: with it
on, ``queue_production`` refuses the book whoever asks, the factory included, until the owner
turns it off on the page **Why each book is here**. A production already running is finished.
"""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal

from django.db.models import Sum

from almonium_studio.catalog.models import AIRun, Edition, Work

TAGS = {
    "school": "School reading in its country",
    "popular": "Widely known abroad",
    "short": "Short",
    "small-language": "One book for a smaller language",
    "children": "Children's",
    "horror": "Horror",
    "crime": "Crime and mystery",
    "adventure": "Adventure",
    "sci-fi": "Science fiction and fantasy",
    "romance": "Romance",
    "humour": "Humour",
    "women": "Read for its women",
    "stories": "A collection of stories",
    "long": "Long",
    "accident": "Came by accident",
    "broken": "The text is incomplete",
}
SCORES = (1, 2, 3, 4, 5)
TRANSLATIONS = (
    Edition.EditionType.HUMAN_TRANSLATION,
    Edition.EditionType.MACHINE_TRANSLATION,
)


def held(edition: Edition) -> bool:
    """Whether the owner has said no to any more paid work on this edition's book."""

    return edition.work.no_spending


def refusal(edition: Edition) -> str:
    return (
        f'{edition.work.title} is marked "no more spending" on the page Why each book is here'
        f"{': ' + edition.work.shelf_note if edition.work.shelf_note else ''}. "
        "Nothing is produced for it until the mark is taken off there."
    )


def mark(
    work: Work,
    *,
    tags: list[str] | None = None,
    score: int | None = None,
    second_score: int | None = None,
    note: str | None = None,
    no_spending: bool | None = None,
) -> Work:
    """Write what is named and leave the rest; a score of 0 clears it."""

    if tags is not None:
        unknown = [tag for tag in tags if tag not in TAGS]
        if unknown:
            raise ValueError(
                f"Unknown reason: {', '.join(unknown)}. Choose from {', '.join(TAGS)}."
            )
        work.shelf_tags = [tag for tag in TAGS if tag in tags]
    for name, value in (("shelf_score", score), ("shelf_second_score", second_score)):
        if value is None:
            continue
        if value and value not in SCORES:
            raise ValueError("A score is a whole number from 1 to 5.")
        setattr(work, name, value or None)
    if note is not None:
        work.shelf_note = note.strip()[:300]
    if no_spending is not None:
        work.no_spending = no_spending
    work.save(
        update_fields=[
            "shelf_tags",
            "shelf_score",
            "shelf_second_score",
            "shelf_note",
            "no_spending",
            "updated_at",
        ]
    )
    return work


def rows() -> list[dict]:
    """Every public book with its reasons and the figures they are weighed against."""

    works = list(Work.objects.filter(visibility=Work.Visibility.PUBLIC))
    editions = defaultdict(list)
    for edition in Edition.objects.filter(work__in=works).only(
        "id",
        "work_id",
        "slug",
        "language",
        "edition_type",
        "cefr_level",
        "word_count",
        "status",
        "sample",
    ):
        editions[edition.work_id].append(edition)
    spent = {
        row["edition__work_id"]: row["total"] or Decimal(0)
        for row in AIRun.objects.filter(edition__work__in=works)
        .values("edition__work_id")
        .annotate(total=Sum("estimated_cost_usd"))
    }
    result = []
    for work in works:
        own = editions[work.id]
        original = next((e for e in own if e.edition_type == Edition.EditionType.ORIGINAL), None)
        if original is None:
            continue
        result.append(
            {
                "work": work,
                "original": original,
                "words": original.word_count,
                "levels": sorted(
                    e.cefr_level
                    for e in own
                    if e.edition_type == Edition.EditionType.ADAPTATION
                    and e.cefr_level
                    and not e.sample
                ),
                "samples": sorted(e.cefr_level for e in own if e.sample and e.cefr_level),
                # Written, and no level confirmed for them: still at work, or not reached.
                "unconfirmed": sum(
                    e.edition_type == Edition.EditionType.ADAPTATION and not e.cefr_level
                    for e in own
                ),
                "translations": sum(e.edition_type in TRANSLATIONS for e in own),
                "published": original.status == Edition.Status.PUBLISHED,
                "spent": spent.get(work.id, Decimal(0)),
                "tags": [(tag, TAGS.get(tag, tag)) for tag in work.shelf_tags],
            }
        )
    return result
