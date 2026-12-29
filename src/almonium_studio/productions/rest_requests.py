"""Readers who read the first chapter of a level and asked for the rest of the book.

A level published as its first chapter (``levels/samples.py``) is written whole when somebody
wants it. The product API keeps the requests, because it knows the readers; it is asked for the
list, most readers first, and told nothing back: it settles a request itself when the whole
book arrives at the sample's address.
"""

from __future__ import annotations

import logging
from typing import Any

from django.utils.dateparse import parse_datetime

from almonium_studio.catalog.models import Edition, PipelineRun
from almonium_studio.publishing.publication import PublicationError, _signed_post

logger = logging.getLogger(__name__)

REQUESTS_PATH = "/internal/books/samples/requests"
# who started the production of a book readers asked for the rest of (its summary's origin)
REST = "rest"


def requested() -> list[dict[str, Any]]:
    """The samples somebody asked for the rest of, most readers first, as the product API has
    them. Raises ``PublicationError`` when it cannot be asked."""

    from almonium_studio.levels.adaptation_quality import adaptation_target

    answer = _signed_post(REQUESTS_PATH, {}, failure="The readers' requests could not be read")
    asked = {row["editionSlug"]: row for row in answer or []} if isinstance(answer, list) else {}
    found = Edition.objects.filter(
        slug__in=asked, sample=True, source_edition__isnull=False
    ).select_related("work", "source_edition")
    rows = []
    for sample in found:
        row = asked[sample.slug]
        level = adaptation_target(sample)
        rows.append(
            {
                "sample": sample,
                "source": sample.source_edition,
                "level": level,
                "readers": int(row.get("readers") or 0),
                "since": parse_datetime(row.get("firstAskedAt") or ""),
                "production": whole_production(sample.source_edition, level),
            }
        )
    return sorted(rows, key=lambda row: (-row["readers"], row["sample"].slug))


def whole_production(source: Edition, level: str) -> PipelineRun | None:
    """The newest production that makes or made this level of the book whole."""

    from almonium_studio.productions.production import VERSION

    runs = source.pipeline_runs.filter(processor_version=VERSION).order_by("-created_at")
    return next(
        (
            run
            for run in runs
            if level in (run.summary.get("levels") or []) and not run.summary.get("sample")
        ),
        None,
    )


def start_requested() -> Edition | None:
    """Start the whole level most readers asked for, or return ``None``.

    One a tick, like every book the factory starts. A level tried once is not tried again by
    itself, whatever came of it: what stopped it is a person's to look at. A book that may not
    be started (too long, marked "no more spending", already in production) is passed over, so
    it does not keep the next one waiting.
    """

    from almonium_studio.productions.production import ACTIVE, VERSION, queue_production

    try:
        rows = requested()
    except PublicationError as error:
        logger.warning("%s", error)
        return None
    for row in rows:
        source = row["source"]
        if row["production"] is not None or not row["level"]:
            continue
        if source.pipeline_runs.filter(processor_version=VERSION, status__in=ACTIVE).exists():
            continue  # the production under way would be returned in place of this one
        try:
            queue_production(source.id, [row["level"]], origin=REST)
        except ValueError as error:
            logger.info("The rest of %s is not started: %s", row["sample"].slug, error)
            continue
        return row["sample"]
    return None
