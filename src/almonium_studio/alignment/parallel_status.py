"""What each parallel companion of an edition offers the reader right now.

Paragraph pairing is inherited from the canonical block groups and is either
complete or absent. Sentence highlights come from an offline embedding job per
pair, keyed by the text of both sides, so a correction on either side retires
them and the reader silently drops back to paragraph pairing. This module
measures that gap per pair and re-queues the job where one used to exist.

Two editions that were each made from the original (an adaptation and a
translation, or two translations) have no job of their own: the reader joins
their sentences through the original (alignment/sentence_bridge.py), so such a
pair is as current as its two alignments with the original are.
"""

import logging

from django.conf import settings

from almonium_studio.alignment.offline_sentence_alignment import (
    available_models,
    digest_of,
    processor_version,
    queue_alignment,
    runs_of_pair,
    text_digest,
)
from almonium_studio.alignment.parallel_content import (
    canonical_root,
    common_origin,
    inherited_pairs,
    pair_hashes,
)
from almonium_studio.catalog.models import Edition, EditionArtifact, PipelineRun
from almonium_studio.spending import estimates

logger = logging.getLogger(__name__)

# Rendered as a status chip: the class the admin already uses for that mood.
BADGES = {
    "current": "succeeded",
    "running": "queued",
    "stale": "review",
    "failed": "failed",
    "missing": "missing",
    "incomplete": "failed",
    "bridged": "succeeded",
    "bridge-waiting": "review",
}


def companions(edition):
    """The other editions this one can be read beside, canonical first."""

    if not edition.supports_parallel_reading:
        return []
    return list(
        Edition.objects.filter(
            work=edition.work,
            parallel_role__in=[Edition.ParallelRole.CANONICAL, Edition.ParallelRole.PARALLEL],
        )
        .exclude(id=edition.id)
        .order_by("parallel_role", "language", "cefr_level")
    )


def latest_run(edition, other):
    return runs_of_pair(edition.id, other.id).first()


def _is_for_this_text(run, edition, other, digests, read):
    """Whether the job was queued for the text and sentences the pair has now."""

    if run.edition_id != edition.id:
        return run.input_hash == text_digest(inherited_pairs(other, edition, read))
    return run.input_hash == digest_of([forward for forward, _backward in digests])


def pair_status(edition, other, read=None):
    """Where the pair's own sentence job stands. ``read`` as in ``inherited_pairs``."""

    read = {} if read is None else read
    pairs = inherited_pairs(edition, other, read)
    run = latest_run(edition, other)
    status = {
        "other": other,
        "total": len(pairs),
        "complete": bool(pairs),
        "current": 0,
        "reusable": 0,
        "changed": 0,
        "run": run,
        "model": (run.summary.get("model") if run else None),
        # A corrected paragraph has no sentences until they are split again; the split queues
        # the pair, and a job queued before it would only fail on the missing ones.
        "unsplit": any(b.text.strip() and not b.sentences for pair in pairs for b in pair),
        "state": "incomplete",
    }
    if not pairs:
        status["badge"] = BADGES[status["state"]]
        return status
    versions = [processor_version(model) for model in available_models()]
    digests = [pair_hashes(p, s) for p, s in pairs]
    wanted = {digest for both in digests for digest in both}
    # Every alignment of the two editions, sifted here: naming a long book's fifteen thousand
    # hashes in the query takes several times as long.
    rows = [
        (digest, is_current)
        for digest, is_current in EditionArtifact.objects.filter(
            kind=EditionArtifact.Kind.SENTENCE_ALIGNMENT,
            edition__in=[edition, other],
            processor_version__in=versions,
        )
        .order_by()
        .values_list("input_hash", "is_current")
        if digest in wanted
    ]
    current_hashes = {digest for digest, is_current in rows if is_current}
    retired_hashes = {digest for digest, is_current in rows if not is_current}
    embed_chars = 0
    for (forward, backward), (primary, secondary) in zip(digests, pairs, strict=True):
        if forward in current_hashes or backward in current_hashes:
            status["current"] += 1
        elif forward in retired_hashes or backward in retired_hashes:
            # The text is unchanged: a re-run serves this block from cache.
            status["reusable"] += 1
        else:
            status["changed"] += 1
            embed_chars += len(primary.text) + len(secondary.text)
    status["embed_chars"] = embed_chars
    model = status["model"] if status["model"] in available_models() else None
    status["estimate"] = estimates.offline_alignment(
        embed_chars, model or settings.NLP_EMBEDDING_MODEL
    )
    # Whether the last job was for the text and sentences the pair has now.
    status["same_text"] = bool(run) and _is_for_this_text(run, edition, other, digests, read)
    if status["same_text"] and run.status in (
        PipelineRun.Status.QUEUED,
        PipelineRun.Status.RUNNING,
    ):
        status["state"] = "running"
    elif status["current"] == len(pairs):
        status["state"] = "current"
    elif run and run.status == PipelineRun.Status.FAILED:
        status["state"] = "failed"
    elif run is None and not rows:
        status["state"] = "missing"
    else:
        status["state"] = "stale"
    status["badge"] = BADGES[status["state"]]
    return status


def _bridged_status(edition, other, origin, legs, read):
    """A pair with no job of its own: both were made from ``origin`` and are read through it."""

    pairs = inherited_pairs(edition, other, read)
    for made in (edition, other):
        if made.id not in legs:
            legs[made.id] = pair_status(origin, made, read)
    # Whose alignment with the original the join is still waiting for.
    waiting_for = [made for made in (edition, other) if legs[made.id]["state"] != "current"]
    state = "incomplete" if not pairs else "bridge-waiting" if waiting_for else "bridged"
    return {
        "other": other,
        "total": len(pairs),
        "complete": bool(pairs),
        "run": None,
        "model": None,
        "origin": origin,
        "waiting_for": waiting_for,
        "state": state,
        "badge": BADGES[state],
    }


def companion_rows(edition):
    # Each edition's blocks are read once, and each alignment with the original measured
    # once, however many rows need them.
    read, legs, rows = {}, {}, []
    root = canonical_root(edition)
    for other in companions(edition):
        origin = common_origin(edition, other)
        # A pair staff aligned directly keeps its own job and its own state.
        if origin is not None and latest_run(edition, other) is None:
            rows.append(_bridged_status(edition, other, origin, legs, read))
            continue
        rows.append(pair_status(edition, other, read))
        if other.id == root:
            # The original's own row is this edition's alignment with it.
            legs[edition.id] = rows[-1]
    return rows


def refresh_sentence_alignment(edition):
    """Re-queue the offline sentence job for every companion pair that lost it.

    Only pairs that were aligned before are queued, in the orientation and
    with the model of their last run, so a correction never starts embedding
    work nobody asked for. Unchanged blocks are served from the retired cache.
    """

    queued = []
    for status in companion_rows(edition):
        if status["state"] not in {"stale", "failed"} or status["unsplit"]:
            continue
        run = status["run"]
        primary_id, secondary_id = (
            (run.edition_id, run.summary["secondary_id"])
            if run
            else (edition.id, status["other"].id)
        )
        model = status["model"] if status["model"] in available_models() else None
        try:
            queued.append(queue_alignment(primary_id, secondary_id, model=model))
        except ValueError as error:
            logger.warning(
                "Could not refresh sentence alignment between %s and %s: %s",
                edition.slug,
                status["other"].slug,
                error,
            )
    return queued
