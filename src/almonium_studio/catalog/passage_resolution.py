"""Resumable lexical resolution for a caller that supplies its own passage."""

import hashlib
import json

from django.db import transaction
from django.utils import timezone

from almonium_studio.catalog import book_enrichment, book_senses, outside_calls, sense_candidates
from almonium_studio.catalog.models import PassageResolution
from almonium_studio.processing import book_senses as resolver
from almonium_studio.processing.sense_instructions import instructions


def _key(language, text):
    inputs = [
        language,
        text,
        resolver.VERSION,
        resolver.MODEL,
        resolver.SELECT,
        resolver.DISCOVER,
        instructions(language),
    ]
    return hashlib.sha256(json.dumps(inputs, ensure_ascii=False).encode()).hexdigest()


def cached(language, text):
    job = PassageResolution.objects.filter(key=_key(language, text), status="completed").first()
    return _completed(job) if job else {"status": "unresolved"}


@transaction.atomic
def submit(language, text):
    from almonium_studio.catalog.tasks import resolve_passage

    key = _key(language, text)
    job, created = PassageResolution.objects.select_for_update().get_or_create(
        key=key, defaults={"language": language, "text": text}
    )
    if created or (
        job.status != "completed"
        and job.updated_at < timezone.now() - timezone.timedelta(minutes=5)
    ):
        job.status = "pending"
        job.save(update_fields=["status", "updated_at"])
        transaction.on_commit(lambda: resolve_passage.delay(key))
    if job.status != "completed":
        return {"status": job.status}
    return _completed(job)


def _completed(job):
    language = job.language
    links = dict(job.gaps.exclude(sense_id=None).values_list("key", "sense_id"))
    for sentence in job.sentences:
        for unit in sentence["units"]:
            if unit["status"] in book_enrichment.GAPS:
                sense = links.get(book_enrichment.key(language, unit))
                if sense:
                    book_enrichment.match(unit, sense)
    return {"status": "completed", "language": language, "sentences": job.sentences}


@transaction.atomic
def advance(key):
    job = PassageResolution.objects.select_for_update().get(pk=key)
    if job.status != "pending":
        return

    def ask(request):
        return book_senses.queued_answer(
            dict(request, purpose="discover_resolution", caller="discover", live=True), job.answers
        )

    try:
        for index, (sentences, tokens) in enumerate(resolver.windows(job.text, job.language)):
            if index < job.window:
                continue
            units = resolver.resolve_window(
                job.language, sentences, tokens, ask=ask, lookup=sense_candidates.lookup
            )
            for sentence in sentences:
                first, surface = sentence["tokens"][0]
                text = sentence["text"]
                start = tokens[first - 1][1] - text.index(surface)
                rows = []
                for unit in units:
                    if start <= unit["parts"][0][0] < start + len(text):
                        rows.append(
                            {**unit, "parts": [[a - start, b - start] for a, b in unit["parts"]]}
                        )
                job.sentences.append({"text": text, "units": rows})
            job.answers = {}
            job.window += 1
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
