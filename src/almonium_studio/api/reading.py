"""What a reader is given of a book: its text, its chapters and a chapter's words.

One place for every book that is read, a published edition and a reader's own upload alike.
The views differ in who may ask and in nothing else: until 25 December 2026 an upload had a
barer text of its own, and no chapters or words at all, because each addition was made to
the published editions alone.
"""

from itertools import groupby
from operator import itemgetter

from django.shortcuts import get_object_or_404

from almonium_studio.api.serializers import ContentBlockSerializer
from almonium_studio.catalog.models import Edition


def chapters(edition: Edition) -> list[dict]:
    from almonium_studio.publishing.chapter_names import name_chapters
    from almonium_studio.publishing.public_chapters import public_chapters
    from almonium_studio.publishing.served_chapters import served_chapters

    rows = public_chapters(edition)
    # a book whose import found no chapter is handed out in the chapters its text names
    if cut := served_chapters(edition):
        return cut.rows(rows)
    return name_chapters(edition, rows)


def vocabulary(edition: Edition, sequence: int) -> dict:
    from almonium_studio.dictionary.public_vocabulary import public_vocabulary
    from almonium_studio.publishing.served_chapters import served_chapters

    if cut := served_chapters(edition):
        return cut.vocabulary(sequence)
    return public_vocabulary(edition, get_object_or_404(edition.chapters, sequence=sequence))


def blocks(edition: Edition) -> list[dict]:
    from almonium_studio.dictionary.book_senses import reader_spans
    from almonium_studio.extras.character_mentions import CharacterMentions
    from almonium_studio.extras.glosses import public_notes
    from almonium_studio.publishing.chapter_names import name_blocks, without_the_name_twice
    from almonium_studio.publishing.scene_breaks import with_breaks, with_marks
    from almonium_studio.publishing.served_chapters import served_chapters

    stored = edition.blocks.select_related("chapter").order_by("chapter__sequence", "sequence")
    spans = reader_spans(edition)
    notes = public_notes(edition)
    characters = CharacterMentions(edition)
    payload = ContentBlockSerializer(stored, many=True).data
    for row in payload:
        row["notes"] = notes.get(row["block_id"], [])
        if matches := characters.in_block(row["text"], row["chapter"]):
            row["character_mentions"] = matches
        if row["block_id"] in spans:
            row["sense_spans"] = spans[row["block_id"]]
    # a row of marks is shown as the break it is, and a translation, which holds no
    # scene breaks of its own, is shown the original's
    payload = with_breaks(edition, with_marks(payload))
    # no chapter is shown without a name, and none says its name twice
    payload = name_blocks(edition, payload)
    # the characters above were looked up by the stored chapter; the page is cut after it
    cut = served_chapters(edition)
    if cut:
        payload = cut.blocks(payload)
    payload = without_the_name_twice(payload)
    attach_cast(payload, characters, stored=cut.stored_at() if cut else None)
    return payload


def attach_cast(blocks, primary, secondary=None, stored=None):
    """Put before each chapter who the reader has met by then.

    ``stored`` is given for a book handed out in other chapters than it is stored in
    (``publishing/served_chapters.py``): the stored chapter each of them begins in, which is
    what the cast is kept by.
    """

    for chapter, group in groupby(blocks, key=itemgetter("chapter")):
        rows = list(group)
        met_by = stored.get(chapter, chapter) if stored else chapter
        sides = [(primary, met_by, "primary_" if secondary else "")]
        if secondary:
            # A primary chapter can span several companion chapters. Never
            # reveal a companion update beyond the first aligned passage.
            sides.append(
                (secondary, min(row.pop("secondary_chapter") for row in rows), "secondary_")
            )
        cast = []
        for source, sequence, prefix in sides:
            mentions = (hit for row in rows for hit in row.get(f"{prefix}character_mentions", []))
            cast.extend(source.contents(sequence, mentions))
        if cast:
            rows[0]["character_cast"] = cast
