import json
import urllib.request
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from almonium_studio.catalog.models import SubjectHeading

# EDItEUR's own file of Thema 1.7 with English headings. The list is theirs: it is free to
# copy and use, and is not to be altered, abridged or translated (their licence of
# 25 February 2026), which is why it is loaded from them and not kept in this repository.
THEMA = "https://www.editeur.org/files/Thema/1.7/en/20261020_Thema_v1.7_en.json"
LARGEST = 20_000_000
# Thema 1.7 has 9,448 codes; a file with far fewer is not the list.
FEWEST = 5000


class Command(BaseCommand):
    help = (
        "Load the Thema subject list, whole and unchanged, from EDItEUR's JSON file: a path, "
        "or their own address when none is given. Loading the same version again replaces it."
    )

    def add_arguments(self, parser):
        parser.add_argument("path", nargs="?")

    def handle(self, *args, path, **options):
        if path:
            raw = Path(path).read_bytes()
        else:
            request = urllib.request.Request(THEMA, headers={"User-Agent": "almonium-studio"})
            with urllib.request.urlopen(request, timeout=120) as answer:  # noqa: S310
                raw = answer.read(LARGEST + 1)
        if len(raw) > LARGEST:
            raise CommandError("The file is larger than a subject list is.")
        try:
            listed = json.loads(raw)["CodeList"]
            scheme = f"thema-{listed['IssueNumber']}"
            rows = [
                SubjectHeading(
                    scheme=scheme,
                    code=str(row["CodeValue"]).strip(),
                    heading=str(row["CodeDescription"]).strip(),
                    notes=str(row.get("CodeNotes") or "").strip(),
                    parent=str(row.get("CodeParent") or "").strip(),
                )
                for row in listed["ThemaCodes"]["Code"]
            ]
        except (KeyError, TypeError, ValueError) as error:
            raise CommandError(f"This is not EDItEUR's Thema file: {error!r}") from error
        if len(rows) < FEWEST or len({row.code for row in rows}) != len(rows):
            raise CommandError(f"The file has {len(rows)} codes, or the same code twice.")
        with transaction.atomic():
            SubjectHeading.objects.filter(scheme=scheme).delete()
            SubjectHeading.objects.bulk_create(rows, batch_size=1000)
        self.stdout.write(f"Loaded {len(rows)} codes of {scheme}.")
