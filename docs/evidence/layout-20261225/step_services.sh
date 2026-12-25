#!/bin/bash
# Step 5: cut catalog/services.py by what each function does.
set -e
V=/home/ok/Code/mine/almonium/almonium-studio/.venv/bin
python3 /tmp/refactor/split.py /tmp/refactor/specs/services.py
$V/ruff check --fix -q src tests >/dev/null || true
python3 /tmp/refactor/tidy_imports.py src/almonium_studio/catalog/review_decisions.py src/almonium_studio/sources/intake.py src/almonium_studio/alignment/review.py src/almonium_studio/catalog/text_revisions.py src/almonium_studio/catalog/findings.py
$V/ruff check --fix -q src tests >/dev/null || true
$V/ruff format -q src tests
$V/ruff check src tests --output-format concise | tail -20
python3 - <<'PY'
f = "tests/catalog/test_production.py"; s = open(f).read()
a = 'patch("catalog.services.apply_fidelity_findings", apply)'
assert s.count(a) == 1
open(f, "w").write(s.replace(a, 'patch("catalog.findings.apply_fidelity_findings", apply)'))
PY
