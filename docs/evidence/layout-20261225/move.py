"""Move catalog modules into domain packages and rewrite every address. Run from the tree's root."""
import ast, os, re, subprocess, sys
sys.path.insert(0, "/tmp/refactor")
from layout import PACKAGES, WHERE
ROOT = "src/almonium_studio"
for m in WHERE:
    assert os.path.exists(f"{ROOT}/catalog/{m}.py"), m
names = "|".join(sorted(WHERE, key=len, reverse=True))
DOTTED = re.compile(rf"almonium_studio\.catalog\.({names})\b")
PATH = re.compile(rf"(?<![\w.-])(src/almonium_studio/)?catalog/({names})\.py\b")
BARE = re.compile(rf"(?<![\w./-])catalog\.({names})\b")
REL = re.compile(r"^(\s*)from \.(\w*) import", re.M)

def files():
    out = subprocess.run(["git", "ls-files"], capture_output=True, text=True, check=True).stdout.split("\n")
    for f in out:
        if not f or f.startswith(("calibration/", "lexicon/out/", "docs/CHANGELOG.md", "docs/evidence/")):
            continue
        if f.endswith((".py", ".md", ".txt", ".yaml", ".yml", ".toml", ".html", ".sh", ".j2")) or f in ("plan-manage", "plan-env", "plan-service", "plan-worker", "Dockerfile", "asks-tunnel", "asks-for-production"):
            yield f

def split_from_catalog(text):
    """`from almonium_studio.catalog import a, b` becomes one statement per package."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return text
    lines = text.split("\n")
    edits = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module == "almonium_studio.catalog":
            if not any(a.name in WHERE for a in node.names):
                continue
            span = "\n".join(lines[node.lineno - 1:node.end_lineno])
            tail = lines[node.end_lineno - 1][node.end_col_offset:]
            assert "#" not in span.replace(tail, "") or node.lineno == node.end_lineno, (span)
            comment = tail if tail.strip().startswith("#") else ""
            if node.lineno != node.end_lineno:
                assert "#" not in span, span
            indent = lines[node.lineno - 1][:node.col_offset]
            groups = {}
            for a in node.names:
                groups.setdefault(WHERE.get(a.name, "catalog"), []).append(a.name + (f" as {a.asname}" if a.asname else ""))
            new = [f"{indent}from almonium_studio.{pkg} import {', '.join(items)}{comment}" for pkg, items in sorted(groups.items())]
            assert lines[node.lineno - 1][:node.col_offset].strip() == "", lines[node.lineno - 1]
            edits.append((node.lineno - 1, node.end_lineno, new))
    for start, end, new in sorted(edits, reverse=True):
        lines[start:end] = new
    return "\n".join(lines)

changed = 0
for f in files():
    text = open(f, encoding="utf-8").read()
    new = text
    if f.endswith(".py"):
        if os.path.dirname(f) == f"{ROOT}/catalog":
            new = REL.sub(lambda m: f"{m[1]}from almonium_studio.catalog{'.' + m[2] if m[2] else ''} import", new)
        new = split_from_catalog(new)
    new = DOTTED.sub(lambda m: f"almonium_studio.{WHERE[m[1]]}.{m[1]}", new)
    new = PATH.sub(lambda m: f"{m[1] or ''}{WHERE[m[2]]}/{m[2]}.py", new)
    if f.endswith(".md"):
        new = BARE.sub(lambda m: f"{WHERE[m[1]]}.{m[1]}", new)
    if new != text:
        open(f, "w", encoding="utf-8").write(new)
        changed += 1
for pkg, (doc, mods) in PACKAGES.items():
    os.makedirs(f"{ROOT}/{pkg}", exist_ok=True)
    open(f"{ROOT}/{pkg}/__init__.py", "w").write(f'"""{doc}"""\n')
    subprocess.run(["git", "add", f"{ROOT}/{pkg}/__init__.py"], check=True)
    for m in mods.split():
        subprocess.run(["git", "mv", f"{ROOT}/catalog/{m}.py", f"{ROOT}/{pkg}/{m}.py"], check=True)
print("files rewritten", changed, "modules moved", len(WHERE))
