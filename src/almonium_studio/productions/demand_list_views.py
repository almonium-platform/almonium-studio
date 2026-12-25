from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.core.paginator import Paginator
from django.db.models import Count
from django.http import Http404, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from almonium_studio.catalog.discover_languages import DISCOVER_LANGUAGES
from almonium_studio.catalog.models import DemandHeadword
from almonium_studio.productions import demand_lists
from almonium_studio.productions.demand import _filters


@staff_member_required
@require_POST
def approve_miss(request):
    try:
        word, added = demand_lists.approve(
            request.POST.get("token", ""),
            request.POST.get("headword", ""),
            request.user.get_username(),
        )
    except ValueError as exc:
        messages.error(request, str(exc))
    else:
        status = "Added to" if added else "Already in"
        messages.success(request, f"{status} demand-{word.language.lower()} · {word.headword}")
    filters = _filters(request)
    filters["repeated"] = int(filters["repeated"])
    return redirect(reverse("catalog:demand") + "?" + urlencode(filters))


@staff_member_required
@never_cache
@require_GET
def lists(request):
    selected = request.GET.get("language", "").upper()
    words = DemandHeadword.objects.all()
    counts = words.values("language").annotate(total=Count("pk")).order_by("language")
    languages = [
        (row["language"], DISCOVER_LANGUAGES[row["language"]], row["total"]) for row in counts
    ]
    if selected:
        if selected not in DISCOVER_LANGUAGES:
            raise Http404
        words = words.filter(language=selected)
    page = Paginator(words.order_by("-id"), 50).get_page(request.GET.get("page"))
    return render(
        request,
        "catalog/demand_lists.html",
        {"languages": languages, "selected": selected, "page": page},
    )


@staff_member_required
@require_POST
def remove(request, pk):
    if DemandHeadword.objects.filter(pk=pk).delete()[0]:
        messages.success(request, "Removed from the generation list.")
    return redirect(reverse("catalog:demand-lists") + "?" + urlencode(_filters(request)))


@staff_member_required
@never_cache
@require_GET
def download(request, language):
    if language not in DISCOVER_LANGUAGES:
        raise Http404
    response = JsonResponse(
        demand_lists.generation_list(language),
        safe=False,
        json_dumps_params={"ensure_ascii": False, "indent": 1},
    )
    response["Content-Disposition"] = f'attachment; filename="demand-{language.lower()}.json"'
    return response
