"""Put right, where it stands, a book whose paragraphs an older import got wrong.

Os Maias came in on 5 November 2026 from a file with no paragraph element: two line breaks
part its paragraphs, and inside one every line of the 1888 print is a line of the file. The
import of that day read 4,572 paragraphs as stanzas of verse, 86% of the novel, cut 667 more
in two where an empty page number stood between two lines, and read the songs the characters
sing as paragraphs of one line. A level may not rewrite verse, so the B2 failed on its first
"stanza"; by then three translations had been written, reviewed and linked from that text,
block for block.

Importing the book again would throw all of that away. This reads the stored file again with
today's rules, in memory, and holds the stored blocks against it by their words alone. Where
the two differ only in how the words are cut, the stored text is recut to match, in the
original and in every edition made from it, through ``text_cleanup.clean``: a paragraph
read as verse is a paragraph and its lines are joined, the pieces of a cut paragraph are one
paragraph, and the lines of a song are one stanza. No word changes, no model is asked, and
what was paid for stays filed under the text it was made from. Anything else the fresh
reading sees differently is reported and left alone.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

from django.db import transaction

from almonium_studio.catalog import book_lock
from almonium_studio.catalog.models import ContentBlock, Edition, TextQualityFinding
from almonium_studio.sources.recut import read_again
from almonium_studio.sources.text_cleanup import Cleaning, clean, lineage
from almonium_studio.spellings.spelling_mend import _QUOTES, _SOURCE_QUOTE, _standing

REASON = "paragraphs_read_again"
VERSE = ContentBlock.PROTECTED_VERSE
PARAGRAPH = ContentBlock.BlockType.PARAGRAPH.value
# A file that no longer holds this share of the stored text is not the same text cut another
# way: the stored book is left as it is.
MATERIAL_CHANGE_SHARE = 0.02
# How far ahead the two readings are searched for the place where they agree again.
_REACH = 80
_LINE_END = re.compile(r"[ \t]*\n[ \t]*")


@dataclass
class Plan:
    source: Edition
    stored: int = 0  # the stored blocks that hold words
    same: int = 0  # read today as they are stored
    kinds: dict[str, str] = field(default_factory=dict)  # block id -> the kind it is
    lines: set[str] = field(default_factory=set)  # blocks whose lines are one paragraph
    joins: list[tuple[str, list[str], str]] = field(default_factory=list)
    # stored blocks the file reads another way than this can mend, and ones it does not hold
    other: list[tuple[str, str]] = field(default_factory=list)
    missing: list[tuple[str, str]] = field(default_factory=list)
    new: list[str] = field(default_factory=list)  # in the file and not in the stored book

    @property
    def material_change(self) -> bool:
        return len(self.missing) / max(self.stored, 1) > MATERIAL_CHANGE_SHARE

    @property
    def nothing(self) -> bool:
        return not (self.kinds or self.lines or self.joins)


def _key(text: str) -> str:
    """The words of a block and nothing of how they are set."""

    return "".join(character for character in text.casefold() if character.isalnum())


def plan(source: Edition) -> Plan:
    """Read the stored file again and say what of the stored text it cuts another way."""

    if source.edition_type != Edition.EditionType.ORIGINAL or not source.source_file:
        raise ValueError(f"{source.slug} is not an original with its file.")
    artifact, _ = read_again(source)
    stored = [
        (block_id, kind, _key(text), text)
        for block_id, kind, text in source.blocks.order_by(
            "chapter__sequence", "sequence"
        ).values_list("block_id", "block_type", "text")
        if _key(text)
    ]
    fresh = [
        (block.type.value, _key(block.text), block.text)
        for block in artifact.blocks
        if _key(block.text)
    ]
    found = Plan(source=source, stored=len(stored))
    here = there = 0
    while here < len(stored) and there < len(fresh):
        block_id, kind, words, text = stored[here]
        now, fresh_words, fresh_text = fresh[there]
        if words == fresh_words:
            _one(found, block_id, kind, text, now, fresh_text)
            here, there = here + 1, there + 1
            continue
        pieces = _pieces(stored, here, fresh_words)
        if pieces and _whole(found, stored[here : here + pieces], now, fresh_text):
            here, there = here + pieces, there + 1
            continue
        # where the two agree again: the file holds matter the stored book was cleaned of,
        # or the stored book holds something the file does not
        ahead = next(
            (
                place
                for place in range(there + 1, min(there + _REACH, len(fresh)))
                if fresh[place][1].startswith(words)
            ),
            None,
        )
        back = next(
            (
                place
                for place in range(here + 1, min(here + _REACH, len(stored)))
                if fresh_words.startswith(stored[place][2])
            ),
            None,
        )
        if ahead is not None and (back is None or ahead - there <= back - here):
            found.new += [fresh[place][2][:80] for place in range(there, ahead)]
            there = ahead
        elif back is not None:
            found.missing += [
                (stored[place][0], stored[place][3][:80]) for place in range(here, back)
            ]
            here = back
        else:
            found.missing.append((block_id, text[:80]))
            found.new.append(fresh_text[:80])
            here, there = here + 1, there + 1
    found.missing += [(block[0], block[3][:80]) for block in stored[here:]]
    found.new += [block[2][:80] for block in fresh[there:]]
    return found


def _one(found: Plan, block_id: str, kind: str, text: str, now: str, fresh_text: str) -> None:
    """A stored block the file reads as one block too."""

    if kind == now:
        if kind in VERSE or "\n" not in text:
            found.same += 1
        else:
            found.lines.add(block_id)
    elif kind in VERSE and now == PARAGRAPH:
        found.kinds[block_id] = now
        found.lines.add(block_id)
    elif kind == PARAGRAPH and now in VERSE and "\n" not in fresh_text:
        found.kinds[block_id] = now
    else:
        found.other.append((block_id, f"{kind}, read today as {now}"))


def _pieces(stored: list, here: int, whole: str) -> int:
    """How many stored blocks from ``here`` on are together the words ``whole``; 0 for none."""

    words, place = "", here
    while place < len(stored) and len(words) < len(whole):
        if not whole.startswith(words + stored[place][2]):
            return 0
        words += stored[place][2]
        place += 1
    return place - here if words == whole and place - here > 1 else 0


def _whole(found: Plan, pieces: list, now: str, fresh_text: str) -> bool:
    """Stored blocks the file reads as one: a paragraph cut in pieces, or the lines of a
    stanza. Whether this can put them together."""

    head, tails = pieces[0][0], [piece[0] for piece in pieces[1:]]
    if now == PARAGRAPH:
        found.joins.append((head, tails, " "))
        found.lines.update(piece[0] for piece in pieces)
    elif now in VERSE:
        # each piece must be whole lines of the stanza, or its line ends cannot be told
        ends, words = set(), ""
        for line in fresh_text.split("\n"):
            words += _key(line)
            ends.add(len(words))
        words = ""
        for piece in pieces:
            words += piece[2]
            if len(words) not in ends:
                found.other += [(piece[0], "lines of verse cut otherwise") for piece in pieces]
                return True
        found.joins.append((head, tails, "\n"))
    else:
        found.other += [(piece[0], f"a piece of one {now}") for piece in pieces]
        return True
    if pieces[0][1] != now:
        found.kinds[head] = now
    return True


def _unwrapped(text: str) -> str:
    return _LINE_END.sub(" ", text)


def _keep_findings(family: list[Edition], lines: set[str]) -> int:
    """What the open findings quote of a paragraph whose lines are joined, with its lines
    joined: a finding whose words are no longer in the text would be retired."""

    kept = 0
    for finding in TextQualityFinding.objects.filter(
        edition__in=family, status=TextQualityFinding.Status.OPEN, block__block_id__in=lines
    ):
        evidence = dict(finding.evidence or {})
        for key in (*_QUOTES, _SOURCE_QUOTE):
            if isinstance(evidence.get(key), str):
                evidence[key] = _unwrapped(evidence[key])
        was = (finding.evidence, finding.original_text, finding.suggested_text)
        finding.evidence = evidence
        finding.original_text = _unwrapped(finding.original_text)
        finding.suggested_text = _unwrapped(finding.suggested_text)
        if was != (finding.evidence, finding.original_text, finding.suggested_text):
            finding.save(
                update_fields=["evidence", "original_text", "suggested_text", "updated_at"]
            )
            kept += 1
    return kept


def mend(source: Edition, *, apply: bool = False) -> tuple[Plan, Counter]:
    """Recut the stored text of ``source`` and of every edition made from it as the file is
    read today. A preview does all of it and takes it back.

    Raises ``ValueError`` with the reason where the book cannot be changed without a loss;
    nothing has been changed then. The clean-up refuses what would cost a published edition
    anything; on top of that every edition must stand after the mend as it stood before it:
    status, level, sign-off, audit and whether it can be published.
    """

    found = plan(source)
    if found.material_change:
        raise ValueError(
            f"The file no longer holds {len(found.missing)} of the {found.stored} stored "
            f"blocks of {source.slug}; it is not the same text cut another way."
        )
    if found.nothing:
        return found, Counter()
    with transaction.atomic():
        book_lock.take(source)
        family = lineage(source)
        levels = [
            edition.slug
            for edition in family
            if edition.edition_type == Edition.EditionType.ADAPTATION
        ]
        if levels and found.kinds:
            # a level keeps verse word for word and rewrites paragraphs: one written while
            # the two were mixed up kept what it should have rewritten, or rewrote a song
            raise ValueError(
                f"{', '.join(levels)} was written from the text as it was read then; "
                "withdraw it, mend the book and write the level again."
            )
        before = {edition.pk: _standing(edition) for edition in family}
        edits = {
            pk: [(line.start(), line.end(), " ") for line in _LINE_END.finditer(text)]
            for pk, text in ContentBlock.objects.filter(
                edition__in=family, block_id__in=found.lines, text__contains="\n"
            ).values_list("pk", "text")
        }
        kept = _keep_findings(family, found.lines)
        counts = clean(
            source,
            Cleaning(reason=REASON, edits=edits, kinds=found.kinds, joins=found.joins),
            apply=True,
        )
        counts["open findings kept"] = kept
        for edition in family:
            after = _standing(edition)
            lost = {
                key: (was, after[key])
                for key, was in before[edition.pk].items()
                if was != after[key]
            }
            if lost:
                key, (was, now) = next(iter(lost.items()))
                raise ValueError(
                    f"{edition.slug} would lose its standing ({key}: {was!r} to {now!r})."
                )
        if not apply:
            transaction.set_rollback(True)
    return found, counts
