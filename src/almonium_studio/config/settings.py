from __future__ import annotations

import os
from pathlib import Path

import dj_database_url
from django.core.exceptions import ImproperlyConfigured

from almonium_studio.ai.models import current, seat

BASE_DIR = Path(__file__).resolve().parents[3]


def env_bool(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(default)).lower() in {"1", "true", "yes", "on"}


def env_list(name: str, default: str = "") -> list[str]:
    return [value.strip() for value in os.getenv(name, default).split(",") if value.strip()]


def env_seats(name: str, default: str = "") -> str:
    """Who does a step, as the environment names it: a seat or a model, or several by commas.

    A line (``codex:astra``, ``sonnet``) is read as its model of today (ai/models.py), so
    what the settings hold, and every record made from them, names the model in full.
    """

    return ",".join(seat(value) for value in env_list(name, default))


DEBUG = env_bool("DEBUG", True)
SECRET_KEY = os.getenv("SECRET_KEY", "unsafe-local-development-key")
if not DEBUG and SECRET_KEY == "unsafe-local-development-key":
    raise RuntimeError("SECRET_KEY must be configured when DEBUG is false")

ALLOWED_HOSTS = env_list("ALLOWED_HOSTS", "localhost,127.0.0.1,testserver")
CSRF_TRUSTED_ORIGINS = env_list("CSRF_TRUSTED_ORIGINS")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "drf_spectacular",
    "almonium_studio.catalog",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "almonium_studio.catalog.middleware.InPlaceMiddleware",
]

ROOT_URLCONF = "almonium_studio.config.urls"
WSGI_APPLICATION = "almonium_studio.config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "almonium_studio.catalog.context_processors.sync_indicator",
            ],
        },
    }
]

DATABASES = {
    "default": dj_database_url.config(
        default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}",
        conn_max_age=60,
        conn_health_checks=True,
        # PgBouncer pools by transaction, so a cursor kept on the server is gone by the next
        # fetch: ``.iterator()`` outside a transaction failed on production alone.
        disable_server_side_cursors=True,
    )
}

# The backend's dictionary: its `lexicon` schema in the backend database of the same
# environment, read through a role infra grants SELECT on that schema and nothing else
# (almonium-infra, postgres_reader_grants). Ingest resolves lexeme and sense ids there in
# bulk. This service never writes or migrates it: config/db_routers.py refuses both, and the
# role itself is read-only on the server. The read-only session is not asked for from here:
# PgBouncer's transaction pooling, which the deployed connection goes through, refuses a
# startup `options` parameter it does not track. The alias exists only where the variable is
# set, so a laptop or CI without a backend runs as before.
LEXICON_DATABASE_ALIAS = "lexicon"
LEXICON_DATABASE_URL = os.getenv("LEXICON_DATABASE_URL", "")
if LEXICON_DATABASE_URL:
    DATABASES[LEXICON_DATABASE_ALIAS] = dj_database_url.parse(
        LEXICON_DATABASE_URL, conn_max_age=60, conn_health_checks=True
    )

# The dictionary service itself, for a studio without a login to that database: the owner's
# laptop asks the live dictionary here, with a key that cannot publish. Set, it is asked
# instead of the database (dictionary/sense_candidates.py).
LEXICON_URL = os.getenv("LEXICON_URL", "").rstrip("/")
LEXICON_SECRET = os.getenv("LEXICON_SECRET", "")

DATABASE_ROUTERS = ["almonium_studio.config.db_routers.LexiconRouter"]

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
# Times on the pages are the owner's: the host and the plans' resets live in Kyiv.
# Storage stays UTC.
TIME_ZONE = os.getenv("TIME_ZONE", "Europe/Kyiv")
USE_I18N = True
FORMAT_MODULE_PATH = ["almonium_studio.config.formats"]
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": (
            "django.contrib.staticfiles.storage.StaticFilesStorage"
            if DEBUG
            else "whitenoise.storage.CompressedManifestStaticFilesStorage"
        )
    },
}
MEDIA_URL = "/media/"
MEDIA_ROOT = Path(os.getenv("MEDIA_ROOT", BASE_DIR / "media"))

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
FILE_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024
DATA_UPLOAD_MAX_MEMORY_SIZE = 100 * 1024 * 1024

LOGIN_URL = "/admin/login/"
LOGIN_REDIRECT_URL = "/"

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework.authentication.SessionAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAdminUser"],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
}
SPECTACULAR_SETTINGS = {
    "TITLE": "Almonium Book Service",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
}

CELERY_BROKER_URL = os.getenv("CELERY_BROKER_URL", "amqp://guest:guest@localhost:5672//")
CELERY_TASK_TRACK_STARTED = True
# A book's audit or write runs for hours. The hard limit kills the job without a word and
# acks its message, so it must outlast the production's STEP_TIMEOUT (3 h); the broker's
# consumer_timeout (compose.yaml) must outlast this.
CELERY_TASK_TIME_LIMIT = int(os.getenv("CELERY_TASK_TIME_LIMIT", "18000"))
CELERY_TASK_SOFT_TIME_LIMIT = int(os.getenv("CELERY_TASK_SOFT_TIME_LIMIT", "17700"))
# One message in hand per process: a worker busy for hours must not hold the plans queue's
# next jobs away from the other worker, nor a production's tick behind a book-length job.
CELERY_WORKER_PREFETCH_MULTIPLIER = int(os.getenv("CELERY_WORKER_PREFETCH_MULTIPLIER", "1"))
# A worker started with --autoscale=N,M fits its number of places to the load of the server it
# is on (jobs/places.py), up to N. Off, as on the laptop, it grows to N whenever jobs queue.
PLACES_BY_LOAD = env_bool("PLACES_BY_LOAD", False)
if PLACES_BY_LOAD:
    CELERY_WORKER_AUTOSCALER = "almonium_studio.jobs.places:PlacesByLoad"
# The server this process runs on, as the dashboard names it (jobs/servers.py). A container
# knows only its own name, so the deployment says it; unset, a worker is shown under the
# host part of its own name.
STUDIO_SERVER = os.getenv("STUDIO_SERVER", "").strip()
CELERY_TASK_ALWAYS_EAGER = env_bool("CELERY_TASK_ALWAYS_EAGER", False)
CELERY_TASK_EAGER_PROPAGATES = True

# One pretrained spaCy pipeline for every language spaCy ships one for, keyed
# by the registry code (Norwegian is "no" here and Bokmål "nb" in spaCy). Each
# is pinned in the worker extra; NLP_SPACY_MODEL_<CODE> swaps a model's size,
# not its language. A language absent here cannot have its vocabulary analyzed.
_SPACY_DEFAULT_MODELS = {
    "ca": "ca_core_news_sm",
    "da": "da_core_news_sm",
    "de": "de_core_news_sm",
    "el": "el_core_news_sm",
    "en": "en_core_web_sm",
    "es": "es_core_news_sm",
    "fi": "fi_core_news_sm",
    "fr": "fr_core_news_sm",
    "hr": "hr_core_news_sm",
    "it": "it_core_news_sm",
    "ja": "ja_core_news_sm",
    "ko": "ko_core_news_sm",
    "lt": "lt_core_news_sm",
    "mk": "mk_core_news_sm",
    "nl": "nl_core_news_sm",
    "no": "nb_core_news_sm",
    "pl": "pl_core_news_sm",
    "pt": "pt_core_news_sm",
    "ro": "ro_core_news_sm",
    "ru": "ru_core_news_sm",
    "sl": "sl_core_news_sm",
    "sv": "sv_core_news_sm",
    "uk": "uk_core_news_sm",
    "zh": "zh_core_web_sm",
}
NLP_SPACY_MODELS = {
    language: os.getenv(f"NLP_SPACY_MODEL_{language.upper()}", model)
    for language, model in _SPACY_DEFAULT_MODELS.items()
}
NLP_EMBEDDING_MODEL = os.getenv(
    "NLP_EMBEDDING_MODEL",
    "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
)
# How embeddings are computed. "auto" decides from the hardware the worker finds at start:
# a GPU when one is visible, and a reduced precision only where the hardware does it
# natively (bf16 on a CPU with avx512_bf16/AMX or Arm bf16; fp16 or bf16 on a GPU). Set
# a value to override: device cpu|cuda|mps, precision fp32|bf16|fp16.
NLP_EMBEDDING_DEVICE = os.getenv("NLP_EMBEDDING_DEVICE", "auto")
NLP_EMBEDDING_PRECISION = os.getenv("NLP_EMBEDDING_PRECISION", "auto")
# Texts per forward batch; 0 picks 32 on a CPU (measured best) and 128 on a GPU.
NLP_EMBEDDING_BATCH_SIZE = int(os.getenv("NLP_EMBEDDING_BATCH_SIZE", "0"))
# Torch threads; 0 keeps torch's default, which is the physical core count.
NLP_EMBEDDING_THREADS = int(os.getenv("NLP_EMBEDDING_THREADS", "0"))
# Sentence alignment embeds this many texts ahead in one call instead of one call per
# paragraph pair, and keeps up to NLP_EMBEDDING_CACHE_TEXTS vectors in the worker so an
# original paired with several companions is embedded once (about 3 KB a text).
NLP_EMBEDDING_PREFETCH_TEXTS = int(os.getenv("NLP_EMBEDDING_PREFETCH_TEXTS", "2048"))
NLP_EMBEDDING_CACHE_TEXTS = int(os.getenv("NLP_EMBEDDING_CACHE_TEXTS", "50000"))
# Offline sentence alignment runs on its own Celery queue and worker (compose `aligner`),
# so a book's alignment, minutes long, never holds the pipeline's local steps. The
# pipeline queues every new translation or adaptation with its original in this model.
SENTENCE_ALIGNMENT_QUEUE = os.getenv("SENTENCE_ALIGNMENT_QUEUE", "alignment")
# A reader who asked for a book and is watching it arrive: the fetch and the steps up to
# readable text run on this queue, which a worker of its own serves (compose `live`), so
# nothing the ordinary worker is busy with stands in front of them. The book's word lists
# and text checks follow on the ordinary queue.
LIVE_QUEUE = "live"
SENTENCE_ALIGNMENT_MODEL = os.getenv("SENTENCE_ALIGNMENT_MODEL", "sentence-transformers/LaBSE")
# The model that reads the stretches the offline aligner left unconfirmed
# (alignment/sentence_adjudication.py): a model alone, so it runs on a plan where AI_PLANS has
# one that serves it. Where a plan does, every pair is adjudicated when its offline alignment
# succeeds; with no plan nothing is queued (the adjudicate_sentence_alignment command still runs).
SENTENCE_ADJUDICATION_MODEL = env_seats("SENTENCE_ADJUDICATION_MODEL", "sonnet")

# The model that says once per imported book where the author's own text starts and ends
# (sources/source_check.py), as the gateway writes a seat. Asked on a plan only: where AI_PLANS
# has none that serves it, nothing is asked. Empty turns the check off.
SOURCE_CHECK_SEAT = env_seats("SOURCE_CHECK_SEAT", "claude-code:sonnet:low")

# The model asked under which title a work is known in a translation's language
# (translations/metadata_translation.py), as the gateway writes a seat. Not the model that
# translates the title page: asked the same question by itself, that one gave its own
# translation of the title again for 12 of 29 books, and this one for none. Empty turns it off.
ACCEPTED_TITLE_SEAT = env_seats("ACCEPTED_TITLE_SEAT", "claude-code:opus:medium")
# Looks a title up on the web where that model is not sure and no library knows it; empty turns
# it off.
TITLE_SEARCH_SEAT = env_seats("TITLE_SEARCH_SEAT", "codex:sol:medium")

# The two models that say which differences between a new book and other copies of it are our
# misprints (sources/cross_check.py), by comma. Asked on a plan only. Empty turns it off.
CROSS_CHECK_SEATS = env_seats("CROSS_CHECK_SEATS", "claude-code:opus,codex:sol:medium")

# Where the embedding forward pass runs: "local" on this worker, or "modal" on a GPU of the
# Modal app in modal_apps/embeddings.py (docs/MODAL.md), billed per GPU second. Modal's own
# client reads MODAL_TOKEN_ID, MODAL_TOKEN_SECRET and MODAL_ENVIRONMENT from the environment.
NLP_EMBEDDING_BACKEND = os.getenv("NLP_EMBEDDING_BACKEND", "local")
if NLP_EMBEDDING_BACKEND not in {"local", "modal"}:
    raise ImproperlyConfigured("NLP_EMBEDDING_BACKEND must be local or modal")
MODAL_EMBEDDING_APP = os.getenv("MODAL_EMBEDDING_APP", "almonium-books-embeddings")
# The GPUs the app was deployed with, in its order of preference (modal_apps/embeddings.py).
# Each call is priced at the card that ran it; estimates assume the dearest.
MODAL_EMBEDDING_GPUS = [
    gpu.strip() for gpu in os.getenv("MODAL_EMBEDDING_GPUS", "L4,A10,L40S").split(",") if gpu
]
# Modal runs only inside the free monthly credits ($30 on Starter): past this recorded spend
# in a calendar month a run embeds on the worker's CPU instead (spending/budgets.py; a cap
# set on the dashboard replaces this default).
MODAL_MONTHLY_BUDGET_USD = float(os.getenv("MODAL_MONTHLY_BUDGET_USD", "25"))
# The Starter plan's free credits a month: what Modal's spend is shown against. Nothing past
# them is charged while the workspace's spend limit is $0.
MODAL_MONTHLY_CREDITS_USD = float(os.getenv("MODAL_MONTHLY_CREDITS_USD", "30"))

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
# The owner's plans this environment can call, by comma: codex, claude-code, antigravity.
# Their CLIs are
# signed in only on the owner's machine, so a deployed environment names none. Every step
# that names a model alone (the OPENAI_*_MODEL settings below, and a seat setting left empty)
# runs it on the plan that serves it where that plan is named here, else on the API
# (ai/gateway.py). A plan has no Batch service, so a batching step calls it directly.
AI_PLANS = os.getenv("AI_PLANS", "")
# The cheaper GPT lines, written as lines like every model here (ai/models.py).
OPENAI_ALIGNMENT_PRIMARY_MODEL = current(os.getenv("OPENAI_ALIGNMENT_PRIMARY_MODEL", "luna"))
OPENAI_ALIGNMENT_ESCALATION_MODEL = current(os.getenv("OPENAI_ALIGNMENT_ESCALATION_MODEL", "terra"))
OPENAI_ALIGNMENT_CONFIDENCE = float(os.getenv("OPENAI_ALIGNMENT_CONFIDENCE", "0.80"))
# Translation is the product text a learner reads, so it defaults to the stronger
# tier: the whole-book difference is under a dollar at Batch prices.
OPENAI_TRANSLATION_QUALITY_MODEL = current(os.getenv("OPENAI_TRANSLATION_QUALITY_MODEL", "terra"))
OPENAI_TRANSLATION_DRAFT_MODEL = current(os.getenv("OPENAI_TRANSLATION_DRAFT_MODEL", "luna"))
# Who does a job is named the same way for every job that has a choice: a seat, written
# "provider:model" or "provider:model:effort", with provider codex or claude-code (the owner's
# plans) or openai (the metered API). See ai/seats.py. The seats: ADAPTATION_GENERATOR,
# GLOSS_WRITER, DIFFICULTY_JUDGES, FIDELITY_AUDITORS, TRANSLATION_REVIEWERS. Each also takes a
# model alone, which runs where AI_PLANS says. Translating is still ordered by tier, because
# the product's API orders it that way (translations/ai_translation.py), and the OPENAI_*_MODEL
# settings name the model of each tier and of each step with no seat; despite their names
# they run on a plan where AI_PLANS has one that serves them.
#
# Use a different Codex model from the translator and keep the second editor on Claude.
CODEX_TRANSLATION_MODEL = current(os.getenv("CODEX_TRANSLATION_MODEL", "astra"))
codex_translation_reviewer = "astra" if current("sol") == CODEX_TRANSLATION_MODEL else "sol"
TRANSLATION_REVIEWERS = env_seats(
    "TRANSLATION_REVIEWERS", f"claude-code:opus,codex:{codex_translation_reviewer}:medium"
)
# Windows of a translation its two editors read at a time, when a production has it reviewed.
TRANSLATION_REVIEW_WORKERS = int(os.getenv("TRANSLATION_REVIEW_WORKERS", "1"))
# How a production translates: a tier of translations/ai_translation.py. "codex" uses
# CODEX_TRANSLATION_MODEL on the owner's Codex plan; "subscription" is the
# Claude Code plan; "quality" is the paid API, for an environment with no plan.
PRODUCTION_TRANSLATION_TIER = os.getenv("PRODUCTION_TRANSLATION_TIER", "codex")
# Who writes a level adaptation, as a seat (see ai/seats.py): chapter pilots, floor probes and
# whole books. Empty uses the quality tier's model. The owner's machine and production
# name a plan seat, e.g. codex:astra.
ADAPTATION_GENERATOR = env_seats("ADAPTATION_GENERATOR")
# Who writes a passage of a level or a translation that its writer refuses or cannot write
# (ai/second_writer.py), as a seat of another provider. Used only where its plan
# is signed in; empty means nobody.
SECOND_WRITER = env_seats("SECOND_WRITER", "claude-code:opus")
# Who writes the marginal notes (contextual glosses), as a seat. Empty means the API's quality
# model. The owner's machine and production name codex:astra.
GLOSS_WRITER = env_seats("GLOSS_WRITER")

# The blind difficulty judges of a chapter pilot, and so of a floor probe, as seats separated
# by commas. Each judge reads the text DIFFICULTY_READINGS times and its middle reading counts;
# the level kept with the pilot is the highest of the judges', and one judge reading it at its
# target is enough for it to hold the target (pilot_difficulty.holds). Empty means the
# chapter-analysis model alone, read once: on 2026-10-04 that model called B1 attempts and B2
# adaptations alike B2, where Opus and GPT-6.1-sol told them apart, so the owner's machine
# names those two.
DIFFICULTY_JUDGES = env_seats("DIFFICULTY_JUDGES")
# The fidelity auditors of a chapter pilot, as seats separated by commas. With two, each reads
# the whole pilot, and a material finding only one of them raised holds the gate only if the
# other confirms it. Empty means the API tier's model alone, as before.
FIDELITY_AUDITORS = env_seats("FIDELITY_AUDITORS")
# Chapters of an edition two auditors read at a time; with one auditor an edition is read
# one window after another, as before.
FIDELITY_AUDIT_WORKERS = int(os.getenv("FIDELITY_AUDIT_WORKERS", "1"))
DIFFICULTY_READINGS = int(os.getenv("DIFFICULTY_READINGS", "3"))
# Chapters the judges read at a time when they analyse an edition. One in tests and on
# SQLite; a plan's CLI takes several calls at once.
DIFFICULTY_JUDGE_WORKERS = int(os.getenv("DIFFICULTY_JUDGE_WORKERS", "1"))
# Chapters a book's adaptation writes at a time.
ADAPTATION_WRITE_WORKERS = int(os.getenv("ADAPTATION_WRITE_WORKERS", "3"))

# A task that calls a plan seat can only run where the plan's CLI is signed in. It is sent to
# a queue of its own, which the container worker never takes and the owner's host worker does
# (./plan-worker). The adaptation tasks generate, judge and audit, so a plan seat in any of
# those three settings sends them, and the edition's fidelity audit, there. An edition's
# chapter analysis goes with them: where judges are configured they are the analysis. So
# does a production, which mends chapters itself. With no plan seat configured nothing is
# routed. The routes themselves are set beside the last of the settings they read, below.
PLAN_QUEUE = "plans"
# A single question from outside the processor (a dictionary writer's word) takes seconds; a
# job of PLAN_QUEUE takes a chapter's or a book's time. Where a worker listens on a queue of
# its own for the questions, name it here and they stop waiting behind a book (production's
# "asks" container, several at a time). Unset, they go to the plan workers as before.
ASK_QUEUE = os.getenv("ASK_QUEUE", "").strip() or PLAN_QUEUE
# A question somebody is waiting on at a screen (a reader's word that has no entry yet) is
# marked ``live`` by its asker. Where a worker is kept for those alone, name its queue here
# and such a question never stands behind the list writers' (production's "asks_live"
# container, one at a time). Unset, it goes where every question goes.
LIVE_ASK_QUEUE = os.getenv("LIVE_ASK_QUEUE", "").strip() or ASK_QUEUE
# A plan job that reads an edition's uploaded file has to run where the studio's disk is.
# Production's plans queue is also taken by workers another host lends (the reserve), which
# reach the database and the queue and have no such disk; a queue only the studio's own host
# takes is named here for the one job that needs it (detect_edition_metadata, which opens a
# reader's upload to see whether it carries a cover). Unset, it goes with the other plan jobs.
LOCAL_PLAN_QUEUE = os.getenv("LOCAL_PLAN_QUEUE", "").strip() or PLAN_QUEUE
NEEDS_THE_STUDIO_DISK = frozenset({"detect_edition_metadata"})
# What follows a change of an edition's text and needs the database alone: its sentences, its
# word counts, the checks of its text. They are processor work, a minute for a novel's word
# count, and production's own host also runs the database: on 26 December 2026 they took 1.3
# of its four processors for three hours (202 word counts of 142 levels) while the two hosts
# that lend theirs stood at a load of 2 to 3. Where such hosts take a queue for these jobs it
# is named here, and the studio's own worker takes it beside the ordinary one. None of them
# opens a file. Unset, they go to the ordinary queue as before.
TEXT_QUEUE = os.getenv("TEXT_QUEUE", "").strip()
TEXT_TASKS = (
    "split_edition_sentences",
    "analyze_edition_lexicon",
    "analyze_edition_source_quality",
    "refresh_edition_after_revision",
    "enrich_adapted_book",
)
# Which of two workers on one queue is given a job first (RabbitMQ's consumer priority): the
# one with the higher number, while it has a free place; the others get what it cannot take.
# The reserve's workers set it, so that the studio's own host keeps its processors for what
# only it can do. 0, the default, is the broker's own even sharing.
QUEUE_CONSUMER_PRIORITY = int(os.getenv("QUEUE_CONSUMER_PRIORITY", "0").strip() or 0)
# Where a dictionary writer on this machine reaches this processor's API (lexicon_writers.py).
# Empty, a writer starts ``manage.py ask`` for each word as before.
LEXICON_GATEWAY_URL = os.getenv("LEXICON_GATEWAY_URL", "")
# The dictionaries this machine's Entries page may publish to. The Oracle host fills the one
# live dictionary by itself every five minutes (lexicon/host/publish-entries), and production's
# page sets "dictionary" so that a press there sends everything again. Empty, as on the owner's
# laptop, which keeps no dictionary, the page shows no publish bar.
LEXICON_PUBLISH_TARGETS = [
    name.strip() for name in os.getenv("LEXICON_PUBLISH_TARGETS", "").split(",") if name.strip()
]


def plan_task_routes(*seat_settings: str, plans: str = "") -> dict[str, dict[str, str]]:
    from almonium_studio.ai.gateway import on_plan

    if not on_plan(*seat_settings, plans=plans):
        return {}
    return {
        f"almonium_studio.catalog.tasks.{task}": {"queue": PLAN_QUEUE}
        for task in (
            "adapt_chapter_pilot",
            "adapt_book",
            "run_floor_probe",
            "audit_edition_fidelity",
            "analyze_edition_chapters",
            "produce_edition",
            "translate_edition_on_plan",
            "review_edition_translation",
            "generate_chapter_glosses",
        )
    }


# The tasks of the steps that name a model alone, by the models they name: each goes to the
# host worker when one of its models runs on a plan here (ai/gateway.py). The host worker
# reaches the API too, so a step with one model on each goes there.
STEP_TASKS = (
    (("translate_edition_inline", "prepare_translation"), ("quality", "draft")),
    (
        ("translate_edition_metadata", "translate_reader_notes", "modernisation_advice"),
        ("quality",),
    ),
    (("prepare_ai_alignment", "poll_ai_alignment_batch"), ("primary", "escalation")),
    (("detect_edition_metadata",), ("metadata",)),
)


def text_task_routes(queue: str) -> dict[str, dict[str, str]]:
    if not queue:
        return {}
    return {f"almonium_studio.catalog.tasks.{task}": {"queue": queue} for task in TEXT_TASKS}


def step_task_routes(models: dict[str, str], plans: str = "") -> dict[str, dict[str, str]]:
    from almonium_studio.ai.gateway import on_plan

    return {
        f"almonium_studio.catalog.tasks.{task}": {
            "queue": LOCAL_PLAN_QUEUE if task in NEEDS_THE_STUDIO_DISK else PLAN_QUEUE
        }
        for tasks, steps in STEP_TASKS
        if on_plan(*(models[step] for step in steps), plans=plans)
        for task in tasks
    }


# Private-import metadata is one small call per book; the cheaper tier is plenty.
OPENAI_METADATA_MODEL = current(os.getenv("OPENAI_METADATA_MODEL", "luna"))
# The fidelity audit reads adapted text beside its source; "quality" is the
# translation quality model, "draft" the cheaper tier, about a tenth the cost.
OPENAI_FIDELITY_TIER = os.getenv("OPENAI_FIDELITY_TIER", "quality")
OPENAI_BATCH_POLL_SECONDS = int(os.getenv("OPENAI_BATCH_POLL_SECONDS", "60"))

# A step with no seat of its own falls back to a model, which may itself run on a plan here.
CELERY_TASK_ROUTES = {
    **step_task_routes(
        {
            "quality": OPENAI_TRANSLATION_QUALITY_MODEL,
            "draft": OPENAI_TRANSLATION_DRAFT_MODEL,
            "primary": OPENAI_ALIGNMENT_PRIMARY_MODEL,
            "escalation": OPENAI_ALIGNMENT_ESCALATION_MODEL,
            "metadata": OPENAI_METADATA_MODEL,
        },
        plans=AI_PLANS,
    ),
    **plan_task_routes(
        ADAPTATION_GENERATOR or OPENAI_TRANSLATION_QUALITY_MODEL,
        DIFFICULTY_JUDGES or OPENAI_TRANSLATION_DRAFT_MODEL,
        FIDELITY_AUDITORS
        or (
            OPENAI_TRANSLATION_QUALITY_MODEL
            if OPENAI_FIDELITY_TIER == "quality"
            else OPENAI_TRANSLATION_DRAFT_MODEL
        ),
        GLOSS_WRITER or OPENAI_TRANSLATION_QUALITY_MODEL,
        plans=AI_PLANS,
    ),
    **text_task_routes(TEXT_QUEUE),
    "almonium_studio.catalog.tasks.align_edition_sentences": {"queue": SENTENCE_ALIGNMENT_QUEUE},
    # queued only where a plan serves the model (sentence_adjudication.queue_after)
    "almonium_studio.catalog.tasks.adjudicate_sentence_alignment": {"queue": PLAN_QUEUE},
    "almonium_studio.catalog.tasks.adjudicate_joined_alignment": {"queue": PLAN_QUEUE},
    # a request from outside the processor is for whichever worker takes the questions
    "almonium_studio.catalog.tasks.answer_outside_request": {"queue": ASK_QUEUE},
    # queued only where a plan serves the model (source_check.applies)
    "almonium_studio.catalog.tasks.check_source_text": {"queue": PLAN_QUEUE},
    "almonium_studio.catalog.tasks.cross_check_text": {"queue": PLAN_QUEUE},
    "almonium_studio.catalog.tasks.generate_book_summary": {"queue": PLAN_QUEUE},
    "almonium_studio.catalog.tasks.write_book_pitch": {"queue": PLAN_QUEUE},
    "almonium_studio.catalog.tasks.introduce_author": {"queue": PLAN_QUEUE},
    "almonium_studio.catalog.tasks.describe_book_subjects": {"queue": PLAN_QUEUE},
    # queued only where the cover judge's plan is signed in (covers.judge_here)
    "almonium_studio.catalog.tasks.choose_work_cover": {"queue": PLAN_QUEUE},
}

# The Claude Code CLI on the owner's subscription, for output-heavy generation
# run from the owner's machine. Never set on a deployed worker: the CLI needs a
# login that exists only where the owner is signed in.
CLAUDE_CODE_BINARY = os.getenv("CLAUDE_CODE_BINARY", "claude")
CLAUDE_CODE_MODEL = current(os.getenv("CLAUDE_CODE_MODEL", "opus"))
CLAUDE_CODE_TIMEOUT_SECONDS = float(os.getenv("CLAUDE_CODE_TIMEOUT_SECONDS", "1800"))
CLAUDE_CODE_WORKERS = int(os.getenv("CLAUDE_CODE_WORKERS", "4"))
# The Codex CLI on the owner's ChatGPT plan, for the same owner-machine jobs. Name the binary
# explicitly when an old one is first on the path: 0.114 cannot refresh the login.
# Who looks at a work's cover candidates (extras/covers.py): a seat that can be shown images,
# so a claude-code one. Asked when a public edition is published, and by choose_covers.
COVER_JUDGE = env_seats("COVER_JUDGE", "claude-code:sonnet:low")

CODEX_BINARY = os.getenv("CODEX_BINARY", "codex")
CODEX_TIMEOUT_SECONDS = float(os.getenv("CODEX_TIMEOUT_SECONDS", "1800"))
CODEX_WORKERS = int(os.getenv("CODEX_WORKERS", "4"))
# The Antigravity CLI on the owner's Google AI plan (AI_PLANS names it "antigravity"), which
# serves the Gemini models. One login a machine user, kept in the system keyring.
ANTIGRAVITY_BINARY = os.getenv("ANTIGRAVITY_BINARY", os.path.expanduser("~/.local/bin/agy"))
ANTIGRAVITY_TIMEOUT_SECONDS = float(os.getenv("ANTIGRAVITY_TIMEOUT_SECONDS", "1800"))
# Who translates on the "antigravity" tier. Neon and Carbon at medium effort led Opus, Sol and
# Astra for both outside judges on Dracula and Der Prozess (21 November 2026); Neon costs less
# of the plan. A whole book by it is a trial until its editors have read one.
ANTIGRAVITY_TRANSLATION_MODEL = current(os.getenv("ANTIGRAVITY_TRANSLATION_MODEL", "neon"))
ANTIGRAVITY_WORKERS = int(os.getenv("ANTIGRAVITY_WORKERS", "4"))
# The plan accounts whose meters are read, as the directories that hold their logins: the
# CODEX_HOME (~/.codex by default) and CLAUDE_CONFIG_DIR (~/.claude) of the workers that work
# on them, separated by commas. Empty is the one account the process itself would use. A
# worker uses the one account of each plan its own environment names.
CODEX_HOMES = [home.strip() for home in os.getenv("CODEX_HOMES", "").split(",") if home.strip()]

# The factory: the host's timer starts the next wanted book while the plan accounts have room
# (productions/factory.py). Off unless this host makes the books; the dashboard then starts it.
FACTORY_ENABLED = env_bool("FACTORY_ENABLED", False)
# Only the authoritative catalogue buys book summaries, never the laptop's replica.
BOOK_SUMMARIES_AUTO = env_bool("BOOK_SUMMARIES_AUTO", False)
# A pitch for every public work (extras/book_pitches.py): the line and the paragraph that make
# a reader want the book. Written where the summaries are, unless this says otherwise. The
# writer is a seat as the gateway writes one, the summaries' when empty. A checker is another
# model than the writer and searches the web for every claim (":search"); the first in this
# list whose plan answers is asked, so a used-up Codex week does not stop the pitches.
BOOK_PITCHES_AUTO = env_bool("BOOK_PITCHES_AUTO", BOOK_SUMMARIES_AUTO)
# The two models asked for a work's year of first publication when the catalogue has none
# (productions/publication_year.py); empty for Claude Code's model and GPT.
PUBLICATION_YEAR_SEATS = [seat(one) for one in env_list("PUBLICATION_YEAR_SEATS")]
BOOK_PITCH_WRITER = env_seats("BOOK_PITCH_WRITER")
BOOK_PITCH_CHECKERS = [
    seat(one)
    for one in env_list(
        "BOOK_PITCH_CHECKERS", "codex:astra:medium:search,claude-code:sonnet:medium:search"
    )
]
# What every public work is about, in the codes of the Thema subject list
# (extras/book_subjects.py). The quarter-hour pass asks where the summaries are written,
# unless this says otherwise; a work named to `describe_books` is asked about wherever the
# list is loaded. The writer is a seat as the gateway writes one, Claude Code's model when
# empty; the checkers are the pitches'.
BOOK_SUBJECTS_AUTO = env_bool("BOOK_SUBJECTS_AUTO", BOOK_SUMMARIES_AUTO)
BOOK_SUBJECTS_WRITER = env_seats("BOOK_SUBJECTS_WRITER")
# Book sentences as dictionary examples (dictionary/book_examples.py): whether the 15-minute pass
# asks, by itself, which meaning the new sentences show. Only where the one library lives:
# the laptop runs the same pass over a stale copy and must not pay for it.
BOOK_EXAMPLES_AUTO = env_bool("BOOK_EXAMPLES_AUTO", False)
# who is asked, all at the same time: every one whose plan did not refuse in the last half hour
BOOK_EXAMPLES_SEATS = [
    seat(one) for one in env_list("BOOK_EXAMPLES_SEATS", "codex:sol:low,claude-code:sonnet:low")
]
# The dictionary's state as lexicon/lexicon_status.py writes it, shown on the Operations
# page's Entries tab.
LEXICON_STATUS_FILE = os.getenv("LEXICON_STATUS_FILE", "")
# The checkout of this repository whose entry writers the host runs (lexicon/, started by
# dictionary/lexicon_writers.py). The scripts lived in the backend repository until 4 December 2026.
LEXICON_CHECKOUT_DIR = os.getenv("LEXICON_CHECKOUT_DIR", str(BASE_DIR))
# Optional ElevenLabs key for reading its monthly TTS character meter on the dashboard;
# when empty, plan_meter checks <LEXICON_CHECKOUT_DIR>/.env on the owner's host.
ELEVENLABS_API_KEY = os.getenv("ELEVENLABS_API_KEY", "")
# books under way at once, from download to promotion
FACTORY_MAX_PRODUCTIONS = int(os.getenv("FACTORY_MAX_PRODUCTIONS", "2"))
# A source of more words than this gets no production from anything that runs by itself; the
# owner starts it by hand, with the long-book tick (productions/long_books.py).
LONG_BOOK_WORDS = int(os.getenv("LONG_BOOK_WORDS", "120000"))
# The share of each plan's week the factory leaves untouched before it starts another book.
# Off (0) since 25 December 2026: the owner keeps room for his own work by hand, by pausing an
# account on the dashboard, and no job holds back by itself. It was 15, and the summaries
# obeyed it too. The factory still reads it, should it be set.
FACTORY_RESERVE_PERCENT = int(os.getenv("FACTORY_RESERVE_PERCENT", "0"))
# the levels made of a book wanted in its own language, and of a book a reader opened as it
# arrived; empty makes none: such a want stops at the shelf, and opened books are left alone
FACTORY_LEVELS = [
    level.strip().upper()
    for level in os.getenv("FACTORY_LEVELS", "B2,B1").split(",")
    if level.strip()
]
# Sync between environments (publishing/sync.py, docs/SYNC.md): the promotion targets this one
# keeps its published library in step with. Empty: no sync. A laptop pulls from its peers and
# pushes to them (SYNC_PUSH), since nothing can reach it; a deployed environment only pulls,
# and its peers pull from it.
SYNC_PEERS = [name.strip() for name in os.getenv("SYNC_PEERS", "").split(",") if name.strip()]
SYNC_PUSH = env_bool("SYNC_PUSH", False)
# the side every book is made on (the laptop): a peer's copy never replaces or removes an
# edition here, so an older copy cannot come back over a newer one (docs/SYNC.md)
SYNC_SOURCE = env_bool("SYNC_SOURCE", False)
# editions carried per peer per pass, so a first meeting is spread over several passes
SYNC_MAX_TRANSFERS = int(os.getenv("SYNC_MAX_TRANSFERS", "10"))
# how long a removal waits before it reaches the other environments' copies
SYNC_REMOVAL_HOLD_HOURS = int(os.getenv("SYNC_REMOVAL_HOLD_HOURS", "24"))
# the promotion target the finished editions are published to; empty stops at the verdict
FACTORY_PROMOTE_TO = os.getenv("FACTORY_PROMOTE_TO", "")
# whether the factory starts books from Almonium's wanted queue; off where only the books
# readers opened are made (production's own factory, on a small plan)
FACTORY_WANTED_QUEUE = env_bool("FACTORY_WANTED_QUEUE", True)
# the promotion targets whose readers' opened books (fetched live, not rated yet) this host
# pulls, rates and promotes back, asked in this order; empty means the one the finished
# editions go to
FACTORY_LIVE_FROM = [
    name.strip()
    for name in (os.getenv("FACTORY_LIVE_FROM", "") or FACTORY_PROMOTE_TO).split(",")
    if name.strip()
]
CLAUDE_CONFIG_DIRS = [
    path.strip() for path in os.getenv("CLAUDE_CONFIG_DIRS", "").split(",") if path.strip()
]

SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = env_bool("SECURE_SSL_REDIRECT", not DEBUG)
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
SECURE_HSTS_SECONDS = 0 if DEBUG else 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = not DEBUG
SECURE_HSTS_PRELOAD = not DEBUG
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"
