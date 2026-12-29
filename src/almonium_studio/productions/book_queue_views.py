from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from almonium_studio.catalog import book_references
from almonium_studio.catalog.models import PreparedBookQueue
from almonium_studio.productions import rest_requests
from almonium_studio.productions.book_queues import (
    Goal,
    bring_in,
    members,
    prepare,
    set_day,
    shelf_progress,
    sources,
    waits_for_its_day,
)
from almonium_studio.publishing.publication import PublicationError


@staff_member_required
@require_http_methods(["GET", "POST"])
def queues(request):
    error = ""
    chosen = []
    if request.method == "POST":
        refs = request.POST.getlist("edition") if request.POST.get("selection") == "pick" else None
        try:
            tokens = request.POST.getlist("catalogue") if refs is not None else []
            chosen = book_references.catalogue_picks(tokens)
            books = [row for _, row in chosen]
            if refs is not None:
                books.extend(
                    book_references.external_references(request.POST.get("identifiers", ""))
                )
            queue = prepare(
                request.POST.get("name", ""), request.POST.get("goal"), refs, books=books
            )
        except ValueError as exc:
            error = str(exc)
        else:
            return redirect("catalog:book-queue", pk=queue.pk)
    try:
        asked, asked_failed = rest_requests.requested(), ""
    except PublicationError as exc:
        asked, asked_failed = [], str(exc)
    return render(
        request,
        "catalog/book_queues.html",
        {
            "asked": asked,
            "asked_failed": asked_failed,
            "queues": PreparedBookQueue.objects.order_by("-created_at"),
            "goals": Goal.choices,
            "sources": sources(),
            "chosen": chosen,
            "error": error,
            "picked_ids": request.POST.getlist("edition"),
        },
    )


@staff_member_required
@require_GET
def detail(request, pk):
    queue = get_object_or_404(PreparedBookQueue, pk=pk)
    waits = waits_for_its_day(queue)
    return render(
        request,
        "catalog/book_queue.html",
        {
            "queue": queue,
            "members": members(queue),
            "references": shelf_progress(queue),
            "brings_in": queue.goal == Goal.IMPORT and not waits,
            "waits_for_its_day": waits,
        },
    )


@staff_member_required
@require_POST
def bring(request, pk):
    """Start the next downloads of an import list for the shelf alone."""

    queue = get_object_or_404(PreparedBookQueue, pk=pk)
    try:
        bring_in(queue)
    except ValueError as exc:
        messages.error(request, str(exc))
    return redirect("catalog:book-queue", pk=queue.pk)


@staff_member_required
@require_POST
def day(request, pk):
    """Set or clear the day an import list is brought in by itself."""

    queue = get_object_or_404(PreparedBookQueue, pk=pk)
    try:
        set_day(queue, request.POST.get("day", "").strip() or "never")
    except ValueError as exc:
        messages.error(request, str(exc))
    return redirect("catalog:book-queue", pk=queue.pk)


@staff_member_required
@require_GET
def search(request):
    query = request.GET.get("q", "").strip()
    if not 2 <= len(query) <= 200:
        return JsonResponse(
            {"error": "Enter a title or author of 2 to 200 characters."}, status=400
        )
    try:
        return JsonResponse({"hits": book_references.search(query)})
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=503)
