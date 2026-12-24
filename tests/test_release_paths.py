"""A push releases production only when it changes what the image is built from."""

import re
from fnmatch import fnmatch
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _release_paths() -> list[str]:
    workflow = (ROOT / ".github/workflows/prod-pipeline.yaml").read_text()
    listed = workflow.split("    paths:\n", 1)[1]
    paths = []
    for line in listed.splitlines():
        if not line.startswith("      - "):
            break
        paths.append(line.removeprefix("      - ").strip().strip('"'))
    return paths


def _released(path: str) -> bool:
    return any(fnmatch(path, pattern) for pattern in _release_paths())


def test_everything_the_image_copies_releases_production():
    dockerfile = (ROOT / "Dockerfile").read_text()
    copied = [
        source
        for line in re.findall(r"^COPY (?!--from)(.+)$", dockerfile, flags=re.MULTILINE)
        for source in line.split()[:-1]
    ]
    assert copied  # the Dockerfile still copies the checkout in

    for source in copied:
        inside = f"{source}/some/file.py" if (ROOT / source).is_dir() else source
        assert _released(inside), f"{source} is copied into the image and releases nothing"
    assert _released("Dockerfile") and _released(".dockerignore")


def test_what_the_image_does_not_hold_releases_nothing():
    for path in (
        "docs/RUNBOOK.md",
        "tests/catalog/test_production.py",
        "lexicon/answer_wanted.py",
        "calibration/fixtures/one.json",
        "AGENTS.md",
    ):
        assert not _released(path), path
