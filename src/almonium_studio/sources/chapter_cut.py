"""Take whole chapters out of an original and out of every edition made from it.

A school edition brings its editor along: an introduction, notes and a vocabulary that are not
the author's and not in the book's language. Every edition mirrors its original block for block,
so the same chapters leave all of them at once (``text_cleanup``).
"""

from almonium_studio.sources.text_cleanup import Cleaning, clean


def cut_chapters(source, sequences, *, keep=(), apply=False):
    """Cut the chapters numbered ``sequences`` from ``source`` and everything made from it.

    ``keep`` names blocks that belong to the book although they sit in a chapter that goes, such
    as the first line of a dedication the splitter left at the end of the introduction.
    """

    wanted, keep = set(sequences), set(keep)
    present = set(source.chapters.values_list("sequence", flat=True))
    if not wanted or not wanted < present:
        raise ValueError(f"{source.slug} has no such chapters, or nothing else.")
    leaving = set(
        source.blocks.filter(chapter__sequence__in=wanted).values_list("block_id", flat=True)
    )
    if keep - leaving:
        raise ValueError("A block to keep must be in a chapter that is cut.")
    return clean(
        source,
        Cleaning(reason="chapters_cut", remove=leaving - keep, keep=keep, chapters=wanted),
        apply=apply,
    )
