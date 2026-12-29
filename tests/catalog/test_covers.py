"""A work's cover: chosen among what Almonium clears, looked at twice, bought once."""

from __future__ import annotations

import json
from io import BytesIO
from types import SimpleNamespace
from urllib.error import HTTPError

import pytest

from almonium_studio.extras import covers
from almonium_studio.extras import tasks as extras_tasks

FRONTISPIECE = {
    "title": "File:Frontispiece 1831.jpg",
    "pageUrl": "https://commons.wikimedia.org/wiki/File:Frontispiece_1831.jpg",
    "imageUrl": "https://upload.wikimedia.org/f.jpg",
    "mime": "image/jpeg",
    "artist": "Theodor von Holst",
    "licence": "Public domain",
    "licenceBasis": "PD Old",
    "foundIn": "Frankenstein",
}
TITLE_PAGE = {
    **FRONTISPIECE,
    "title": "File:Title page.jpg",
    "pageUrl": "https://commons.wikimedia.org/wiki/File:Title_page.jpg",
    "imageUrl": "https://upload.wikimedia.org/t.jpg",
}
BRIDGE = {**FRONTISPIECE, "title": "File:Geneva lake 1820.jpg", "foundIn": "Search: Geneva lake"}


@pytest.fixture(autouse=True)
def plans(settings, db, monkeypatch):
    settings.AI_PLANS = "codex,claude-code,antigravity"
    monkeypatch.setattr(
        covers.cover_crops,
        "preview",
        lambda path, slug: (path.with_suffix(".crops.png"), [(50, 20), (50, 60), (60, 50)]),
    )


def sheets_of(candidates, folder):
    return (
        [folder / "sheet-1.jpg"],
        [
            {**candidate, "file": str(folder / f"candidate-{number}.jpg")}
            for number, candidate in enumerate(candidates, 1)
        ],
        0,
    )


class Almonium:
    """What Almonium answers, and what it was told."""

    def __init__(self, own, fitting=()):
        self.own, self.fitting, self.calls = list(own), list(fitting), []

    def __call__(self, path, payload, *, method="POST"):
        self.calls.append((path, payload))
        offered = {"workSlug": "frankenstein", "title": "Frankenstein", "author": "Mary Shelley"}
        if path == "/candidates":
            note = "" if self.own else "No file on Commons passed the licence rule."
            return {**offered, "candidates": self.own, "note": note}
        if path == "/fitting":
            return {**offered, "candidates": self.fitting, "note": ""}
        if path == "/decisions":
            return {"status": "APPROVED" if payload["chosen"] else "NONE"}
        return ["frankenstein"]

    @property
    def decision(self):
        return next(payload for path, payload in self.calls if path == "/decisions")


def gateway_saying(monkeypatch, *answers):
    """The gateway answers in turn; a string answer is a hold."""

    asked, left = [], list(answers)

    def ask(request):
        asked.append(request)
        answer = left.pop(0)
        if isinstance(answer, str):
            return {"status": "held", "reason": answer}
        return {
            "status": "completed",
            "text": json.dumps(answer),
            "cost_usd": 0.01,
            "provider": "claude-code",
            "model": "claude-sonnet-5-6",
        }

    monkeypatch.setattr(covers.outside_calls, "ask", ask)
    return asked


def test_a_pick_that_fails_the_second_look_is_struck_out_and_the_sheets_asked_again(monkeypatch):
    almonium = Almonium([TITLE_PAGE, FRONTISPIECE])
    monkeypatch.setattr(covers, "almonium", almonium)
    asked = gateway_saying(
        monkeypatch,
        {"pick": 1, "reason": "A clear picture."},
        {"crop": 0, "reason": "It is a page of text."},
        {"pick": 2, "reason": "The creature and its maker."},
        {"crop": 1, "reason": "A clean engraving."},
    )

    said = covers.choose_cover("frankenstein", sheets_of=sheets_of)

    assert said["status"] == "APPROVED" and said["cost_usd"] == pytest.approx(0.04)
    decision = almonium.decision
    assert decision["chosen"] == FRONTISPIECE and "file" not in decision["chosen"]
    assert (decision["focusX"], decision["focusY"]) == (50, 20)
    assert decision["reason"] == "The creature and its maker."
    # The second look sees both the full file and the numbered shelf crops.
    assert asked[0]["images"][0].endswith("sheet-1.jpg") and asked[0]["purpose"] == "cover_choice"
    assert (
        asked[1]["images"][0].endswith("candidate-1.jpg") and asked[1]["purpose"] == "cover_check"
    )
    assert asked[1]["images"][1].endswith("candidate-1.crops.png")
    assert asked[1]["schema"]["properties"]["crop"]["maximum"] == 3
    assert "do not pick them: 1." in asked[2]["input"]
    assert all(request["seat"] == "claude-code:claude-sonnet-5-6:low" for request in asked)


def test_a_book_with_no_picture_of_its_own_is_given_one_that_suits_it_and_the_record_says_so(
    monkeypatch,
):
    almonium = Almonium([], fitting=[BRIDGE])
    monkeypatch.setattr(covers, "almonium", almonium)
    asked = gateway_saying(
        monkeypatch,
        {"queries": ["Geneva lake engraving", "Alps glacier 1820"]},
        {"pick": 1, "reason": "The lake the story begins on."},
        {"crop": 2, "reason": "A period view."},
    )

    said = covers.choose_cover("frankenstein", sheets_of=sheets_of)

    assert said["status"] == "APPROVED"
    assert [payload["queries"] for path, payload in almonium.calls if path == "/fitting"] == [
        ["Geneva lake engraving"],
        ["Alps glacier 1820"],
    ]
    assert almonium.decision["reason"] == "Not made for the book. The lake the story begins on."
    assert asked[0]["purpose"] == "cover_queries" and "images" not in asked[0]
    assert (
        asked[1]["instructions"] == covers.FITTING
        and asked[2]["instructions"] == covers.FITTING_LOOK
    )


def test_nothing_good_anywhere_is_recorded_as_such(monkeypatch):
    monkeypatch.setattr(covers.museums, "candidates", lambda *args: ([], 0))
    almonium = Almonium([TITLE_PAGE], fitting=[])
    monkeypatch.setattr(covers, "almonium", almonium)
    gateway_saying(
        monkeypatch,
        {"pick": 0, "reason": "Only a title page."},
        {"queries": ["Geneva lake engraving"]},
    )

    said = covers.choose_cover("frankenstein", sheets_of=sheets_of)

    assert said["status"] == "NONE" and almonium.decision["chosen"] is None
    assert almonium.decision["reason"].startswith("Only a title page.")


def test_only_the_main_api_receives_cover_decisions(monkeypatch):
    from almonium_studio.publishing import publication

    monkeypatch.setattr(covers.museums, "candidates", lambda *args: ([], 0))
    almonium = Almonium([TITLE_PAGE], fitting=[])
    monkeypatch.setattr(covers, "almonium", almonium)
    told = []
    monkeypatch.setattr(
        publication,
        "announce_to_mirrors",
        lambda path, payload, *, failure, method="POST": told.append((path, payload, method)),
    )
    gateway_saying(
        monkeypatch,
        {"pick": 0, "reason": "Only a title page."},
        {"queries": ["Geneva lake engraving"]},
    )

    covers.choose_cover("frankenstein", sheets_of=sheets_of)

    assert [path for path, _ in almonium.calls].count("/decisions") == 1
    assert told == []


def test_a_held_call_records_nothing_and_leaves_the_work_pending(monkeypatch):
    almonium = Almonium([FRONTISPIECE])
    monkeypatch.setattr(covers, "almonium", almonium)
    gateway_saying(monkeypatch, "Allowance used up")

    with pytest.raises(covers.Held, match="Allowance used up"):
        covers.choose_cover("frankenstein", sheets_of=sheets_of)

    assert not [path for path, _ in almonium.calls if path == "/decisions"]


def edition(owner_id=None):
    return SimpleNamespace(work=SimpleNamespace(owner_id=owner_id, slug="frankenstein"))


def test_a_published_public_work_has_its_cover_looked_for_where_the_plan_is(monkeypatch, settings):
    queued = []
    monkeypatch.setattr(extras_tasks.choose_work_cover, "delay", queued.append)

    extras_tasks.queue_cover_choice(edition())
    assert queued == ["frankenstein"]

    extras_tasks.queue_cover_choice(edition(owner_id="01989f47-4c2a-7a10-9e5b-751983624a30"))
    settings.AI_PLANS = ""
    extras_tasks.queue_cover_choice(edition())
    assert queued == ["frankenstein"]


def test_a_work_already_decided_is_not_looked_at_again_and_a_hold_is_not_a_failure(monkeypatch):
    chosen = []
    monkeypatch.setattr(covers, "pending", lambda: ["dracula"])
    monkeypatch.setattr(
        covers, "choose_cover", lambda slug: chosen.append(slug) or {"status": "NONE", "reason": ""}
    )

    extras_tasks.choose_work_cover.run("frankenstein")
    extras_tasks.choose_work_cover.run("dracula")
    assert chosen == ["dracula"]

    def held(slug):
        raise covers.Held("Allowance used up")

    monkeypatch.setattr(covers, "choose_cover", held)
    extras_tasks.choose_work_cover.run("dracula")


def test_an_almonium_with_no_room_on_wikimedia_says_when_to_come_back(monkeypatch):
    monkeypatch.setenv("ALMONIUM_API_URL", "http://almonium.test/v1")
    monkeypatch.setenv("ALMONIUM_STUDIO_PUBLISHER_SECRET", "secret")
    waits = []

    def urlopen(request, timeout):
        raise HTTPError(
            request.full_url,
            429,
            "Too Many Requests",
            {"Retry-After": "45"},
            BytesIO(b'{"success":false,"message":"Other works are being searched on Wikimedia"}'),
        )

    monkeypatch.setattr(covers, "urlopen", urlopen)

    with pytest.raises(covers.Busy) as refused:
        covers.almonium("/candidates", {"workSlug": "dracula"}, pause=waits.append)
    # it is not a restart: nothing waits here holding a place on the plan
    assert refused.value.retry_after == 45 and waits == []


@pytest.mark.django_db
def test_a_work_almonium_has_no_room_for_is_asked_for_again_later(monkeypatch):
    from almonium_studio.catalog.models import WaitingJob

    def busy(slug):
        raise covers.Busy("no room", retry_after=60)

    monkeypatch.setattr(covers, "pending", lambda: ["dracula"])
    monkeypatch.setattr(covers, "choose_cover", busy)

    extras_tasks.choose_work_cover.run("dracula")

    wait = WaitingJob.objects.get()
    assert wait.task == "almonium_studio.catalog.tasks.choose_work_cover"
    assert wait.arguments == ["dracula"] and wait.tries == 0


def test_choose_covers_waits_for_room_and_takes_the_work_again(monkeypatch):
    from almonium_studio.catalog.management.commands import choose_covers

    asked, slept = [], []

    def choose(slug):
        asked.append(slug)
        if len(asked) < 3:
            raise covers.Busy("no room", retry_after=45)
        return {"status": "NONE", "reason": "", "cost_usd": 0.0}

    monkeypatch.setattr(covers, "choose_cover", choose)
    monkeypatch.setattr(choose_covers.time, "sleep", slept.append)

    assert choose_covers.choose_when_there_is_room("dracula")["status"] == "NONE"
    assert asked == ["dracula"] * 3 and slept == [45, 45]


def test_a_request_waits_for_an_almonium_that_is_restarting(monkeypatch):
    monkeypatch.setenv("ALMONIUM_API_URL", "http://almonium.test/v1")
    monkeypatch.setenv("ALMONIUM_STUDIO_PUBLISHER_SECRET", "secret")
    attempts, waits = [], []

    class Answer:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return b'["frankenstein"]'

    def urlopen(request, timeout):
        attempts.append(request.full_url)
        if len(attempts) < 3:
            raise ConnectionResetError(104, "Connection reset by peer")
        return Answer()

    monkeypatch.setattr(covers, "urlopen", urlopen)

    assert covers.almonium("/pending", {}, pause=waits.append) == ["frankenstein"]
    assert len(attempts) == 3 and waits == [covers.RESTART_WAIT_SECONDS] * 2


def test_no_cover_is_judged_where_the_judge_is_left_unnamed(settings):
    settings.AI_PLANS = "codex,claude-code"
    assert covers.judge_here() is True

    settings.COVER_JUDGE = ""
    # plans are signed in here for other work; covers come from elsewhere by sync
    assert covers.judge_here() is False


def test_a_decision_is_kept_for_the_sync_to_carry(monkeypatch):
    from almonium_studio.catalog.models import CoverDecision

    monkeypatch.setattr(covers, "almonium", Almonium([FRONTISPIECE]))
    gateway_saying(
        monkeypatch,
        {"pick": 1, "reason": "The frontispiece."},
        {"crop": 1, "reason": "Clear."},
    )

    covers.choose_cover("frankenstein", sheets_of=sheets_of)

    kept = CoverDecision.objects.get()
    assert kept.work_slug == "frankenstein" and kept.decision["chosen"] == FRONTISPIECE
    assert kept.sent_to == {}


def test_the_numbers_on_a_sheet_are_readable_without_the_font_of_a_desktop(monkeypatch, tmp_path):
    from io import BytesIO

    pytest.importorskip("PIL")  # the worker extra; the build tests without it
    from PIL import Image, ImageFont

    truetype = ImageFont.truetype

    def server_fonts(font=None, *args, **kwargs):
        if isinstance(font, str):
            raise OSError("cannot open resource")
        return truetype(font, *args, **kwargs)

    picture = BytesIO()
    Image.new("RGB", (200, 300)).save(picture, "JPEG")
    monkeypatch.setattr(ImageFont, "truetype", server_fonts)
    monkeypatch.setattr(covers, "urlopen", lambda *a, **k: BytesIO(picture.getvalue()))

    sheets, shown, retry = covers.contact_sheets([FRONTISPIECE], tmp_path)

    assert not retry and len(sheets) == len(shown) == 1
    with Image.open(sheets[0]) as sheet:
        label = sheet.convert("L").crop((0, 0, 50, 42)).point(lambda v: 255 if v > 128 else 0)
    _, top, _, bottom = label.getbbox()
    assert bottom - top >= 20


def test_museum_after_partial_commons_ignores_used_art_and_skips_more_searches(monkeypatch):
    api = Almonium([FRONTISPIECE])

    def call(path, payload, **kwargs):
        if path == "/used":
            return [FRONTISPIECE["pageUrl"]]
        reply = api(path, payload, **kwargs)
        if path == "/candidates":
            reply.update(retryAfterSeconds=120, publicationYear=1818)
        return reply

    def museum(queries, year, used):
        assert queries == ["lake"] and year == 1818 and FRONTISPIECE["pageUrl"] in used
        return [{**BRIDGE, "pageUrl": "https://www.artic.edu/artworks/1"}], 0

    monkeypatch.setattr(covers, "almonium", call)
    monkeypatch.setattr(covers.museums, "candidates", museum)
    gateway_saying(
        monkeypatch,
        {"queries": ["lake"]},
        {"pick": 1, "reason": "Lake Geneva."},
        {"crop": 3, "reason": "Clear."},
    )
    covers.choose_cover("frankenstein", sheets_of=sheets_of)
    assert api.decision["chosen"]["pageUrl"].endswith("/1")
    assert "/fitting" not in dict(api.calls)


def test_busy_search_keeps_each_completed_query_and_never_records_a_miss(monkeypatch):
    api = Almonium([])
    searches = []

    def call(path, payload, **kwargs):
        if path == "/fitting":
            searches.extend(payload["queries"])
            if len(searches) == 2:
                raise covers.Busy("Later", 90)
        return api(path, payload, **kwargs)

    monkeypatch.setattr(covers, "almonium", call)
    monkeypatch.setattr(covers.museums, "candidates", lambda *args: ([], 0))
    gateway_saying(monkeypatch, *[{"queries": ["lake", "lake", "castle"]}] * 2)
    with pytest.raises(covers.Busy) as refused:
        covers.choose_cover("frankenstein")
    assert refused.value.retry_after == 90 and "/decisions" not in dict(api.calls)
    assert covers.choose_cover("frankenstein")["status"] == "NONE"
    assert searches == ["lake", "castle", "castle"]
    assert [path for path, _ in api.calls].count("/candidates") == 1


def test_rate_limited_images_stop_requests_to_that_host_and_leave_work_pending(monkeypatch):
    pytest.importorskip("PIL")
    api = Almonium([FRONTISPIECE, TITLE_PAGE])
    visits = []

    def limited(request, timeout):
        visits.append(request.full_url)
        raise HTTPError(request.full_url, 429, "Busy", {"Retry-After": "480"}, BytesIO())

    monkeypatch.setattr(covers, "urlopen", limited)
    monkeypatch.setattr(covers, "almonium", api)
    gateway_saying(monkeypatch, {"queries": ["lake"]})
    with pytest.raises(covers.Busy) as refused:
        covers.choose_cover("frankenstein")
    assert refused.value.retry_after == 480 and len(visits) == 1
    assert "/decisions" not in dict(api.calls)


def test_clock_schedules_only_stale_indexes_and_preserves_existing_waits(monkeypatch):
    from almonium_studio.catalog.models import MuseumIndex, WaitingJob
    from almonium_studio.jobs import waiting

    MuseumIndex.objects.create(source="met", count=2, records=b"")
    extras_tasks.queue_cover_maintenance()
    extras_tasks.queue_cover_maintenance()
    assert WaitingJob.objects.get(task=extras_tasks.refresh_museum.name).arguments == ["chicago"]
    assert WaitingJob.objects.filter(task=extras_tasks.find_missing_covers.name).count() == 1
    monkeypatch.setattr(covers, "pending", lambda: ["one", "two"])
    waiting.later(extras_tasks.choose_work_cover.name, ["two"], seconds=400, tries=3)
    extras_tasks.find_missing_covers.run()
    assert sorted(
        WaitingJob.objects.filter(task=extras_tasks.choose_work_cover.name).values_list(
            "tries", flat=True
        )
    ) == [0, 3]


@pytest.mark.parametrize("bad", [-1, 4, True, "1", None])
def test_undisplayed_crop_cannot_be_published(monkeypatch, bad):
    api = Almonium([FRONTISPIECE])
    monkeypatch.setattr(covers, "almonium", api)
    gateway_saying(
        monkeypatch, {"pick": 1, "reason": "Fits."}, {"crop": bad, "reason": "Looks good."}
    )
    with pytest.raises(covers.CoverError, match="unknown crop"):
        covers.choose_cover("frankenstein", sheets_of=sheets_of)
    assert "/decisions" not in dict(api.calls)


def test_no_legible_crop_skips_second_look_and_tries_the_next_candidate(monkeypatch):
    api = Almonium([TITLE_PAGE, FRONTISPIECE])
    monkeypatch.setattr(covers, "almonium", api)

    def previews(path, slug):
        return path.with_suffix(".crops.png"), ([] if "candidate-1" in path.name else [(0, 50)])

    monkeypatch.setattr(covers.cover_crops, "preview", previews)
    asked = gateway_saying(
        monkeypatch,
        {"pick": 1, "reason": "Looks good."},
        {"pick": 2, "reason": "Better."},
        {"crop": 1, "reason": "Clear."},
    )
    covers.choose_cover("frankenstein", sheets_of=sheets_of)
    assert [a["purpose"] for a in asked] == ["cover_choice", "cover_choice", "cover_check"]
    assert api.decision["chosen"] == FRONTISPIECE
    assert (api.decision["focusX"], api.decision["focusY"]) == (0, 50)
