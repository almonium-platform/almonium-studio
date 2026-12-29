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


def keeps_its_page(request, *editions: Edition) -> bool:
    """Whether whoever asks, and holds a page of these editions, is to keep that page.

    The backend keeps a copy of every page it has shown and asks again behind the reader. It
    says so with ``kept=1``, and is answered 304 while the text of one of the editions is held
    back (``publishing.gate.text_held``): the page it has is the last one that was let out.
    Whoever holds no page is given the text as it stands, because there is no older one to give.
    """

    from almonium_studio.publishing.gate import text_held

    return bool(request.query_params.get("kept")) and any(
        text_held(edition) for edition in editions
    )


def chapters(edition: Edition) -> list[dict]:
    from almonium_studio.publishing.chapter_names import name_chapters
    from almonium_studio.publishing.public_chapters import public_chapters

    return name_chapters(edition, public_chapters(edition))


def vocabulary(edition: Edition, sequence: int) -> dict:
    from almonium_studio.dictionary.public_vocabulary import public_vocabulary

    return public_vocabulary(edition, get_object_or_404(edition.chapters, sequence=sequence))


def blocks(edition: Edition) -> list[dict]:
    from almonium_studio.dictionary.book_senses import reader_spans
    from almonium_studio.extras.character_mentions import CharacterMentions
    from almonium_studio.extras.glosses import public_notes
    from almonium_studio.publishing.chapter_names import name_blocks, without_the_name_twice
    from almonium_studio.publishing.scene_breaks import with_breaks, with_marks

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
    payload = without_the_name_twice(name_blocks(edition, payload))
    attach_cast(payload, characters)
    return payload


def attach_cast(blocks, primary, secondary=None):
    """Give each chapter its people, once each, in the language being read.

    A parallel page listed both casts until 29 December 2026, so everybody stood in it twice.
    The companion's cast is used only for an original that has none. A name in the companion
    still opens its own note, which travels with the mention and not with this list.
    """

    for chapter, group in groupby(blocks, key=itemgetter("chapter")):
        rows = list(group)
        source, sequence, prefix = primary, chapter, ""
        if secondary:
            prefix = "primary_"
            # A primary chapter can span several companion chapters. Never
            # reveal a companion update beyond the first aligned passage.
            companion_chapter = min(row.pop("secondary_chapter") for row in rows)
            if not primary.cards:
                source, sequence, prefix = secondary, companion_chapter, "secondary_"
        mentions = (hit for row in rows for hit in row.get(f"{prefix}character_mentions", []))
        if cast := source.contents(sequence, mentions):
            rows[0]["character_cast"] = cast
