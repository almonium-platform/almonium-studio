"""Serialize purchases of identical content across workers without holding a DB transaction."""

from __future__ import annotations

import uuid
from contextlib import contextmanager
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from almonium_studio.catalog.models import CallClaim
from almonium_studio.jobs.delivery import LeaseLost
from almonium_studio.jobs.heartbeat import pulse

LEASE = timedelta(minutes=5)


@transaction.atomic
def _take(digest, owner):
    now = timezone.now()
    row, created = CallClaim.objects.select_for_update(no_key=True).get_or_create(
        digest=digest, defaults={"owner": owner, "expires_at": now + LEASE}
    )
    if created:
        return True
    if row.expires_at > now:
        return False
    row.owner, row.expires_at = owner, now + LEASE
    row.save()
    return True


@contextmanager
def claim(digest, *, owner=None):
    """Only the holder may release or renew. A dead worker's claim expires."""
    owner = owner or uuid.uuid4()
    if not _take(digest, owner):
        yield False
        return
    ours = CallClaim.objects.filter(pk=digest, owner=owner)

    def renew():
        now = timezone.now()
        ours.filter(expires_at__gt=now).update(expires_at=now + LEASE)

    try:
        with pulse(renew):
            yield True
            if not ours.filter(expires_at__gt=timezone.now()).exists():
                raise LeaseLost
    finally:
        ours.delete()
