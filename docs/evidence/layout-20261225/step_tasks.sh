#!/bin/bash
# Step 3: cut catalog/tasks.py by domain; every task keeps the name it is queued under.
set -e
V=/home/ok/Code/mine/almonium/almonium-studio/.venv/bin
python3 /tmp/refactor/split.py /tmp/refactor/specs/tasks.py
python3 - <<'PY'
import re
f = "tests/catalog/test_source_ingests.py"; s = open(f).read()
assert "alignment_tasks.PipelineRun" in s
s = s.replace("alignment_tasks.PipelineRun", "PipelineRun")
a = "from almonium_studio.catalog.models import Edition, SourceDownload, Work\n"
assert a in s
s = s.replace(a, "from almonium_studio.catalog.models import Edition, PipelineRun, SourceDownload, Work\n")
open(f, "w").write(s)
f = "src/almonium_studio/config/celery.py"; s = open(f).read()
a = 'app.conf.imports = ("almonium_studio.alignment.sentence_alignment",)\n'
assert a in s
s = s.replace(a, '''# The tasks live with what they do. Each keeps the name it had in catalog/tasks.py
# (``name=`` on its decorator): the routes in settings and the jobs waiting in a queue say it.
app.conf.imports = (
    "almonium_studio.alignment.sentence_alignment",
    "almonium_studio.alignment.tasks",
    "almonium_studio.dictionary.tasks",
    "almonium_studio.difficulty.tasks",
    "almonium_studio.extras.tasks",
    "almonium_studio.levels.tasks",
    "almonium_studio.productions.tasks",
    "almonium_studio.publishing.tasks",
    "almonium_studio.sources.tasks",
    "almonium_studio.spending.tasks",
    "almonium_studio.translations.tasks",
)
''')
open(f, "w").write(s)
PY
$V/ruff check --fix -q src tests >/dev/null || true
python3 /tmp/refactor/tasks_tests_fix.py
python3 /tmp/refactor/tidy_imports.py src/almonium_studio/*/tasks.py src/almonium_studio/publishing/gate.py src/almonium_studio/catalog/content_hashes.py
$V/ruff check --fix -q src tests >/dev/null || true
$V/ruff format -q src tests
$V/ruff check src tests --output-format concise | tail -20
