"""Live adaptation gates: editorial labels cannot override current text assessments."""

from almonium_studio.catalog.models import Chapter, Edition, PipelineRun, ReviewDecision
from almonium_studio.difficulty.chapter_projections import LEVELS

DIFFICULTY_WARNING = "adaptation_difficulty_gate"

# A chapter holds the target when one judge reads it there (``pilot_difficulty.holds``), and
# is above it only when every judge reads it above. Until 25 December 2026 the stricter judge
# decided, and the chapters the judges disagreed about could be a tenth of the book
# (``SPLIT_CHAPTER_SHARE = 0.10``, removed that day); any more and all of them held it.
#
# The share of the substantive chapters that may read one level above the target for every
# judge, once the adapter has had its tries at each of them (productions/production.py). A
# book is its level when four chapters in five hold it; the chapters that do not are shown to
# the reader at their own level, which every chapter carries anyway. A chapter every judge
# reads two levels above, or a larger share, still holds the book: on 24 October 2026
# Dubliners' B1 was held on one chapter of sixteen while Arsène Lupin's read B2 in eight of
# nine.
ABOVE_CHAPTER_SHARE = 0.20


def adaptation_target(edition) -> str | None:
    """The single CEFR level an adaptation was generated for, if it has one."""
    if edition.edition_type != Edition.EditionType.ADAPTATION:
        return None
    targets = _targets(edition)
    if len(targets) == 1 and targets.issubset(LEVELS):
        return next(iter(targets))
    return None


def _targets(edition) -> set:
    targets = {
        value
        for value in edition.pipeline_runs.filter(
            stage=PipelineRun.Stage.ADAPT,
            processor_version__in=("b1-book-v1", "b2-book-v1", "modernisation-book-v1"),
        ).values_list("summary__target_level", flat=True)
        if value
    }
    targets.update(
        value
        for value in edition.blocks.order_by()
        .values_list("attributes__adaptation__target_level", flat=True)
        .distinct()
        if value
    )
    return targets


def adaptation_quality(edition, analysis=None):
    result = _quality(edition, analysis)
    if (
        result.get("adaptation_blocker")
        and result.get("adaptation_target")
        and finished(edition)
        and passed_before_its_chapters_moved(edition)
    ):
        # The chapters it is cut into are other stretches of the same words. Their levels are
        # shown to the reader as any chapter's are; the level of the book is not asked again.
        result["adaptation_blocker"] = ""
        result["adaptation_passed_before_recut"] = True
    return result


def passed_before_its_chapters_moved(edition) -> bool:
    """Whether the level held its target when its chapters were cut anew, and reads the same.

    ``sources/chapter_lines.py`` cuts a book stored in pieces at its real chapters, and
    ``sources/text_cleanup.py`` begins a chapter at a heading inside another; neither moves a
    word. The judges passed these words; a chapter's level made afterwards is a new
    reading of a text nobody changed, and a paid verdict is not thrown away for it. One
    changed paragraph ends this: the book's fingerprint is its paragraphs in order.
    """
    from almonium_studio.catalog.content_hashes import _edition_content_hash

    cut = (
        edition.pipeline_runs.filter(
            stage=PipelineRun.Stage.INGEST,
            status=PipelineRun.Status.SUCCEEDED,
            summary__recut__in=("chapter-lines", "chapter-headings"),
        )
        .order_by("-created_at")
        .values_list("summary__level_passed", "summary__content")
        .first()
    )
    return bool(cut and cut[0] and cut[1] == _edition_content_hash(edition))


def _quality(edition, analysis=None):
    if edition.edition_type != Edition.EditionType.ADAPTATION:
        return {}
    targets = _targets(edition)
    if not targets:
        # Independently imported adaptations do not yet have a generation target.
        return {"adaptation_target": None}
    if len(targets) != 1 or not targets.issubset(LEVELS):
        return {"adaptation_blocker": "Adaptation target metadata is inconsistent; review it."}
    target = next(iter(targets))
    if analysis is None:
        from almonium_studio.difficulty.chapter_analysis import analysis_context

        analysis = analysis_context(edition)
    result = {"adaptation_target": target, "adaptation_blocker": ""}
    if analysis.get("projection_state") != "complete":
        if finished(edition) and judged_as_it_stands(edition):
            # A finished level stays finished: a new judge does not hold back a text that is
            # word for word what the judges before it read and passed.
            return result
        result["adaptation_blocker"] = (
            f"Target {target}: complete, current difficulty estimates are required before "
            "review completion or publication."
        )
        return result
    above = []
    below = []
    split = []
    far = []  # two levels or more above the target for every judge: no allowance covers these
    if not analysis.get("chapter_projections"):
        result["adaptation_blocker"] = "Every adaptation chapter needs a current estimate."
        return result
    # Where the pilot's judges have read a chapter's current text for its wording, their
    # level is the adaptation's; the library's chapter analysis decides the rest.
    from almonium_studio.levels.adaptation_wording import wording_judges

    wording = wording_judges(edition)
    for row in analysis.get("chapter_projections", []):
        row["wording_judges"] = wording.get(str(row["chapter"].id), [])
        row["wording_level"] = (
            max((level for _, level in row["wording_judges"]), key=LEVELS.index)
            if row["wording_judges"]
            else None
        )
        level = row["wording_level"] or row["difficulty"].get("max_level")
        if level not in LEVELS or not row["difficulty"].get("complete"):
            result["adaptation_blocker"] = "Every adaptation chapter needs a current estimate."
            return result
        # one judge reading the chapter at the target is enough for it to hold the target
        lowest = _lowest_reading(row, level)
        row["held_level"] = lowest  # what the chapter is held to
        row["above_adaptation_target"] = LEVELS.index(lowest) > LEVELS.index(target)
        # Front and back matter is adapted as far as it goes and may sit above the target:
        # an author's introduction is an essay, and must not close a level for the story.
        if row["chapter"].analysis_role == "body":
            if row["above_adaptation_target"]:
                above.append(row["chapter"].sequence)
                if LEVELS.index(lowest) >= LEVELS.index(target) + 2:
                    far.append(row["chapter"].sequence)
            elif LEVELS.index(level) > LEVELS.index(target):
                split.append(row["chapter"].sequence)
        if LEVELS.index(row["difficulty"]["cefr_estimate"]) < LEVELS.index(target):
            below.append(row["chapter"].sequence)
    body = sum(
        row["chapter"].analysis_role == "body" for row in analysis.get("chapter_projections", [])
    )
    result["adaptation_above_chapters"] = above
    result["adaptation_below_chapters"] = below
    # read above the target by one judge and at it by another: they hold it, and are listed
    result["adaptation_split_chapters"] = split
    # read one level above by every judge, few enough to be labelled rather than to hold
    tolerated = [] if far or len(above) > int(body * ABOVE_CHAPTER_SHARE) else list(above)
    result["adaptation_tolerated_chapters"] = tolerated
    if above and not tolerated:
        result["adaptation_blocker"] = (
            f"Target {target} not achieved: {len(above)} chapter(s) contain above-target "
            f"estimates ({', '.join(map(str, above))}). Review the cited passages and revise "
            "the text or assessment. Changing the editorial label does not clear this gate."
        )
    return result


def _lowest_reading(row: dict, level: str) -> str:
    """The lowest level any judge read a chapter at; ``level`` where no judge is named.

    The judges of its wording where they have read its present text, else those the chapter's
    stored analysis names, else the one level that analysis has.
    """

    read = [found for _, found in row["wording_judges"]] or [
        judge.get("level") for judge in row["difficulty"].get("judges") or []
    ]
    read = [found for found in read if found in LEVELS]
    return min(read, key=LEVELS.index) if read else level


def finished(edition) -> bool:
    """Whether this level is published, or was signed off after its last reading.

    A review is completed only while this gate is open (``services.complete_review``), so a
    sign-off later than the last reading says that reading passed. One made before a later
    reading says nothing about it. A reading that a clean-up filed under the new text is the
    reading it was carried from: nobody read anything, and the sign-off stands.
    """
    from almonium_studio.difficulty.chapter_projections import CARRIED, DIFFICULTY_VERSION, KINDS

    if edition.status == Edition.Status.PUBLISHED:
        return True
    if edition.status != Edition.Status.READY:
        return False
    signed = (
        edition.review_decisions.filter(decision=ReviewDecision.Decision.COMPLETE)
        .order_by("-created_at")
        .values_list("created_at", flat=True)
        .first()
    )
    return (
        signed is not None
        and not edition.artifacts.filter(
            kind=KINDS[0],
            chapter__isnull=False,
            processor_version=DIFFICULTY_VERSION,
            payload__complete=True,
            created_at__gt=signed,
        )
        .exclude(payload__has_any_keys=CARRIED)
        .exists()
    )


def judged_as_it_stands(edition) -> bool:
    """Whether every chapter's latest complete difficulty was read from its present words.

    A chapter around the story that nobody has read holds nothing back: no level is held to it.
    Each chapter is asked about its own words (``made_from_these_words``), not about the
    book's fingerprint or the chapter's number, which move without a word of it changing.
    """
    from almonium_studio.difficulty.chapter_analysis import chapter_blocks, chapter_hash
    from almonium_studio.difficulty.chapter_projections import (
        DIFFICULTY_VERSION,
        KINDS,
        made_from_these_words,
        words_hash,
    )

    read = {}
    for chapter_id, digest, words in (
        edition.artifacts.filter(
            kind=KINDS[0],
            chapter__isnull=False,
            processor_version=DIFFICULTY_VERSION,
            payload__complete=True,
        )
        .order_by("created_at")
        .values_list("chapter_id", "payload__chapter_hash", "payload__words_hash")
    ):
        read[chapter_id] = {"chapter_hash": digest, "words_hash": words}
    present = {
        chapter.id: (chapter_hash(edition, chapter, blocks), words_hash(blocks))
        for chapter in edition.chapters.prefetch_related("blocks")
        if (blocks := chapter_blocks(chapter))
        and (chapter.id in read or chapter.analysis_role == Chapter.AnalysisRole.BODY)
    }
    return bool(present) and all(
        key in read and made_from_these_words(read[key], *now) for key, now in present.items()
    )


def adaptation_blocker(edition):
    return adaptation_quality(edition).get("adaptation_blocker", "")


def sync_difficulty_warning(edition, run):
    """Called with the edition locked after current worker projections are saved."""
    from django.utils import timezone

    from almonium_studio.catalog.models import QAWarning

    quality = adaptation_quality(edition)
    blocker = quality.get("adaptation_blocker")
    if blocker:
        QAWarning.objects.update_or_create(
            edition=edition,
            code=DIFFICULTY_WARNING,
            defaults={
                "severity": QAWarning.Severity.WARNING,
                "message": blocker,
                "source_ref": f"chapter-analysis:{run.id}",
                "resolved_at": None,
                "resolved_by": None,
            },
        )
    elif quality.get("adaptation_target"):
        edition.warnings.filter(code=DIFFICULTY_WARNING, resolved_at=None).update(
            resolved_at=timezone.now(),
            resolved_by=None,
        )
    if quality.get("adaptation_target"):
        from almonium_studio.levels.adaptation_floor import refresh_adaptation_floor

        refresh_adaptation_floor(edition.work)
