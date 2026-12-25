"""Discover demand from the primary product API."""

from datetime import date, timedelta
from urllib.parse import urlencode

from django.contrib.admin.views.decorators import staff_member_required
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.utils.dateparse import parse_datetime
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from almonium_studio.catalog.discover_languages import DISCOVER_LANGUAGES
from almonium_studio.productions.demand_lists import annotate
from almonium_studio.publishing.publication import PublicationError, _signed_post

PERIODS = {1: "Today", 7: "7 days", 30: "30 days", 90: "90 days"}
OUTCOMES = {
    "ALL": "All outcomes",
    "INDEX_ONLY": "Index only",
    "ON_DEMAND": "Eligible on demand",
    "APPROVED": "Approved, unwritten",
    "UNKNOWN": "Unknown",
    "SPELLING": "Shortening or typo",
    "NAME": "Name",
    "FRAGMENT": "Fragment",
    "UNEXPLAINED": "Unexplained",
    "SERVED": "Later served",
}


def _filters(request):
    params = request.GET
    language = params.get("language", "").upper()
    outcome = params.get("outcome", "ALL")
    page = params.get("page", "1")
    return {
        "days": next((d for d in PERIODS if str(d) == params.get("days")), 7),
        "language": language
        if language.isascii() and language.isalpha() and len(language) in (2, 3)
        else "",
        "outcome": outcome if outcome in OUTCOMES else "ALL",
        "repeated": params.get("repeated") == "1",
        "page": int(page)
        if page.isdecimal() and len(page) <= 6 and 1 <= int(page) <= 100000
        else 1,
    }


def _report(filters):
    data = _signed_post("/internal/studio/discover-demand", filters, failure="Demand unavailable")
    today = date.fromisoformat(data["today"])
    start = today - timedelta(days=filters["days"] - 1)
    selected = filters["language"]
    lookups = dict.fromkeys(DISCOVER_LANGUAGES, 0)
    if selected:
        lookups.setdefault(selected, 0)
    days = {start + timedelta(days=i): {"misses": 0, "lookups": 0} for i in range(filters["days"])}
    for item in data["daily"]:
        code = item["language"]
        lookups[code] = lookups.get(code, 0) + item["lookups"]
        if not selected or selected == code:
            day = days[date.fromisoformat(item["day"])]
            day["misses"] += item["misses"]
            day["lookups"] += item["lookups"]
    peak = max(1, *(d["lookups"] for d in days.values()))
    bars = [
        {
            "date": day,
            **d,
            "served_height": round(100 * (d["lookups"] - d["misses"]) / peak, 2),
            "miss_height": round(100 * d["misses"] / peak, 2),
        }
        for day, d in days.items()
    ]
    total = sum(d["lookups"] for d in days.values())
    misses = sum(d["misses"] for d in days.values())
    rows = [
        {
            **row,
            "label": OUTCOMES[row["outcome"]],
            "last": parse_datetime(row["lastMiss"]),
            "name": DISCOVER_LANGUAGES.get(row["language"], row["language"]),
        }
        for row in data["rows"]
    ]
    annotate(rows)
    return {
        "all_lookups": f"{sum(lookups.values()):,}",
        "languages": [
            (code, DISCOVER_LANGUAGES.get(code, code), f"{lookups[code]:,}")
            for code in sorted(
                lookups, key=lambda code: (-lookups[code], DISCOVER_LANGUAGES.get(code, code))
            )
        ],
        "today": today,
        "start": start,
        "bars": bars,
        "total": f"{total:,}",
        "served": f"{total - misses:,}",
        "misses": f"{misses:,}",
        "rate": f"{misses / total:.1%}" if total else "—",
        "rows": rows,
        "more": data["more"],
    }


@staff_member_required
@never_cache
@require_GET
def demand_view(request: HttpRequest) -> HttpResponse:
    filters = _filters(request)
    query = urlencode({**filters, "repeated": int(filters["repeated"]), "page": ""})
    context = {"filters": filters, "periods": PERIODS, "outcomes": OUTCOMES, "query": query}
    try:
        context.update(_report(filters))
    except (PublicationError, OSError, KeyError, TypeError, ValueError):
        context["unavailable"] = True
    return render(
        request, "catalog/demand.html", context, status=503 if context.get("unavailable") else 200
    )
