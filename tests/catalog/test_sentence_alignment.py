import json
import uuid
from types import SimpleNamespace

import pytest

from almonium_studio.alignment.parallel_content import inherited_pairs, inherited_payload
from almonium_studio.alignment.sentence_alignment import (
    generate_sentence_preview,
    validate_mapping,
)
from almonium_studio.catalog.models import AIRun, Chapter, ContentBlock, Edition, Work

pytestmark = pytest.mark.django_db


@pytest.fixture
def pair():
    work = Work.objects.create(slug="sentences", title="Book")
    original = Edition.objects.create(
        work=work, slug="original", language="en", parallel_role="canonical", status="published"
    )
    target = Edition.objects.create(
        work=work,
        slug="adapted",
        language="en",
        source_edition=original,
        parallel_role="parallel",
        status="published",
    )
    group = uuid.uuid4()
    for edition in (original, target):
        chapter = Chapter.objects.create(edition=edition, sequence=11, title="V")
        ContentBlock.objects.create(
            edition=edition,
            chapter=chapter,
            block_id="c11.p1",
            sequence=1,
            align_group=group,
            text="Hello. Again." if edition == original else "Hello! Again.",
            sentences=[{"start": 0, "end": 6}, {"start": 7, "end": 13}],
        )
    return original, target


def test_inherited_public_pair_and_private_boundary(client, pair):
    response = client.get("/api/v1/public/editions/original/parallel/adapted/")
    assert response.status_code == 200
    assert response.json()["blocks"][0]["primary_block_id"] == "c11.p1"
    pair[1].status = "review"
    pair[1].save()
    assert client.get("/api/v1/public/editions/original/parallel/adapted/").status_code == 404
    pair[0].work.visibility = "private"
    pair[0].work.save()
    assert client.get("/api/v1/public/editions/original/parallel/adapted/").status_code == 404


def test_missing_or_duplicate_groups_refuse_inherited_pair(pair):
    p, s = pair
    block = s.blocks.get()
    block.align_group = uuid.uuid4()
    block.save()
    assert inherited_payload(p, s) is None


def test_a_textless_block_the_translation_skipped_does_not_refuse_the_pair(pair):
    p, s = pair
    chapter = p.chapters.get()
    ContentBlock.objects.create(
        edition=p,
        chapter=chapter,
        block_id="c11.sep2",
        sequence=2,
        block_type=ContentBlock.BlockType.SEPARATOR,
        align_group=uuid.uuid4(),
        text="",
    )
    pairs = inherited_pairs(p, s)
    assert [(a.block_id, b.block_id) for a, b in pairs] == [("c11.p1", "c11.p1")]
    assert inherited_payload(s, p)["blocks"][0]["primary_block_id"] == "c11.p1"


def test_a_one_sided_block_with_text_still_refuses_the_pair(pair):
    p, s = pair
    ContentBlock.objects.create(
        edition=p,
        chapter=p.chapters.get(),
        block_id="c11.p2",
        sequence=2,
        align_group=uuid.uuid4(),
        text="A paragraph the translation lost.",
    )
    assert inherited_pairs(p, s) == []
    assert inherited_pairs(s, p) == []


def test_identical_sentences_need_no_paid_alignment(pair, monkeypatch):
    p, s = pair
    s.blocks.update(text=p.blocks.get().text)
    monkeypatch.setattr(
        "almonium_studio.ai.gateway.provider",
        lambda seat, **_: pytest.fail("Identical text must not call AI"),
    )
    generate_sentence_preview(str(p.id), str(s.id), 11)
    assert not AIRun.objects.exists()
    assert p.artifacts.get(kind="sentence_alignment").payload["method"] == "identical_text"


def test_preview_requires_staff(client, pair):
    from django.contrib.auth import get_user_model

    p, s = pair
    url = f"/editions/{p.id}/sentence-preview/{s.id}/?chapter=11"
    assert client.get(url).status_code == 302
    staff = get_user_model().objects.create_user(username="preview", is_staff=True)
    client.force_login(staff)
    response = client.get(url)
    assert response.status_code == 200
    assert b'class="align-block' in response.content
    # Provenance lives in the reader's popover, not on this page.
    assert b"provenance" not in response.content.lower()


def test_failed_output_is_recorded_and_retryable(monkeypatch, pair):
    class Fake:
        def respond(self, body):
            return {"id": "failed-output", "output": []}

    monkeypatch.setattr("almonium_studio.ai.gateway.provider", lambda seat, **_: Fake())
    p, s = pair
    for _ in range(2):
        with pytest.raises(ValueError):
            generate_sentence_preview(str(p.id), str(s.id), 11)
    assert AIRun.objects.count() == 1
    assert AIRun.objects.get().status == "failed"


def test_sentence_groups_are_many_to_many_not_zipped():
    p = SimpleNamespace(sentences=[{}, {}, {}])
    s = SimpleNamespace(sentences=[{}])
    mapping = {"groups": [{"primary": [0, 1, 2], "secondary": [0], "certain": True}]}
    assert validate_mapping(mapping, p, s) == mapping
    mapping["groups"][0]["primary"] = [0, 1, 1]
    with pytest.raises(ValueError):
        validate_mapping(mapping, p, s)


def test_paid_preview_cached_and_invalidated(monkeypatch, pair):
    calls = []
    mapping = {"groups": [{"primary": [0, 1], "secondary": [0, 1], "certain": True}]}

    class Fake:
        def respond(self, body):
            calls.append(body)
            assert json.loads(body["input"])["primary"] == ["Hello.", "Again."]
            return {
                "id": "fake",
                "output": [
                    {
                        "type": "message",
                        "content": [{"type": "output_text", "text": json.dumps(mapping)}],
                    }
                ],
            }

    monkeypatch.setattr("almonium_studio.ai.gateway.provider", lambda seat, **_: Fake())
    p, s = pair
    generate_sentence_preview(str(p.id), str(s.id), 11)
    generate_sentence_preview(str(p.id), str(s.id), 11)
    assert len(calls) == 1
    assert AIRun.objects.get().status == "succeeded"
    assert inherited_payload(p, s)["blocks"][0]["sentence_alignment"] == mapping["groups"]
    assert inherited_payload(s, p)["blocks"][0]["sentence_alignment"] == mapping["groups"]
    s.blocks.update(text="Changed.")
    assert inherited_payload(p, s)["blocks"][0]["sentence_alignment"] == []


def test_each_sentence_group_is_one_row_and_weak_ones_are_marked():
    from almonium_studio.alignment.sentence_rows import block_rows, chapter_rows

    block = {
        "primary_block_id": "c9.p2",
        "secondary_block_id": "c9.p2",
        "block_type": "paragraph",
        "primary_text": "Один. Два. Три.",
        "secondary_text": "One. Two and three.",
        "primary_sentences": [
            {"start": 0, "end": 5},
            {"start": 6, "end": 10},
            {"start": 11, "end": 15},
        ],
        "secondary_sentences": [{"start": 0, "end": 4}, {"start": 5, "end": 19}],
        "alignment_provenance": {"created_at": "2026-10-12T10:00:00+00:00"},
        "sentence_alignment": [
            {"primary": [1, 2], "secondary": [1], "similarity": 0.71},
            {"primary": [0], "secondary": [0], "similarity": 0.93},
        ],
    }
    edition = SimpleNamespace(language="uk")
    row = block_rows(block, edition, edition)
    assert [(g["number"], g["primary"], g["secondary"], g["low"]) for g in row["groups"]] == [
        (1, "Один.", "One.", False),
        (2, "Два. Три.", "Two and three.", True),
    ]
    assert row["groups"][1]["confidence"] == 71
    _, stats = chapter_rows([block], edition, edition)
    assert (stats["aligned"], stats["groups"], stats["low"]) == (True, 2, 1)

    unaligned = {**block, "sentence_alignment": [], "alignment_provenance": None}
    (only,) = block_rows(unaligned, edition, edition)["groups"]
    assert only["paragraph"] and only["primary"] == "Один. Два. Три."


def test_public_companions_require_actual_groups_or_an_explicit_pair(
    client, pair, django_assert_max_num_queries
):
    from almonium_studio.alignment.reader_alignment import projected_alignments, rebuild_pair
    from almonium_studio.catalog.models import BlockAlignment

    original, adapted = pair
    url = "/api/v1/public/editions/aligned-editions/"
    human = Edition.objects.create(
        work=original.work,
        slug="human",
        language="fr",
        edition_type=Edition.EditionType.HUMAN_TRANSLATION,
        status="published",
    )
    expected = {"original": ["adapted"], "adapted": ["original"]}
    with django_assert_max_num_queries(6):
        assert client.get(url).json() == expected
    assert rebuild_pair(original, adapted)
    assert client.get(url).json() == expected
    # The record answers and no book is read, also after an edit: the refresh corrects it.
    adapted.blocks.update(align_group=uuid.uuid4())
    with django_assert_max_num_queries(3):
        assert client.get(url).json() == expected
    assert not rebuild_pair(original, adapted)
    with django_assert_max_num_queries(3):
        assert client.get(url).json() == {}
    assert projected_alignments(original, adapted, []) is None
    adapted.blocks.update(align_group=original.blocks.get().align_group)
    assert client.get(url).json() == {}
    assert rebuild_pair(original, adapted)
    assert client.get(url).json() == expected
    adapted.blocks.update(align_group=uuid.uuid4())
    assert not rebuild_pair(original, adapted)
    assert client.get(url).json() == {}
    block = ContentBlock.objects.create(
        edition=human,
        chapter=Chapter.objects.create(edition=human, sequence=1),
        block_id="c1.p1",
        sequence=1,
        text="Bonjour.",
    )
    BlockAlignment.objects.create(
        source_edition=original,
        target_edition=human,
        source_block=original.blocks.get(),
        target_block=block,
        confidence=1,
        strategy="test",
    )
    assert client.get(url).json() == {"original": ["human"], "human": ["original"]}
    human.status = "review"
    human.save()
    assert client.get(url).json() == {}
    human.status = "published"
    human.save()
    original.work.visibility = "private"
    original.work.save()
    assert client.get(url).json() == {}
