"""Read-only queue and plan estimates for public library work."""

from collections import defaultdict
from datetime import timedelta

from django.conf import settings
from django.db.models import Count, Q, Sum
from django.utils import timezone

from almonium_studio.ai import gateway, switch
from almonium_studio.ai.pricing import KEY_ACCOUNT_PREFIX, plan_week_usd
from almonium_studio.catalog.models import AIRun, PipelineRun, WaitingJob, Work
from almonium_studio.jobs.book_work import JOBS, providers
from almonium_studio.levels.adaptation_floor import PROBE_VERSION
from almonium_studio.levels.book_adaptation import BOOK_VERSIONS
from almonium_studio.levels.fidelity_audit import AUDIT_VERSION, TRANSLATION_REVIEW_VERSION
from almonium_studio.productions import factory
from almonium_studio.spending.plan_meters import PlanMeter
from almonium_studio.translations.translation_cefr import VERSION as CEFR_VERSION

FILTERS = {
    "runnable": "Runnable",
    "working": "Running",
    "needs-codex": "Waiting for Codex",
    "needs-claude-code": "Waiting for Claude",
    "waiting": "Other waits",
    "paused": "Production paused",
}
# Runs may be in the broker between the outbox and a worker receipt.
STAGES = {
    "source_check": "check_source_text",
    "cross_check": "cross_check_text",
    "doubts": "settle_doubts",
    "chapter_analysis": "analyze_edition_chapters",
    "book_pitch": "write_book_pitch",
    "book_subjects": "describe_book_subjects",
    "book_summary": "generate_book_summary",
}
VERSIONS = {
    CEFR_VERSION: "assess_translation",
    PROBE_VERSION: "run_floor_probe",
    AUDIT_VERSION: "audit_edition_fidelity",
    TRANSLATION_REVIEW_VERSION: "review_edition_translation",
    **dict.fromkeys(BOOK_VERSIONS, "adapt_book"),
}


def _jobs(editions):
    """Pair a run with its receipt. Only translation tasks take an edition directly."""
    waits = {}
    for wait in WaitingJob.objects.filter(task__in=JOBS).defer("options").order_by("created_at"):
        if wait.arguments:
            waits[wait.task, str(wait.arguments[0])] = wait
    ids = [pk for (task, pk) in waits if not JOBS[task].by_edition]
    runs = PipelineRun.objects.filter(
        Q(status__in=factory.ACTIVE) | Q(pk__in=ids, status="failed"),
        edition__in=editions,
    ).values_list(
        "pk",
        "edition_id",
        "edition__work_id",
        "stage",
        "processor_version",
        "status",
        "summary__target_level",
    )
    by_run = {pk: task for task, pk in waits if not JOBS[task].by_edition}
    for pk, edition, work, stage, version, status, level in runs:
        name = VERSIONS.get(version) or STAGES.get(stage)
        task = by_run.get(str(pk), f"almonium_studio.catalog.tasks.{name}")
        if task not in JOBS:
            continue
        job = JOBS[task]
        key = str(edition if job.by_edition else pk)
        yield work, job, level, status, waits.pop((task, key), None)
    translations = [pk for task, pk in waits if JOBS[task].by_edition]
    works = {
        str(pk): work
        for pk, work in editions.filter(pk__in=translations).values_list("id", "work_id")
    }
    for (task, pk), wait in waits.items():
        if JOBS[task].by_edition and pk in works:
            yield works[pk], JOBS[task], "", "queued", wait


def annotate(books, editions):
    room = factory.capacity(reserve=0)
    routes = {}
    for book in books.values():
        if book.source.paused:
            book.flags.add("paused")
    for work, job, target, status, wait in _jobs(editions):
        book = books.get(work)
        if not book:
            continue
        label = f"{job.label} {target}" if target else job.label
        if wait and wait.plan:
            plans = [p.split(":")[0] for p in wait.plan.split("|")]
            state = "waiting for " + " or ".join(PlanMeter.label(p) for p in plans)
            book.flags.update(f"needs-{p}" for p in plans)
        elif wait and wait.reason != "active":
            state = f"waiting · {wait.reason}"
            book.flags.add("waiting")
        elif status == "running" or wait:
            state = "running"
            book.flags.add("working")
        elif book.source.paused or book.work.no_spending:
            state = "queued"
        else:
            if job.purpose not in routes:
                possible = providers(job.purpose)
                ready = {
                    p
                    for p in possible
                    if room.get(p) == ""
                    or (p == "openai" and settings.OPENAI_API_KEY)
                    or (p in room and gateway.on_keys(job.purpose, p))
                }
                routes[job.purpose] = possible, ready
            possible, ready = routes[job.purpose]
            if ready:
                book.flags.add("runnable")
                state = "can start on " + " or ".join(PlanMeter.label(p) for p in sorted(ready))
            elif possible and possible <= room.keys():
                book.flags.update(f"needs-{p}" for p in possible)
                state = "waiting for " + " or ".join(PlanMeter.label(p) for p in sorted(possible))
            else:
                state = "route unavailable"
                book.flags.add("waiting")
        book.jobs.add(f"{label} · {state}")
    return [(PlanMeter.label(p), reason) for p, reason in room.items()]


def estimates():
    """Estimated plan use per 100 similar purchases, including the mix of models used."""
    purposes = {job.purpose for job in JOBS.values()}
    rows = (
        AIRun.objects.filter(
            created_at__gte=timezone.now() - timedelta(days=30),
            status="succeeded",
            model_configuration__purpose__in=purposes,
            model_configuration__provider__in=factory.PROVIDERS,
            edition__work__visibility=Work.Visibility.PUBLIC,
            edition__work__owner_id=None,
            edition__withdrawal_requested_at=None,
            imported_answer=False,
            estimated_cost_usd__gt=0,
        )
        .exclude(plan_account="")
        .exclude(plan_account__startswith=KEY_ACCOUNT_PREFIX)
        .order_by()
        .values_list(
            "model_configuration__purpose", "model_configuration__provider", "plan_account"
        )
        .annotate(n=Count("id"), cost=Sum("estimated_cost_usd"))
    )
    totals = defaultdict(lambda: [0, 0, 0])
    for purpose, provider, account, n, cost in rows:
        week = plan_week_usd(provider, account)
        if week:
            total = totals[purpose, provider]
            total[0] += n
            total[1] += cost
            total[2] += 100 * cost / week
    for (purpose, provider), (n, cost, points) in sorted(totals.items()):
        yield switch.label(purpose), PlanMeter.label(provider), n, 100 * cost / n, 100 * points / n
