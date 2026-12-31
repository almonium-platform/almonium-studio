"""A new book is laid beside other copies of it, where there are any."""

import io
import json
from datetime import timedelta
from urllib.error import URLError

import pytest
from django.core.management import CommandError, call_command
from django.utils import timezone

from almonium_studio.catalog.content_hashes import _edition_content_hash
from almonium_studio.catalog.models import (
    Chapter,
    ContentBlock,
    Edition,
    PipelineRun,
    WaitingJob,
    Work,
)
from almonium_studio.sources import cross_check
from almonium_studio.sources.tasks import cross_check_text
from almonium_studio.sources.text_cleanup import busy
from tests.catalog.test_text_compare import BROKEN, LOST, OURS, THEIRS, WHOLE, _book, _text

pytestmark = pytest.mark.django_db

SECOND = "Nobody in the village had ever seen the sea before."
GUTENBERG = {
    "kind": "GUTENBERG",
    "language": "en",
    "translation": False,
    "pageUrl": "https://www.gutenberg.org/ebooks/1",
    "downloadUrl": "https://www.gutenberg.org/ebooks/1.epub3.images",
}
WIKISOURCE = {
    **GUTENBERG,
    "kind": "WIKISOURCE",
    "pageUrl": "https://en.wikisource.org/wiki/The_Road",
    "downloadUrl": "https://ws-export.wmcloud.org/?lang=en&page=The_Road&format=epub-3",
}


def _edition(work, slug, lines, **fields):
    edition = Edition.objects.create(
        work=work,
        slug=slug,
        title="The Road",
        author="A. Smith",
        language="en",
        status=Edition.Status.READY,
        **fields,
    )
    chapter = Chapter.objects.create(edition=edition, sequence=1, title="I")
    for place, (block_id, text) in enumerate(_book(*lines), 1):
        ContentBlock.objects.create(
            edition=edition,
            chapter=chapter,
            block_id=block_id,
            sequence=place,
            block_type="paragraph",
            text=text,
            sentences=[{"id": f"{block_id}.s1", "start": 0, "end": len(text)}],
        )
    return edition


@pytest.fixture
def source(settings, monkeypatch):
    settings.AI_PLANS = "claude-code,codex"
    settings.CROSS_CHECK_SEATS = "claude-code:claude-opus-5-6,codex:gpt-6.2-sol:medium"
    monkeypatch.setenv("ALMONIUM_API_URL", "https://api.example.test/v1")
    monkeypatch.setattr("almonium_studio.sources.tasks.cross_check_text.delay", lambda run: None)
    work = Work.objects.create(slug="road", title="The Road", author="A. Smith")
    return _edition(work, "road-en-original", [OURS, SECOND])


def _library(monkeypatch, listed, texts):
    """What the catalogue lists, and what each copy holds."""

    class Verdict:
        catalog_work_id = "7"

    monkeypatch.setattr(
        "almonium_studio.publishing.publication.check_rights", lambda edition: Verdict
    )
    monkeypatch.setattr(
        cross_check, "urlopen", lambda url, timeout: io.BytesIO(json.dumps(listed).encode())
    )

    def read(copy, language):
        text = texts[copy["page"]]
        if isinstance(text, Exception):
            raise text
        return text

    monkeypatch.setattr(cross_check, "_read", read)


def _models(monkeypatch, **said):
    """Each model's verdict of every place, by the plan it runs on."""

    asked = []

    def ask(request, *, pipeline_run=None):
        asked.append(request)
        verdict, read = said[request["seat"].split(":")[0].replace("-", "_")]
        if verdict == "held":
            return {"status": "held"}
        numbers = [int(line.split(".")[0]) for line in request["input"].splitlines() if "⟦" in line]
        rows = [
            {"id": n, "verdict": verdict, "read": read, "why": "No such word."} for n in numbers
        ]
        return {"status": "completed", "text": json.dumps({"verdicts": rows})}

    monkeypatch.setattr("almonium_studio.spending.outside_calls.ask", ask)
    return asked


def _run(source):
    run = cross_check.queue_check(source)
    cross_check_text(str(run.pk))
    run.refresh_from_db()
    return run


MISPRINT, VARIANT = ("misprint", "wood"), ("variant", "bols")


def test_a_misprint_both_models_see_is_corrected_in_a_fresh_book(source, monkeypatch):
    _library(monkeypatch, [GUTENBERG], {GUTENBERG["pageUrl"]: _text(THEIRS, SECOND)})
    asked = _models(monkeypatch, claude_code=MISPRINT, codex=MISPRINT)

    run = _run(source)

    assert source.blocks.get(block_id="c1.p13").text == THEIRS
    assert "chairs of ⟦bols⟧ and waited" in asked[0]["input"]
    assert run.status == PipelineRun.Status.SUCCEEDED
    assert run.summary["checked"] and run.summary["corrected"] == 1
    assert run.input_hash == _edition_content_hash(source)
    assert cross_check.latest(source) == run


@pytest.mark.parametrize(
    "said",
    [
        {"claude_code": MISPRINT, "codex": VARIANT},
        # a wording no copy has does not go in, whoever proposes it
        {"claude_code": ("misprint", "oak"), "codex": ("misprint", "oak")},
    ],
)
def test_one_other_edition_needs_both_models_and_its_own_wording(source, monkeypatch, said):
    _library(monkeypatch, [GUTENBERG], {GUTENBERG["pageUrl"]: _text(THEIRS, SECOND)})
    _models(monkeypatch, **said)

    run = _run(source)

    assert source.blocks.get(block_id="c1.p13").text == OURS
    assert [row["correct"] for row in run.summary["findings"]] == [False]


def test_two_editions_that_agree_need_one_model(source, monkeypatch):
    first = _text(THEIRS, SECOND).replace("bridge number oak", "path number oak")
    second = _text(THEIRS, SECOND).replace("house pine", "barn pine")
    other = second.replace("house fir", "barn fir")
    _library(
        monkeypatch,
        [GUTENBERG, WIKISOURCE],
        {
            GUTENBERG["pageUrl"]: first.replace("bridge number elder", "path number elder"),
            WIKISOURCE["pageUrl"]: other,
        },
    )
    _models(monkeypatch, claude_code=MISPRINT, codex=VARIANT)

    run = _run(source)

    assert [copy["edition"] for copy in run.summary["copies"]] == [1, 2]
    assert source.blocks.get(block_id="c1.p13").text == THEIRS


@pytest.mark.parametrize(
    "listed, texts",
    [
        ([], {}),
        ([{**GUTENBERG, "translation": True}, {**GUTENBERG, "language": "de"}], {}),
        ([{**GUTENBERG, "kind": "ELTEC"}], {}),
        ([GUTENBERG], {GUTENBERG["pageUrl"]: RuntimeError("The library is down.")}),
        ([GUTENBERG], {GUTENBERG["pageUrl"]: _text(OURS, SECOND)}),
    ],
    ids=[
        "none",
        "not the original",
        "not a library it fetches from",
        "cannot be had",
        "our own edition",
    ],
)
def test_a_book_without_another_edition_goes_on_as_it_is(source, monkeypatch, listed, texts):
    _library(monkeypatch, listed, texts)
    asked = _models(monkeypatch)

    run = _run(source)

    assert run.status == PipelineRun.Status.SUCCEEDED
    assert not run.summary["checked"] and not asked
    assert not cross_check.open_question(source)


def test_a_catalogue_that_does_not_answer_stops_nothing(source, monkeypatch):
    _library(monkeypatch, [], {})

    def down(url, timeout):
        raise URLError("down")

    monkeypatch.setattr(cross_check, "urlopen", down)

    assert _run(source).status == PipelineRun.Status.SUCCEEDED


def test_a_finished_book_is_only_reported_until_someone_applies_it(source, monkeypatch, capsys):
    _edition(
        source.work,
        "road-en-b1",
        [OURS, SECOND],
        edition_type=Edition.EditionType.ADAPTATION,
        source_edition=source,
    )
    german = _edition(
        source.work,
        "road-de",
        ["Er setzte sich auf einen der Stühle aus Holz und wartete.", "Niemand kannte das Meer."],
        edition_type=Edition.EditionType.MACHINE_TRANSLATION,
        source_edition=source,
    )
    Edition.objects.filter(pk=german.pk).update(language="de")
    _library(monkeypatch, [GUTENBERG], {GUTENBERG["pageUrl"]: _text(THEIRS, SECOND)})
    _models(monkeypatch, claude_code=MISPRINT, codex=MISPRINT)
    _run(source)
    assert source.blocks.get(block_id="c1.p13").text == OURS

    call_command("cross_check", source.slug)
    assert "+ c1.p13" in capsys.readouterr().out
    assert source.blocks.get(block_id="c1.p13").text == OURS

    call_command("cross_check", source.slug, "--apply")
    out = capsys.readouterr().out
    assert "corrected: 1" in out and "in its levels: 1" in out
    assert source.blocks.get(block_id="c1.p13").text == THEIRS
    # the level kept the sentence and the misprint with it; a translation is only named
    assert Edition.objects.get(slug="road-en-b1").blocks.get(block_id="c1.p13").text == THEIRS
    assert "read the same places in road-de" in out


def test_a_line_the_file_lost_is_put_back_and_one_the_models_let_stand_is_listed(
    source, monkeypatch, capsys
):
    source.blocks.filter(block_id="c1.p13").update(text=BROKEN)
    _library(monkeypatch, [GUTENBERG], {GUTENBERG["pageUrl"]: _text(WHOLE, SECOND)})
    _models(monkeypatch, claude_code=("variant", ""), codex=("variant", ""))
    run = cross_check.queue_check(source, report=True)
    cross_check_text(str(run.pk))
    run.refresh_from_db()

    # nothing is corrected, and the stretch is still there to be read
    assert not run.summary["findings"]
    assert [(row["theirs"], row["verdicts"]) for row in run.summary["longer"]] == [
        (LOST, ["variant", "variant"])
    ]
    call_command("cross_check", source.slug)
    assert (
        "~ c1.p13 He sat down in one of the chairs of wood, ⟦⟧and waited" in capsys.readouterr().out
    )

    _models(monkeypatch, claude_code=("misprint", f"{LOST},"), codex=("misprint", f"{LOST},"))
    _run(source)

    assert source.blocks.get(block_id="c1.p13").text == WHOLE


def test_a_stretch_both_models_call_lost_goes_in_as_the_copy_prints_it(source, monkeypatch):
    source.blocks.filter(block_id="c1.p13").update(text=BROKEN)
    _library(monkeypatch, [GUTENBERG], {GUTENBERG["pageUrl"]: _text(WHOLE, SECOND)})
    asked = _models(monkeypatch, claude_code=("lost", ""), codex=("lost", ""))

    run = _run(source)

    # asked whether the words are lost, not whether ours is a misprint, and with its comma
    assert "has a stretch of" in asked[0]["instructions"]
    assert "1. (paragraph) " in asked[0]["input"]
    assert source.blocks.get(block_id="c1.p13").text == WHOLE
    assert run.summary["corrected"] == 1
    assert run.summary["longer"][0]["verdicts"] == ["lost", "lost"]


@pytest.mark.parametrize(
    ("ours", "theirs"),
    [
        # speech: the marks open and close around words we have
        (
            "He sat down and waited for his supper.",
            "He sat down “in the best chair my father ever made,” he said, and waited for his "
            "supper.",
        ),
        # a line at the head of a paragraph may be another paragraph's, or a caption
        (
            "And waited for his supper in the kitchen.",
            "He sat down in the chair his father had made. And waited for his supper in the "
            "kitchen.",
        ),
    ],
)
def test_lost_speech_and_a_line_at_the_head_of_a_paragraph_are_listed(
    source, monkeypatch, ours, theirs
):
    source.blocks.filter(block_id="c1.p13").update(text=ours)
    _library(monkeypatch, [GUTENBERG], {GUTENBERG["pageUrl"]: _text(theirs, SECOND)})
    _models(monkeypatch, claude_code=("lost", ""), codex=("lost", ""))

    run = _run(source)

    assert source.blocks.get(block_id="c1.p13").text == ours
    assert [row["correct"] for row in run.summary["findings"]] == [False]


def test_a_heading_of_the_copy_is_not_put_into_the_paragraph_under_it(source, monkeypatch):
    ours = "Bols were set on the table and he waited for his supper."
    source.blocks.filter(block_id="c1.p13").update(text=ours)
    theirs = "Chapter the Tenth\n" + ours.replace("Bols", "Bowls")
    _library(monkeypatch, [GUTENBERG], {GUTENBERG["pageUrl"]: _text(theirs, SECOND)})
    said = ("misprint", "Chapter the Tenth\n\nBowls")
    _models(monkeypatch, claude_code=said, codex=said)

    run = _run(source)

    assert [(row["models"], row["correct"]) for row in run.summary["findings"]] == [(2, False)]
    assert source.blocks.get(block_id="c1.p13").text == ours


@pytest.mark.parametrize("why", ["on the shelf", "asked for by hand"])
def test_a_book_on_the_shelf_or_asked_for_by_hand_is_not_changed(source, monkeypatch, why):
    _library(monkeypatch, [GUTENBERG], {GUTENBERG["pageUrl"]: _text(THEIRS, SECOND)})
    _models(monkeypatch, claude_code=MISPRINT, codex=MISPRINT)
    if why == "on the shelf":
        long_ago = timezone.now() - timedelta(days=9)
        Edition.objects.filter(pk=source.pk).update(created_at=long_ago, published_at=long_ago)
        source.refresh_from_db()
        run = _run(source)
    else:
        call_command("cross_check", source.slug, "--queue")
        run = cross_check.latest(source)
        cross_check_text(str(run.pk))
        run.refresh_from_db()

    assert run.status == PipelineRun.Status.SUCCEEDED
    assert [row["correct"] for row in run.summary["findings"]] == [True]
    assert source.blocks.get(block_id="c1.p13").text == OURS


@pytest.mark.parametrize(
    ("word", "text"),
    [("had", "He had sat down"), ("re-", "He re-sat down"), ("l'", "He l'sat down")],
)
def test_a_word_put_in_is_put_in_once(source, word, text):
    row = {"block": "c1.p13", "start": 3, "ours": "", "read": word, "before": "He "}
    row |= {"after": "sat down", "correct": True}
    run = PipelineRun.objects.create(
        edition=source,
        stage=PipelineRun.Stage.CROSS_CHECK,
        idempotency_key="x",
        processor_version=cross_check.VERSION,
        input_hash=_edition_content_hash(source),
        summary={"findings": [row]},
    )

    assert [cross_check.apply(run, but=run) for _ in range(2)] == [1, 0]
    assert source.blocks.get(block_id="c1.p13").text.startswith(text)


def test_a_plan_that_is_used_up_is_asked_again_later(source, monkeypatch):
    _library(monkeypatch, [GUTENBERG], {GUTENBERG["pageUrl"]: _text(THEIRS, SECOND)})
    _models(monkeypatch, claude_code=MISPRINT, codex=("held", ""))

    run = _run(source)

    assert run.status == PipelineRun.Status.QUEUED
    assert WaitingJob.objects.exists()
    assert source.blocks.get(block_id="c1.p13").text == OURS


def test_a_production_waits_for_it_and_goes_on_without_it(source, settings, monkeypatch):
    from almonium_studio.productions import production

    settings.SOURCE_CHECK_SEAT = ""
    monkeypatch.setattr(
        "almonium_studio.difficulty.chapter_analysis.queue_analysis", lambda edition: None
    )
    run, state = PipelineRun(edition=source), {"starts": {}}
    assert "beside other copies" in production._source(run, state, "B1")[1]

    check = cross_check.latest(source)
    check.status = PipelineRun.Status.FAILED
    check.save()
    assert "beside other copies" not in production._source(run, state, "B1")[-1]


def test_a_private_upload_a_level_and_a_studio_without_both_plans_are_not_checked(source, settings):
    assert cross_check.applies(source)
    settings.AI_PLANS = "claude-code"
    assert not cross_check.applies(source)
    settings.AI_PLANS = "claude-code,codex"
    source.work.visibility = Work.Visibility.PRIVATE
    assert not cross_check.applies(source)


def test_the_two_checks_of_a_text_do_not_wait_for_each_other(source):
    def queued(stage):
        return PipelineRun.objects.create(
            edition=source,
            stage=stage,
            idempotency_key=stage,
            processor_version="v",
            input_hash="x",
        )

    first = queued(PipelineRun.Stage.SOURCE_CHECK)
    second = queued(PipelineRun.Stage.CROSS_CHECK)

    assert not busy(source.work_id, but=first)
    assert busy(source.work_id, but=second)
    PipelineRun.objects.filter(pk=second.pk).update(status=PipelineRun.Status.RUNNING)
    assert busy(source.work_id, but=first)
    third = queued(PipelineRun.Stage.DOUBTS)
    assert busy(source.work_id, own=third)
    PipelineRun.objects.filter(pk=first.pk).update(status=PipelineRun.Status.SUCCEEDED)
    assert not busy(source.work_id, but=second)
    PipelineRun.objects.filter(pk=third.pk).update(status=PipelineRun.Status.RUNNING)
    assert busy(source.work_id, but=second)


def test_a_book_another_job_takes_up_meanwhile_is_corrected_later(source, monkeypatch):
    """The two models were asked and paid when the correction met another job of the book."""

    _library(monkeypatch, [GUTENBERG], {GUTENBERG["pageUrl"]: _text(THEIRS, SECOND)})
    _models(monkeypatch, claude_code=MISPRINT, codex=MISPRINT)
    begun = []
    verdicts = cross_check._verdicts

    def meanwhile(run, places):
        begun.append(
            PipelineRun.objects.create(
                edition=source,
                stage=PipelineRun.Stage.LEXICAL,
                processor_version="lexical",
                idempotency_key="meanwhile",
                status=PipelineRun.Status.RUNNING,
            )
        )
        return verdicts(run, places)

    monkeypatch.setattr(cross_check, "_verdicts", meanwhile)
    run = _run(source)

    assert run.status == PipelineRun.Status.QUEUED and not run.error
    assert WaitingJob.objects.filter(arguments=[str(run.pk)]).exists()
    assert source.blocks.get(block_id="c1.p13").text != THEIRS

    begun[0].delete()
    monkeypatch.setattr(cross_check, "_verdicts", verdicts)
    cross_check_text(str(run.pk))

    run.refresh_from_db()
    assert run.status == PipelineRun.Status.SUCCEEDED and run.summary["corrected"] == 1
    assert source.blocks.get(block_id="c1.p13").text == THEIRS


def test_a_copy_somebody_found_is_compared_though_the_catalogue_names_none(source, monkeypatch):
    page = "https://en.wikisource.org/wiki/The_Road_(1901)"
    call_command("other_copy", source.slug, page, "--note", "the 1901 edition")
    copy = source.work.other_copies.get()
    assert copy.kind == "wikisource"
    assert copy.download_url == (
        "https://ws-export.wmcloud.org/?lang=en&page=The_Road_%281901%29&format=epub-3"
    )
    _library(monkeypatch, [], {page: _text(THEIRS, SECOND)})
    _models(monkeypatch, claude_code=MISPRINT, codex=MISPRINT)

    run = _run(source)

    assert source.blocks.get(block_id="c1.p13").text == THEIRS
    assert [row["page"] for row in run.summary["copies"]] == [page]


@pytest.mark.parametrize(
    ("page", "kind", "download"),
    [
        (
            "https://wikisource.org/wiki/Professor_Unrat",
            "wikisource",
            "https://ws-export.wmcloud.org/?lang=mul&page=Professor_Unrat&format=epub-3",
        ),
        (
            "https://www.gutenberg.org/ebooks/22367",
            "gutenberg",
            "https://www.gutenberg.org/ebooks/22367.epub3.images",
        ),
        (
            "https://github.com/COST-ELTeC/ELTeC-deu/blob/master/level1/DEU007.xml",
            "eltec",
            "https://raw.githubusercontent.com/COST-ELTeC/ELTeC-deu/master/level1/DEU007.xml",
        ),
        (
            "https://www.ukrlib.com.ua/books/printit.php?tid=907",
            "ukrlib",
            "https://www.ukrlib.com.ua/books/getfile.php?tid=907&type=2",
        ),
        (
            "https://standardebooks.org/ebooks/jane-austen/persuasion",
            "standard_ebooks",
            "https://standardebooks.org/ebooks/jane-austen/persuasion/downloads/"
            "jane-austen_persuasion.epub?source=download",
        ),
        ("https://ilibrary.ru/text/96/index.html", "ilibrary", None),
    ],
)
def test_a_found_copy_is_fetched_from_where_its_library_keeps_the_text(
    source, page, kind, download
):
    call_command("other_copy", source.slug, page)

    copy = source.work.other_copies.get()
    assert (copy.kind, copy.download_url) == (kind, download or page)


def test_a_page_of_no_library_the_studio_reads_is_refused(source):
    with pytest.raises(CommandError):
        call_command("other_copy", source.slug, "https://example.org/the-road.txt")
    assert not source.work.other_copies.exists()


def test_a_found_copy_kept_on_several_pages_is_one_copy(source):
    first = "https://ru.wikisource.org/wiki/Road/1"
    call_command("other_copy", source.slug, first, "https://ru.wikisource.org/wiki/Road/2")

    copy = source.work.other_copies.get()
    assert copy.page_url == first
    assert copy.further == ["https://ws-export.wmcloud.org/?lang=ru&page=Road%2F2&format=epub-3"]


def test_the_pages_of_one_copy_are_fetched_as_pieces_and_a_whole_book_is_not(
    source, monkeypatch, tmp_path
):
    asked = []

    def download(url, kind, piece=False):
        asked.append((url, piece))
        raise RuntimeError("stop here")

    monkeypatch.setattr("almonium_studio.sources.source_download.download", download)
    for copy in ({"url": "a", "kind": "wikisource", "further": ["b"]}, {"url": "c", "kind": "x"}):
        with pytest.raises(RuntimeError):
            cross_check._read(copy, "en")
    assert asked == [("a", True), ("c", False)]


def test_a_copy_of_any_other_site_is_kept_as_its_words_and_never_fetched(
    source, monkeypatch, tmp_path
):
    page = "https://bd.camara.leg.br/bd/handle/bdcamara/1234"
    words = tmp_path / "copy.txt"
    words.write_text("too short", encoding="utf-8")
    with pytest.raises(CommandError, match="not a book"):
        call_command("other_copy", source.slug, page, "--text", str(words))
    text = "\n".join([_text(THEIRS, SECOND)] * 40)
    words.write_text(text, encoding="utf-8")

    call_command("other_copy", source.slug, page, "--text", str(words), "--note", "1881")
    call_command("other_copy", source.slug, page, "--text", str(words))  # once more: one copy

    copy = source.work.other_copies.get()
    assert (copy.kind, copy.download_url, copy.text) == ("text", "", text)
    reader = cross_check._read
    _library(monkeypatch, [], {})
    monkeypatch.setattr(
        "almonium_studio.sources.source_download.download",
        lambda url, kind: pytest.fail("a kept copy is not fetched"),
    )
    (known,) = cross_check.copies_known(source)
    assert known["page"] == page and reader(known, "en") == text


def _row(text, ours, read):
    start = text.index(ours) if ours else text.index("and waited")
    end = start + len(ours)
    return {
        "block": "c1.p13",
        "start": start,
        "ours": ours,
        "read": read,
        "before": text[max(0, start - 60) : start],
        "after": text[end : end + 40],
        "correct": True,
    }


def test_a_lost_stretch_is_not_put_into_a_level_and_a_lost_word_is():
    level = "He sat down in one of the chairs of wood and waited for his supper."
    stretch = _row(level, "", "that his father had made before the war,")
    word = _row(level, "", "then")

    # the level may say the stretch already, in its own words: it is left to a reader
    assert cross_check._level_edit(level, stretch) is None
    edit = cross_check._level_edit(level, word)
    assert level[: edit.start] + edit.new + level[edit.end :] == level.replace(
        "and waited", "then and waited"
    )


def test_a_place_the_original_no_longer_has_is_not_corrected_in_its_levels(source):
    level = _edition(
        source.work,
        "road-en-b1",
        [OURS, SECOND],
        edition_type=Edition.EditionType.ADAPTATION,
        source_edition=source,
    )
    finding = _row(OURS, "bols", "wood")
    # the original was mended since the comparison, by hand, and its levels with it
    source.blocks.filter(block_id="c1.p13").update(text=THEIRS)

    assert cross_check.correct(source, [finding]) == (0, 0)
    assert level.blocks.get(block_id="c1.p13").text == OURS


def _doubled(text, word):
    start = text.index(word)
    end = start + len(word)
    return {
        "block": "c1.p13",
        "start": start,
        "ours": word,
        "read": "",
        "before": text[max(0, start - 60) : start],
        "after": text[end : end + 40],
        "correct": True,
    }


def test_a_doubled_word_before_a_mark_is_left_to_a_reader(source):
    text = "There was no doubting; doubting; the whole town knew it."
    source.blocks.filter(block_id="c1.p13").update(text=text)
    row = _doubled(text, "doubting")

    # taking the word out alone would leave "no ; doubting"
    assert cross_check.edits(source, [row]) == {}
    assert cross_check._level_edit(text, row) is None

    plain = "He went down to to the sea that evening."
    source.blocks.filter(block_id="c1.p13").update(text=plain)
    ((gone,),) = cross_check.edits(source, [_doubled(plain, "to")]).values()
    assert plain[: gone.start] + plain[gone.end :] == "He went down to the sea that evening."


def _reads(text, ours, read, block="c1.p13"):
    start = text.index(ours)
    end = start + len(ours)
    return {
        "block": block,
        "start": start,
        "ours": ours,
        "read": read,
        "before": text[max(0, start - 60) : start],
        "after": text[end : end + 40],
        "correct": True,
    }


def test_a_place_two_copies_read_two_ways_is_left_and_the_rest_is_corrected(source):
    """Robinson Crusoe, 31 December 2026: one copy lacked "of that" where another read "that"
    as "them"; the two edits met and no correction of the book was made."""

    text = "I took the best of that I could find, and went abord the ship again."
    source.blocks.filter(block_id="c1.p13").update(text=text)
    rows = [
        _reads(text, "of that ", ""),
        _reads(text, "that", "them"),
        _reads(text, "abord", "aboard"),
        # the same correction found in a second copy
        _reads(text, "abord", "aboard"),
    ]

    ((made,),) = cross_check.edits(source, rows).values()
    assert text[made.start : made.end] == "abord" and made.new == "aboard"
    assert cross_check.correct(source, rows) == (1, 0)
    assert source.blocks.get(block_id="c1.p13").text == text.replace("abord", "aboard")


def test_when_first_reader_is_held_the_second_still_reads_without_changing_the_book(
    source, monkeypatch
):
    _library(monkeypatch, [GUTENBERG], {GUTENBERG["pageUrl"]: _text(THEIRS, SECOND)})
    asked = _models(monkeypatch, claude_code=("held", ""), codex=MISPRINT)
    run = _run(source)
    assert run.status == PipelineRun.Status.QUEUED
    assert len(asked) == 2 and asked[-1]["seat"].startswith("codex:")
    assert source.blocks.get(block_id="c1.p13").text == OURS


def test_two_held_source_readers_wake_when_either_returns(source, monkeypatch):
    _library(monkeypatch, [GUTENBERG], {GUTENBERG["pageUrl"]: _text(THEIRS, SECOND)})
    _models(monkeypatch, claude_code=("held", ""), codex=("held", ""))
    monkeypatch.setattr("almonium_studio.spending.plan_health.is_open", lambda plan: False)
    run = _run(source)
    wait = WaitingJob.objects.get(task=cross_check_text.name, arguments=[str(run.pk)])
    assert {p.split(":")[0] for p in wait.plan.split("|")} == {"codex", "claude-code"}
    assert source.blocks.get(block_id="c1.p13").text == OURS
