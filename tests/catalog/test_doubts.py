"""A word of the original that the check of a level doubts is settled against another copy."""

# ruff: noqa: F811 (the book is the cross-check's fixture)

import json

import pytest
from django.core.management import call_command
from django.utils import timezone

from almonium_studio.catalog.models import (
    Edition,
    PipelineRun,
    QAWarning,
    TextQualityFinding,
)
from almonium_studio.sources import doubts
from almonium_studio.sources.tasks import settle_doubts
from tests.catalog.test_cross_check import (
    GUTENBERG,
    SECOND,
    _edition,
    _library,
    source,  # noqa: F401
)
from tests.catalog.test_text_compare import OURS, THEIRS, _text

pytestmark = pytest.mark.django_db

REMARK = (
    "The level repeats the source exactly, but 'bols' is not a word: probably a misprint for "
    "'bois' or 'wood' in the source text."
)


@pytest.fixture
def level(source, monkeypatch):
    monkeypatch.setattr("almonium_studio.sources.tasks.settle_doubts.delay", lambda run: None)
    return _edition(
        source.work,
        "road-en-b1",
        [OURS, SECOND],
        edition_type=Edition.EditionType.ADAPTATION,
        source_edition=source,
    )


def _remark(level, message=REMARK, block="c1.p13"):
    return TextQualityFinding.objects.create(
        edition=level,
        stable_block_id=block,
        input_hash="a" * 64,
        fingerprint=f"{TextQualityFinding.objects.count():064d}",
        code="fidelity_minor",
        confidence=0.6,
        message=message,
        evidence={"source_quote": "chairs of bols"},
    )


def _models(monkeypatch, **said):
    """Each model's word on every paragraph, by the plan it runs on."""

    asked = []

    def ask(request, *, pipeline_run=None):
        asked.append(request)
        verdict, ours, read = said[request["seat"].split(":")[0].replace("-", "_")]
        numbers = [
            int(line.split()[1]) for line in request["input"].splitlines() if "PARAGRAPH " in line
        ]
        rows = [
            {"id": n, "verdict": verdict, "ours": ours, "read": read, "why": "No such word."}
            for n in numbers
        ]
        return {"status": "completed", "text": json.dumps({"verdicts": rows})}

    monkeypatch.setattr("almonium_studio.spending.outside_calls.ask", ask)
    return asked


def _look(source, **options):
    run = doubts.queue(source, everything=True, **options)
    settle_doubts(str(run.pk))
    run.refresh_from_db()
    return run


MISPRINT, UNSURE, STANDS = ("misprint", "bols", "wood"), ("unsure", "", ""), ("variant", "", "")


def test_a_doubted_word_another_copy_bears_out_is_corrected_in_the_book(
    source,
    level,
    monkeypatch,
):
    _remark(level)
    _library(monkeypatch, [GUTENBERG], {GUTENBERG["pageUrl"]: _text(THEIRS, SECOND)})
    asked = _models(monkeypatch, claude_code=MISPRINT, codex=UNSURE)

    run = _look(source)

    assert source.blocks.get(block_id="c1.p13").text == THEIRS
    assert level.blocks.get(block_id="c1.p13").text == THEIRS
    assert run.summary["corrected"] == 1 and run.summary["corrected_in_levels"] == 1
    assert "probably a misprint" in asked[0]["input"]
    assert "ANOTHER COPY READS “wood” WHERE OURS HAS “bols”" in asked[0]["input"]
    # looked at once: the remark is not asked about again
    assert not doubts.remarks(source)
    assert not source.warnings.filter(code=doubts.NOTE_CODE).exists()


@pytest.mark.parametrize(
    ("copy", "said"),
    [
        (OURS, {"claude_code": MISPRINT, "codex": MISPRINT}),  # no copy reads the correction
        (THEIRS, {"claude_code": MISPRINT, "codex": STANDS}),  # one model lets it stand
        (THEIRS, {"claude_code": MISPRINT, "codex": ("misprint", "bols", "bois")}),
    ],
)
def test_a_doubt_that_is_not_borne_out_is_a_note_and_holds_nothing(
    source,
    level,
    monkeypatch,
    copy,
    said,
):
    _remark(level)
    _library(monkeypatch, [GUTENBERG], {GUTENBERG["pageUrl"]: _text(copy, SECOND)})
    _models(monkeypatch, **said)

    run = _look(source)

    assert source.blocks.get(block_id="c1.p13").text == OURS
    note = source.warnings.get(code=doubts.NOTE_CODE)
    assert note.severity == QAWarning.Severity.INFO and "“bols”" in note.message
    assert run.summary["noted"] == 1 and not run.summary["corrected"]
    assert not doubts.remarks(source)


def test_a_remark_both_models_dismiss_leaves_nothing(source, level, monkeypatch):
    _remark(level)
    _remark(level, "The adapted sentence drops the supper.", block="c1.p14")
    _library(monkeypatch, [GUTENBERG], {GUTENBERG["pageUrl"]: _text(THEIRS, SECOND)})
    asked = _models(monkeypatch, claude_code=STANDS, codex=UNSURE)

    run = _look(source)

    # a finding that does not speak of the original is nobody's question
    assert asked[0]["input"].count("PARAGRAPH") == 1
    assert source.blocks.get(block_id="c1.p13").text == OURS
    assert not source.warnings.filter(code=doubts.NOTE_CODE).exists()
    assert run.summary["paragraphs"] == [{"block": "c1.p13", "outcome": "stands"}]


def test_a_report_changes_nothing_and_leaves_the_remark(source, level, monkeypatch, capsys):
    _remark(level)
    _library(monkeypatch, [GUTENBERG], {GUTENBERG["pageUrl"]: _text(THEIRS, SECOND)})
    _models(monkeypatch, claude_code=MISPRINT, codex=MISPRINT)

    _look(source, report=True)

    assert source.blocks.get(block_id="c1.p13").text == OURS
    assert doubts.remarks(source)
    call_command("doubts", source.slug)
    assert "+ c1.p13 “bols” => “wood”" in capsys.readouterr().out


def test_the_pass_queues_a_book_with_a_new_remark_once(source, level, monkeypatch):
    _remark(level)

    assert doubts.queue_due() == [source.slug]
    assert doubts.queue_due() == []
    assert PipelineRun.objects.filter(stage=PipelineRun.Stage.DOUBTS).count() == 1


def test_a_look_that_went_quiet_is_sent_again(source, level, monkeypatch):
    sent = []
    monkeypatch.setattr("almonium_studio.jobs.outbox.enqueue", lambda task, run: sent.append(run))
    _remark(level)
    run = doubts.queue(source)
    assert doubts.send_quiet_again() == 0

    PipelineRun.objects.filter(pk=run.pk).update(updated_at=timezone.now() - 2 * doubts.QUIET)

    assert doubts.send_quiet_again() == 1
    assert sent == [str(run.pk), str(run.pk)]


def test_a_noted_doubt_is_looked_at_again_when_a_copy_was_found(source, level, monkeypatch):
    _remark(level)
    _library(monkeypatch, [GUTENBERG], {GUTENBERG["pageUrl"]: _text(OURS, SECOND)})
    _models(monkeypatch, claude_code=MISPRINT, codex=MISPRINT)
    _look(source)
    assert source.warnings.filter(code=doubts.NOTE_CODE).count() == 1
    assert not doubts.remarks(source)

    # no copy yet: a second look says the same thing once, not twice
    _look(source, again=True)
    assert source.warnings.filter(code=doubts.NOTE_CODE).count() == 1

    _library(monkeypatch, [GUTENBERG], {GUTENBERG["pageUrl"]: _text(THEIRS, SECOND)})
    run = _look(source, again=True)

    assert run.summary["corrected"] == 1
    assert source.blocks.get(block_id="c1.p13").text == THEIRS
    assert not source.warnings.filter(code=doubts.NOTE_CODE).exists()
    # settled: nothing is left to look at again
    assert not doubts.remarks(source, again=True)


def test_a_deferred_look_keeps_one_receipt_across_recovery_and_duplicate_messages(source, level):
    from celery.exceptions import Ignore

    from almonium_studio.catalog.models import JobDispatch, WaitingJob
    from almonium_studio.jobs.delivery import Delivery

    run = doubts.queue(source)
    PipelineRun.objects.filter(pk=run.pk).update(updated_at=timezone.now() - 2 * doubts.QUIET)
    assert JobDispatch.objects.exists()
    assert doubts.send_quiet_again() == 0
    JobDispatch.objects.all().delete()

    def receive(task_id):
        settle_doubts.push_request(id=task_id)
        try:
            return Delivery(settle_doubts, (str(run.pk),), {})
        finally:
            settle_doubts.pop_request()

    receive("one").defer(300, plan="claude-code")
    assert doubts.send_quiet_again() == 0
    with pytest.raises(Ignore):
        receive("two")
    assert WaitingJob.objects.get().plan == "claude-code"
