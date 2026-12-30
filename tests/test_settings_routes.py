from __future__ import annotations

from almonium_studio.config.settings import PLAN_QUEUE, plan_task_routes


def test_nothing_is_routed_to_the_plan_queue_without_a_plan_seat():
    assert plan_task_routes("") == {}
    assert plan_task_routes("openai:gpt-5.6-terra") == {}


def test_a_plan_seat_sends_the_generating_tasks_to_the_host_worker():
    routes = plan_task_routes("codex:gpt-6-astra")

    assert set(routes) == {
        "almonium_studio.catalog.tasks.adapt_chapter_pilot",
        "almonium_studio.catalog.tasks.adapt_book",
        "almonium_studio.catalog.tasks.run_floor_probe",
        "almonium_studio.catalog.tasks.audit_edition_fidelity",
        # where judges are configured they are the chapter analysis
        "almonium_studio.catalog.tasks.analyze_edition_chapters",
        # a production mends chapters itself, through the adapter and the judges
        "almonium_studio.catalog.tasks.produce_edition",
        # and has a translation written and reviewed on the plans
        "almonium_studio.catalog.tasks.translate_edition_on_plan",
        "almonium_studio.catalog.tasks.review_edition_translation",
        # the marginal notes can be written on a plan too
        "almonium_studio.catalog.tasks.generate_chapter_glosses",
    }
    assert all(route == {"queue": PLAN_QUEUE} for route in routes.values())


def test_a_plan_judge_or_auditor_alone_also_sends_them_there():
    # the adaptation tasks judge and audit too, so the generator on the API is not enough
    assert plan_task_routes("", "claude-code:claude-opus-5-5,codex:gpt-6.1-sol", "")
    assert plan_task_routes("openai:gpt-5.6-terra", "", "openai:x, codex:gpt-6.1-sol:medium")
    assert plan_task_routes("", "openai:gpt-6.1-sol", "") == {}


def known_tasks():
    """The tasks a worker knows, by the names they are queued under (config/celery.py)."""

    from almonium_studio.config.celery import app

    app.loader.import_default_modules()
    return app.tasks


def test_the_routed_names_are_real_tasks():
    for name in plan_task_routes("claude-code:claude-opus-5-5"):
        assert name in known_tasks(), name


def test_a_bare_model_on_a_plan_sends_the_generating_tasks_to_the_host_worker():
    assert plan_task_routes("gpt-5.6-terra", plans="codex")
    assert plan_task_routes("gpt-5.6-terra", plans="") == {}


def test_each_step_with_a_model_alone_goes_to_the_host_worker_when_its_model_is_on_a_plan():
    from almonium_studio.config.settings import step_task_routes

    models = {
        "quality": "gpt-5.6-terra",
        "draft": "gpt-5.6-luna",
        "primary": "openai:gpt-5.6-luna",
        "escalation": "openai:gpt-5.6-terra",
        "metadata": "gpt-5.6-luna",
    }
    assert step_task_routes(models, plans="") == {}
    routed = {name.rsplit(".", 1)[1] for name in step_task_routes(models, plans="codex")}
    assert routed == {
        "translate_edition_inline",
        "prepare_translation",
        "translate_edition_metadata",
        "translate_reader_notes",
        "modernisation_advice",
        "detect_edition_metadata",
    }


def test_the_step_routed_names_are_real_tasks():
    from django.conf import settings

    from almonium_studio.config.settings import STEP_TASKS

    for names, _ in STEP_TASKS:
        for name in names:
            assert f"almonium_studio.catalog.tasks.{name}" in known_tasks()
    # and every route a setting names is a task a worker knows, wherever its code lives
    for name in settings.CELERY_TASK_ROUTES:
        assert name in known_tasks(), name


def test_a_single_question_goes_to_the_plan_workers_unless_a_queue_is_named_for_it():
    import subprocess
    import sys

    read = (
        "from almonium_studio.config import settings as s;"
        "print(s.CELERY_TASK_ROUTES['almonium_studio.catalog.tasks.answer_outside_request']['queue'])"
    )

    def queue(named):
        import os

        env = {**os.environ, "ASK_QUEUE": named}
        done = subprocess.run([sys.executable, "-c", read], env=env, capture_output=True, text=True)
        return done.stdout.strip()

    assert queue("") == PLAN_QUEUE
    assert queue("asks") == "asks"


def test_live_inference_never_joins_the_batch_consumer():
    import os
    import subprocess
    import sys

    read = "from almonium_studio.config import settings as s; print(s.LIVE_ASK_QUEUE)"

    def queue(asks, live):
        env = {**os.environ, "ASK_QUEUE": asks, "LIVE_ASK_QUEUE": live}
        done = subprocess.run([sys.executable, "-c", read], env=env, capture_output=True, text=True)
        return done.stdout.strip()

    assert queue("", "") == "asks-live"
    assert queue("asks", "") == "asks-live"
    assert queue("asks", "interactive") == "interactive"
    for batch in ("plans", "asks"):
        env = {**os.environ, "ASK_QUEUE": "asks", "LIVE_ASK_QUEUE": batch}
        result = subprocess.run(
            [sys.executable, "-c", read], env=env, capture_output=True, text=True
        )
        assert result.returncode != 0
        assert "dedicated inference worker" in result.stderr


def test_the_job_that_reads_an_upload_goes_to_the_studios_own_host_where_a_queue_is_named():
    import os
    import subprocess
    import sys

    read = (
        "from almonium_studio.config import settings as s;"
        "m = dict(quality='gpt-5.6-terra', draft='gpt-5.6-luna', primary='openai:gpt-5.6-luna',"
        " escalation='openai:gpt-5.6-terra', metadata='gpt-5.6-luna');"
        "r = s.step_task_routes(m, plans='codex');"
        "t = 'almonium_studio.catalog.tasks.';"
        "print(r[t + 'detect_edition_metadata']['queue'],"
        " r[t + 'translate_edition_metadata']['queue'])"
    )

    def queues(named):
        env = {**os.environ, "LOCAL_PLAN_QUEUE": named}
        done = subprocess.run([sys.executable, "-c", read], env=env, capture_output=True, text=True)
        return done.stdout.split()

    # unset, as on the owner's machine, where the plan worker has the disk
    assert queues("") == [PLAN_QUEUE, PLAN_QUEUE]
    # production: workers on another host take `plans` too, and have no upload to open
    assert queues("plans-local") == ["plans-local", PLAN_QUEUE]


def test_what_follows_a_change_of_text_has_a_queue_of_its_own_only_where_one_is_named():
    import os
    import subprocess
    import sys

    from almonium_studio.config.settings import TEXT_TASKS

    for name in TEXT_TASKS:
        assert f"almonium_studio.catalog.tasks.{name}" in known_tasks(), name

    read = (
        "from almonium_studio.config import settings as s;"
        "t = 'almonium_studio.catalog.tasks.';"
        "r = s.CELERY_TASK_ROUTES;"
        "print(*[r.get(t + n, {}).get('queue', '-') for n in s.TEXT_TASKS],"
        " r.get(t + 'publish_edition', {}).get('queue', '-'))"
    )

    def queues(named):
        env = {**os.environ, "TEXT_QUEUE": named}
        done = subprocess.run([sys.executable, "-c", read], env=env, capture_output=True, text=True)
        return done.stdout.split()

    # unset, as on the owner's machine: the ordinary queue, which is no route at all
    assert queues("") == ["-"] * (len(TEXT_TASKS) + 1)
    # production: the hosts that lend processors take it too; publishing stays at home
    assert queues("text") == ["text"] * len(TEXT_TASKS) + ["-"]


def test_a_worker_asked_to_take_jobs_first_tells_the_broker_so_on_each_of_its_queues():
    from kombu import Queue

    from almonium_studio.config.celery import prefer_this_worker

    plans = Queue("plans")
    asks = Queue("asks", consumer_arguments={"x-cancel-on-ha-failover": True})
    prefer_this_worker([plans, asks], 0)
    assert plans.consumer_arguments is None
    assert asks.consumer_arguments == {"x-cancel-on-ha-failover": True}

    prefer_this_worker([plans, asks], 10)
    assert plans.consumer_arguments == {"x-priority": 10}
    assert asks.consumer_arguments == {"x-cancel-on-ha-failover": True, "x-priority": 10}
