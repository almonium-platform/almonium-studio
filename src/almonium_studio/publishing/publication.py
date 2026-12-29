from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import time
from dataclasses import dataclass, field
from http.client import HTTPConnection, HTTPSConnection
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPHandler, HTTPSHandler, Request, build_opener

from almonium_studio.catalog import counts_ahead
from almonium_studio.catalog.models import Edition, EditionArtifact
from almonium_studio.levels.adaptation_floor import reached_levels
from almonium_studio.levels.samples import place
from almonium_studio.spellings.spelling import published_spelling, spelling_updated

# A product API that is up answers a publication in well under a second, so a
# connection that cannot even be opened quickly is a dead or unreachable host,
# and the editor should hear that in seconds rather than after a full read
# timeout.
CONNECT_TIMEOUT_SECONDS = 5
READ_TIMEOUT_SECONDS = 30

logger = logging.getLogger(__name__)


def mirror_urls() -> list[str]:
    """Other product APIs that are told what this processor's library holds.

    Since 3 December 2026 staging's backend reads books from production's processor, so its
    catalogue is filled by announcing every publication and withdrawal to it as
    well (``ALMONIUM_API_MIRROR_URLS``, comma-separated base URLs, the same publisher secret).
    Questions (a rights check, the wanted queue, a cover's candidates) and per-user callbacks
    go to ``ALMONIUM_API_URL`` alone.
    """

    return [
        url.strip().rstrip("/")
        for url in os.getenv("ALMONIUM_API_MIRROR_URLS", "").split(",")
        if url.strip()
    ]


class PublicationError(RuntimeError):
    pass


class PublicationRefused(PublicationError):
    """Almonium understood the request and will not take it: HTTP 409 with its reason.

    The product API answers so for a work under copyright where editions are made and
    hosted; the reason is its own sentence, kept whole so the editor reads it as written.
    """

    def __init__(self, reason: str) -> None:
        super().__init__(f"Refused by Almonium: {reason}" if reason else "Refused by Almonium.")
        self.reason = reason


class _TimedConnection(HTTPConnection):
    """Open the socket within the connect timeout, then wait the read timeout."""

    def connect(self) -> None:
        read_timeout, self.timeout = self.timeout, CONNECT_TIMEOUT_SECONDS
        super().connect()
        self.sock.settimeout(read_timeout)


class _TimedHTTPSConnection(_TimedConnection, HTTPSConnection):
    pass


class _TimedHTTPHandler(HTTPHandler):
    def http_open(self, req):
        return self.do_open(_TimedConnection, req)


class _TimedHTTPSHandler(HTTPSHandler):
    def https_open(self, req):
        return self.do_open(_TimedHTTPSConnection, req, context=self._context)


urlopen = build_opener(_TimedHTTPHandler, _TimedHTTPSHandler).open


def _describe(error: Exception, url: str, timeout: int = READ_TIMEOUT_SECONDS) -> str:
    """Say what went wrong on the wire, so a firewall reads differently from a crash."""

    reason = getattr(error, "reason", error)
    host = urlsplit(url).netloc
    if isinstance(reason, TimeoutError):
        return f"{host} did not answer within {timeout}s"
    return f"{host}: {reason}"


def _response_reason(error: HTTPError) -> str:
    """Return the API's own explanation of a refusal, if it sent one."""

    try:
        body = error.read().decode("utf-8", errors="replace")
    except OSError:
        return ""
    try:
        parsed = json.loads(body)
    except json.JSONDecodeError:
        return body.strip()[:300]
    if isinstance(parsed, dict):
        message = parsed.get("message") or parsed.get("error") or ""
        return str(message).strip()[:300]
    return ""


def _signed_post(
    path: str,
    payload: dict[str, Any],
    *,
    failure: str,
    api_url: str | None = None,
    method: str = "POST",
) -> Any:
    """Send a signed body to the product API's internal books surface (``ALMONIUM_API_URL``
    unless another base URL is named)."""

    from almonium_studio.jobs import circuits

    service = "mirror" if api_url else "almonium"
    api_url = (api_url or os.getenv("ALMONIUM_API_URL", "")).rstrip("/")
    token = os.getenv("ALMONIUM_STUDIO_PUBLISHER_SECRET", "")
    if not api_url or not token:
        raise PublicationError("Almonium publication is not configured.")
    request_body = json.dumps(payload, separators=(",", ":")).encode()
    timestamp = str(int(time.time()))
    signature = hmac.new(
        token.encode(),
        f"{timestamp}.".encode() + request_body,
        hashlib.sha256,
    ).hexdigest()
    request = Request(
        f"{api_url}{path}",
        data=request_body,
        headers={
            "Content-Type": "application/json",
            "X-Almonium-Studio-Timestamp": timestamp,
            "X-Almonium-Studio-Signature": signature,
        },
        method=method,
    )
    try:
        with circuits.call(service), urlopen(request, timeout=READ_TIMEOUT_SECONDS) as response:  # noqa: S310
            body = response.read()
            return json.loads(body) if body else None  # a 204 has no body
    except HTTPError as error:
        reason = _response_reason(error)
        if error.code == 409:
            raise PublicationRefused(reason) from error
        detail = f" ({reason})" if reason else ""
        raise PublicationError(f"{failure} with HTTP {error.code}{detail}.") from error
    except (URLError, TimeoutError) as error:
        raise PublicationError(f"{failure}: {_describe(error, request.full_url)}.") from error
    except json.JSONDecodeError as error:
        raise PublicationError(f"{failure}: Almonium returned a non-JSON body.") from error


def announce_to_mirrors(
    path: str, payload: dict[str, Any], *, failure: str, method: str = "POST"
) -> dict[str, str]:
    """Tell every mirror (``mirror_urls``) what the product API was just told; a mirror that
    fails is logged and reported, never raised: production's catalogue does not wait on
    staging's. Returns the failures by mirror."""

    from almonium_studio.jobs.circuits import CircuitOpen

    failures: dict[str, str] = {}
    for url in mirror_urls():
        try:
            _signed_post(path, payload, failure=failure, api_url=url, method=method)
        except (PublicationError, CircuitOpen) as error:
            failures[url] = str(error)
            logger.warning("Mirror %s was not told %s: %s", url, path, error)
    return failures


def withdraw_from_almonium(edition: Edition) -> bool:
    """Ask the product API to stop serving this edition.

    Returns whether a published book was actually withdrawn: an edition the API
    does not know is already as withdrawn as it can be, and saying so lets a
    retried takedown finish instead of stalling.
    """

    payload = {"editionSlug": edition.slug}
    failure = "Almonium withdrawal failed"
    response_payload = _signed_post(
        "/internal/books/publications/withdrawals", payload, failure=failure
    )
    announce_to_mirrors("/internal/books/publications/withdrawals", payload, failure=failure)
    try:
        return bool(response_payload["withdrawn"])
    except (KeyError, TypeError) as error:
        raise PublicationError("Almonium returned an invalid withdrawal response.") from error


def vocabulary_profile(edition: Edition) -> dict[str, Any] | None:
    """How large a vocabulary this edition's text asks for; None until its words are counted."""

    ahead = counts_ahead.read(edition)
    if ahead is not None:
        return ahead.vocabulary
    return (
        edition.artifacts.filter(kind=EditionArtifact.Kind.WORD_COUNTS, is_current=True)
        .values_list("payload__profile", flat=True)
        .first()
    )


def publication_payload(edition: Edition) -> dict[str, Any]:
    """What a product API is told about a published edition."""
    from almonium_studio.publishing.gate import PROVISIONAL_LEVEL, publishes_as_arrived
    from almonium_studio.publishing.public_chapters import chapter_outline

    as_arrived = publishes_as_arrived(edition)
    outline = chapter_outline(edition)
    payload: dict[str, Any] = {
        "editionSlug": edition.slug,
        "sourceHash": edition.source_sha256,
        "workSlug": edition.work.slug,
        "title": edition.title,
        "author": edition.author,
        "description": edition.public_description,
        "originalLanguage": edition.work.original_language.upper(),
        "language": edition.language.upper(),
        "editionType": edition.edition_type,
        "literaryRegister": edition.literary_register or None,
        "sourceEditionSlug": edition.source_edition.slug if edition.source_edition else None,
        "translator": edition.public_translator,
        "publicationYear": edition.work.publication_year,
        "coverUrl": edition.work.cover_url or None,
        "cefrLevel": PROVISIONAL_LEVEL if as_arrived else edition.cefr_level,
        # true while nobody has judged the level: the reader asked for the text and got it
        # as it arrived. A later publication with a judged level sends false.
        "levelProvisional": as_arrived,
        # The work's adaptation floor and the levels it has gate-passing
        # editions at: found per book from pilot evidence, never promised.
        "adaptsTo": edition.work.adapts_to,
        "reachedLevels": reached_levels(edition.work),
        "wordCount": edition.word_count,
        "vocabulary": vocabulary_profile(edition),
        # en-US, en-GB, or mixed for a text taken in as it was printed; null until measured,
        # where the text is too short to say, and for a text of ours that is not one spelling
        "spelling": published_spelling(edition),
        # What every shelf says "chapter 3 of 24" against: the author's chapters. Which stored
        # pieces make up each is the outline, so a place kept by piece can be told by chapter.
        "chapterCount": len(outline),
        "outline": {"chapters": outline},
        "editionId": str(edition.id),
        "externalJobId": str(edition.external_job_id) if edition.external_job_id else None,
    }
    if held := place(edition):
        # the first chapter of a level whose rest is written when readers ask for it; absent
        # for a whole edition, so the product API takes the book for whole again once it is
        payload["sample"] = held
    # an original whose spelling we brought to today's, in its author's English: the reader
    # is told that the letters are not the printing's. Absent for every other book.
    if spelling_updated(edition):
        payload["spellingUpdated"] = True
    return payload


def announce_publication_to_mirrors(edition: Edition) -> dict[str, str]:
    """The publication as a mirror is told it: without the job id, which names a request
    made on the main API by one of its readers."""

    return announce_to_mirrors(
        "/internal/books/publications",
        {**publication_payload(edition), "externalJobId": None},
        failure="Almonium publication failed",
    )


def publish_to_almonium(edition: Edition) -> str:
    """Send a versioned, explicit publication request to the product API, then tell the
    mirrors; the book id kept is the main API's."""

    response_payload = _signed_post(
        "/internal/books/publications",
        publication_payload(edition),
        failure="Almonium publication failed",
    )
    announce_publication_to_mirrors(edition)
    try:
        return str(response_payload["bookId"])
    except (KeyError, TypeError) as error:
        raise PublicationError("Almonium returned an invalid publication response.") from error


RIGHTS_STATUSES = ("FREE", "PROTECTED", "UNKNOWN")
# Not one of Almonium's answers: the question could not be asked or the answer not read.
RIGHTS_UNCHECKED = "UNCHECKED"


@dataclass(frozen=True)
class RightsVerdict:
    """Whether a work may be prepared where editions are made and hosted, as Almonium says."""

    status: str
    explanation: str
    free_from: int | None = None
    countries: list[str] = field(default_factory=list)
    catalog_work_id: str | None = None
    catalog_title: str | None = None
    catalog_author: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "explanation": self.explanation,
            "free_from": self.free_from,
            "countries": list(self.countries),
            "catalog_work_id": self.catalog_work_id,
            "catalog_title": self.catalog_title,
            "catalog_author": self.catalog_author,
        }


def check_rights(edition: Edition) -> RightsVerdict:
    """Ask Almonium whether this edition's work is free where editions are made and hosted.

    Asked before anything is spent on the book, with the facts a publication would send,
    so the answer is the one the publication itself will meet. It never raises: an
    unreachable or unconfigured API is an ``UNCHECKED`` verdict saying why, and the
    publication is checked again when it is sent.
    """

    payload = {
        "workSlug": edition.work.slug or None,
        "title": edition.title,
        "author": edition.author or None,
        "publicationYear": edition.work.publication_year,
    }
    try:
        answer = _signed_post(
            "/internal/books/publications/rights-check",
            payload,
            failure="Almonium rights check failed",
        )
    except PublicationError as error:
        return RightsVerdict(RIGHTS_UNCHECKED, str(error))
    if not isinstance(answer, dict) or answer.get("status") not in RIGHTS_STATUSES:
        return RightsVerdict(
            RIGHTS_UNCHECKED, "Almonium rights check failed: an answer without a known status."
        )
    free_from = answer.get("freeFrom")
    return RightsVerdict(
        status=answer["status"],
        explanation=str(answer.get("explanation") or "").strip(),
        free_from=free_from if isinstance(free_from, int) else None,
        countries=[str(code) for code in answer.get("countries") or []],
        catalog_work_id=answer.get("catalogWorkId"),
        catalog_title=answer.get("catalogTitle"),
        catalog_author=answer.get("catalogAuthor"),
    )
