"""Resumable lexical resolution for a caller that supplies its own passage."""

import hashlib
import json

from django.db import transaction
from django.utils import timezone

from almonium_studio.catalog.models import PassageResolution
from almonium_studio.dictionary import (
    book_enrichment,
    book_senses,
    grammar_translation,
    sense_candidates,
)
from almonium_studio.jobs import outbox, waiting
from almonium_studio.processing import book_senses as resolver
from almonium_studio.processing import word_senses
from almonium_studio.processing.sense_instructions import instructions
from almonium_studio.spending import outside_calls


def _key(language, text):
    inputs = [
        language,
        text,
        resolver.VERSION,
        resolver.live_instructions(language),
        resolver.live_schema(language),
        resolver.SELECT,
        resolver.DISCOVER,
        instructions(language),
    ]
    return hashlib.sha256(json.dumps(inputs, ensure_ascii=False).encode()).hexdigest()


def _scope(language, text):
    inputs = [
        _key(language, text),
        word_senses.PROMPT,
        word_senses.VERIFY,
        word_senses.schema(language),
    ]
    return hashlib.sha256(json.dumps(inputs).encode()).hexdigest()


def _covers(job, target, word_start):
    if job.target == target and job.target_start == word_start:
        return True
    for sentence in job.sentences:
        for unit in sentence["units"]:
            if unit["status"] == "uncertain":
                continue
            for a, b in unit["parts"]:
                if sentence["text"][a:b].lower() != target:
                    continue
                if word_start is None or "start" not in sentence:
                    return job.text.lower().count(target) == 1
                if sentence["start"] + a == word_start:
                    return True
    return False


def cached_job(language, text, target=None, word_start=None):
    job = PassageResolution.objects.filter(key=_key(language, text), status="completed").first()
    if target and not job:
        jobs = PassageResolution.objects.filter(
            target_scope=_scope(language, text), status="completed"
        )
        job = next((item for item in jobs if _covers(item, target, word_start)), None)
    return job


def cached(language, text, target=None, word_start=None):
    job = cached_job(language, text, target, word_start)
    return _completed(job) if job else {"status": "unresolved"}


def job_key(language, text, target, word_start):
    if not target:
        return _key(language, text)
    inputs = [_scope(language, text), target, word_start]
    return hashlib.sha256(json.dumps(inputs).encode()).hexdigest()


@transaction.atomic
def submit(language, text, target=None, word_start=None):
    from almonium_studio.dictionary.tasks import resolve_passage

    if target:
        result = cached(language, text, target, word_start)
        if result["status"] == "completed":
            return result
    key = job_key(language, text, target, word_start)
    # A worker holds the row while tokenizing and reading dictionary candidates.
    # Ordinary polls only need the last committed status, even during a cold start.
    job, created = PassageResolution.objects.get_or_create(
        key=key,
        defaults={
            "language": language,
            "text": text,
            "target": target,
            "target_start": word_start,
            "target_scope": _scope(language, text) if target else None,
        },
    )
    stale = timezone.now() - timezone.timedelta(minutes=5)
    if created:
        outbox.enqueue(resolve_passage, key)
    elif job.status != "completed" and job.updated_at < stale:
        # Only recovery needs to write. Another poll or the worker may have
        # advanced the job since the read above.
        locked = (
            PassageResolution.objects.select_for_update(skip_locked=True, no_key=True)
            .filter(pk=key)
            .first()
        )
        if locked is None:
            return {"status": "pending"}
        job = locked
        if job.status != "completed" and job.updated_at < stale:
            job.status = "pending"
            job.save(update_fields=["status", "updated_at"])
            outbox.enqueue(resolve_passage, key)
    elif job.status == "pending":
        transaction.on_commit(lambda: waiting.send_if_due(resolve_passage.name, [key]), robust=True)
    if job.status != "completed":
        return {"status": job.status}
    return _completed(job)


def _completed(job):
    language = job.language
    for index, note in enumerate(grammar_translation.notes(job)):
        note.update(ref=job.key, index=index)
    links = dict(job.gaps.exclude(sense_id=None).values_list("key", "sense_id"))
    for sentence in job.sentences:
        for unit in sentence["units"]:
            if unit["status"] in book_enrichment.GAPS:
                sense = links.get(book_enrichment.key(language, unit))
                if sense:
                    book_enrichment.match(unit, sense)
    return {"status": "completed", "language": language, "sentences": job.sentences}


def add_definitions(result):
    """Read the published wording for whole texts without changing saved analysis."""
    matched = []
    forms = set()
    for sentence in result["sentences"]:
        for unit in sentence["units"]:
            if unit["status"] != "matched" or not unit.get("senseId"):
                continue
            matched.append(unit)
            forms.add(unit["headword"].strip().lower())
            if len(unit["parts"]) == 1:
                start, end = unit["parts"][0]
                forms.add(sentence["text"][start:end].lower())
    if not matched:
        return
    try:
        candidates = sense_candidates.lookup(result["language"], sorted(forms), timeout=1.5)
    except sense_candidates.DictionaryAway:
        # A temporary outage must not hide saved matches or start a new analysis.
        return
    definitions = {
        key: definition for rows in candidates.values() for key, _, _, definition in rows
    }
    for unit in matched:
        if definition := definitions.get(unit["senseId"]):
            unit["definition"] = definition


@transaction.atomic
def advance(key):
    job = PassageResolution.objects.select_for_update(no_key=True).get(pk=key)
    if job.status != "pending":
        return

    def ask(request):
        return book_senses.queued_answer(
            {
                "purpose": "discover_resolution",
                "tier": "balanced",
                "effort": "low",
                "salt": resolver.VERSION,
                "instructions": request["instructions"],
                "input": request["input"],
                "schema": request["schema"],
            },
            job.answers,
        )

    try:
        if job.target:
            job.sentences = word_senses.resolve(
                job.language,
                job.text,
                job.target,
                word_start=job.target_start,
                ask=ask,
                lookup=sense_candidates.lookup,
                state=job.answers,
            )
            job.answers = {}
        else:
            windows = list(resolver.windows(job.text, job.language))
            for index, (sentences, tokens) in enumerate(windows):
                if index < job.window:
                    continue
                analysis_by_start = {}
                units = resolver.resolve_window(
                    job.language,
                    sentences,
                    tokens,
                    ask=ask,
                    lookup=sense_candidates.lookup,
                    live_state=job.answers,
                    analysis_by_start=analysis_by_start,
                )
                for sentence in sentences:
                    first, surface = sentence["tokens"][0]
                    text = sentence["text"]
                    start = tokens[first - 1][1] - text.index(surface)
                    rows = []
                    for unit in units:
                        if start <= unit["parts"][0][0] < start + len(text):
                            rows.append(
                                {
                                    **unit,
                                    "parts": [[a - start, b - start] for a, b in unit["parts"]],
                                }
                            )
                    job.sentences.append(
                        {
                            "text": text,
                            "start": start,
                            "units": rows,
                            "analysis": analysis_by_start[first],
                        }
                    )
                job.answers = {}
                job.window += 1
                # Finish the final window in this transaction, without another
                # trip through the queue just to publish the result.
                if job.window < len(windows):
                    job.save()
                    return 0
        for sentence in job.sentences:
            for unit in sentence["units"]:
                if unit["status"] in book_enrichment.GAPS:
                    job.gaps.add(book_enrichment.gap_for(job.language, unit))
        job.status = "completed"
    except book_senses.Waiting as wait:
        job.save(update_fields=["answers", "updated_at"])
        return min(2, wait.seconds) if wait.seconds < 300 else wait.seconds
    except (ValueError, outside_calls.Refused):
        job.status = "failed"
        job.answers = {}
    job.save()
