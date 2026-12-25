#!/bin/bash
# Step 1, reproducible from any base: move the modules, pin the one task that moved, tidy.
set -e
V=/home/ok/Code/mine/almonium/almonium-studio/.venv/bin
python3 /tmp/refactor/move.py
python3 - <<'PY'
f="src/almonium_studio/levels/fidelity_audit.py"; s=open(f).read()
a="# A machine translation's findings come from translations/translation_review.py and share this queue."
assert a in s
s=s.replace(a,"# A machine translation's findings come from translations/translation_review.py and share this\n# queue.")
open(f,"w").write(s)
f="src/almonium_studio/alignment/sentence_alignment.py"; s=open(f).read()
a="@shared_task\ndef generate_sentence_preview("
assert a in s
s=s.replace(a,"# The name it was queued under before this module moved here: a job waiting in the queue, or\n# put there by a worker of the release before, names the task by it.\n@shared_task(name=\"almonium_studio.catalog.sentence_alignment.generate_sentence_preview\")\ndef generate_sentence_preview(")
open(f,"w").write(s)
PY
$V/ruff check --fix -q src tests || true
$V/ruff format -q src tests
$V/ruff check src tests | tail -30
# A test that builds its patch addresses from a prefix: the prefix becomes the project, the names get their package.
python3 - <<'PY'
import re, sys
sys.path.insert(0, "/tmp/refactor")
from layout import WHERE
f = "tests/catalog/test_production.py"; s = open(f).read()
assert 'CATALOG = "almonium_studio.catalog"' in s
s = s.replace('CATALOG = "almonium_studio.catalog"', 'STUDIO = "almonium_studio"').replace("{CATALOG}.", "{STUDIO}.")
assert "CATALOG" not in s
names = "|".join(sorted(WHERE, key=len, reverse=True))
s, n1 = re.subn(rf'(\{{STUDIO\}}\.|patch\(\s*")({names})\.', lambda m: f"{m[1]}{WHERE[m[2]]}.{m[2]}.", s)
s, n2 = re.subn(r'(\{STUDIO\}\.|patch\(\s*")(tasks|services|models|views|front_matter|metadata)\.', lambda m: f"{m[1]}catalog.{m[2]}.", s)
print("prefixed patch addresses:", n1, n2)
open(f, "w").write(s)
PY
$V/ruff format -q tests; $V/ruff check tests | tail -3
