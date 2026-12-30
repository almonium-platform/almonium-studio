import uuid

import pytest
from django.urls import reverse
from django.utils import timezone

from almonium_studio.catalog import library
from almonium_studio.catalog.models import (
    BookPause,
    Chapter,
    Edition,
    EditionArtifact,
    PipelineRun,
    SourceDownload,
    Work,
)
from almonium_studio.levels.adaptation_floor import PROBE_VERSION
from almonium_studio.levels.book_adaptation import VERSION

pytestmark = pytest.mark.django_db


def edition(title, kind="original", lang="fr", **options):
    work, _ = Work.objects.get_or_create(
        slug=title, defaults=dict(title=title, author="Writer", original_language=lang)
    )
    options.setdefault("word_count", 1000)
    options.setdefault("status", "published")
    return Edition.objects.create(
        work=work,
        title=title,
        author=work.author,
        language=lang,
        edition_type=kind,
        slug=title if kind == "original" else str(uuid.uuid4()),
        **options,
    )


def run(book, stage, status="succeeded", version="", **summary):
    PipelineRun.objects.create(
        edition=book,
        stage=stage,
        processor_version=version,
        status=status,
        summary=summary,
        idempotency_key=str(uuid.uuid4()),
    )


def matches(show, **params):
    return library.overview({"show": show, **params})["slugs"].splitlines()


def test_dry_import_can_have_offline_word_counts_but_stops_being_dry_after_analysis():
    book = edition("A")
    SourceDownload.objects.create(edition=book, external_id=uuid.uuid4(), shelf_only=True)
    run(book, "chapter_analysis", status="failed")
    EditionArtifact.objects.create(edition=book, kind="word_counts", payload={})
    run(edition("B"), "lexical", status="cancelled")
    assert matches("dry,vocabulary,no-chapters") == ["A"]
    assert matches("no-vocabulary") == ["B"]
    run(book, "chapter_analysis")
    assert matches("dry") == []
    assert matches("chapters,vocabulary") == ["A"]


def test_written_samples_have_their_own_target_and_never_establish_a_floor(admin_client):
    edition("A")
    sample = edition("A", "adaptation", sample=True, status="review")
    run(sample, "adapt", version=VERSION, target_level="B2")
    run(sample, "adapt", version=VERSION)  # Later maintenance has no generation target.
    edition("A", "adaptation", sample=True, cefr_level="B1")
    edition("B")
    edition("B", "adaptation", sample=True, status="queued", word_count=0)
    edition("B", "adaptation", sample=True, hold_reason="replaced")
    edition("B", "adaptation", literary_register=Edition.LiteraryRegister.LIGHTLY_MODERNISED)
    assert matches("sample") == ["A"]
    assert matches("full") == matches("lower") == []
    page = admin_client.get(reverse("catalog:library"), {"show": "sample"})
    assert "One chapter adapted" in page.content.decode()
    assert reverse("catalog:edition-detail", args=[sample.pk]) in page.content.decode()
    assert "○ B2" in page.content.decode()


def test_probes_keep_verdict_after_reaching_level_and_distinguish_broken_calls():
    first = edition("A")
    first.work.adaptation_evidence = {"levels": {"B2": {"state": "reached"}}}
    first.work.save()
    run(first, "adapt", version=PROBE_VERSION, target_level="B2", verdict="passed")
    edition("A", "adaptation", cefr_level="B2")
    second = edition("B", cefr_level="B2")
    run(second, "adapt", version=PROBE_VERSION, target_level="B1", verdict="failed")
    run(second, "adapt", version=PROBE_VERSION, target_level="B1", status="failed")
    run(
        edition("C", cefr_level="B2"),
        "adapt",
        version=PROBE_VERSION,
        target_level="B1",
        status="failed",
    )
    edition("D", cefr_level="B2")
    edition("E", cefr_level="C1")
    assert matches("no-B2") == ["E"]
    assert matches("lower") == ["A", "D"]
    assert matches("full,B2-passed,lower") == ["A"]
    assert matches("B1-failed") == ["B"]
    run(first, "adapt", version=PROBE_VERSION, target_level="B1", status="running")
    assert matches("lower") == ["D"]


def test_missing_english_counts_human_and_machine_text_and_skips_english_originals():
    for title in "ABCD":
        edition(title)
    edition("E", lang="en")
    edition("A", "human_translation", "en")
    edition("B", "machine_translation", "en", status="review")
    edition("C", "machine_translation", "en", status="failed", word_count=0)
    edition("C", "human_translation", "es")
    edition("D", "machine_translation", "en", withdrawal_requested_at=timezone.now())
    assert matches("no-en") == ["C", "D"]
    assert matches("no-en", translated="es") == ["C"]
    assert matches("translated", lang="fr") == ["A", "B", "C"]


def test_sense_gaps_only_for_published_originals_with_unresolved_chapters():
    for title, options in [
        ("A", {}),
        ("B", {"reader_supplements": {}}),
        ("C", {"status": "ready"}),
    ]:
        book = edition(title, **options)
        Chapter.objects.create(edition=book, sequence=1)
    assert matches("senses") == ["A"]
    book = Edition.objects.get(slug="A")
    EditionArtifact.objects.create(
        edition=book, chapter=book.chapters.get(), kind="book_senses", payload={}
    )
    assert matches("senses") == []


def test_shortlist_filters_and_copies_every_match_across_pages(
    monkeypatch, django_assert_num_queries
):
    monkeypatch.setattr(library, "PAGE_SIZE", 1)
    edition("A", word_count=400)
    edition("B", word_count=200)
    edition("C", word_count=300000)
    run(edition("D"), "chapter_analysis", status="running")
    edition("E")
    Work.objects.filter(slug="E").update(no_spending=True)
    BookPause.objects.create(edition=edition("F"))
    monkeypatch.setattr(library.library_queue.factory, "capacity", lambda **kw: {})
    # One query each for the receipts and current jobs, regardless of book count.
    with django_assert_num_queries(11):
        result = library.overview({"sort": "short", "shortlist": "1"})
    assert result["matched"] == 2
    assert result["slugs"] == "B\nA"
    assert len(result["rows"]) == 1
    assert result["next_page"] == 2
    assert matches("", q="writer", shortlist="1") == ["A", "B"]


def test_read_only_staff_page_excludes_private_owned_and_withdrawn_books(admin_client, client):
    url = reverse("catalog:library")
    assert client.get(url).status_code == 302
    assert admin_client.post(url).status_code == 405
    edition("withdrawn", withdrawal_requested_at=timezone.now())
    edition("private")
    edition("owned")
    Work.objects.filter(slug="private").update(visibility="private")
    Work.objects.filter(slug="owned").update(owner_id=uuid.uuid4())
    page = admin_client.get(url)
    assert "No books match" in page.content.decode()
    assert page.context["total"] == 0
    assert not PipelineRun.objects.exists()


def test_available_panel_and_parked_job_are_filterable_on_the_same_book(settings, admin_client):
    from almonium_studio.catalog.models import PlanMeterReading
    from almonium_studio.jobs import waiting
    from almonium_studio.levels.tasks import run_floor_probe

    settings.DIFFICULTY_JUDGES = "claude-code:opus,codex:sol"
    for plan, used in (("claude-code", 100), ("codex", 45)):
        PlanMeterReading.objects.create(provider=plan, account="home", week_percent=used)
    book = edition("A")
    run(book, "adapt", status="queued", version=PROBE_VERSION, target_level="B2")
    probe = book.pipeline_runs.get()
    waiting.later(run_floor_probe.name, [str(probe.pk)], plan="claude-code", seconds=60)
    run(book, "chapter_analysis", status="queued")
    run(edition("B"), "book_summary", status="queued")
    BookPause.objects.create(edition=edition("C"))
    assert matches("runnable,needs-claude-code") == ["A"]
    assert matches("needs-claude-code") == ["A", "B"]
    assert matches("needs-codex") == []
    assert matches("paused") == ["C"]
    page = admin_client.get(reverse("catalog:library"))
    assert "Probe B2 · waiting for Claude" in page.content.decode()
    assert "Chapter levels · can start on Codex" in page.content.decode()


def test_plan_estimate_counts_only_paid_public_subscription_answers():
    from decimal import Decimal

    from almonium_studio.ai.pricing import plan_week_usd
    from almonium_studio.catalog.library_queue import estimates
    from almonium_studio.catalog.models import AIRun, ModelConfiguration, PromptTemplate

    book = edition("A")
    model = ModelConfiguration.objects.create(
        name="writer", provider="codex", model="sol", purpose="level_adaptation"
    )
    prompt = PromptTemplate.objects.create(name="pilot", version=1, purpose="level_adaptation")
    for account, status in [("home", "succeeded"), ("key-1", "succeeded"), ("home", "failed")]:
        AIRun.objects.create(
            edition=book,
            model_configuration=model,
            prompt_template=prompt,
            plan_account=account,
            status=status,
            estimated_cost_usd=Decimal("0.10"),
        )
    [(label, provider, count, usd, points)] = list(estimates())
    assert provider == "Codex" and count == 1 and usd == 10
    assert round(points, 2) == round(1000 / plan_week_usd("codex", "home"), 2)
