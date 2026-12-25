"""What a text hashes to: the keys a step's work is found again by."""

from __future__ import annotations

import hashlib

from django.conf import settings

from almonium_studio.catalog.models import Edition


def _text_hash(*values: object) -> str:
    digest = hashlib.sha256()
    for value in values:
        digest.update(str(value).encode())
        digest.update(b"\0")
    return digest.hexdigest()


def _edition_content_hash(edition: Edition) -> str:
    return _text_hash(
        *edition.blocks.order_by("chapter__sequence", "sequence").values_list("block_id", "text")
    )


def _alignment_input_hash(source_edition: Edition, target_edition: Edition) -> str:
    return _text_hash(
        source_edition.source_sha256,
        _edition_content_hash(source_edition),
        target_edition.source_sha256,
        _edition_content_hash(target_edition),
        settings.NLP_EMBEDDING_MODEL,
    )
