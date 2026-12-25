"""Keeping the library in step between environments."""

from __future__ import annotations

from django.db import models
from django.utils import timezone

from almonium_studio.catalog.models.base import TimestampedModel
from almonium_studio.catalog.models.library import Edition


class EditionFingerprint(models.Model):
    """The digest an edition is advertised under to the environments it syncs with.

    It is the fingerprint its promotion bundle would carry (``promotion._fingerprint``), which
    takes seconds on a long book (Bleak House: ten), so it is kept here and computed again only
    once the database has noted a change to the edition (``EditionChange``). A table of its
    own, because saving it on the edition would itself be noted as a change.
    """

    edition = models.OneToOneField(
        Edition, related_name="sync_fingerprint", on_delete=models.CASCADE, primary_key=True
    )
    fingerprint = models.CharField(max_length=64)
    reader_fingerprint = models.CharField(max_length=64, blank=True, default="", db_default="")
    reader_changed_at = models.DateTimeField(null=True)
    # when it was last computed; no longer read (the change notes decide), kept so the build
    # still running beside a new one during a rollout finds its column
    marker = models.DateTimeField()
    # when the content last changed: the computation at which the fingerprint took a new value
    changed_at = models.DateTimeField()
    computed_at = models.DateTimeField(auto_now=True)


class EditionChange(models.Model):
    """A note that something in an edition's fingerprint changed, written by the database.

    Database triggers (migration 0066, ``publishing/change_notes.py``) add one for every insert,
    update or delete on the edition and on every table its fingerprint covers
    (``promotion.EDITION_TABLES``), bulk updates and deletes included. Until 4 December 2026 a
    change was read from the newest ``updated_at``, which a delete or a bulk update never
    moves: a quarter of the laptop's stored fingerprints were stale and the sync pushed the
    same ten books on every pass. A fingerprint is computed again while a note for its edition
    remains; the notes it was computed after are then deleted.
    """

    id = models.BigAutoField(primary_key=True)
    # no foreign key: the note of a deleted edition outlives it until the next pass
    edition_id = models.UUIDField(db_index=True)


class SyncPeerEdition(TimestampedModel):
    """What this environment and one peer last agreed an edition was.

    ``base`` is the fingerprint both held at their last agreement. Against it each side's
    current fingerprint says who changed the edition since: only the peer (take theirs), only
    this side (theirs is behind), or both (a conflict, left for a person). No foreign key: the
    edition may exist on one side only.
    """

    class State(models.TextChoices):
        SYNCED = "synced", "In step"
        CONFLICT = "conflict", "Changed on both sides"
        HELD = "held", "Waiting"
        FAILED = "failed", "Failed"

    peer = models.CharField(max_length=40)
    edition_id = models.UUIDField()
    slug = models.SlugField(max_length=180)
    base = models.CharField(max_length=64, blank=True)
    # each side's fingerprint when a conflict was found, so a person's choice moves ``base``
    ours = models.CharField(max_length=64, blank=True)
    theirs = models.CharField(max_length=64, blank=True)
    state = models.CharField(max_length=12, choices=State.choices, default=State.SYNCED)
    note = models.TextField(blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["peer", "edition_id"], name="sync_peer_edition_once")
        ]
        ordering = ["peer", "slug"]


class SyncRun(models.Model):
    """One pass of this environment over one peer, as the dashboard shows it."""

    class Status(models.TextChoices):
        RUNNING = "running", "Running"
        DONE = "done", "Done"
        BLOCKED = "blocked", "Blocked"
        FAILED = "failed", "Failed"

    peer = models.CharField(max_length=40)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.RUNNING)
    started_at = models.DateTimeField(default=timezone.now)
    finished_at = models.DateTimeField(null=True, blank=True)
    # counts and the editions behind them: pulled, pushed, removed, held, conflicts, waiting
    summary = models.JSONField(default=dict, blank=True)
    note = models.TextField(blank=True)

    class Meta:
        ordering = ["-started_at"]
        indexes = [models.Index(fields=["peer", "-started_at"], name="sync_run_peer_recent")]
