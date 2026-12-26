"""One writer of a book's text at a time.

A book's text is its paragraphs and its chapters, in every edition. Whatever changes them, or
locks them to read them whole, or locks more than one edition, first takes the book's lock:

    with transaction.atomic():
        book_lock.take(edition)
        ...

Until 26 December 2026 the writers kept apart by locking rows in an agreed order (an
edition's paragraphs by id, then editions by id, then chapters). Nothing held the order: a
sentence split that updated paragraphs as it found them met a reading of the whole book 88
times in one day, and PostgreSQL aborted one of the two each time (31 jobs failed and one
level was held). Reading every place that locks found more of the kind: paragraphs taken in
page order, in no order at all, two editions taken source first where another takes them by
id. With one lock for the book, taken before anything else, the order of what follows cannot
matter: whoever waits for the lock holds nothing another could be waiting for.

The lock is PostgreSQL's advisory lock of the transaction, on the book's work: it goes when
the transaction ends, it is no row, so no update and no commit ever waits for it by
accident, and it is the same lock for all editions of the book, since a level, a translation
and their original are written together. The row locks stay as they were.

It must be the first thing the transaction does. One that already holds a row and then
waited for the book could itself close a circle (this one holds the row and waits for the
book, the holder of the book waits for the row). So a late call never waits: it takes the
lock where it is free, and where another transaction holds it, it says so in the log and
goes on as it did before there was a lock. ``tests/conftest.py`` fails a test in which code
under ``src`` changes a paragraph or a chapter without the lock, or asks for it after it
has written.
"""

from __future__ import annotations

import hashlib
import logging
import uuid

from django.db import connection

logger = logging.getLogger(__name__)

# One book's lock, in one statement. A transaction that has locked or written no row has no
# transaction number yet: it waits for the lock. One that has takes the lock only if it is
# free (or its own already), and never waits for it.
_TAKE = """
    SELECT CASE
        WHEN pg_current_xact_id_if_assigned() IS NULL
            THEN (SELECT true FROM pg_advisory_xact_lock(%(key)s::bigint))
        ELSE pg_try_advisory_xact_lock(%(key)s::bigint)
    END
"""


def take(*editions) -> None:
    """Take the lock of the book of each edition, given as the edition or as its id."""

    from almonium_studio.catalog.models import Edition

    works = {edition.work_id for edition in editions if isinstance(edition, Edition)}
    ids = [edition for edition in editions if edition and not isinstance(edition, Edition)]
    if ids:
        works.update(Edition.objects.filter(pk__in=ids).values_list("work_id", flat=True))
    take_works(*works)


def take_works(*works) -> None:
    """Take the lock of each book, given as its work or the work's id.

    Several are taken in one order whatever order they are named in, so two transactions
    that each need two books cannot wait for each other.
    """

    keys = sorted({_key(getattr(work, "pk", work)) for work in works if work})
    if keys:
        _take(keys)


def _key(work_id) -> int:
    digest = hashlib.sha256(f"book:{uuid.UUID(str(work_id))}".encode()).digest()
    return int.from_bytes(digest[:8], "big", signed=True)


def _take(keys: list[int]) -> None:
    if connection.vendor != "postgresql":
        return  # SQLite, in the tests: one writer at a time for the whole database
    if not connection.in_atomic_block:
        logger.warning("A book's lock was asked for outside a transaction; nothing is locked.")
        return
    with connection.cursor() as cursor:
        for key in keys:
            cursor.execute(_TAKE, {"key": key})
            if not cursor.fetchone()[0]:
                # stack_info names the caller: the place to move the call up from
                logger.warning(
                    "A book's lock was asked for after the transaction had locked or written "
                    "a row, and another transaction holds it; this one goes on without it.",
                    stack_info=True,
                )
                return
