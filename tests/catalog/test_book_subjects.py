import json
from io import StringIO
from unittest.mock import patch

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.utils import timezone

from almonium_studio.ai import book_subjects as copy
from almonium_studio.ai import gateway
from almonium_studio.catalog.management.commands import load_subject_list
from almonium_studio.catalog.models import (
    AIRun,
    Edition,
    EditionArtifact,
    QueueSeen,
    SubjectHeading,
    Work,
)
from almonium_studio.extras import book_pitches as pitches
from almonium_studio.extras import book_subjects as subjects

pytestmark = pytest.mark.django_db

# A few rows in the shape of EDItEUR's file: code, heading, the code above it, its note.
LIST = [
    ("F", "Fiction", "", "DO NOT USE: code ‘F’ itself"),
    ("FB", "Fiction: literary / general", "F", ""),
    (
        "FBC",
        "Classic fiction: literary and general",
        "FB",
        "Use for: works widely regarded as classic",
    ),
    ("FF", "Crime and / or mystery fiction", "F", ""),
    ("FFC", "Classic crime and mystery fiction", "FF", ""),
    ("FX", "Narrative themes", "F", ""),
    ("FXP", "Narrative theme: politics / economics", "FX", ""),
    ("FXS", "Narrative theme: social issues / social problems", "FX", ""),
    ("FY", "Special features", "F", ""),
    ("FYP", "Fiction: based on true events", "FY", ""),
    ("FYT", "Fiction in translation", "FY", ""),
    ("DC", "Poetry / Poems", "D", ""),
    ("Q", "Philosophy and Religion", "", ""),
    ("QD", "Philosophy", "Q", ""),
    ("QDH", "Philosophical traditions and schools of thought", "QD", ""),
    ("1F", "Asia", "1", ""),
    ("1FM", "South East Asia", "1F", ""),
    ("1FMN", "Indonesia", "1FM", ""),
    ("1FMN-ID-J", "Java", "1FMN", ""),
    ("1DDN", "Netherlands", "1DD", ""),
    ("3MN", "19th century, c 1800 to c 1899", "3M", ""),
    ("3MNQ", "Later 19th century c 1850 to c 1899", "3MN", ""),
    ("5TD-NL-A", "Literature of the Netherlands", "5TD", ""),
    ("5YM", "Content is translated literary writings", "5Y", ""),
    ("6RA", "Realism", "6R", ""),
]


@pytest.fixture
def sent(settings, monkeypatch):
    """Almonium, as a list of what it was told; the list is loaded and the plans are open."""

    settings.BOOK_SUBJECTS_AUTO = True
    settings.AI_PLANS = "claude-code,codex"
    SubjectHeading.objects.bulk_create(
        SubjectHeading(
            scheme=subjects.SCHEME, code=code, heading=heading, parent=parent, notes=note
        )
        for code, heading, parent, note in LIST
    )
    monkeypatch.setattr(pitches.plan_health, "is_open", lambda plan: True)
    monkeypatch.setattr(pitches.plan_health, "take_trial", lambda plan: False)
    monkeypatch.setattr(pitches.plan_health, "go_on", lambda plan: True)
    told = []
    monkeypatch.setattr(
        subjects, "tell", lambda edition, payload: told.append(subjects.told(edition, payload))
    )
    return told


def book(slug="havelaar"):
    work = Work.objects.create(
        title="Max Havelaar",
        slug=slug,
        author="Multatuli",
        original_language="nl",
        publication_year=1860,
        description="Een roman over de koffiehandel.",
    )
    return Edition.objects.create(
        work=work,
        status="published",
        language="nl",
        title="Max Havelaar",
        slug=f"{slug}-nl",
        source_sha256="a" * 64,
        published_at=timezone.now(),
    )


def answer(value):
    return {
        "output": [{"content": [{"text": json.dumps(value)}]}],
        "plan_account": "subscription",
        "usage": {"input_tokens": 100, "output_tokens": 25},
    }


def tags(known=True, **fields):
    return answer({"known": known, **{field: fields.get(field, []) for field in copy.FIELDS}})


def review(struck=(), missing=(), given=()):
    return answer(
        {
            "checked": [
                {"code": code, "holds": code not in struck, "why": "Because."} for code in given
            ],
            "missing": list(missing),
        }
    )


def run_of(edition):
    assert subjects.dispatch_all_due() == [edition.work.slug]
    return edition.pipeline_runs.get(stage=subjects.STAGE)


GIVEN = {
    "kind": ["FBC"],
    "themes": ["FXP"],
    "features": ["FYP"],
    "places": ["1FMN-ID-J"],
    "periods": ["3MNQ"],
    "interests": ["5TD-NL-A"],
    "styles": ["6RA"],
}
CODES = ["FBC", "FXP", "FYP", "1FMN-ID-J", "3MNQ", "5TD-NL-A", "6RA"]


def test_a_work_is_described_on_one_plan_checked_on_another_and_sent(sent):
    edition = book()
    with patch.object(gateway, "provider") as provider:
        provider.return_value.respond.side_effect = [tags(**GIVEN), review(given=CODES)]
        run = run_of(edition)
        subjects.generate(run.id)
        seats = [call.args[0] for call in provider.call_args_list]
        asked = [call.args[0] for call in provider.return_value.respond.call_args_list]
    assert [seat.provider for seat in seats] == ["claude-code", "codex"]
    # the writer answers from the list as it was loaded, with the list's notes on fiction,
    # and is not offered what the app knows itself; the same long text is read from the cache
    assert (
        "FBC\tClassic fiction: literary and general — Use for: works widely"
        in (asked[0]["instructions"])
    )
    assert "1FMN-ID-J\tJava" in asked[0]["instructions"]
    assert "FYT" not in asked[0]["instructions"] and "5YM" not in asked[0]["instructions"]
    # of a subject that is not literature only the two broadest levels are offered
    assert "QD\tPhilosophy" in asked[0]["instructions"] and "QDH" not in asked[0]["instructions"]
    assert asked[0]["prompt_cache"] is True
    assert json.loads(asked[0]["input"])["title"] == "Max Havelaar"
    # the checker may look the book up, and is shown each code with its heading and its field
    assert asked[1]["tools"] == [{"type": "web_search"}]
    shown = json.loads(asked[1]["input"])["codes"]
    assert shown[0] == {
        "code": "FBC",
        "heading": "Classic fiction: literary and general",
        "note": "Use for: works widely regarded as classic",
        "as": "the kind of book",
    }
    assert [row["code"] for row in shown] == CODES
    assert sent == [{"workSlug": "havelaar", "scheme": "thema-1.7", "codes": CODES}]
    run.refresh_from_db()
    assert run.status == "succeeded" and run.summary["struck"] == []
    assert subjects.approved()[edition.work_id].payload["fields"] == GIVEN
    assert AIRun.objects.filter(pipeline_run=run).count() == 2
    # nothing is left to do, and nothing is asked twice
    assert subjects.dispatch_all_due() == []
    assert QueueSeen.objects.get(name=subjects.BACKLOG).waiting == 0


def test_the_writer_is_given_our_summary_of_the_book_where_it_has_one(sent):
    from almonium_studio.extras import book_summaries

    edition = book()
    guide_run = edition.pipeline_runs.create(
        stage="book_summary", status="succeeded", idempotency_key="guide", input_hash="g"
    )
    EditionArtifact.objects.create(
        edition=edition,
        kind=book_summaries.KIND,
        processor_version=book_summaries.VERSION,
        input_hash="g",
        pipeline_run=guide_run,
        is_current=True,
        payload={
            "quick": "Een ambtenaar op Java kiest de kant van de boeren.",
            "themes": [{"label": "Koloniale uitbuiting", "explanation": "…"}],
        },
    )
    assert subjects.facts(edition) == {
        "title": "Max Havelaar",
        "author": "Multatuli",
        "language": "nl",
        "year": 1860,
        "description": "Een roman over de koffiehandel.",
        "summary": "Een ambtenaar op Java kiest de kant van de boeren.",
        "themes_found": ["Koloniale uitbuiting"],
    }


def test_only_codes_of_the_list_in_their_own_field_stand_and_the_narrowest_of_a_line():
    parents = {code: parent for code, _, parent, _ in LIST}
    given = copy.Tags(
        known=True,
        # a code the list lacks, the same one twice, and a theme given as a kind
        kind=["FBC", "FZZ", "FBC", "FXP", "FF", "FFC", "DC", "QD"],
        themes=["FXS", "FBC", "FX"],
        # the app knows itself which edition is a translation
        features=["FYT", "FYP"],
        # the country and the island in it: the island says both
        places=["1FMN", "1FMN-ID-J", "1DDN"],
        periods=["3MN", "3MNQ"],
        interests=["5YM", "5TD-NL-A"],
        styles=["6RA", "1DDN"],
    )
    fields, thrown = copy.kept(given, parents)
    assert fields == {
        # three at most, and "crime" gives way to "classic crime" under it
        "kind": ["FBC", "FFC", "DC"],
        "themes": ["FXS"],
        "features": ["FYP"],
        "places": ["1FMN-ID-J", "1DDN"],
        "periods": ["3MNQ"],
        "interests": ["5TD-NL-A"],
        "styles": ["6RA"],
    }
    assert thrown == ["FZZ", "FXP", "FBC", "FX", "FYT", "5YM", "1DDN"]


def test_a_code_the_checker_strikes_or_passes_over_is_dropped_and_the_rest_is_kept(sent):
    edition = book()
    with patch.object(gateway, "provider") as provider:
        provider.return_value.respond.side_effect = [
            tags(**{**GIVEN, "kind": ["FBC", "FZZ"]}),
            # it strikes the theme and says nothing of the style
            review(struck=["FXP"], given=[code for code in CODES if code != "6RA"]),
        ]
        run = run_of(edition)
        subjects.generate(run.id)
        assert provider.return_value.respond.call_count == 2
    assert sent[0]["codes"] == ["FBC", "FYP", "1FMN-ID-J", "3MNQ", "5TD-NL-A"]
    run.refresh_from_db()
    assert run.summary["thrown"] == ["FZZ"]
    assert run.summary["struck"] == [
        {"code": "FXP", "why": "Because."},
        {"code": "6RA", "why": "Not checked."},
    ]


def test_a_story_whose_only_place_is_struck_is_asked_about_once_more(sent):
    edition = book()
    with patch.object(gateway, "provider") as provider:
        provider.return_value.respond.side_effect = [
            tags(kind=["FBC"], places=["1FMN-ID-J"], periods=["3MNQ"]),
            # too narrow: the story moves about the country
            review(struck=["1FMN-ID-J"], given=["FBC", "1FMN-ID-J", "3MNQ"]),
            tags(kind=["FBC"], places=["1FMN"], periods=["3MNQ"]),
            review(given=["FBC", "1FMN", "3MNQ"]),
        ]
        run = run_of(edition)
        subjects.generate(run.id)
        asked = [call.args[0] for call in provider.return_value.respond.call_args_list]
    assert len(asked) == 4
    again = json.loads(asked[2]["input"])
    assert again["struck"] == [{"code": "1FMN-ID-J", "why": "Because."}]
    # the steps up from the island are named for the writer, the nearest first
    assert again["broader"] == {
        "1FMN-ID-J": [
            {"code": "1FMN", "heading": "Indonesia"},
            {"code": "1FM", "heading": "South East Asia"},
            {"code": "1F", "heading": "Asia"},
        ]
    }
    # the country stands where the island did not
    assert sent[0]["codes"] == ["FBC", "1FMN", "3MNQ"]


def test_what_the_checker_misses_is_asked_for_once_more_and_checked_again(sent):
    edition = book()
    with patch.object(gateway, "provider") as provider:
        provider.return_value.respond.side_effect = [
            tags(kind=["FBC"], places=["1DDN"]),
            review(struck=["1DDN"], missing=["set in Java"], given=["FBC", "1DDN"]),
            tags(kind=["FBC"], places=["1FMN-ID-J"]),
            # what is missing after the one correction is written down and asked for no more
            review(missing=["colonialism"], given=["FBC", "1FMN-ID-J"]),
        ]
        run = run_of(edition)
        subjects.generate(run.id)
        asked = [call.args[0] for call in provider.return_value.respond.call_args_list]
    again = json.loads(asked[2]["input"])
    assert again["struck"] == [{"code": "1DDN", "why": "Because."}]
    assert again["missing"] == ["set in Java"] and again["candidate"]["places"] == ["1DDN"]
    # the list as loaded here has nothing above the Netherlands to offer
    assert again["broader"] == {}
    assert asked[2]["instructions"].startswith(asked[0]["instructions"])
    assert sent[0]["codes"] == ["FBC", "1FMN-ID-J"]
    run.refresh_from_db()
    assert (run.status, run.summary["repairs"], run.summary["missing"]) == (
        "succeeded",
        1,
        ["colonialism"],
    )


def test_a_work_left_without_a_kind_is_refused_and_tells_nobody(sent):
    edition = book()
    with patch.object(gateway, "provider") as provider:
        provider.return_value.respond.side_effect = [
            tags(kind=["FFC"]),
            review(struck=["FFC"], given=["FFC"]),
            tags(kind=["FF"]),
            review(struck=["FF"], given=["FF"]),
        ]
        run = run_of(edition)
        subjects.generate(run.id)
    run.refresh_from_db()
    assert run.status == "failed" and run.error.startswith(subjects.REFUSAL + "no kind of book")
    assert sent == [] and not EditionArtifact.objects.filter(kind=subjects.KIND).exists()
    # it stays refused until the catalogue says something else of the book, or it is named
    assert subjects.dispatch_all_due() == []
    with patch.object(gateway, "provider") as provider:
        provider.return_value.respond.side_effect = []
        call_command("describe_books", "havelaar")
    run.refresh_from_db()
    assert run.status == "queued" and run.error == ""


def test_a_book_the_writer_does_not_know_is_refused_without_a_check(sent):
    edition = book()
    with patch.object(gateway, "provider") as provider:
        provider.return_value.respond.side_effect = [tags(known=False)]
        run = run_of(edition)
        subjects.generate(run.id)
    run.refresh_from_db()
    assert run.status == "failed" and "does not know the book" in run.error


def test_the_pass_asks_only_where_it_is_on_and_a_named_work_is_asked_anywhere(sent, settings):
    edition = book()
    settings.BOOK_SUBJECTS_AUTO = False
    assert subjects.dispatch_all_due() == []
    with pytest.raises(CommandError):
        call_command("describe_books", "no-such-book")
    call_command("describe_books", "havelaar")
    run = edition.pipeline_runs.get(stage=subjects.STAGE)
    with patch.object(gateway, "provider") as provider:
        provider.return_value.respond.side_effect = [tags(kind=["FBC"]), review(given=["FBC"])]
        subjects.generate(run.id)
    assert sent[0]["codes"] == ["FBC"]
    # a work that has its codes is not asked about again by name
    with pytest.raises(CommandError):
        call_command("describe_books", "havelaar")
    # unless that is asked for: after a change of the rules, for the works it is meant for
    call_command("describe_books", "--again", "havelaar")
    run.refresh_from_db()
    assert run.status == subjects.STATUS.QUEUED
    with patch.object(gateway, "provider") as provider:
        subjects.generate(run.id)
        # the rules are as they were, so the answers it has are read and nothing is paid
        assert provider.return_value.respond.call_count == 0
    run.refresh_from_db()
    assert run.status == subjects.STATUS.SUCCEEDED and len(sent) == 2
    shown = StringIO()
    call_command("describe_books", "--show", stdout=shown)
    assert "Max Havelaar (Multatuli, 1860) [havelaar]" in shown.getvalue()
    assert "kind      FBC            Classic fiction: literary and general" in shown.getvalue()


def test_nothing_is_asked_while_the_list_is_not_loaded(sent, caplog):
    book()
    SubjectHeading.objects.all().delete()
    assert subjects.dispatch_all_due() == []
    assert "is not loaded" in caplog.text
    with pytest.raises(CommandError):
        call_command("describe_books", "havelaar")


def test_the_list_is_loaded_whole_from_the_publishers_file_and_again_in_place(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(load_subject_list, "FEWEST", 3)
    file = tmp_path / "thema.json"

    def write(rows):
        file.write_text(
            json.dumps(
                {
                    "CodeList": {
                        "IssueNumber": 1.7,
                        "ThemaCodes": {
                            "Code": [
                                {
                                    "CodeValue": code,
                                    "CodeDescription": heading,
                                    "CodeNotes": note,
                                    "CodeParent": parent,
                                }
                                for code, heading, parent, note in rows
                            ]
                        },
                    }
                }
            ),
            encoding="utf-8",
        )

    write(LIST)
    call_command("load_subject_list", str(file))
    assert SubjectHeading.objects.filter(scheme="thema-1.7").count() == len(LIST)
    java = SubjectHeading.objects.get(code="1FMN-ID-J")
    assert (java.heading, java.parent, java.scheme) == ("Java", "1FMN", "thema-1.7")
    write(LIST[:5])
    call_command("load_subject_list", str(file))
    assert SubjectHeading.objects.count() == 5
    # a file that is not the list changes nothing
    write(LIST[:2])
    with pytest.raises(CommandError):
        call_command("load_subject_list", str(file))
    file.write_text("{}", encoding="utf-8")
    with pytest.raises(CommandError):
        call_command("load_subject_list", str(file))
    assert SubjectHeading.objects.count() == 5


def test_thema_outlives_a_long_outage_without_repeating_the_writer_or_checker(sent, monkeypatch):
    from celery.exceptions import Ignore

    from almonium_studio.catalog.models import WaitingJob
    from almonium_studio.extras.tasks import describe_book_subjects as task

    edition = book()
    run = run_of(edition)
    attempts = []

    def publish(edition, payload):
        attempts.append(payload)
        if len(attempts) <= 5:
            raise TimeoutError

    monkeypatch.setattr(subjects, "tell", publish)
    headers = {}
    with patch.object(gateway, "provider") as provider:
        provider.return_value.respond.side_effect = [tags(**GIVEN), review(given=CODES)]
        for index in range(6):
            task.push_request(id="subject", called_directly=False, headers=headers)
            try:
                if index < 5:
                    with pytest.raises(Ignore):
                        task(str(run.id))
                    run.refresh_from_db()
                    assert run.status == "queued" and not subjects.approved()
                    wait = WaitingJob.objects.get()
                    headers = wait.options["headers"]
                    wait.delete()
                    monkeypatch.setattr(
                        subjects, "describe", lambda *a: pytest.fail("repeated generation")
                    )
                else:
                    task(str(run.id))
            finally:
                task.pop_request()
        assert provider.return_value.respond.call_count == 2
    run.refresh_from_db()
    assert "pending_publication" not in run.summary
    assert subjects.approved()[edition.work_id].payload == attempts[0]
    assert attempts == [attempts[0]] * 6 and not WaitingJob.objects.exists()


def test_a_completed_description_with_a_lost_wait_is_recovered_even_with_plans_closed(
    sent, monkeypatch
):
    from datetime import timedelta

    from almonium_studio.catalog.models import PipelineRun, WaitingJob
    from almonium_studio.extras import recovery
    from almonium_studio.jobs import waiting

    edition = book()
    run = run_of(edition)
    PipelineRun.objects.filter(pk=run.pk).update(
        summary={"pending_publication": subjects.payload_of(GIVEN), "writer": "first"},
        updated_at=timezone.now() - timedelta(hours=1),
    )
    monkeypatch.setattr(pitches.plan_health, "go_on", lambda plan: False)
    monkeypatch.setattr(subjects, "describe", lambda *args: pytest.fail("new spend"))
    wait = waiting.later(
        "almonium_studio.catalog.tasks.describe_book_subjects", [str(run.pk)], seconds=900
    )
    assert recovery.resume_publications() == 0
    wait.delete()
    assert recovery.resume_publications() == 1
    assert recovery.resume_publications() == 0
    assert WaitingJob.objects.get().arguments == [str(run.pk)]
    subjects.generate(run.pk)
    assert len(sent) == 1
    assert subjects.approved()[edition.work_id].payload["codes"] == CODES


def test_a_changed_book_never_gets_a_previous_books_codes(sent):
    from almonium_studio.catalog.models import Work

    edition = book()
    run = run_of(edition)
    run.summary["pending_publication"] = subjects.payload_of(GIVEN)
    run.save(update_fields=["summary"])
    Work.objects.filter(pk=edition.work_id).update(title="Other")
    subjects.generate(run.pk)
    run.refresh_from_db()
    assert run.status == "cancelled" and not sent


def test_import_hold_only_delays_the_selected_works(sent):
    from almonium_studio.catalog.models import PreparedBookQueue
    from almonium_studio.productions.book_queues import defer_extras

    first = book()
    other = book("another")
    batch = PreparedBookQueue.objects.create(
        name="Pilot", goal="import", shelf_outcomes={"catalogue:1": {"edition": str(first.id)}}
    )
    defer_extras(batch.pk, [first.id])
    assert subjects.dispatch_all_due() == [other.work.slug]
    defer_extras(batch.pk, [first.id], deferred=False)
    assert subjects.dispatch_all_due() == [first.work.slug]
