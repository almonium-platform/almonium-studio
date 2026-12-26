"""Persist chapter evidence, lease dictionary work, and reconcile published sense IDs."""

import hashlib
import json
import uuid
from contextlib import suppress

from django.db import transaction
from django.utils import timezone

from almonium_studio.catalog.models import EditionArtifact, LexiconGap, LexiconPublishRun
from almonium_studio.dictionary import book_senses, sense_candidates
from almonium_studio.dictionary.lexicon_writers import LANGUAGES, publish_targets, request_publish
from almonium_studio.processing.sense_instructions import instructions

GAPS = {"missing_entry", "missing_sense"}


def key(language, unit):
    fields = [language, unit["headword"].strip(), " ".join(unit["meaning"].split())]
    return hashlib.sha256(json.dumps(fields, ensure_ascii=False).encode()).hexdigest()


def gap_for(language, unit):
    gap, _ = LexiconGap.objects.select_for_update(no_key=True).get_or_create(
        key=key(language, unit),
        defaults=dict(
            language=language, headword=unit["headword"].strip(), meaning=unit["meaning"]
        ),
    )
    return gap


def enqueue(artifact):
    language = artifact.payload["language"]
    changed = False
    for units in artifact.payload["blocks"].values():
        for unit in units:
            if unit["status"] not in GAPS:
                continue
            gap = gap_for(language, unit)
            gap.artifacts.add(artifact)
            if gap.sense_id:
                word = gap.headword.lower()
                rows = sense_candidates.lookup(language, [word]).get(word, [])
                if any(row[0] == str(gap.sense_id) for row in rows):
                    match(unit, gap.sense_id)
                    changed = True
                else:
                    gap.sense_id = gap.awaiting_sense = gap.publish_run = None
                    gap.entry_requested = False
                    gap.available_at = timezone.now()
                    gap.save()
    if changed:
        artifact.save(update_fields=["payload"])


def match(unit, sense_id):
    unit.update(status="matched", senseId=str(sense_id))
    unit.pop("meaning", None)


def evidence(gap, artifact):
    if not book_senses.eligible(artifact.edition) or not artifact.chapter_id:
        return
    content = book_senses.blocks(artifact.chapter)
    if artifact.input_hash != book_senses.fingerprint(artifact.chapter, content):
        return
    for block, text in content:
        for unit in artifact.payload["blocks"].get(block, []):
            if unit["status"] in GAPS and key(gap.language, unit) == gap.pk:
                yield text, unit


def samples(gap):
    for artifact in gap.artifacts.filter(is_current=True).select_related(
        "chapter", "edition__work"
    ):
        yield from evidence(gap, artifact)
    for passage in gap.passages.filter(status="completed").only("sentences").iterator():
        for sentence in passage.sentences:
            for unit in sentence["units"]:
                if unit["status"] in GAPS and key(gap.language, unit) == gap.pk:
                    yield sentence["text"], unit


@transaction.atomic
def take():
    now = timezone.now()
    gap = (
        LexiconGap.objects.select_for_update(skip_locked=True, no_key=True)
        .filter(language__in=LANGUAGES, available_at__lte=now)
        .order_by("available_at", "key")
        .first()
    )
    if gap is None:
        return
    for text, unit in samples(gap):
        gap.claim = uuid.uuid4()
        gap.available_at = now + timezone.timedelta(hours=2)
        gap.save()
        parts = unit["parts"]
        start = max(0, parts[0][0] - 200)
        end = min(len(text), parts[-1][1] + 200)
        word = gap.headword.lower()
        rows = sense_candidates.lookup(gap.language, [word], with_headword=True).get(word, [])
        return dict(
            key=gap.key,
            claim=str(gap.claim),
            language=gap.language,
            language_guidance=instructions(gap.language),
            headword=gap.headword,
            meaning=gap.meaning,
            context=text[start:end],
            parts=[[a - start, b - start] for a, b in parts],
            candidates=sorted(rows),
            awaiting=str(gap.awaiting_sense or ""),
            entry_requested=gap.entry_requested,
        )
    # A later reappearance of this meaning can supply fresh evidence.
    gap.available_at = now + timezone.timedelta(days=1)
    gap.claim = None
    gap.save()


def lock_maps(key):
    # Enqueue holds a chapter map before its gaps. Keep that order on reconciliation.
    list(
        EditionArtifact.objects.select_for_update(no_key=True)
        .filter(lexicongap=key, is_current=True)
        .order_by("pk")
        .values_list("pk", flat=True)
    )


def link_published(gap, sense):
    word = gap.headword.lower()
    rows = sense_candidates.lookup(gap.language, [word]).get(word, [])
    if not any(str(sense) == row[0] for row in rows):
        raise ValueError("The requested sense has not been published for this word.")
    gap.sense_id = sense
    for artifact in (
        EditionArtifact.objects.select_for_update(of=("self",), no_key=True)
        .filter(lexicongap=gap, is_current=True)
        .select_related("edition__work", "chapter")
    ):
        changed = False
        for _, unit in evidence(gap, artifact):
            match(unit, sense)
            changed = True
        if changed:
            artifact.save(update_fields=["payload"])


@transaction.atomic
def finish(data):
    if data["state"] == "matched":
        lock_maps(data["key"])
    gap = (
        LexiconGap.objects.select_for_update(no_key=True)
        .filter(pk=data["key"], claim=data["claim"])
        .first()
    )
    if not gap:
        return False
    state = data["state"]
    gap.available_at = None
    if state == "matched":
        sense = uuid.UUID(data["sense"])
        link_published(gap, sense)
    elif state in ("waiting", "retry"):
        gap.available_at = timezone.now() + timezone.timedelta(minutes=10)
        gap.entry_requested = gap.entry_requested or data.get("entry_requested") is True
        if data.get("sense"):
            gap.awaiting_sense = uuid.UUID(data["sense"])
            if "local" in publish_targets() and (
                not gap.publish_run_id or gap.publish_run.status == LexiconPublishRun.Status.FAILED
            ):
                # The live dictionary is filled on a timer; a scratch one only on request.
                # If another run holds the publisher, ask again on the next check.
                with suppress(ValueError):
                    gap.publish_run = request_publish(
                        target="local", languages=gap.language, by="book enrichment"
                    )

    elif state != "review":
        raise ValueError("Unknown enrichment result.")
    gap.note = str(data.get("note", state))[:1000]
    gap.claim = None
    gap.save()
    return True
