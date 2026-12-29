"""Presentation-free inherited correspondence for generated edition families."""

import hashlib
import json

from django.conf import settings

from almonium_studio.ai.models import kept_as
from almonium_studio.alignment import sentence_bridge
from almonium_studio.alignment.alignment_evidence import payloads_for
from almonium_studio.catalog.models import Edition, EditionArtifact


def _hashed_side(block):
    # Include segmentation itself: changing the NLP version/boundaries cannot reuse spans.
    return json.dumps(
        [
            str(block.id),
            block.text,
            block.sentences,
            str(block.align_group),
            block.edition.language,
        ],
        sort_keys=True,
    )


def pair_hash(primary, secondary):
    return pair_hashes(primary, secondary)[0]


def pair_hashes(primary, secondary):
    """The pair's hash read from either side: (primary first, secondary first)."""

    first, second = _hashed_side(primary), _hashed_side(secondary)
    return tuple(
        hashlib.sha256(f"[{one}, {other}]".encode()).hexdigest()
        for one, other in ((first, second), (second, first))
    )


def canonical_root(edition):
    seen = set()
    while edition.source_edition_id:
        if edition.id in seen:
            raise ValueError("Cyclic edition lineage")
        seen.add(edition.id)
        edition = edition.source_edition
    return edition.id


def _blocks(edition, read):
    """An edition's blocks in reading order, read once per ``read`` where one is passed."""

    if read is not None and edition.id in read:
        return read[edition.id]
    # The edition and the chapters are given to the blocks here: joined to the query, both
    # would be sent and built again for every paragraph of a book.
    chapters = {chapter.id: chapter for chapter in edition.chapters.all()}
    ordered = edition.blocks.order_by("chapter__sequence", "sequence")
    if read is not None:
        # Whoever reads a whole family of editions compares their words, not how they are set.
        ordered = ordered.defer("attributes", "source_ref")
    blocks = list(ordered)
    for block in blocks:
        block.edition = edition
        if block.chapter_id in chapters:
            block.chapter = chapters[block.chapter_id]
    if read is not None:
        read[edition.id] = blocks
    return blocks


def inherited_pairs(edition, other, read=None):
    """The two editions' blocks paired through the groups both inherit; [] unless complete.

    A caller that pairs one edition with several others passes the same dictionary as
    ``read`` each time, so that every edition's blocks are read once.
    """

    if (
        edition.id == other.id
        or edition.work_id != other.work_id
        or not edition.supports_parallel_reading
        or not other.supports_parallel_reading
        or canonical_root(edition) != canonical_root(other)
    ):
        return []
    primary, secondary = _blocks(edition, read), _blocks(other, read)
    # This path promises complete 1:1 inherited groups, never guesses or drops a gap.
    # A block without text (a scene-break separator, a bare image) is never sent to
    # translation, so a parallel edition lacks it by design; it has nothing to read
    # beside anything and is the only kind of group allowed to be one-sided. A sample
    # (levels/samples.py) holds one chapter by design: what the other edition has beyond it is
    # no gap, and every paragraph of the sample still has to have its partner.
    left = {b.align_group: b for b in primary if b.align_group}
    right = {b.align_group: b for b in secondary if b.align_group}
    one_sided = [
        block
        for blocks, across, part in ((left, right, other.sample), (right, left, edition.sample))
        for group, block in blocks.items()
        if not part and group not in across
    ]
    if (
        not primary
        or len(left) != len(primary)
        or len(right) != len(secondary)
        or any(block.text.strip() for block in one_sided)
    ):
        return []
    return [(b, right[b.align_group]) for b in primary if b.align_group in right]


# How many pair hashes one query asks for: a long book has tens of thousands.
_DIGESTS_PER_QUERY = 5000


def alignment_versions():
    from almonium_studio.alignment import sentence_adjudication
    from almonium_studio.alignment.offline_sentence_alignment import (
        available_models,
        processor_version,
    )

    return (
        [processor_version(model) for model in available_models()],
        # as sentence_alignment files them: by the model's line (ai/models.kept_as)
        f"sentence-pair-v2:{kept_as(settings.OPENAI_TRANSLATION_QUALITY_MODEL)}",
        f"{sentence_adjudication.VERSION}:",
    )


def served_alignments(editions, digests):
    """The selected local alignment evidence by the paragraph pair hash it was made for."""

    from django.db.models import Q

    offline, preview, adjudication = alignment_versions()
    digests = list(dict.fromkeys(digests))
    candidates = []
    for start in range(0, len(digests), _DIGESTS_PER_QUERY):
        candidates += EditionArtifact.objects.filter(
            Q(processor_version__in=[*offline, preview])
            | Q(processor_version__startswith=adjudication),
            edition__in=editions,
            kind=EditionArtifact.Kind.SENTENCE_ALIGNMENT,
            is_current=True,
            input_hash__in=digests[start : start + _DIGESTS_PER_QUERY],
        )
    payloads = payloads_for(candidates)
    candidates = sorted(
        (a for a in candidates if a.id in payloads), key=lambda a: (a.created_at, a.id)
    )

    def served(a):
        return {
            **payloads[a.id],
            "provenance": {
                "artifact_id": str(a.id),
                "processor_version": a.processor_version,
                "model": payloads[a.id].get("model", "Not recorded"),
                "created_at": a.created_at.isoformat(),
                "input_hash": a.input_hash,
                "pipeline_run_id": (
                    str(a.pipeline_run_id)
                    if a.pipeline_run_id
                    else payloads[a.id].get("reader_run_id")
                ),
                "segmentation": payloads[a.id].get("segmentation", "sentences"),
            },
        }

    adjudicated = [a for a in candidates if "adjudication" in payloads[a.id]]
    artifacts = {
        a.input_hash: served(a)
        for a in sorted(
            (a for a in candidates if "adjudication" not in payloads[a.id]),
            key=lambda a: a.processor_version in offline,
        )
    }
    # A model's reading of the unconfirmed stretches stands in for the offline artifact it
    # was made from, and for no other: a later offline version is read as it is until its
    # own stretches are judged. Prefer the most complete overlay for the same base. The
    # reading of a join (two editions read through their original) was made from no stored
    # artifact: it stands where the pair has no alignment of its own.
    for a in sorted(
        adjudicated,
        key=lambda a: (payloads[a.id]["adjudication"]["stretches"], a.updated_at),
        reverse=True,
    ):
        base = artifacts.get(a.input_hash)
        made_from = base["provenance"]["processor_version"] if base else sentence_bridge.VERSION
        if made_from == payloads[a.id]["adjudication"]["base"]:
            artifacts[a.input_hash] = {
                **served(a),
                "provenance": {
                    **served(a)["provenance"],
                    "adjudicated_by": payloads[a.id]["adjudication"]["model"],
                    "made_from": payloads[a.id]["adjudication"]["base"],
                    "stretches_left": payloads[a.id]["adjudication"].get("left", 0),
                },
            }
    return artifacts


def common_origin(edition, other):
    """The edition both were made from, when it is neither of them; None for any other pair."""

    root = canonical_root(edition)
    if root in (edition.id, other.id) or root != canonical_root(other):
        return None
    return Edition.objects.filter(pk=root).first()


def reads_a_join(row):
    """Whether a served alignment is a model's reading of the pair's join through its
    original (alignment/sentence_adjudication.py), not an alignment of the pair's own."""

    return (row.get("adjudication") or {}).get("base") == sentence_bridge.VERSION


def _direct_alignments(first, second, digests, compact):
    if compact:
        from almonium_studio.alignment.reader_alignment import projected_alignments

        cached = projected_alignments(first, second, digests)
        if cached is not None:
            return cached
    return served_alignments([first, second], digests)


def _joins(origin, editions, pairs, own, wanted, compact):
    """The join through ``origin`` (alignment/sentence_bridge.py) of each paragraph pair in
    ``wanted`` that has one, by its place in ``pairs``."""

    blocks = {block.align_group: block for block in origin.blocks.select_related("edition")}
    legs = {}
    for index in wanted:
        p, s = pairs[index]
        block = blocks.get(p.align_group)
        if block is not None:
            legs[index] = (
                block,
                pair_hashes(block, p),
                pair_hashes(block, s),
            )
    if compact:
        artifacts = {}
        for index, edition in enumerate(editions, start=1):
            digests = [digest for leg in legs.values() for digest in leg[index]]
            if digests:
                artifacts.update(_direct_alignments(origin, edition, digests, compact=True))
    else:
        artifacts = served_alignments(
            [origin, *editions],
            [digest for _, first, second in legs.values() for digest in (*first, *second)],
        )
    joins = {}
    for index, (block, first, second) in legs.items():
        first, second = _oriented(artifacts, *first), _oriented(artifacts, *second)
        joined = sentence_bridge.bridge(first, second, block, *pairs[index])
        if joined is None:
            continue
        joins[index] = {
            **joined,
            "provenance": {
                "artifact_id": None,
                "processor_version": sentence_bridge.VERSION,
                "model": None,
                # As fresh as the alignment that changed last: either one moves the join.
                "created_at": max(
                    first["provenance"]["created_at"], second["provenance"]["created_at"]
                ),
                "input_hash": own[index][0],
                "pipeline_run_id": None,
                "segmentation": joined["segmentation"],
                "bridged_through": origin.slug,
                "legs": [first["provenance"], second["provenance"]],
            },
        }
    return joins


def _reading(edition, other, behind=False, *, compact=False):
    """The pair's paragraphs as (pairs, their hashes, the alignment served for each, joins).

    An adaptation and a translation, or two translations, were each aligned with the
    original and not with one another: a paragraph with no sentence groups of the pair's
    own is served its join through the original. A pair staff aligned directly keeps its
    own alignment wherever that has groups. ``joins`` holds every join computed, by the
    paragraph's place; with ``behind`` also the one behind each model's reading of a join,
    which is served in the join's place.
    """

    pairs = inherited_pairs(edition, other)
    if not pairs:
        return None
    own = [pair_hashes(p, s) for p, s in pairs]
    artifacts = _direct_alignments(
        edition, other, [digest for both in own for digest in both], compact
    )
    rows = [_oriented(artifacts, forward, backward) for forward, backward in own]
    joins = {}
    origin = common_origin(edition, other)
    if origin is not None:
        wanted = [
            index
            for index, row in enumerate(rows)
            if not row.get("groups") or (behind and reads_a_join(row))
        ]
        joins = _joins(origin, [edition, other], pairs, own, wanted, compact)
        for index, join in joins.items():
            if not rows[index].get("groups"):
                rows[index] = join
    return pairs, own, rows, joins


def bridged_pairs(edition, other):
    """The paragraphs the pair is read through its original, each with its join.

    (primary block, secondary block, pair hash, join) in reading order: the join as
    computed, before any model's reading of it. Paragraphs the pair aligned itself, and
    those with nothing to join, are left out.
    """

    reading = _reading(edition, other, behind=True)
    if reading is None:
        return []
    pairs, own, _rows, joins = reading
    return [(*pairs[index], own[index][0], joins[index]) for index in sorted(joins)]


def inherited_payload(edition, other, *, compact=False, include_secondary_chapter=False):
    reading = _reading(edition, other, compact=compact)
    if reading is None:
        return None
    pairs, own, rows, _joins_computed = reading
    return {
        "schema_version": 2,
        "primary_edition": edition.slug,
        "secondary_edition": other.slug,
        "primary_language": edition.language,
        "secondary_language": other.language,
        "alignment_strategy": "inherited_groups",
        "blocks": [
            {
                "chapter": p.chapter.sequence,
                **({"front": True} if p.chapter.analysis_role == "front" else {}),
                **({"secondary_chapter": s.chapter.sequence} if include_secondary_chapter else {}),
                "chapter_title": p.chapter.title,
                "sequence": p.sequence,
                "block_type": p.block_type,
                "align_group": str(p.align_group),
                "primary_block_id": p.block_id,
                "secondary_block_id": s.block_id,
                "primary_text": p.text,
                "secondary_text": s.text,
                "primary_sentences": row.get("primary_spans", p.sentences),
                "secondary_sentences": row.get("secondary_spans", s.sentences),
                "alignment_provenance": row.get("provenance"),
                "revision": forward,
                "sentence_alignment": _reader_groups(row) if compact else row.get("groups", []),
            }
            for (p, s), (forward, _), row in zip(pairs, own, rows, strict=True)
        ],
    }


def _reader_groups(row):
    return [
        {
            key: group[key]
            for key in ("primary", "secondary", "certain", "granularity")
            if key in group
        }
        for group in row.get("groups", ())
    ]


def aligned_data(artifacts, primary, secondary):
    return _oriented(artifacts, *pair_hashes(primary, secondary))


def _oriented(artifacts, forward, backward):
    """The alignment served for a pair, its sides the way the pair is being read: stored
    under the pair's hash in whichever order it was run, the later run where both exist."""

    direct = artifacts.get(forward)
    reverse = artifacts.get(backward, {})
    if direct is not None and direct.get("provenance", {}).get("created_at", "") >= reverse.get(
        "provenance", {}
    ).get("created_at", ""):
        return direct
    result = {
        **reverse,
        "groups": [
            {**group, "primary": group["secondary"], "secondary": group["primary"]}
            for group in reverse.get("groups", [])
        ],
    }
    if "primary_spans" in reverse:
        result["primary_spans"] = reverse["secondary_spans"]
        result["secondary_spans"] = reverse["primary_spans"]
    return result
