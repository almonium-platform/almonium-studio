"""Long books are made only on the owner's yes.

A production pays for every word of its source several times over: a level is the whole book
written again, read by the judges and audited, and a translation is the same. *Os Maias*
(211,819 words) came in with an overnight batch on 5 November 2026 with nobody weighing its
length, and by 25 December its B2 level alone had used a sixth of a Codex account's week.

So a source of more than ``LONG_BOOK_WORDS`` words gets no new production from anything that
runs by itself: the factory leaves it on the shelf and says on the dashboard that it waits.
The yes is given per book, by starting its production by hand: the tick on the edition's page,
or ``produce --long-book``. Work already started is finished whatever the length (a held
production started again, a written translation sent through its editors).
"""

from __future__ import annotations

from django.conf import settings

from almonium_studio.catalog.models import Edition


def is_long(edition: Edition) -> bool:
    return edition.word_count > settings.LONG_BOOK_WORDS


def refusal(edition: Edition) -> str:
    """Why a long book was not started, and how it is."""

    return (
        f"{edition.title} has {edition.word_count:,} words, over the limit of "
        f"{settings.LONG_BOOK_WORDS:,} (LONG_BOOK_WORDS). A book this long is made only on the "
        "owner's yes: tick the long-book box on its page, or pass --long-book to produce."
    )


def waiting_note(editions: list[Edition]) -> str:
    """One sentence for the dashboard naming the long books that wait for the yes."""

    if not editions:
        return ""
    named = ", ".join(f"{e.title} ({e.word_count:,} words)" for e in editions[:2])
    more = f" and {len(editions) - 2} more" if len(editions) > 2 else ""
    return f" Too long to start without your yes: {named}{more}."
