"""Plan accounts, API keys, their meters and caps, and the calls made for work outside."""

from __future__ import annotations

import uuid
from decimal import Decimal

from django.db import models
from django.utils import timezone

from almonium_studio.catalog.models.base import TimestampedModel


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


class ChatUse(TimestampedModel):
    """One hour of the owner's own chats on a plan account, as a machine's session logs count it.

    The ledger knows only the calls the Studio made. The owner's Claude Code and Codex
    sessions draw on the same weekly allowance and leave their token counts in logs on the
    machine they ran on; ``chat-use-for-production`` there adds them up and sends them
    (``spending/chat_use.py``). Tokens are kept, not dollars: the page prices them.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    machine = models.CharField(max_length=80)
    provider = models.CharField(max_length=20)
    account = models.CharField(max_length=80, help_text="The directory that holds the login.")
    hour = models.DateTimeField()
    model = models.CharField(max_length=100)
    replies = models.PositiveIntegerField(default=0)
    # input not read from a cache and not written to one
    input_tokens = models.PositiveBigIntegerField(default=0)
    cached_input_tokens = models.PositiveBigIntegerField(default=0)
    # input written to a cache: kept five minutes, and kept an hour (Claude prices them apart)
    cache_write_tokens = models.PositiveBigIntegerField(default=0)
    cache_write_hour_tokens = models.PositiveBigIntegerField(default=0)
    output_tokens = models.PositiveBigIntegerField(default=0)

    class Meta:
        ordering = ["-hour"]
        constraints = [
            models.UniqueConstraint(
                fields=["machine", "provider", "account", "hour", "model"],
                name="chat_use_once_an_hour",
            )
        ]
        indexes = [models.Index(fields=["hour"])]

    def __str__(self) -> str:
        return f"{self.provider} {self.account} {self.hour:%Y-%m-%d %H}h {self.model}"


class JobUse(TimestampedModel):
    """One hour of a job's calls in another machine's ledger.

    The owner's machine runs a Studio of its own (the entry writers, the repair), with its
    own ledger, on the same plan accounts. ``chat-use-for-production`` there sends that
    ledger's sums by hour, account, job and model (``spending/job_use.py``), so the Spending
    page can say what a week went on and where each job ran. The calls themselves stay in
    the ledger that made them; this is never read as a ledger.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    machine = models.CharField(max_length=80)
    provider = models.CharField(max_length=20)
    account = models.CharField(max_length=80, help_text="The directory that holds the login.")
    hour = models.DateTimeField()
    purpose = models.CharField(max_length=100)
    model = models.CharField(max_length=100)
    calls = models.PositiveIntegerField(default=0)
    # as the ledger counts them: input includes what was read from a cache
    input_tokens = models.PositiveBigIntegerField(default=0)
    cached_input_tokens = models.PositiveBigIntegerField(default=0)
    output_tokens = models.PositiveBigIntegerField(default=0)
    # at the provider's list price, worked out when the hour was received
    list_usd = models.DecimalField(max_digits=14, decimal_places=6, default=Decimal("0"))

    class Meta:
        ordering = ["-hour"]
        constraints = [
            models.UniqueConstraint(
                fields=["machine", "provider", "account", "hour", "purpose", "model"],
                name="job_use_once_an_hour",
            )
        ]
        indexes = [models.Index(fields=["hour"])]

    def __str__(self) -> str:
        return f"{self.machine} {self.account} {self.hour:%Y-%m-%d %H}h {self.purpose}"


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


class PlanRefusal(models.Model):
    """A plan account that refused a call for its allowance and has not answered since.

    Shared by every worker on every server (``spending/plan_health.py``): the row closes the
    account, and is removed when a call is answered or the meter shows room.
    """

    provider = models.CharField(max_length=20)
    account = models.CharField(max_length=80)
    # a limit some models of the plan have of their own ("fable"); "" is every model's
    scope = models.CharField(max_length=20, blank=True, default="")
    reason = models.CharField(max_length=300, blank=True)
    refused_at = models.DateTimeField()
    last_refused_at = models.DateTimeField()
    # when one call is let through to see whether it answers
    ask_again_at = models.DateTimeField()
    # when a waiting job was last sent to make that call
    trial_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["provider", "account", "scope"], name="one_refusal_per_account"
            )
        ]

    def __str__(self) -> str:
        return f"{self.provider} {self.account} refuses since {self.refused_at:%Y-%m-%d %H:%M}"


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


class PlanOrApi(TimestampedModel):
    """Where the calls of a kind of job go, set on the dashboard: a plan or the API.

    A row is one position of the switch (``ai/switch.py``): for everything (``scope``
    "everything"), for a group of jobs ("group:levels") or for one kind of job (the name the
    ledger knows it by, "book_summary"). The narrowest row decides. With no row a job goes where
    the code says it goes by itself, which is a plan for all but a few small ones.
    """

    class Via(models.TextChoices):
        PLAN = "plan", "Plan"
        API = "api", "API"

    scope = models.CharField(max_length=80, unique=True)
    via = models.CharField(max_length=4, choices=Via.choices)

    def __str__(self) -> str:
        return f"{self.scope}: {self.get_via_display()}"


class ApiKeyAccount(TimestampedModel):
    """An API key the owner added on the dashboard: one more account of a provider.

    It stands in the same list as the plan accounts the CLIs are signed in to (``account`` is
    its name there, always ``key-…``), is paused, ordered and limited the same way, and is
    billed per call at list price instead of drawing on a weekly allowance. The key itself is
    kept encrypted (``spending/api_keys.py``) and is never shown again; ``last4`` is what the
    page prints. ``month_usd`` is what its calls cost in the month that began on ``month``,
    counted here because the provider keeps no meter a CLI could read. The month turns on
    ``reset_day``, the day the key's organization is given its credit anew.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    provider = models.CharField(max_length=20)
    account = models.CharField(max_length=80)
    secret = models.TextField()
    last4 = models.CharField(max_length=4, blank=True)
    monthly_budget_usd = models.DecimalField(max_digits=10, decimal_places=2)
    reset_day = models.PositiveSmallIntegerField(default=1, db_default=1)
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
