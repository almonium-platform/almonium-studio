"""Cut one module into several without changing a definition. usage: split.py <spec.py>  (from the tree root)

The spec names: SRC (path), OLD (its dotted name), PARTS {dotted module: (docstring, "names …")},
REST (the dotted module unlisted definitions go to; OLD keeps them where they are),
SHARED (names copied into every part that uses them, like `logger`), PIN (pin Celery task names),
FACADE (OLD becomes a package whose __init__ re-exports every name; no address is rewritten),
KEEP_STRINGS (paths whose dotted strings are left alone).
"""

import ast
import os
import re
import subprocess
import sys

spec = {}
exec(open(sys.argv[1]).read(), spec)
SRC, OLD, PARTS = spec["SRC"], spec["OLD"], spec["PARTS"]
REST = spec.get("REST", OLD)
SHARED = set(spec.get("SHARED", "").split())
PIN, FACADE = spec.get("PIN", False), spec.get("FACADE", False)
KEEP_STRINGS = tuple(spec.get("KEEP_STRINGS", ()))
ROOT = "src"
LAST = OLD.rsplit(".", 1)[1]


def path_of(module):
    return f"{ROOT}/{module.replace('.', '/')}.py"


text = open(SRC, encoding="utf-8").read()
lines = text.split("\n")
tree = ast.parse(text)
body = tree.body
docstring = ast.get_docstring(tree, clean=False)
start_at = 1 if docstring is not None else 0


def names_of(s):
    if hasattr(s, "name"):
        return [s.name]
    if isinstance(s, ast.Assign):
        return [t.id for t in s.targets if isinstance(t, ast.Name)]
    if isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Name):
        return [s.target.id]
    return []


# the header: everything before the first statement that is not an import
first = next(i for i in range(start_at, len(body)) if not isinstance(body[i], (ast.Import, ast.ImportFrom)))
for s in body[first:]:
    assert not isinstance(s, (ast.Import, ast.ImportFrom)), f"import below the header at line {s.lineno}"
header_start = body[start_at].lineno - 1 if first > start_at else None
header_end = body[first - 1].end_lineno if first > start_at else (body[0].end_lineno if docstring is not None else 0)
header = "\n".join(lines[header_start:header_end]) if header_start is not None else ""
if "from __future__ import annotations" not in header:
    header = "from __future__ import annotations\n" + header

# what the old module imported, by the name it is known under: for re-exports and patch addresses
imported = {}
for s in body[start_at:first]:
    if isinstance(s, ast.ImportFrom):
        for a in s.names:
            imported[a.asname or a.name] = (s.module, a.name)
    else:
        for a in s.names:
            imported[a.asname or a.name.split(".")[0]] = (None, a.name)

where = {}
for module, (_, names) in PARTS.items():
    for n in names.split():
        assert n not in where, n
        where[n] = module

blocks = []  # (names, text, node)
prev_end = header_end
for s in body[first:]:
    block = "\n".join(lines[prev_end : s.end_lineno]).strip("\n")
    blocks.append((names_of(s), block, s))
    prev_end = s.end_lineno
tail = "\n".join(lines[prev_end:]).strip()
assert not tail, f"text after the last statement: {tail[:80]}"

defined = {n for ns, _, _ in blocks for n in ns}
for n in where:
    assert n in defined, f"{n} is not defined in {SRC}"
home = {}
for ns, _, s in blocks:
    assert ns, f"a statement without a name at line {s.lineno}: move it by hand"
    dests = {where.get(n, REST) for n in ns if n not in SHARED}
    assert len(dests) <= 1, ns
    for n in ns:
        home[n] = dests.pop() if dests else None  # None: shared

modules = sorted(set(m for m in home.values() if m))
uses = {m: set() for m in modules}  # names of other parts a part uses
used_imports = {m: set() for m in modules}  # header names a part uses
content = {m: [] for m in modules}
shared_blocks = {n: b for ns, b, _ in blocks for n in ns if n in SHARED}
for ns, block, s in blocks:
    if all(n in SHARED for n in ns):
        continue
    m = home[ns[0]]
    if PIN and isinstance(s, ast.FunctionDef) and m != OLD:
        for d in s.decorator_list:
            if "shared_task" in ast.dump(d):
                pinned = f'name="{OLD}.{s.name}"'
                line = lines[d.lineno - 1]
                assert line.strip().startswith("@shared_task"), line
                if isinstance(d, ast.Call):
                    new = line.replace("@shared_task(", f"@shared_task({pinned}, " if (d.args or d.keywords) else f"@shared_task({pinned}", 1)
                else:
                    new = line.replace("@shared_task", f"@shared_task({pinned})", 1)
                assert block.count(line) == 1, line
                block = block.replace(line, new)
    content[m].append(block)
    for x in ast.walk(s):
        if isinstance(x, ast.Name):
            if x.id in home and x.id not in ns:
                uses[m].add(x.id)
            elif x.id in imported:
                used_imports[m].add(x.id)

# shared names: a part that uses one gets its own copy, above its first definition
for m in modules:
    for n in sorted(uses[m] & SHARED):
        content[m].insert(0, shared_blocks[n])
    uses[m] -= SHARED

# the parts must not import each other in a circle
needs = {m: {home[n] for n in uses[m]} - {m} for m in modules}
state = {}


def visit(m, trail):
    if state.get(m) == 1:
        loop = trail[trail.index(m) :] + [m]
        detail = []
        for a, b in zip(loop, loop[1:]):
            detail.append(f"{a} -> {b}: {sorted(n for n in uses[a] if home[n] == b)[:8]}")
        raise SystemExit("PARTS IMPORT EACH OTHER:\n  " + "\n  ".join(detail))
    if state.get(m) == 2:
        return
    state[m] = 1
    for d in sorted(needs[m]):
        visit(d, trail + [m])
    state[m] = 2


for m in modules:
    visit(m, [])

written = []
for m in modules:
    p = path_of(m)
    if FACADE and m != OLD:
        pass
    doc = docstring if m == OLD and not FACADE else (PARTS.get(m, ("", ""))[0] or None)
    cross = []
    by_module = {}
    for n in sorted(uses[m]):
        if home[n] != m:
            by_module.setdefault(home[n], []).append(n)
    for d, ns in sorted(by_module.items()):
        cross.append(f"from {d} import {', '.join(ns)}")
    parts = []
    if doc:
        parts.append(f'"""{doc}"""')
    parts.append(header)
    if cross:
        parts.append("\n".join(cross))
    out = "\n\n".join(parts) + "\n\n\n" + "\n\n\n".join(content[m]) + "\n"
    if p == SRC and not FACADE:
        pass
    else:
        assert not os.path.exists(p), f"{p} exists already"
    os.makedirs(os.path.dirname(p), exist_ok=True)
    written.append((p, out, m))

if FACADE:
    subprocess.run(["git", "rm", "-q", "--cached", SRC], check=True)
    os.remove(SRC)
    init = f"{ROOT}/{OLD.replace('.', '/')}/__init__.py"
    names = sorted(n for n, m in home.items() if m)
    out = []
    if docstring:
        out.append(f'"""{docstring}"""\n')
    by_module = {}
    for n in names:
        by_module.setdefault(home[n], []).append(n)
    for d, ns in sorted(by_module.items()):
        out.append(f"from {d} import (\n" + "".join(f"    {n},\n" for n in sorted(ns)) + ")")
    out.append("\n__all__ = [\n" + "".join(f'    "{n}",\n' for n in names) + "]\n")
    written.append((init, "\n".join(out), OLD))
elif not any(m == OLD for m in modules):
    subprocess.run(["git", "rm", "-q", SRC], check=True)

for p, out, m in written:
    open(p, "w", encoding="utf-8").write(out)
    subprocess.run(["git", "add", "-N", p], check=True)
print("parts:", ", ".join(f"{m.replace('almonium_studio.', '')}({len(content.get(m, []))})" for m in modules))

if FACADE:
    sys.exit(0)

# --- every address of a moved name, across the tree -------------------------------------------


def alias(module):
    pkg, last = module.rsplit(".", 2)[-2:]
    return f"{pkg}_{last}" if last == LAST else last


users = {}  # an imported name -> the parts that use it
for m in modules:
    for n in used_imports[m]:
        users.setdefault(n, set()).add(m)


def dest_of(name):
    """Where a name that was reached through the old module lives now, or where it is used."""
    if home.get(name):
        return [home[name]]
    if name in SHARED or name in imported:
        return sorted(users.get(name, ())) or [OLD if OLD in modules else None]
    return [None]


def patch_targets(name):
    """Every module that looks the name up in its own namespace: a fake has to be put in each.

    One module was one namespace, so one fake reached every user. A definition is looked up in its
    home by the code there, and in every part that imports it by the code of that part.
    """
    targets = [home[name]] if home.get(name) else []
    for m in modules:
        if (name in uses[m] or name in used_imports[m]) and m not in targets:
            targets.append(m)
    return targets or [None]


def object_home(name):
    """(module, name) of the object itself: a fake set on it (``x.delay``) is seen wherever it is used."""
    if home.get(name):
        return home[name], name
    if name in imported and imported[name][0]:
        return imported[name]
    if name in imported:  # a plain ``import x``: the module is its own address
        return "", name
    return None, name


def statement_span(text, line):
    """(first, last) lines of the smallest statement that covers a line, if it is a bare call."""
    best = None
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.stmt) and node.lineno - 1 <= line <= node.end_lineno - 1:
            if best is None or node.end_lineno - node.lineno < best.end_lineno - best.lineno:
                best = node
    if isinstance(best, ast.Expr) and isinstance(best.value, ast.Call):
        return best.lineno - 1, best.end_lineno - 1
    return None


flags = []
files = [f for f in subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard", "src", "tests", "lexicon"], capture_output=True, text=True).stdout.split("\n") if f.endswith(".py") and "/migrations/" not in f and os.path.exists(f)]
PKG = OLD.rsplit(".", 1)[0]
for f in files:
    s = open(f, encoding="utf-8").read()
    if LAST not in s:
        continue
    orig = s
    t = ast.parse(s)
    ls = s.split("\n")
    edits = []
    object_import = None
    for node in ast.walk(t):
        if not isinstance(node, ast.ImportFrom) or node.level:
            continue
        indent = ls[node.lineno - 1][: node.col_offset]
        trailing = ls[node.end_lineno - 1][node.end_col_offset :]
        if node.module == OLD:
            groups = {}
            for a in node.names:
                if home.get(a.name):
                    src = (home[a.name], a.name)
                elif a.name in imported and imported[a.name][0]:
                    src = imported[a.name]
                else:
                    flags.append(f"{f}:{node.lineno}: imports {a.name} from {OLD}, which is neither defined nor imported there")
                    src = (OLD, a.name)
                item = src[1] + (f" as {a.asname}" if a.asname else (f" as {a.name}" if src[1] != a.name else ""))
                groups.setdefault(src[0], []).append(item)
            new = [f"{indent}from {mod} import {', '.join(items)}{trailing if len(groups) == 1 else ''}" for mod, items in sorted(groups.items())]
            if trailing.strip() and len(groups) > 1:
                flags.append(f"{f}:{node.lineno}: a comment on a split import was dropped: {trailing.strip()}")
            edits.append((node.lineno - 1, node.end_lineno, new))
        elif node.module == PKG and any(a.name == LAST and not a.asname for a in node.names):
            object_import = (object_import or []) + [(node, indent, trailing)]
    copies = []  # (line, the text that was written, the texts the statement is repeated with)
    needed = set()

    def name_of(module):
        return alias(module) if module != OLD else LAST

    if object_import and f != SRC:
        for i, line in enumerate(ls):
            if re.match(r"\s*(from|import) ", line):
                continue

            # setattr(tasks, "NAME", …) and patch.object(tasks, "NAME", …): a fake put in a namespace
            def sub_obj(m, i=i):
                targets = patch_targets(m[3])
                if targets == [None]:
                    flags.append(f"{f}:{i + 1}: {LAST} patched at {m[3]}, which is not a name of {OLD}")
                    return m[0]
                needed.update(targets)
                written = [f'{m[1]}{name_of(d)},{m[2]}"{m[3]}"' for d in targets]
                if len(written) > 1:
                    copies.append((i, written[0], written[1:]))
                return written[0]

            line = re.sub(rf"((?:\(|^)\s*){LAST},(\s*)\"([A-Za-z_]\w*)\"", sub_obj, line)

            # tasks.NAME: the object itself
            def sub_attr(m, i=i):
                module, name = object_home(m[1])
                if module is None or (module not in modules and not home.get(m[1])):
                    ds = dest_of(m[1])
                    if ds == [None]:
                        flags.append(f"{f}:{i + 1}: {LAST}.{m[1]} is not a name of {OLD}")
                        return m[0]
                    module = ds[0]
                needed.add(module)
                return f"{name_of(module)}.{m[1]}"

            ls[i] = re.sub(rf"(?<![\w.\"'/]){LAST}\.([A-Za-z_]\w*)", sub_attr, line)
        body_text = "\n".join(ls)
        still = re.search(rf"(?<![\w.\"'/]){LAST}\b(?!\s*=)", re.sub(r"^\s*(from|import) .*$", "", body_text, flags=re.M))
        for node, indent, trailing in object_import:  # in any scope: lint takes out what a scope does not use
            keep = [a.name + (f" as {a.asname}" if a.asname else "") for a in node.names if a.name != LAST or still or OLD in needed]
            new = [f"{indent}from {PKG} import {', '.join(keep)}{trailing}"] if keep else []
            for d in sorted(needed - {OLD}):
                dp, dl = d.rsplit(".", 1)
                new.append(f"{indent}from {dp} import {dl}" + (f" as {alias(d)}" if alias(d) != dl else ""))
            edits.append((node.lineno - 1, node.end_lineno, new or [f"{indent}pass"]))

    if not f.startswith(KEEP_STRINGS):
        for i, line in enumerate(ls):
            if OLD not in line:
                continue

            def dotted(m, i=i):
                name, more = m[2], m[3]
                if more:  # "…tasks.publish_edition.delay": set on the object, seen everywhere
                    module, real = object_home(name)
                    if module is None:
                        flags.append(f"{f}:{i + 1}: the address {m[0]} names nothing in {OLD}")
                        return m[0]
                    return f"{m[1]}{module + '.' if module else ''}{real}{more}"
                targets = patch_targets(name)
                if targets == [None]:
                    flags.append(f"{f}:{i + 1}: the address {m[0]} names nothing in {OLD}")
                    return m[0]
                written = [f"{m[1]}{d}.{name}" for d in targets]
                if len(written) > 1:
                    copies.append((i, written[0], written[1:]))
                return written[0]

            ls[i] = re.sub(r"([\"'])" + re.escape(OLD) + r"\.([A-Za-z_][A-Za-z0-9_]*)((?:\.[A-Za-z_]\w*)*)", dotted, line)

    # a fake that has to be put in several namespaces: the statement is repeated for each
    text_now = "\n".join(ls)
    inserts = []
    for i, first, others in copies:
        span = statement_span(text_now, i)
        if span is None or "\n".join(ls[span[0] : span[1] + 1]).count(first) != 1:
            flags.append(f"{f}:{i + 1}: {first} has to be patched in {len(others)} more place(s) and is not a bare call: do it by hand: {others}")
            continue
        block = "\n".join(ls[span[0] : span[1] + 1])
        inserts.append((span[1] + 1, [block.replace(first, other) for other in others]))
    shift = []
    for at, blocks in sorted(inserts, reverse=True):
        ls[at:at] = [line for block in blocks for line in block.split("\n")]
        shift.append((at, sum(block.count("\n") + 1 for block in blocks)))
    for start, end, new in sorted(edits, reverse=True):
        move = sum(n for at, n in shift if at <= start)
        ls[start + move : end + move] = new
    s = "\n".join(ls)
    if s != orig:
        open(f, "w", encoding="utf-8").write(s)
for line in sorted(set(flags)):
    print("FLAG", line)
