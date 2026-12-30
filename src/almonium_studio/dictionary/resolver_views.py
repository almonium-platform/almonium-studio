"""Run the same word or passage request as Discover, scoped to this staff session."""

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_http_methods

from almonium_studio.catalog.models import PassageResolution
from almonium_studio.dictionary import passage_resolution as passages
from almonium_studio.dictionary import sense_candidates
from almonium_studio.languages import LANGUAGE_CODES, LANGUAGES
from almonium_studio.spending.estimates import unavailable


def _job(request):
    key = request.session.get("resolver", {}).get("key")
    return PassageResolution.objects.filter(pk=key).first() if key else None


def _state(job):
    return job.status if job else "idle"


@staff_member_required
@require_GET
def activity(request):
    job = _job(request)
    return JsonResponse(
        {"active": [1] if _state(job) == "pending" else [], "fingerprint": _state(job)}
    )


def _rows(job, start):
    result = passages._completed(job)
    rows = []
    for sentence in result["sentences"]:
        text = sentence["text"]
        for unit in sentence["units"]:
            spans = unit["parts"]
            if start is not None and not any(
                sentence.get("start", 0) + a == start for a, _ in spans
            ):
                continue
            pieces = []
            cursor = 0
            for a, b in spans:
                pieces.extend([(text[cursor:a], False), (text[a:b], True)])
                cursor = b
            pieces.append((text[cursor:], False))
            rows.append(dict(unit, pieces=pieces, label=unit["status"].replace("_", " ")))
    forms = {row["headword"].lower() for row in rows}
    try:
        bank = sense_candidates.lookup(job.language, sorted(forms), timeout=2)
    except sense_candidates.DictionaryAway:
        bank = {}
    for row in rows:
        options = bank.get(row["headword"].lower(), [])
        row["choices"] = options
        row["definition"] = next((d for key, _, _, d in options if key == row.get("senseId")), "")
    return rows


@staff_member_required
@require_http_methods(["GET", "POST"])
def playground(request):
    if request.method == "POST":
        lang = request.POST.get("language")
        text = request.POST.get("text", "").replace("\r\n", "\n")
        selection = request.POST.get("part", "")
        start = target = None
        if lang not in LANGUAGE_CODES or not text.strip() or len(text) > 2000:
            messages.error(request, "Choose a language and enter up to 2,000 characters.")
            return redirect("catalog:resolver")
        if selection:
            try:
                start, end = map(int, selection.split("-"))
                if not 0 <= start < end <= len(text) or not text[start:end].strip():
                    raise ValueError
                target = text[start:end].lower()
            except ValueError:
                messages.error(request, "Select the word again.")
                return redirect("catalog:resolver")
        args = lang, text, target, start
        job = passages.cached_job(*args)
        if not job and request.POST.get("action") == "run":
            passages.submit(*args)
            job = passages.cached_job(*args) or PassageResolution.objects.get(
                pk=passages.job_key(*args)
            )
        if not job:
            messages.info(request, "No saved match. Run the resolver to analyze this selection.")
        request.session["resolver"] = dict(
            language=lang, text=text, part=selection, start=start, key=job.pk if job else None
        )
        return redirect("catalog:resolver")
    data = request.session.get("resolver", {"language": "en", "text": "She turned the job down."})
    job = _job(request)
    return render(
        request,
        "catalog/resolver.html",
        {
            "query": data,
            "languages": LANGUAGES,
            "state": _state(job),
            "job": job,
            "rows": _rows(job, data.get("start")) if _state(job) == "completed" else [],
            "price": unavailable("the number of units and dictionary candidates varies"),
        },
    )
