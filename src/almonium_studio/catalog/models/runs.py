"""What was done to a book and what it cost: pipeline runs, their artifacts, the AI ledger."""

from __future__ import annotations

import uuid
from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models

from almonium_studio.catalog.models.base import TimestampedModel
from almonium_studio.catalog.models.library import Chapter, Edition, EditionTombstone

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
        BOOK_PITCH = "book_pitch", "Book pitch"
        BOOK_SUBJECTS = "book_subjects", "Book subjects"
        CHARACTER_CAST = "character_cast", "Who’s Who"
        SOURCE_QA = "source_qa", "Source text QA"
        SOURCE_CHECK = "source_check", "Whose text it is"
        CROSS_CHECK = "cross_check", "Beside other copies"
        DOUBTS = "doubts", "Words a check doubts"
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
                self.Stage.BOOK_PITCH,
                self.Stage.BOOK_SUBJECTS,
            )
        ):
            from almonium_studio.publishing.reader_copy import begin_work

            begin_work(self.edition)
        return super().save(*args, **kwargs)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["status", "created_at"]),
            models.Index(fields=["stage", "created_at"], name="catalog_run_stage_created_idx"),
        ]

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
        BOOK_PITCH = "book_pitch", "Book pitch"
        BOOK_SUBJECTS = "book_subjects", "Book subjects"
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
        # Operations and Spending read the ledger by date: the newest calls, one month's sum.
        indexes = [
            models.Index(fields=["created_at"], name="catalog_airun_created_idx"),
            # Live questions look up all eligible models' completed answers before purchase.
            models.Index(fields=["input_hash"], name="catalog_airun_input_idx"),
        ]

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
                    PipelineRun.Stage.BOOK_PITCH,
                    PipelineRun.Stage.BOOK_SUBJECTS,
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


class WorkersSeen(models.Model):
    """What every worker last said of its places and its server; one row.

    The clock asks the workers of every server several times a minute and writes their
    answers here (``jobs/servers.py``), so that the dashboard shows them without waiting for
    a worker. Each answer: the worker's name, its server, its queues, its places open, the
    most it may open, the jobs it has in hand, and the processor and memory it last read.
    It is not promoted.
    """

    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    seen_at = models.DateTimeField()
    workers = models.JSONField(default=list)

    def __str__(self) -> str:
        return f"{len(self.workers)} worker(s) at {self.seen_at:%H:%M:%S}"


class QueueSeen(models.Model):
    """How much waits in one place, as last counted; a row for each place.

    A queue the workers take jobs from (``queue:plans``), counted by the clock, or work that a
    pass of its own starts a few at a time (``Book summaries``), counted by that pass
    (``jobs/queues.py``). The dashboard reads the rows. It is not promoted.
    """

    name = models.CharField(max_length=80, primary_key=True)
    waiting = models.PositiveIntegerField(default=0)
    under_way = models.PositiveIntegerField(default=0)
    # how many such jobs are started side by side, where a pass decides it
    at_once = models.PositiveIntegerField(null=True, blank=True)
    seen_at = models.DateTimeField()

    def __str__(self) -> str:
        return f"{self.name}: {self.waiting} waiting at {self.seen_at:%H:%M:%S}"


class WaitingJob(models.Model):
    """A job that asked to be run again later, and when.

    A job on the plans queue that has nothing to do yet (the plan is used up, the book's
    other jobs are still at work) used to ask Celery for a retry after a delay. Celery keeps
    such a message in the worker that received it, and a plans worker told to stop at a
    release holds it for hours without running it or giving it back. The wait is a row here
    instead: the clock sends the job when it is due (``jobs/waiting.py``). One row for a job
    and its arguments, however many copies of it asked.
    """

    task = models.CharField(max_length=200)
    arguments = models.JSONField(default=list)
    # Keywords, route and remaining chain, including work handed over at a release.
    options = models.JSONField(default=dict, blank=True, db_default={})
    reason = models.CharField(max_length=40, default="scheduled", db_default="scheduled")
    service = models.CharField(max_length=100, blank=True, default="", db_default="")
    # the arguments' fingerprint, so that one job waits once
    key = models.CharField(max_length=64)
    due_at = models.DateTimeField(db_index=True)
    # how often it has waited, counted against the task's ``max_retries``
    tries = models.PositiveIntegerField(default=0)
    # the plan it waits for (``spending/plan_health.py``): sent once that is open, however long
    plan = models.CharField(max_length=40, blank=True, default="", db_default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["task", "key"], name="one_wait_for_a_job"),
        ]

    def __str__(self) -> str:
        return f"{self.task.rsplit('.', 1)[-1]}{tuple(self.arguments)} at {self.due_at:%H:%M:%S}"


class CallClaim(models.Model):
    """Temporary ownership of an in-flight request. Never stores prompt or answer."""

    digest = models.CharField(max_length=64, primary_key=True)
    owner = models.UUIDField()
    expires_at = models.DateTimeField(db_index=True)


class ServiceOutage(models.Model):
    """Shared failure count, cooldown and single probe per dependency."""

    service = models.CharField(max_length=100, primary_key=True)
    failures = models.PositiveIntegerField()
    failed_at = models.DateTimeField()
    retry_at = models.DateTimeField(null=True)
    probe = models.UUIDField(null=True)


class JobDispatch(models.Model):
    """Committed alongside a state change, removed once sent to the broker."""

    task_id = models.CharField(primary_key=True, max_length=255)
    task = models.CharField(max_length=200)
    arguments = models.JSONField(default=list)
    options = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)


class PurchaseReceipt(models.Model):
    """A request that may have been billed, until its caller durably adopts the answer."""

    digest = models.CharField(primary_key=True, max_length=64)
    attempt = models.UUIDField(unique=True)
    provider = models.CharField(max_length=64)
    operation = models.CharField(max_length=20)
    started_at = models.DateTimeField(auto_now_add=True)
    delivery_id = models.CharField(max_length=255, blank=True, db_index=True)
    answer = models.JSONField(null=True)


class UncertainRetry(models.Model):
    """A replacement attempt after an unconfirmed purchase. It is not proof of a charge."""

    attempt = models.UUIDField(primary_key=True)
    provider = models.CharField(max_length=64)
    operation = models.CharField(max_length=20)
    retried_at = models.DateTimeField(auto_now_add=True, db_index=True)
