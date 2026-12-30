"""Where books meet the dictionary: entry writers, missing senses, book sentences as examples."""

from __future__ import annotations

from django.db import models
from django.utils import timezone

from almonium_studio.catalog.models.base import TimestampedModel
from almonium_studio.catalog.models.library import Edition
from almonium_studio.catalog.models.runs import EditionArtifact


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
    audit = models.JSONField(null=True, blank=True)
    last_line = models.CharField(max_length=300, blank=True)
    error = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"Lexicon publish -> {self.target} ({self.status})"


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
    grammar_translations = models.JSONField(null=True)
    target = models.TextField(null=True)
    target_start = models.PositiveIntegerField(null=True)
    target_scope = models.CharField(max_length=64, null=True, db_index=True)
    key = models.CharField(primary_key=True, max_length=64)
    language = models.CharField(max_length=35)
    text = models.TextField()
    status = models.CharField(max_length=12, default="pending")
    window = models.PositiveIntegerField(default=0)
    answers = models.JSONField(default=dict)
    sentences = models.JSONField(default=list)
    gaps = models.ManyToManyField(LexiconGap, related_name="passages")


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


class BookDictionaryRun(TimestampedModel):
    """One writer's priority pass over a single public edition, separate from its regular list."""

    # Keep the request until the writer can report that its edition disappeared. Losing it
    # while the writer is on would give a book-only pass the entire language list.
    edition = models.ForeignKey(Edition, null=True, on_delete=models.SET_NULL)
    writer = models.ForeignKey(LexiconWriter, on_delete=models.CASCADE, related_name="book_runs")
    words = models.BooleanField()
    names = models.BooleanField()
    resume_list = models.BooleanField()
    requested_by = models.CharField(max_length=150)
    finished_at = models.DateTimeField(null=True, blank=True)
    summary = models.CharField(max_length=200, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["edition", "writer"],
                condition=models.Q(finished_at__isnull=True),
                name="one_pending_book_per_writer",
            )
        ]
