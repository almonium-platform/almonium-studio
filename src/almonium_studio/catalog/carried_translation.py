"""Bring the chapters a translation was paid for in another Studio to the book as it stands here.

Six translations stood failed when the library moved to production on 22 December 2026:
Buddenbrooks into English, French and Spanish, The Golem into English, Quincas Borba and Os
Maias into Spanish. Every chapter of each had been written and paid for in November, on the
owner's laptop, and one refused chapter had refused the book. The answers stayed in the
laptop's ledger. The books went on being worked on where the library is: publishers' pages
were taken out, the German was respelled, and Os Maias had its paragraphs cut again.

``stored`` reads a translation's answers out of the ledger that holds them, paragraph by
paragraph, each beside the text it was written from. ``carry`` holds them against the book
as it stands and files, for each chapter whose every paragraph has its answer, that answer
as a chapter of a run that did not finish. Starting the translation then finds those
chapters by what is asked (``ai_translation._paid_before``), checks them as it checks any
answer, and asks only for what is left.

A paragraph has its answer where its words are the ones the answer was written from: the
same text; the same words set otherwise (line ends, quotation marks, ß for ss); a few
letters respelled; or the words of several stored pieces that are one paragraph today,
whose answers are joined as ``text_cleanup`` joins a translation that exists. Anything else
is left to be asked. Both editors read the whole translation against today's text
afterwards, as they read every translation.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Any

from django.utils import timezone

from almonium_studio.ai.translation import ChapterTranslation
from almonium_studio.catalog.ai_translation import (
    PROMPT_NAME,
    _chapters_to_translate,
    _configuration,
    _manifest_entry,
    _output_text,
    _register_of,
    _system_prompt,
    _validate_chapter,
    _writer_configuration,
)
from almonium_studio.catalog.models import AIRun, Edition
from almonium_studio.catalog.paragraph_mend import _key, _unwrapped
from almonium_studio.catalog.text_cleanup import _CLOSING

# How many letters of a paragraph may be spelled otherwise today ("Thür", "Tür"; "giebt",
# "gibt"): two, one in a paragraph of under fifty letters, none under twenty-five, and one
# in a hundred of a long one. The 42 respelled paragraphs of Buddenbrooks and The Golem
# differed by one letter or two.
RESPELLED_LETTERS = 2
LETTERS_FOR_ONE = 25
RESPELLED_SHARE = 100
EXECUTION = "carried"


def stored(edition: Edition) -> dict[str, Any]:
    """The answers this Studio's ledger holds for a translation that is not written, by
    paragraph and in the source's order, each with the text it was written from.

    Only the runs made since the source last changed here are read: an older answer was
    written from a text this Studio no longer has.
    """

    source = edition.source_edition
    rows = [block for _, blocks in _chapters_to_translate(source) for block in blocks]
    last_change = max((block.updated_at for block in rows), default=None)
    answers: dict[str, dict] = {}
    runs = []
    earlier = (
        edition.ai_runs.filter(prompt_template__name=PROMPT_NAME)
        .exclude(status=AIRun.Status.SUCCEEDED)
        .select_related("model_configuration", "prompt_template")
        .order_by("-created_at")
    )
    for run in earlier:
        if last_change is None or run.created_at < last_change:
            continue
        taken = 0
        for line in ((run.response_payload or {}).get("direct_lines") or {}).values():
            response = line.get("response") or {}
            if response.get("status_code") != 200:
                continue
            try:
                chapter = ChapterTranslation.model_validate_json(_output_text(response["body"]))
            except ValueError:
                continue
            for block in chapter.blocks:
                if block.text.strip() and block.block_id not in answers:
                    answers[block.block_id] = block.model_dump()
                    taken += 1
        if taken:
            runs.append(
                {
                    "id": str(run.id),
                    "provider": run.model_configuration.provider,
                    "model": run.model_configuration.model,
                    "prompt": [run.prompt_template.name, run.prompt_template.version],
                    "created_at": run.created_at.isoformat(),
                    "paragraphs": taken,
                }
            )
    return {
        "edition": edition.slug,
        "language": edition.language,
        "source": source.slug,
        "runs": runs,
        "paragraphs": [
            [block.block_id, block.text, answers[block.block_id]]
            for block in rows
            if block.block_id in answers
        ],
    }


@dataclass
class Carried:
    chapters: int = 0  # the chapters the translation is asked in, here and today
    lines: dict[str, dict] = field(default_factory=dict)  # the ones that have their answer
    how: Counter = field(default_factory=Counter)  # how their paragraphs were found
    left: dict[str, str] = field(default_factory=dict)  # the ones to ask, and why
    run: AIRun | None = None


def carry(edition: Edition, answers: dict[str, Any], *, tier: str, apply: bool = False) -> Carried:
    """File what ``stored`` read elsewhere as chapters of this translation, where the book
    still holds the words they were written from. Without ``apply`` nothing is written."""

    if answers["edition"] != edition.slug or answers["language"] != edition.language:
        raise ValueError(f"These are the chapters of {answers['edition']}, not {edition.slug}.")
    if edition.parallel_role != Edition.ParallelRole.PARALLEL or edition.blocks.exists():
        raise ValueError(f"{edition.slug} is not a translation waiting to be written.")
    source = edition.source_edition
    configuration, prompt_template = _configuration(tier)
    system_prompt = _system_prompt(prompt_template, edition, _register_of(edition))
    # the chapters are filed under the model that wrote most of them, so the translation
    # written from them names it and not the model this Studio would ask today
    writer = max(answers["runs"], key=lambda run: run["paragraphs"], default={})
    written_by = _writer_configuration(
        writer.get("provider") or configuration.provider,
        writer.get("model") or configuration.model,
        configuration,
    )
    paragraphs = answers["paragraphs"]
    place = {block_id: index for index, (block_id, _, _) in enumerate(paragraphs)}
    words = [_key(text) for _, text, _ in paragraphs]

    found = Carried()
    manifest = {}
    for chapter, rows in _chapters_to_translate(source):
        found.chapters += 1
        custom_id = f"chapter-{chapter.sequence}"
        entry = _manifest_entry(chapter, rows, configuration, prompt_template, system_prompt)
        blocks, how = [], Counter()
        for row in rows:
            answer = _answer(row, paragraphs, place, words)
            if isinstance(answer, str):
                found.left[custom_id] = answer
                break
            blocks.append(answer[0])
            how[answer[1]] += 1
        else:
            try:
                _validate_chapter(
                    ChapterTranslation.model_validate({"blocks": blocks}),
                    entry,
                    source_edition=source,
                    target_language=edition.language,
                )
            except ValueError as error:
                found.left[custom_id] = str(error)[:300]
                continue
            found.lines[custom_id] = _line(custom_id, blocks)
            found.how += how
            manifest[custom_id] = entry
    if apply and found.lines:
        digest = hashlib.sha256(
            json.dumps([answers["runs"], manifest], sort_keys=True).encode()
        ).hexdigest()
        now = timezone.now()
        found.run, _ = AIRun.objects.update_or_create(
            idempotency_key=f"{edition.id}:{EXECUTION}:{digest}",
            defaults={
                "edition": edition,
                "model_configuration": written_by,
                "prompt_template": prompt_template,
                "input_hash": digest,
                # not finished and not to be counted: the Studio that asked has the bill
                "status": AIRun.Status.FAILED,
                "imported_answer": True,
                "error": (
                    f"{len(manifest)} chapter(s) written in another Studio, held here until "
                    "the translation is started."
                ),
                "started_at": now,
                "finished_at": now,
                "request_payload": {
                    "tier": tier,
                    "execution": EXECUTION,
                    "manifest": manifest,
                    "carried": {"runs": answers["runs"], "how": dict(found.how)},
                },
                "response_payload": {"direct_lines": found.lines},
            },
        )
    return found


def _answer(row, paragraphs: list, place: dict[str, int], words: list[str]):
    """The stored answer for one block of today's text and how it was found, or why not."""

    first = place.get(row.block_id)
    if first is None:
        return f"{row.block_id} has no answer"
    answer = dict(paragraphs[first][2])
    was = paragraphs[first][1]
    if was == row.text:
        return answer, "same"
    whole = _key(row.text)
    pieces = _pieces(words, first, whole)
    if pieces == 1:
        how = "set otherwise"
    elif pieces > 1:
        how = "joined"
    elif _respelled(words[first], whole):
        pieces, how = 1, "respelled"
    else:
        return f"{row.block_id} holds other words than its answer was written from"
    parts = paragraphs[first : first + pieces]
    # as text_cleanup joins a translation that exists: the lines of a paragraph are one
    # line, its pieces stand a space apart, and the lines of a stanza stay lines
    stanza = "\n" in row.text
    unwrap = not stanza and (pieces > 1 or "\n" in was)
    text = ""
    for _, _, part in parts:
        piece = _unwrapped(part["text"]) if unwrap else part["text"]
        tight = not stanza and piece[:1] in _CLOSING
        gap = "" if tight or not text or not piece else ("\n" if stanza else " ")
        text += gap + piece
    answer["text"] = text
    if pieces > 1:
        answer["sentence_count_changed"] = any(p["sentence_count_changed"] for _, _, p in parts)
        answer["confidence"] = min(p["confidence"] for _, _, p in parts)
        answer["note"] = " ".join(p["note"] for _, _, p in parts if p["note"])
    return answer, how


def _pieces(words: list[str], first: int, whole: str) -> int:
    """How many stored paragraphs from ``first`` on are together the words ``whole``."""

    if words[first] == whole:
        return 1
    joined, place = "", first
    while place < len(words) and len(joined) < len(whole):
        if not whole.startswith(joined + words[place]):
            return 0
        joined += words[place]
        place += 1
    return place - first if joined == whole else 0


def _respelled(was: str, now: str) -> bool:
    """Whether two paragraphs differ by no more than a few letters of spelling."""

    allowed = max(min(RESPELLED_LETTERS, len(now) // LETTERS_FOR_ONE), len(now) // RESPELLED_SHARE)
    if not allowed or abs(len(was) - len(now)) > allowed:
        return False
    changed = sum(
        max(was_end - was_start, now_end - now_start)
        for tag, was_start, was_end, now_start, now_end in SequenceMatcher(
            None, was, now, autojunk=False
        ).get_opcodes()
        if tag != "equal"
    )
    return changed <= allowed


def _line(custom_id: str, blocks: list[dict]) -> dict[str, Any]:
    """A chapter's answer in the shape a provider's is kept in, with no tokens to count."""

    text = json.dumps({"blocks": blocks}, ensure_ascii=False)
    message = {"type": "message", "content": [{"type": "output_text", "text": text}]}
    return {
        "custom_id": custom_id,
        "response": {"status_code": 200, "body": {"output": [message], "usage": {}}},
    }
