#!/bin/bash
# Step 4: cut catalog/views.py by domain.
set -e
V=/home/ok/Code/mine/almonium/almonium-studio/.venv/bin
python3 /tmp/refactor/split.py /tmp/refactor/specs/views.py
$V/ruff check --fix -q src tests >/dev/null || true
python3 /tmp/refactor/tidy_imports.py src/almonium_studio/*/views.py src/almonium_studio/catalog/reader_views.py
$V/ruff check --fix -q src tests >/dev/null || true
$V/ruff format -q src tests
$V/ruff check src tests --output-format concise | tail -20
