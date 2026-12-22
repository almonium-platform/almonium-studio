"""Build the table of British and American spellings from VarCon.

VarCon (Variant Conversion Info, Kevin Atkinson and Benjamin Titze,
http://wordlist.aspell.net/) lists every form of every English word that is
spelled differently on the two sides of the Atlantic, and marks the words whose
spelling depends on what they mean. Its file is not kept here; the table made
from it is (``spelling_en.tsv``), and this module is how to make it again:

    .venv/bin/python -m almonium_studio.processing.spelling_table varcon.txt

A word goes into the table only when the other side does not write it at all,
and it goes to the one spelling that side prefers. What is left out:

- entries VarCon never checked and rare words (``ernest`` to ``renest`` is in
  its unchecked part), by ``KEPT_LEVEL``;
- a word whose spelling depends on its meaning (``tire`` the wheel is ``tyre``,
  ``tire`` the fatigue is not), and every form of such a word, so that
  ``prized`` does not become ``prised``;
- a rare or archaic sense, which must not make a common word doubtful;
- word choices that VarCon lists beside spellings (``amongst``, ``afterward``),
  by ``NOT_SPELLING`` and ``DROPPED``: a British publisher of The Great Gatsby
  changed 5 of its 52 ``toward`` and none of its ``afterward``;
- possessives, which the reader of the table derives from the word.
"""

from __future__ import annotations

import re
import sys
from collections import defaultdict
from pathlib import Path

TABLE = Path(__file__).with_name("spelling_en.tsv")
# "Can be found in the dictionary" is 70 and below in VarCon's own scale; its
# level 70 still holds ``et`` to ``aet``, so the unchecked part stops at 60.
KEPT_LEVEL = 60
ACCEPTED = {"", ".", "v"}
NOT_SPELLING = re.compile(r"(wards?|^amongst|^whilst|^amidst)$")
# Pairs VarCon lists that are another word, a different plural, a verb form, or a
# spelling both sides write or wrote: Irish whiskey keeps its e in London, "all
# for naught" is English everywhere, Mom does not become Mum, Huck Finn says
# "learnt", and Jane Austen wrote "acknowledgment".
DROPPED = frozenset(
    [
        "arse",
        "arses",
        "mom",
        "moms",
        "mommy",
        "mommies",
        "nite",
        "nites",
        "thru",
        "perv",
        "prev",
        "tsar",
        "tsars",
        "tzar",
        "tzars",
        "spelt",
        "learnt",
        "dreamt",
        "spilt",
        "spoilt",
        "aunty",
        "naught",
        "naughts",
        "whiskey",
        "whiskeys",
        "acknowledgment",
        "acknowledgments",
        "peddler",
        "peddlers",
        "nanogrammes",
        "esophaguses",
        "oesophaguses",
    ]
)
WORD = re.compile(r"[a-z]+")
NOTICE = """\
# British and American spellings, one word a line: the side that reads the
# word (us or gb), the word as the other side writes it, the word as this side
# writes it. Made by almonium_studio/processing/spelling_table.py from VarCon;
# do not edit by hand.
#
# VarCon is Copyright 2000-2020 by Kevin Atkinson and Benjamin Titze.
# Permission to use, copy, modify, distribute and sell this array, the
# associated software, and its documentation for any purpose is hereby
# granted without fee, provided that the above copyright notice appears in
# all copies and that both that copyright notice and this permission notice
# appear in supporting documentation. Kevin Atkinson makes no representations
# about the suitability of this array for any purpose. It is provided "as is"
# without express or implied warranty.
"""


def _lines(text: str):
    """Each data line as (cluster, group, level, checked, entries, archaic)."""

    cluster, level, checked = "", 99, False
    for raw in text.splitlines():
        if not raw.strip() or raw.lstrip().startswith("##"):
            continue
        if raw.startswith("#"):
            cluster = raw
            found = re.search(r"\(level (\d+)\)", raw)
            level = int(found.group(1)) if found else 99
            checked = "<verified>" in raw
            continue
        body, _, note = raw.split(" # ")[0].partition(" | ")
        entries = []
        for part in body.split(" / "):
            tags, separator, word = part.partition(": ")
            if separator:
                entries.append(
                    (word.strip(), {tag[0]: tag[1:] for tag in tags.split() if not tag.isdigit()})
                )
        # a note that only says "this line is a plural" does not start a new sense
        group = re.sub(r"\s*\|?\s*--.*$", "", note).strip()
        yield cluster, group, level, checked, entries, "(-)" in note


def _british(tags: dict[str, str]) -> str | None:
    """How British writing takes a word: the better of its -ise and Oxford tags."""

    found = [tags[side] for side in "BZ" if side in tags]
    if not found:
        return None
    return next((tag for tag in found if tag in ACCEPTED), found[0])


def build(text: str) -> list[tuple[str, str, str]]:
    """The table's rows, sorted: (side, word, the word as that side writes it)."""

    targets = {"gb": defaultdict(set), "us": defaultdict(set)}
    # The words of one sense of one cluster, and the first line's among them:
    # a sense whose plain word is doubtful is doubtful in every form.
    senses: dict[tuple[str, str, str], dict[str, set[str]]] = {}
    for cluster, group, level, checked, entries, archaic in _lines(text):
        if archaic or not (checked or level <= KEPT_LEVEL):
            continue
        american = [word for word, tags in entries if tags.get("A") in ("", ".")]
        british = [word for word, tags in entries if tags.get("B") in ("", ".")]
        for word, tags in entries:
            here = {"gb": tags.get("A"), "us": _british(tags)}
            there = {"gb": _british(tags), "us": tags.get("A")}
            preferred = {"gb": british, "us": american}
            for side in ("gb", "us"):
                if here[side] is None:
                    continue
                if there[side] in ACCEPTED and there[side] is not None:
                    targets[side][word].add(word)
                elif here[side] in ACCEPTED and preferred[side]:
                    targets[side][word].update(preferred[side])
                else:
                    continue
                sense = senses.setdefault((side, cluster, group), {"head": set(), "all": set()})
                if not sense["all"]:
                    sense["head"] = {
                        other
                        for other, other_tags in entries
                        if (other_tags.get("A") if side == "gb" else _british(other_tags))
                        is not None
                    }
                sense["all"].add(word)

    doubtful = {
        side: {w for w, to in found.items() if len(to) > 1} for side, found in targets.items()
    }
    for (side, _cluster, _group), sense in senses.items():
        if sense["head"] & doubtful[side]:
            doubtful[side] |= sense["all"]

    rows = []
    for side, found in targets.items():
        for word, to in found.items():
            (target,) = to if len(to) == 1 else (word,)
            if (
                target == word
                or word in doubtful[side]
                or not WORD.fullmatch(word)
                or not WORD.fullmatch(target)
                or NOT_SPELLING.search(word)
                or NOT_SPELLING.search(target)
                or word in DROPPED
            ):
                continue
            rows.append((side, word, target))
    return sorted(rows)


def main() -> None:
    rows = build(Path(sys.argv[1]).read_text(encoding="latin-1"))
    TABLE.write_text(
        NOTICE + "".join(f"{side}\t{word}\t{target}\n" for side, word, target in rows),
        encoding="utf-8",
    )
    print(
        f"{len(rows)} rows: "
        + ", ".join(f"{sum(row[0] == side for row in rows)} read {side}" for side in ("gb", "us"))
    )


if __name__ == "__main__":
    main()
