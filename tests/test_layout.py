"""The layout of the code holds (docs/LAYOUT.md).

Two things a move can break without a test noticing: two modules that come to import each other
while they load, which fails only for the process that happens to load them in the wrong order,
and a task that takes the name of its new file, which a route in the settings then no longer
finds.
"""

from __future__ import annotations

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"
QUEUED_UNDER = "almonium_studio.catalog."


def _modules() -> dict[str, Path]:
    found = {}
    for path in (SRC / "almonium_studio").rglob("*.py"):
        if "migrations" in path.parts:
            continue
        name = ".".join(path.relative_to(SRC).with_suffix("").parts)
        found[name.removesuffix(".__init__")] = path
    return found


def _loaded_with(statements):
    """The import statements that run when a module loads: not the ones inside a function."""

    for statement in statements:
        if isinstance(statement, ast.Import | ast.ImportFrom):
            yield statement
        elif isinstance(statement, ast.If) and "TYPE_CHECKING" not in ast.dump(statement.test):
            yield from _loaded_with(statement.body)
            yield from _loaded_with(statement.orelse)
        elif isinstance(statement, ast.Try):
            yield from _loaded_with(statement.body)
            for handler in statement.handlers:
                yield from _loaded_with(handler.body)


def _imports(name: str, path: Path, modules: dict[str, Path]) -> set[str]:
    needed = set()
    for statement in _loaded_with(ast.parse(path.read_text(encoding="utf-8")).body):
        if isinstance(statement, ast.Import):
            needed.update(alias.name for alias in statement.names)
            continue
        base = statement.module or ""
        if statement.level:
            package = name.split(".") if path.name == "__init__.py" else name.split(".")[:-1]
            package = package[: len(package) - (statement.level - 1)]
            base = ".".join(package + ([statement.module] if statement.module else []))
        for alias in statement.names:
            needed.add(f"{base}.{alias.name}" if f"{base}.{alias.name}" in modules else base)
    return {module for module in needed if module in modules} - {name}


def _circles(graph: dict[str, set[str]]) -> list[list[str]]:
    """The groups of modules that reach each other (Tarjan), without recursion."""

    index: dict[str, int] = {}
    low: dict[str, int] = {}
    on_stack: set[str] = set()
    stack: list[str] = []
    groups: list[list[str]] = []
    for root in graph:
        if root in index:
            continue
        work = [(root, iter(sorted(graph[root])))]
        index[root] = low[root] = len(index)
        stack.append(root)
        on_stack.add(root)
        while work:
            node, rest = work[-1]
            for nxt in rest:
                if nxt not in index:
                    index[nxt] = low[nxt] = len(index)
                    stack.append(nxt)
                    on_stack.add(nxt)
                    work.append((nxt, iter(sorted(graph[nxt]))))
                    break
                if nxt in on_stack:
                    low[node] = min(low[node], index[nxt])
            else:
                work.pop()
                if work:
                    low[work[-1][0]] = min(low[work[-1][0]], low[node])
                if low[node] == index[node]:
                    group = []
                    while True:
                        member = stack.pop()
                        on_stack.discard(member)
                        group.append(member)
                        if member == node:
                            break
                    if len(group) > 1:
                        groups.append(sorted(group))
    return groups


def test_no_modules_import_each_other_while_they_load():
    modules = _modules()
    graph = {name: _imports(name, path, modules) for name, path in modules.items()}

    assert _circles(graph) == []


def test_the_circle_finder_finds_a_circle():
    graph = {"a": {"b"}, "b": {"c"}, "c": {"a"}, "d": {"a"}}

    assert _circles(graph) == [["a", "b", "c"]]


def test_every_task_is_queued_under_a_name_that_does_not_follow_its_file():
    """A task says its name (``name=`` on its decorator): the routes and the queues know it by it.

    Left to Celery, a task in ``levels/tasks.py`` would be ``almonium_studio.levels.tasks.…``,
    and the route that sends it to the plan workers would name a task that does not exist.
    """

    from almonium_studio.config.celery import app

    app.loader.import_default_modules()
    ours = sorted(name for name in app.tasks if name.startswith("almonium_studio."))

    assert len(ours) >= 56
    assert [name for name in ours if not name.startswith(QUEUED_UNDER)] == []
