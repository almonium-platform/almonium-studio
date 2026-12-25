"""A paragraph that is a row of marks and nothing else: a scene break or a dotted line.

A printer shows that the story moves on with a rule, and a digitiser who has no rule types
one: ``* * * * *``, a lone ``*``, or, in German editions, a row of dashes (*Der Golem*, 104
of them). A row of dots is a different thing, the author's own line for a silence or for
time that passes: in *Voyage au centre de la terre* one stands between every two lines
shouted across the cavern. Counted on 25 December 2026, 341 such paragraphs stood in 17 of
the 119 originals, and every level and translation made from them held a copy.

So there are two standard marks and no others. Asterisks and dashes are the scene break,
the same block a ruled line makes (``BlockType.SEPARATOR``); dots are that block with
``attributes["mark"] == "dots"``, which the reader draws as one dotted line. A new book is
written that way at import (``BlockBuilder.add``). A book made before keeps its
paragraph, because the fingerprints of its alignment, word list and analyses take in its
blocks: its page is given the mark when it is served (``publishing/scene_breaks.py``), and
the translator is not shown the row (``translations/ai_translation.py``).

A row is one kind of mark with spaces between. Speech made of marks (``—¡…!``) is two
kinds; a lone ``…`` or ``—`` is a reply nobody spoke, so dots need five and dashes three.
"""

from __future__ import annotations

import re

BREAK = "break"
DOTS = "dots"

_SPACE = r"\s\u00a0\u2009\u202f"
_ASTERISKS = re.compile(rf"[*\u2217\u2042{_SPACE}]+")
_DASHES = re.compile(rf"[-\u2010-\u2015{_SPACE}]+")
_DOTS = re.compile(rf"[.\u2026\u00b7{_SPACE}]+")
_NOT_A_MARK = re.compile(rf"[{_SPACE}]")
# the longest row found was 39 characters; a paragraph of marks longer than this is a table
LONGEST = 80
FEWEST_DASHES = 3
FEWEST_DOTS = 5
# the kinds of block a row was imported as; a line of dots inside a poem is the poem's
ROW_TYPES = frozenset({"paragraph", "dialogue", "blockquote", "letter", "epigraph"})


def kind(text: str) -> str | None:
    """``BREAK`` for a row of asterisks or dashes, ``DOTS`` for a row of dots, else None."""

    row = text.strip()
    if not row or len(row) > LONGEST:
        return None
    marks = len(_NOT_A_MARK.sub("", row))
    if _ASTERISKS.fullmatch(row):
        return BREAK
    if _DASHES.fullmatch(row):
        return BREAK if marks >= FEWEST_DASHES else None
    if _DOTS.fullmatch(row):
        return DOTS if marks >= FEWEST_DOTS else None
    return None


def kind_of(block_type: str, text: str) -> str | None:
    """The mark a stored or imported block is, by its type and its text."""

    return kind(text) if block_type in ROW_TYPES else None
