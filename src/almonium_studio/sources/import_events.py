from __future__ import annotations

import hashlib
import hmac
import json
import os
import time
from urllib.request import Request, urlopen

from almonium_studio.catalog.metadata import metadata_payload
from almonium_studio.catalog.models import Edition
from almonium_studio.jobs import circuits


@circuits.protect("almonium")
def send_private_import_event(
    edition: Edition,
    *,
    progress: int,
    error: str | None = None,
) -> None:
    """Report private-import progress; callback delivery must not fail ingestion."""
    api_url = os.getenv("ALMONIUM_API_URL", "").rstrip("/")
    token = os.getenv("ALMONIUM_STUDIO_PUBLISHER_SECRET", "")
    if not api_url or not token or edition.work.owner_id is None:
        return

    from almonium_studio.publishing.public_chapters import chapter_outline
    from almonium_studio.publishing.publication import vocabulary_profile

    outline = chapter_outline(edition)
    payload = {
        "importId": str(edition.id),
        "ownerId": str(edition.work.owner_id),
        "status": edition.status,
        "title": edition.title,
        "progress": progress,
        "wordCount": edition.word_count,
        # None until the words are counted, which is after the book is ready to read
        "vocabulary": vocabulary_profile(edition),
        # None until the file is read into chapters
        "outline": {"chapters": outline} if outline else None,
        "error": error or None,
        "metadata": _camel_case(metadata_payload(edition)),
    }
    body = json.dumps(payload, separators=(",", ":")).encode()
    timestamp = str(int(time.time()))
    signature = hmac.new(
        token.encode(),
        f"{timestamp}.".encode() + body,
        hashlib.sha256,
    ).hexdigest()
    request = Request(
        f"{api_url}/internal/books/import-events",
        data=body,
        headers={
            "Content-Type": "application/json",
            "X-Almonium-Studio-Timestamp": timestamp,
            "X-Almonium-Studio-Signature": signature,
        },
        method="POST",
    )
    with urlopen(request, timeout=10):  # noqa: S310 - configured service endpoint
        pass


def _camel_case(payload: dict[str, object]) -> dict[str, object]:
    def camel(name: str) -> str:
        head, *rest = name.split("_")
        return head + "".join(part.capitalize() for part in rest)

    return {camel(key): value for key, value in payload.items()}
