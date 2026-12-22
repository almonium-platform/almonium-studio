"""The marks of ``ingest.text_marks`` in books that were made before the rules were."""

from __future__ import annotations

import re

from almonium_studio.catalog.models import ContentBlock, Edition
from almonium_studio.catalog.text_cleanup import Cleaning, lineage
from almonium_studio.ingest.text_marks import first_letter, mark_edits
from almonium_studio.processing.text_edits import Edit


def marks(source: Edition) -> Cleaning:
    """The clean-up that takes the marks out of a book, in each of its editions by its own text.

    A level or a translation copied most marks from its original, and some have marks of their
    own: a soft hyphen the translating model wrote inside a word.
    """

    cleaning = Cleaning(reason="text_marks")
    editions = lineage(source)
    for edition in editions:
        for pk, text in edition.blocks.exclude(text="").values_list("pk", "text"):
            if edits := mark_edits(text, edition.language):
                cleaning.edits[pk] = edits
    _first_letters(source, editions, cleaning)
    return cleaning


def _first_letters(source: Edition, editions: list[Edition], cleaning: Cleaning) -> None:
    pictures = source.blocks.filter(block_type=ContentBlock.BlockType.IMAGE).select_related(
        "chapter"
    )
    for picture in pictures:
        opening = (
            picture.chapter.blocks.filter(sequence__gt=picture.sequence)
            .exclude(text="")
            .order_by("sequence")
            .first()
        )
        if opening is None:
            continue
        letter = first_letter(
            str(picture.attributes.get("alt") or ""), opening.text, source.language
        )
        if letter is None:
            continue
        cleaning.remove.add(picture.block_id)
        broken = re.match(r"\w+", opening.text)[0]
        for block in ContentBlock.objects.filter(
            edition__in=editions, block_id=opening.block_id, text__startswith=broken
        ):
            if re.match(r"\w+", block.text)[0] == broken:
                cleaning.edits.setdefault(block.pk, []).insert(0, Edit(0, 0, letter))
