"""Old rule (words in the error) against new rule (codes after the fill), on every production run.
Reads only; nothing is written. usage: compare.py   (PYTHONPATH=<tree>/src; DATABASE_URL, SECRET_KEY in the environment)"""
import copy, importlib, os, sys
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "almonium_studio.config.settings")
import django
django.setup()
from almonium_studio.catalog.models import PipelineRun
from almonium_studio.jobs import causes
from almonium_studio.jobs.causes import Cause
from almonium_studio.productions import production as P

migration = importlib.import_module("almonium_studio.catalog.migrations.0096_hold_causes")
OLD_CIRC = ("was started", "kept breaking", "Allowance used up", "Budget reached", "Network unreachable", "Left behind", "Nothing finished")
OLD_PROVIDER = ("Allowance used up", "Budget reached", "Network unreachable")
OLD_INT = ("Left behind",)
OLD_CLOSED = {"claude": "every Claude account is paused", "codex": "every Codex account is paused"}
runs = list(PipelineRun.objects.filter(processor_version=P.VERSION).only("id", "status", "error", "summary", "edition_id", "finished_at"))
print("production runs", len(runs))
by = {}
diff = 0; held_runs = 0; outcomes = 0; ans_diff = 0; filled = 0
for run in runs:
    by[run.status] = by.get(run.status, 0) + 1
    if run.status in ("queued", "running"):
        continue
    error = run.error or ""
    state = copy.deepcopy(run.summary) if isinstance(run.summary, dict) else {}
    filled += bool(migration.fill(state, error, run.status == "failed"))
    run.summary = state
    if run.status == "failed":
        held_runs += 1
        new = P.held_for(run)
        checks = {
            "any": (any(w in error for w in OLD_CIRC), bool(new & P.CIRCUMSTANTIAL_HOLDS)),
            "allowance": (any(w in error for w in OLD_PROVIDER), bool(new & P.PROVIDER_HOLDS)),
            "interrupted": (any(w in error for w in OLD_INT), bool(new & P.INTERRUPTION_HOLDS)),
            "claude closed": (OLD_CLOSED["claude"] in error, Cause.CLAUDE_CLOSED in new),
            "codex closed": (OLD_CLOSED["codex"] in error, Cause.CODEX_CLOSED in new),
        }
        for name, (old, now) in checks.items():
            if old != now:
                diff += 1
                print("DIFF", name, run.id, old, now, error[:200])
    # _answered: per target outcome
    said_nothing_old = [w for w in OLD_CIRC if w != "kept breaking"]
    for target, outcome in (state.get("outcomes") or {}).items():
        if not outcome:
            continue
        outcomes += 1
        reasons = " ".join(outcome.get("reasons") or [])
        old = not any(w in reasons for w in said_nothing_old)
        now = not causes.known(outcome.get("causes")) & (P.CIRCUMSTANTIAL_HOLDS - {Cause.BROKEN})
        if old != now:
            ans_diff += 1
            print("ANSWERED DIFF", run.id, target, old, now, reasons[:200])
print("by status", by)
print("finished runs the fill would change", filled)
print("failed productions compared", held_runs, "differences", diff)
print("outcomes compared", outcomes, "differences", ans_diff)
