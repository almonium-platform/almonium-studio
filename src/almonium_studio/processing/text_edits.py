"""Small edits to a paragraph, and where everything that pointed into it points afterwards."""

from __future__ import annotations

from typing import NamedTuple


class Edit(NamedTuple):
    """``new`` stands where ``start``..``end`` of the old text stood."""

    start: int
    end: int
    new: str = ""


def applied(text: str, edits: list[Edit]) -> str:
    out, cursor = [], 0
    for start, end, new in sorted(edits):
        if not cursor <= start <= end <= len(text):
            raise ValueError("Edits overlap or lie outside the text.")
        out += text[cursor:start], new
        cursor = end
    return "".join([*out, text[cursor:]])


def moved(edits: list[Edit], position: int) -> int:
    """Where ``position`` of the old text is in the new one; inside an edit, its nearest end.

    What is put in at ``position`` stands after it: a letter restored to the head of a sentence
    is the sentence's.
    """

    shift = 0
    for start, end, new in sorted(edits):
        if position <= start:
            break
        if position < end:
            return start + shift + min(position - start, len(new))
        shift += len(new) - (end - start)
    return position + shift


def moved_span(text: str, edits: list[Edit], start: int, end: int) -> tuple[int, int]:
    """A span of the old text in ``text``, the new one, without space at its ends."""

    start, end = moved(edits, start), moved(edits, end)
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    return start, end


def moved_sentences(block_id: str, text: str, edits: list[Edit], sentences: list[dict]):
    """The sentences of the edited paragraph, and which of the old ones nothing is left of."""

    kept, gone = [], set()
    for index, sentence in enumerate(sentences):
        start, end = moved_span(text, edits, sentence["start"], sentence["end"])
        if start == end:
            gone.add(index)
            continue
        kept.append({**sentence, "id": f"{block_id}.s{len(kept) + 1}", "start": start, "end": end})
    return kept, gone


def without_sentences(groups: list[dict], side: str, gone: set[int]) -> list[dict]:
    """Sentence links after the sentences ``gone`` left ``side``; the rest are numbered anew.

    A sentence whose whole partner is gone joins the link beside it, which is then no
    longer a certain one: every sentence stays in exactly one link.
    """

    if not gone:
        return groups
    other = "secondary" if side == "primary" else "primary"
    result, orphans = [], []
    for group in groups:
        left = [i - sum(g < i for g in gone) for i in group[side] if i not in gone]
        if left:
            result.append({**group, side: left, other: [*orphans, *group[other]]})
            if orphans:
                result[-1]["certain"] = False
            orphans = []
        elif result:
            result[-1] = {
                **result[-1],
                other: [*result[-1][other], *group[other]],
                "certain": False,
            }
        else:
            orphans += group[other]
    return [{**group, other: sorted(group[other])} for group in result]
