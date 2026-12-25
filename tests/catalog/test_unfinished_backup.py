import runpy
from pathlib import Path

import pytest
from django.utils import timezone

from almonium_studio.catalog.models import (
    Edition,
    EditionChange,
    EditionFingerprint,
    PipelineRun,
    SyncPeerEdition,
    Work,
)
from almonium_studio.publishing import sync


@pytest.mark.django_db
def test_backup_selects_unsynced_and_active_editions_and_their_sources():
    unfinished = runpy.run_path(str(Path(__file__).resolve().parents[2] / "backup/unfinished.py"))[
        "unfinished"
    ]

    def published(slug):
        work = Work.objects.create(title=slug, slug=slug, author="Test")
        e = Edition.objects.create(work=work, slug=slug, language="en", status="published")
        now = timezone.now()
        EditionFingerprint.objects.create(
            edition=e, fingerprint="old", reader_fingerprint="fp", marker=now, changed_at=now
        )
        work_fp = sync._work_fingerprints([e])[str(e.id)]["fingerprint"]
        SyncPeerEdition.objects.create(
            edition_id=e.id, slug=slug, peer="prod", base=sync._combined_fingerprint("fp", work_fp)
        )
        return e

    complete, source, active, changed = [
        published(k) for k in ("complete", "source", "active", "changed")
    ]
    draft = Edition.objects.create(
        work=source.work,
        source_edition=source,
        slug="draft",
        edition_type="adaptation",
        status="ready",
    )
    PipelineRun.objects.create(edition=active, status="running", stage="translate")
    EditionChange.objects.filter(edition_id__in=[complete.id, source.id]).delete()
    changed.work.author = "Changed"
    changed.work.save()
    roots, selected = unfinished()
    assert roots == {draft.id, active.id, changed.id}
    assert selected == roots | {source.id}
    assert complete.id not in selected
