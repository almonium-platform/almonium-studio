"""Whether an edition may be published, and whether what is published is out of date."""

from __future__ import annotations

import json

from django.conf import settings
from django.db.models import F, Max

from almonium_studio.catalog.content_hashes import _edition_content_hash, _text_hash
from almonium_studio.catalog.metadata import has_provisional_slug
from almonium_studio.catalog.models import Edition, PipelineRun, TextQualityFinding
from almonium_studio.publishing.publication import vocabulary_profile
from almonium_studio.spellings.spelling import published_spelling, spelling_updated

# What an unadapted original is filed under until its level is judged: of 110 originals the
# difficulty judges read by November 2026, 109 came out C1. Sent with ``levelProvisional``,
# so the product says "not rated yet" rather than showing it as a verdict.
PROVISIONAL_LEVEL = "C1"


def publishes_as_arrived(edition: Edition) -> bool:
    """Whether this edition goes to the shelf before its level is judged.

    A text a reader asked for and waited for (``SourceDownload.live``) does, for as long as
    it has no level: text warnings do not hold it and it carries a provisional level. Once
    a level is set it is published like any other edition. So does a text brought in for
    the shelf alone (``SourceDownload.shelf_only``), which nobody judges until a production
    is started for it.
    """

    if edition.reader_supplements is not None:
        return edition.reader_supplements["provisional_level"]
    download = getattr(edition, "source_download", None)
    return (
        download is not None
        and (download.live or download.shelf_only)
        and edition.cefr_level is None
        and edition.source_edition_id is None
    )


CHECK_NOT_DONE = "The source check has to read this text first."


def shelf_check_blocker(edition: Edition) -> str:
    """Why a text brought in for the shelf alone is not there yet, or an empty string.

    Until 26 December 2026 such a text went to the shelf as it arrived and was checked after:
    ten Russian books stood there with their text two to four times, or with two prefaces and
    no story, while the check that said so had already answered. Now it waits for the source
    check of the text as it stands, and stays off the shelf while that check says the file is
    not the book or its story was not found. A text a reader is waiting for does not wait, and
    neither does one where no check was queued (an environment without the plan). What is on
    the shelf already stays: a check that finds fault there has another text fetched.
    """

    from almonium_studio.sources.source_check import NOT_WHOLE_WARNING, STORY_WARNING

    download = getattr(edition, "source_download", None)
    if (
        download is None
        or not download.shelf_only
        or download.live
        or edition.status == Edition.Status.PUBLISHED
    ):
        return ""
    found = edition.warnings.filter(
        code__in=(NOT_WHOLE_WARNING, STORY_WARNING), resolved_at=None
    ).first()
    if found:
        return found.message
    checks = edition.pipeline_runs.filter(stage=PipelineRun.Stage.SOURCE_CHECK)
    if (
        checks.exists()
        and not checks.filter(
            status=PipelineRun.Status.SUCCEEDED, input_hash=_edition_content_hash(edition)
        ).exists()
    ):
        return CHECK_NOT_DONE
    return ""


MEANING_NOT_CHECKED = "The meaning check has to finish reading this level as it stands first."


def meaning_check_blocker(edition: Edition) -> str:
    """Why this level's meaning check keeps it from being published, or an empty string.

    A level goes to readers once both auditors have read its present text and nothing serious
    is open, as a translation does once both editors have read it (``translation_blocker``).
    What is published already is not taken back by a later change of its text (its readers
    keep the page they have until the check has read the change, ``text_held``), and a reading
    copy, or a level adapted elsewhere, has no audit here to ask for. One brought over from
    another Studio waits like any other: it is worked on here, and nearly all of them were
    brought over once (Hemsöborna's B1, published during its check on 25 December 2026).
    """

    from almonium_studio.levels.adaptation_quality import adaptation_target
    from almonium_studio.levels.fidelity_audit import audit_context

    if (
        edition.status == Edition.Status.PUBLISHED
        or edition.edition_type != Edition.EditionType.ADAPTATION
        or edition.reader_supplements is not None
        or not adaptation_target(edition)
    ):
        return ""
    audit = audit_context(edition)
    if audit["fidelity_audit_state"] != "current":
        return MEANING_NOT_CHECKED
    if found := audit["fidelity_open_findings"]:
        return f"{found} serious finding(s) of the meaning check are still open."
    return ""


NEW_WORDING_NOT_CHECKED = (
    "Paragraphs were rewritten after the meaning check last read this level: readers keep the "
    "page they have until it has read them."
)


def _held_level(edition: Edition) -> bool:
    """Whether this is a published level whose check is made here."""

    from almonium_studio.levels.adaptation_quality import adaptation_target

    return bool(
        edition.status == Edition.Status.PUBLISHED
        and edition.edition_type == Edition.EditionType.ADAPTATION
        and edition.reader_supplements is None
        and adaptation_target(edition)
    )


def new_wording_unchecked(edition: Edition) -> bool:
    """Whether a paragraph of this published level was rewritten or put in after the meaning
    check last finished, and the check does not stand for the text as it is.

    Asked by itself by the sweep (``release_state.ask_for_missing_meaning_checks``): a serious
    finding put right by hand stays open until the check has read the paragraph again, and
    nothing else would ask for that reading.
    """

    from almonium_studio.levels.fidelity_audit import AUDIT_VERSION, audit_context

    if not _held_level(edition):
        return False
    read = edition.pipeline_runs.filter(
        processor_version=AUDIT_VERSION,
        summary__kind="edition",
        status=PipelineRun.Status.SUCCEEDED,
    ).aggregate(at=Max("finished_at"))["at"]
    if read is None:
        return False
    rewritten = (
        edition.block_revisions.filter(created_at__gt=read)
        .exclude(previous_text=F("revised_text"))
        .exists()
    )
    if not rewritten and not edition.blocks.filter(created_at__gt=read).exists():
        return False
    # a correction written in verbatim, or a clean-up that carried the check over it, leaves
    # the check standing for the text as it is
    return audit_context(edition)["fidelity_audit_state"] != "current"


def text_held(edition: Edition) -> str:
    """Why a reader keeps the page of this published level as they have it, or an empty string.

    A published level is not taken back, and its text is corrected in place. Until 26 December
    2026 every rewritten paragraph went to readers as it was written: five paragraphs that the
    corrections of that night had rewritten stood in four published levels with a serious
    finding of the check that read them minutes later. Now the page a reader has is kept
    (``api.reading.keeps_its_page``; the backend holds a copy of every page) while

    - a serious finding of the meaning check is open, or
    - a paragraph was rewritten or added after the check last finished and the check has not
      read the level as it stands since (``new_wording_unchecked``).

    Only wording counts. A chapter given another name or cut elsewhere, or a paragraph of the
    original put right, leaves the check out of date and the level's own words as they were:
    nothing is kept back for that. A level that was never checked here, a reading copy and a
    level adapted elsewhere are not held, as in ``meaning_check_blocker``.
    """

    from almonium_studio.levels.fidelity_audit import FINDING_CODES

    if not _held_level(edition):
        return ""
    serious = edition.text_quality_findings.filter(
        status=TextQualityFinding.Status.OPEN, code=FINDING_CODES["material"]
    ).count()
    if serious:
        return (
            f"{serious} serious finding(s) of the meaning check are open: readers keep the "
            "page they have until they are put right."
        )
    return NEW_WORDING_NOT_CHECKED if new_wording_unchecked(edition) else ""


def publication_blocker(edition: Edition, *, allow_unpublished_source: bool = False) -> str:
    """Why this edition cannot go to Almonium right now, or an empty string.

    The web layer asks before queueing so the editor sees the reason instead of
    a "queued" notice that leads nowhere; the task asks again because the
    edition may have changed in the meantime.
    """

    if edition.work.visibility != edition.work.Visibility.PUBLIC:
        return "Private imports cannot be published to the public catalog"
    as_arrived = publishes_as_arrived(edition)
    publishable = {Edition.Status.READY, Edition.Status.PUBLISHED}
    if as_arrived:
        publishable.add(Edition.Status.REVIEW)
    if edition.status not in publishable:
        return "Only ready editions can be published."
    from almonium_studio.sources.source_shape import UNREADABLE_WARNING

    # a text asked for and waited for goes out with its warnings open, never this one
    unreadable = edition.warnings.filter(code=UNREADABLE_WARNING, resolved_at=None).first()
    if unreadable:
        return unreadable.message
    if as_arrived and (blocker := shelf_check_blocker(edition)):
        return blocker
    if edition.reader_supplements is None:
        from almonium_studio.levels.adaptation_quality import adaptation_blocker

        if blocker := adaptation_blocker(edition):
            return blocker
    from almonium_studio.translations.translation_gate import translation_blocker

    if blocker := translation_blocker(edition):
        return blocker
    if has_provisional_slug(edition) or not edition.title or not edition.author:
        return "Confirm the detected metadata before publication."
    if edition.cefr_level is None and not as_arrived:
        return "A CEFR level is required before publication."
    if edition.work.publication_year is None:
        return "A publication year is required before publication."
    if (
        not allow_unpublished_source
        and edition.source_edition_id
        and edition.source_edition.status != Edition.Status.PUBLISHED
    ):
        return "Publish the source edition first: " + edition.source_edition.slug + "."
    if edition.reader_supplements is not None:
        # The publishing environment reviewed this reader snapshot already.
        return "" if edition.blocks.exists() else "The edition has no text."
    spacy_model = settings.NLP_SPACY_MODELS.get(edition.language, "blank")
    sentence_input_hash = _text_hash(
        edition.source_sha256,
        edition.language,
        spacy_model,
        _edition_content_hash(edition),
    )
    valid_sentence_hashes = [sentence_input_hash]
    if not edition.block_revisions.exists():
        valid_sentence_hashes.append(
            _text_hash(edition.source_sha256, edition.language, spacy_model)
        )
    if not edition.pipeline_runs.filter(
        stage=PipelineRun.Stage.SENTENCES,
        status=PipelineRun.Status.SUCCEEDED,
        input_hash__in=valid_sentence_hashes,
    ).exists():
        return "Current sentence splitting must succeed before publication."
    if edition.is_parallel_translation:
        from almonium_studio.translations.metadata_translation import title_page_current

        if not title_page_current(edition):
            return "Translate the title, author and blurb from the source before publication."
    if edition.source_edition_id:
        from almonium_studio.alignment.parallel_content import inherited_pairs

        if not inherited_pairs(edition, edition.source_edition):
            return "Inherited source block groups must be complete before publication."
    # A standalone edition's inferred alignment is an editorial aid built on
    # demand; no reader surface depends on it, so it never gates publication.
    # Asked last: whoever is told the check is missing knows that nothing else is
    # (release_state.ask_for_missing_meaning_checks).
    return meaning_check_blocker(edition)


def publication_input_hash(edition: Edition) -> str:
    """Everything the product API is told about an edition, in one key."""

    described = publication_description_hash(edition)
    vocabulary = vocabulary_profile(edition)
    spelling = published_spelling(edition)
    # an edition whose words are not counted yet, or whose spelling is not measured or says
    # nothing, keeps the key it was published under
    parts = [described]
    if vocabulary:
        parts.append(json.dumps(vocabulary, sort_keys=True))
    if spelling:
        parts.append(f"spelling:{spelling}")
    if spelling_updated(edition):
        parts.append("spelling-updated")
    return described if len(parts) == 1 else _text_hash(*parts)


def publication_description_hash(edition: Edition) -> str:
    """The same without the word counts and the spelling, which nobody edits: what a person
    decided."""

    return _text_hash(
        edition.source_sha256,
        edition.slug,
        edition.work.slug,
        edition.title,
        edition.author,
        edition.public_description,
        edition.work.original_language,
        edition.language,
        edition.edition_type,
        edition.source_edition.slug if edition.source_edition else None,
        edition.translator,
        edition.work.publication_year,
        edition.work.cover_url,
        edition.work.adapts_to,
        edition.cefr_level,
        edition.word_count,
    )


def publication_stale(edition: Edition) -> bool:
    """Whether Almonium serves older metadata than this published edition holds.

    A title, author or level corrected after publication stays here until the
    edition is published again; the publish run is keyed by what was sent, so
    a publish history with no successful run for the current key is exactly
    that gap. An edition with no publish history at all was not published
    from here, and nothing here says what Almonium has for it.
    """

    if edition.status != Edition.Status.PUBLISHED:
        return False
    runs = edition.pipeline_runs.filter(
        stage=PipelineRun.Stage.PUBLISH, status=PipelineRun.Status.SUCCEEDED
    )
    return runs.exists() and not runs.filter(input_hash=publication_input_hash(edition)).exists()


def unpublish_blocker(edition: Edition) -> str:
    """Why this edition cannot be taken off Almonium while it stays here, or an empty string."""

    if edition.status != Edition.Status.PUBLISHED:
        return "Only a published edition can be unpublished."
    dependants = edition.derived_editions.filter(status=Edition.Status.PUBLISHED)
    if dependants.exists():
        slugs = ", ".join(dependants.order_by("slug").values_list("slug", flat=True))
        return f"Unpublish the editions generated from it first: {slugs}."
    return ""
