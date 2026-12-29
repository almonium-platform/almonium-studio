"""The books themselves: works, editions, their chapters and paragraphs, and what was removed."""

from __future__ import annotations

import uuid
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.core.validators import FileExtensionValidator
from django.db import models
from django.utils import timezone

from almonium_studio.catalog.models.base import TimestampedModel
from almonium_studio.languages import LANGUAGE_CHOICES


class Work(TimestampedModel):
    class Visibility(models.TextChoices):
        PUBLIC = "public", "Public catalog"
        PRIVATE = "private", "Private import"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    slug = models.SlugField(max_length=160, unique=True)
    title = models.CharField(max_length=500)
    author = models.CharField(max_length=300)
    description = models.TextField(blank=True)
    original_language = models.CharField(max_length=35, choices=LANGUAGE_CHOICES)
    publication_year = models.PositiveSmallIntegerField(null=True, blank=True)
    # The regional form of the language the author wrote in, as a BCP 47 tag (en-US, en-GB);
    # blank until a model was sure of it (spellings/original_variety.py). It says what an
    # English original should be spelled like (spellings/spelling.py). It does not travel in
    # bundles: it is asked where the book is.
    original_variety = models.CharField(max_length=12, blank=True, default="", db_default="")
    cover_url = models.URLField(max_length=1000, blank=True)
    visibility = models.CharField(
        max_length=10,
        choices=Visibility.choices,
        default=Visibility.PUBLIC,
    )
    owner_id = models.UUIDField(null=True, blank=True)
    owner_label = models.CharField(max_length=150, blank=True)
    # Private imports: who supplied each bibliographic field ("user", "source",
    # or "ai"), and when detection finished so the owner can be asked to confirm.
    metadata_provenance = models.JSONField(default=dict, blank=True)
    metadata_detected_at = models.DateTimeField(null=True, blank=True)
    metadata_confirmed_at = models.DateTimeField(null=True, blank=True)
    # The lowest level a faithful adaptation of this book has reached both of
    # its gates at: the blind difficulty judge at target and a fidelity audit
    # with no open material findings. Derived from the editions and floor
    # probes that exist, never typed in; the evidence names the runs.
    adapts_to = models.CharField(max_length=2, null=True, blank=True, editable=False)
    adaptation_evidence = models.JSONField(default=dict, blank=True, editable=False)
    # Why the book is on the shelf and what it is worth to us (catalog/book_worth.py): the
    # reasons as tags, the owner's score from 1 to 5, a second reader's score beside it, and one
    # line saying why. ``no_spending`` is the owner's no to any more paid work on the book: no
    # production is started for it by anyone until it is turned off.
    shelf_tags = models.JSONField(default=list, blank=True, db_default=[])
    shelf_score = models.PositiveSmallIntegerField(null=True, blank=True)
    shelf_second_score = models.PositiveSmallIntegerField(null=True, blank=True)
    shelf_note = models.CharField(max_length=300, blank=True, default="", db_default="")
    no_spending = models.BooleanField(default=False, db_default=False)

    class Meta:
        ordering = ["author", "title"]

    def __str__(self) -> str:
        return f"{self.author} — {self.title}"


class RemovalReason(models.TextChoices):
    """Why a book is being taken out of Almonium.

    A withdrawal request and the tombstone it ends in describe the same event,
    so they name their reasons from one list rather than two that can drift.
    """

    COPYRIGHT = "copyright", "Copyright claim"
    OWNER_REQUEST = "owner_request", "Owner request"
    MISTAKE = "mistake", "Uploaded in error"
    SUPERSEDED = "superseded", "Superseded by another edition"
    OTHER = "other", "Other"


def source_upload_path(instance: Edition, filename: str) -> str:
    extension = Path(filename).suffix.lower()
    return f"sources/{instance.id}/{uuid.uuid4()}{extension}"


class Edition(TimestampedModel):
    class LiteraryRegister(models.TextChoices):
        CONTEMPORARY = "contemporary neutral", "Contemporary neutral"
        PERIOD_FAITHFUL = "period-faithful", "Period-faithful"
        LIGHTLY_MODERNISED = "lightly modernised", "Lightly modernised"

    class CEFRLevel(models.TextChoices):
        A1 = "A1", "A1"
        A2 = "A2", "A2"
        B1 = "B1", "B1"
        B2 = "B2", "B2"
        C1 = "C1", "C1"
        C2 = "C2", "C2"

    class LevelSource(models.TextChoices):
        ANALYSIS = "analysis", "Chapter analysis"
        EDITOR = "editor", "Editor"
        TARGET = "target", "Adaptation target"

    class EditionType(models.TextChoices):
        ORIGINAL = "original", "Original"
        HUMAN_TRANSLATION = "human_translation", "Human translation"
        MACHINE_TRANSLATION = "machine_translation", "Machine translation"
        ADAPTATION = "adaptation", "Level adaptation"
        ABRIDGEMENT = "abridgement", "Abridgement"

    class ParallelRole(models.TextChoices):
        """How this edition participates in the work's canonical block tree."""

        CANONICAL = "canonical", "Canonical original"
        PARALLEL = "parallel", "Parallel edition"
        STANDALONE = "standalone", "Standalone edition"

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        QUEUED = "queued", "Queued"
        PROCESSING = "processing", "Processing"
        REVIEW = "review", "Needs review"
        READY = "ready", "Ready"
        PUBLISHED = "published", "Published"
        FAILED = "failed", "Failed"

    class HoldReason(models.TextChoices):
        BETTER_TEXT = "better_text", "Needs a better text"
        INCOMPLETE = "incomplete", "The file lacks the book"
        REPLACED = "replaced", "Another edition stands in for it"
        DROPPED = "dropped", "Dropped"
        OTHER = "other", "Other"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    slug = models.SlugField(max_length=180, unique=True)
    work = models.ForeignKey(Work, related_name="editions", on_delete=models.PROTECT)
    source_edition = models.ForeignKey(
        "self",
        related_name="derived_editions",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        help_text=(
            "The edition this one was generated from, block for block. Set on parallel "
            "editions only: an independently imported text names its work and nothing "
            "else, and its correspondence to the canonical text, if wanted, is inferred "
            "on demand."
        ),
    )
    title = models.CharField(max_length=500)
    author = models.CharField(max_length=300)
    description = models.TextField(
        blank=True,
        help_text="The blurb in this edition's language; blank means the work's own.",
    )
    language = models.CharField(max_length=35, choices=LANGUAGE_CHOICES)
    edition_type = models.CharField(
        max_length=32,
        choices=EditionType.choices,
        default=EditionType.ORIGINAL,
    )
    translator = models.CharField(max_length=300, blank=True)
    literary_register = models.CharField(
        max_length=32,
        choices=LiteraryRegister.choices,
        blank=True,
        help_text="Generation register; blank means unknown or not applicable.",
    )
    cefr_level = models.CharField(
        max_length=2,
        choices=CEFRLevel.choices,
        null=True,
        blank=True,
    )
    cefr_level_source = models.CharField(
        max_length=10,
        choices=LevelSource.choices,
        blank=True,
        help_text=(
            "Who last set the level. Chapter analysis fills it in and keeps it current "
            "unless an editor chose a level; blank is an unclaimed value, such as an "
            "upload-time guess, that analysis may replace."
        ),
    )
    parallel_role = models.CharField(
        max_length=12,
        choices=ParallelRole.choices,
        default=ParallelRole.CANONICAL,
        help_text=(
            "Canonical editions root the block tree. Parallel editions are generated "
            "block-for-block from the canonical text and can be read side by side. "
            "Standalone editions are read on their own and are never block-synchronised."
        ),
    )
    schema_version = models.PositiveSmallIntegerField(default=3)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    word_count = models.PositiveIntegerField(default=0)
    source_file = models.FileField(
        upload_to=source_upload_path,
        validators=[FileExtensionValidator(["epub", "xml"])],
        blank=True,
    )
    source_sha256 = models.CharField(max_length=64, blank=True)
    published_book_id = models.UUIDField(null=True, blank=True)
    published_at = models.DateTimeField(null=True, blank=True)
    # The product API's own id for the job or suggestion that asked for this
    # edition. It is the idempotency key of the internal endpoints and rides the
    # publication payload back, so the API can settle what it started.
    external_job_id = models.UUIDField(null=True, blank=True, db_index=True)
    # A translation the product API ordered goes out on its own once it lands
    # clean; one that needs review still waits for an editor.
    auto_publish = models.BooleanField(default=False)
    # Set when a person unpublishes the edition, cleared when it is published again: the
    # automatic publication of ready editions (release_state.publish_ready_automatically)
    # leaves it alone. This environment's own; it does not travel.
    keep_unpublished = models.BooleanField(default=False)
    # Why a translation's title and author are the right ones, in one line: a person set them,
    # or the national library has the book under them. While it says something, making the
    # title page again leaves both as they are (translations/metadata_translation.py).
    # Nullable for the reason given at ``spelling_updated``.
    title_settled = models.CharField(max_length=500, null=True, blank=True, editable=False)
    # Why it was taken down, for whoever opens Studio later: a reason the catalogue can show
    # and one line in a person's words. Written with the unpublishing or after it, cleared
    # when the edition is published again; this environment's own, like the switch above.
    # Nullable for the reason given at ``spelling_updated``.
    hold_reason = models.CharField(
        max_length=20, choices=HoldReason.choices, null=True, blank=True, editable=False
    )
    hold_note = models.CharField(max_length=500, null=True, blank=True, editable=False)
    # An original we respelled where it stood: a printing from the other side of the ocean
    # put back into the English its author wrote (spellings/spelling_mend.py). Almonium is told,
    # and tells the reader, because the text is then no printing's letter for letter. Set and
    # cleared by the mend; this environment's own, it does not travel in a bundle. Nullable
    # like the two below: a column that is not would rebuild the table on SQLite, which the
    # tests run on, and a rebuilt table loses its change-note triggers (migration 0066).
    spelling_updated = models.BooleanField(null=True, editable=False)
    reader_supplements = models.JSONField(null=True, blank=True, editable=False)
    working_copy = models.BooleanField(null=True, editable=False)
    # A level that holds the first chapter of the story and nothing else (levels/samples.py).
    # Set when it is begun. Nullable for the reason given at ``spelling_updated``.
    sample = models.BooleanField(null=True, editable=False)
    # Withdrawing a published edition is a request Almonium has to confirm
    # before the text may go, so it is not instantaneous and it can fail.
    # Recording it here is the only thing that makes a removal visible while it
    # is in flight; the fields die with the edition when the purge lands.
    withdrawal_requested_at = models.DateTimeField(null=True, blank=True)
    withdrawal_requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="requested_withdrawals",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    withdrawal_reason = models.CharField(
        max_length=20,
        choices=RemovalReason.choices,
        blank=True,
    )
    # An edition promoted from another environment was processed there, not
    # here: its artifacts arrived in a bundle and no model run here paid for
    # them. The fingerprint is the bundle section that produced the current
    # rows, so promoting the same content again is a no-op.
    promoted_from = models.CharField(max_length=200, blank=True)
    promoted_at = models.DateTimeField(null=True, blank=True)
    promotion_fingerprint = models.CharField(max_length=64, blank=True)

    @property
    def on_hold(self) -> bool:
        """Whether the edition was taken down and waits here unpublished."""

        return self.keep_unpublished and self.status == self.Status.READY

    @property
    def hold_label(self) -> str:
        reason = self.get_hold_reason_display()
        return f"On hold · {reason[0].lower()}{reason[1:]}" if reason else "On hold"

    class Meta:
        ordering = ["work__author", "work__title", "language"]
        indexes = [
            models.Index(fields=["status", "updated_at"]),
            models.Index(fields=["work", "language"]),
            models.Index(fields=["work", "status"]),
        ]

    def save(self, *args, **kwargs):
        # Only an original can root the tree. Correct the default rather than
        # trusting every creation path to pass the right role.
        if (
            self.edition_type != self.EditionType.ORIGINAL
            and self.parallel_role == self.ParallelRole.CANONICAL
        ):
            self.parallel_role = (
                self.ParallelRole.PARALLEL
                if self.source_edition_id
                else self.ParallelRole.STANDALONE
            )
        # A source edition means "generated from it, block for block", so only
        # a parallel edition can have one; anything else is a lineage claim
        # the block tree cannot honour.
        if self.source_edition_id and self.parallel_role != self.ParallelRole.PARALLEL:
            raise ValueError(
                f"{self.get_parallel_role_display()} {self.slug} cannot have a source "
                "edition: only a parallel edition is generated from one."
            )
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.title} [{self.language}]"

    @property
    def is_canonical(self) -> bool:
        return self.parallel_role == self.ParallelRole.CANONICAL

    @property
    def public_description(self) -> str:
        return self.description or self.work.description

    @property
    def public_translator(self) -> str | None:
        """A machine edition's register was once stored as its translator credit."""
        if self.edition_type == self.EditionType.MACHINE_TRANSLATION:
            return None
        return self.translator or None

    @property
    def is_parallel_translation(self) -> bool:
        """A block-for-block companion in another language than its source.

        Descriptions follow the source. Reading difficulty belongs to each language.
        """

        return (
            self.source_edition_id is not None
            and self.parallel_role == self.ParallelRole.PARALLEL
            and self.language != self.source_edition.language
        )

    @property
    def supports_parallel_reading(self) -> bool:
        """True when this edition shares canonical block groups with its tree."""

        return self.parallel_role in {self.ParallelRole.CANONICAL, self.ParallelRole.PARALLEL}

    @property
    def inferred_alignment_source(self) -> Edition | None:
        """The edition an inferred alignment of this one is measured against.

        Only a standalone edition infers: a canonical or parallel edition shares
        block groups with its tree, so its correspondence is exact by
        construction and inference would replace certainty with a confidence
        score. The reference is the work's canonical edition, chosen when the
        alignment is built rather than recorded on the edition, because an
        imported text derives from nothing in the catalogue.
        """

        if self.parallel_role != self.ParallelRole.STANDALONE:
            return None
        if not hasattr(self, "_inferred_alignment_source"):
            self._inferred_alignment_source = (
                Edition.objects.filter(
                    work_id=self.work_id, parallel_role=self.ParallelRole.CANONICAL
                )
                .exclude(id=self.id)
                .order_by("created_at")
                .first()
            )
        return self._inferred_alignment_source

    @property
    def is_machine_generated(self) -> bool:
        return self.edition_type in {
            self.EditionType.MACHINE_TRANSLATION,
            self.EditionType.ADAPTATION,
        }


class SourceDownload(TimestampedModel):
    """Where a catalogue edition's text was fetched from, and how the fetch went.

    The product API can ask for a public-domain text from an approved free
    library instead of uploading a file. The edition exists from the request
    on, without a source file, while a worker fetches it; this row is what
    says the edition is waiting for a download rather than for an upload, and
    it stays as the edition's provenance once the file is attached. It
    belongs to the environment that fetched the file and does not travel in
    promotion bundles.
    """

    class Kind(models.TextChoices):
        GUTENBERG = "gutenberg", "Project Gutenberg"
        WIKISOURCE = "wikisource", "Wikisource"
        STANDARD_EBOOKS = "standard_ebooks", "Standard Ebooks"
        WOLNE_LEKTURY = "wolne_lektury", "Wolne Lektury"
        ELTEC = "eltec", "ELTeC"
        UKRLIB = "ukrlib", "UkrLib"
        ILIBRARY = "ilibrary", "ilibrary.ru"

    class Status(models.TextChoices):
        PENDING = "pending", "Downloading"
        DOWNLOADED = "downloaded", "Downloaded"
        FAILED = "failed", "Failed"

    edition = models.OneToOneField(
        Edition, related_name="source_download", on_delete=models.CASCADE
    )
    # The product API's id for the request; unique, so two identical requests
    # racing each other make one edition.
    external_id = models.UUIDField(unique=True)
    # What to make once the text is on the shelf, {"levels": [...], "languages": [...]};
    # empty for an ingest that stops at the shelf.
    production = models.JSONField(default=dict, blank=True)
    # Whether Almonium has been told the book is finished (the factory reports until then).
    reported_final = models.BooleanField(default=False)
    # A reader asked for this text and waited for it: it was fetched and made readable on
    # the live queue and went to the shelf as it arrived, before anyone judged its level
    # (tasks.publishes_as_arrived).
    live = models.BooleanField(default=False)
    # Brought in by the hundred for the shelf alone (book_queues.bring_in): the original text
    # goes to the shelf as it arrives, like a live one, and it is not judged, checked for
    # foreign text, summarised or made into levels until somebody starts a production for it.
    # The factory never takes it.
    shelf_only = models.BooleanField(default=False, db_default=False)
    # Other free texts of the same book, best first, each {"download_url", "source_kind",
    # "source_page_url"}: tried in order when this one cannot be had. The row's own three
    # fields then name the text that was stored.
    fallbacks = models.JSONField(default=list, blank=True)
    # Texts of this book that were had and were no book, each {"download_url", "reason"}:
    # never fetched for it again (tasks.replace_source_text).
    refused = models.JSONField(default=list, blank=True, db_default=[])
    source_kind = models.CharField(max_length=20, choices=Kind.choices)
    source_page_url = models.URLField(max_length=1000)
    download_url = models.URLField(max_length=1000)
    # Where the redirects ended: the file that was actually stored.
    final_url = models.URLField(max_length=1000, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    error = models.TextField(blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    size_bytes = models.PositiveIntegerField(null=True, blank=True)
    downloaded_at = models.DateTimeField(null=True, blank=True)

    def __str__(self) -> str:
        return f"{self.get_source_kind_display()} · {self.download_url}"


class OtherCopy(TimestampedModel):
    """Another copy of a work's original text, found by a search, to compare ours with.

    The catalogue says where else a book can be had (``cross_check.copies_known``), and of 87
    of the 260 published originals it named no copy of another edition (30 December 2026).
    A copy somebody found is kept here. It is laid beside ours and nothing else: it is not a
    text a reader is given, and not one a book is made from.
    """

    # The library it is fetched from, or ``TEXT``: the copy's words are kept here.
    TEXT = "text"

    work = models.ForeignKey(Work, related_name="other_copies", on_delete=models.CASCADE)
    kind = models.CharField(max_length=20)
    page_url = models.URLField(max_length=1000)
    download_url = models.URLField(max_length=1000, blank=True)
    # The copy's own words, where it is from a library the Studio does not download from (a
    # parliament's digital library, a scan read by machine): somebody fetched it once, and it
    # is only ever compared.
    text = models.TextField(blank=True)
    # Where the rest of the text is fetched from, in order, when the library keeps the book
    # on several pages with no page over them (Бесы: one page a part).
    further = models.JSONField(default=list, blank=True)
    note = models.TextField(blank=True)

    class Meta:
        ordering = ["created_at"]
        constraints = [
            models.UniqueConstraint(fields=["work", "page_url"], name="catalog_other_copy_once")
        ]

    def __str__(self) -> str:
        return f"{self.kind} · {self.page_url}"


class Chapter(TimestampedModel):
    class AnalysisRole(models.TextChoices):
        BODY = "body", "Substantive chapter"
        FRONT = "front", "Front matter"
        BACK = "back", "Back matter"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    edition = models.ForeignKey(Edition, related_name="chapters", on_delete=models.CASCADE)
    sequence = models.PositiveIntegerField()
    title = models.CharField(max_length=500, blank=True)
    # The name today's import rules read for a chapter that was stored without one, set by
    # reading the file again (sources/reread.py) on a book that already has levels, readings
    # or translations. Those are filed under fingerprints that take in ``title``, so the
    # title is left as it was imported and readers are shown this (publishing/chapter_names.py).
    found_title = models.CharField(max_length=500, blank=True, default="", db_default="")
    # This row is not a chapter of the author's but the next piece of the one before it: the
    # import cut a chapter too long to handle whole (``ingest/chapter_split.split_by_size``).
    # Said of an original only; a level and a translation keep its numbers and are read
    # through it (``publishing/public_chapters.chapter_outline``).
    continues = models.BooleanField(default=False, db_default=False)
    analysis_role = models.CharField(
        max_length=10,
        choices=AnalysisRole.choices,
        default=AnalysisRole.BODY,
        help_text="Only substantive chapters contribute to the book difficulty estimate.",
    )

    class Meta:
        ordering = ["edition", "sequence"]
        constraints = [
            models.UniqueConstraint(
                fields=["edition", "sequence"],
                name="catalog_chapter_edition_sequence_unique",
            )
        ]

    def __str__(self) -> str:
        return f"{self.edition}: chapter {self.sequence}"


class ContentBlock(TimestampedModel):
    class BlockType(models.TextChoices):
        PARAGRAPH = "paragraph", "Paragraph"
        HEADING = "heading", "Heading"
        VERSE_LINE = "verse_line", "Verse line"
        VERSE_STANZA = "verse_stanza", "Verse stanza"
        BLOCKQUOTE = "blockquote", "Block quote"
        LETTER = "letter", "Letter"
        EPIGRAPH = "epigraph", "Epigraph"
        DIALOGUE = "dialogue", "Dialogue"
        FOOTNOTE = "footnote", "Footnote"
        IMAGE = "image", "Image"
        SEPARATOR = "separator", "Separator"

    # Verse an adaptation keeps word for word: a poem is the author's, and a level adapter may
    # not rewrite it. So it is the original by rule, like front matter, and the judges of an
    # adaptation's level leave it out of the chapter they read.
    PROTECTED_VERSE = frozenset({"verse_line", "verse_stanza", "stanza"})

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    edition = models.ForeignKey(Edition, related_name="blocks", on_delete=models.CASCADE)
    chapter = models.ForeignKey(Chapter, related_name="blocks", on_delete=models.CASCADE)
    block_id = models.CharField(max_length=80)
    sequence = models.PositiveIntegerField()
    block_type = models.CharField(max_length=20, choices=BlockType.choices)
    text = models.TextField(blank=True)
    sentences = models.JSONField(default=list, blank=True)
    align_group = models.UUIDField(null=True, blank=True)
    source_ref = models.CharField(max_length=1000, blank=True)
    attributes = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["edition", "chapter__sequence", "sequence"]
        constraints = [
            models.UniqueConstraint(
                fields=["edition", "block_id"],
                name="catalog_block_edition_block_id_unique",
            ),
            models.UniqueConstraint(
                fields=["chapter", "sequence"],
                name="catalog_block_chapter_sequence_unique",
            ),
        ]
        indexes = [
            models.Index(fields=["edition", "align_group"]),
            models.Index(fields=["align_group"], name="catalog_block_align_group_idx"),
            # a paragraph edited and not split since (release_state.resplit_unsplit)
            models.Index(
                fields=["edition"],
                condition=models.Q(sentences=[]),
                name="catalog_block_unsplit_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.edition.slug}:{self.block_id}"


class ContentBlockRevision(TimestampedModel):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    edition = models.ForeignKey(
        Edition,
        related_name="block_revisions",
        on_delete=models.CASCADE,
    )
    block = models.ForeignKey(
        ContentBlock,
        related_name="revisions",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    stable_block_id = models.CharField(max_length=80)
    editor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="book_block_revisions",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    previous_text = models.TextField()
    revised_text = models.TextField()
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]


class MuseumIndex(TimestampedModel):
    """One replaceable, compressed list of public-domain works per museum, shared by all workers."""

    source = models.CharField(max_length=20, primary_key=True)
    records = models.BinaryField()
    count = models.PositiveIntegerField()


class CoverSearch(TimestampedModel):
    """A successful discovery step, reusable across retries and deployments."""

    key = models.CharField(max_length=64, primary_key=True)
    answer = models.JSONField()


class CoverDecision(TimestampedModel):
    """What was decided about a work's cover, as Almonium was told (extras/covers.py).

    The decision is made once, where the judge's plan is signed in, and paid for once. It is
    kept here so the sync can carry it to the deployed studio, which tells its own API and the
    mirrors without asking a model. ``sent_to`` holds, per peer, the ``decided_at`` it last
    took; a newer decision is sent again.
    """

    work_slug = models.CharField(max_length=180, unique=True)
    decision = models.JSONField()
    decided_at = models.DateTimeField()
    sent_to = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["work_slug"]

    def __str__(self) -> str:
        return self.work_slug


class SubjectHeading(models.Model):
    """One code of a published subject list, as its publisher writes it (extras/book_subjects.py).

    The list is Thema, EDItEUR's, which the book trade describes books by. It is loaded whole
    and unchanged from the publisher's own file (``load_subject_list``) and is kept here, not
    in the repository: the licence lets it be copied and used, not altered or abridged, and a
    copy handed on must be kept current. ``scheme`` is the list and its version, so a newer
    version stands beside the one the books were described by.
    """

    scheme = models.CharField(max_length=24)
    code = models.CharField(max_length=16)
    heading = models.CharField(max_length=400)
    notes = models.TextField(blank=True)
    parent = models.CharField(max_length=16, blank=True)

    class Meta:
        ordering = ["scheme", "code"]
        constraints = [
            models.UniqueConstraint(fields=["scheme", "code"], name="subject_heading_once")
        ]

    def __str__(self) -> str:
        return f"{self.code} {self.heading}"


class EditionTombstone(TimestampedModel):
    """What survives a purged edition: its identity and its cost, never its text.

    A purge exists to make a book unreadable everywhere — the blocks, the source
    file, and the text inside AI payloads all go. The money those model runs
    cost was really spent, so the ledger keeps its rows and points them here
    instead of at an edition that no longer exists.
    """

    Reason = RemovalReason

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    edition_id = models.UUIDField(unique=True)
    edition_slug = models.SlugField(max_length=180)
    work_slug = models.SlugField(max_length=160)
    title = models.CharField(max_length=500)
    author = models.CharField(max_length=300)
    language = models.CharField(max_length=35)
    edition_type = models.CharField(max_length=32)
    source_sha256 = models.CharField(max_length=64, blank=True)
    word_count = models.PositiveIntegerField(default=0)
    was_published = models.BooleanField(default=False)
    published_book_id = models.UUIDField(null=True, blank=True)
    reason = models.CharField(max_length=20, choices=RemovalReason.choices)
    notes = models.TextField(blank=True)
    purged_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="edition_tombstones",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    purged_at = models.DateTimeField(default=timezone.now)
    # The removal as the environments that sync see it (publishing/sync.py). ``removed_at`` is
    # when the first environment removed the book, carried from copy to copy so the hold is
    # counted once; ``removed_on`` names that environment, blank when it was this one.
    # ``spread`` false keeps the other copies: the removal stays here and goes no further,
    # and the book comes back from a peer that still has it.
    removed_at = models.DateTimeField(default=timezone.now)
    removed_on = models.CharField(max_length=200, blank=True)
    spread = models.BooleanField(default=True)

    class Meta:
        ordering = ["-purged_at"]

    def __str__(self) -> str:
        return f"{self.title} [{self.language}] purged {self.purged_at:%Y-%m-%d}"

    @property
    def copies_kept(self) -> bool:
        """A person kept the other environments' copies after the removal (sync.keep_copies);
        a removal from before the sync never spread and says nothing."""

        return not self.spread and self.updated_at > self.purged_at + timedelta(seconds=5)


class SourceShape(TimestampedModel):
    """The shape of one source file as ingest would cut it, measured without keeping the book.

    One row per (download URL, file digest): the shake-down writes it for books it only
    looks at, and an ingest may write it for the book it stores, so the catalogue knows a
    source was checked and what was found (``sources/source_shape.py``).
    """

    class Verdict(models.TextChoices):
        OK = "ok", "Sound"
        SUSPECT = "suspect", "Suspect"
        UNREADABLE = "unreadable", "Could not be read"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    source_url = models.URLField(max_length=500)
    source_sha256 = models.CharField(max_length=64, blank=True)
    source_kind = models.CharField(max_length=40, blank=True)
    title = models.CharField(max_length=500, blank=True)
    author = models.CharField(max_length=300, blank=True)
    language = models.CharField(max_length=16, blank=True)
    verdict = models.CharField(max_length=12, choices=Verdict.choices)
    reasons = models.JSONField(default=list, blank=True)
    metrics = models.JSONField(default=dict, blank=True)
    processor_version = models.CharField(max_length=40, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["source_url", "source_sha256"], name="catalog_sourceshape_one_per_file"
            )
        ]

    def __str__(self) -> str:
        return f"{self.title or self.source_url}: {self.verdict}"


class ImportPattern(models.Model):
    """A fault that several imports of one library shared within a day, said once.

    One book with a suspect shape may be the book; three of one library with the same reason
    are a fault in how that library is read. ``sources/import_faults.tell_patterns`` logs one
    error for it and writes this row, so that the fourth book of the day, and the same books
    read again tomorrow, do not say it a second time.
    """

    library = models.CharField(max_length=40)
    reason = models.CharField(max_length=100)
    # the day it was said, in UTC: one row for a library and a reason on a day
    day = models.DateField()
    # the ids of the editions that were counted
    books = models.JSONField(default=list)
    said = models.TextField()
    told_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-told_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["library", "reason", "day"], name="one_import_pattern_a_day"
            )
        ]

    def __str__(self) -> str:
        return f"{self.library}: {self.reason} ({len(self.books)} books, {self.day})"
