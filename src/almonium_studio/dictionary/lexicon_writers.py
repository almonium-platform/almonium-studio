"""The dictionary's entry writers, started and paused from the Operations page.

An entry writer is ``lexicon/claude_code_writer.py`` for one
language, from one headword list (``LexiconWriter``). Since 3 December 2026 a writer makes its
calls through this processor's gateway (``manage.py ask``), which chooses the account: the
writer's ``account`` only names it on the page and sets nothing a call uses, and a provider
switched off on the dashboard stops its writers too. The page only records what
the owner wants; the web container cannot start anything on the host. A timer on the host runs
``manage.py lexicon_writers --reconcile`` every minute, and ``reconcile`` makes the host
match the page: each writer that is on runs as the systemd user service
``almonium-lexicon-writer@<id>`` (under ``systemd-inhibit``, so the laptop does not sleep under
it), each one that is off is stopped, and every writer's state and last log line are written back
for the page. A writer that reaches the end of its list stops by itself and is switched off.

Two writers never share a language's list: they would write the same words. Entries are written
for the target languages only.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from almonium_studio.ai.models import current
from almonium_studio.catalog.models import LexiconPublishRun, LexiconWriter

logger = logging.getLogger(__name__)

LANGUAGES = ("en", "de", "fr", "es", "it", "pt", "uk", "ru", "pl", "nl", "sv", "tr")
PILOT_LANGUAGES = ("ja", "ko", "zh")
BOOK_WORD_LANGUAGES = ("en", "de", "fr", "es", "it")
VOICED_LANGUAGES = ("en", "de", "fr", "es")
PUBLISH_TARGETS = tuple(LexiconPublishRun.Target.values)
MODELS = (current("opus"), current("fable"))
# Google's plan has one login a machine (ai/antigravity_provider.ACCOUNT) and serves, beside
# its own models, Claude Opus on a meter apart. Its writer is lexicon/seat_writer.py.
GEMINI_ACCOUNT = "antigravity-cli"
# Neon at medium was read blind as Opus's equal (2 December 2026), on a third of Carbon's thinking
# the Opus is the one Google's plan serves, which is not Anthropic's newest
GEMINI_MODELS = (current("neon"), current("carbon"), "claude-opus-5-5")
EFFORTS = ("low", "medium", "high")
MAX_WORKERS = 6
# The server's asks queue is shared across three hosts. These are concurrent
# requests to that queue. A Codex writer never starts a CLI on the writer host.
CODEX_POOL = "codex"
ASTRA = current("astra")
ASTRA_MAX_WORKERS = 72
SERVICE = "almonium-lexicon-writer"
UNIT = f"{SERVICE}@.service"


def claude_accounts() -> list[str]:
    """The Claude accounts a writer may use, by the name the meters give them (``.claude-2``).

    The meters' accounts, since the web container is not told the host's ``CLAUDE_CONFIG_DIRS``.
    """

    from almonium_studio.catalog.models import PlanAccount

    archived = set(
        PlanAccount.objects.filter(provider="claude-code", archived=True).values_list(
            "account", flat=True
        )
    )
    known = PlanAccount.objects.filter(provider="claude-code", archived=False).order_by("account")
    named = [
        Path(path).expanduser().name
        for path in settings.CLAUDE_CONFIG_DIRS
        if Path(path).expanduser().name not in archived
    ]
    return sorted((set(known.values_list("account", flat=True)) | set(named)) - archived) or [
        ".claude"
    ]


def provider_of(account: str) -> str:
    """The plan an account's writer runs on, as the meters name it."""

    if account == CODEX_POOL:
        return "codex"
    return "antigravity" if account == GEMINI_ACCOUNT else "claude-code"


def codex_gateway() -> list[str]:
    """Only the production dictionary host can dispatch pooled requests."""

    from almonium_studio.ai.gateway import plans_here

    if (
        "dictionary" in settings.LEXICON_PUBLISH_TARGETS
        and "codex" in plans_here()
        and settings.CODEX_HOMES
    ):
        return gateway_lines()
    return []


def accounts() -> list[str]:
    """Offer Astra only on the dictionary host with a working gateway configuration."""

    offered = [*claude_accounts(), GEMINI_ACCOUNT]
    if codex_gateway():
        offered.append(CODEX_POOL)
    return offered


def choices() -> dict:
    """What the form that adds a writer offers."""

    from almonium_studio.spending.estimates import unavailable

    offered = accounts()
    models = (*MODELS, *(m for m in GEMINI_MODELS if m not in MODELS))
    astra = CODEX_POOL in offered
    return {
        "languages": LANGUAGES,
        "accounts": offered,
        "models": (*models, ASTRA) if astra else models,
        "astra": ASTRA if astra else "",
        "price": unavailable("the writer checks which entries are missing on the host"),
        "ordinary_max": MAX_WORKERS,
        "efforts": EFFORTS,
        "max_workers": ASTRA_MAX_WORKERS if astra else MAX_WORKERS,
    }


def add_writer(
    *,
    account: str,
    language: str,
    word_list: str,
    workers: int,
    pause_at_percent: int,
    model: str,
    effort: str,
    by: str,
) -> LexiconWriter:
    """A new writer, off until it is started; ValueError when the page asked for something wrong."""

    if account not in accounts():
        raise ValueError(f"Choose one of the accounts: {', '.join(accounts())}.")
    if language not in LANGUAGES:
        raise ValueError(f"Entries are written for {', '.join(LANGUAGES)} only.")
    word_list = word_list.strip()
    if not word_list or not all(c.isalnum() or c in "-_" for c in word_list):
        raise ValueError("Name the headword list as its file is named, e.g. all.")
    if account == CODEX_POOL and word_list not in ("names", "booknames"):
        raise ValueError("Choose names or booknames for Astra.")
    limit = ASTRA_MAX_WORKERS if account == CODEX_POOL else MAX_WORKERS
    if not 1 <= workers <= limit:
        raise ValueError(f"A writer has 1 to {limit} workers.")
    if not 1 <= pause_at_percent <= 100:
        raise ValueError("Pause the writer at 1 to 100 percent of the five-hour window.")
    served = {CODEX_POOL: (ASTRA,), GEMINI_ACCOUNT: GEMINI_MODELS}.get(account, MODELS)
    if model not in served or effort not in EFFORTS:
        raise ValueError(
            f"Choose an effort from the list and a model {account} serves: {', '.join(served)}."
        )
    if LexiconWriter.objects.filter(language=language, word_list=word_list).exists():
        raise ValueError(
            f"A writer for the {language} list {word_list} exists already: "
            "two would write the same words."
        )
    return LexiconWriter.objects.create(
        account=account,
        language=language,
        word_list=word_list,
        workers=workers,
        pause_at_percent=pause_at_percent,
        model=model,
        effort=effort,
        changed_by=by[:150],
    )


def set_running(writer: LexiconWriter, running: bool, *, by: str) -> None:
    writer.running = running
    writer.changed_by = by[:150]
    writer.save(update_fields=["running", "changed_by", "updated_at"])


def list_grew(language: str, word_list: str) -> int:
    """Switch on again the writer that had finished this list, now that it holds new words.

    A writer that reached the end of its list switched itself off and its last line is "done".
    One the owner stopped on the way ends in another line and stays off.
    """

    return LexiconWriter.objects.filter(
        language=language, word_list=word_list, running=False, last_line="done"
    ).update(running=True, changed_by="its list grew", updated_at=timezone.now())


def request_publish(*, target: str, languages: str = "", by: str = "") -> LexiconPublishRun:
    """Queue an ingest + publish pass to ``target`` for the host timer to pick up."""

    offered = publish_targets()
    if target not in offered:
        raise ValueError(
            f"This machine publishes to {', '.join(offered) or 'no backend'}; "
            "staging and production are filled from the Oracle host."
        )
    cleaned_langs = [lang.strip() for lang in languages.split(",") if lang.strip()]
    bad = [lang for lang in cleaned_langs if lang not in LANGUAGES]
    if bad:
        raise ValueError(f"Unknown language(s): {', '.join(bad)}.")
    close_stopped_publishes()
    if LexiconPublishRun.objects.filter(
        target=target,
        status__in=[LexiconPublishRun.Status.QUEUED, LexiconPublishRun.Status.RUNNING],
    ).exists():
        raise ValueError(f"A publish run to {target} is already queued or running.")
    return LexiconPublishRun.objects.create(
        target=target,
        languages=",".join(cleaned_langs),
        requested_by=by[:150],
    )


def publish_targets() -> tuple[str, ...]:
    """Where this machine's page publishes entries (``LEXICON_PUBLISH_TARGETS``): ``local`` is
    a scratch dictionary on this machine, ``dictionary`` the deployed one."""

    return tuple(name for name in PUBLISH_TARGETS if name in settings.LEXICON_PUBLISH_TARGETS)


def publish_summary() -> dict:
    """Latest publish run per target this machine's page offers."""

    offered = publish_targets()
    if not offered:
        return {}
    latest = {}
    for target in PUBLISH_TARGETS:
        latest[target] = LexiconPublishRun.objects.filter(target=target).first()
    return {
        "targets": [
            {
                "name": target,
                "label": target.capitalize(),
                "run": latest[target],
                "in_flight": bool(
                    latest[target]
                    and latest[target].status
                    in (LexiconPublishRun.Status.QUEUED, LexiconPublishRun.Status.RUNNING)
                ),
            }
            for target in offered
        ],
        # the host's timer publishes what is new by itself; a press sends everything again
        "automatic": "local" not in offered,
    }


# ---------------------------------------------------------------------------------- on the host

Runner = Callable[..., subprocess.CompletedProcess]


def checkout_dir() -> Path:
    return Path(settings.LEXICON_CHECKOUT_DIR).expanduser().resolve()


def log_path(writer_id: int) -> Path:
    return checkout_dir() / "lexicon" / "out" / "logs" / f"writer-{writer_id}.log"


def unit_text() -> str:
    """The writers' systemd template, for this checkout and this shell's PATH."""

    checkout = checkout_dir()
    config = Path.home() / ".config" / "almonium"
    command = " ".join(
        [
            "/usr/bin/systemd-inhibit --what=sleep:idle",
            f'--who={SERVICE}-%i --why="dictionary entries" --mode=block',
            # which writer and how it is asked are the row's (env_text): $ARGS is split into words
            f"{checkout}/.venv/bin/python lexicon/${{SCRIPT}} $ARGS",
        ]
    )
    return f"""[Unit]
Description=Almonium dictionary: entry writer %i, set on the studio's Operations page

[Service]
WorkingDirectory={checkout}
Environment=PATH={os.environ.get("PATH", "/usr/bin:/bin")}
EnvironmentFile={config}/lexicon-writer-%i.env
ExecStart={command}
StandardOutput=append:{checkout}/lexicon/out/logs/writer-%i.log
StandardError=inherit
# a writer waits out plan limits itself; it ends only at the end of its list or on a crash
Restart=on-failure
RestartSec=60
# a stop cuts the words in flight; they are written again on the next start
TimeoutStopSec=20
"""


def gemini_folder(writer: LexiconWriter) -> str:
    """Where a writer on Google's plan keeps its entries: one folder a model and effort.

    A folder ``review-*`` that the writers know as written for the dictionary
    (``--for-dictionary``): no ingest reads it yet, and no other writer buys its words again.
    """

    short = writer.model.removeprefix("gemini-4-").removeprefix("claude-").removesuffix("-5-5")
    return f"review-writer-agy-{short}-{writer.effort}-healthy"


def gateway_lines() -> list[str]:
    """Where a writer hands its requests: this processor's API, answered by a running plan worker.

    Without these a writer starts ``manage.py ask`` for every word, seventeen seconds each
    before the model is asked. The secret is the one the product API uses here.
    """

    secret = os.environ.get("ALMONIUM_STUDIO_PUBLISHER_SECRET", "")
    # off until the owner turns it on: a changed environment file restarts a running writer,
    # and the plan workers must be running the code that answers such a request first
    if not secret or not settings.LEXICON_GATEWAY_URL:
        return []
    return [
        f"ALMONIUM_GATEWAY_URL={settings.LEXICON_GATEWAY_URL}",
        f"ALMONIUM_STUDIO_PUBLISHER_SECRET={secret}",
    ]


def env_text(writer: LexiconWriter) -> str:
    home = Path.home()
    run = (
        writer.book_runs.filter(finished_at=None).order_by("id").first()
        if writer.pk and writer.running
        else None
    )
    priority = f" --book-run {run.pk}" if run else ""
    if writer.account == CODEX_POOL:
        gateway = codex_gateway()
        if not gateway:
            return ""
        # An edition supplies its own mix of words. Only whole name lists use batches.
        mode = priority or " --batch-size 8"
        return "\n".join(
            [
                *gateway,
                "SCRIPT=seat_writer.py",
                f"ARGS=--seat codex:{ASTRA}:{writer.effort} --headwords {writer.word_list}"
                f" --langs {writer.language} --out review-writer-codex-astra-{writer.effort}-names"
                f" --for-dictionary --workers {writer.workers} --budget-usd 100000{mode}",
                "",
            ]
        )
    if writer.account == GEMINI_ACCOUNT:
        # the CLI has no meter a writer could pause on: it waits at the plan's wall instead
        return "\n".join(
            [
                *gateway_lines(),
                "SCRIPT=seat_writer.py",
                f"ARGS=--seat agy:{writer.model}:{writer.effort} --headwords {writer.word_list}"
                f" --langs {writer.language} --out {gemini_folder(writer)} --for-dictionary"
                f" --workers {writer.workers} --budget-usd 100000{priority}",
                "",
            ]
        )
    return "\n".join(
        [
            f"CLAUDE_CONFIG_DIR={home / writer.account}",
            *gateway_lines(),
            "SCRIPT=claude_code_writer.py",
            f"ARGS=--model {writer.model} --effort {writer.effort} --langs {writer.language}"
            f" --headwords {writer.word_list} --workers {writer.workers}"
            f" --pause-session {writer.pause_at_percent}{priority}",
            "",
        ]
    )


def _systemctl(runner: Runner, *args: str) -> subprocess.CompletedProcess:
    return runner(["systemctl", "--user", *args], capture_output=True, text=True, check=False)


def _state(runner: Runner, unit: str) -> str:
    """The service's state as systemd says it: active, activating, failed, inactive."""

    return _systemctl(runner, "is-active", unit).stdout.strip() or "inactive"


def _last_line(writer_id: int) -> str:
    path = log_path(writer_id)
    if not path.is_file():
        return ""
    with path.open("rb") as stream:
        stream.seek(max(0, path.stat().st_size - 4000))
        lines = [
            line for line in stream.read().decode("utf-8", "replace").splitlines() if line.strip()
        ]
    return lines[-1][:300] if lines else ""


def reconcile(*, runner: Runner = subprocess.run) -> list[str]:
    """Make the host's writer services match the page; what was done, one line each.

    A writer whose account is paused in the AI panel (manually or at its week/session
    limit) is stopped while the pause holds, and started again once the account is resumed.
    """

    from almonium_studio.catalog.models import PlanAccountPause
    from almonium_studio.spending.plan_pause import archived_accounts

    done = []
    systemd_dir = Path.home() / ".config" / "systemd" / "user"
    config = Path.home() / ".config" / "almonium"
    systemd_dir.mkdir(parents=True, exist_ok=True)
    config.mkdir(parents=True, exist_ok=True)
    unit_file = systemd_dir / UNIT
    if not unit_file.is_file() or unit_file.read_text() != unit_text():
        unit_file.write_text(unit_text())
        _systemctl(runner, "daemon-reload")
        done.append(f"wrote {UNIT}")
    log_path(0).parent.mkdir(parents=True, exist_ok=True)
    paused = set(PlanAccountPause.objects.values_list("provider", "account"))
    archived = archived_accounts()
    known = set()
    for writer in LexiconWriter.objects.all():
        unit = f"{SERVICE}@{writer.id}.service"
        # Codex writers belong to the production host reconciler only. A stale
        # row in a local database must never start a laptop writer.
        if writer.account == CODEX_POOL:
            continue
        known.add(unit)
        env_file = config / f"lexicon-writer-{writer.id}.env"
        changed = not env_file.is_file() or env_file.read_text() != env_text(writer)
        # given another list or language since it last ran: its "done" was for the old one
        retargeted = changed and env_file.is_file()
        if changed:
            env_file.write_text(env_text(writer))
            env_file.chmod(0o600)  # it carries this machine's API secret
        state = _state(runner, unit)
        last = _last_line(writer.id)
        key = (provider_of(writer.account), writer.account)
        account_archived = key in archived
        account_paused = key in paused
        if writer.running and not account_paused and not account_archived:
            if state == "inactive" and last == "done" and not retargeted:
                # the list is written: nothing to start again
                writer.running = False
                state = "finished"
                done.append(f"{unit}: finished its list")
            elif state not in ("active", "activating") or changed:
                _systemctl(runner, "restart" if changed and state == "active" else "start", unit)
                state = _state(runner, unit)
                done.append(f"{unit}: started ({state})")
        else:
            if state in ("active", "activating"):
                _systemctl(runner, "stop", unit)
                state = _state(runner, unit)
                if writer.running and account_archived:
                    reason = " (account archived)"
                elif writer.running and account_paused:
                    reason = " (account paused)"
                else:
                    reason = ""
                done.append(f"{unit}: stopped{reason}")
            if writer.running and account_archived:
                state = "account archived"
            elif writer.running and account_paused:
                state = "account paused"
        writer.state = state[:40]
        writer.last_line = last
        writer.checked_at = timezone.now()
        writer.save(update_fields=["running", "state", "last_line", "checked_at", "updated_at"])
    # a writer removed on the page is stopped and forgotten
    listed = _systemctl(runner, "list-units", "--all", "--plain", "--no-legend", f"{SERVICE}@*")
    for line in listed.stdout.splitlines():
        unit = line.split()[0] if line.split() else ""
        if unit.startswith(f"{SERVICE}@") and unit not in known:
            _systemctl(runner, "stop", unit)
            done.append(f"{unit}: stopped, its writer was removed")
    done.extend(reconcile_publishes(runner=runner))
    return done


def account_hold(account: str, paused: set, archived: set) -> str:
    """Codex chooses among open plans at call time. A single paused plan leaves others usable."""

    if account == CODEX_POOL:
        plans = {("codex", Path(home).name) for home in settings.CODEX_HOMES}
        if not codex_gateway():
            return "gateway unavailable"
        if not plans - archived:
            return "account archived"
        return "" if plans - archived - paused else "account paused"
    key = (provider_of(account), account)
    return "account archived" if key in archived else "account paused" if key in paused else ""


def desired() -> list[dict]:
    """What the page wants of each writer, for a host that cannot run this code itself.

    On the owner's machine ``reconcile`` runs on the host and acts. A deployed processor lives
    in containers and its host has no Django: there a small host program (infra:
    ``services/lexicon/reconcile-writers``) reads this list through ``docker exec``, makes
    systemd match it, and hands back what it found to ``record``. ``run`` is the page's switch
    with the account's pause and archive applied, as in ``reconcile``.
    """

    from almonium_studio.catalog.models import PlanAccountPause
    from almonium_studio.spending.plan_pause import archived_accounts

    paused = set(PlanAccountPause.objects.values_list("provider", "account"))
    archived = archived_accounts()
    wanted = []
    for writer in LexiconWriter.objects.order_by("id"):
        held = account_hold(writer.account, paused, archived)
        wanted.append(
            {
                "id": writer.id,
                "run": bool(writer.running and not held),
                "held": held if writer.running else "",
                "env": env_text(writer),
            }
        )
    return wanted


@transaction.atomic
def record(found: list[dict]) -> int:
    """Keep what the host found of each writer: its state, its last line, a list it finished."""

    kept = 0
    for one in sorted(found, key=lambda row: row.get("id") or 0):
        writer = (
            LexiconWriter.objects.select_for_update(no_key=True).filter(id=one.get("id")).first()
        )
        if writer is None:
            continue
        if one.get("finished") and not writer.book_runs.filter(finished_at=None).exists():
            writer.running = False
        writer.state = str(one.get("state") or "")[:40]
        writer.last_line = str(one.get("last_line") or "")[:300]
        writer.checked_at = timezone.now()
        writer.save(update_fields=["running", "state", "last_line", "checked_at", "updated_at"])
        kept += 1
    return kept


# The longest pass so far took 33 minutes; one that "runs" for longer than this has stopped.
PUBLISH_AT_MOST = timedelta(hours=3)


def close_stopped_publishes() -> int:
    """Close the publish passes whose program stopped under them; how many.

    A pass counted as running keeps the next one from starting, so one that was killed would
    otherwise stop all publishing until somebody noticed.
    """

    now = timezone.now()
    closed = LexiconPublishRun.objects.filter(
        status=LexiconPublishRun.Status.RUNNING, started_at__lt=now - PUBLISH_AT_MOST
    ).update(
        status=LexiconPublishRun.Status.FAILED,
        error="The program that ran this pass stopped; the next pass sends the same.",
        finished_at=now,
        updated_at=now,
    )
    if closed:
        logger.error("Closed %s dictionary publish(es) that stopped before their end.", closed)
    return closed


def publishes_wanted() -> list[dict]:
    """The publish passes asked for on the page and not yet run, oldest first.

    For a host that cannot run this code (see ``desired``): its program runs ingest and the
    publish itself and says how each went through ``record_publish``.
    """

    close_stopped_publishes()
    queued = LexiconPublishRun.objects.filter(status=LexiconPublishRun.Status.QUEUED)
    return [
        {"id": run.id, "target": run.target, "languages": run.languages}
        for run in queued.order_by("created_at")
        if run.target != LexiconPublishRun.Target.LOCAL
    ]


def record_publish(found: dict) -> int:
    """Keep how a publish pass on the host stands; the id of its row.

    With an ``id`` it is a pass the page asked for. Without one the host started it itself (its
    timer, after new entries arrived) and a row is made, so the page shows every pass.
    """

    if found.get("audit_only"):
        last = LexiconPublishRun.objects.filter(
            target=found.get("target"), finished_at__isnull=False
        ).first()
        if last is None:
            return 0
        last.audit = found["audit"]
        last.save(update_fields=["audit"])
        return last.id

    status = str(found.get("status") or "")
    if status not in (
        LexiconPublishRun.Status.RUNNING,
        LexiconPublishRun.Status.SUCCEEDED,
        LexiconPublishRun.Status.FAILED,
    ):
        raise ValueError(f"A pass on the host is running, succeeded or failed, not {status!r}.")
    run = LexiconPublishRun.objects.filter(id=found.get("id")).first() if found.get("id") else None
    if run is None:
        target = str(found.get("target") or "")
        if target not in PUBLISH_TARGETS:
            raise ValueError(f"Choose one of: {', '.join(PUBLISH_TARGETS)}.")
        run = LexiconPublishRun(
            target=target,
            languages=str(found.get("languages") or "")[:40],
            requested_by=str(found.get("by") or "the host's timer")[:150],
        )
    now = timezone.now()
    run.status = status
    run.started_at = run.started_at or now
    run.finished_at = None if status == LexiconPublishRun.Status.RUNNING else now
    run.accepted = int(found.get("accepted") or 0)
    run.rejected = int(found.get("rejected") or 0)
    run.audit = found.get("audit")
    run.last_line = str(found.get("last_line") or "")[:300]
    run.error = str(found.get("error") or "")[:1000]
    run.save()
    return run.id


def _target_env() -> dict[str, str]:
    """Read host-side target URLs and secrets from ~/.config/almonium/lexicon-targets.env."""

    path = Path.home() / ".config" / "almonium" / "lexicon-targets.env"
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        values[key.strip()] = val.strip().strip('"').strip("'")
    return values


def _target_config(target: str) -> tuple[str, str]:
    """Return ``(backend_url, secret)`` for ``target``; local may omit secret (.env fallback)."""

    env = {**_target_env(), **os.environ}
    prefix = f"LEXICON_{target.upper()}"
    url = env.get(f"{prefix}_URL", "").strip()
    secret = env.get(f"{prefix}_SECRET", "").strip()
    if not url:
        raise ValueError(
            f"Configure {prefix}_URL (and {prefix}_SECRET) in "
            "~/.config/almonium/lexicon-targets.env on the host."
        )
    if target != LexiconPublishRun.Target.LOCAL and not secret:
        raise ValueError(
            f"Configure {prefix}_SECRET in ~/.config/almonium/lexicon-targets.env on the host."
        )
    return url, secret


def _parse_publish_counts(output: str) -> tuple[int, int, str]:
    import re

    lines = [line.strip() for line in output.splitlines() if line.strip()]
    last_line = lines[-1][:300] if lines else ""
    accepted = rejected = 0
    for line in reversed(lines):
        match = re.search(r"(\d+)\s+accepted,\s+(\d+)\s+rejected", line)
        if match:
            accepted, rejected = int(match.group(1)), int(match.group(2))
            break
    return accepted, rejected, last_line


def _parse_clip_sync_count(output: str) -> int:
    import re

    total = 0
    for line in output.splitlines():
        match = re.match(r"^\|\s*[a-z]{2}\s*\|\s*\d+\s*\|\s*(\d+)\s*\|", line.strip())
        if match:
            total += int(match.group(1))
    return total


def reconcile_publishes(*, runner: Runner = subprocess.run) -> list[str]:
    """Run the oldest queued LexiconPublishRun: ingest_v4, publish_entries, then cached audio."""

    close_stopped_publishes()
    if LexiconPublishRun.objects.filter(status=LexiconPublishRun.Status.RUNNING).exists():
        return []
    run = (
        LexiconPublishRun.objects.filter(status=LexiconPublishRun.Status.QUEUED)
        .order_by("created_at")
        .first()
    )
    if run is None:
        return []
    run.status = LexiconPublishRun.Status.RUNNING
    run.started_at = timezone.now()
    run.error = ""
    run.save(update_fields=["status", "started_at", "error", "updated_at"])

    checkout = checkout_dir()
    python = str(checkout / ".venv" / "bin" / "python")
    langs_args = ["--langs", run.languages] if run.languages else []
    try:
        url, secret = _target_config(run.target)
        ingest = runner(
            [python, "lexicon/ingest_v4.py", *langs_args],
            cwd=checkout,
            capture_output=True,
            text=True,
            check=False,
        )
        if ingest.returncode != 0:
            detail = (ingest.stderr or ingest.stdout or "ingest_v4.py failed").strip()
            raise RuntimeError(f"ingest_v4.py failed: {detail[-500:]}")
        env = dict(os.environ)
        if secret:
            env["ALMONIUM_STUDIO_PUBLISHER_SECRET"] = secret
        publish = runner(
            [
                python,
                "lexicon/publish_entries.py",
                "--backend",
                url,
                *langs_args,
            ],
            cwd=checkout,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        combined = f"{publish.stdout or ''}\n{publish.stderr or ''}"
        accepted, rejected, last_line = _parse_publish_counts(combined)
        run.accepted = accepted
        run.rejected = rejected
        run.audit = next(
            (
                json.loads(line.removeprefix("Publication audit "))
                for line in combined.splitlines()
                if line.startswith("Publication audit ")
            ),
            None,
        )
        run.last_line = last_line
        if publish.returncode != 0:
            run.status = LexiconPublishRun.Status.FAILED
            run.error = combined.strip()[-1000:]
            note = (
                f"lexicon publish -> {run.target}: failed "
                f"({accepted} accepted, {rejected} rejected)"
            )
        else:
            target_langs = (
                [lang.strip() for lang in run.languages.split(",") if lang.strip()]
                if run.languages
                else list(LANGUAGES)
            )
            audio_langs = [lang for lang in target_langs if lang in VOICED_LANGUAGES]
            audio_dir = checkout / "lexicon" / "out" / "audio"
            clips_synced = 0
            if audio_langs and audio_dir.is_dir():
                clips = runner(
                    [
                        python,
                        "lexicon/render_clips.py",
                        "--cached-only",
                        "--backend",
                        url,
                        "--langs",
                        ",".join(audio_langs),
                    ],
                    cwd=checkout,
                    env=env,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                clips_out = f"{clips.stdout or ''}\n{clips.stderr or ''}"
                if clips.returncode != 0:
                    raise RuntimeError(
                        f"render_clips.py --cached-only failed: {clips_out.strip()[-500:]}"
                    )
                clips_synced = _parse_clip_sync_count(clips_out)
            run.status = LexiconPublishRun.Status.SUCCEEDED
            audio_note = f", {clips_synced} cached clips synced" if clips_synced else ""
            if audio_note:
                run.last_line = f"{last_line}{audio_note}"[:300]
            note = (
                f"lexicon publish -> {run.target}: {accepted} accepted, {rejected} rejected"
                f"{audio_note}"
            )
    except Exception as error:
        run.status = LexiconPublishRun.Status.FAILED
        run.error = str(error)[:1000]
        run.last_line = str(error)[:300]
        note = f"lexicon publish -> {run.target}: failed ({error})"
    run.finished_at = timezone.now()
    run.save(
        update_fields=[
            "status",
            "accepted",
            "rejected",
            "audit",
            "last_line",
            "error",
            "finished_at",
            "updated_at",
        ]
    )
    return [note]
