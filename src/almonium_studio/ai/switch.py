"""Plan or API: the one switch that says how a kind of job's calls are paid.

Every model can be paid for two ways. A plan is a subscription the owner pays by the month:
its calls draw on a weekly allowance and come to three to six percent of the model's list
price. An API key is paid by the call at the list price and has no allowance to run out. The
same CLI makes the call either way (Codex with ``CODEX_API_KEY``, Claude Code with
``ANTHROPIC_API_KEY``), so the model, the prompt, the answer's shape and everything that is
kept of a call are the same; only the account that pays differs. A key is an account the
owner adds on the dashboard with a month's budget (``spending/api_keys.py``).

The switch has two positions, ``plan`` and ``api``, and three levels: everything, a group of
jobs, one kind of job. The narrowest level that is set decides, and a level that is not set
leaves the choice to the one above it; with nothing set a job is on its plan. The positions
are rows of ``PlanOrApi``, set on the dashboard or with ``manage.py plan_or_api``, and read
afresh at every call (``gateway.accounts_for``): a flip needs no release and takes hold at
the next call, of work under way too.

    plan   the accounts as they stand: the plan's, and a key only after them
    api    the keys alone

A job set to the API whose provider has no key open (none added, the month's budget spent, or
the key refused) goes on as on ``plan`` and is not left waiting: ``keys_missing`` says so on
the dashboard, and ``plan_meter --record`` logs it as an error at every reading. Google's
models have no key here, so their jobs stay on the plan whatever the switch says.

Nothing that is kept follows the switch. A stored answer is filed under its seat, and a
seat's provider is the CLI (``codex``, ``claude-code``), which the switch never changes: an
answer bought on a plan is found again on a key and the other way round, a book under way is
the same book, and the ledger row is the same row with another account in ``plan_account``.
Until 27 December 2026 the only other way to the same model was OpenAI's API called
directly (``openai:<model>``), which nine small jobs survived and the rest did not: the
judges' and auditors' answers were filed under the provider, books in flight failed with
"configuration changed", and the dictionary's questions were refused.
"""

from __future__ import annotations

from dataclasses import dataclass

PLAN = "plan"
API = "api"
POSITIONS = (PLAN, API)
EVERYTHING = "everything"
GROUP = "group:"


@dataclass(frozen=True)
class Job:
    """A kind of job: the name its calls give (the ledger's purpose where it has one of its
    own), what the dashboard calls it, and its group."""

    key: str
    label: str
    group: str


GROUPS = {
    "live": "Learner requests",
    "levels": "Levels",
    "translations": "Translations",
    "books": "About a book",
    "sources": "A book's text and facts",
    "dictionary": "Dictionary",
}

JOBS = (
    Job("daily_read", "Daily Read", "live"),
    Job("fluency_prompts", "Fluency exercises", "live"),
    Job("fluency_feedback", "Fluency feedback", "live"),
    Job("almo_chat", "Chat with Almo", "live"),
    Job("sense_comparison", "Compare meanings", "live"),
    Job("discover_resolution", "Meanings in Discover and Reader", "live"),
    # levels
    Job("level_adaptation", "Writing a level", "levels"),
    Job("chapter-analysis", "Reading a chapter's level", "levels"),
    Job("adaptation_fidelity", "Checking a level against its original", "levels"),
    Job("variety_rewrite", "Rewriting a level in the book's English", "levels"),
    Job("modernisation_advice", "Advice on old spelling", "levels"),
    Job("contextual_glosses", "Marginal notes", "levels"),
    # translations
    Job("literary_translation", "Translating a book", "translations"),
    Job("translation_review", "Editing a translation", "translations"),
    Job("translation_cefr", "Reading a translation's level", "translations"),
    Job("translated_metadata", "Translated title page and chapter summaries", "translations"),
    Job("accepted_title", "The title a book is known by", "translations"),
    Job("reader_translation", "Translated cast and notes", "translations"),
    # about a book
    Job("book_summary", "Book and chapter summaries", "books"),
    Job("book_pitch", "Book pitch", "books"),
    Job("author_profile", "Author introduction", "books"),
    Job("book_pitch_check", "Checking a pitch", "books"),
    Job("book_subjects", "Subject tags", "books"),
    Job("book_subjects_check", "Checking subject tags", "books"),
    Job("character_cast", "Cast of characters", "books"),
    Job("cover_choice", "Choosing a cover", "books"),
    Job("cover_check", "Checking a cover", "books"),
    Job("cover_queries", "Searching for a cover", "books"),
    # a book's text and facts
    Job("import_metadata", "Metadata at import", "sources"),
    Job("original_variety", "Which English a book is in", "sources"),
    Job("publication_year", "Year of first publication", "sources"),
    Job("source_check", "Where the author's text starts and ends", "sources"),
    Job("only_chapter", "Which one chapter a reader is given first", "sources"),
    Job("cross_check", "Comparing with other copies", "sources"),
    Job("sentence_adjudication", "Sentence pairs the aligner left open", "sources"),
    Job("alignment_adjudication", "Paragraph pairs the aligner left open", "sources"),
    Job("sentence_alignment", "Sentence pairs on request", "sources"),
    # dictionary
    Job("lexicon_entry", "Writing an entry", "dictionary"),
    Job("lexicon_classification", "Topics and conversation functions", "dictionary"),
    Job("lexicon_review", "Checking an entry", "dictionary"),
    Job("lexicon_settle", "Settling a disputed entry", "dictionary"),
    Job("lexicon_syllables", "Syllables", "dictionary"),
    Job("lexicon_translation", "Translations of senses", "dictionary"),
    Job("lexicon_translation_judge", "Checking translations of senses", "dictionary"),
    Job("lexicon_book_enrichment", "Entries for the words of our books", "dictionary"),
    Job("lexicon_book_recheck", "Words our books lack", "dictionary"),
    Job("book_examples", "Examples from books", "dictionary"),
    Job("book_senses", "Senses in a book's sentences", "dictionary"),
)
JOB = {job.key: job for job in JOBS}

# Who answers each provider's keys, as the dashboard and the log name them.
KEY_OF = {"codex": "OpenAI", "claude-code": "Anthropic"}


def group_of(job: str) -> str:
    """A job's group; a name the table does not hold is the dictionary's where it says so (a
    script of ``lexicon/`` names its own purpose), else none."""

    if job in JOB:
        return JOB[job].group
    return "dictionary" if job.startswith("lexicon") else ""


def label(scope: str) -> str:
    """A level as the dashboard names it."""

    if scope == EVERYTHING:
        return "Everything"
    if scope.startswith(GROUP):
        return GROUPS.get(scope.removeprefix(GROUP), scope)
    return JOB[scope].label if scope in JOB else scope


def scopes(job: str) -> tuple[str, ...]:
    """The levels that can decide for a job, the narrowest first."""

    group = group_of(job)
    return (job, f"{GROUP}{group}", EVERYTHING) if group else (job, EVERYTHING)


def _set() -> dict[str, str]:
    from almonium_studio.catalog.models import PlanOrApi

    return dict(PlanOrApi.objects.values_list("scope", "via"))


def decided(job: str, positions: dict[str, str] | None = None) -> tuple[str, str]:
    """How a job's calls are paid and the level that says so ("" when nothing is set)."""

    positions = _set() if positions is None else positions
    for scope in scopes(job):
        if scope in positions:
            return positions[scope], scope
    return PLAN, ""


def via(job: str) -> str:
    """How a job's calls are paid now: ``plan`` or ``api``."""

    return decided(job)[0]


def set_position(scope: str, position: str | None) -> None:
    """Set a level's position, or with None leave the choice to the level above it."""

    from almonium_studio.catalog.models import PlanOrApi

    scope = scope.strip()
    if not scope or (scope.startswith(GROUP) and scope.removeprefix(GROUP) not in GROUPS):
        raise ValueError(f"The switch has no level called {scope!r}.")
    if position is None:
        PlanOrApi.objects.filter(scope=scope).delete()
        return
    if position not in POSITIONS:
        raise ValueError(f"The switch is {' or '.join(POSITIONS)}, not {position!r}.")
    PlanOrApi.objects.update_or_create(scope=scope, defaults={"via": position})


def keys_missing(positions: dict[str, str] | None = None) -> list[str]:
    """What to say where something is set to the API and a provider has no key open.

    The calls of such a job go on as on ``plan``; nothing waits. Empty when nothing is set
    to the API or every provider that takes a key has one open.
    """

    from almonium_studio.ai import gateway

    positions = _set() if positions is None else positions
    if API not in positions.values():
        return []
    return [
        f"The switch sends work to the API and no {name} key is open: its "
        f"{'GPT' if provider == 'codex' else 'Claude'} calls go on the plan. Add a key on the "
        "dashboard (Plans, Add an API key), resume it, or raise its month's budget."
        for provider, name in KEY_OF.items()
        if not gateway.open_keys(provider)
    ]


def levels() -> dict:
    """Every level of the switch as the dashboard shows it: its own position where one is
    set, and how its calls are paid as things stand."""

    positions = _set()

    def level(scope: str, label: str) -> dict:
        return {"scope": scope, "label": label, "own": positions.get(scope, "")}

    groups = []
    for key, label in GROUPS.items():
        jobs = []
        for job in JOBS:
            if job.group != key:
                continue
            goes, by = decided(job.key, positions)
            jobs.append({**level(job.key, job.label), "goes": goes, "by": by})
        groups.append(
            {
                **level(f"{GROUP}{key}", label),
                "jobs": jobs,
                "on_api": sum(job["goes"] == API for job in jobs),
            }
        )
    known = set(JOB) | {EVERYTHING} | {f"{GROUP}{key}" for key in GROUPS}
    return {
        "everything": level(EVERYTHING, "Everything"),
        "groups": groups,
        # a level set by name for a job the table does not hold (a script's own purpose)
        "others": [
            {**level(scope, scope), "goes": position}
            for scope, position in sorted(positions.items())
            if scope not in known
        ],
        "on_api": sum(group["on_api"] for group in groups),
        "jobs": len(JOBS),
        "missing": keys_missing(positions),
    }
