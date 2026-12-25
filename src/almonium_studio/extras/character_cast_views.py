from itertools import zip_longest

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from almonium_studio.catalog.models import Edition, PipelineRun, Work
from almonium_studio.extras import character_cast as cast
from almonium_studio.publishing import reader_copy
from almonium_studio.spending import estimates
from almonium_studio.spending.spend import format_usd


def _edition(edition_id):
    return get_object_or_404(Edition, pk=edition_id, work__visibility=Work.Visibility.PUBLIC)


def _field_rows(draft, issues, titles):
    if draft is None:
        return []
    cards = []
    for index, card in enumerate(draft.payload["cast"]):
        rows = []
        for update_index, update in enumerate(card["updates"]):
            rows.append(
                {
                    **update,
                    "title": titles.get(update["chapter"]),
                    "alias_lines": "\n".join(update["aliases"]),
                    "quotes": list(zip_longest(range(3), update["evidence"], fillvalue=None)),
                    "issues": issues.get((index, update_index), []),
                }
            )
        cards.append(
            {
                "index": index,
                "name": rows[-1]["name"],
                "updates": rows,
                "issue_count": sum(bool(row["issues"]) for row in rows),
            }
        )
    return cards


@staff_member_required
def review(request, edition_id):
    edition = _edition(edition_id)
    draft, released = (cast.get_artifact(edition, kind) for kind in (cast.DRAFT, cast.RELEASE))
    run = edition.pipeline_runs.filter(stage=cast.STAGE).first()
    active = bool(run and run.status in (PipelineRun.Status.QUEUED, PipelineRun.Status.RUNNING))
    chapters = cast.reading_chapters(edition)
    blocked = ""
    try:
        reader_copy.can_work(edition)
    except ValueError as error:
        blocked = str(error)
    price = None
    issues = {}
    if draft:
        issues = cast.review_issues(edition, draft, chapters)
    elif not active and not blocked:
        price = estimates.character_cast(edition, chapters, cast.edition_blocks(edition))
    titles = {chapter.sequence: chapter.title for chapter in chapters}
    through = next((seq for seq in titles if str(seq) == request.GET.get("through")), None)
    preview = (
        cast.visible_cast(draft.payload["cast"], through) if draft and through is not None else []
    )
    token = cast.review_token(draft) if draft else ""
    dirty = bool(draft and (not released or released.payload.get("draft_token") != token))
    return render(
        request,
        "catalog/character_cast.html",
        {
            "edition": edition,
            "chapters": chapters,
            "cards": _field_rows(draft, issues, titles),
            "draft": draft,
            "released": released,
            "token": token,
            "dirty": dirty,
            "translation_price": estimates.cast_approval(edition, draft, released)
            if dirty and not blocked and not issues
            else None,
            "issue_count": len(issues),
            "through": through,
            "preview": preview,
            "run": run,
            "active": active,
            "price": price,
            "blocked": blocked,
            "run_cost": format_usd(run.summary["cost_usd"])
            if run and "cost_usd" in run.summary
            else "",
        },
    )


@staff_member_required
@require_POST
def generate(request, edition_id):
    edition = _edition(edition_id)
    try:
        run = cast.queue_cast(edition.id)
    except ValueError as error:
        messages.error(request, str(error))
    else:
        if run.status == PipelineRun.Status.SUCCEEDED:
            messages.info(request, "This analysis already has a cast draft.")
        else:
            messages.success(request, "Cast draft queued.")
    return redirect("catalog:character-cast", edition_id=edition.id)


def _read_card(form):
    quotes = list(zip(form.getlist("quote_chapter"), form.getlist("quote_text"), strict=True))
    fields = zip(
        form.getlist("chapter"),
        form.getlist("name"),
        form.getlist("aliases"),
        form.getlist("reminder"),
        strict=True,
    )
    removed = set(form.getlist("remove_update"))
    rows = []
    for i, (chapter, name, aliases, reminder) in enumerate(fields):
        evidence = quotes[i * 3 : (i + 1) * 3]
        if str(i) in removed or not any(
            (
                chapter,
                name.strip(),
                aliases.strip(),
                reminder.strip(),
                any(c or q.strip() for c, q in evidence),
            )
        ):
            continue
        if not chapter:
            raise ValueError("Select the chapter that unlocks each update.")
        rows.append(
            {
                "chapter": int(chapter),
                "name": name,
                "aliases": [alias.strip() for alias in aliases.splitlines() if alias.strip()],
                "reminder": reminder,
                "evidence": [
                    {"chapter": int(c), "quote": q} for c, q in evidence if c or q.strip()
                ],
            }
        )
    return {"updates": sorted(rows, key=lambda row: row["chapter"])}


@staff_member_required
@require_POST
def save(request, edition_id):
    edition = _edition(edition_id)
    action = request.POST.get("action")
    token = request.POST.get("token")
    try:
        if action == "publish":
            cast.review_cast(edition.id, token, publish=True, actor=request.user)
            messages.success(request, "Cast approved for publication.")
        elif action in {"save", "remove"}:
            raw_index = request.POST.get("index")
            index = int(raw_index) if raw_index else None
            replacement = _read_card(request.POST) if action == "save" else None
            cast.review_cast(edition.id, token, index=index, replacement=replacement)
            messages.success(request, "Cast draft updated.")
        else:
            raise ValueError("Choose a cast review action.")
    except ValueError as error:
        messages.error(request, str(error))
    return redirect("catalog:character-cast", edition_id=edition.id)
