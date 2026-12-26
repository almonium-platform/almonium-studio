"""Every row lock is the light one (AGENTS.md, "Working agreement").

`select_for_update()` takes PostgreSQL's strongest row lock, the one meant for deleting the
row or changing its key. Django checks foreign keys when a transaction commits, and that check
needs the parent row: under the strong lock a job that only wrote a result for a book waited,
at its commit, for whoever held the book, who was waiting for the result's row. PostgreSQL
aborted one of the two (26 December 2026). `no_key=True` keeps two writers of a row apart and
lets the commit through. The tests run on SQLite, which takes no row locks, so the rule is held
here, on the source.
"""

from __future__ import annotations

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"


def _strong_locks(source: str) -> list[int]:
    return [
        node.lineno
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "select_for_update"
        and not any(
            keyword.arg == "no_key"
            and isinstance(keyword.value, ast.Constant)
            and keyword.value.value is True
            for keyword in node.keywords
        )
    ]


def test_every_row_lock_lets_a_commit_check_its_keys():
    strong = [
        f"{path.relative_to(SRC)}:{line}"
        for path in sorted(SRC.rglob("*.py"))
        for line in _strong_locks(path.read_text())
    ]
    assert not strong, "select_for_update without no_key=True: " + ", ".join(strong)


def test_the_finder_finds_a_strong_lock():
    assert _strong_locks("Book.objects.select_for_update().get(pk=1)") == [1]
    assert _strong_locks('rows.select_for_update(of=("self",), no_key=False)') == [1]
    assert _strong_locks("rows.select_for_update(skip_locked=True, no_key=True)") == []
