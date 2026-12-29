"""Published works, counted once per shelf cell, across all their editions."""

from collections import defaultdict

from almonium_studio.catalog.models import Edition, Work
from almonium_studio.difficulty.chapter_projections import LEVELS
from almonium_studio.extras import book_subjects
from almonium_studio.languages import LANGUAGES

# Mirror the reader's shelf groups (almonium-fe, shelf-subjects.ts). A narrower
# Thema code belongs to every group whose prefix it carries.
GENRES = {
    "adventure": ("Adventure", ("FJ", "YFC")),
    "crime": ("Crime & mystery", ("FF", "YFCF", "YFCG")),
    "thriller": ("Thrillers", ("FH", "YFCB")),
    "horror": ("Horror & ghost stories", ("FK", "YFD")),
    "science-fiction": ("Science fiction", ("FL", "FDB", "FDK", "YFG", "YFE")),
    "fantasy": ("Fantasy", ("FM", "YFH", "YFF")),
    "tales": ("Fairy tales & myths", ("FN", "YFJ")),
    "romance": ("Romance", ("FR", "YFMR")),
    "historical": ("Historical", ("FV", "FJH", "FFH", "FRH", "FMH", "YFT", "YFHH")),
    "humour": ("Humour & satire", ("FU", "FFK", "FMK", "FRB", "YFQ", "YFHK", "DDL")),
    "family": ("Family stories", ("FS", "FT", "YFN")),
    "war": ("War stories", ("FJM", "YFCW")),
    "sea": ("Sea stories", ("FJN",)),
    "philosophical": ("Philosophical", ("FDV",)),
    "biographical": ("Biographical", ("FC", "YFX")),
    "literary": ("Literary fiction", ("FB",)),
    "children": ("For children", ("Y",)),
    "poetry": ("Poetry", ("DC", "YDP", "FYE", "YFV")),
    "plays": ("Plays", ("DD",)),
    "ancient": ("Ancient & medieval", ("DB",)),
    "memoirs": ("Memoirs & essays", ("DN",)),
    "short-stories": ("Short stories", ("FYB", "YFU")),
    "novellas": ("Novellas", ("FYC",)),
    "letters": ("Letters & diaries", ("FYD", "YFZD")),
    "gothic": ("Gothic", ("FYL",)),
    "true-events": ("Based on real events", ("FYP", "YFY")),
}
THEMES = {
    "love": ("Love", ("FXD",)),
    "society": ("Society", ("FXS", "FXT")),
    "inner-life": ("Inner life", ("FXM",)),
    "coming-of-age": ("Growing up", ("FXB",)),
    "death": ("Death & grief", ("FXL",)),
    "identity": ("Identity", ("FXN",)),
    "politics": ("Politics & money", ("FXP",)),
    "war": ("War", ("FXF",)),
    "journeys": ("Journeys", ("FXV",)),
    "nature": ("Nature & animals", ("FXE",)),
    "place": ("A sense of place", ("FXR",)),
    "exile": ("Exile & migration", ("FXQ",)),
    "school": ("School", ("FXH", "YFS")),
    "illness": ("Health & illness", ("FXK",)),
    "science": ("Science", ("FXJ",)),
    "books": ("Books", ("FXC",)),
    "food": ("Food", ("FXG",)),
}

AXES = {"genre": "Genre", "theme": "Theme", "language": "Language"}
COLUMNS = (*LEVELS, "Unrated", "Total")


def _published():
    # Read only the flag from reader copies. Their chapter lists can be large.
    return list(
        Edition.objects.filter(
            work__visibility=Work.Visibility.PUBLIC,
            work__owner_id__isnull=True,
            sample__isnull=True,  # one chapter does not fill the cell of a level
            status=Edition.Status.PUBLISHED,
            withdrawal_requested_at=None,
        )
        .order_by("work__title", "work__author", "language", "cefr_level", "slug")
        .values(
            "id",
            "work_id",
            "work__title",
            "work__author",
            "work__no_spending",
            "language",
            "edition_type",
            "cefr_level",
            "reader_supplements__provisional_level",
        )
    )


def _details(editions, ids, level):
    """Show the actual editions behind a count and what else could fill that gap."""

    works = {}
    for edition in editions:
        key = edition["work_id"]
        row = works.setdefault(
            key,
            {
                "title": edition["work__title"],
                "author": edition["work__author"],
                "held": edition["work__no_spending"],
                "editions": [],
            },
        )
        row["editions"].append(
            {
                "id": edition["id"],
                "label": f"{edition['language'].upper()} · {edition['level']} · {edition['kind']}",
                "matched": level in ("Total", edition["level"]),
            }
        )
    return {
        "present": [row for key, row in works.items() if key in ids],
        "missing": [row for key, row in works.items() if key not in ids] if level in LEVELS else [],
    }


def coverage(params):
    books = _published()
    names = {language.code: language.name for language in LANGUAGES}
    languages = {code: names.get(code, code) for code in sorted({b["language"] for b in books})}
    axis = params.get("by", "genre")
    if axis not in AXES:
        axis = "genre"
    lang = params.get("lang", "en")
    if lang not in languages or axis == "language":
        lang = ""
    kind = params.get("kind", "")
    if kind not in Edition.EditionType.values:
        kind = ""
    books = [
        b
        for b in books
        if (not lang or b["language"] == lang) and (not kind or b["edition_type"] == kind)
    ]
    works = {b["work_id"] for b in books}
    codes = dict(
        book_subjects.approved_rows()
        .filter(edition__work_id__in=works)
        .values_list("edition__work_id", "payload__codes")
    )
    groups = GENRES if axis == "genre" else THEMES
    labels = (
        languages.copy()
        if axis == "language"
        else {
            **{key: label for key, (label, _) in groups.items()},
            "other": f"No matching {axis}",
            "unknown": "No subject codes",
        }
    )
    labels = {"all": "All works", **labels}
    buckets = defaultdict(list)
    kinds = dict(Edition.EditionType.choices)
    for book in books:
        level = book["cefr_level"]
        book["level"] = (
            level
            if level in LEVELS and not book["reader_supplements__provisional_level"]
            else "Unrated"
        )
        book["kind"] = kinds[book["edition_type"]]
        buckets["all"].append(book)
        if axis == "language":
            buckets[book["language"]].append(book)
            continue
        subjects = codes.get(book["work_id"]) or []
        matches = [
            key
            for key, (_, prefixes) in groups.items()
            if any(code.startswith(prefixes) for code in subjects)
        ]
        for key in matches or ["other" if subjects else "unknown"]:
            buckets[key].append(book)

    rows = []
    for key, label in labels.items():
        cells = {level: set() for level in COLUMNS}
        for book in buckets[key]:
            cells[book["level"]].add(book["work_id"])
            cells["Total"].add(book["work_id"])
        row = {"key": key, "label": label, "cells": [], "total": len(cells["Total"])}
        for level, ids in cells.items():
            value = f"{key}-{level}"
            active = params.get("cell") == value
            row["cells"].append(
                {"count": len(ids), "level": level, "value": value, "active": active}
            )
            if active:
                row["selected"] = level
                row.update(_details(buckets[key], ids, level))
        rows.append(row)
    rows[1:] = sorted(rows[1:], key=lambda row: (-row["total"], row["label"]))
    return {
        "languages": languages.items(),
        "lang": lang,
        "language": languages.get(lang, "All languages"),
        "axes": AXES.items(),
        "axis": axis,
        "heading": AXES[axis],
        "kind": kind,
        "kinds": kinds.items(),
        "rows": rows,
        "columns": COLUMNS,
        "works": len(works),
        "editions": len(books),
        "classified": sum(bool(codes.get(work)) for work in works),
    }
