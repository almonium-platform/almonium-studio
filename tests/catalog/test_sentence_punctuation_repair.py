from io import StringIO
from unittest.mock import patch

import pytest
from django.core.management import call_command

from almonium_studio.catalog.models import PipelineRun
from tests.catalog.test_sentence_alignment import pair  # noqa: F401

pytestmark = pytest.mark.django_db


def spans(text, pieces):
    result, cursor = [], 0
    for number, piece in enumerate(pieces, 1):
        start = text.index(piece, cursor)
        result.append({"id": f"c11.p1.s{number}", "start": start, "end": start + len(piece)})
        cursor = start + len(piece)
    return result


def test_sentence_splitting_folds_a_lone_mark_into_its_sentence(pair):  # noqa: F811
    from almonium_studio.catalog.tasks import split_edition_sentences

    original, _ = pair
    original.blocks.update(text="« Hello. » Again.")
    with patch(
        "almonium_studio.catalog.tasks.split_sentences",
        return_value=["«", "Hello.", "»", "Again."],
    ):
        split_edition_sentences(str(original.id))
    block = original.blocks.get()
    assert block.sentences == [
        {"id": "c11.p1.s1", "start": 0, "end": 10},
        {"id": "c11.p1.s2", "start": 11, "end": 17},
    ]
    assert original.pipeline_runs.get(stage="sentences").summary["sentences"] == 2


def test_sentence_splitting_takes_the_blocks_in_id_order_before_writing(pair):  # noqa: F811
    """The order every other writer takes them in; any other deadlocks with them."""

    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    from almonium_studio.catalog.tasks import split_edition_sentences

    original, _ = pair
    with (
        patch("almonium_studio.catalog.tasks.split_sentences", return_value=[]),
        CaptureQueriesContext(connection) as queries,
    ):
        split_edition_sentences(str(original.id))
    statements = [query["sql"] for query in queries]
    write = next(
        index
        for index, sql in enumerate(statements)
        if sql.startswith('UPDATE "catalog_contentblock"')
    )
    taken = statements[write - 1]
    assert 'FROM "catalog_contentblock"' in taken
    # the id is the first column read
    assert taken.startswith('SELECT "catalog_contentblock"."id"') and "ORDER BY 1 ASC" in taken
    if connection.features.has_select_for_update:
        assert taken.endswith("FOR UPDATE")


def test_sentence_splitting_leaves_a_block_that_changed_while_it_was_read(pair):  # noqa: F811
    from almonium_studio.catalog.tasks import split_edition_sentences

    original, _ = pair
    original.blocks.update(text="Hello. Again.", sentences=[])

    def revised_meanwhile(text, language):
        original.blocks.update(text="Hello there. Again.")
        return ["Hello.", "Again."]

    with patch("almonium_studio.catalog.tasks.split_sentences", side_effect=revised_meanwhile):
        split_edition_sentences(str(original.id))
    # spans cut for the old text are not written onto the new one
    assert original.blocks.get().sentences == []


def test_the_repair_folds_only_blocks_with_lone_marks_and_queues_their_alignment(pair):  # noqa: F811
    original, adapted = pair
    text = "« Bonjour. » Encore."
    original.blocks.update(text=text, sentences=spans(text, ["«", "Bonjour.", "»", "Encore."]))
    untouched = adapted.blocks.get().sentences

    out = StringIO()
    call_command("repair_sentence_punctuation", "--dry-run", stdout=out)
    assert "en: would fold 2 punctuation-only sentence(s) in 1 block(s)" in out.getvalue()
    assert len(original.blocks.get().sentences) == 4
    assert not PipelineRun.objects.filter(stage="align").exists()

    out = StringIO()
    call_command("repair_sentence_punctuation", stdout=out)
    assert original.blocks.get().sentences == [
        {"id": "c11.p1.s1", "start": 0, "end": 12},
        {"id": "c11.p1.s2", "start": 13, "end": 20},
    ]
    assert adapted.blocks.get().sentences == untouched
    assert "1 edition(s) changed; 1 alignment run(s) queued." in out.getvalue()

    out = StringIO()
    call_command("repair_sentence_punctuation", stdout=out)
    assert "0 edition(s) changed" in out.getvalue()


def test_the_repair_queues_a_pair_once_when_both_editions_change(pair):  # noqa: F811
    text = "« Hello. »"
    for edition in pair:
        edition.blocks.update(text=text, sentences=spans(text, ["«", "Hello.", "»"]))

    with patch("almonium_studio.alignment.sentence_alignment_queue.queue_pair") as queue:
        call_command("repair_sentence_punctuation", stdout=StringIO())

    queue.assert_called_once_with(*pair)
