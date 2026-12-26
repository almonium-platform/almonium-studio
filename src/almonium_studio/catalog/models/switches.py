"""What the owner switches on and off, and the lists of books to make."""

from __future__ import annotations

import uuid

from django.db import models

from almonium_studio.catalog.models.base import TimestampedModel
from almonium_studio.catalog.models.library import Edition


class PublishSwitch(TimestampedModel):
    """Whether ready editions are published by themselves here; one row, pressed on the dashboard.

    No row is on: a ready edition is published on the next pass of the sync loop, and from
    there the sync carries it to the other environments (docs/SYNC.md).
    """

    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    auto_publish = models.BooleanField(default=True)
    changed_by = models.CharField(max_length=150, blank=True)

    def __str__(self) -> str:
        return "auto-publish on" if self.auto_publish else "auto-publish off"


class FactorySwitch(TimestampedModel):
    """Whether the factory starts new books, pressed on the dashboard; one row.

    No row is a paused factory: nothing new is started until the owner presses Start. The
    tick writes down what it last did, so the dashboard can say why nothing started.
    """

    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    running = models.BooleanField(default=False)
    changed_by = models.CharField(max_length=150, blank=True)
    ticked_at = models.DateTimeField(null=True, blank=True)
    tick_note = models.CharField(max_length=300, blank=True)
    # Only work already started is finished (productions/only_started.py): no new book, production,
    # level or language is begun, whoever asks, while it is on; held work is still taken up.
    only_started = models.BooleanField(default=False)
    only_started_by = models.CharField(max_length=150, blank=True)

    def __str__(self) -> str:
        return "factory running" if self.running else "factory paused"


class BookPause(TimestampedModel):
    """A book the owner has stopped for now.

    Its production starts nothing new while the row exists: a job a step already started
    finishes and is adopted when the book is resumed, and the time paused does not count
    against a step's timeout. Ingestion is free and goes on. The row is its own so that no
    save of the edition or of the production's state can lose it; it is not promoted.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    edition = models.OneToOneField(Edition, on_delete=models.CASCADE, related_name="book_pause")
    note = models.CharField(max_length=200, blank=True)

    def __str__(self) -> str:
        return f"{self.edition_id} paused"


class PreparedBookQueue(TimestampedModel):
    """A named, ordered snapshot of the source editions selected for a goal."""

    class Goal(models.TextChoices):
        IMPORT = "import", "Bring books into Studio"
        STARTED = "started", "Finish started work"
        TRANSLATIONS = "translations", "Finish requested translations"
        ADAPTATIONS = "adaptations", "Finish requested adaptations"
        FINAL = "final", "Reach the final adaptation level"

    name = models.CharField(max_length=160, unique=True)
    goal = models.CharField(max_length=16, choices=Goal.choices)
    hand_picked = models.BooleanField(default=False)
    # UUID strings keep order and let a preview identify a source removed since preparation.
    edition_ids = models.JSONField(default=list)
    book_references = models.JSONField(default=list, blank=True)
    # What came of bringing each reference in for the shelf alone (book_queues.bring_in), by
    # "kind:id": {"edition": id} once its download was started, {"refused": reason} otherwise.
    shelf_outcomes = models.JSONField(default=dict, blank=True, db_default={})
    # The day an import list is brought in by itself (book_queues.bring_in_due), and before
    # which nothing of it is fetched: a book that becomes free on 1 January waits for that day.
    bring_in_from = models.DateField(null=True, blank=True)

    @property
    def member_count(self):
        return len(self.edition_ids) + len(self.book_references)
