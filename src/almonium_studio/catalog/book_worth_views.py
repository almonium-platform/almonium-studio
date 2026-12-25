from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST

from almonium_studio.catalog import book_worth
from almonium_studio.catalog.models import Work

SORTS = {
    "score": ("Score, lowest first", lambda row: (row["work"].shelf_score or 0, row["work"].title)),
    "best": (
        "Score, highest first",
        lambda row: (-(row["work"].shelf_score or 0), row["work"].title),
    ),
    "spent": ("Spent, most first", lambda row: (-row["spent"], row["work"].title)),
    "words": ("Words, most first", lambda row: (-row["words"], row["work"].title)),
    "title": ("Title", lambda row: row["work"].title),
}


@staff_member_required
@require_GET
def worth(request):
    rows = book_worth.rows()
    languages = sorted({row["original"].language for row in rows})
    tag = request.GET.get("tag", "")
    language = request.GET.get("lang", "")
    only = request.GET.get("only", "")
    if tag:
        rows = [row for row in rows if tag in row["work"].shelf_tags]
    if language:
        rows = [row for row in rows if row["original"].language == language]
    if only == "held":
        rows = [row for row in rows if row["work"].no_spending]
    elif only == "unmarked":
        rows = [row for row in rows if row["work"].shelf_score is None]
    sort = request.GET.get("sort") if request.GET.get("sort") in SORTS else "score"
    rows.sort(key=SORTS[sort][1])
    return render(
        request,
        "catalog/book_worth.html",
        {
            "rows": rows,
            "tags": book_worth.TAGS.items(),
            "scores": book_worth.SCORES,
            "languages": languages,
            "sorts": [(key, label) for key, (label, _) in SORTS.items()],
            "chosen": {"tag": tag, "lang": language, "only": only, "sort": sort},
            "held": sum(row["work"].no_spending for row in rows),
            "spent": sum(row["spent"] for row in rows),
            "query": request.GET.urlencode(),
        },
    )


@staff_member_required
@require_POST
def mark(request, work_id):
    work = get_object_or_404(Work, pk=work_id, visibility=Work.Visibility.PUBLIC)
    try:
        book_worth.mark(
            work,
            tags=request.POST.getlist("tags"),
            score=int(request.POST.get("score") or 0),
            note=request.POST.get("note", ""),
            no_spending=bool(request.POST.get("no_spending")),
        )
    except ValueError as error:
        messages.error(request, str(error))
    query = request.POST.get("query", "")
    return redirect(f"{reverse('catalog:book-worth')}{'?' + query if query else ''}#w{work.pk}")
