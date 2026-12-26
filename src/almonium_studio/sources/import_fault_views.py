from datetime import timedelta

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from almonium_studio.catalog.models import Edition, Work
from almonium_studio.sources import import_faults

# The spans the page offers, in days; the last one is every import there is.
SPANS = (1, 7, import_faults.LOOK_BACK_DAYS, 365, 3650)


def _days(request) -> int:
    try:
        days = int(request.GET.get("days") or request.POST.get("days") or 0)
    except ValueError:
        days = 0
    return days if days in SPANS else import_faults.LOOK_BACK_DAYS


@staff_member_required
@require_GET
def imports_to_look_at(request):
    days = _days(request)
    found = import_faults.faults(timezone.now() - timedelta(days=days))
    return render(
        request,
        "catalog/imports_to_look_at.html",
        {
            "groups": import_faults.grouped(found),
            "books": len({fault.edition.pk for fault in found}),
            "days": days,
            "spans": SPANS,
            "patterns": import_faults.told(days),
            "pattern_books": import_faults.PATTERN_BOOKS,
        },
    )


@staff_member_required
@require_POST
def looked_at(request, edition_id):
    edition = get_object_or_404(Edition, pk=edition_id, work__visibility=Work.Visibility.PUBLIC)
    settled = import_faults.looked_at(edition, request.user)
    if settled:
        messages.success(request, f"{edition.title}: its chapters are marked as looked at.")
    return redirect(f"{reverse('catalog:imports-to-look-at')}?days={_days(request)}")
