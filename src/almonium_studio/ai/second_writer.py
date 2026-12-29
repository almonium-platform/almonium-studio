"""Who writes a passage its writer refuses, for a level and for a translation alike.

GPT's content filter declined chapters of Die Verwandlung (24 December 2026, the French
translation) and of Der Prozess (25 December 2026, the B2). A refusal is one provider's rule,
not the text's fault, so the second writer is always another provider's.
"""

from __future__ import annotations

import re

from django.conf import settings

from almonium_studio.ai import gateway
from almonium_studio.ai.seats import Seat

# A mangled or late passage is asked over its halves, then its quarters, before its writer is
# given up on. A refused one is halved down to the paragraph.
SPLIT_DEPTH = 2
# What a run says first when every writer has failed at a passage. The rest is written by
# then; the production holds the book with these words and does not start it once more.
UNWRITTEN = "No writer could write"
# A model that will not write one paragraph writes the rest of the passage and leaves a line
# about it where the paragraph belongs: "[Sexualisierte Darstellung einer Minderjährigen
# ausgelassen.]", "[No puedo traducir este pasaje sexual explícito que involucra a una
# menor.]". GPT did so to 25 paragraphs of O Cortiço, chapter XI, in German and Spanish
# (25 November 2026); the answers passed every check and were published. The line comes in
# any language, so it is told by its shape: the whole paragraph in one pair of square brackets,
# with at most marks around it (a correction written over a sentence keeps its full stop).
_MARKS = r"(?:[^\w\[\]]|_)*"
_NOTE = re.compile(rf"{_MARKS}\[[^\[\]]+\]{_MARKS}", re.DOTALL)


def note_in_place(text: str, original: str) -> bool:
    """Whether ``text`` is a writer's line about a paragraph, standing where the paragraph
    belongs. A paragraph the book itself prints in brackets ("[Illustration]") is not one."""

    return bool(_NOTE.fullmatch(text.strip())) and not _NOTE.fullmatch(original.strip())


def with_second(first: Seat) -> list[Seat]:
    """The writer, and the one asked where it will not write, if that one can be called here."""

    if not settings.SECOND_WRITER:
        return [first]
    second = gateway.route(settings.SECOND_WRITER)
    if second.provider == first.provider or gateway.unavailable(second):
        return [first]
    return [first, second]
