"""The dictionary's state for the Operations page's Entries tab.

The entries are written on the owner's machine by the scripts in ``lexicon/``, not by this
service, so nothing here is in the database: ``lexicon/lexicon_status.py`` sums the
entry files into one JSON file every quarter of an hour, and this reads it
(``LEXICON_STATUS_FILE``). Where no file is configured or written, the tab says so.
"""

from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from almonium_studio.ai.seats import versioned
from almonium_studio.catalog.discover_languages import DISCOVER_LANGUAGES

# A status older than this is shown as stale: the timer that writes it has stopped.
STALE = timedelta(hours=1)
# check_v4.py's names for its faults, as a reader of the page understands them
FAULT_NAMES = {
    "schema": "breaks the schema",
    "definition of N words": "definition too short or long",
    "example of N words": "example too short or long",
    "headword in definition": "headword in its definition",
    "formula": "dictionary formula",
}


def lexicon_status() -> dict | None:
    """The status as the page shows it, or None when there is none to read."""

    path = Path(settings.LEXICON_STATUS_FILE) if settings.LEXICON_STATUS_FILE else None
    if path is None or not path.is_file():
        return None
    try:
        raw = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    built = parse_datetime(raw.get("built_at") or "")
    languages, lists = [], []
    for row in raw.get("languages", []):
        entries = row.get("entries") or 0
        faults = row.get("faults") or {}
        for meter in row.get("lists") or []:
            lists.append(_list_meter(row["lang"], meter))
        languages.append(
            {
                **row,
                "name": DISCOVER_LANGUAGES.get(row["lang"].upper(), row["lang"]),
                "by_writer": [
                    {"writer": writer_label(name), "count": count}
                    for name, count in (row.get("by_writer") or {}).items()
                ],
                "fault_share": _percent(row.get("with_faults") or 0, entries),
                "faults": [
                    {
                        "name": FAULT_NAMES.get(kind, kind),
                        "count": count,
                        "share": _percent(count, entries),
                    }
                    for kind, count in faults.items()
                ],
                "queue_done": _percent(
                    (row.get("queue") or 0) - (row.get("queue_left") or 0), row.get("queue") or 0
                ),
            }
        )
    writers = [
        {
            **w,
            "label": writer_label(w["writer"]),
            "first": parse_datetime(w.get("first") or ""),
            "last": parse_datetime(w.get("last") or ""),
        }
        for w in raw.get("writers", [])
    ]
    totals = {
        key: sum(row.get(key) or 0 for row in raw.get("languages", []))
        for key in ("entries", "rejected", "last_day", "queue_left", "failed")
    }
    machines: dict[str, int] = {}
    for row in raw.get("languages", []):
        for machine, count in (row.get("by_machine") or {}).items():
            machines[machine] = machines.get(machine, 0) + count
    return {
        # where the entries were written: the machine each record names
        "machines": [
            {"name": MACHINE_NAMES.get(machine, machine), "count": count}
            for machine, count in sorted(machines.items(), key=lambda pair: -pair[1])
        ],
        "repair": _repair(raw.get("repair")),
        "sources": _sources(raw.get("sources")),
        "built_at": built,
        "stale": built is None or timezone.now() - built > STALE,
        "queue": raw.get("queue", ""),
        "languages": languages,
        "writers": writers,
        "totals": totals,
        # every healthy and rewrite list: its depth and how much of it has an entry
        "lists": lists,
        # the headword lists a writer can be given, by their name without the language
        "list_names": sorted(
            {name for names in (raw.get("lists") or {}).values() for name in names}
        ),
    }


# the host names the writers record (written_on), as the page says them
MACHINE_NAMES = {"yoga": "the laptop", "almonium": "the Oracle server", "cloud": "cloud sessions"}

# the outcomes of lexicon/repair_v4.py, in the order a reader wants them
REPAIR_OUTCOMES = (
    ("mended by a rule", "mended by a rule, free"),
    ("amended", "amended by a small call"),
    ("rewritten", "written again"),
    ("another writer's entry stands", "left: another writer has the word"),
    ("waiting", "waiting for a call"),
    ("given up", "given up"),
)


def _repair(raw: dict | None) -> dict | None:
    """What became of the written entries the schema does not allow, for the Entries section.

    ``missing`` are the words that are not in the dictionary because of it: waiting for a paid
    call, or given up after a rewrite that was broken too.
    """

    if not isinstance(raw, dict):
        return None
    total = raw.get("total") or {}
    return {
        "updated_at": parse_datetime(raw.get("updated_at") or ""),
        "outcomes": [
            {"label": label, "count": total[name]}
            for name, label in REPAIR_OUTCOMES
            if total.get(name)
        ],
        "found": sum(total.values()),
        "cost_usd": raw.get("cost_usd") or 0,
        "missing": [
            {
                "language": word.get("language", ""),
                "headword": word.get("headword", ""),
                "state": word.get("state", ""),
                "writer": writer_label(word.get("writer", "")),
                "why": word.get("why", ""),
            }
            for word in raw.get("not in the dictionary") or []
        ],
    }


# what lexicon/settle_v4.py --auto asks about, as the page says them
SOURCE_FACTS = {
    "gender": "gender",
    "plural": "plural",
    "stressed syllable": "stress",
    "transcription": "stress",
    "stress of a form": "stress of a form",
}


def _sources(raw: dict | None) -> dict | None:
    """What the dictionaries the server has tables of contradict in the written entries, and what
    became of each such fact, for the Entries section.

    ``disputed`` are the changes a second look proposed and the sources did not confirm: they are
    applied nowhere, and are the ones a person may want to read.
    """

    if not isinstance(raw, dict):
        return None
    total = raw.get("total") or {}
    return {
        "updated_at": parse_datetime(raw.get("updated_at") or ""),
        "waiting": total.get("waiting") or 0,
        "unasked": total.get("unasked") or 0,
        "no_answer": total.get("no answer") or 0,
        "corrected": total.get("corrected") or 0,
        "being_written": total.get("being written") or 0,
        "kept": total.get("kept") or 0,
        "disputed_count": total.get("disputed") or 0,
        "asked_today": raw.get("asked_today") or 0,
        "per_day": raw.get("per_day") or 0,
        "per_run": raw.get("per_run") or 0,
        "held": raw.get("held") or "",
        "cost_usd": raw.get("cost_usd") or 0,
        "languages": [
            {"language": language, "waiting": counts.get("waiting") or 0}
            for language, counts in (raw.get("languages") or {}).items()
            if counts.get("waiting")
        ],
        "disputed": [
            {
                "language": word.get("language", ""),
                "headword": word.get("headword", ""),
                "fact": SOURCE_FACTS.get(word.get("fact", ""), word.get("fact", "")),
                "was": word.get("was", ""),
                "now": word.get("now", ""),
                "why": word.get("why", ""),
            }
            for word in raw.get("disputed") or []
        ],
    }


def writer_label(directory: str) -> str:
    """A writer directory named the way the page names models: cc-claude-opus-5-5-v4 is
    "Opus 5.5 · v4", mend-claude-opus-5-5-v4 "Opus 5.5 mending · v4"."""

    name, _, prompt = directory.rpartition("-v")
    name = name or directory
    mending = name.startswith("mend-")
    for prefix in ("mend-", "cc-", "codex-"):
        name = name.removeprefix(prefix)
    for effort in ("-high", "-medium", "-low"):
        name = name.removesuffix(effort)
    model = versioned(name).replace("claude-", "")
    label = model[:1].upper() + model[1:]
    return f"{label}{' mending' if mending else ''}" + (f" · v{prompt}" if prompt.isdigit() else "")


def _list_meter(lang: str, meter: dict) -> dict:
    words, done = meter.get("words") or 0, meter.get("done") or 0
    return {
        **meter,
        "lang": lang,
        "key": f"{lang}:{meter['name']}",
        "left": words - done,
        "share": round(100 * done / words) if words else 0,
    }


def list_meter(status: dict | None, language: str, word_list: str) -> dict | None:
    """The meter of one writer's list, or None when the status does not count that list."""

    key = f"{language}:{word_list}"
    return next((m for m in (status or {}).get("lists", []) if m["key"] == key), None)


def _percent(part: int, whole: int) -> str:
    return f"{round(100 * part / whole)}%" if whole else "–"
