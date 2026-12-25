"""What a machine translation must have passed before a reader may have it.

A level is held back by its own gate (``adaptation_quality``). This is the same for a
translation: both editors have read it, and nothing serious they agree on is still open. It is
asked where an edition is published and where its review is completed, so no way of ordering a
translation can go round it (``production.check_translation`` sends every one through the
editors).
"""

from __future__ import annotations

from django.db.models import Q

from almonium_studio.catalog.models import AIRun, Edition, PipelineRun, TextQualityFinding
from almonium_studio.levels.fidelity_audit import backed

SERIOUS = "fidelity_material"


def serious_open(edition: Edition) -> list[TextQualityFinding]:
    """The serious findings both editors stand behind that nobody has put right."""

    return [
        finding
        for finding in edition.text_quality_findings.filter(
            code=SERIOUS, status=TextQualityFinding.Status.OPEN
        )
        if backed(finding.evidence)
    ]


def last_reading(edition: Edition) -> PipelineRun | None:
    """The editors' last finished reading of the whole translation."""

    from almonium_studio.translations.translation_review import REVIEW_VERSION

    return (
        edition.pipeline_runs.filter(
            Q(summary__partial__isnull=True) | Q(summary__partial=False),
            processor_version=REVIEW_VERSION,
            status=PipelineRun.Status.SUCCEEDED,
        )
        .order_by("-created_at")
        .first()
    )


def read_since_written(edition: Edition) -> bool:
    """Whether both editors have read the translation since it was last written whole.

    A correction or a clean-up afterwards is not a new translation: the way that makes it
    carries the reading or has the changed paragraphs read.
    """

    from almonium_studio.translations.ai_translation import PROMPT_NAME

    reading = last_reading(edition)
    if reading is None:
        return False
    return not edition.ai_runs.filter(
        prompt_template__name=PROMPT_NAME,
        status=AIRun.Status.SUCCEEDED,
        finished_at__gt=reading.finished_at or reading.updated_at,
    ).exists()


def translation_blocker(edition: Edition) -> str:
    """Why this translation may not be published or signed off yet, or an empty string."""

    if edition.edition_type != Edition.EditionType.MACHINE_TRANSLATION:
        return ""
    if not edition.source_edition_id:
        return ""
    if found := len(serious_open(edition)):
        return f"{found} serious finding(s) both editors stand behind are still open."
    # a light reading copy brings its text and findings, not always the record of the reading
    if edition.reader_supplements is None and not read_since_written(edition):
        return "Both editors have to read this translation first."
    return ""
