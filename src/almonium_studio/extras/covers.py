"""Cover art for a published work, chosen on a plan.

A work gets one picture shared by all editions. Almonium searches Wikimedia Commons
and checks final decisions. Studio searches its local museum indexes and judges the
shortlists through the owner's plan.

For one work: Almonium's candidates are laid out on numbered contact sheets of twelve, a
model picks one, and the second look compares the original with numbered square previews
in the shelf ink. Only a displayed crop can be accepted. A failed pick is struck out and the
sheets are asked again, twice at most. A book with no usable picture gets a second chance.
The model
proposes what to search for (its setting, its era, a motif) and chooses among the
period pictures, first from the museums and then Commons. A work with no match keeps its
typographic cover.

Every call goes through ``outside_calls.ask``: on the judge's seat, under the owner's cap and
paused accounts, recorded in the ledger and found again by content, so a work looked at twice
buys nothing twice. A held call (a cap, a pause, a plan's limit) raises ``Held``: the work
stays pending and is taken again by the clock or ``manage.py choose_covers``.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import tempfile
import time
from collections.abc import Callable
from itertools import zip_longest
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from django.conf import settings

from almonium_studio.ai import gateway
from almonium_studio.extras import cover_crops, museums
from almonium_studio.jobs import circuits
from almonium_studio.jobs.retry import Unavailable
from almonium_studio.spending import outside_calls

CELL, COLUMNS, PER_SHEET = 300, 4, 12
MAX_SHEETS = 4  # Almonium offers up to forty-eight candidates
PICKS = 3  # a pick struck out by the second look is replaced at most twice
# Commons asks automated clients to say who they are
USER_AGENT = "Almonium/1.0 (https://almonium.com)"
TIMEOUT_SECONDS = 300  # Almonium walks a work's Commons categories before it answers
# how long an Almonium that is restarting is waited for: three minutes
RESTART_WAITS, RESTART_WAIT_SECONDS = 12, 15

INSTRUCTIONS = (
    "You choose cover art for a classic book in a reading app. You are shown contact "
    "sheets of numbered candidate images, all already cleared for copyright. Pick the one "
    "that works best as the book's cover, or none.\n\n"
    "A good cover is an illustration, engraving, drawing or painting that shows a scene, "
    "a figure or a place from this book or made for it, and reads clearly when printed "
    "small in one ink. It is a flat scan of the artwork. Prefer a picture with one clear "
    "subject, strong shapes and no lettering over a crowded or faint one, and the work's "
    "best-known illustrator where several are offered.\n\n"
    "Never pick: a title page or any page that is mostly text; a page where a small "
    "picture shares the page with text; a book's binding, spine or cover design; a "
    "portrait or photograph of the author; a photograph of a physical book, a building, a "
    "statue or a museum room; a playbill, theatre or film poster, or anything that is "
    "mostly lettering; a map, diagram or family tree; a film still or anything modern; a "
    "picture made for a different book, including a sequel or another work by the same "
    "author; a scan too dark, faint or damaged to read.\n\n"
    "Each candidate is listed with the Commons category it was found in and its file "
    "name, which often say what it is and which book it belongs to. If no candidate is "
    "good, pick none: a plain typographic cover is better than a wrong picture.\n\n"
    "pick is the number on the image, or 0 for none. reason is one short sentence."
)

CROP_CHECK = (
    "The first image is the full original. The second shows numbered square crops "
    "at shelf size in the book's ink. Each number is above its square. Compare the "
    "previews against the original. Choose the strongest usable square. Keep the "
    "main subject immediately recognisable, with room above heads, ears and hats. "
    "Keep important faces, hands, objects and interactions together. Reject crops "
    "with clipped essential details, captions, page text, large blank margins, "
    "or a subject lost in dark ink or pale detail. If every option fails or the "
    "source itself is unsuitable, choose 0. Return the crop number and one short reason."
)


SECOND_LOOK = (
    "You check one image that was picked from thumbnails as cover art for a classic book "
    "in a reading app. Look at it at full size and decide whether it may be used.\n\n"
    "Acceptable: an illustration, engraving, drawing or painting of a scene, a figure or "
    "a place from this book, where a square crop exists that shows the subject and no "
    "lettering.\n\n"
    "Not acceptable: a page that is mostly text; a title page; a book's binding or cover "
    "design; a playbill or poster; a portrait or photograph of the author; a photograph "
    "of an object or a place; an image whose subject cannot be shown in a square crop "
    "without a caption, a title or other lettering inside it; a scan too dark, faint or "
    "damaged to read small; a picture that plainly belongs to a different book.\n\n" + CROP_CHECK
)

QUERIES = (
    "You help find public-domain cover art for a classic book that "
    "has no usable illustrations of its own. Give six short search queries (two to "
    "five words each) for period paintings, engravings, drawings or old photographs that "
    "would suit its cover: the story's setting (the city, the landscape, the kind of "
    "building or room), its era, a central object, animal or kind of figure. Use concrete "
    "nouns and place names, primarily in English for museum titles; add a word such as "
    "painting, engraving or a decade where it helps. Vary the queries. Do not use the "
    "author's name or the book's title."
)

FITTING = (
    "You choose cover art for a classic book in a reading app. The book has no usable "
    "illustrations of its own, so you are shown contact sheets of numbered period "
    "pictures found by searching for its setting and motifs, all already cleared for "
    "copyright. Pick the one that best suits the book's cover, or none.\n\n"
    "A good cover here is a painting, engraving, drawing or old photograph, made in or "
    "before the book's own time, that a reader of the book would recognise as its world: "
    "the place it is set in, the kind of scene or figure at its heart, its mood. It has "
    "one clear subject and strong shapes, and reads clearly when printed small in one "
    "ink.\n\n"
    "Never pick: anything with lettering in it; a page of text; a portrait of the author "
    "or of any named real person; a map or diagram; a modern photograph or anything made "
    "well after the book; a picture whose link to the book is only a word in its file "
    "name; a picture that would mislead about what the book is; a scan too dark, faint or "
    "damaged.\n\n"
    "Each candidate is listed with its source and title. If none "
    "truly suits the book, pick none: a plain typographic cover is better than a picture "
    "that does not belong.\n\n"
    "pick is the number on the image, or 0 for none. reason is one short sentence saying "
    "what the picture shows and why it suits the book."
)

FITTING_LOOK = (
    "You check one period picture that was picked from thumbnails as cover art for a "
    "classic book in a reading app. It was not made for the book; it was chosen because "
    "it suits the book's setting or subject. Look at it at full size and decide whether "
    "it may be used.\n\n"
    "Acceptable: a painting, engraving, drawing or old photograph from the book's time or "
    "earlier that a reader would recognise as the book's world, where a square crop "
    "exists that shows the subject and no lettering.\n\n"
    "Not acceptable: anything modern; a page of text; a portrait of a named real person; "
    "a map or diagram; an image whose subject cannot be shown in a square crop without a "
    "caption or other lettering inside it; a scan too dark, faint or damaged to read "
    "small; a picture that does not in fact suit this book.\n\n" + CROP_CHECK
)

PICK_SCHEMA = {
    "type": "object",
    "required": ["pick", "reason"],
    "additionalProperties": False,
    "properties": {"pick": {"type": "integer", "minimum": 0}, "reason": {"type": "string"}},
}


def crop_schema(count: int) -> dict:
    return {
        "type": "object",
        "required": ["crop", "reason"],
        "additionalProperties": False,
        "properties": {
            "crop": {"type": "integer", "minimum": 0, "maximum": count},
            "reason": {"type": "string"},
        },
    }


QUERIES_SCHEMA = {
    "type": "object",
    "required": ["queries"],
    "additionalProperties": False,
    "properties": {
        "queries": {"type": "array", "minItems": 1, "maxItems": 6, "items": {"type": "string"}}
    },
}


class Held(RuntimeError):
    """The gateway refused before anything was paid: the work stays pending."""


class CoverError(RuntimeError):
    """Almonium or the model could not be asked, or answered something unusable."""


class Busy(CoverError, Unavailable):
    """Almonium has no room to search Wikimedia for another work now: ask again later.

    Wikimedia gives Almonium 200 requests a minute and one work's search is some eighty, so
    Almonium searches two works at a time and answers the others 429 with the wait
    (``WikimediaPace`` there). On 25 December 2026 a shelf of publications asked for all
    their covers at once and 138 choices failed.
    """

    def __init__(self, message: str, retry_after: int = 60):
        super().__init__(message)
        self.retry_after = max(1, retry_after)


def judge_here() -> bool:
    """Whether this environment has the plan the cover judge sits on, and judges covers.

    ``COVER_JUDGE`` left empty says covers are chosen elsewhere. Production ran so while the
    laptop chose every cover and sent it: judging in both places paid for each cover twice
    (2 December 2026: 98 queued).
    """

    if not settings.COVER_JUDGE.strip():
        return False
    seat = gateway.route(settings.COVER_JUDGE)
    return seat.on_plan and not gateway.unavailable(seat)


@circuits.protect("covers")
def almonium(
    path: str,
    payload: dict[str, Any],
    *,
    method: str = "POST",
    pause: Callable[[float], None] = time.sleep,
) -> Any:
    """One signed request to Almonium's cover surface."""

    api_url = os.getenv("ALMONIUM_API_URL", "").rstrip("/")
    token = os.getenv("ALMONIUM_STUDIO_PUBLISHER_SECRET", "")
    if not api_url or not token:
        raise CoverError("Almonium is not configured (ALMONIUM_API_URL and the publisher secret).")
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()
    for attempt in range(RESTART_WAITS + 1):
        # signed afresh each time: a signature is good for five minutes
        timestamp = str(int(time.time()))
        signature = hmac.new(token.encode(), f"{timestamp}.".encode() + body, hashlib.sha256)
        request = Request(
            f"{api_url}/internal/covers{path}",
            data=body,
            headers={
                "Content-Type": "application/json",
                "X-Almonium-Studio-Timestamp": timestamp,
                "X-Almonium-Studio-Signature": signature.hexdigest(),
            },
            method=method,
        )
        try:
            with urlopen(request, timeout=TIMEOUT_SECONDS) as response:  # noqa: S310
                return json.loads(response.read())
        except HTTPError as error:
            if path in ("/candidates", "/fitting") and error.code in (502, 503, 504):
                raise Busy(f"Search unavailable for {path}") from error
            if error.code in (502, 503, 504) and attempt < RESTART_WAITS:
                pause(RESTART_WAIT_SECONDS)
                continue
            detail = error.read().decode("utf-8", errors="replace")[:300]
            if error.code == 429:
                asked = (error.headers.get("Retry-After") or "").strip() if error.headers else ""
                raise Busy(
                    f"Almonium has no room for {path} now: {detail}",
                    retry_after=int(asked) if asked.isdigit() else 60,
                ) from error
            raise CoverError(
                f"Almonium answered {path} with HTTP {error.code}: {detail}"
            ) from error
        except json.JSONDecodeError as error:
            raise CoverError(f"Almonium answered {path} with something unreadable") from error
        except (URLError, TimeoutError, ConnectionError) as error:
            if path in ("/candidates", "/fitting"):
                raise Busy(f"Search unavailable for {path}") from error
            # Almonium restarting under the run (a deploy, a rebuild): an answer already paid
            # for must not be lost to that, so the request waits for it to come back
            if attempt == RESTART_WAITS:
                raise CoverError(f"Almonium could not be asked {path}: {error}") from error
            pause(RESTART_WAIT_SECONDS)
    raise CoverError(f"Almonium could not be asked {path}")


def pending() -> list[str]:
    """Undecided works and unsuccessful searches due for another look."""

    return almonium("/pending", {})


def every_work() -> list[str]:
    return almonium("/works", {})


def contact_sheets(candidates: list[dict], folder: Path) -> tuple[list[Path], list[dict], int]:
    """The candidates that could be fetched, numbered across sheets of twelve.

    Returns the sheets and the candidates shown, each with the path of its own file for the
    second look, and the delay before retrying any unavailable source.
    """

    from PIL import Image, ImageDraw, ImageFont  # nothing else here draws

    try:
        font = ImageFont.truetype("DejaVuSans-Bold.ttf", 34)
    except OSError:  # the server's image has no such font
        font = ImageFont.load_default(34)
    thumbs, shown = [], []
    blocked = {}
    for candidate in candidates[: MAX_SHEETS * PER_SHEET]:
        host = urlsplit(candidate["imageUrl"]).hostname
        if host in blocked:
            continue
        suffix = "png" if candidate["mime"] == "image/png" else "jpg"
        path = folder / f"candidate-{len(shown) + 1}.{suffix}"
        try:
            fetch = Request(candidate["imageUrl"], headers={"User-Agent": USER_AGENT})
            with urlopen(fetch, timeout=30) as response:  # noqa: S310
                data = response.read(2_000_001)
        except HTTPError as error:
            if error.code in (429, 503):
                blocked[host] = museums.retry_after(error)
            elif error.code >= 500 or error.code in (403, 408):
                blocked[host] = 300
            continue
        except OSError:
            blocked[host] = 300
            continue
        if len(data) > 2_000_000:
            continue
        path.write_bytes(data)
        try:
            thumb = Image.open(path).convert("RGB")
            thumb.thumbnail((CELL - 8, CELL - 8))
        except Exception:  # noqa: BLE001, S112 - any one file may be unreadable
            continue
        thumbs.append(thumb)
        shown.append({**candidate, "file": str(path)})
        time.sleep(0.2)
    sheets = []
    for start in range(0, len(shown), PER_SHEET):
        page = thumbs[start : start + PER_SHEET]
        rows = (len(page) + COLUMNS - 1) // COLUMNS
        sheet = Image.new("RGB", (COLUMNS * CELL, rows * CELL), "white")
        draw = ImageDraw.Draw(sheet)
        for index, thumb in enumerate(page):
            x, y = (index % COLUMNS) * CELL, (index // COLUMNS) * CELL
            sheet.paste(thumb, (x + (CELL - thumb.width) // 2, y + (CELL - thumb.height) // 2))
            label = str(start + index + 1)
            draw.rectangle([x, y, x + 30 + 22 * len(label), y + 44], fill="black")
            draw.text((x + 8, y + 3), label, fill="white", font=font)
        target = folder / f"sheet-{len(sheets) + 1}.jpg"
        sheet.save(target, quality=80)
        sheets.append(target)
    return sheets, shown, max(blocked.values(), default=0)


def _ask(purpose: str, instructions: str, said: str, schema: dict, images: list[str]) -> dict:
    """One call through the gateway: the answer, with what the gateway recorded as its cost."""

    answered = outside_calls.ask(
        {
            "seat": settings.COVER_JUDGE,
            "purpose": purpose,
            "caller": "covers",
            "instructions": instructions,
            "input": said,
            "schema": schema,
            **({"images": images} if images else {}),
        }
    )
    if answered["status"] == "held":
        raise Held(str(answered.get("reason"))[:300])
    if answered["status"] != "completed":
        raise CoverError(str(answered.get("error"))[:300])
    return {
        **json.loads(answered["text"]),
        "_cost": answered.get("cost_usd") or 0.0,
        "_model": f"{answered.get('provider')}:{answered.get('model')}"[:120],
    }


def _judged(offered: dict, folder: Path, instructions: str, look: str, sheets_of) -> dict:
    """One round of picking from what was offered: the candidate chosen or None, the crop,
    the reasons, the cost and the model."""

    result = {"chosen": None, "focus": (50, 50), "notes": [], "cost": 0.0, "model": None}
    folder.mkdir(parents=True, exist_ok=True)
    sheets, shown, result["retry"] = sheets_of(offered["candidates"], folder)
    if not sheets:
        return {**result, "notes": ["No candidate could be downloaded."]}
    book = f'The book: "{offered["title"]}" by {offered["author"]}.'
    if offered.get("publicationYear") and instructions == FITTING:
        book += f" First published in {offered['publicationYear']}."
    listed = "\n".join(
        f"{number}. [{candidate.get('foundIn') or 'no category'}] {candidate['title']}"
        for number, candidate in enumerate(shown, 1)
    )
    struck: set[int] = set()
    for _ in range(min(PICKS, len(shown))):
        barred = (
            "\nThese were looked at closely and rejected; do not pick them: "
            f"{', '.join(str(number) for number in sorted(struck))}."
            if struck
            else ""
        )
        verdict = _ask(
            "cover_choice",
            instructions,
            f"{book} The sheets show {len(shown)} candidates, numbered across the sheets:"
            f"\n{listed}{barred}",
            PICK_SCHEMA,
            [str(sheet) for sheet in sheets],
        )
        result["cost"] += verdict["_cost"]
        result["model"] = verdict["_model"]
        number = verdict["pick"]
        if not 1 <= number <= len(shown) or number in struck:
            result["notes"].append(verdict["reason"])
            return result
        candidate = shown[number - 1]
        sheet, focuses = cover_crops.preview(Path(candidate["file"]), offered["workSlug"])
        if not focuses:
            struck.add(number)
            result["notes"].append(f"{number} has no legible square crop.")
            continue
        checked = _ask(
            "cover_check",
            look,
            f"{book} Image title: {candidate['title']}. "
            f"Found in: {candidate.get('foundIn') or 'no category'}.",
            crop_schema(len(focuses)),
            [candidate["file"], str(sheet)],
        )
        result["cost"] += checked["_cost"]
        crop = checked.get("crop")
        if type(crop) is not int or not 0 <= crop <= len(focuses):
            raise CoverError("The judge returned an unknown crop number")
        if crop:
            chosen = {key: value for key, value in candidate.items() if key != "file"}
            return {
                **result,
                "chosen": chosen,
                "focus": focuses[crop - 1],
                "notes": [verdict["reason"]],
            }
        struck.add(number)
        result["notes"].append(f"{number} rejected at full size: {checked['reason']}")
    return result


def _commons_search(slug, queries):
    """Keep each finished query across retries. Deal fairly across the completed lists."""
    groups = []
    retry = 0
    for query in queries:
        payload = {"workSlug": slug, "queries": [query]}
        try:
            answer = museums.cached(
                ["fitting", payload], lambda body=payload: almonium("/fitting", body)
            )
        except Busy as busy:
            retry = busy.retry_after
            break
        groups.append(answer["candidates"])
    return [item for row in zip_longest(*groups) for item in row if item], retry


def choose_cover(
    work_slug: str,
    *,
    sheets_of: Callable[[list[dict], Path], tuple[list[Path], list[dict], int]] = contact_sheets,
) -> dict[str, Any]:
    """Decide one work's cover and tell Almonium: ``{"status", "reason", "cost_usd"}``.

    First among the pictures made for the book; when there are none, or none is good, among
    period pictures that suit it. ``Held`` when the gateway refuses; nothing is recorded then.
    """

    offered = museums.cached(
        ["illustrations", work_slug],
        lambda: almonium("/candidates", {"workSlug": work_slug, "allowPartial": True}),
    )
    used = set(almonium("/used", {}))
    notes = [offered["note"]] if offered["note"] else []
    cost = 0.0
    retry = offered.get("retryAfterSeconds", 0)
    decision = dict(workSlug=work_slug, chosen=None, focusX=50, focusY=50, model=None)

    def consider(source, candidates):
        nonlocal cost, retry
        unique = []
        for candidate in candidates:
            if candidate["pageUrl"] not in used:
                used.add(candidate["pageUrl"])
                unique.append(candidate)
            if len(unique) == MAX_SHEETS * PER_SHEET:
                break
        if not unique:
            return
        own = source == "own"
        result = _judged(
            {**offered, "candidates": unique},
            Path(folder, source),
            INSTRUCTIONS if own else FITTING,
            SECOND_LOOK if own else FITTING_LOOK,
            sheets_of,
        )
        cost += result["cost"]
        retry = max(retry, result["retry"])
        decision["model"] = result["model"] or decision["model"]
        if result["chosen"]:
            prefix = "" if own else "Not made for the book. "
            decision.update(
                chosen=result["chosen"],
                focusX=result["focus"][0],
                focusY=result["focus"][1],
                reason=(prefix + result["notes"][0])[:1000],
            )
        else:
            notes.extend(result["notes"])

    with tempfile.TemporaryDirectory(prefix="almonium-covers-") as folder:
        consider("own", offered["candidates"])
        commons_wait = retry
        if not decision["chosen"]:
            proposed = _ask(
                "cover_queries",
                QUERIES,
                f'The book: "{offered["title"]}" by {offered["author"]}.',
                QUERIES_SCHEMA,
                [],
            )
            cost += proposed["_cost"]
            queries = list(
                dict.fromkeys(q.strip() for q in proposed["queries"] if 0 < len(q.strip()) <= 80)
            )[:6]
            if not queries:
                raise CoverError("No usable search queries")
            art, wait = museums.candidates(queries, offered.get("publicationYear"), used)
            retry = max(retry, wait)
            consider("museum", art)
            if not decision["chosen"] and not commons_wait:
                art, wait = _commons_search(work_slug, queries)
                retry = max(retry, wait)
                consider("fitting", art)
    if not decision["chosen"]:
        if retry:
            raise Busy("Incomplete cover search", retry)
        decision["reason"] = " ".join(notes or ["No suitable artwork found."])[:1000]
    from almonium_studio.jobs.delivery import current

    if job := current.get():
        job.checkpoint(decision=decision)
    return publish(decision, cost)


def publish(decision, cost=0):
    """Retry only the final decision after a failed PUT."""
    status = tell(decision)
    keep(decision)
    from almonium_studio.publishing.sync import send_cover_decisions

    send_cover_decisions()  # the deployed studio hears now, not at the next pass
    return {"status": status, "reason": decision["reason"] or "", "cost_usd": cost}


def tell(decision: dict[str, Any]) -> str:
    """Publish once to the main API. Both deployed shelves read its public artwork."""

    return almonium("/decisions", decision, method="PUT")["status"]


def keep(decision: dict[str, Any], decided_at=None) -> bool:
    """Remember a decision so the sync can carry it; False when a newer one is already kept."""

    from django.utils import timezone

    from almonium_studio.catalog.models import CoverDecision

    decided_at = decided_at or timezone.now()
    kept = CoverDecision.objects.filter(work_slug=decision["workSlug"]).first()
    if kept and kept.decided_at >= decided_at:
        return False
    CoverDecision.objects.update_or_create(
        work_slug=decision["workSlug"],
        defaults={"decision": decision, "decided_at": decided_at},
    )
    return True


def receive(row: dict[str, Any]) -> dict[str, Any]:
    """A decision another studio made (the laptop's, pushed by the sync): kept, and told to this
    environment's API. No model is asked. An older one than is kept is left."""

    from django.utils.dateparse import parse_datetime

    decision = row.get("decision")
    decided_at = parse_datetime(str(row.get("decided_at") or ""))
    if not isinstance(decision, dict) or not decision.get("workSlug") or decided_at is None:
        raise ValueError("A cover decision needs its decision and when it was decided.")
    if not keep(decision, decided_at):
        return {"taken": False, "status": "an equal or newer decision is kept here"}
    return {"taken": True, "status": tell(decision)}
