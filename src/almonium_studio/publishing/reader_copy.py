"""Reader-facing values carried by routine library sync."""

from django.db.models import F, Q

from almonium_studio.catalog.models import EditionArtifact, GlossNote, PipelineRun

READER_SCHEMA = 12
READER_PIECE_SCHEMA = 13
READER_SCHEMAS = (READER_SCHEMA, READER_PIECE_SCHEMA)
KINDS = EditionArtifact.Kind
ARTIFACT_KINDS = (
    KINDS.USEFUL_WORDS,
    KINDS.WORD_COUNTS,
    KINDS.CHAPTER_SUMMARY_TRANSLATION,
    KINDS.READER_TRANSLATION,
    KINDS.SENTENCE_ALIGNMENT,
)
TABLES = ("chapters", "blocks", "artifacts", "glosses", "chapter_alignments", "block_alignments")


def artifacts(queryset):
    return queryset.filter(kind__in=ARTIFACT_KINDS, is_current=True)


def glosses(queryset):
    return queryset.filter(status=GlossNote.Status.APPROVED)


def supplements(edition):
    if edition.reader_supplements is not None:
        return edition.reader_supplements
    from almonium_studio.dictionary.book_senses import reader_maps
    from almonium_studio.extras.character_cast import released_rows
    from almonium_studio.publishing.gate import publishes_as_arrived
    from almonium_studio.publishing.public_chapters import chapter_rows

    senses = reader_maps(edition)
    cast = released_rows(edition)
    return {
        **({"character_cast": cast} if cast else {}),
        **({"book_senses": senses} if senses else {}),
        "chapters": chapter_rows(edition) if not edition.is_parallel_translation else [],
        "provisional_level": publishes_as_arrived(edition),
    }


def work_row(row):
    levels = (row["adaptation_evidence"] or {}).get("levels", {})
    return {
        **row,
        "metadata_provenance": {},
        "metadata_detected_at": None,
        "metadata_confirmed_at": None,
        "adaptation_evidence": {
            "levels": {
                level: {"state": "reached"}
                for level, data in levels.items()
                if data.get("state") == "reached"
            }
        },
    }


def artifact_row(row, artifact):
    payload = row["payload"]
    if artifact.kind == KINDS.SENTENCE_ALIGNMENT:
        payload = {
            key: value
            for key, value in payload.items()
            if key
            in (
                "groups",
                "primary_spans",
                "secondary_spans",
                "segmentation",
                "model",
                "adjudication",
                "reader_run_id",
                "reader_pair",
            )
        }
        payload["groups"] = [
            {
                key: group[key]
                for key in ("primary", "secondary", "certain", "granularity", "acceptance")
                if key in group
            }
            for group in payload.get("groups", [])
        ]
        if artifact.pipeline_run_id:
            payload["reader_run_id"] = str(artifact.pipeline_run_id)
            if pair := (artifact.pipeline_run.summary or {}).get("secondary_id"):
                payload["reader_pair"] = str(pair)
    return {**row, "pipeline_run_id": None, "payload": payload}


def export_artifacts(queryset, edition):
    selected = artifacts(queryset)
    if edition.reader_supplements is not None:
        return selected
    # A useful-word artifact counts for the reader only when its lexical run
    # recorded the same version and runtime. The replica receives the result.
    return selected.filter(
        ~Q(kind=KINDS.USEFUL_WORDS)
        | Q(
            pipeline_run__stage=PipelineRun.Stage.LEXICAL,
            pipeline_run__status=PipelineRun.Status.SUCCEEDED,
            pipeline_run__edition_id=edition.id,
            pipeline_run__input_hash=F("input_hash"),
            pipeline_run__summary__runtime=F("payload__provenance"),
        )
    )


def needs_working_copy(edition):
    """Whether this is a reading copy: the text and what its readers are shown, as published.

    Its own text and readings cannot be worked on here. It can be read: a level or a
    translation is made from it as from any other source (``PipelineRun.reads_its_edition``).
    """

    return edition.reader_supplements is not None and not edition.working_copy


def published_level(edition):
    """Whether a reading copy brings the book's own level, which is what a level is made from.

    Its chapters' rows are not asked: a preface put back after publication has none
    ("pending") and a chapter corrected since reads "stale", and neither changes what the
    book is. On 24 December 2026 every one of production's 88 reading copies of an original
    had its level, and 8 had such a chapter; A Tale of Two Cities was held for its preface.
    """

    return bool(edition.cefr_level) and not (edition.reader_supplements or {}).get(
        "provisional_level"
    )


def can_work(edition):
    if needs_working_copy(edition):
        raise ValueError("Import the working copy before running AI jobs for this edition.")


def begin_work(edition):
    can_work(edition)
    if edition.reader_supplements is not None:
        # An authoring operation now owns the local projections.
        edition.reader_supplements = None
        edition.save(update_fields=["reader_supplements"])


def merge_work(row, current):
    """Keep local editorial evidence while applying the published level decisions."""

    levels = dict((current["adaptation_evidence"] or {}).get("levels", {}))
    reached = row["adaptation_evidence"].get("levels", {})
    for level, value in levels.items():
        if value.get("state") == "reached" and level not in reached:
            levels[level] = {key: item for key, item in value.items() if key != "state"}
    for level in reached:
        levels[level] = {**levels.get(level, {}), "state": "reached"}
    return {
        **row,
        "metadata_provenance": current["metadata_provenance"],
        "metadata_detected_at": current["metadata_detected_at"],
        "metadata_confirmed_at": current["metadata_confirmed_at"],
        "adaptation_evidence": {**current["adaptation_evidence"], "levels": levels},
    }


def check_manifest(manifest):
    from almonium_studio.publishing.promotion import EDITION_TABLES, PromotionError

    for section in manifest["editions"]:
        data = section.get("reader_supplements")
        if not (
            isinstance(data, dict)
            and isinstance(data.get("chapters"), list)
            and isinstance(data.get("provisional_level"), bool)
        ):
            raise PromotionError("A reader copy must carry its published reader metadata.")
        if any(
            row["kind"] not in ARTIFACT_KINDS or row["pipeline_run_id"]
            for row in section["artifacts"]
        ) or any(row["status"] != GlossNote.Status.APPROVED for row in section["glosses"]):
            raise PromotionError("The bundle contains detail reserved for a working copy.")
        if section["edition"]["source_file"] or any(
            section[key] for key, *_ in EDITION_TABLES if key not in TABLES
        ):
            raise PromotionError("A reader copy can only carry reader data.")
