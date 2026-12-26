"""Turn open QA warnings into review cards that point at the content to inspect."""

import re
import uuid

from django.urls import reverse

from almonium_studio.catalog.models import Edition, PipelineRun, QAWarning

FIDELITY_CODE = "adaptation_fidelity_review"
CHAPTER_REPLACED_CODE = "adaptation_chapter_replaced"
DIFFICULTY_CODE = "adaptation_difficulty_gate"
TITLE_PAGE_CODE = "translation_title_page"
SPELLING_SOURCE_CODE = "spelling_source"
SPELLING_WRITTEN_CODE = "spelling_written"

_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")

GUIDANCE = {
    FIDELITY_CODE: (
        "Run the fidelity audit below, then read a sample of chapters side by side with "
        "the source. Resolve only if the adaptation keeps the events, claims and voice "
        "you would put your name to; the audit's findings are leads, not a certificate."
    ),
    CHAPTER_REPLACED_CODE: (
        "A reviewed chapter pilot overwrote this chapter. Read the chapter beside the "
        "source with word changes shown and check the listed corrections; each one is an "
        "audited text revision below."
    ),
    DIFFICULTY_CODE: (
        "Current chapter estimates are above target. Revise the cited passages or the "
        "assessment; this item clears itself when a reassessment passes."
    ),
    TITLE_PAGE_CODE: (
        "A translated edition is catalogued under the title, author and blurb a reader of "
        "its language knows. Run the metadata translation again, or enter them in the "
        "metadata form and confirm it; this item clears itself when a run succeeds."
    ),
    SPELLING_SOURCE_CODE: (
        "Levels follow the spelling of their original, so a printing from the other side "
        "of the ocean is copied into every level made from it. The counts are among the "
        "import notices. Resolve this item if this is the text to keep, or import the "
        "book again from another source."
    ),
    SPELLING_WRITTEN_CODE: (
        "What we write in Portuguese is Brazilian, and a level follows the Portuguese of "
        "its author. The command in the message puts the text right where it stands, "
        "paragraph by paragraph, without translating or adapting the book again. Resolve "
        "this item if the text is to stay as it is."
    ),
}


def _reader_url(
    edition: Edition, chapter: int | None = None, block=None, *, changes: bool = False
) -> str:
    url = reverse("catalog:edition-reader", args=[edition.id])
    params = []
    if chapter is not None:
        params.append(f"chapter={chapter}")
    if edition.source_edition_id and edition.supports_parallel_reading:
        params.append(f"parallel={edition.source_edition_id}")
        if changes and edition.source_edition.language == edition.language:
            params.append("diff=1")
    if params:
        url += "?" + "&".join(params)
    if block is not None:
        url += f"#block-{block.id}"
    return url


def _pilot_run(edition: Edition, warning: QAWarning) -> PipelineRun | None:
    if warning.pipeline_run_id:
        return warning.pipeline_run
    # Older warnings only mention the pilot id in their text.
    for candidate in _UUID.findall(warning.message):
        run = PipelineRun.objects.filter(id=uuid.UUID(candidate)).first()
        if run is not None and run.summary.get("chapter_id"):
            return run
    return None


def _replaced_chapter(edition: Edition, run: PipelineRun | None) -> tuple[int, str] | None:
    """Sequence and display title of the chapter a pilot replaced in ``edition``."""

    if run is None or not run.summary.get("chapter_id"):
        return None
    source_chapter = run.edition.chapters.filter(id=run.summary["chapter_id"]).first()
    if source_chapter is None:
        return None
    # Adapted editions mirror the source chapter order.
    chapter = edition.chapters.filter(sequence=source_chapter.sequence).first()
    if chapter is None:
        return None
    title = chapter.title or source_chapter.title or f"chapter {chapter.sequence}"
    return chapter.sequence, title


def _production_guidance(edition: Edition) -> str | None:
    """What the production that made ``edition`` is doing about its review, when there is one.

    The fidelity item is the production's own to-do: it closes it when both gates pass, so a
    person is asked to read only a book no production is looking after.
    """

    from almonium_studio.productions.production import VERSION

    if not edition.source_edition_id:
        return None
    production = (
        PipelineRun.objects.filter(edition_id=edition.source_edition_id, processor_version=VERSION)
        .order_by("-created_at")
        .first()
    )
    if production is None:
        return None
    if production.status in (PipelineRun.Status.QUEUED, PipelineRun.Status.RUNNING):
        return (
            "The automatic production is under way and closes this item itself when the "
            "level and fidelity gates pass. Nothing to read."
        )
    if production.status == PipelineRun.Status.FAILED:
        return (
            f"The automatic production held this book: {production.error} It closes this "
            "item itself once it is started again and finishes; a hold by circumstance is "
            "started again by requeue_held."
        )
    return None


def review_item(edition: Edition, warning: QAWarning) -> dict:
    """Describe where a staff reviewer should look before resolving ``warning``."""

    guidance = GUIDANCE.get(warning.code, "")
    if warning.code == FIDELITY_CODE:
        guidance = _production_guidance(edition) or guidance
    item = {
        "warning": warning,
        "guidance": guidance,
        "links": [],
    }
    if warning.block_id:
        block = warning.block
        item["links"].append(
            {
                "label": "Open",
                "url": _reader_url(
                    edition, block.chapter.sequence if block.chapter else None, block
                ),
            }
        )
    if warning.code == CHAPTER_REPLACED_CODE:
        replaced = _replaced_chapter(edition, _pilot_run(edition, warning))
        if replaced is not None:
            sequence, title = replaced
            item["links"].append(
                {
                    "label": f"Read {title} beside the source",
                    "url": _reader_url(edition, sequence, changes=True),
                }
            )
        item["links"].append({"label": "Text corrections", "url": "#text-corrections"})
    elif warning.code == FIDELITY_CODE:
        item["links"].append(
            {"label": "Read beside the source", "url": _reader_url(edition, 1, changes=True)}
        )
        # The workspace pairs a text that did not come from the original here; for one that did
        # it answers 404, and "Read beside the source" is that text's paired view.
        if edition.inferred_alignment_source is not None:
            item["links"].append(
                {
                    "label": "Paired review workspace",
                    "url": reverse("catalog:alignment-review", args=[edition.id]),
                }
            )
    elif warning.code == DIFFICULTY_CODE:
        item["links"].append({"label": "Chapter estimates", "url": "#chapter-analysis"})
    elif warning.code == SPELLING_SOURCE_CODE:
        item["links"].append({"label": "Import notices", "url": "#import-notices"})
    elif warning.code == TITLE_PAGE_CODE:
        item["links"].append({"label": "Metadata translation", "url": "#metadata-translation"})
        item["links"].append({"label": "Metadata form", "url": "#metadata"})
    return item


def review_items(edition: Edition) -> list[dict]:
    return [
        review_item(edition, warning)
        for warning in edition.warnings.select_related("block__chapter", "pipeline_run__edition")
        if warning.severity != QAWarning.Severity.INFO and warning.resolved_at is None
    ]
