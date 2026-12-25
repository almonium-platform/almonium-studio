"""What the backups take in Backblaze B2, for the dashboard (docs/SYNC.md, Backups).

The laptop's backup job (``laptop-backup``) measures both restic repositories in the bucket
after each run, its own and the server's, and leaves the numbers in
``MEDIA_ROOT/_ops/backups.json``. This only reads that file: the web process holds no B2 key.
An environment where no job writes it shows nothing.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any

from django.conf import settings
from django.utils import timezone
from django.utils.dateparse import parse_datetime

STATUS_FILE = "_ops/backups.json"
# Backblaze B2 pay-as-you-go: the first 10 GB of storage are free, then $6.95 per TB a month
# (backblaze.com/cloud-storage/pricing, checked 3 December 2026)
FREE_BYTES = 10 * 10**9
USD_PER_TB_MONTH = 6.95
# the laptop's job runs once a day; a day and a half without one means it stopped
STALE_AFTER = timedelta(hours=36)


def gb(size: int) -> str:
    """A size in the decimal gigabytes B2 bills by (Django's filesizeformat counts in GiB)."""

    return f"{size / 10**9:.1f} GB"


def _when(value: Any) -> datetime | None:
    return parse_datetime(value) if isinstance(value, str) else None


def status() -> dict[str, Any] | None:
    """Each repository's stored size and latest snapshot, and the bucket's share of the free
    10 GB; None when no backup job has measured them here."""

    path = settings.MEDIA_ROOT / STATUS_FILE
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    now = timezone.now()
    repositories = []
    for row in data.get("repositories") or []:
        stats = row.get("stats") or {}
        latest = _when(row.get("latest"))
        repositories.append(
            {
                "name": row.get("name", ""),
                "label": row.get("label", ""),
                "stored": gb(int(stats.get("total_size") or 0)),
                "uncompressed": gb(int(stats.get("total_uncompressed_size") or 0)),
                "bytes": int(stats.get("total_size") or 0),
                "snapshots": int(stats.get("snapshots_count") or 0),
                "latest": latest,
                "stale": latest is None or now - latest > STALE_AFTER,
            }
        )
    stored = sum(row["bytes"] for row in repositories)
    over = max(0, stored - FREE_BYTES)
    measured_at = _when(data.get("measured_at"))
    return {
        "measured_at": measured_at,
        "stale": measured_at is None or now - measured_at > STALE_AFTER,
        "repositories": repositories,
        "stored": gb(stored),
        "free": gb(FREE_BYTES),
        "percent_of_free": round(100 * stored / FREE_BYTES),
        "monthly_usd": round(over / 10**12 * USD_PER_TB_MONTH, 2),
        "attention": any(row["stale"] for row in repositories),
    }
