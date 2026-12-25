"""Write the causes of a hold into the productions that ended before holds recorded them.

Until this release a production's hold was told apart by words in its sentences. What starts
held books again now reads codes (``jobs/causes.py``), so the finished productions get theirs
once, here, from the words they were written with. Productions under way are not touched:
their own steps write the codes when they hold.
"""

from django.db import migrations

VERSION = "production-v1"
# the words each cause was known by when these productions were held
WORDS = {
    "restarted": "was started",
    "broken": "kept breaking",
    "allowance": "Allowance used up",
    "budget": "Budget reached",
    "network": "Network unreachable",
    "left_behind": "Left behind",
    "timed_out": "Nothing finished",
    "claude_closed": "every Claude account is paused",
    "codex_closed": "every Codex account is paused",
}


def named(text: str) -> list[str]:
    return sorted(cause for cause, words in WORDS.items() if words in (text or ""))


def fill(summary: dict, error: str, failed: bool) -> bool:
    """Add the codes to one production's state; whether anything was added."""

    changed = False
    for outcome in (summary.get("outcomes") or {}).values():
        if outcome.get("outcome") == "held" and "causes" not in outcome:
            outcome["causes"] = named(" ".join(outcome.get("reasons") or []))
            changed = True
    if failed and "held_for" not in summary:
        summary["held_for"] = named(error)
        changed = True
    return changed


def write_causes(apps, schema_editor):
    PipelineRun = apps.get_model("catalog", "PipelineRun")
    finished = PipelineRun.objects.filter(processor_version=VERSION).exclude(
        status__in=("queued", "running")
    )
    for run in finished.only("id", "status", "error", "summary").iterator(chunk_size=50):
        summary = run.summary
        if isinstance(summary, dict) and fill(summary, run.error, run.status == "failed"):
            # only the state, and only if the run is still finished: nothing else is written
            PipelineRun.objects.filter(pk=run.pk).exclude(status__in=("queued", "running")).update(
                summary=summary
            )


class Migration(migrations.Migration):
    dependencies = [("catalog", "0095_merge_book_summary_calls_cut_off")]

    operations = [migrations.RunPython(write_causes, migrations.RunPython.noop)]
