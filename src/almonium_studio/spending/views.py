"""The Spending page and the staff actions on plan accounts, API keys, caps and the guard."""

from __future__ import annotations

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from almonium_studio.catalog.models import PlanRouting
from almonium_studio.spending.plan_meters import PlanMeter, plan_meters, plan_routing


@staff_member_required
@require_POST
def plan_account_pause_view(request: HttpRequest) -> HttpResponse:
    """Take a plan account out of the pipeline, or put it back; or all of them at once."""

    from almonium_studio.spending import plan_pause

    action = request.POST.get("action", "")
    provider = request.POST.get("provider", "")
    account = request.POST.get("account", "")
    plans = redirect(f"{reverse('catalog:dashboard')}#plans")
    if (
        action not in ("archive", "restore")
        and ("pause_at" in request.POST or "pause_at_session" in request.POST)
        and provider
        and account
    ):
        # The row's limits travel with every press of its form, so neither field is lost.
        try:
            if "pause_at" in request.POST:
                plan_pause.set_limit(provider, account, request.POST["pause_at"])
            if "pause_at_session" in request.POST:
                plan_pause.set_session_limit(provider, account, request.POST["pause_at_session"])
        except ValueError as error:
            messages.error(request, str(error))
            return plans
        if action in ("limit", ""):
            from almonium_studio.catalog.models import PlanAccount

            row = PlanAccount.objects.filter(provider=provider, account=account).first()
            week_limit = row.pause_at_percent if row else None
            session_limit = row.pause_at_session_percent if row else None
            if week_limit is not None and session_limit is not None:
                note = (
                    f"{account} pauses itself at {week_limit}% of its week "
                    f"or {session_limit}% of its session."
                )
            elif week_limit is not None:
                note = f"{account} pauses itself at {week_limit}% of its week."
            elif session_limit is not None:
                note = f"{account} pauses itself at {session_limit}% of its session."
            else:
                note = f"{account} has no limit; it runs until paused."
            messages.info(request, note)
            return plans
    try:
        if action == "pause-all":
            plan_pause.pause_all(note=f"Paused by {request.user}")
            messages.info(request, "Every plan account is paused; the workers take no more jobs.")
        elif action == "resume-all":
            plan_pause.resume_all()
            messages.info(request, "Every plan account is back; the workers take jobs again.")
        elif action == "pause":
            plan_pause.pause(provider, account, note=f"Paused by {request.user}")
            messages.info(request, f"{account} is paused; its worker takes no more plan jobs.")
        elif action == "resume":
            plan_pause.resume(provider, account)
            messages.info(request, f"{account} is back in the pipeline.")
        elif action == "archive":
            plan_pause.archive(provider, account)
            messages.info(
                request,
                f"{account} is archived and hidden; restore it anytime under Archived.",
            )
        elif action == "restore":
            plan_pause.restore(provider, account)
            messages.info(request, f"{account} is restored.")
        else:
            messages.error(request, "Choose pause, resume, archive or restore.")
    except ValueError as error:
        messages.error(request, str(error))
    return plans


@staff_member_required
@require_POST
def plan_routing_view(request: HttpRequest) -> HttpResponse:
    """Choose how a plan's calls pick an account (in order, balanced, side by side), or which
    goes first."""

    from almonium_studio.spending import plan_pause

    provider = request.POST.get("provider", "")
    action = request.POST.get("action", "")
    try:
        if action == "mode" and request.POST.get("mode") == "off":
            plan_pause.switch_off(provider)
            messages.info(
                request,
                f"{PlanMeter.label(provider)} is off; nothing calls it until a mode is chosen.",
            )
        elif action == "mode":
            mode = request.POST.get("mode", "")
            plan_pause.set_mode(provider, mode)
            plan_pause.switch_on(provider)
            messages.info(
                request,
                {
                    PlanRouting.Mode.BALANCED: (
                        "Calls now go to the account with the least of its week used."
                    ),
                    PlanRouting.Mode.SPREAD: (
                        "Calls now fall on every plan account at once, each starting at another."
                    ),
                }.get(
                    mode, "Calls now spend the first account until it is used up, then the next."
                ),
            )
        elif action == "first":
            account = request.POST.get("account", "")
            order = [
                meter.account
                for plan in plan_routing(plan_meters())
                if plan["provider"] == provider
                for meter in plan["accounts"]
            ]
            plan_pause.put_first(provider, account, order)
            messages.info(request, f"{account} is spent first from the next call.")
        else:
            messages.error(request, "Choose a mode or the account to spend first.")
    except ValueError as error:
        messages.error(request, str(error))
    return redirect(f"{reverse('catalog:dashboard')}#plans")


@staff_member_required
@require_POST
def plan_or_api_view(request: HttpRequest) -> HttpResponse:
    """Set one level of the switch between a plan and the API (ai/switch.py): everything, a
    group of jobs or one kind of job; an empty position leaves it to the level above."""

    from almonium_studio.ai import switch

    scope = request.POST.get("scope", "")
    position = request.POST.get("position", "") or None
    try:
        switch.set_position(scope, position)
    except ValueError as error:
        messages.error(request, str(error))
    else:
        what = switch.label(scope)
        messages.info(
            request,
            {
                switch.API: f"{what}: paid by API key from the next call, at full price.",
                switch.PLAN: f"{what}: on the plan from the next call.",
            }.get(
                position,
                "Everything is on the plans from the next call, but for what is set below."
                if scope == switch.EVERYTHING
                else f"{what}: as the level above says, from the next call.",
            ),
        )
        for sentence in switch.keys_missing():
            messages.error(request, sentence)
    return redirect(f"{reverse('catalog:dashboard')}#plans")


@staff_member_required
@require_POST
def plan_api_key_view(request: HttpRequest) -> HttpResponse:
    """Add an API key as an account, change its budget or reset day, or remove it."""

    from almonium_studio.spending import api_keys

    action = request.POST.get("action", "")
    provider = request.POST.get("provider", "")
    account = request.POST.get("account", "")
    try:
        if action == "add":
            row = api_keys.add(
                provider,
                request.POST.get("name", ""),
                request.POST.get("key", ""),
                request.POST.get("monthly_budget_usd", ""),
            )
            messages.info(
                request,
                f"{row.account} is kept, ending …{row.last4}. It is asked after the plans, "
                f"up to ${row.monthly_budget_usd} a month.",
            )
        elif action == "budget" and api_keys.is_key_account(account):
            budget = api_keys.set_budget(
                provider, account, request.POST.get("monthly_budget_usd", "")
            )
            said = f"{account} may spend ${budget} a month"
            if reset_day := request.POST.get("reset_day", ""):
                day = api_keys.set_reset_day(provider, account, reset_day)
                said += f", counted anew from day {day} of the month"
            messages.info(request, f"{said}.")
        elif action == "remove" and api_keys.is_key_account(account):
            api_keys.remove(provider, account)
            messages.info(request, f"{account} is removed from this environment.")
        else:
            messages.error(request, "Add a key, set its budget, or remove it.")
    except ValueError as error:
        messages.error(request, str(error))
    return redirect(f"{reverse('catalog:dashboard')}#plans")


@staff_member_required
@require_POST
def plan_account_details_view(request: HttpRequest) -> HttpResponse:
    """Keep what no CLI knows about an account: when it renews, and a label if wanted."""

    from datetime import date

    from almonium_studio.catalog.models import PlanAccount

    provider = request.POST.get("provider", "")
    account = request.POST.get("account", "")
    renews = request.POST.get("renews_on", "").strip()
    try:
        renews_on = date.fromisoformat(renews) if renews else None
    except ValueError:
        messages.error(request, "Give the renewal date as YYYY-MM-DD.")
        return redirect("catalog:dashboard")
    if not provider or not account:
        messages.error(request, "Name the account.")
        return redirect("catalog:dashboard")
    PlanAccount.objects.update_or_create(
        provider=provider, account=account, defaults={"renews_on": renews_on}
    )
    messages.info(request, f"{account}: renewal date saved.")
    return redirect(f"{reverse('catalog:dashboard')}#plans")


@staff_member_required
@require_POST
def run_spend_guard_view(request: HttpRequest) -> HttpResponse:
    """Read the ledger for money paid twice, now, from the dashboard."""

    from almonium_studio.spending.tasks import run_spend_guard

    run_spend_guard.delay()
    messages.info(request, "The spend guard is reading the ledger; the line updates in a minute.")
    return redirect("catalog:dashboard")


@staff_member_required
def spending_view(request: HttpRequest) -> HttpResponse:
    """What each provider cost by day, week or month, what it went on, and the caps."""

    from almonium_studio.spending import week_use
    from almonium_studio.spending.spending_report import report

    context = report(request.GET.get("by", "day"))
    context["week_use"] = week_use.page(request.GET.get("until"))
    context["charts"] = [
        (
            "OpenAI API and Modal",
            "The OpenAI API is paid in dollars. Modal runs on the free monthly credits behind a "
            "$0 spend limit, so it is never charged; its bars show the credits it used, in "
            "dollars.",
            context["billed_chart"],
        ),
        (
            "Plans, at their share of API prices",
            "Everything drawn on the owner's Claude, Codex and Gemini plans: this server's "
            "jobs, the laptop's own jobs and the owner's chats. A call is counted at a share "
            f"of what the API would charge ({context['plan_shares']}), about what the "
            "subscription costs for that much use. The week table further down is at full "
            "API prices.",
            context["plans_chart"],
        ),
        (
            "Plans, by where the calls ran",
            "The same dollars as the chart above, by place: this server's jobs, the jobs the "
            "laptop's own Studio ran, and the owner's chats. The laptop sends its sums every "
            "hour.",
            context["origins_chart"],
        ),
    ]
    return render(request, "catalog/spending.html", context)


@staff_member_required
@require_POST
def set_budgets_view(request: HttpRequest) -> HttpResponse:
    """The monthly caps from the dashboard's spending panel; an empty field is no cap."""

    from decimal import Decimal, InvalidOperation

    from almonium_studio.spending import budgets

    back = (
        reverse("catalog:spending") + "#caps"
        if request.POST.get("return") == "spending"
        else reverse("catalog:dashboard") + "#spending"
    )
    caps: dict[str, Decimal | None] = {}
    for line in budgets.overview():
        raw = (request.POST.get(f"cap-{line.provider}") or "").strip()
        if raw == "":
            caps[line.provider] = None
            continue
        try:
            value = Decimal(raw)
        except InvalidOperation:
            value = Decimal("-1")
        if value < 0 or not value.is_finite():
            messages.error(request, f"{line.name}: a cap is an amount of dollars, 0 or more.")
            return redirect(back)
        caps[line.provider] = value.quantize(Decimal("0.01"))
    budgets.set_caps(caps)
    messages.success(request, "Monthly caps saved; the next call is checked against them.")
    return redirect(back)
