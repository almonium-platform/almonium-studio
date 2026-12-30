"""One row per public work, from recorded results only. Never re-read a book here."""

from collections import Counter, defaultdict
from dataclasses import dataclass, field

from django.db.models import Count, Q

from almonium_studio.catalog import library_queue
from almonium_studio.catalog.book_worth import TRANSLATIONS
from almonium_studio.catalog.catalogue import language_name
from almonium_studio.catalog.models import Chapter, Edition, EditionArtifact, PipelineRun, Work
from almonium_studio.levels.adaptation_floor import PROBE_LEVELS, PROBE_VERSION
from almonium_studio.levels.book_adaptation import BOOK_VERSIONS
from almonium_studio.productions.long_books import is_long
from almonium_studio.productions.production import ACTIVE

KIND = EditionArtifact.Kind
STAGE = PipelineRun.Stage
STATUS = PipelineRun.Status
TYPE = Edition.EditionType
PAGE_SIZE = 50

STAGES = {
    "all": "All books",
    "dry": "Dry import only",
    "chapters": "Chapter analysis",
    "vocabulary": "Vocabulary",
    "sample": "One chapter adapted",
    "full": "Full adaptation",
    "translated": "Translated",
}
GAPS = {
    "no-en": "Missing English",
    "no-B2": "C1/C2 without a B2 probe",
    "lower": "B2 without a B1 probe",
    "no-chapters": "No chapter analysis",
    "no-vocabulary": "No vocabulary",
    "senses": "Word senses missing",
}
PROBES = {
    f"{level}-{result}": f"{level} {result}"
    for level in PROBE_LEVELS
    for result in ("passed", "failed")
}


@dataclass
class Book:
    work: Work
    source: Edition
    flags: set[str] = field(default_factory=set)
    probes: dict[str, str] = field(default_factory=dict)
    samples: list[tuple[str, Edition]] = field(default_factory=list)
    full: list[tuple[str, Edition]] = field(default_factory=list)
    translations: list[Edition] = field(default_factory=list)
    jobs: set[str] = field(default_factory=set)
    cautions: list[str] = field(default_factory=list)

    @property
    def job_labels(self):
        return sorted(self.jobs)

    @property
    def probe_cells(self):
        return [(level, self.probes.get(level)) for level in PROBE_LEVELS]

    def classify(self, runs, artifacts, busy):
        source = self.source
        chapters = STAGE.CHAPTER_ANALYSIS in runs or KIND.DIFFICULTY in artifacts
        vocabulary = STAGE.LEXICAL in runs or artifacts.intersection(
            {KIND.LEXICAL_PROFILE, KIND.WORD_COUNTS}
        )
        self.flags.add("chapters" if chapters else "no-chapters")
        self.flags.add("vocabulary" if vocabulary else "no-vocabulary")
        if self.samples:
            self.flags.add("sample")
        if self.full:
            self.flags.add("full")
        if self.translations:
            self.flags.add("translated")
        if source.language.split("-")[0] != "en" and not any(
            e.language.split("-")[0] == "en" for e in self.translations
        ):
            self.flags.add("no-en")
        if source.chapter_count > source.resolved and source.can_resolve:
            self.flags.add("senses")

        evidence = (self.work.adaptation_evidence or {}).get("levels", {})
        self._levels(evidence)
        # Shelf imports also get offline vocabulary counts and a source check.
        if (
            source.shelf_only
            and source.word_count
            and not source.cefr_level
            and not chapters
            and not self.probes
            and not evidence
            and not (self.samples or self.full or self.translations)
            and not runs.intersection({STAGE.BOOK_SUMMARY, STAGE.BOOK_PITCH, STAGE.BOOK_SUBJECTS})
        ):
            self.flags.add("dry")
        if self.work.no_spending:
            self.cautions.append("No spending")
        if is_long(source):
            self.cautions.append("Long book")
        if source.paused:
            self.cautions.append("Paused")
        elif busy:
            self.cautions.append("In progress")
        if source.status != Edition.Status.PUBLISHED:
            self.cautions.append(source.get_status_display())

    def _levels(self, evidence):
        # A reached level replaces the probe in the floor record. Keep the
        # actual probe verdict alongside it, even after a later call broke off.
        reached = {self.source.cefr_level, self.work.adapts_to}
        reached.update(level for level, e in self.full if e.status == Edition.Status.PUBLISHED)
        tried = {level for level, _ in self.full} | set(evidence)
        for level in PROBE_LEVELS:
            state = evidence.get(level, {}).get("state", "")
            if state == "reached":
                reached.add(level)
            elif state in ("probe_passed", "probe_failed"):
                self.probes.setdefault(level, state.removeprefix("probe_"))
            if level in self.probes:
                self.flags.add(f"{level}-{self.probes[level]}")
        tried.update(self.probes)
        tried.update(reached)
        if "B2" in reached and "B1" not in tried:
            self.flags.add("lower")
        if reached.intersection({"C1", "C2"}) and not tried.intersection(PROBE_LEVELS):
            self.flags.add("no-B2")


def _probes(originals):
    rows = (
        PipelineRun.objects.filter(edition__in=originals, processor_version=PROBE_VERSION)
        .order_by("created_at")
        .values_list("edition__work_id", "summary__target_level", "status", "summary__verdict")
    )
    probes = defaultdict(dict)
    for work, level, status, verdict in rows:
        if level not in PROBE_LEVELS:
            continue
        if status == STATUS.SUCCEEDED and verdict in ("passed", "failed"):
            probes[work][level] = verdict
        elif probes[work].get(level) not in ("passed", "failed"):
            probes[work][level] = "running" if status in ACTIVE else "incomplete"
    return probes


def _grouped(pairs):
    result = defaultdict(set)
    for key, value in pairs:
        result[key].add(value)
    return result


def _books():
    editions = (
        Edition.objects.filter(
            work__visibility=Work.Visibility.PUBLIC,
            work__owner_id=None,
            withdrawal_requested_at=None,
        )
        .exclude(hold_reason=Edition.HoldReason.REPLACED)
        .order_by()
    )
    originals = editions.filter(edition_type=TYPE.ORIGINAL)
    artifacts = EditionArtifact.objects.filter(edition__in=originals, is_current=True).order_by()
    results = _grouped(
        artifacts.filter(kind__in=[KIND.DIFFICULTY, KIND.WORD_COUNTS, KIND.LEXICAL_PROFILE])
        .values_list("edition_id", "kind")
        .distinct()
    )
    runs = PipelineRun.objects.filter(edition__in=editions).order_by()
    finished = _grouped(
        runs.filter(
            status=STATUS.SUCCEEDED,
            stage__in=[
                STAGE.CHAPTER_ANALYSIS,
                STAGE.LEXICAL,
                STAGE.BOOK_SUMMARY,
                STAGE.BOOK_PITCH,
                STAGE.BOOK_SUBJECTS,
            ],
        )
        .values_list("edition_id", "stage")
        .distinct()
    )
    busy = set(runs.filter(status__in=ACTIVE).values_list("edition__work_id", flat=True))
    probes = _probes(originals)
    # Count chapters, never tokens or the contents of a sense map.
    counts = dict(
        Chapter.objects.filter(edition__in=originals)
        .order_by()
        .values_list("edition_id")
        .annotate(n=Count("pk"))
    )
    resolved = dict(
        artifacts.filter(kind=KIND.BOOK_SENSES)
        .values_list("edition_id")
        .annotate(n=Count("chapter_id", distinct=True))
    )
    books = {}
    sources = (
        originals.select_related("work")
        .only(
            "work__title",
            "work__author",
            "work__adapts_to",
            "work__adaptation_evidence",
            "work__no_spending",
            "work__shelf_score",
            "slug",
            "word_count",
            "language",
            "status",
            "cefr_level",
        )
        .annotate(
            paused=Q(book_pause__isnull=False),
            shelf_only=Q(source_download__shelf_only=True),
            can_resolve=Q(reader_supplements__isnull=True, status=Edition.Status.PUBLISHED),
        )
        .order_by("work__title", "parallel_role", "-created_at")
    )
    for source in sources:
        if source.work_id in books:
            continue
        source.chapter_count = counts.get(source.pk, 0)
        source.resolved = resolved.get(source.pk, 0)
        books[source.work_id] = Book(source.work, source, probes=probes[source.work_id])

    targets = dict(
        runs.filter(processor_version__in=BOOK_VERSIONS, summary__target_level__in=PROBE_LEVELS)
        .order_by("created_at")
        .values_list("edition_id", "summary__target_level")
    )
    for edition in (
        editions.filter(edition_type__in=[*TRANSLATIONS, TYPE.ADAPTATION])
        .only(
            "work_id",
            "edition_type",
            "language",
            "status",
            "sample",
            "literary_register",
            "cefr_level",
            "word_count",
        )
        .order_by("language", "cefr_level")
    ):
        book = books.get(edition.work_id)
        if not book:
            continue
        # An empty shell is made at queue time. A failed attempt is not written text.
        if not edition.word_count and edition.status not in (
            Edition.Status.READY,
            Edition.Status.PUBLISHED,
        ):
            continue
        if edition.edition_type in TRANSLATIONS:
            book.translations.append(edition)
        elif edition.literary_register != Edition.LiteraryRegister.LIGHTLY_MODERNISED:
            level = targets.get(edition.id) or edition.cefr_level or "?"
            (book.samples if edition.sample else book.full).append((level, edition))

    for book in books.values():
        key = book.source.pk
        book.classify(finished[key], results[key], book.work.pk in busy)
    return list(books.values()), library_queue.annotate(books, editions)


def overview(params):
    books, capacity = _books()
    lang = params.get("lang", "")
    translated = params.get("translated", "")
    query = params.get("q", "").strip()
    shortlist = params.get("shortlist") == "1"
    sort = params.get("sort", "")
    selected = (
        set(params.get("show", "").split(","))
        & (STAGES | GAPS | PROBES | library_queue.FILTERS).keys()
    )
    selected.discard("all")
    scope = [
        b
        for b in books
        if (not lang or b.source.language == lang)
        and (not translated or any(e.language == translated for e in b.translations))
        and (
            not query
            or query.casefold() in f"{b.work.title} {b.work.author} {b.source.slug}".casefold()
        )
        and (not shortlist or not b.cautions)
    ]
    counts = Counter(key for book in scope for key in book.flags)
    counts["all"] = len(scope)
    matched = [book for book in scope if selected <= book.flags]
    if sort == "short":
        matched.sort(key=lambda b: b.source.word_count)
    if sort == "score":
        matched.sort(key=lambda b: -(b.work.shelf_score or 0))
    try:
        limit = max(1, int(params.get("page", 1))) * PAGE_SIZE
    except ValueError:
        limit = PAGE_SIZE

    def choices(labels):
        for key, label in labels.items():
            yield {
                "key": key,
                "label": label,
                "count": counts[key],
                "active": not selected if key == "all" else key in selected,
                "value": "" if key == "all" else ",".join(sorted(selected ^ {key})),
            }

    def languages(codes):
        return [(code, language_name(code)) for code in sorted(set(codes), key=language_name)]

    return {
        "total": len(books),
        "matched": len(matched),
        "rows": matched[:limit],
        "next_page": limit // PAGE_SIZE + 1 if len(matched) > limit else None,
        "slugs": "\n".join(b.source.slug for b in matched),
        "stages": list(choices(STAGES)),
        "gaps": list(choices(GAPS)),
        "queue": list(choices(library_queue.FILTERS)),
        "capacity": capacity,
        "estimates": library_queue.estimates(),
        "probes": list(choices(PROBES)),
        "show": ",".join(sorted(selected)),
        "q": query,
        "lang": lang,
        "shortlist": shortlist,
        "languages": languages(b.source.language for b in books),
        "translations": languages(e.language for b in books for e in b.translations),
        "translated": translated,
        "sort": sort,
    }
