"""Lossless chapter packs for the detailed sentence alignment evidence."""

import json
import time
import zlib
from dataclasses import dataclass

from django.db import connection, transaction
from django.db.models import Count, F

from almonium_studio.catalog.models import AlignmentEvidencePack, Edition, EditionArtifact

PACK_LIMIT = 256


def _encode(payloads):
    data = json.dumps(payloads, sort_keys=True, separators=(",", ":")).encode()
    return zlib.compress(data, level=6)


def _decode(body):
    return json.loads(zlib.decompress(body))


def _indexed_payload(payload):
    # These two lookups still run against the JSON field in PostgreSQL.
    if "adjudication" in payload and "base" in payload["adjudication"]:
        return {"adjudication": {"base": payload["adjudication"]["base"]}}
    return {}


def payloads_for(artifacts):
    """Load each pack once and retain payloads of rows read before a concurrent cleanup."""

    artifacts = list(artifacts)
    result = {}
    for _attempt in range(2):
        pack_ids = {row.evidence_pack_id for row in artifacts if row.evidence_pack_id}
        packs = {
            pack_id: _decode(body)
            for pack_id, body in AlignmentEvidencePack.objects.filter(id__in=pack_ids).values_list(
                "id", "body"
            )
        }
        missing = []
        for row in artifacts:
            if row.evidence_pack_id is None:
                result[row.id] = row.payload
                continue
            pack = packs.get(row.evidence_pack_id, {})
            key = str(row.id)
            if key in pack:
                result[row.id] = pack[key]
            else:
                missing.append(row.id)
        if not missing:
            return result
        artifacts = list(EditionArtifact.objects.filter(id__in=missing))
    if any(row.id not in result for row in artifacts):
        raise ValueError("A sentence alignment points to missing packed evidence.")
    return result


def payload_for(artifact):
    if not getattr(artifact, "evidence_pack_id", None):
        return artifact.payload
    return payloads_for([artifact])[artifact.id]


@dataclass
class Packing:
    packs: int = 0
    artifacts: int = 0
    compressed_bytes: int = 0


def pack_pending(*, budget_seconds=0, work_slug=None):
    """Pack pending evidence, committing one bounded chapter batch at a time."""

    start = time.monotonic()
    pending = EditionArtifact.objects.filter(
        kind=EditionArtifact.Kind.SENTENCE_ALIGNMENT,
        evidence_pack__isnull=True,
    )
    selected = pending.filter(edition__work__slug=work_slug) if work_slug else pending
    group_fields = ("edition_id", "chapter_id", "pipeline_run_id")
    groups = list(selected.order_by(*group_fields).values_list(*group_fields).distinct())
    locking = {"skip_locked": True} if connection.features.has_select_for_update_skip_locked else {}
    counts = Packing()
    for edition_id, chapter_id, run_id in groups:
        chapter_rows = pending.filter(
            edition_id=edition_id, chapter_id=chapter_id, pipeline_run_id=run_id
        )
        while True:
            if budget_seconds and time.monotonic() - start >= budget_seconds:
                return counts
            with transaction.atomic():
                if (
                    not Edition.objects.select_for_update(no_key=True, **locking)
                    .filter(pk=edition_id)
                    .exists()
                ):
                    break
                rows = list(
                    chapter_rows.select_for_update(no_key=True, **locking).order_by("id")[
                        :PACK_LIMIT
                    ]
                )
                if not rows:
                    break
                body = _encode({str(row.id): row.payload for row in rows})
                pack = AlignmentEvidencePack.objects.create(
                    edition_id=edition_id, body=body, entries=len(rows)
                )
                for row in rows:
                    row.evidence_pack_id = pack.id
                    row.payload = _indexed_payload(row.payload)
                EditionArtifact.objects.bulk_update(rows, ["payload", "evidence_pack"])
                counts.artifacts += len(rows)
                counts.packs += 1
                counts.compressed_bytes += len(body)
    return counts


def unpack(*, work_slug=None):
    """Restore inline payloads before going back to a build without pack support."""

    packs = AlignmentEvidencePack.objects.order_by("id")
    if work_slug is not None:
        packs = packs.filter(edition__work__slug=work_slug)
    count = 0
    for pack_id in packs.values_list("id", flat=True).iterator():
        with transaction.atomic():
            members = list(
                EditionArtifact.objects.select_for_update(no_key=True)
                .filter(evidence_pack_id=pack_id)
                .order_by("id")
            )
            payloads = payloads_for(members)
            for member in members:
                member.payload = payloads[member.id]
                member.evidence_pack_id = None
            EditionArtifact.objects.bulk_update(members, ["payload", "evidence_pack"])
            AlignmentEvidencePack.objects.filter(id=pack_id).delete()
            count += len(members)
    return count


def prune_packs(*, edition_id=None):
    """Remove evidence no artifact references after retirement, replacement or purge."""

    packs = AlignmentEvidencePack.objects.all()
    if edition_id is not None:
        packs = packs.filter(edition_id=edition_id)
    sparse = packs.annotate(live=Count("artifacts")).filter(live__lt=F("entries"))
    count = 0
    for pack_id in list(sparse.values_list("id", flat=True)):
        with transaction.atomic():
            members = set(
                str(artifact_id)
                for artifact_id in EditionArtifact.objects.select_for_update(no_key=True)
                .filter(evidence_pack_id=pack_id)
                .order_by("id")
                .values_list("id", flat=True)
            )
            pack = packs.select_for_update(no_key=True).filter(id=pack_id).first()
            if pack is None or len(members) == pack.entries:
                continue
            if members:
                all_payloads = _decode(pack.body)
                pack.body = _encode({key: all_payloads[key] for key in members})
                pack.entries = len(members)
                pack.save(update_fields=["body", "entries"])
            else:
                pack.delete()
            count += 1
    return count
