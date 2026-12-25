#!/bin/bash
# Rebuild the whole series on origin/develop as it stands, proving each step. Stops on anything unexpected.
set -euo pipefail
cd /home/ok/Code/mine/almonium/almonium-studio-refactor
V=/home/ok/Code/mine/almonium/almonium-studio/.venv/bin
DOCS=${DOCS:-4ef0b5c}
git fetch -q origin
git reset -q --hard origin/develop && git clean -fdq src tests docs
BASE=$(git rev-parse --short HEAD); echo "base $BASE"
rm -rf /tmp/refactor/basesrc3 && mkdir -p /tmp/refactor/basesrc3 && git archive origin/develop src manage.py | tar -x -C /tmp/refactor/basesrc3
only_expected() { # stdin: fp output; fails when application code differs beyond what a split adds
  if grep "src/" | grep -v "ONLY NOW: Expr x1\|ONLY NOW: logger\|ONLY NOW: __all__\|config/celery.py" ; then echo "UNEXPECTED DIFFERENCE"; return 1; fi
}
/tmp/refactor/step_move.sh > /tmp/refactor/rb-move.log 2>&1; tail -n 1 /tmp/refactor/rb-move.log
python3 /tmp/refactor/fp.py origin/develop | only_expected
git add -- src tests docs lexicon/tests/test_writer_preparation.py AGENTS.md backup/unfinished.py plan-service pyproject.toml
test -z "$(git status --short | grep -v '^[MARD]  ' || true)"
git commit -q -F /tmp/refactor/m-ec79007.txt
python3 /tmp/refactor/split.py /tmp/refactor/specs/models.py > /tmp/refactor/rb-models.log; $V/ruff check --fix -q src tests >/dev/null || true; $V/ruff format -q src tests
python3 /tmp/refactor/fp.py HEAD | only_expected
git add -A -- src tests; git commit -q -F /tmp/refactor/m-b2b36ee.txt
/tmp/refactor/step_tasks.sh > /tmp/refactor/rb-tasks.log 2>&1; ! grep -q "^FLAG" /tmp/refactor/rb-tasks.log || { grep "^FLAG" /tmp/refactor/rb-tasks.log | grep -v "test_source_ingests.py.*tasks.PipelineRun" && exit 1 || true; }
python3 /tmp/refactor/fp.py HEAD $(cat /tmp/refactor/fp-tasks-args.txt) | only_expected
git add -A -- src tests; git commit -q -F /tmp/refactor/m-257576c.txt
/tmp/refactor/step_views.sh > /tmp/refactor/rb-views.log 2>&1; ! grep -q "^FLAG" /tmp/refactor/rb-views.log || { cat /tmp/refactor/rb-views.log; exit 1; }
python3 /tmp/refactor/fp.py HEAD $(cat /tmp/refactor/fp-views-args.txt) | only_expected
git add -A -- src tests; git commit -q -F /tmp/refactor/m-08e3374.txt
/tmp/refactor/step_services.sh > /tmp/refactor/rb-services.log 2>&1; ! grep -q "^FLAG" /tmp/refactor/rb-services.log || { cat /tmp/refactor/rb-services.log; exit 1; }
python3 /tmp/refactor/fp.py HEAD $(cat /tmp/refactor/fp-services-args.txt) | only_expected
git add -A -- src tests; git commit -q -F /tmp/refactor/m-57a8488.txt
git cherry-pick $DOCS > /tmp/refactor/rb-docs.log 2>&1 || {
  test "$(git status --short | grep '^UU\|^AA\|^DU\|^UD' | awk '{print $2}')" = "docs/CHANGELOG.md" || { echo "DOCS CONFLICT"; git status --short | grep "^U\|^AA"; exit 2; }
  python3 /tmp/refactor/resolve_changelog.py && git add docs/CHANGELOG.md && git -c core.editor=true cherry-pick --continue > /dev/null
}
echo "== whole series, base to final"
python3 /tmp/refactor/fp.py origin/develop $(cat /tmp/refactor/fp-tasks-args.txt) $(cat /tmp/refactor/fp-views-args.txt) $(cat /tmp/refactor/fp-services-args.txt) | only_expected
$V/ruff check src tests | tail -n 1; $V/ruff format --check src tests | tail -n 1
python3 /tmp/refactor/cycles.py src | head -n 1
(cd /tmp/refactor/basesrc3 && PYTHONPATH=$PWD/src $V/python /tmp/refactor/surface.py /tmp/refactor/surface-b3.json 2>/dev/null | tail -n 1)
export PYTHONPATH=$PWD/src
$V/python /tmp/refactor/surface.py /tmp/refactor/surface-f3.json 2>/dev/null | tail -n 1
python3 - <<'PY'
import json, sys
a = json.load(open('/tmp/refactor/surface-b3.json')); b = json.load(open('/tmp/refactor/surface-f3.json'))
bad = []
for k in a:
    if a[k] == b[k] or k == "module_count": continue
    if k == "openapi":
        sa = json.dumps(a[k], sort_keys=True); sb = json.dumps(b[k], sort_keys=True)
        for old, new in (("catalog/covers.py", "extras/covers.py"), ("catalog/sync.py", "publishing/sync.py")): sa = sa.replace(old, new)
        if sa == sb: continue
    bad.append(k)
print("surface: same" if not bad else f"SURFACE DIFFERS: {bad}")
sys.exit(1 if bad else 0)
PY
$V/python manage.py makemigrations --check --dry-run 2>&1 | tail -n 1
$V/python manage.py check 2>&1 | tail -n 1
$V/python -c "
from almonium_studio.config.celery import app
app.loader.import_default_modules()
n = len([n for n in app.tasks if n.startswith('almonium')]); print('a worker registers', n, 'tasks'); assert n == 56"
echo "REBUILT on $BASE: $(git rev-parse --short HEAD)"
