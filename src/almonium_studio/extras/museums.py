"""Museum metadata is searched locally. Only a shortlist needs network requests."""

from __future__ import annotations

import bz2
import csv
import gzip
import hashlib
import io
import json
import logging
import re
import tarfile
import tempfile
import time
import unicodedata
from collections import Counter
from datetime import timedelta
from heapq import nlargest
from itertools import islice, zip_longest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from django.utils import timezone

from almonium_studio.catalog.models import CoverSearch, MuseumIndex

logger = logging.getLogger(__name__)
DUMPS = {
    "met": "https://media.githubusercontent.com/media/metmuseum/openaccess/master/MetObjects.csv",
    "chicago": "https://artic-api-data.s3.amazonaws.com/artic-api-data.tar.bz2",
}
# Chicago's IIIF endpoint challenges unattended clients. Use only the IDs also in this
# fixed snapshot of open-access images. All rights, dates and credit come from the museum.
MIRROR = "https://huggingface.co/datasets/bruel/aic-artworks"
REVISION = "84b4ee9d510308afaed96db84e03ee10d66f9f43"
MANIFEST = f"https://huggingface.co/api/datasets/bruel/aic-artworks/revision/{REVISION}"
MET_IMAGE = re.compile(
    r"https://images\.metmuseum\.org/CRDImages/[A-Za-z0-9_/-]+/[A-Za-z0-9_.%()-]+\.(?i:jpe?g)"
)
WEEK = timedelta(days=7)
PER_MUSEUM = 8
USER_AGENT = "Almonium/1.0 (https://almonium.com)"
# Medium and date words alone cannot establish that a work fits a story.
GENERIC = frozenset(
    [
        "the",
        "and",
        "for",
        "from",
        "with",
        "near",
        "after",
        "circa",
        "view",
        "study",
        "painting",
        "paintings",
        "oil",
        "canvas",
        "engraving",
        "print",
        "drawing",
        "illustration",
        "photograph",
        "photo",
        "century",
        "landscape",
        "watercolor",
    ]
)


def fetch(url):
    return urlopen(Request(url, headers={"User-Agent": USER_AGENT}), timeout=60)  # noqa: S310


def words(text):
    plain = unicodedata.normalize("NFKD", text.casefold())
    return (
        set(re.findall(r"[^\W\d_]{3,}", "".join(c for c in plain if not unicodedata.combining(c))))
        - GENERIC
    )


def met_rows(file):
    for row in csv.DictReader(io.TextIOWrapper(file, encoding="utf-8-sig", newline="")):
        if row["Is Public Domain"] != "True" or row["Rights and Reproduction"].strip():
            continue
        if row["Classification"] not in {"Drawings", "Paintings", "Prints"}:
            continue
        deaths = row["Artist End Date"].strip().split("|")
        if not all(y.strip().isdigit() for y in deaths):
            continue
        yield (
            row["Object ID"],
            row["Title"],
            row["Artist Display Name"],
            int(row["Object End Date"] or 0),
            max(int(y) for y in deaths),
            row["Tags"] + " " + row["Culture"] + " " + row["City"],
        )


def chicago_rows(file, images):
    # Stream only JSON records. Never extract paths from the archive onto disk.
    with bz2.BZ2File(file) as raw, tarfile.open(fileobj=raw, mode="r|") as archive:
        for item in archive:
            archive.members.clear()
            if not item.isfile() or not re.fullmatch(
                r"artic-api-data/json/artworks/\d+\.json", item.name
            ):
                continue
            if item.name.rsplit("/", 1)[1][:-5] not in images:
                continue
            data = json.load(archive.extractfile(item))
            if not (
                str(data["id"]) in images and data["is_public_domain"] is True and data["image_id"]
            ) or data.get("copyright_notice"):
                continue
            if data["artwork_type_title"] not in {"Drawing and Watercolor", "Painting", "Print"}:
                continue
            years = re.findall(r"\b(\d{4})\s*[-–—]\s*(\d{4})\b", data.get("artist_display") or "")
            if len(years) != 1 or len(data.get("artist_ids") or []) != 1:
                continue
            yield (
                str(data["id"]),
                data["title"],
                data["artist_title"],
                data["date_end"],
                int(years[0][1]),
                " ".join(data.get("term_titles") or []) + " " + (data.get("place_of_origin") or ""),
            )


def pack(rows):
    """The snapshot holds only searchable text, identity and credit, no image bytes."""
    count = 0
    result = io.BytesIO()
    with gzip.GzipFile(fileobj=result, mode="wb", compresslevel=3, mtime=0) as output:
        for number, title, artist, year, death, tags in rows:
            if (
                not title
                or not artist
                or not year
                or not 0 < year <= death < timezone.now().year - 70
            ):
                continue
            record = [
                number,
                title,
                artist,
                year,
                sorted(words(title)),
                sorted(words(tags + " " + artist)),
            ]
            output.write((json.dumps(record, ensure_ascii=False) + "\n").encode())
            count += 1
    return count, result.getvalue()


def install(source, file, images=None):
    count, records = pack(met_rows(file) if source == "met" else chicago_rows(file, images))
    old = MuseumIndex.objects.filter(pk=source).values_list("count", flat=True).first()
    if count < max(1000, (old or 0) * 0.8):
        raise ValueError(f"Refusing a short {source} index of {count} artworks")
    MuseumIndex.objects.update_or_create(
        source=source, defaults={"records": records, "count": count}
    )
    return count


def refresh(source):
    images = None
    if source == "chicago":
        with fetch(MANIFEST) as response:
            manifest = json.load(response)
        if manifest["sha"] != REVISION:
            raise ValueError("Unexpected image snapshot")
        images = {
            r["rfilename"].rsplit("/", 1)[-1][:-4]
            for r in manifest["siblings"]
            if r["rfilename"].endswith(".jpg")
        }
    with tempfile.TemporaryFile() as file:
        with fetch(DUMPS[source]) as response:
            while chunk := response.read(1024 * 1024):
                file.write(chunk)
            length = response.headers.get("Content-Length")
            if length and file.tell() != int(length):
                raise OSError("Short museum download")
        file.seek(0)
        return install(source, file, images)


def cached(payload, request):
    """Failures and incomplete lists are never remembered as the answer."""
    key = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    saved = CoverSearch.objects.filter(pk=key, updated_at__gte=timezone.now() - WEEK).first()
    if saved:
        return saved.answer
    result = request()
    if not result.get("retryAfterSeconds"):
        CoverSearch.objects.update_or_create(key=key, defaults={"answer": result})
    return result


def ranked(records, queries, year):
    terms = [words(q) for q in queries]
    groups = [[] for _ in terms]
    frequencies = Counter()
    wanted = set().union(*terms)
    with gzip.GzipFile(fileobj=io.BytesIO(records)) as lines:
        for line in lines:
            number, title, artist, date, subject, context = json.loads(line)
            if year and date > year:
                continue
            matched = wanted.intersection(subject) | wanted.intersection(context)
            if not matched:
                continue
            frequencies.update(matched)
            for group, query in zip(groups, terms, strict=True):
                hits = query & matched
                if hits:
                    group.append(
                        (hits, len(query.intersection(subject)), number, title, artist, date)
                    )

    def score(hit):
        # A rare place or motif (Geneva) carries more information than a common one (man).
        hits, in_title, number, _, _, date = hit
        rarity = sum(1 / frequencies[word] for word in sorted(hits))
        return len(hits), in_title, rarity, date, number

    seen = set()
    for batch in zip_longest(*(nlargest(20, group, key=score) for group in groups)):
        for hit in batch:
            if hit and hit[2] not in seen:
                seen.add(hit[2])
                yield hit[2:]


def retry_after(error):
    value = (getattr(error, "headers", None) or {}).get("Retry-After", "")
    return max(60, int(value)) if value.isdigit() else 300


def met_image(number):
    time.sleep(0.2)
    try:
        with fetch(
            f"https://collectionapi.metmuseum.org/public/collection/v1/objects/{number}"
        ) as result:
            record = json.load(result)
    except HTTPError as error:
        if error.code == 404:
            return {}
        raise
    url = record.get("primaryImageSmall") or ""
    if (
        record["objectID"] == int(number)
        and record["isPublicDomain"] is True
        and MET_IMAGE.fullmatch(url)
    ):
        return {"image": url}
    return {}


def candidates(queries, year, used):
    """Interleave sources. A failed lookup leaves the other museum available."""
    groups = []
    retry = 0
    for index in MuseumIndex.objects.order_by("source"):
        source = index.source
        candidates = []
        groups.append(candidates)
        for number, title, artist, date in islice(ranked(index.records, queries, year), 24):
            if source == "met":
                page = f"https://www.metmuseum.org/art/collection/search/{number}"
                label = "The Met Open Access"
            else:
                page = f"https://www.artic.edu/artworks/{number}"
                label = "Art Institute of Chicago Open Access"
            if page in used:
                continue
            if source == "met":
                try:
                    image = cached(["met", number], lambda n=number: met_image(n)).get("image")
                except (OSError, ValueError, KeyError) as error:
                    logger.warning("Met object %s unavailable: %s", number, error)
                    retry = retry_after(error)
                    break
                if not image:
                    continue
            else:
                image = f"{MIRROR}/resolve/{REVISION}/images/{number[-1]}/{number}.jpg"
            candidates.append(
                dict(
                    title=title,
                    pageUrl=page,
                    imageUrl=image,
                    mime="image/jpeg",
                    artist=artist,
                    licence="CC0",
                    licenceBasis=label,
                    foundIn=f"{label}, {artist}, {date}",
                )
            )
            if len(candidates) >= PER_MUSEUM:
                break
    if len(groups) < len(DUMPS):
        retry = max(300, retry)
    return [c for pair in zip_longest(*groups) for c in pair if c], retry
