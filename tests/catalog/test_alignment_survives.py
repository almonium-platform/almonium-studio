"""An alignment job whose text changes is replaced, and one that failed in passing goes again."""

from datetime import timedelta
from unittest.mock import patch

import pytest
from django.utils import timezone

from almonium_studio.alignment.alignment_overview import alignment_overview
from almonium_studio.alignment.offline_sentence_alignment import queue_alignment, run_alignment
from almonium_studio.alignment.parallel_status import pair_status
from almonium_studio.alignment.sentence_alignment_queue import (
    RESTARTS_AT_MOST,
    queue_for,
    restart_failed,
)
from almonium_studio.catalog.models import ContentBlock, PipelineRun
from almonium_studio.jobs.causes import left_behind
from tests.catalog.test_parallel_status import EMBED, fake_embed, spans, tree  # noqa: F401

pytestmark = pytest.mark.django_db


def write(edition, block_id, text, sentences=None):
    ContentBlock.objects.filter(edition=edition, block_id=block_id).update(
        text=text, sentences=spans(text) if sentences is None else sentences
    )


def fail(run, error, **summary):
    PipelineRun.objects.filter(pk=run.pk).update(
        status="failed",
        error=error,
        finished_at=timezone.now() - timedelta(hours=1),
        summary={**run.summary, **summary},
    )


def test_a_waiting_job_for_an_earlier_text_is_cancelled_and_replaced(tree):  # noqa: F811
    original, adapted, _ = tree
    (old,) = queue_for(adapted)
    write(adapted, "c1.p1", "Hullo! Again.")

    (new,) = queue_for(adapted)

    old.refresh_from_db()
    assert (old.status, old.summary["replaced_by"]) == ("cancelled", str(new.pk))
    assert (new.pk != old.pk, new.status) == (True, "queued")
    # the old message arrives and does nothing; the new job links the new text
    with patch(EMBED, side_effect=fake_embed) as embed:
        run_alignment(old.pk)
        assert not embed.called
        run_alignment(new.pk)
    assert pair_status(original, adapted)["state"] == "current"
    assert alignment_overview()["done"] == 1
    assert alignment_overview()["failed"] == 0


def test_a_running_job_stops_at_its_next_paragraph_and_its_work_is_kept(tree):  # noqa: F811
    original, adapted, _ = tree
    (old,) = queue_for(adapted)
    replaced = []

    from almonium_studio.alignment import offline_sentence_alignment as offline

    correspond = offline.correspond

    def edited_meanwhile(primary, secondary, **kwargs):
        if not replaced:
            write(adapted, "c1.p2", "Night! Comes.")
            replaced.extend(queue_for(adapted))
        return correspond(primary, secondary, **kwargs)

    with (
        patch(EMBED, side_effect=fake_embed),
        patch.object(offline, "correspond", side_effect=edited_meanwhile) as matched,
    ):
        run_alignment(old.pk)
        assert matched.call_count == 1  # the second paragraph was not begun
        old.refresh_from_db()
        assert old.status == "cancelled"
        run_alignment(replaced[0].pk)
        # the first paragraph came from what the cancelled job had written
        assert matched.call_count == 2
    assert pair_status(original, adapted)["state"] == "current"


def test_nothing_is_queued_while_a_paragraph_waits_for_its_sentences(tree):  # noqa: F811
    _, adapted, _ = tree
    write(adapted, "c1.p1", "Hullo! Again.", sentences=[])
    assert queue_for(adapted) == []
    write(adapted, "c1.p1", "Hullo! Again.")
    assert len(queue_for(adapted)) == 1


def test_a_text_that_comes_back_opens_its_first_job_again(tree):  # noqa: F811
    _, adapted, _ = tree
    (first,) = queue_for(adapted)
    write(adapted, "c1.p1", "Hullo! Again.")
    (second,) = queue_for(adapted)
    write(adapted, "c1.p1", "Hello! Again.")

    (third,) = queue_for(adapted)

    second.refresh_from_db()
    assert (third.pk, third.status, second.status) == (first.pk, "queued", "cancelled")
    assert "replaced_by" not in third.summary
    overview = alignment_overview()
    assert (overview["queued"], overview["failed"]) == (1, 0)


def test_the_pass_queues_the_new_text_of_a_failed_or_unreplaced_job(tree):  # noqa: F811
    original, adapted, ukrainian = tree
    failed = queue_alignment(original.pk, adapted.pk)
    fail(failed, "Text or sentence boundaries changed; queue a new alignment")
    stopped = queue_alignment(original.pk, ukrainian.pk)
    write(original, "c1.p1", "Hallo. Again.")
    run_alignment(stopped.pk)
    PipelineRun.objects.filter(pk=stopped.pk).update(
        finished_at=timezone.now() - timedelta(hours=1)
    )

    queued = restart_failed()

    assert {run.status for run in queued} == {"queued"}
    assert not {failed.pk, stopped.pk} & {run.pk for run in queued}
    assert len(queued) == 2
    assert restart_failed() == []


def test_a_passing_failure_goes_again_a_few_times_and_a_fault_does_not(tree):  # noqa: F811
    original, adapted, ukrainian = tree
    lost = queue_alignment(original.pk, adapted.pk)
    fault = queue_alignment(original.pk, ukrainian.pk)
    fail(fault, "Sentence correspondence does not cover both sides", may_pass=False)
    fail(lost, left_behind("5 minutes"))
    for _ in range(RESTARTS_AT_MOST):
        assert [run.pk for run in restart_failed()] == [lost.pk]
        lost.refresh_from_db()
        assert lost.status == "queued"
        fail(lost, left_behind("5 minutes"))
    assert restart_failed() == []
    assert alignment_overview()["failed"] == 2


def test_a_failure_says_whether_it_may_pass(tree):  # noqa: F811
    original, adapted, _ = tree
    run = queue_alignment(original.pk, adapted.pk)
    with patch(EMBED, side_effect=OSError("away")), pytest.raises(OSError):
        run_alignment(run.pk)
    run.refresh_from_db()
    assert (run.status, run.summary["may_pass"]) == ("failed", True)
