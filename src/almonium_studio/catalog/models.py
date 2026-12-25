from __future__ import annotations

import uuid
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.core.validators import FileExtensionValidator, MinValueValidator
from django.db import models
from django.utils import timezone

from almonium_studio.languages import LANGUAGE_CHOICES


class TimestampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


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
    # An original we respelled where it stood: a printing from the other side of the ocean
    # put back into the English its author wrote (spellings/spelling_mend.py). Almonium is told,
    # and tells the reader, because the text is then no printing's letter for letter. Set and
    # cleared by the mend; this environment's own, it does not travel in a bundle. Nullable
    # like the two below: a column that is not would rebuild the table on SQLite, which the
    # tests run on, and a rebuilt table loses its change-note triggers (migration 0066).
    spelling_updated = models.BooleanField(null=True, editable=False)
    reader_supplements = models.JSONField(null=True, blank=True, editable=False)
    working_copy = models.BooleanField(null=True, editable=False)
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
    # Other free texts of the same book, best first, each {"download_url", "source_kind",
    # "source_page_url"}: tried in order when this one cannot be had. The row's own three
    # fields then name the text that was stored.
    fallbacks = models.JSONField(default=list, blank=True)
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


class Chapter(TimestampedModel):
    class AnalysisRole(models.TextChoices):
        BODY = "body", "Substantive chapter"
        FRONT = "front", "Front matter"
        BACK = "back", "Back matter"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    edition = models.ForeignKey(Edition, related_name="chapters", on_delete=models.CASCADE)
    sequence = models.PositiveIntegerField()
    title = models.CharField(max_length=500, blank=True)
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


class BlockAlignment(TimestampedModel):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    source_edition = models.ForeignKey(
        Edition,
        related_name="source_alignments",
        on_delete=models.CASCADE,
    )
    target_edition = models.ForeignKey(
        Edition,
        related_name="target_alignments",
        on_delete=models.CASCADE,
    )
    source_block = models.ForeignKey(
        ContentBlock,
        related_name="outgoing_alignments",
        on_delete=models.CASCADE,
    )
    target_block = models.ForeignKey(
        ContentBlock,
        related_name="incoming_alignments",
        on_delete=models.CASCADE,
    )
    group_id = models.UUIDField(default=uuid.uuid4, editable=False)
    confidence = models.FloatField()
    strategy = models.CharField(max_length=80)

    class Meta:
        ordering = ["target_edition", "target_block__sequence"]
        constraints = [
            models.UniqueConstraint(
                fields=["source_edition", "target_edition", "source_block", "target_block"],
                name="catalog_alignment_block_pair_unique",
            )
        ]
        indexes = [models.Index(fields=["source_edition", "target_edition", "confidence"])]


class ChapterAlignment(TimestampedModel):
    """A persisted many-to-many chapter correspondence group."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    source_edition = models.ForeignKey(
        Edition,
        related_name="source_chapter_alignments",
        on_delete=models.CASCADE,
    )
    target_edition = models.ForeignKey(
        Edition,
        related_name="target_chapter_alignments",
        on_delete=models.CASCADE,
    )
    source_chapter = models.ForeignKey(
        Chapter,
        related_name="outgoing_alignments",
        on_delete=models.CASCADE,
    )
    target_chapter = models.ForeignKey(
        Chapter,
        related_name="incoming_alignments",
        on_delete=models.CASCADE,
    )
    group_id = models.UUIDField(default=uuid.uuid4, editable=False)
    confidence = models.FloatField()
    strategy = models.CharField(max_length=80)

    class Meta:
        ordering = ["target_edition", "target_chapter__sequence", "source_chapter__sequence"]
        constraints = [
            models.UniqueConstraint(
                fields=[
                    "source_edition",
                    "target_edition",
                    "source_chapter",
                    "target_chapter",
                ],
                name="catalog_alignment_chapter_pair_unique",
            )
        ]
        indexes = [models.Index(fields=["source_edition", "target_edition", "confidence"])]


class AlignmentGroupReview(TimestampedModel):
    class Decision(models.TextChoices):
        ACCEPTED = "accepted", "Accepted"
        REPAIRED = "repaired", "Manually repaired"
        AI_ACCEPTED = "ai_accepted", "AI accepted"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    target_edition = models.ForeignKey(
        Edition,
        related_name="alignment_group_reviews",
        on_delete=models.CASCADE,
    )
    group_id = models.UUIDField()
    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="alignment_group_reviews",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    decision = models.CharField(max_length=20, choices=Decision.choices)
    source_block_ids = models.JSONField(default=list)
    target_block_ids = models.JSONField(default=list)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["target_edition", "group_id"],
                name="catalog_alignment_review_edition_group_unique",
            )
        ]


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


# The bibliographic fields the metadata stage decides, in the wording the
# processing history and the review panel use for them.
METADATA_FIELD_LABELS = {
    "title": "title",
    "author": "author",
    "description": "blurb",
    "language": "language",
    "publication_year": "first-published year",
}

METADATA_PROVENANCE_PHRASES = {
    "ai": "AI proposed",
    "source": "file header supplied",
    "user": "editor pinned",
}


class PipelineRun(TimestampedModel):
    class Stage(models.TextChoices):
        INGEST = "ingest", "Source ingestion"
        METADATA = "metadata", "Metadata detection"
        CHAPTER_ANALYSIS = "chapter_analysis", "Chapter analysis"
        SENTENCES = "sentences", "Sentence splitting"
        ALIGN = "align", "Alignment"
        BOOK_SENSES = "book_senses", "Book word senses"
        LEXICAL = "lexical", "Lexical analysis"
        GLOSSES = "glosses", "Contextual glosses"
        BOOK_SUMMARY = "book_summary", "Book summary"
        CHARACTER_CAST = "character_cast", "Who’s Who"
        SOURCE_QA = "source_qa", "Source text QA"
        SOURCE_CHECK = "source_check", "Whose text it is"
        TRANSLATE = "translate", "Translation"
        TRANSLATE_READER = "translate_reader", "Reader note translation"
        TRANSLATE_METADATA = "translate_metadata", "Metadata translation"
        ADAPT = "adapt", "Level adaptation"
        PUBLISH = "publish", "Publication"
        PROMOTE = "promote", "Promotion"

    class Status(models.TextChoices):
        QUEUED = "queued", "Queued"
        RUNNING = "running", "Running"
        SUCCEEDED = "succeeded", "Succeeded"
        FAILED = "failed", "Failed"
        CANCELLED = "cancelled", "Cancelled"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    edition = models.ForeignKey(Edition, related_name="pipeline_runs", on_delete=models.CASCADE)
    stage = models.CharField(max_length=20, choices=Stage.choices)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.QUEUED)
    idempotency_key = models.CharField(max_length=255, unique=True)
    processor_version = models.CharField(max_length=40)
    input_hash = models.CharField(max_length=64)
    progress = models.PositiveSmallIntegerField(default=0)
    confidence = models.FloatField(null=True, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    summary = models.JSONField(default=dict, blank=True)
    error = models.TextField(blank=True)

    def save(self, *args, **kwargs):
        if (
            self._state.adding
            and self.edition_id
            # The compact CEFR job reads a translation without altering its supplements.
            and not (
                self.stage == self.Stage.CHAPTER_ANALYSIS and self.edition.is_parallel_translation
            )
            and not self.reads_its_edition
            # These jobs can run on a reading copy. They leave its text, title
            # page and imported reader supplements intact.
            and self.stage
            not in (
                self.Stage.PUBLISH,
                self.Stage.PROMOTE,
                self.Stage.LEXICAL,
                self.Stage.ALIGN,
                self.Stage.TRANSLATE_READER,
                self.Stage.BOOK_SUMMARY,
            )
        ):
            from almonium_studio.publishing.reader_copy import begin_work

            begin_work(self.edition)
        return super().save(*args, **kwargs)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["status", "created_at"])]

    @property
    def reads_its_edition(self) -> bool:
        """Whether this run makes something from its edition and leaves the edition as it is.

        A production, a probe, a pilot and their judges are filed under the text they read.
        What they write is a level, a translation or a verdict, so a reading copy keeps what
        it shows its readers. Work on a level's own text is filed under the level and is not
        this.
        """

        return (
            self.stage == self.Stage.ADAPT
            and self.edition.edition_type != Edition.EditionType.ADAPTATION
        )

    @property
    def summary_note(self) -> str:
        """One line saying what this run decided, for the processing history.

        Only the metadata stage has something to say so far: whose decision each
        bibliographic field is, so a reader of the history can see that a model
        named the book rather than the file header.
        """

        if self.stage == self.Stage.PROMOTE:
            return self._promotion_note()
        if self.stage != self.Stage.METADATA or not self.summary:
            return ""
        provenance = self.summary.get("provenance") or {}
        by_source: dict[str, list[str]] = {}
        for name, label in METADATA_FIELD_LABELS.items():
            source = provenance.get(name)
            if source in METADATA_PROVENANCE_PHRASES:
                by_source.setdefault(source, []).append(label)
        parts = [
            f"{phrase} {', '.join(by_source[source])}"
            for source, phrase in METADATA_PROVENANCE_PHRASES.items()
            if source in by_source
        ]
        if not self.summary.get("ai_enabled"):
            parts.append("no model configured")
        elif not self.summary.get("open_fields"):
            parts.append("every field was pinned, so no model was called")
        elif self.summary.get("ai_status") != AIRun.Status.SUCCEEDED:
            parts.append("the model call did not complete")
        return " · ".join(parts) or "nothing detected"

    def _promotion_note(self) -> str:
        result = self.summary.get("result") or {}
        parts = [f"to {self.summary.get('target') or 'an unnamed target'}"]
        if result.get("imported"):
            parts.append("copied " + ", ".join(result["imported"]))
        if result.get("skipped"):
            parts.append("already current there: " + ", ".join(result["skipped"]))
        if result.get("publish_queued"):
            parts.append("publication queued there for " + ", ".join(result["publish_queued"]))
        elif self.summary.get("publish") and result:
            parts.append("nothing left to publish there")
        return " · ".join(parts)


class AlignmentEvidencePack(models.Model):
    """Lossless compressed alignment payloads from one edition, chapter and run."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    edition = models.ForeignKey(Edition, on_delete=models.CASCADE, related_name="+")
    entries = models.PositiveIntegerField()
    body = models.BinaryField()


class EditionArtifact(TimestampedModel):
    """A reusable, versioned result derived from one normalized edition."""

    class Kind(models.TextChoices):
        BOOK_SENSES = "book_senses", "Book word senses"
        LEXICAL_PROFILE = "lexical_profile", "Lexical profile"
        USEFUL_WORDS = "useful_words", "Useful words"
        WORD_COUNTS = "word_counts", "Word counts"
        SPELLING = "spelling", "British or American spelling"
        SOURCE_QA = "source_qa", "Source text QA"
        DIFFICULTY = "difficulty", "Difficulty assessment"
        DESCRIPTION = "description", "Generated description"
        BOOK_SUMMARY = "book_summary", "Published book summary"
        CHARACTER_CAST_DRAFT = "character_cast_draft", "Who’s Who draft"
        CHARACTER_CAST = "character_cast", "Published Who’s Who"
        CHAPTER_SUMMARY = "chapter_summary", "Chapter summary"
        READER_TRANSLATION = "reader_translation", "Translated reader notes"
        CHAPTER_SUMMARY_TRANSLATION = (
            "chapter_summary_translation",
            "Translated chapter summary",
        )
        QUIZ = "quiz", "Quiz"
        SENTENCE_ALIGNMENT = "sentence_alignment", "Pair-specific sentence alignment"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    edition = models.ForeignKey(Edition, related_name="artifacts", on_delete=models.CASCADE)
    chapter = models.ForeignKey(
        Chapter,
        related_name="artifacts",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
    )
    pipeline_run = models.ForeignKey(
        PipelineRun,
        related_name="artifacts",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    kind = models.CharField(max_length=40, choices=Kind.choices)
    schema_version = models.PositiveSmallIntegerField(default=1)
    input_hash = models.CharField(max_length=64)
    processor_version = models.CharField(max_length=80)
    payload = models.JSONField(default=dict)
    evidence_pack = models.ForeignKey(
        AlignmentEvidencePack,
        on_delete=models.RESTRICT,
        related_name="artifacts",
        blank=True,
        null=True,
        editable=False,
        db_index=False,
    )
    is_current = models.BooleanField(default=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["edition", "kind", "input_hash", "processor_version"],
                name="catalog_artifact_edition_kind_input_processor_unique",
            )
        ]
        indexes = [
            models.Index(
                fields=["edition", "kind", "created_at"],
                name="catalog_art_edition_kind_idx",
            ),
            models.Index(
                fields=["evidence_pack"],
                condition=models.Q(evidence_pack__isnull=False),
                name="catalog_art_evidence_pack_idx",
            ),
        ]


class ReaderAlignmentRevision(models.Model):
    """Changes to an edition's alignment inputs and evidence, including bulk writes."""

    edition_id = models.UUIDField(primary_key=True)
    revision = models.PositiveBigIntegerField(default=0)


class ReaderAlignmentPair(models.Model):
    """The revisions used by the reader's chapter records for an unordered edition pair."""

    # The previous slot can still delete editions before it knows these tables.
    first = models.ForeignKey(
        Edition, on_delete=models.CASCADE, related_name="+", db_constraint=False
    )
    second = models.ForeignKey(
        Edition, on_delete=models.CASCADE, related_name="+", db_constraint=False
    )
    selector = models.CharField(max_length=64)
    first_revision = models.PositiveBigIntegerField()
    second_revision = models.PositiveBigIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["first", "second"], name="reader_alignment_pair_once"),
            models.CheckConstraint(
                condition=models.Q(first__lt=models.F("second")), name="reader_alignment_pair_order"
            ),
        ]


class ReaderAlignmentChapter(models.Model):
    """Selected paragraph mappings for a chapter of the pair's first edition."""

    pair = models.ForeignKey(ReaderAlignmentPair, on_delete=models.CASCADE, related_name="chapters")
    chapter = models.ForeignKey(
        Chapter, on_delete=models.CASCADE, related_name="+", db_constraint=False
    )
    rows = models.JSONField(default=dict)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["pair", "chapter"], name="reader_alignment_chapter_once"
            ),
        ]


class GlossNote(TimestampedModel):
    """An editorial explanation anchored to an exact version of one prose block."""

    class Scope(models.TextChoices):
        REFERENCE = "REFERENCE", "Reference · translate"
        LANGUAGE = "LANGUAGE", "Language · keep on source"
        MIXED = "MIXED", "Mixed · check in context"

    scope = models.CharField(
        max_length=10, choices=Scope.choices, blank=True, default="", db_default=""
    )

    class Status(models.TextChoices):
        DRAFT = "draft", "Needs review"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    edition = models.ForeignKey(Edition, related_name="glosses", on_delete=models.CASCADE)
    chapter = models.ForeignKey(Chapter, related_name="glosses", on_delete=models.CASCADE)
    block = models.ForeignKey(ContentBlock, related_name="glosses", on_delete=models.CASCADE)
    pipeline_run = models.ForeignKey(
        PipelineRun, related_name="glosses", on_delete=models.SET_NULL, null=True, blank=True
    )
    source_text_hash = models.CharField(max_length=64)
    start_offset = models.PositiveIntegerField()
    end_offset = models.PositiveIntegerField()
    quote = models.TextField()
    body = models.TextField()
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="reviewed_glosses",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["chapter__sequence", "block__sequence", "start_offset", "created_at"]
        indexes = [models.Index(fields=["edition", "status", "chapter"])]


class TextQualityFinding(TimestampedModel):
    """One reviewable source-text anomaly; it never mutates text autonomously."""

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        APPLIED = "applied", "Correction applied"
        DISMISSED = "dismissed", "Dismissed"
        SUPERSEDED = "superseded", "Superseded by a text revision"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    edition = models.ForeignKey(
        Edition,
        related_name="text_quality_findings",
        on_delete=models.CASCADE,
    )
    pipeline_run = models.ForeignKey(
        PipelineRun,
        related_name="text_quality_findings",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    artifact = models.ForeignKey(
        EditionArtifact,
        related_name="text_quality_findings",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    block = models.ForeignKey(
        ContentBlock,
        related_name="text_quality_findings",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    stable_block_id = models.CharField(max_length=80, blank=True)
    input_hash = models.CharField(max_length=64)
    fingerprint = models.CharField(max_length=64)
    code = models.CharField(max_length=100)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN)
    start_offset = models.PositiveIntegerField(null=True, blank=True)
    end_offset = models.PositiveIntegerField(null=True, blank=True)
    original_text = models.TextField(blank=True)
    suggested_text = models.TextField(blank=True)
    confidence = models.FloatField()
    message = models.TextField()
    evidence = models.JSONField(default=dict, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="reviewed_text_quality_findings",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)

    @property
    def can_apply(self) -> bool:
        return (
            self.status == self.Status.OPEN
            and self.block_id is not None
            and self.start_offset is not None
            and self.end_offset is not None
        )

    class Meta:
        ordering = ["status", "-confidence", "created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["edition", "input_hash", "fingerprint"],
                name="catalog_text_finding_input_fingerprint_unique",
            )
        ]
        indexes = [
            models.Index(
                fields=["edition", "status", "created_at"],
                name="catalog_text_ed_status_idx",
            )
        ]


class QAWarning(TimestampedModel):
    class Severity(models.TextChoices):
        INFO = "info", "Info"
        WARNING = "warning", "Warning"
        ERROR = "error", "Error"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    edition = models.ForeignKey(Edition, related_name="warnings", on_delete=models.CASCADE)
    pipeline_run = models.ForeignKey(
        PipelineRun,
        related_name="warnings",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
    )
    block = models.ForeignKey(
        ContentBlock,
        related_name="warnings",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    code = models.CharField(max_length=100)
    severity = models.CharField(max_length=10, choices=Severity.choices, default=Severity.WARNING)
    message = models.TextField()
    source_ref = models.CharField(max_length=1000, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="resolved_book_warnings",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ["resolved_at", "-created_at"]
        indexes = [models.Index(fields=["edition", "resolved_at"])]


class ReviewDecision(TimestampedModel):
    """An operator's decision that an imported edition is ready to proceed.

    Decisions are tied to the source hash so a later re-import cannot appear to
    have been reviewed merely because an earlier version was approved.
    """

    class Decision(models.TextChoices):
        COMPLETE = "complete", "Review completed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    edition = models.ForeignKey(Edition, related_name="review_decisions", on_delete=models.CASCADE)
    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="book_review_decisions",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    decision = models.CharField(max_length=20, choices=Decision.choices, default=Decision.COMPLETE)
    notes = models.TextField(blank=True)
    source_sha256 = models.CharField(max_length=64, blank=True)
    actionable_warning_count = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-created_at"]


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


class ModelConfiguration(TimestampedModel):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=120, unique=True)
    provider = models.CharField(max_length=50)
    model = models.CharField(max_length=120)
    purpose = models.CharField(max_length=50)
    parameters = models.JSONField(default=dict, blank=True)
    enabled = models.BooleanField(default=True)

    def __str__(self) -> str:
        return f"{self.name}: {self.provider}/{self.model}"


class PromptTemplate(TimestampedModel):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=120)
    version = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    purpose = models.CharField(max_length=50)
    system_prompt = models.TextField()
    user_template = models.TextField()
    output_schema = models.JSONField(default=dict)
    active = models.BooleanField(default=False)

    class Meta:
        ordering = ["name", "-version"]
        constraints = [
            models.UniqueConstraint(
                fields=["name", "version"],
                name="catalog_prompt_name_version_unique",
            )
        ]

    def __str__(self) -> str:
        return f"{self.name} v{self.version}"


class AIRun(TimestampedModel):
    class Status(models.TextChoices):
        QUEUED = "queued", "Queued"
        SUBMITTED = "submitted", "Submitted"
        SUCCEEDED = "succeeded", "Succeeded"
        FAILED = "failed", "Failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    edition = models.ForeignKey(
        Edition,
        related_name="ai_runs",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    tombstone = models.ForeignKey(
        EditionTombstone,
        related_name="ai_runs",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    pipeline_run = models.ForeignKey(
        PipelineRun,
        related_name="ai_runs",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    model_configuration = models.ForeignKey(ModelConfiguration, on_delete=models.PROTECT)
    prompt_template = models.ForeignKey(PromptTemplate, on_delete=models.PROTECT)
    idempotency_key = models.CharField(max_length=255, unique=True, null=True, blank=True)
    input_hash = models.CharField(max_length=64, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.QUEUED)
    provider_request_id = models.CharField(max_length=255, blank=True)
    # Summed over every attempt of the run, because a retry pays the provider again.
    input_tokens = models.PositiveIntegerField(default=0)
    cached_input_tokens = models.PositiveIntegerField(default=0)
    output_tokens = models.PositiveIntegerField(default=0)
    reasoning_tokens = models.PositiveIntegerField(default=0)
    estimated_cost_usd = models.DecimalField(max_digits=12, decimal_places=6, null=True, blank=True)
    # The plan account that answered (``.codex-2``), once one has. A default in the database,
    # because workers still running the code before this column insert rows without it.
    imported_answer = models.BooleanField(default=False, db_default=False, editable=False)
    plan_account = models.CharField(max_length=100, blank=True, default="", db_default="")
    request_payload = models.JSONField(default=dict)
    response_payload = models.JSONField(default=dict)
    error = models.TextField(blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    # When the worker making this call was last alive on it, where the call never returned
    # (``jobs/cut_off.py``). The status is left as it was: the steps read it.
    cut_off_at = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        ordering = ["-created_at"]

    USAGE_FIELDS = (
        "input_tokens",
        "cached_input_tokens",
        "output_tokens",
        "reasoning_tokens",
        "estimated_cost_usd",
        "plan_account",
        "imported_answer",
    )

    def save(self, *args, **kwargs):
        if (
            self._state.adding
            and self.edition_id
            and not (
                self.pipeline_run_id
                and self.pipeline_run.edition_id == self.edition_id
                and self.pipeline_run.stage
                in (
                    PipelineRun.Stage.TRANSLATE_READER,
                    PipelineRun.Stage.BOOK_SUMMARY,
                )
            )
            # It settles which sentences belong together and leaves the text alone.
            and self.model_configuration.purpose != "sentence_adjudication"
            # A call of a run that only reads this edition: a probe's pilot, its judges.
            and not (
                self.pipeline_run_id
                and self.pipeline_run.edition_id == self.edition_id
                and self.pipeline_run.reads_its_edition
            )
        ):
            from almonium_studio.publishing.reader_copy import begin_work

            begin_work(self.edition)
        return super().save(*args, **kwargs)

    def add_attempt_usage(
        self,
        *,
        input_tokens: int,
        cached_input_tokens: int,
        output_tokens: int,
        reasoning_tokens: int,
        estimated_cost_usd: Decimal,
        plan_account: str = "",
    ) -> None:
        """Add one attempt's usage to the run.

        A failed or interrupted attempt was billed all the same, so the run
        carries the sum of its attempts rather than whatever the last one
        happened to cost. The caller saves ``USAGE_FIELDS``.
        """

        self.imported_answer = False
        self.input_tokens += input_tokens
        self.cached_input_tokens += cached_input_tokens
        self.output_tokens += output_tokens
        self.reasoning_tokens += reasoning_tokens
        self.estimated_cost_usd = (self.estimated_cost_usd or Decimal("0")) + estimated_cost_usd
        self.plan_account = plan_account or self.plan_account


class AlignmentJudgment(TimestampedModel):
    """A model's grouping of one stretch offline sentence alignment left unconfirmed.

    Bought once and found again by ``identity``: a hash of the adjudication version, the
    model, the two languages and the stretch's own clauses, never of a block, an edition or
    a run (alignment/sentence_adjudication.py). ``groups`` holds clause indexes only, no book
    text; it is null while no usable answer has been given, and ``attempts`` counts the
    times the stretch was asked, so a stretch the model cannot answer is not asked forever.
    Part of the AI ledger: it stays in the environment that paid for it, and the artifacts
    made from it travel.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    identity = models.CharField(max_length=64, unique=True)
    processor_version = models.CharField(max_length=80)
    groups = models.JSONField(null=True, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    ai_run = models.ForeignKey(
        AIRun,
        related_name="alignment_judgments",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ["-created_at"]


class UserErrorReport(TimestampedModel):
    class Status(models.TextChoices):
        OPEN = "open", "Open"
        RESOLVED = "resolved", "Resolved"
        DISMISSED = "dismissed", "Dismissed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    edition = models.ForeignKey(Edition, related_name="error_reports", on_delete=models.CASCADE)
    block = models.ForeignKey(
        ContentBlock,
        related_name="error_reports",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    reporter_user_id = models.UUIDField(null=True, blank=True)
    message = models.TextField()
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN)

    class Meta:
        ordering = ["status", "-created_at"]


class PlanMeterReading(TimestampedModel):
    """One reading of a plan account's weekly meter, taken on the owner's machine.

    The CLIs' meters can only be read where their logins are, so the host records them
    (``manage.py plan_meter --record``, on a timer) and every page shows the last reading.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    provider = models.CharField(max_length=20)
    account = models.CharField(max_length=80, help_text="The directory that holds the login.")
    week_percent = models.PositiveSmallIntegerField()
    session_percent = models.PositiveSmallIntegerField(null=True, blank=True)
    fable_week_percent = models.PositiveSmallIntegerField(null=True, blank=True)
    resets_at = models.DateTimeField(null=True, blank=True)
    session_resets_at = models.DateTimeField(null=True, blank=True)
    units_used = models.PositiveIntegerField(null=True, blank=True)
    units_limit = models.PositiveIntegerField(null=True, blank=True)
    plan_type = models.CharField(max_length=40, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["provider", "account", "-created_at"])]

    def __str__(self) -> str:
        return f"{self.provider} {self.account}: {self.week_percent}% of the week"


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


class ProviderBudget(TimestampedModel):
    """The owner's monthly cap on one provider's spend (``spending/budgets.py``).

    No row is no cap, except Modal's, which defaults to MODAL_MONTHLY_BUDGET_USD; a row with
    no amount lifts it.
    """

    provider = models.CharField(max_length=50, primary_key=True)
    monthly_usd = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)

    def __str__(self) -> str:
        return f"{self.provider}: {self.monthly_usd}"


class SpendGuardReport(TimestampedModel):
    """One run of the spend guard (``spending/spend_guard.py``): where money went twice.

    The host's daily timer, the dashboard's button and ``manage.py spend_guard --record``
    all leave one of these; the dashboard shows the newest.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    window_hours = models.PositiveSmallIntegerField(default=24)
    checked_runs = models.PositiveIntegerField(default=0)
    new_duplicate_calls = models.PositiveIntegerField(default=0)
    new_duplicate_usd = models.DecimalField(max_digits=12, decimal_places=4, default=Decimal("0"))
    total_duplicate_calls = models.PositiveIntegerField(default=0)
    total_duplicate_usd = models.DecimalField(max_digits=12, decimal_places=4, default=Decimal("0"))
    twin_editions = models.PositiveIntegerField(default=0)
    reasked_windows = models.PositiveIntegerField(default=0)
    purged_usd = models.DecimalField(max_digits=12, decimal_places=4, default=Decimal("0"))
    report = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-created_at"]

    @property
    def clean(self) -> bool:
        """Nothing new was paid twice, no twin stands, nothing paid was purged, and no more
        was paid for refused answers than a model's slips cost, and no more calls were lost
        with their workers than a stopped worker or two loses."""

        return not (
            self.new_duplicate_calls
            or self.twin_editions
            or self.reasked_windows
            or self.purged_usd > 0
            or self.report.get("refused_alarm")
            or self.report.get("cut_off_alarm")
        )

    def __str__(self) -> str:
        return f"Spend guard {self.created_at:%Y-%m-%d %H:%M}: {'clean' if self.clean else 'waste'}"


class PlanCall(models.Model):
    """One call to a plan's CLI, for as long as it is being made (``jobs/cut_off.py``).

    Written before the CLI starts and removed when it returns. A row still here after the
    longest a call can take is a call that was cut off with its worker; it is dated and kept,
    as the only lasting record that the call was made.
    """

    provider = models.CharField(max_length=20)
    model = models.CharField(max_length=100, blank=True)
    # what was sent, in characters: the tokens are counted only in the answer that never came
    input_chars = models.PositiveIntegerField(default=0)
    # the container and process that made the call
    worker = models.CharField(max_length=120, blank=True)
    started_at = models.DateTimeField(default=timezone.now, db_index=True)
    cut_off_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-started_at"]

    def __str__(self) -> str:
        state = "cut off" if self.cut_off_at else "in flight"
        return f"{self.provider} {self.model} {self.started_at:%Y-%m-%d %H:%M} ({state})"


class PlanWorker(TimestampedModel):
    """A host worker that takes plan jobs, and the two accounts it works on.

    Registered by the worker itself when it starts (``config/celery.py``), so the pages know
    which worker to stop when an account is paused (``spending/plan_pause.py``).
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=80, unique=True)
    nodename = models.CharField(max_length=200)
    codex_account = models.CharField(max_length=80, blank=True)
    claude_account = models.CharField(max_length=80, blank=True)
    seen_at = models.DateTimeField()

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return f"{self.name} ({self.codex_account}, {self.claude_account})"


class PlanAccountPause(TimestampedModel):
    """An account the owner has taken out of the pipeline for now.

    Every worker that works on it stops taking plan jobs, stays stopped across restarts,
    and takes them again when the pause is lifted.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    provider = models.CharField(max_length=20)
    account = models.CharField(max_length=80)
    note = models.CharField(max_length=200, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["provider", "account"], name="one_pause_per_account")
        ]

    def __str__(self) -> str:
        return f"{self.provider} {self.account} paused"


class PlanAccount(TimestampedModel):
    """What is known about a plan account beyond its meter: whose it is, what plan, when it
    renews. The meter timer fills the email and plan where a CLI tells them; the owner sets
    the renewal date on the dashboard, since no CLI knows the billing day.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    provider = models.CharField(max_length=20)
    account = models.CharField(max_length=80)
    email = models.CharField(max_length=200, blank=True)
    plan_label = models.CharField(max_length=60, blank=True)
    renews_on = models.DateField(null=True, blank=True)
    # Pause the account when its week or five-hour session crosses this share (plan_pause.py).
    pause_at_percent = models.PositiveSmallIntegerField(null=True, blank=True)
    pause_at_session_percent = models.PositiveSmallIntegerField(null=True, blank=True)
    # Where the account stands among its plan's when calls go in order: 1 is spent first. The
    # meter timer fills it from the settings' order for an account that has none.
    priority = models.PositiveSmallIntegerField(null=True, blank=True)
    # Hidden from the dashboard, routing, meters and writers without losing history; restorable.
    archived = models.BooleanField(default=False)
    note = models.CharField(max_length=200, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["provider", "account"], name="one_record_per_account")
        ]

    def __str__(self) -> str:
        return f"{self.provider} {self.account} ({self.email or 'unknown'})"


class PlanRouting(TimestampedModel):
    """How a plan's calls choose among its open accounts, set on the dashboard; a row a plan.

    In order spends the first account by priority until it refuses for its allowance, then the
    next. Balanced sends each call to the account with the least of its week used, by the last
    meter reading. Side by side starts every call at another plan account, so that all of them
    work at once: one account answers only so many calls a minute. No row is in order.
    """

    class Mode(models.TextChoices):
        ORDER = "order", "In order"
        BALANCED = "balanced", "Balanced"
        SPREAD = "spread", "Side by side"

    provider = models.CharField(max_length=20, unique=True)
    mode = models.CharField(max_length=10, choices=Mode.choices, default=Mode.ORDER)

    def __str__(self) -> str:
        return f"{self.provider}: {self.get_mode_display()}"


class ApiKeyAccount(TimestampedModel):
    """An API key the owner added on the dashboard: one more account of a provider.

    It stands in the same list as the plan accounts the CLIs are signed in to (``account`` is
    its name there, always ``key-…``), is paused, ordered and limited the same way, and is
    billed per call at list price instead of drawing on a weekly allowance. The key itself is
    kept encrypted (``spending/api_keys.py``) and is never shown again; ``last4`` is what the
    page prints. ``month_usd`` is what its calls cost this ``month``, counted here because
    the provider keeps no meter a CLI could read.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    provider = models.CharField(max_length=20)
    account = models.CharField(max_length=80)
    secret = models.TextField()
    last4 = models.CharField(max_length=4, blank=True)
    monthly_budget_usd = models.DecimalField(max_digits=10, decimal_places=2)
    month = models.DateField(null=True, blank=True)
    month_usd = models.DecimalField(max_digits=12, decimal_places=6, default=Decimal("0"))

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["provider", "account"], name="unique_api_key_account")
        ]

    def __str__(self) -> str:
        return f"{self.provider}: {self.account}"


class OutsideRequest(TimestampedModel):
    """A model request from outside this processor, waiting for a plan worker or answered.

    The dictionary's writers hand a request to the API (``internal/ai-requests``) and ask for
    its answer until it is there; a plan worker, already running, takes it from the plans
    queue and answers it through ``outside_calls.ask``. The request is kept only until then:
    a writer's rules are fifteen thousand tokens a word, and the ledger keeps the answer.
    """

    class Status(models.TextChoices):
        QUEUED = "queued", "Queued"
        COMPLETED = "completed", "Completed"
        HELD = "held", "Held"
        FAILED = "failed", "Failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    request = models.JSONField(default=dict)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.QUEUED)
    # A non-null key exists only while this content has an outstanding call.
    active_key = models.CharField(max_length=64, null=True)
    live = models.BooleanField(default=False, db_default=False)
    redispatch_at = models.DateTimeField(null=True, db_index=True)
    claim = models.UUIDField(null=True)
    answer = models.JSONField(default=dict)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["active_key"],
                condition=models.Q(status="queued"),
                name="outside_request_active_content",
            )
        ]

    def __str__(self) -> str:
        return f"{self.id}: {self.status}"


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


class LexiconWriter(TimestampedModel):
    """One writer of dictionary entries, set up and switched on the Operations page.

    The entries are written on the owner's machine by the backend's
    ``lexicon/claude_code_writer.py``, on one Claude account, for one language,
    from one headword list. A timer on the host (``manage.py lexicon_writers --reconcile``)
    runs each writer that is on as a systemd user service and stops each one that is off,
    and writes back what the service is doing (dictionary/lexicon_writers.py).
    """

    account = models.CharField(max_length=100)
    language = models.CharField(max_length=8)
    word_list = models.CharField(max_length=100)
    workers = models.PositiveSmallIntegerField(default=2)
    # the writer waits while the account's five-hour window is used up to this percent
    pause_at_percent = models.PositiveSmallIntegerField(default=100)
    model = models.CharField(max_length=60, default="claude-opus-5-6")
    effort = models.CharField(max_length=10, default="high")
    running = models.BooleanField(default=False)
    changed_by = models.CharField(max_length=150, blank=True)
    # what the host last saw: the service's state, the writer's last log line, and when
    state = models.CharField(max_length=40, blank=True)
    last_line = models.CharField(max_length=300, blank=True)
    checked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["language", "account", "word_list"]

    def __str__(self) -> str:
        return f"{self.language} {self.word_list} on {self.account}"


class LexiconPublishRun(TimestampedModel):
    """One ingest + publish pass of dictionary entries to a backend environment.

    Requested from the Entries panel on the dashboard or Operations page; the host's
    reconcile timer (``manage.py lexicon_writers --reconcile``) runs ``ingest_v4.py``
    and ``publish_entries.py`` against the target's backend URL and records the result.
    """

    class Target(models.TextChoices):
        LOCAL = "local", "Local"
        # the deployed dictionary service, which production and staging both read
        DICTIONARY = "dictionary", "Dictionary"

    class Status(models.TextChoices):
        QUEUED = "queued", "Queued"
        RUNNING = "running", "Running"
        SUCCEEDED = "succeeded", "Succeeded"
        FAILED = "failed", "Failed"

    target = models.CharField(max_length=16, choices=Target.choices)
    languages = models.CharField(max_length=40, blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.QUEUED)
    requested_by = models.CharField(max_length=150, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    accepted = models.PositiveIntegerField(default=0)
    rejected = models.PositiveIntegerField(default=0)
    last_line = models.CharField(max_length=300, blank=True)
    error = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"Lexicon publish -> {self.target} ({self.status})"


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


class ProductionTick(models.Model):
    """The worker moving a production now, and until when its claim holds.

    One tick at a time moves a production: two would read the same state and start the same
    paid step twice. The claim is a row with an end, renewed while the tick works, so a worker
    that dies leaves it for minutes and not for ever. Until 24 December 2026 it was a
    PostgreSQL session lock, which PgBouncer's transaction pooling took on one server
    connection and tried to give back on another: the lock stayed, and the production of
    Os Maias could not be moved by anyone. It is not promoted.
    """

    run = models.OneToOneField(
        PipelineRun, on_delete=models.CASCADE, primary_key=True, related_name="tick"
    )
    token = models.UUIDField()
    expires_at = models.DateTimeField()

    def __str__(self) -> str:
        return f"{self.run_id} until {self.expires_at:%H:%M:%S}"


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


class LexiconGap(TimestampedModel):
    """One contextual meaning requested by one or more chapter maps."""

    key = models.CharField(primary_key=True, max_length=64)
    language = models.CharField(max_length=35)
    headword = models.TextField()
    meaning = models.TextField()
    artifacts = models.ManyToManyField(EditionArtifact)
    available_at = models.DateTimeField(default=timezone.now, db_index=True, null=True)
    claim = models.UUIDField(null=True)
    sense_id = models.UUIDField(null=True)
    awaiting_sense = models.UUIDField(null=True)
    recheck_at = models.DateTimeField(null=True, db_index=True)
    recheck_state = models.JSONField(null=True)
    entry_requested = models.BooleanField(default=False)
    publish_run = models.ForeignKey(LexiconPublishRun, null=True, on_delete=models.SET_NULL)
    note = models.TextField(blank=True)


class PassageResolution(TimestampedModel):
    target = models.TextField(null=True)
    target_scope = models.CharField(max_length=64, null=True, db_index=True)
    key = models.CharField(primary_key=True, max_length=64)
    language = models.CharField(max_length=35)
    text = models.TextField()
    status = models.CharField(max_length=12, default="pending")
    window = models.PositiveIntegerField(default=0)
    answers = models.JSONField(default=dict)
    sentences = models.JSONField(default=list)
    gaps = models.ManyToManyField(LexiconGap, related_name="passages")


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

    @property
    def member_count(self):
        return len(self.edition_ids) + len(self.book_references)


class ExampleCandidate(models.Model):
    """A sentence of a published edition that could show how a word is used.

    Chosen without a model by ``processing/example_sentences`` (``docs/BOOK_EXAMPLES.md``): the
    best few of an edition for every headword the dictionary knows. Rebuilt whole when the
    edition's text changes.
    """

    edition = models.ForeignKey(
        Edition, related_name="example_candidates", on_delete=models.CASCADE
    )
    language = models.CharField(max_length=35)
    # the headword in small letters: what a lookup is asked for
    word = models.CharField(max_length=120)
    lemma = models.CharField(max_length=120)
    pos = models.CharField(max_length=8)
    score = models.FloatField()
    chapter = models.PositiveIntegerField()
    block_id = models.CharField(max_length=80)
    # the sentence in the block's text, the word in the sentence: code points, end excluded
    start = models.PositiveIntegerField()
    end = models.PositiveIntegerField()
    word_start = models.PositiveIntegerField()
    word_end = models.PositiveIntegerField()
    text = models.TextField()
    # the nearest words on either side: one pattern of use is shortlisted once
    before = models.CharField(max_length=80, blank=True)
    after = models.CharField(max_length=80, blank=True)

    class Meta:
        indexes = [models.Index(fields=["language", "word"], name="catalog_excand_word_idx")]


class BookExample(TimestampedModel):
    """A book sentence the model was asked about for a word, and what it answered.

    ``placed`` rows are what readers see under a meaning. ``none`` rows are the list of
    meanings the books use and the dictionary lacks: a list to read, never a queue for the
    writers (owner, 23 December 2026). A sentence is asked about once.
    """

    class Verdict(models.TextChoices):
        PLACED = "placed", "Shows a meaning of the entry"
        NONE = "none", "No meaning of the entry fits"
        UNSURE = "unsure", "The sentence alone does not decide"

    edition = models.ForeignKey(Edition, related_name="book_examples", on_delete=models.CASCADE)
    language = models.CharField(max_length=35)
    word = models.CharField(max_length=120)
    verdict = models.CharField(max_length=8, choices=Verdict.choices)
    sense_key = models.UUIDField(null=True, blank=True)
    # whether a learner can follow the sentence without the text around it
    clear = models.BooleanField(default=True)
    # for ``none``: the meaning the book uses, in the model's words
    gloss = models.CharField(max_length=300, blank=True)
    round = models.PositiveSmallIntegerField(default=1)
    pos = models.CharField(max_length=8)
    score = models.FloatField()
    chapter = models.PositiveIntegerField()
    block_id = models.CharField(max_length=80)
    start = models.PositiveIntegerField()
    end = models.PositiveIntegerField()
    word_start = models.PositiveIntegerField()
    word_end = models.PositiveIntegerField()
    text = models.TextField()
    before = models.CharField(max_length=80, blank=True)
    after = models.CharField(max_length=80, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["language", "word", "edition", "block_id", "start"],
                name="catalog_bookexample_sentence_unique",
            )
        ]
        indexes = [
            models.Index(fields=["language", "word", "verdict"], name="catalog_bookex_word_idx"),
            # what a lookup reads: the sentences placed under the meanings of an entry
            models.Index(fields=["sense_key"], name="catalog_bookex_sense_idx"),
        ]


class ExampleWord(TimestampedModel):
    """How far the search for a word's examples has come, for the entry as it then stood."""

    language = models.CharField(max_length=35)
    word = models.CharField(max_length=120)
    # the entry's meanings when they were last asked about; a changed entry is asked again
    senses = models.CharField(max_length=64, blank=True)
    rounds = models.PositiveSmallIntegerField(default=0)
    done = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["language", "word"], name="catalog_exampleword_word_unique"
            )
        ]


class ExampleBuild(models.Model):
    """Which text of an edition its example candidates were chosen from."""

    edition = models.OneToOneField(Edition, related_name="example_build", on_delete=models.CASCADE)
    # the rules' version and every block of the story, in order
    input_hash = models.CharField(max_length=64)
    candidates = models.PositiveIntegerField(default=0)
    built_at = models.DateTimeField(auto_now=True)


class DemandHeadword(models.Model):
    """A staff-selected headword for the language's demand generation list."""

    language = models.CharField(max_length=3)
    query = models.CharField(max_length=100)
    headword = models.CharField(max_length=100)
    normalized = models.CharField(max_length=300)
    approved_by = models.CharField(max_length=150)
    approved_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["language", "normalized"], name="demand_unique_word"),
            models.UniqueConstraint(fields=["language", "query"], name="demand_unique_miss"),
        ]


class ExampleAsk(TimestampedModel):
    """One model call the pipeline queued about book examples, until its answer is kept.

    The 15-minute pass queues a call and returns; a later pass finds the answer and records it
    (``book_examples.tick``). ``words`` holds what was asked, so the answer can be read against
    exactly the meanings and sentences that were sent.
    """

    class Status(models.TextChoices):
        PENDING = "pending", "Waiting for its answer"
        RECORDED = "recorded", "Answer kept"
        FAILED = "failed", "No usable answer"
        HELD = "held", "The plan's allowance was used up"

    language = models.CharField(max_length=10)
    seat = models.CharField(max_length=120)
    request_id = models.UUIDField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    word_count = models.PositiveSmallIntegerField(default=0)
    words = models.JSONField(default=list)

    class Meta:
        indexes = [
            models.Index(fields=["status", "language"], name="catalog_exask_status_idx"),
            models.Index(fields=["language", "created_at"], name="catalog_exask_day_idx"),
        ]
