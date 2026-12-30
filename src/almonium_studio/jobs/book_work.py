"""Which delivery owns the work of a production step, including a parked delivery."""

from dataclasses import dataclass

from almonium_studio.catalog.models import PipelineRun, WaitingJob


@dataclass(frozen=True)
class Job:
    label: str
    step: str
    purpose: str
    by_edition: bool = False


JOBS = {
    f"almonium_studio.catalog.tasks.{name}": job
    for name, job in {
        "assess_translation": Job("Translation level", "corrections", "translation_cefr"),
        "generate_book_summary": Job("Summary", "", "book_summary"),
        "write_book_pitch": Job("Pitch", "", "book_pitch"),
        "describe_book_subjects": Job("Subjects", "", "book_subjects"),
        "check_source_text": Job("Source check", "source", "source_check"),
        "cross_check_text": Job("Compare copies", "source", "cross_check"),
        "settle_doubts": Job("Source doubts", "", "cross_check"),
        "analyze_edition_chapters": Job("Chapter levels", "levels", "chapter-analysis"),
        "run_floor_probe": Job("Probe", "probe", "level_adaptation"),
        "adapt_chapter_pilot": Job("Pilot", "", "level_adaptation"),
        "adapt_book": Job("Adaptation", "write", "level_adaptation"),
        "audit_edition_fidelity": Job("Fidelity audit", "audit", "adaptation_fidelity"),
        "translate_edition_on_plan": Job("Translation", "translate", "literary_translation", True),
        "translate_edition_inline": Job("Translation", "translate", "literary_translation", True),
        "review_edition_translation": Job(
            "Translation review", "review", "translation_review", True
        ),
    }.items()
}


def providers(purpose):
    """Who can start this kind of work. A panel can start with any one of its readers."""
    from django.conf import settings

    from almonium_studio.ai import gateway, tiers
    from almonium_studio.extras import book_pitches, book_subjects, book_summaries
    from almonium_studio.levels.adaptation import generator_seat
    from almonium_studio.translations.ai_translation import tier_seat

    if purpose == "level_adaptation":
        return {generator_seat().provider}
    if purpose == "literary_translation":
        return {tier_seat(settings.PRODUCTION_TRANSLATION_TIER).provider}
    if purpose == "adaptation_fidelity" and not settings.FIDELITY_AUDITORS:
        return {"openai"}
    lines = {
        "source_check": settings.SOURCE_CHECK_SEAT,
        "cross_check": settings.CROSS_CHECK_SEATS,
        "chapter-analysis": settings.DIFFICULTY_JUDGES or settings.OPENAI_TRANSLATION_DRAFT_MODEL,
        "adaptation_fidelity": settings.FIDELITY_AUDITORS,
        "translation_cefr": settings.DIFFICULTY_JUDGES,
        "translation_review": settings.TRANSLATION_REVIEWERS,
        "book_summary": book_summaries.seat_name(),
        "book_pitch": book_pitches.writer(),
        "book_subjects": book_subjects.writer(),
    }
    return {
        gateway.route(line.removesuffix(":search")).provider
        for setting in lines[purpose].split(",")
        for line in tiers.lines(setting)
    }


def held_for(step, edition_id, target):
    """A delivery waiting for capacity owns its retry. Do not count a start or time it out."""
    tasks = [
        task
        for task, job in JOBS.items()
        if job.step == step or (step == "source" and job.step == "levels")
    ]
    if not tasks or not edition_id:
        return ""
    waits = WaitingJob.objects.filter(
        task__in=tasks, reason__in=["plan", "allowance", "network", "circuit"]
    ).values_list("task", "arguments", "plan", "reason")
    run_ids = [args[0] for task, args, _, _ in waits if args and not JOBS[task].by_edition]
    jobs = PipelineRun.objects.filter(pk__in=run_ids, edition_id=edition_id).exclude(
        status__in=["succeeded", "cancelled"]
    )
    if step == "probe":
        jobs = jobs.filter(summary__target_level=target)
    related = {str(pk) for pk in jobs.values_list("pk", flat=True)}
    for task, args, plan, reason in waits:
        if not args:
            continue
        if JOBS[task].by_edition:
            if args[0] != str(edition_id):
                continue
        elif args[0] not in related:
            continue
        return f"{JOBS[task].label} waiting for {plan.replace('|', ' or ') or reason}."
    return ""
