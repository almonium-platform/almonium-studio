import json
from types import SimpleNamespace
from uuid import uuid4

import pytest
from django.utils import timezone

from almonium_studio.catalog.models import (
    Chapter,
    ContentBlock,
    Edition,
    EditionArtifact,
    LexiconGap,
    Work,
)
from almonium_studio.dictionary import book_enrichment, book_gap_rechecks, book_senses
from almonium_studio.languages import LANGUAGE_CODES


@pytest.mark.django_db
def test_rechecks_and_writers_cover_the_language_registry():
    for lang in LANGUAGE_CODES:
        LexiconGap.objects.create(key=lang, language=lang)
    now = timezone.now()
    active = set(book_gap_rechecks.due(now).values_list("language", flat=True))
    assert LANGUAGE_CODES - active == set(book_gap_rechecks.WRITER_LANGUAGES)
    LexiconGap.objects.update(available_at=None)
    assert set(book_gap_rechecks.due(now).values_list("language", flat=True)) == LANGUAGE_CODES


@pytest.mark.django_db
def test_finnish_gap_waits_for_a_published_contextual_match(monkeypatch):
    work = Work.objects.create(slug="fi-book", original_language="fi")
    edition = Edition.objects.create(
        work=work,
        slug="fi-edition",
        language="fi",
        edition_type=Edition.EditionType.ORIGINAL,
        status=Edition.Status.PUBLISHED,
    )
    chapter = Chapter.objects.create(edition=edition, sequence=1)
    ContentBlock.objects.create(
        chapter=chapter,
        edition=edition,
        sequence=1,
        block_id="p",
        text="Hän istui kuusen juurella.",
    )
    unit = dict(headword="juuri", meaning="puun tyvi", parts=[[17, 25]], status="missing_sense")
    artifact = EditionArtifact.objects.create(
        edition=edition,
        chapter=chapter,
        kind=book_senses.KIND,
        input_hash=book_senses.fingerprint(chapter, book_senses.blocks(chapter)),
        payload={"language": "fi", "blocks": {"p": [unit]}},
    )
    book_enrichment.enqueue(artifact)
    gap = LexiconGap.objects.get()
    assert book_enrichment.take() is None
    bank = {}
    requests = []
    answer = {"sense": ""}
    monkeypatch.setattr(book_gap_rechecks.sense_candidates, "lookup", lambda *_: bank)
    monkeypatch.setattr(
        book_gap_rechecks.outside_calls,
        "queue",
        lambda req: requests.append(req) or SimpleNamespace(pk=uuid4()),
    )
    monkeypatch.setattr(
        book_gap_rechecks.outside_calls,
        "answer_of",
        lambda _: {"status": "completed", "text": json.dumps(answer)},
    )

    def tick():
        LexiconGap.objects.filter(pk=gap.pk).update(recheck_at=timezone.now())
        book_gap_rechecks.run()

    tick()
    assert requests == []
    bank["juuri"] = [(str(uuid4()), "juuri", "ADV", "täsmälleen")]
    tick()
    tick()
    tick()
    assert len(requests) == 1
    artifact.refresh_from_db()
    assert artifact.payload["blocks"]["p"][0]["status"] == "missing_sense"
    answer["sense"] = str(uuid4())
    bank["juuri"].append((answer["sense"], "juuri", "NOUN", "puun tyvi"))
    tick()
    tick()
    assert len(requests) == 2
    artifact.refresh_from_db()
    gap.refresh_from_db()
    assert str(gap.sense_id) == artifact.payload["blocks"]["p"][0]["senseId"] == answer["sense"]
    assert not gap.entry_requested and gap.publish_run_id is None
