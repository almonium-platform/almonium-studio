"""A book's adaptations and translations made from start to verdict with nobody reading them.

One production takes a source edition and the levels asked for, highest first, and carries each
through the steps a person used to start by hand: the source's levels, the probe, the book, the
judges' reading, the mending of chapters read above the target, the fidelity audit, the
corrections both auditors stand behind (written in, or the paragraph rewritten where one does
not fit the text), the audit again on what those changed, and a verdict. A level that passes
both gates is signed off and, if asked, promoted; a level that does not is held with the
reasons, and the levels below it are not attempted.

The languages asked for do not depend on the levels and are made beside them, on a track of
their own that moves on every tick the levels' track does: each is translated, read by the
two editors, corrected where both stand behind a correction, its paragraph rewritten
where no replacement could correct a serious finding both stand behind (and read again), and
signed off unless such a finding is still left.

Nothing here decides quality. Each step asks the same gate a person's click would have met, and
the production only knows what to start next, how long to wait, and when to stop trying: a
failed step is started once more, a chapter is mended once by paragraph, once whole (where it
fits one call) and then by paragraph in up to three more rounds, corrections are applied and
re-read twice at most, and a step nobody finishes in three hours holds the book instead of
waiting for ever.

Before any of it, Almonium is asked whether the work may be prepared at all: editions are
made in Ukraine and hosted in Germany, and a work under copyright in either holds every
target before anything is spent. An unknown verdict, or a check that could not be made, goes
ahead with the reason logged; Almonium checks the publication itself again.

The production is a run on the source edition that a short task moves forward
(``tasks.produce_edition``, a tick) each time the clock sends one (``clock.py``, every
``TICK_SECONDS``): it holds no worker while the long jobs it started run on theirs, and it
picks up where it was after a restart.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Iterable
from contextlib import contextmanager
from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, OperationalError, transaction
from django.db.models import Max, Q
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from almonium_studio.ai.cli_calls import AllowanceUsedUp, NetworkDown
from almonium_studio.ai.second_writer import UNWRITTEN
from almonium_studio.catalog import book_worth
from almonium_studio.catalog.models import (
    AIRun,
    BookPause,
    Edition,
    PipelineRun,
    ProductionTick,
    QAWarning,
    TextQualityFinding,
)
from almonium_studio.jobs import causes, outbox
from almonium_studio.jobs.causes import Cause, StillRunning, causes_of
from almonium_studio.jobs.heartbeat import pulse
from almonium_studio.levels.fidelity_audit import backed
from almonium_studio.productions import long_books
from almonium_studio.productions.only_started import NOT_STARTED, begun, only_started, writing_begun

logger = logging.getLogger(__name__)

VERSION = "production-v1"
TICK_SECONDS = 30
# How long a step may go without a sign of work on it before the book is held. It was the
# time a step may take, start to end ("a whole book is written in about half an hour and
# audited in a quarter"): the editors' reading of The Golem was held at three hours on
# 30 November 2026 while they were reading, and a held translation is asked about again a
# day later. Since 24 December 2026 a step that is still being worked on is waited for.
STEP_TIMEOUT = timedelta(hours=3)
# However busy it looks, a step is not waited for longer than this: a job that keeps saying
# it lives and finishes nothing is stuck.
STEP_LONGEST = timedelta(hours=24)
# A step whose job waits in the queue for a worker gets this long instead: with thirty books
# under way the workers are the bottleneck, not the step (16 November 2026).
QUEUED_TIMEOUT = timedelta(hours=12)
# How long a book waits after a plan refused one of its jobs before the job is started again.
REFUSAL_RETRY = timedelta(minutes=30)
# ... and at least this long when it was a plan that refused: after it, as soon as it answers.
PLAN_REFUSAL_REST = timedelta(minutes=1)
# What a refused job's error names (``jobs/causes.py`` knows the words). The owner's monthly
# cap on a provider (spending/budgets.py) holds like a plan's wall.
REFUSALS = causes.REFUSALS
# How often one thing is started before the book is held: the first time and once more.
STARTS = 2
# How often a step that broke (raised an error of its own) is run again before the book is
# held, counted in a row: a step that answers once has nothing counted against it any more.
BROKEN = STARTS + 1
# How often in a row a step is run again when the database refused it: ten minutes of ticks.
# Two jobs that change the same rows make one of them fail, and three such moments held Les
# Trois Mousquetaires for a person on 25 December 2026.
DATABASE_TRIES = 20
# What such a hold says to a person. Its cause is ``Cause.BROKEN``, one of the holds a person's
# "start held" takes up again.
BROKEN_HOLD = "kept breaking"
# What a step that broke and is run again says in the log, last; ``_started`` finds the reason
# a step did not finish by it.
TRYING_AGAIN = "; trying again"
# How often one thing is started again after its worker stopped under it, before the book is
# held. A worker that is killed, by a release or by the host, says nothing about the book, so
# these starts are counted apart from STARTS: on 24 December 2026 twelve releases in ninety
# minutes used up both starts of the reading of Os Maias. Ten is far more than any day of
# releases cuts one job off, and still an end for a job that kills its own worker.
INTERRUPTIONS = 10
# What the error of a job that ended because its worker stopped names: it was closed by the
# janitor, or taken up again while the dead worker's reading of a chapter still counted as
# running.
INTERRUPTED = frozenset({Cause.LEFT_BEHIND, Cause.BUSY})
# How often corrections are applied and the changed chapters audited again. Each round
# costs a re-read of the chapters the corrections touched, and the auditors usually find
# something new there: The Sign of Four's B1 was held with two agreed, placeable corrections
# left after two rounds. A round that applies nothing ends it earlier.
SETTLE_ROUNDS = 5
# How many more times the cited paragraphs of a chapter still above the target are rewritten,
# after the first round and, where the chapter fits one call, after its rewrite whole.
# Hemsöborna's B1 brought one more long chapter down with each of its two rounds; five of the
# six long chapters of La Dame aux camélias came down in theirs, while its six short ones,
# which had the first round and the rewrite whole and no more, all stayed above. How many
# paragraphs the judges cite does not say whether another round will help: Hemsöborna's third
# chapter went from 12 cited to 18, and the next round brought it down.
MORE_ROUNDS = 3
# How long a tick's claim on its production holds without being renewed, and how often the
# tick renews it: a worker that dies leaves the production to the next tick after this long.
TICK_CLAIM = timedelta(minutes=5)
TICK_RENEW_SECONDS = 60
# A job nobody has touched for this long was left behind by a worker that died. It is not
# waited for: the step starts it again where it can, and other steps stop counting it.
STALL = timedelta(minutes=30)

ACTIVE = (PipelineRun.Status.QUEUED, PipelineRun.Status.RUNNING)
# how many translations the timer has checked at the same time, and how long after a stop that
# was not the book's fault one is asked again
CHECKS_AT_ONCE = 3
CHECK_RETRY = timedelta(days=1)
# a translation in one of these is written, and is either checked or has to be
CHECKED_STATUSES = (Edition.Status.REVIEW, Edition.Status.READY, Edition.Status.PUBLISHED)
FINISHED = (
    PipelineRun.Status.SUCCEEDED,
    PipelineRun.Status.FAILED,
    PipelineRun.Status.CANCELLED,
)


class ProductionBusy(Exception):
    """A tick holds the production at this moment; what was asked can be asked again."""


class Held(Exception):
    """The level cannot go further without a person; the reasons say why.

    The reasons are sentences for a person. ``causes`` names the circumstances behind the
    hold (``jobs/causes.py``), and is empty when the hold is a verdict on the book: what
    starts the book again reads the causes and never the sentences.
    """

    def __init__(self, *reasons: str, causes: Iterable[Cause] = ()) -> None:
        super().__init__("; ".join(reasons))
        self.reasons = [reason for reason in reasons if reason]
        self.causes = frozenset(causes)


def queue_production(
    source_id,
    levels: list[str],
    *,
    languages: list[str] | None = None,
    register: str = "",
    sign_off: bool = True,
    promote_to: str = "",
    publish: bool = False,
    carried: dict | None = None,
    origin: str = "",
    editions: dict | None = None,
    long_book: bool = False,
    sample: bool = False,
) -> PipelineRun:
    """Start a production from a source edition, or return the one under way.

    ``levels`` are the adaptations to make and ``languages`` the translations, in the
    ``register`` named or the first one the catalogue knows. ``carried`` is the state of a
    held production of the same source: what it already rewrote, repaired and settled is
    not paid for again. ``origin`` says who started it when that is not a person or a
    want (``"live"``: a book a reader opened as it arrived). ``editions`` names the edition
    of a level or a language that is written already. The source is only read, whatever is
    made from it, so a reading copy of it will do. ``long_book`` is the owner's yes for a
    source over ``LONG_BOOK_WORDS``, which is otherwise refused (``productions/long_books.py``).
    A book the owner marked "no more spending" is refused whoever asks
    (``catalog/book_worth.py``). With ``sample`` each level is made as the first chapter of
    the story alone (``levels/samples.py``); translations are not made that way.
    """

    from almonium_studio.difficulty.chapter_projections import LEVELS
    from almonium_studio.levels import samples
    from almonium_studio.levels.adaptation_floor import PROBE_LEVELS
    from almonium_studio.productions.tasks import produce_edition

    if any(level not in PROBE_LEVELS for level in levels):
        raise ValueError(f"Choose the levels to produce from {', '.join(PROBE_LEVELS)}.")
    levels = sorted(dict.fromkeys(levels), key=LEVELS.index, reverse=True)
    languages = list(
        dict.fromkeys(code.strip().lower() for code in languages or [] if code.strip())
    )
    if not levels and not languages:
        raise ValueError("Name at least one level or one language to produce.")
    if sample and languages:
        raise ValueError("Only a level is made as a first chapter; a translation is made whole.")
    register = register or Edition.LiteraryRegister.values[0]
    if register not in Edition.LiteraryRegister.values:
        raise ValueError(f"Unknown register: {register}")
    with transaction.atomic():
        source = (
            Edition.objects.select_for_update(no_key=True).select_related("work").get(pk=source_id)
        )
        if source.edition_type == Edition.EditionType.ADAPTATION:
            raise ValueError("Produce from the original edition, not from an adaptation.")
        if source.language in languages:
            raise ValueError("A translation is into another language than the source's.")
        active = source.pipeline_runs.filter(processor_version=VERSION, status__in=ACTIVE).first()
        if active is not None:
            return active
        if carried is None and not long_book and long_books.is_long(source):
            raise ValueError(long_books.refusal(source))
        if carried is None and book_worth.held(source):
            raise ValueError(book_worth.refusal(source))
        if carried is None and sample and (refused := samples.refusal(source)):
            raise ValueError(refused)
        if carried is None and only_started():
            raise ValueError(
                "Only work already started is being finished (the dashboard's setting); "
                "no new production is started until it is turned off."
            )
        run = PipelineRun.objects.create(
            edition=source,
            stage=PipelineRun.Stage.ADAPT,
            processor_version=VERSION,
            input_hash="",
            idempotency_key=f"{source.id}:production:{uuid.uuid4().hex}",
            summary={
                "levels": levels,
                "languages": languages,
                "register": register,
                "tracks": _fresh_tracks(levels, languages),
                "sign_off": sign_off,
                "promote_to": promote_to,
                "publish": publish,
                "sample": sample,
                "origin": origin,
                "editions": dict(editions or {}),
                "starts": {},
                # how often a held production of this book was started again
                "resumed": int((carried or {}).get("resumed", 0)) + (carried is not None),
                "mended": dict((carried or {}).get("mended") or {}),
                "repaired": dict((carried or {}).get("repaired") or {}),
                "polished": dict((carried or {}).get("polished") or {}),
                "settled": dict((carried or {}).get("settled") or {}),
                # the parts the owner left out stay left out (``leave_out``)
                "left_out": dict((carried or {}).get("left_out") or {}),
                "outcomes": {},
                "log": [],
            },
        )
        outbox.enqueue(produce_edition, str(run.id))
    return run


def check_translation(edition_id) -> PipelineRun | None:
    """Send a written translation through its editors and corrections, whoever ordered it.

    There are several ways to write one (a production, the product's order, the edition's
    page, a command), and this is where they meet. ``None`` where there is nothing to do: the
    translation has passed, a production has it already, or its source's production is under
    way, in which case the next pass of ``check_translations`` takes it.
    """

    from almonium_studio.publishing.reader_copy import needs_working_copy
    from almonium_studio.translations.translation_gate import (
        last_reading,
        serious_open,
        translation_blocker,
    )

    edition = Edition.objects.select_related("source_edition").get(pk=edition_id)
    source = edition.source_edition
    if source is None or not edition.blocks.exists():
        return None
    if edition.status not in CHECKED_STATUSES:
        return None
    if edition.status != Edition.Status.REVIEW and not translation_blocker(edition):
        return None
    if needs_working_copy(edition):
        return None
    productions = source.pipeline_runs.filter(processor_version=VERSION)
    if productions.filter(status__in=ACTIVE).exists():
        return None
    tried = productions.filter(**{f"summary__editions__{edition.language}": str(edition.pk)})
    # A production answers for what it had before it. The whole translation read again is new
    # to it, and so is a serious finding made since: a paragraph that was changed is read by
    # itself, and what the editors say of it names no new reading of the book.
    reading = last_reading(edition)
    said = [finding.created_at for finding in serious_open(edition)]
    if reading is not None:
        said.append(reading.created_at)
    if said:
        tried = tried.filter(finished_at__gte=max(said))
    if any(_answered(run, edition.language) for run in tried):
        return None
    # what is written is work already started, so it is finished while nothing new is begun
    return queue_production(
        source.pk,
        [],
        languages=[edition.language],
        register=edition.literary_register,
        carried={},
        origin="translation",
        editions={edition.language: str(edition.pk)},
    )


def _answered(run: PipelineRun, language: str) -> bool:
    """Whether this production already said what there is to say about its translation.

    One held for the book itself would be held again for the same price. One that a used-up
    plan or a dead worker stopped said nothing, so it is asked again, a day later.
    """

    outcome = (run.summary.get("outcomes") or {}).get(language) or {}
    # a step that kept breaking is taken up by a person's "start held" only: the timer would
    # run a fault in the code again every day
    said_nothing = CIRCUMSTANTIAL_HOLDS - {Cause.BROKEN}
    if outcome and not causes.known(outcome.get("causes")) & said_nothing:
        return True
    return run.finished_at is not None and run.finished_at > timezone.now() - CHECK_RETRY


def check_translations() -> list[PipelineRun]:
    """Look for translations that are written and have not passed, and check them.

    The timer's pass, so that nothing waits for somebody to press a button. What readers have
    already goes first, and only ``CHECKS_AT_ONCE`` are under way together: a reading is paid
    from the plans everything else uses. A published one with a serious finding that no
    production is putting right is logged as an error, which the monitoring sends out.

    Only where the library is kept. A host that takes its books from another Studio
    (``FACTORY_LIVE_FROM``: the owner's laptop) holds old copies of the same translations, and
    would pay for the same readings a second time.
    """

    if not settings.FACTORY_ENABLED or settings.FACTORY_LIVE_FROM:
        return []

    from almonium_studio.translations.translation_gate import SERIOUS
    from almonium_studio.translations.translation_review import REVIEW_VERSION

    read = set(
        PipelineRun.objects.filter(
            processor_version=REVIEW_VERSION, status=PipelineRun.Status.SUCCEEDED
        ).values_list("edition_id", flat=True)
    )
    serious = {
        edition
        for edition, evidence in TextQualityFinding.objects.filter(
            code=SERIOUS,
            status=TextQualityFinding.Status.OPEN,
            edition__edition_type=Edition.EditionType.MACHINE_TRANSLATION,
        ).values_list("edition_id", "evidence")
        if backed(evidence)
    }
    waiting = (
        Edition.objects.filter(
            edition_type=Edition.EditionType.MACHINE_TRANSLATION,
            source_edition__isnull=False,
            status__in=CHECKED_STATUSES,
            keep_unpublished=False,
            withdrawal_requested_at=None,
        )
        .filter(Q(status=Edition.Status.REVIEW) | ~Q(pk__in=read - serious))
        .select_related("source_edition")
        .order_by("created_at")
    )
    published = Edition.Status.PUBLISHED
    ours = PipelineRun.objects.filter(processor_version=VERSION, status__in=ACTIVE)
    room = CHECKS_AT_ONCE - ours.filter(summary__origin="translation").count()
    started = []
    for edition in sorted(
        waiting, key=lambda one: (one.status != published, one.pk not in serious)
    ):
        if len(started) >= room:
            break
        if run := check_translation(edition.pk):
            started.append(run)
    under_way = set(ours.values_list("edition_id", flat=True))
    stuck = [
        edition.slug
        for edition in waiting
        if edition.status == published
        and edition.pk in serious
        and edition.source_edition_id not in under_way
        and room > len(started)
    ]
    if stuck:
        logger.error(
            "Published with a serious finding both editors stand behind: %s", ", ".join(stuck)
        )
    return started


# What holds a book without saying anything about the book: a step that broke too often, a
# plan whose allowance ran out, a worker that died under it. These are started again.
# ``TIMED_OUT`` is a step that outlasted STEP_TIMEOUT: a slow job, not a verdict on the book;
# what it made in the meantime is adopted when the production is started again.
CIRCUMSTANTIAL_HOLDS = frozenset(
    {
        Cause.RESTARTED,
        Cause.BROKEN,
        Cause.ALLOWANCE,
        Cause.BUDGET,
        Cause.NETWORK,
        Cause.LEFT_BEHIND,
        Cause.TIMED_OUT,
    }
)
# A step that broke BROKEN times running is in the list: what it tripped on (a row another job
# was changing, a database that was away) is seldom the book, and a person's "start held"
# gives it its starts again. The timer does not: a fault in the code would be run for ever.
# The holds the meter's timer lifts by itself once a provider answers again.
PROVIDER_HOLDS = frozenset(causes.REFUSALS)
# The hold of a production whose own worker stopped: the janitor closed it. The same timer
# starts it again, up to INTERRUPTIONS times (``resumed`` in its state), and only one closed
# within RESUMED_WITHIN: the timer runs every quarter of an hour, so an older one was left by a
# person or from before this rule (five books from 3 December 2026), and starting those again
# would spend on work nobody ordered today.
INTERRUPTION_HOLDS = frozenset({Cause.LEFT_BEHIND})
RESUMED_WITHIN = timedelta(hours=12)
# The words a hold was known by before holds recorded their causes (25 December 2026). They
# are read in one place, for a production that was under way that day: a target it held
# before has no causes, and its next tick names them (``_name_earlier_holds``). Migration
# 0096 did the same for the productions that had finished. Both go once no production begun
# before that release is under way.
_EARLIER_WORDS = {
    Cause.RESTARTED: "was started",
    Cause.BROKEN: BROKEN_HOLD,
    Cause.ALLOWANCE: "Allowance used up",
    Cause.BUDGET: "Budget reached",
    Cause.NETWORK: "Network unreachable",
    Cause.LEFT_BEHIND: "Left behind",
    Cause.TIMED_OUT: "Nothing finished",
    Cause.CLAUDE_CLOSED: "every Claude account is paused",
    Cause.CODEX_CLOSED: "every Codex account is paused",
}


def held_for(run: PipelineRun) -> frozenset[Cause]:
    """The circumstances that hold a production, as it recorded them.

    One that came to its own end summed up the causes of its held targets (``_finish``). One
    that was closed as a job, by the janitor when its own worker stopped, has only the job's
    error, which names its cause like any job's.
    """

    state = run.summary or {}
    if "held_for" in state:
        return causes.known(state["held_for"])
    return causes_of(run.error)


def held(
    *,
    allowance_only: bool = False,
    interrupted_only: bool = False,
    older_than: timedelta = timedelta(minutes=30),
    not_held_for: Iterable[Cause] = (),
) -> list[PipelineRun]:
    """The newest production of each source that a circumstance holds and nothing has restarted.

    A hold records its causes (``held_for``). With ``allowance_only`` only the ones a plan's
    used-up allowance held, with ``interrupted_only`` only the ones left behind by a worker
    that stopped; ``older_than`` keeps a book from being started twice in one bad
    hour, and a hold with any cause of ``not_held_for`` is left for later. The sources
    whose newest production is finished well or under way are left alone, and so is a book
    the owner paused: it is started again when resumed.
    """

    if allowance_only:
        wanted = PROVIDER_HOLDS
    elif interrupted_only:
        wanted = INTERRUPTION_HOLDS
    else:
        wanted = CIRCUMSTANTIAL_HOLDS
    left_for_later = frozenset(not_held_for)
    cutoff = timezone.now() - older_than
    paused = paused_books()
    newest_by_source: dict = {}
    for run in PipelineRun.objects.filter(processor_version=VERSION).order_by("-created_at"):
        newest_by_source.setdefault(run.edition_id, run)
    waiting = []
    for run in newest_by_source.values():
        if run.status != PipelineRun.Status.FAILED or run.finished_at is None:
            continue
        why = held_for(run)
        if run.finished_at > cutoff or not why & wanted:
            continue
        if why & left_for_later:
            continue
        if interrupted_only and run.finished_at < timezone.now() - RESUMED_WITHIN:
            continue
        if run.edition_id in paused:
            continue
        waiting.append(run)
    return waiting


def requeue_held(
    *,
    allowance_only: bool = False,
    interrupted_only: bool = False,
    older_than: timedelta = timedelta(minutes=30),
    not_held_for: Iterable[Cause] = (),
):
    """Start again the productions that were held by circumstance, not by the book (``held``).

    With ``allowance_only`` only the ones a plan's used-up allowance held are started, which
    the meter's timer does once an account answers again. With ``interrupted_only`` only the
    ones left behind by a worker that stopped, which the same timer does without being asked;
    one started again that way INTERRUPTIONS times is left for a person, and said so in the
    log. Returns the runs.
    """

    started = []
    for run in held(
        allowance_only=allowance_only,
        interrupted_only=interrupted_only,
        older_than=older_than,
        not_held_for=not_held_for,
    ):
        state = run.summary
        if interrupted_only and int(state.get("resumed", 0)) >= INTERRUPTIONS:
            logger.error(
                "The production of %s was left behind and started again %s times; it is "
                "left for a person now.",
                run.edition.slug,
                state.get("resumed"),
            )
            continue
        # a translation that is written is named, as the production that checked it named it
        # (``check_translation``), so it is checked and not written again
        written = {
            language: edition
            for language, edition in (state.get("editions") or {}).items()
            if language in state.get("languages", [])
            and Edition.objects.filter(pk=edition, blocks__isnull=False).exists()
        }
        try:
            started.append(
                queue_production(
                    run.edition_id,
                    state.get("levels", []),
                    languages=state.get("languages", []),
                    register=state.get("register", ""),
                    sign_off=state.get("sign_off", True),
                    promote_to=state.get("promote_to", ""),
                    publish=state.get("publish", False),
                    sample=state.get("sample", False),
                    carried=state,
                    origin=state.get("origin", ""),
                    editions=written,
                )
            )
        except ValueError as refused:
            # One book that cannot be started is that book's matter. Until 24 December 2026
            # it stopped the pass: of thirteen books held by circumstance on production,
            # eight had a reading copy for a source, which was refused then, and the first of
            # them kept every book after it held, the timer's own restarts among them.
            logger.error(
                "The held production of %s could not be started again: %s",
                run.edition.slug,
                refused,
            )
    return started


def _fresh_tracks(levels: list[str], languages: list[str]) -> dict:
    """The two cursors a production walks: the levels down the ladder, and the languages."""

    now = timezone.now().isoformat()
    tracks = {}
    if levels:
        tracks["levels"] = {"targets": levels, "index": 0, "step": "source", "since": now}
    if languages:
        tracks["languages"] = {"targets": languages, "index": 0, "step": "translate", "since": now}
    return tracks


def _tracks(state: dict) -> dict:
    """The production's cursors; a run started with one cursor over both lists gets two."""

    if "tracks" not in state:
        tracks = _fresh_tracks(state["levels"], state.get("languages", []))
        done = state.get("index", 0)
        for name, track in tracks.items():
            offset = 0 if name == "levels" else len(state["levels"])
            track["index"] = min(max(0, done - offset), len(track["targets"]))
            if track["index"] < len(track["targets"]) and done >= offset:
                track["step"] = state.get("step", track["step"])
                track["since"] = state.get("since", track["since"])
        state["tracks"] = tracks
    return state["tracks"]


def unfinished_outputs(state: dict) -> set[str]:
    """Editions already named by a production whose track still has work on them."""
    editions = state.get("editions") or {}
    if not editions:
        return set()
    return {
        editions[target]
        for track in _tracks(state).values()
        for target in track["targets"][track["index"] :]
        if target in editions
    }


def advance(run_id) -> bool:
    """Move a production as far as it can go without waiting; say whether it is finished."""

    with _one_tick(run_id) as ours:
        if not ours:
            # another worker is ticking this production now: a redelivered or doubled tick
            # would read the same state and start the same paid steps beside it
            return False
        if _stands_still(run_id):
            return False
        # a track that only waited is not asked again in the same call: its step would start
        # the same job once more, and count the start against the book
        moved = None
        for _ in range(2 * len(STEPS)):
            finished, moved = _advance_once(run_id, moved)
            if finished or not moved:
                return finished
    return False


def pause_book(edition_id, *, note: str = "") -> None:
    """Stop a book: its production starts nothing new until it is resumed."""

    BookPause.objects.update_or_create(edition_id=edition_id, defaults={"note": note[:200]})


def resume_book(edition_id) -> None:
    """Let a paused book go on; its next tick moves it from where it stood."""

    BookPause.objects.filter(edition_id=edition_id).delete()


def paused_books() -> set:
    return set(BookPause.objects.values_list("edition_id", flat=True))


def leave_out(
    source_id, targets: list[str], *, note: str = "Left out by the owner."
) -> PipelineRun:
    """Take levels or languages that have not begun off the production under way.

    The owner's no to a part of a book while the rest of it is made: Der Untertan (130,752
    words) was to have its B2 finished and no B1, and a production went on to every level it
    was started with. The track passes over a part left out when it comes to it ("NOT
    NEEDED"), and a held production started again leaves it out as well (``carried``).

    A part that has begun is refused: its text is being paid for, and what is begun is
    finished. Nothing is deleted and nothing is forbidden: a later production may name it.
    """

    run = PipelineRun.objects.filter(
        edition_id=source_id, processor_version=VERSION, status__in=ACTIVE
    ).first()
    if run is None:
        raise ValueError("No production of this book is under way.")
    with _one_tick(run.id) as ours:
        if not ours:
            # a tick reads the state and writes all of it back: a change beside it is lost
            raise ProductionBusy("The production is being moved right now.")
        run = PipelineRun.objects.select_related("edition__work").get(pk=run.id)
        if run.status in FINISHED:
            raise ValueError("The production has just finished.")
        state = run.summary
        tracks = _tracks(state)
        left = state.setdefault("left_out", {})
        for asked in targets:
            target = next(
                (made for made in _targets(state) if made.lower() == asked.strip().lower()), None
            )
            if target is None:
                raise ValueError(
                    f"This production does not make {asked}: it makes {', '.join(_targets(state))}."
                )
            name, track = next(
                (name, track) for name, track in tracks.items() if target in track["targets"]
            )
            place = track["targets"].index(target)
            if place < track["index"]:
                raise ValueError(f"{target} has its outcome already.")
            if target in left:
                continue
            started = (
                not _not_begun(run, state, name, target, track["step"])
                if place == track["index"]
                else begun(run, state, target, is_level=name == "levels")
            )
            if started:
                raise ValueError(
                    f"{target} has begun: what is begun is finished. Pause the book to stop it."
                )
            left[target] = note[:200]
            _log(state, target, "leave out", f"{note[:200]} It will not be started.")
        run.summary = state
        run.save(update_fields=["summary", "updated_at"])
    return run


def _stands_still(run_id) -> bool:
    """Whether the production's book is paused; while it is, a tick only marks the time.

    The tick goes on being called, so a resumed book needs nothing to start it again, and it
    saves the run, so the janitor does not take a paused production for an abandoned one.
    """

    run = PipelineRun.objects.get(pk=run_id)
    if run.status in FINISHED or not BookPause.objects.filter(edition_id=run.edition_id).exists():
        return False
    state = run.summary
    if "paused_at" not in state:
        state["paused_at"] = timezone.now().isoformat()
        _log(state, "book", "pause", "Paused; nothing new is started until it is resumed.")
    run.summary = state
    run.save(update_fields=["summary", "updated_at"])
    return True


def _resumed(state: dict) -> None:
    """Take the time a book stood paused off every step's clock, so none times out for it."""

    paused_at = state.pop("paused_at", None)
    if paused_at is None:
        return
    stood = timezone.now() - parse_datetime(paused_at)
    for track in _tracks(state).values():
        track["since"] = (parse_datetime(track["since"]) + stood).isoformat()
    minutes = int(stood.total_seconds() // 60)
    _log(state, "book", "pause", f"Resumed after {minutes} minute(s) paused.")


def _name_earlier_holds(state: dict) -> None:
    """Give the targets a production held before holds recorded causes their causes."""

    for outcome in (state.get("outcomes") or {}).values():
        if outcome.get("outcome") == "held" and "causes" not in outcome:
            said = " ".join(outcome.get("reasons") or [])
            outcome["causes"] = sorted(
                cause for cause, words in _EARLIER_WORDS.items() if words in said
            )


@contextmanager
def _one_tick(run_id):
    """Claim the production for the length of one tick; yields whether the claim is ours.

    The claim is a row that ends by itself (``ProductionTick``), renewed every minute while the
    tick works: a tick that mends a chapter runs for minutes. A worker that dies leaves its
    claim for ``TICK_CLAIM`` at most, and the next tick takes it over.
    """

    token = uuid.uuid4()
    if not _claim_tick(run_id, token):
        yield False
        return

    def renew():
        ProductionTick.objects.filter(run_id=run_id, token=token).update(
            expires_at=timezone.now() + TICK_CLAIM
        )

    try:
        with pulse(renew, every=TICK_RENEW_SECONDS):
            yield True
    finally:
        ProductionTick.objects.filter(run_id=run_id, token=token).delete()


def _claim_tick(run_id, token) -> bool:
    """Take the production's claim where nobody holds one that has not ended.

    Each statement stands alone, so it holds through a pooler that gives every statement
    another server connection: a claim that ended is taken over by one update, and where
    there is no row the first to write it has it.
    """

    until = timezone.now() + TICK_CLAIM
    if ProductionTick.objects.filter(run_id=run_id, expires_at__lte=timezone.now()).update(
        token=token, expires_at=until
    ):
        return True
    try:
        with transaction.atomic():
            ProductionTick.objects.create(run_id=run_id, token=token, expires_at=until)
    except IntegrityError:
        # someone holds it; a production that is gone is said to be gone, as before
        if not PipelineRun.objects.filter(pk=run_id).exists():
            raise PipelineRun.DoesNotExist(f"No production {run_id}.") from None
        return False
    return True


def _advance_once(run_id, only: set[str] | None = None) -> tuple[bool, set[str]]:
    """One step of each track (of the tracks named in ``only``, when given).

    Whether the production is finished, and the tracks that moved to another step.
    """

    run = PipelineRun.objects.select_related("edition__work").get(pk=run_id)
    if run.processor_version != VERSION:
        raise ValueError("Not a production run.")
    if run.status in FINISHED:
        return True, False
    state = run.summary
    _resumed(state)
    _name_earlier_holds(state)
    if run.status == PipelineRun.Status.QUEUED:
        run.status = PipelineRun.Status.RUNNING
        run.started_at = timezone.now()
        _read_meters(state, "started")
    if "rights" not in state and not _may_be_prepared(run, state):
        _finish(run, state)
        run.summary = state
        run.save()
        return True, set()
    moved = set()
    finishing = only_started()
    for name, track in list(_tracks(state).items()):
        if track["index"] >= len(track["targets"]) or (only is not None and name not in only):
            continue
        target = track["targets"][track["index"]]
        step = track["step"]
        if target in state.get("left_out", {}):
            # the owner's no to this part of the book (``leave_out``)
            _apply(state, track, target, step, ("skip", state["left_out"][target]))
            if step == "source" and track["index"] < len(track["targets"]):
                # the source's reading serves the level below as well, and is not made yet
                track["step"] = "source"
            moved.add(name)
            continue
        if finishing and _not_begun(run, state, name, target, step):
            _apply(state, track, target, step, ("unstarted",))
            moved.add(name)
            continue
        try:
            if waiting := _refusal(run, state, target, step):
                # the plan's wait is not the step's: its clock starts when the plan answers
                track["since"] = timezone.now().isoformat()
                move = ("wait", waiting)
                # A requested translation can proceed while a different language
                # waits for its editors. The levels still depend on the rung above.
                following = track["index"] + 1
                if target in state.get("languages", ()) and following < len(track["targets"]):
                    rest = track["targets"][following:]
                    track["targets"] = track["targets"][:following]
                    state["tracks"][f"languages:{rest[0]}"] = _fresh_tracks([], rest)["languages"]
            else:
                move = STEPS[step](run, state, target)
                # the step answered: what broke before is behind it (``BROKEN``)
                state["starts"].pop(f"error:{target}:{step}", None)
                state["starts"].pop(f"database:{target}:{step}", None)
            if move[0] == "wait" and not waiting:
                limit = QUEUED_TIMEOUT if _waits_for_a_worker(run, state, target) else STEP_TIMEOUT
                waited = timezone.now() - parse_datetime(track["since"])
                if waited > limit:
                    # looked up only once the step is over its time: one query a tick
                    worked = _last_work(run, state, target)
                    quiet = timezone.now() - worked if worked else waited
                    if waited > STEP_LONGEST:
                        raise Held(
                            f"Nothing finished '{step}' in {STEP_LONGEST}: {move[1]}",
                            causes={Cause.TIMED_OUT},
                        )
                    if quiet > limit:
                        raise Held(
                            f"Nothing finished '{step}' in {limit}: {move[1]}",
                            causes={Cause.TIMED_OUT},
                        )
        except Held as held:
            move = ("hold", held.reasons, held.causes)
        except (AllowanceUsedUp, NetworkDown) as error:
            # a call the step made itself was refused: the plan's wall, not the step's fault,
            # so it waits like a refused job, uncounted and with its clock stopped
            track["since"] = timezone.now().isoformat()
            state.setdefault("inline_refusals", {})[target] = {
                "at": timezone.now().isoformat(),
                "said": str(error)[:300],
            }
            again = _waits_again(str(error), timezone.now())
            move = ("wait", f"{str(error)[:300]} {again}.")
        except StillRunning as busy:
            # a piece the step asked for (a judge's reading of a chapter, its writing, its
            # audit) counts as running: another worker makes it, or one died making it and it
            # is free again within minutes. Nothing broke, so nothing is counted
            move = ("wait", f"{busy}{TRYING_AGAIN}")
        except OperationalError as error:
            # the database refused or was away for a moment (another job held the row)
            key = f"database:{target}:{step}"
            try:
                _started(state, key, DATABASE_TRIES)
                move = ("wait", f"The database did not answer{TRYING_AGAIN}")
            except Held:
                said = str(error).split("\n")[0][:300]
                move = ("hold", [f"'{step}' {BROKEN_HOLD}: {said}"], {Cause.BROKEN})
        except Exception as error:
            # A step that breaks is run again on the next call, BROKEN times; one that breaks
            # once more without having answered in between holds the book with what it said.
            # Until 24 December 2026 the breaks were counted over the whole production and
            # never taken back, so three unrelated ones, days apart in a step that runs once
            # per chapter, held the level, and nothing started it again.
            said = f"{type(error).__name__}: {str(error)[:300]}"
            try:
                _started(state, f"error:{target}:{step}", BROKEN)
                move = ("wait", f"{said}{TRYING_AGAIN}")
            except Held:
                move = ("hold", [f"'{step}' {BROKEN_HOLD}: {said}"], {Cause.BROKEN})
        _apply(state, track, target, step, move)
        if move[0] != "wait":
            moved.add(name)
    finished = all(track["index"] >= len(track["targets"]) for track in _tracks(state).values())
    if finished:
        _finish(run, state)
    run.summary = state
    run.save()
    return finished, moved


def _apply(state: dict, track: dict, target: str, step: str, move: tuple) -> None:
    """Move one track's cursor by what its step said."""

    kind = move[0]
    if kind == "wait":
        _log(state, target, step, move[1], repeat=False)
        return
    if kind == "goto":
        _log(state, target, step, move[2])
        track["step"] = move[1]
        track["since"] = timezone.now().isoformat()
        return
    if kind == "ready":
        state["outcomes"][target] = {"outcome": "ready", "note": move[1]}
        _log(state, target, step, f"READY: {move[1]}")
        following = track["index"] + 1
    elif kind == "unstarted":
        reason = (
            f"The {target} probe passed. Full adaptation deferred while finishing started work."
            if step == "write"
            else "Only work already started is being finished."
        )
        state["outcomes"][target] = {"outcome": NOT_STARTED, "reasons": [reason]}
        _log(state, target, step, f"NOT STARTED: {reason}")
        following = track["index"] + 1
    elif kind == "skip":
        state["outcomes"][target] = {"outcome": "not needed", "note": move[1]}
        _log(state, target, step, f"NOT NEEDED: {move[1]}")
        following = track["index"] + 1
    elif kind == "dropped":
        # a verdict, not a failure: the book does not come down to this level, and the levels
        # below it are further still
        state["outcomes"][target] = {"outcome": "not reached", "reasons": [move[1]]}
        _log(state, target, step, f"NOT REACHED: {move[1]}")
        following = track["index"] + 1
        if target in state["levels"]:
            for below in track["targets"][track["index"] + 1 :]:
                state["outcomes"][below] = {
                    "outcome": "not reached",
                    "reasons": [f"{target}, the level above, was not reached."],
                }
            following = len(track["targets"])
    else:
        reasons = move[1]
        state["outcomes"][target] = {
            "outcome": "held",
            "reasons": reasons,
            "causes": sorted(move[2]),
        }
        _log(state, target, step, "HELD: " + "; ".join(reasons))
        following = track["index"] + 1
        if target in state["levels"]:
            # the ladder is descended a rung at a time; the translations do not hang on it
            for skipped in track["targets"][track["index"] + 1 :]:
                state["outcomes"][skipped] = {
                    "outcome": "not attempted",
                    "reasons": [f"{target}, the level above, was held."],
                }
            following = len(track["targets"])
    track["index"] = following
    if following < len(track["targets"]):
        track["step"] = _first_step(state, track["targets"][following])
        track["since"] = timezone.now().isoformat()


def _finish(run: PipelineRun, state: dict) -> None:
    unfinished = [
        f"{target} {outcome['outcome']}: {' '.join(outcome.get('reasons', []))}"
        for target, outcome in state["outcomes"].items()
        if outcome["outcome"] not in ("ready", "not needed", "not reached", NOT_STARTED)
    ]
    # a held book is a verdict, and it is shown where a failed job is: it needs a person
    run.status = PipelineRun.Status.FAILED if unfinished else PipelineRun.Status.SUCCEEDED
    run.error = "; ".join(unfinished)
    # why it is held, for whatever starts held books again; the sentences above are for a person
    state["held_for"] = sorted(
        {
            cause
            for outcome in state["outcomes"].values()
            if outcome["outcome"] == "held"
            for cause in outcome.get("causes", [])
        }
    )
    run.progress = 100
    run.finished_at = timezone.now()
    _read_meters(state, "finished")


def _read_meters(state: dict, label: str) -> None:
    """Keep both plans' meters with the production, where plans are what it runs on.

    A plan's price per list-price dollar is measured from meter readings around work of known
    list cost (``ai/pricing.py``). The Claude meter is the account's: the readings measure
    this production only if no other Claude Code session worked meanwhile.
    """

    if not settings.CELERY_TASK_ROUTES:
        return
    from almonium_studio.ai.claude_code_provider import claude_config_dir, claude_meter
    from almonium_studio.ai.codex_provider import codex_home, codex_meter
    from almonium_studio.spending.plan_pause import archived_accounts

    archived = archived_accounts()
    codex_accounts = {}
    for home in settings.CODEX_HOMES or [None]:
        name = codex_home(home).name
        if ("codex", name) in archived:
            continue
        codex = codex_meter(home=home)
        codex_accounts[name] = codex["used_percent"] if codex else None
    claude_accounts = {
        claude_config_dir(config_dir).name: claude_meter(config_dir=config_dir)
        for config_dir in settings.CLAUDE_CONFIG_DIRS or [None]
        if ("claude-code", claude_config_dir(config_dir).name) not in archived
    }
    state.setdefault("meters", []).append(
        {
            "at": timezone.now().isoformat(),
            "label": label,
            # the first account of each plan, as the readings made with one account have it
            "codex_week_percent": next(iter(codex_accounts.values()), None),
            "claude": next(iter(claude_accounts.values()), None),
            "codex_accounts": codex_accounts,
            "claude_accounts": claude_accounts,
        }
    )


def _may_be_prepared(run: PipelineRun, state: dict) -> bool:
    """Ask Almonium once, before either track spends; a protected work holds every target."""

    first = _targets(state)[0]
    move = _rights(run, state, first)
    if move[0] == "goto":
        _log(state, first, "rights", move[2])
        return True
    # a verdict on the book: no circumstance is behind it
    state["outcomes"][first] = {"outcome": "held", "reasons": move[1], "causes": []}
    _log(state, first, "rights", "HELD: " + "; ".join(move[1]))
    for track in _tracks(state).values():
        for target in track["targets"]:
            if target != first:
                state["outcomes"][target] = {
                    "outcome": "not attempted",
                    "reasons": [f"{first} was held: the book is not prepared."],
                }
        track["index"] = len(track["targets"])
    return False


def _first_step(state: dict, target: str) -> str:
    return "probe" if target in state["levels"] else "translate"


def _not_begun(run: PipelineRun, state: dict, track: str, target: str, step: str) -> bool:
    """Whether ``target`` is about to be begun for the first time (``only_started``).

    Check again when a probe hands off to writing. A passing verdict is reusable even
    when the full edition must wait. A previous production can own the book job.
    """

    if step == "write":
        return not (
            state.get("books", {}).get(target)
            or writing_begun(run.edition, target, sample=bool(state.get("sample")))
        )
    if step == "source":
        return "source analysis" not in state["starts"] and not begun(
            run, state, target, is_level=True
        )
    if step != _first_step(state, target):
        return False
    return not begun(run, state, target, is_level=track == "levels")


def _targets(state: dict) -> list[str]:
    """What a production makes, in order: the levels down the ladder, then the languages."""

    return [*state["levels"], *state.get("languages", [])]


def _log(state: dict, level: str, step: str, note: str, *, repeat: bool = True) -> None:
    entry = {"at": timezone.now().isoformat(), "level": level, "step": step, "note": note}
    last = state["log"][-1] if state["log"] else None
    if not repeat and last and (last["level"], last["step"], last["note"]) == (level, step, note):
        return
    state["log"].append(entry)


def _started(
    state: dict,
    key: str,
    limit: int = STARTS,
    last: str | None = None,
    *,
    interrupted: bool = False,
    last_causes: Iterable[Cause] = (),
) -> None:
    """Count a start of ``key``; hold the book rather than start it more than ``limit`` times.

    ``last`` is why the start before this one did not finish, where the caller knows, and
    ``last_causes`` the circumstances that error named when it was a job's: a book held after
    a plan refused its last start is started again with the others the plan held.
    ``interrupted`` says the start before this one was cut off by a worker that stopped
    (``_interrupted``): this start is then counted apart, up to INTERRUPTIONS, and takes
    nothing from the book's ``limit``.
    """

    if interrupted:
        cut = state.setdefault("interruptions", {})
        again = cut.get(key, 0)
        if again >= INTERRUPTIONS:
            raise Held(
                f"'{key}' was started again {again} times after its worker stopped, "
                "and did not finish.",
                causes={Cause.RESTARTED},
            )
        cut[key] = again + 1
        _log(state, "book", key.split()[0], f"'{key}' is started again: its worker stopped.")
        return
    count = state["starts"].get(key, 0)
    if count >= limit:
        # the last note logged for this step is the reason it did not finish, when there is one:
        # "No chapter fits the pilot limits" held two Portuguese books as "did not finish".
        step = key.split()[0]
        reason = last or next(
            (
                entry["note"]
                for entry in reversed(state["log"])
                if entry["step"] == step and TRYING_AGAIN in entry["note"]
            ),
            None,
        )
        suffix = f" Last: {reason.removesuffix(TRYING_AGAIN)}" if reason else ""
        raise Held(
            f"'{key}' was started {count} times and did not finish.{suffix}",
            causes={Cause.RESTARTED, *last_causes},
        )
    state["starts"][key] = count + 1


def _refusal(run: PipelineRun, state: dict, target: str, step: str) -> str | None:
    """Why the target waits for a plan or the network instead of going on, or None.

    A job of the book refused for a used-up allowance, for every account of a plan paused, or
    for a network that could not be reached says nothing about the book. The target waits
    (``_waits_again``) and the step is then started again; the refused attempt is not counted
    against the step's starts, and the step's clock does not run while it waits. Holding the
    book instead left it for a person: on 24 October 2026 thirty-nine books, and on
    16 November 2026 forty-five translations whose reviewer found both Claude accounts full.

    A refusal is a job (a PipelineRun) or a model call (an AIRun: a translation's chapter, a
    reviewer's window) on this step's edition. A parked delivery owns its retry.
    """

    from almonium_studio.jobs import book_work
    from almonium_studio.levels.adaptation_floor import PROBE_VERSION
    from almonium_studio.levels.book_adaptation import BOOK_VERSIONS
    from almonium_studio.levels.fidelity_audit import AUDIT_VERSION, TRANSLATION_REVIEW_VERSION

    if inline := state.get("inline_refusals", {}).get(target):
        if again := _waits_again(inline["said"], parse_datetime(inline["at"])):
            return f"{inline['said']} {again}."
        del state["inline_refusals"][target]
    # A refused judge of a probe has no bearing on a translation, even
    # before the translation has an edition. Nor does a book's summary.
    edition = (
        run.edition_id if step in {"source", "probe"} else state.get("editions", {}).get(target)
    )
    if not edition:
        return None
    if parked := book_work.held_for(step, edition, target):
        return parked
    jobs = PipelineRun.objects.filter(edition_id=edition, status=PipelineRun.Status.FAILED).exclude(
        processor_version=VERSION
    )
    calls = AIRun.objects.filter(edition_id=edition, status=AIRun.Status.FAILED)
    if step == "source":
        jobs = jobs.filter(
            stage__in=[
                PipelineRun.Stage.SOURCE_CHECK,
                PipelineRun.Stage.CROSS_CHECK,
                PipelineRun.Stage.CHAPTER_ANALYSIS,
            ]
        )
    elif step == "probe":
        jobs = jobs.filter(processor_version=PROBE_VERSION, summary__target_level=target)
    elif step == "write":
        jobs = jobs.filter(processor_version__in=BOOK_VERSIONS)
    elif step == "levels":
        jobs = jobs.filter(stage=PipelineRun.Stage.CHAPTER_ANALYSIS)
    elif step == "audit":
        jobs = jobs.filter(processor_version=AUDIT_VERSION)
    elif step == "review":
        jobs = jobs.filter(processor_version=TRANSLATION_REVIEW_VERSION)
    elif step == "translate":
        jobs = jobs.filter(stage=PipelineRun.Stage.TRANSLATE).exclude(
            processor_version=TRANSLATION_REVIEW_VERSION
        )
        # The translation writer owns an AIRun directly.
        calls = calls.filter(
            model_configuration__purpose__in=["literary_translation", "translation"]
        )
    if step in {"source", "probe", "write", "levels", "audit", "review"}:
        calls = calls.filter(pipeline_run__in=jobs)
    # when the job failed, not when its row was made: a probe or a book run is reused across
    # productions and keeps the date of the first
    since = Q(finished_at__gte=run.created_at) | Q(
        finished_at__isnull=True, updated_at__gte=run.created_at
    )
    worded = causes.failed_for(*REFUSALS)
    candidates = [
        *jobs.filter(since, worded).order_by("-updated_at")[:1],
        *calls.filter(since, worded).order_by("-updated_at")[:1],
    ]
    if not candidates:
        return None
    refused = max(candidates, key=lambda row: row.updated_at)
    # a call that is tried again keeps its row, so the time it failed tells two refusals apart
    key = f"{type(refused).__name__}:{refused.pk}:{refused.updated_at.isoformat()}"
    seen = state.setdefault("refusals", {})
    if key not in seen:
        seen[key] = timezone.now().isoformat()
        _refund(state, target)
    if again := _waits_again(refused.error, parse_datetime(seen[key])):
        return f"{_refused_by(refused)} {again}; nothing is counted against the book."
    return None


def _waits_again(error: str, refused_at) -> str:
    """When a refused target goes on, in words, or "" when it does so now.

    One a plan refused goes on as soon as that plan answers, and not before
    (``spending/plan_health.py``); one the owner's cap or the network refused is tried again
    after ``REFUSAL_RETRY``.
    """

    from almonium_studio.spending import plan_health

    now = timezone.now()
    if plan := plan_health.plan_of_error(error):
        if now >= refused_at + PLAN_REFUSAL_REST and plan_health.go_on(plan):
            return ""
        return "Going on as soon as the plan answers"
    retry_at = refused_at + REFUSAL_RETRY
    return "" if now >= retry_at else f"Trying again at {timezone.localtime(retry_at):%H:%M}"


def _refused_by(refused) -> str:
    """What the refusal said, named the way the dashboard shows it."""

    error = refused.error
    named = causes_of(error)
    # where the refusal's own words begin: a job may say which chapter before them
    marker = next((text for text in causes.words(*REFUSALS) if text in error), "")
    said = error[error.index(marker) :].split(" — ")[0].split('"')[0][:220] if marker else ""
    job = getattr(refused, "stage", "") or "model call"
    for plan, closed in (("Claude", Cause.CLAUDE_CLOSED), ("Codex", Cause.CODEX_CLOSED)):
        if closed in named:
            return f"No {plan} account is open, said the '{job}' job: {said}"
    if marker in causes.words(Cause.NETWORK):
        return f"The provider could not be reached, said the '{job}' job: {said}"
    return f"The plan's allowance is used up, said the '{job}' job: {said}"


def _refund(state: dict, target: str) -> None:
    """Take back the start a refused attempt of the target's steps counted."""

    for key, count in state["starts"].items():
        names = key.split(":") if key.startswith("error:") else key.split()
        if target in names[1:] and count > 0:
            state["starts"][key] = count - 1


def _waits_for_a_worker(run: PipelineRun, state: dict, target: str) -> bool:
    """Whether a job of the target is queued and no worker has taken it yet.

    Many books under way share a few workers, so a job can wait for one longer than a step
    may take; that wait says nothing about the step.
    """

    editions = [run.edition_id]
    if target_edition := state.get("editions", {}).get(target):
        editions.append(target_edition)
    return (
        PipelineRun.objects.filter(edition_id__in=editions, status=PipelineRun.Status.QUEUED)
        .exclude(processor_version=VERSION)
        .exists()
        or AIRun.objects.filter(edition_id__in=editions, status=AIRun.Status.QUEUED).exists()
    )


def _last_work(run: PipelineRun, state: dict, target: str):
    """When something was last got done for the target, or None.

    Every answer a model gives is a row, and a translation's run is saved with each chapter,
    so the newest change among the model calls of the target's edition is the last thing
    that got done. A job's own run is not asked: the long ones save it every minute to say
    that they live, which a stuck job does as well. The target's edition is looked at where
    it has one; before that its jobs are the source's.
    """

    edition = state.get("editions", {}).get(target) or run.edition_id
    return AIRun.objects.filter(edition_id=edition).aggregate(newest=Max("updated_at"))["newest"]


def _edition(state: dict, level: str) -> Edition:
    return Edition.objects.select_related("work", "source_edition").get(pk=state["editions"][level])


def _busy(edition: Edition) -> str:
    """The edition's own jobs still queued or running, named, or an empty string."""

    # a queued job waits in the broker however long the queue is; only a running one goes quiet
    names = (
        edition.pipeline_runs.filter(
            Q(status=PipelineRun.Status.QUEUED)
            | Q(status=PipelineRun.Status.RUNNING, updated_at__gte=timezone.now() - STALL)
        )
        .exclude(processor_version=VERSION)
        .values_list("stage", flat=True)
    )
    return ", ".join(sorted(set(names)))


def _written(source: Edition, level: str, *, sample: bool = False) -> Edition | None:
    """The newest adaptation of ``source`` at ``level`` whose text stands, or None.

    The whole book, or with ``sample`` the one chapter that stands for it today. A write that
    finished leaves
    the edition in review, ready or published; one that is still going, or that failed, has no
    text worth adopting.
    """

    from almonium_studio.levels.adaptation_quality import adaptation_target
    from almonium_studio.levels.samples import holds_the_opening

    standing = (
        source.work.editions.filter(
            edition_type=Edition.EditionType.ADAPTATION,
            source_edition=source,
            withdrawal_requested_at__isnull=True,
            status__in=(Edition.Status.REVIEW, Edition.Status.READY, Edition.Status.PUBLISHED),
        )
        .exclude(literary_register=Edition.LiteraryRegister.LIGHTLY_MODERNISED)
        .order_by("-created_at")
    )
    return next(
        (
            e
            for e in standing
            if bool(e.sample) == sample
            and adaptation_target(e) == level
            and e.blocks.exists()
            and (not sample or holds_the_opening(e))
        ),
        None,
    )


def _stalled(job: PipelineRun | None, after: timedelta = STALL) -> bool:
    return (
        job is not None
        and job.status == PipelineRun.Status.RUNNING
        and job.updated_at < timezone.now() - after
    )


def _left(job: PipelineRun | None) -> bool:
    """Close a probe or a level's writing that its worker left, so the step starts it again.

    These two are taken up only when they are queued or failed: one still marked running is
    returned as it is (``queue_probe``, ``queue_book``), and the message a dead worker gives
    back finds it running and does nothing. Until 24 December 2026 the level waited for the
    janitor to close it, two hours and more (``janitor.abandoned_after``). Both jobs touch
    their row every minute while they live (``heartbeat``), so one silent for STALL has no
    worker. It is closed with the janitor's words, and only if nothing touched it meanwhile.
    """

    if not _stalled(job):
        return False
    now = timezone.now()
    closed = PipelineRun.objects.filter(
        pk=job.pk, status=PipelineRun.Status.RUNNING, updated_at=job.updated_at
    ).update(
        status=PipelineRun.Status.FAILED,
        error=causes.left_behind(f"{int(STALL.total_seconds() // 60)} minutes"),
        finished_at=now,
        updated_at=now,
    )
    job.refresh_from_db()
    return bool(closed)


def _interrupted(job: PipelineRun | None, after: timedelta = STALL) -> bool:
    """Whether a job ended, or fell silent, because its worker stopped under it."""

    if job is None:
        return False
    return _stalled(job, after) or (
        job.status == PipelineRun.Status.FAILED and bool(causes_of(job.error) & INTERRUPTED)
    )


# Steps. Each returns ("wait", why), ("goto", step, what happened), ("ready", note),
# ("skip", why the target is not needed) or raises Held. The rights check comes before
# them all, once for the production, and answers ("stop", reasons) to hold every target.


def _rights(run: PipelineRun, state: dict, level: str) -> tuple:
    """Ask Almonium whether the work may be prepared, before anything is spent on it.

    Editions are made in Ukraine and hosted in Germany, so a work under copyright in
    either is not prepared at all. An unknown verdict, usually a missing death year, goes
    ahead with its explanation logged; so does a check that could not be made, since
    Almonium checks the publication itself again and refuses a protected work there.
    """

    from almonium_studio.publishing.publication import RIGHTS_UNCHECKED, check_rights

    verdict = check_rights(run.edition)
    state["rights"] = {**verdict.as_dict(), "at": timezone.now().isoformat()}
    explanation = verdict.explanation or "no explanation given"
    if verdict.status == "PROTECTED":
        return ("stop", [f"Not prepared: {explanation}"])
    if verdict.status == RIGHTS_UNCHECKED:
        note = f"Rights not checked, going ahead (publication is checked again): {explanation}"
    elif verdict.status == "UNKNOWN":
        note = f"Rights unknown, going ahead: {explanation}"
    else:
        note = f"Rights: free in {', '.join(verdict.countries) or 'UA, DE'}. {explanation}"
    return ("goto", "source", note)


def _source(run: PipelineRun, state: dict, level: str) -> tuple:
    """The source needs to be the author's text alone, and then its own level.

    What is not the author's would be levelled, translated and paid for with the book.
    """

    from almonium_studio.difficulty.chapter_analysis import analysis_context, queue_analysis
    from almonium_studio.levels.book_adaptation import STANDS_ALONE
    from almonium_studio.publishing.reader_copy import needs_working_copy, published_level
    from almonium_studio.sources import cross_check, source_check

    source = run.edition
    if not source.supports_parallel_reading:
        # said here, before a probe is bought: the book could not be written from it
        raise Held(STANDS_ALONE)
    if source_check.applies(source):
        check = source_check.latest(source)
        if check is None or check.status == PipelineRun.Status.FAILED or _stalled(check):
            _started(state, "source check", interrupted=_interrupted(check))
            source_check.queue_check(source)
            return ("wait", "The source is being checked for text that is not the author's.")
        if check.status in ACTIVE:
            return ("wait", "The source is being checked for text that is not the author's.")
        if question := source_check.open_question(source):
            raise Held(question)
    if cross_check.applies(source):
        # a misprint is corrected before it is levelled, translated and paid for. Where no
        # other copy can be had, or the check fails, the book goes on without it.
        beside = cross_check.latest(source)
        if beside is None and cross_check.is_fresh(source):
            beside = cross_check.queue_check(source)
        if beside is not None and beside.status in ACTIVE and not _stalled(beside):
            return ("wait", "The source is being laid beside other copies of the book.")
        if question := cross_check.open_question(source):
            raise Held(question)
    if needs_working_copy(source):
        # a reading copy is read as it was published: it brings the book's level, and nothing
        # on this host could read it again
        if published_level(source):
            return (
                "goto",
                _first_step(state, level),
                "The source is a reading copy; it has the level it was published with.",
            )
        raise Held("The source is a reading copy that came without its level.")
    context = analysis_context(source)
    reading = context.get("projection_state")
    if reading == "complete":
        return ("goto", _first_step(state, level), "The source's chapters have their levels.")
    # the reading shows as partly done while the judges work; what says they are working is
    # the run itself
    analysis = context.get("chapter_analysis_run")
    if analysis is not None and analysis.status in ACTIVE and not _stalled(analysis):
        return ("wait", "The source's chapters are being read.")
    _started(state, "source analysis", interrupted=_interrupted(analysis))
    queue_analysis(str(source.id))
    return ("wait", "The source's chapters are being read.")


def _probe(run: PipelineRun, state: dict, level: str) -> tuple:
    from almonium_studio.levels.adaptation_floor import PROBE_VERSION, ladder, queue_probe

    source = run.edition
    row = next((r for r in ladder(source) if r["level"] == level), None)
    if row is None:
        # the ladder starts below the book's own level: nothing to make, and no rung is missed
        return ("skip", f"The book itself reads at {level} or below it.")
    if state.get("sample"):
        return _sample(run, state, level, row)
    if row["state"] in ("reached", "generated"):
        edition = (
            source.work.editions.filter(
                edition_type=Edition.EditionType.ADAPTATION, source_edition=source
            )
            .exclude(literary_register=Edition.LiteraryRegister.LIGHTLY_MODERNISED)
            .order_by("-created_at")
        )
        from almonium_studio.levels.adaptation_quality import adaptation_target

        found = next((e for e in edition if not e.sample and adaptation_target(e) == level), None)
        if found is None:
            raise Held(f"The {level} edition the ladder speaks of could not be found.")
        state["editions"][level] = str(found.id)
        return ("goto", "levels", f"A {level} edition exists already: {found.slug}.")
    if row["state"] not in ("not_reached", "probe_failed") and (written := _written(source, level)):
        # a book is written once: a production killed before its verdict leaves the edition
        # standing, and the next one judges that edition instead of paying for another
        state["editions"][level] = str(written.id)
        return ("goto", "levels", f"A {level} edition is written already: {written.slug}.")
    if row["state"] == "probe_passed":
        return ("goto", "write", "The probe passed.")
    probe = (
        source.pipeline_runs.filter(processor_version=PROBE_VERSION, summary__target_level=level)
        .order_by("-created_at")
        .first()
    )
    # a probe whose worker stopped is taken up again, not waited for (``_left``)
    left = row["state"] == "probing" and _left(probe)
    if row["state"] == "probing" and not left:
        return ("wait", "The probe is running.")
    if row["state"] == "not_reached":
        return ("dropped", f"{level} was tried before and not reached: {row['note']}")
    if row["state"] == "probe_failed":
        return ("dropped", f"The {level} probe failed: {row['note']}")
    if not left and not row["can_probe"]:
        raise Held(f"{level} cannot be probed: {row['note']}")
    # one a stopped worker left says nothing about the book: it was counted as a start until
    # 24 December 2026, and two releases during a probe held the level as "started 2 times"
    _started(state, f"probe {level}", interrupted=_interrupted(probe))
    with transaction.atomic():
        queue_probe(source.id, level)
    return ("wait", "The probe is running.")


def _sample(run: PipelineRun, state: dict, level: str, row: dict) -> tuple:
    """Whether the first chapter alone is still to be written at this level.

    There is no probe: three chapters are not bought to learn whether one can be written, and
    the chapter meets the gates of a level itself. A level the book was found not to reach
    stays closed, and one written whole has nothing left to show.
    """

    if row["state"] in ("not_reached", "probe_failed"):
        return ("dropped", f"The book does not come down to {level}: {row['note']}")
    if row["state"] in ("reached", "generated") or _written(run.edition, level):
        return ("skip", f"The whole book is written at {level} already.")
    if written := _written(run.edition, level, sample=True):
        state["editions"][level] = str(written.id)
        return ("goto", "levels", f"The first chapter is written already: {written.slug}.")
    return ("goto", "write", "The first chapter is written on its own; it needs no probe.")


def _write(run: PipelineRun, state: dict, level: str) -> tuple:
    from almonium_studio.levels.book_adaptation import queue_book

    sample = bool(state.get("sample"))
    books = state.setdefault("books", {})
    book = PipelineRun.objects.filter(pk=books.get(level)).first() if books.get(level) else None
    if book is None and (written := _written(run.edition, level, sample=sample)):
        state["editions"][level] = str(written.id)
        return ("goto", "levels", f"A {level} edition is written already: {written.slug}.")
    # a writing whose worker stopped is taken up again, not waited for (``_left``)
    _left(book)
    if book is None or book.status in (PipelineRun.Status.FAILED, PipelineRun.Status.CANCELLED):
        said = book.error if book else ""
        if said.startswith(UNWRITTEN) and state["starts"].get(f"book {level}"):
            # every writer was asked for the passage; the same question gets the same answer
            raise Held(said)
        _started(state, f"book {level}", last=said or None, interrupted=_interrupted(book))
        with transaction.atomic():
            # named only for a first chapter, which is the one that differs
            only = {"sample": True} if sample else {}
            book = queue_book(run.edition_id, target_level=level, **only)
        books[level] = str(book.id)
        state["editions"][level] = str(book.edition_id)
    if book.status == PipelineRun.Status.SUCCEEDED:
        return ("goto", "levels", f"The {level} edition is written: {book.edition.slug}.")
    return ("wait", f"The {level} edition is being written ({book.progress}%).")


def _levels(run: PipelineRun, state: dict, level: str) -> tuple:
    """The judges' reading of the edition as it stands, once its other jobs are done."""

    from almonium_studio.difficulty.chapter_analysis import analysis_context, queue_analysis
    from almonium_studio.publishing.reader_copy import needs_working_copy

    edition = _edition(state, level)
    if needs_working_copy(edition):
        # a level kept here only for its readers: it was judged and published where it was
        # made, and nothing here reads or mends it. Until 24 December 2026 the judges were
        # sent to it, the reading copy refused them, and the levels below were not attempted
        # (The Memoirs of Sherlock Holmes: B2 held three times, B1 never begun).
        if edition.status == Edition.Status.PUBLISHED:
            return ("skip", f"{edition.slug} is published and is served as it is.")
        raise Held(f"{edition.slug} is a reading copy that was never published.")
    if busy := _busy(edition):
        return ("wait", f"The edition's own jobs are running: {busy}.")
    context = analysis_context(edition)
    if context.get("projection_state") == "complete":
        return ("goto", "mend", "Every chapter has the judges' reading.")
    _started(
        state,
        f"levels {level} after {_changes(state, level)} changes",
        STARTS + 1,
        interrupted=_interrupted(context.get("chapter_analysis_run")),
    )
    queue_analysis(str(edition.id))
    return ("wait", "The judges are reading the edition.")


def _changes(state: dict, level: str) -> int:
    """How often this level's text was changed here; a reading is counted per text."""

    mended = sum(len(steps) for steps in state["mended"].get(level, {}).values())
    return mended + state["settled"].get(level, 0)


def _mend(run: PipelineRun, state: dict, level: str) -> tuple:
    """A chapter every judge read above the target: its cited paragraphs, the whole chapter,
    then its paragraphs again.

    The whole chapter is written again once, where it fits one call. Its paragraphs, cited
    afresh by each reading, are rewritten once before that and in up to ``MORE_ROUNDS`` more
    rounds after it.
    """

    from almonium_studio.levels.adaptation import fits_one_pilot
    from almonium_studio.levels.adaptation_quality import adaptation_quality
    from almonium_studio.levels.adaptation_wording import (
        check_chapter,
        revise_chapter,
        spot_fix_chapter,
    )

    edition = _edition(state, level)
    quality = adaptation_quality(edition)
    above = quality.get("adaptation_above_chapters") or []
    if not above:
        if quality.get("adaptation_blocker"):
            raise Held(quality["adaptation_blocker"])
        split = quality.get("adaptation_split_chapters") or []
        note = "Every chapter holds the level."
        if split:
            note = (
                f"The level holds; one judge reads chapter(s) {_list(split)} at {level} and "
                "another above it, and one is enough."
            )
        return ("goto", "audit", note)
    mended = state["mended"].setdefault(level, {})
    source = edition.source_edition
    whole = {
        sequence for sequence in above if fits_one_pilot(source.chapters.get(sequence=sequence))
    }
    for sequence in above:
        done = mended.setdefault(str(sequence), [])
        chapter = edition.chapters.get(sequence=sequence)
        # A try is counted once the adapter has answered. One that broke on the way (a
        # timeout, a refused plan, a worker lost) is made again; it must never be the reason
        # a written book is dropped.
        idle = False  # the last round changed nothing, and another would read the same text
        while True:
            rounds = done.count("paragraphs")
            if rounds and sequence in whole and "chapter" not in done:
                outcome = revise_chapter(edition, chapter, check_chapter(edition, chapter))
                if outcome["applied"]:
                    done.append("chapter")
                    return ("goto", "levels", f"Chapter {sequence}: rewritten whole and applied.")
                if "pilot_id" not in outcome:
                    # nobody was asked, so nobody decided the book cannot come down
                    raise Held(
                        f"Chapter {sequence} cannot be rewritten whole and reads above {level}: "
                        f"{outcome['reason']}"
                    )
                if outcome["reason"].startswith("generation"):
                    # the revision never came back; the step is tried again, not the book given up
                    raise RuntimeError(
                        f"Chapter {sequence}: the revision pilot ended as '{outcome['reason']}'."
                    )
                done.append("chapter")
                continue
            if idle or rounds > MORE_ROUNDS:
                break
            spot = spot_fix_chapter(edition, chapter)
            done.append("paragraphs")
            if spot["changed"]:
                return (
                    "goto",
                    "levels",
                    f"Chapter {sequence}: {spot['changed']} cited paragraph(s) rewritten, "
                    f"round {rounds + 1}.",
                )
            idle = True
    # the adapter has had all its tries at every chapter above the target
    tries = ", ".join(
        f"chapter {sequence} {mended[str(sequence)].count('paragraphs')} time(s)"
        + (" and whole" if sequence in whole else "")
        for sequence in above
    )
    tried = f"their cited paragraphs were rewritten ({tries})"
    tolerated = quality.get("adaptation_tolerated_chapters") or []
    if sorted(tolerated) == sorted(above):
        return (
            "goto",
            "audit",
            f"Chapter(s) {_list(above)} read one level above {level} after {tried}; within "
            "the allowance, each is shown to the reader at its own level.",
        )
    return _drop(
        run,
        state,
        level,
        edition,
        f"Chapter(s) {_list(above)} still read above {level} after {tried}.",
    )


def _drop(run: PipelineRun, state: dict, level: str, edition: Edition, reason: str) -> tuple:
    """The book does not come down to ``level``: its edition is kept and never published, and
    the ladder remembers.

    The text was paid for, so it is never purged here: a later rule, judge or rewrite may
    bring it down, and it is then judged as it stands instead of written again (``_written``).
    Until 25 December 2026 the edition was purged, and seven written B1 levels were lost. The
    record on the source keeps the level from being tried again by itself and the edition out
    of the review list (``catalogue.EditionRow.kept``): it does not wait for a person.
    """

    from almonium_studio.levels.adaptation_floor import (
        record_unreached,
        refresh_adaptation_floor,
    )

    if not edition.sample:
        # one chapter that would not come down says nothing of the book, which stays open
        record_unreached(run.edition, level, reason, production=run)
    # this production is done with it; the edition itself stays in review, unpublished
    state["editions"].pop(level, None)
    refresh_adaptation_floor(run.edition.work)
    return ("dropped", f"{reason} The text is kept, unpublished: {edition.slug}.")


def _list(numbers: list) -> str:
    return ", ".join(str(number) for number in numbers)


def _audit(run: PipelineRun, state: dict, level: str) -> tuple:
    from almonium_studio.levels.fidelity_audit import audit_context, queue_edition_audit

    edition = _edition(state, level)
    if busy := _busy(edition):
        return ("wait", f"The edition's own jobs are running: {busy}.")
    context = audit_context(edition)
    audit = context["fidelity_audit_state"]
    if audit == "current":
        return ("goto", "settle", "Both auditors have read the edition as it stands.")
    if audit in ACTIVE and not _stalled(context.get("fidelity_audit_run")):
        return ("wait", "The auditors are reading the edition.")
    _started(
        state,
        f"audit {level} after {_changes(state, level)} changes",
        interrupted=_interrupted(context.get("fidelity_audit_run")),
    )
    queue_edition_audit(edition.id)
    return ("wait", "The auditors are reading the edition.")


def _settle(run: PipelineRun, state: dict, level: str) -> tuple:
    """Put right what more than one model stands behind; the audit reads it next.

    One round does both things that can be done: the corrections that name their replacement
    are written in, and the paragraphs of the findings that name none are rewritten.

    The audit is not carried over its own words here. A correction can be right and still
    land wrong, and with nobody reading the book the auditors are the ones to notice: the
    paragraphs a correction changed are read again, and only those. What the auditors found
    in the paragraphs beside them stands as it was (``fidelity_audit._keep_findings``).

    A finding both auditors stand behind that names no replacement, whose words cannot be
    found as one piece, or whose correction would break the sentence it goes into, is given to
    the adapter to rewrite the paragraph for its meaning; the audit reads that again too. A
    paragraph is rewritten for its serious findings in every round that finds one, because a
    rewrite can bring a new one, and once at most for its minor ones; minor findings alone
    never use the last round.
    """

    from almonium_studio.catalog.findings import apply_fidelity_findings
    from almonium_studio.levels.adaptation_wording import repair_chapter
    from almonium_studio.levels.fidelity_audit import SEVERITIES, open_findings

    edition = _edition(state, level)
    rounds = state["settled"].get(level, 0)
    findings = list(open_findings(edition))
    ready = [
        finding.id
        for finding in findings
        if finding.writes_a_correction and backed(finding.evidence)
    ]
    if rounds >= SETTLE_ROUNDS:
        left = f"; {len(ready)} agreed correction(s) left" if ready else ""
        return ("goto", "verdict", f"The {rounds} rounds of corrections are used up{left}.")
    # corrections that would leave their paragraph reading as it does write nothing; what
    # they are about is then put right as a finding without a replacement is, below
    applied = (
        apply_fidelity_findings(
            edition=edition,
            reviewer=None,
            severities=list(SEVERITIES),
            only=set(ready),
            carry=False,
        )
        if ready
        else 0
    )
    if applied:
        # What was written in moved the findings beside it. One that can be written in now
        # waits for the next round; the paragraphs of the others are rewritten in this one.
        # Until 25 December 2026 they waited until a reading brought no correction at all, and
        # The Great Gatsby's B1 used its five rounds on 58, 18, 7, 1 and 1 corrections with 37
        # serious findings that nobody had tried to put right.
        findings = [f for f in open_findings(edition) if not f.writes_a_correction]
    repaired = state.setdefault("repaired", {}).setdefault(level, [])
    polished = state.setdefault("polished", {}).setdefault(level, [])
    # Until 26 December 2026 a paragraph was rewritten once for what was serious in it, however
    # many rounds were left. The Great Gatsby's B1 was held on one whose rewrite had put right
    # one serious finding and brought another, with three of its five rounds unused.
    agreed = [finding for finding in findings if backed(finding.evidence)]
    stuck = [finding for finding in agreed if finding.code == "fidelity_material"]
    if stuck or rounds + 1 < SETTLE_ROUNDS:
        stuck += [
            finding
            for finding in agreed
            if finding.code == "fidelity_minor"
            and finding.block is not None
            and finding.stable_block_id not in (*polished, *repaired)
        ]
    if not stuck and not applied:
        return ("goto", "verdict", "No corrections left to apply.")
    by_chapter: dict = {}
    for finding in stuck:
        by_chapter.setdefault(finding.block.chapter_id, []).append(finding)
    changed = 0
    for chapter_id, chapter_findings in by_chapter.items():
        chapter = edition.chapters.get(pk=chapter_id)
        outcome = repair_chapter(edition, chapter, chapter_findings)
        changed += outcome["changed"]
        serious = {f.stable_block_id for f in chapter_findings if f.code == "fidelity_material"}
        repaired.extend(sorted(serious - set(repaired)))
        polished.extend(sorted({f.stable_block_id for f in chapter_findings} - serious))
    if not changed and not applied:
        return (
            "goto",
            "verdict",
            "The adapter could not rewrite the paragraphs the findings name.",
        )
    state["settled"][level] = rounds + 1
    done = []
    if applied:
        done.append(f"{applied} correction(s) both models stand behind were written in")
    if changed:
        done.append(f"{changed} paragraph(s) rewritten for their meaning, as both auditors asked")
    return (
        "goto",
        "levels",
        f"{'; '.join(done)}. The changed chapters go back to the judges and the auditors.",
    )


def _verdict(run: PipelineRun, state: dict, level: str) -> tuple:
    from almonium_studio.levels.adaptation_floor import edition_gates

    edition = _edition(state, level)
    gates = edition_gates(edition)
    if not gates["reached"]:
        reasons = [gates["difficulty_note"]]
        if not gates["fidelity_ok"]:
            reasons.append(
                f"Fidelity: the audit is {gates['fidelity_state']} with "
                f"{gates['fidelity_open_findings']} material finding(s) open that could not "
                "be corrected automatically."
            )
        raise Held(*reasons)
    note = "Both gates passed."
    if state["sign_off"]:
        _sign_off(edition, run)
        note = "Both gates passed; signed off without a person."
    if state["promote_to"]:
        return ("goto", "promote", note)
    return ("ready", note)


@transaction.atomic
def _sign_off(edition: Edition, run: PipelineRun) -> None:
    """Close the review as the gates stand. No person is recorded, because none read it."""

    from almonium_studio.catalog.review_decisions import complete_review

    edition = Edition.objects.select_for_update(no_key=True).get(pk=edition.id)
    open_items = edition.warnings.exclude(severity=QAWarning.Severity.INFO).filter(resolved_at=None)
    # the edition's own review items ask a person to look; here the gates answered
    other = sorted(
        set(
            open_items.exclude(code__startswith="adaptation_")
            .exclude(code__startswith="translation_")
            .values_list("code", flat=True)
        )
    )
    if other:
        raise Held(f"Review items of another kind are open: {', '.join(other)}.")
    open_items.update(resolved_at=timezone.now(), resolved_by=None, updated_at=timezone.now())
    if edition.status == Edition.Status.REVIEW:
        complete_review(
            edition=edition,
            reviewer=None,
            notes=(
                f"Signed off by the automatic production {run.id}: every check it runs "
                "passed. No person reviewed this edition."
            ),
        )
    if edition.edition_type == Edition.EditionType.MACHINE_TRANSLATION:
        from almonium_studio.translations.tasks import publish_assessed_translation

        # one that was ordered goes out, and one readers have already is brought up to date
        outbox.enqueue(publish_assessed_translation, str(edition.id))


def _promote(run: PipelineRun, state: dict, level: str) -> tuple:
    from almonium_studio import __version__
    from almonium_studio.publishing.promotion import promotion_blocker, promotion_target
    from almonium_studio.publishing.tasks import promote_edition

    edition = _edition(state, level)
    promotions = state.setdefault("promotions", {})
    if level not in promotions:
        target = promotion_target(state["promote_to"])
        if target is None:
            raise Held(f"No promotion target named {state['promote_to']!r} is configured here.")
        if blocked := promotion_blocker(edition):
            raise Held(blocked)
        publish = bool(state["publish"])
        promotion = PipelineRun.objects.create(
            edition=edition,
            stage=PipelineRun.Stage.PROMOTE,
            processor_version=__version__,
            input_hash="",
            idempotency_key=f"{edition.id}:promote:{target.name}:{uuid.uuid4().hex}",
            summary={"target": target.name, "target_url": target.base_url, "publish": publish},
        )
        promotions[level] = str(promotion.id)
        outbox.enqueue(promote_edition, str(promotion.id), publish=publish)
        return ("wait", f"Promotion to {target.name} is queued.")
    promotion = PipelineRun.objects.get(pk=promotions[level])
    if promotion.status == PipelineRun.Status.SUCCEEDED:
        return ("ready", f"Both gates passed; promoted to {state['promote_to']}.")
    if promotion.status in (PipelineRun.Status.FAILED, PipelineRun.Status.CANCELLED):
        # the promotion is a job: one its worker left, or a plan refused, holds for that
        raise Held(
            f"Promotion to {state['promote_to']} failed: {promotion.error}",
            causes=causes_of(promotion.error),
        )
    return ("wait", f"Promotion to {state['promote_to']} is running.")


def _translate(run: PipelineRun, state: dict, language: str) -> tuple:
    """A parallel translation into ``language``: the one that exists, or a new one."""

    from almonium_studio.translations.ai_translation import (
        DIRECT_RUN_STALL,
        PROMPT_NAME,
        create_parallel_translation,
    )
    from almonium_studio.translations.tasks import translate_edition_on_plan

    source = run.edition
    if language not in state["editions"]:
        existing = (
            source.work.editions.filter(
                source_edition=source,
                language=language,
                edition_type=Edition.EditionType.MACHINE_TRANSLATION,
                literary_register=state["register"],
            )
            .order_by("-created_at")
            .first()
        )
        if existing is not None and existing.blocks.exists():
            state["editions"][language] = str(existing.id)
            return ("goto", "review", f"A translation exists already: {existing.slug}.")
        edition = existing or create_parallel_translation(
            source_edition=source,
            target_language=language,
            register=state["register"],
            tier=settings.PRODUCTION_TRANSLATION_TIER,
        )
        state["editions"][language] = str(edition.id)
    edition = _edition(state, language)
    if edition.blocks.exists() and edition.status in (
        Edition.Status.REVIEW,
        Edition.Status.READY,
        Edition.Status.PUBLISHED,
    ):
        return ("goto", "review", f"The translation is written: {edition.slug}.")
    # the writing's own run, not whichever call of the edition is newest: the question of
    # which title the work is known under is asked while a long book is still being written,
    # and it was taken for a writing that had ended with no text. On 26 December 2026 that
    # held ten of twenty-one translations after ten minutes, each still being written.
    writing = (
        edition.ai_runs.filter(prompt_template__name=PROMPT_NAME).order_by("-created_at").first()
    )
    # the run is its own judge of when a worker left it (DIRECT_RUN_STALL): a task sent before
    # that returns at once, and each one sent counted as a start (see ``_review``)
    fresh = writing is not None and writing.updated_at > timezone.now() - DIRECT_RUN_STALL
    if writing is not None and writing.status in ("queued", "submitted") and fresh:
        return ("wait", "The translation is being written.")
    said = _refused_chapters(writing)
    if said and UNWRITTEN in said and state["starts"].get(f"translation {language}"):
        # both writers were asked for the passage; the same question gets the same answer
        raise Held(said)
    _started(
        state,
        f"translation {language}",
        last=said,
        # a call in flight that nobody has touched since: its worker stopped. One still
        # queued may only be waiting for a worker, and is counted as before
        interrupted=writing is not None and writing.status == "submitted",
    )
    tier = settings.PRODUCTION_TRANSLATION_TIER
    outbox.enqueue(translate_edition_on_plan, str(edition.id), tier)
    return ("wait", "The translation is being written.")


def _refused_chapters(writing) -> str | None:
    """Which chapters the checks refused in a translation's last attempt, and why, or None.

    One refused chapter refuses the whole translation, and "was started 2 times and did not
    finish" said nothing of it: Buddenbrooks was held seven times in November 2026 on one
    list of spellings that nobody was told about.
    """

    refused = ((writing.response_payload or {}) if writing else {}).get("invalid_outputs") or {}
    if not refused:
        return None
    named = [
        f"{chapter.replace('-', ' ')}: {reason}".rstrip(".")
        for chapter, reason in list(refused.items())[:3]
    ]
    more = f" and {len(refused) - 3} more" if len(refused) > 3 else ""
    return f"the checks refused {'; '.join(named)}{more}"[:600]


def _review(run: PipelineRun, state: dict, language: str) -> tuple:
    """The two editors' reading of the translation, or of the chapters rewritten since."""

    from almonium_studio.translations.tasks import review_edition_translation
    from almonium_studio.translations.translation_gate import read_since_written
    from almonium_studio.translations.translation_review import (
        REVIEW_STALL,
        REVIEW_VERSION,
        review_plan,
    )

    edition = _edition(state, language)
    if busy := _busy(edition):
        return ("wait", f"The edition's own jobs are running: {busy}.")
    # a translation both have read is not read again as a whole to put a few findings right:
    # their findings stand, and only the chapters rewritten for one go back to them
    chapters = None
    if read_since_written(edition):
        rewritten = state.get("repaired", {}).get(language, [])
        chapters = sorted(
            set(
                edition.chapters.filter(blocks__block_id__in=rewritten).values_list(
                    "sequence", flat=True
                )
            )
        )
        if not chapters:
            return ("goto", "corrections", "Both editors have read the translation.")
    review = (
        edition.pipeline_runs.filter(
            processor_version=REVIEW_VERSION, input_hash=review_plan(edition, chapters)["hash"]
        )
        .order_by("-created_at")
        .first()
    )
    if review is not None and review.status == PipelineRun.Status.SUCCEEDED:
        return ("goto", "corrections", "Both editors have read the translation.")
    # The reading is its own judge of when a worker left it (REVIEW_STALL), and a task sent
    # before that does nothing. This step called it left after STALL, a quarter of an hour
    # sooner, and sent a task every half minute until then: each one counted as a start, so
    # a reading whose worker a release had stopped was held as "started 2 times" a minute
    # later, and since 24 December 2026 as "started again 10 times" five minutes later.
    if review is not None and review.status in ACTIVE and not _stalled(review, REVIEW_STALL):
        return ("wait", "The editors are reading the translation.")
    # a reading is counted per text, as a level's is: the first reading and each reading of
    # rewritten chapters have their own starts. They shared two until 24 December 2026, so a
    # first reading that needed both left none for the chapters rewritten after it.
    reading = f"review {language}"
    if chapters is not None:
        reading += f" after {len(rewritten)} rewritten"
    _started(state, reading, interrupted=_interrupted(review, REVIEW_STALL))
    outbox.enqueue(review_edition_translation, str(edition.id), chapters)
    return ("wait", "The editors are reading the translation.")


def _corrections(run: PipelineRun, state: dict, language: str) -> tuple:
    """Write in what both editors stand behind, then say whether anything serious is left.

    The editors report only serious findings, so what is left open and backed by both is a
    defect nobody could correct by replacing its span: its paragraph is rewritten for its
    meaning and read again, SETTLE_ROUNDS times at most while the rewrites change something,
    and what is still left holds the translation. A finding one
    editor raised and the other refused is left for a person and holds nothing.
    """

    from almonium_studio.catalog.findings import apply_fidelity_findings
    from almonium_studio.levels.fidelity_audit import SEVERITIES, open_findings
    from almonium_studio.translations.translation_review import REVIEW_VERSION

    edition = _edition(state, language)
    # what was settled is one review's findings, named by that review: a held production
    # started again carries the mark, and a later reading (the text changed, so the editors
    # read it again) has findings of its own to write in. A bare 1 is the older mark, which
    # named no review and kept a new reading's corrections from ever being written in.
    review = (
        edition.pipeline_runs.filter(
            processor_version=REVIEW_VERSION, status=PipelineRun.Status.SUCCEEDED
        )
        .order_by("-created_at")
        .first()
    )
    mark = str(review.id) if review is not None else "no review"
    if state["settled"].get(language) != mark:
        state["settled"][language] = mark
        ready = [
            finding.id
            for finding in open_findings(edition)
            if finding.writes_a_correction and backed(finding.evidence)
        ]
        if ready:
            applied = apply_fidelity_findings(
                edition=edition,
                reviewer=None,
                severities=list(SEVERITIES),
                only=set(ready),
                carry=False,
            )
            return ("goto", "corrections", f"{applied} agreed correction(s) were written in.")
    left = [
        finding
        for finding in open_findings(edition)
        if finding.code == "fidelity_material" and backed(finding.evidence)
    ]
    # what no replacement could put right has its paragraph rewritten for its meaning, and the
    # editors read it again: a rewrite can bring a serious finding of its own. ``repaired``
    # names a paragraph once for each rewrite (carried across restarts); what the editors still
    # both stand behind after SETTLE_ROUNDS of them holds the translation
    repaired = state.setdefault("repaired", {}).setdefault(language, [])
    stuck = [
        finding
        for finding in left
        if getattr(finding.block, "chapter_id", None)
        and repaired.count(finding.stable_block_id) < SETTLE_ROUNDS
    ]
    if stuck:
        from almonium_studio.levels.adaptation_wording import repair_translation_chapter

        first = any(finding.stable_block_id not in repaired for finding in stuck)
        by_chapter: dict = {}
        for finding in stuck:
            by_chapter.setdefault(finding.block.chapter_id, []).append(finding)
        changed = 0
        for chapter_id, chapter_findings in by_chapter.items():
            chapter = edition.chapters.get(pk=chapter_id)
            changed += repair_translation_chapter(edition, chapter, chapter_findings)["changed"]
            repaired.extend(sorted({finding.stable_block_id for finding in chapter_findings}))
        # read again even where nothing was rewritten the first time: a paragraph put right
        # earlier keeps its finding until the editors see it, and only they can say that it is
        # right now. A later try that changes nothing has nothing for them to read.
        if changed or first:
            return (
                "goto",
                "review",
                f"{changed} paragraph(s) rewritten for their meaning, as both editors asked; "
                f"the editors read the chapters of {len(stuck)} finding(s) again.",
            )
    if left:
        raise Held(
            f"{len(left)} serious finding(s) both editors stand behind could not be corrected "
            "by replacing the words they quote."
        )
    from almonium_studio.translations.translation_cefr import queue

    assessment = queue(edition.pk, reviewed=True)
    if assessment and assessment.status == PipelineRun.Status.FAILED:
        # a judge's call that broke, or an answer that left a passage without a rating, says
        # nothing about the translation. The assessment is started again and goes on from the
        # ratings it has; one that still does not finish holds the book as a step that was
        # started too often, which is a hold by circumstance and is started again later
        _started(
            state,
            f"assess {language}",
            last=assessment.error,
            last_causes=causes_of(assessment.error),
        )
        assessment = queue(edition.pk, reviewed=True, restart=True)
    if assessment and assessment.status != PipelineRun.Status.SUCCEEDED:
        return ("wait", "Assessing the corrected translation's reading level.")
    note = "Nothing serious that both editors stand behind is left."
    if state["sign_off"]:
        _sign_off(edition, run)
        note += " Signed off without a person."
    if state["promote_to"]:
        return ("goto", "promote", note)
    return ("ready", note)


STEPS = {
    "source": _source,
    "probe": _probe,
    "write": _write,
    "levels": _levels,
    "mend": _mend,
    "audit": _audit,
    "settle": _settle,
    "verdict": _verdict,
    "promote": _promote,
    "translate": _translate,
    "review": _review,
    "corrections": _corrections,
}


RIGHTS_LABELS = {
    "FREE": "free",
    "PROTECTED": "under copyright",
    "UNKNOWN": "unknown",
    "UNCHECKED": "not checked",
}


def production_step(run: PipelineRun, edition_id) -> str:
    """What a production is doing about the edition it named, in a few words."""

    state = run.summary
    level = next(
        (k for k, v in (state.get("editions") or {}).items() if v == str(edition_id)), None
    )
    if BookPause.objects.filter(edition_id=run.edition_id).exists():
        return "paused"
    if run.status == PipelineRun.Status.QUEUED:
        return "waiting for a worker"
    for track in _tracks(state).values():
        if level in track["targets"]:
            if track["index"] >= len(track["targets"]):
                return "finishing"
            current = track["targets"][track["index"]]
            if current == level:
                return f"{track['step']} ({level})"
            return f"behind {current}"
    return "under way"


def current_steps(run: PipelineRun) -> str:
    """The step each unfinished track of a production is at, as "write (B2), translate (uk)"."""

    return ", ".join(
        f"{track['step']} ({track['targets'][track['index']]})"
        for track in _tracks(run.summary).values()
        if track["index"] < len(track["targets"])
    )


def production_context(edition: Edition) -> dict:
    """The latest production of a source edition, for its page."""

    run = edition.pipeline_runs.filter(processor_version=VERSION).order_by("-created_at").first()
    # a long book's form asks for the owner's yes, with the two figures it is about
    long_book = (
        {"words": f"{edition.word_count:,}", "limit": f"{settings.LONG_BOOK_WORDS:,}"}
        if long_books.is_long(edition)
        else None
    )
    if run is None:
        return {"production": None, "long_book": long_book}
    state = run.summary
    return {
        "long_book": long_book,
        "production": {
            "run": run,
            "active": run.status in ACTIVE,
            "paused": BookPause.objects.filter(edition_id=edition.id).exists(),
            "levels": _targets(state),
            "step": current_steps(run),
            "outcomes": state["outcomes"],
            "rights": state.get("rights"),
            "rights_label": RIGHTS_LABELS.get((state.get("rights") or {}).get("status"), ""),
            "log": state["log"][-12:],
        },
    }
