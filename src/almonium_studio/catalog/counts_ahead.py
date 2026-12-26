"""An edition's two counts, its words and its spelling, read once for a whole list.

The publication key of one edition asks for both (``publishing/gate.publication_input_hash``).
The dashboard computes that key for every published edition, which was two queries for each
book of the library. A list reads them here first; an edition nobody read ahead for is asked
about as before.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from almonium_studio.catalog.models import Edition, EditionArtifact

_ATTRIBUTE = "_counts_read_ahead"


@dataclass(frozen=True)
class Counts:
    vocabulary: dict[str, Any] | None = None
    spelling: dict[str, Any] | None = None


def read_for(editions: Iterable[Edition]) -> None:
    """Read both counts of these editions, and leave them on the instances given.

    For a page that only reads: a count made afterwards is not seen by these instances.
    """

    editions = list(editions)
    found = {}
    for field, kind, value in (
        ("vocabulary", EditionArtifact.Kind.WORD_COUNTS, "payload__profile"),
        ("spelling", EditionArtifact.Kind.SPELLING, "payload"),
    ):
        rows = (
            EditionArtifact.objects.filter(edition__in=editions, kind=kind, is_current=True)
            .order_by("-created_at")
            .values_list("edition_id", value)
        )
        newest = found[field] = {}
        for edition_id, count in rows:
            newest.setdefault(edition_id, count)
    for edition in editions:
        counts = Counts(found["vocabulary"].get(edition.id), found["spelling"].get(edition.id))
        setattr(edition, _ATTRIBUTE, counts)


def read(edition: Edition) -> Counts | None:
    return edition.__dict__.get(_ATTRIBUTE)
