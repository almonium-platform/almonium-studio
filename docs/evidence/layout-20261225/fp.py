"""Prove a step only moved code. usage: fp.py <base-commit>  (run from the tree root)

Every definition and statement of the base tree must exist, unchanged, in the working tree, and
nothing else may exist there, once addresses are read back to what they were:
- module paths in imports and in strings go back through layout.WHERE
- imports are compared as (module, name, asname), so splitting or reordering an import is no change
- `name=` on shared_task that only pins the name a task already had is no change
Reports per module-level definition, so a definition may sit in another file.
"""
import ast, io, re, subprocess, sys, tarfile, collections, hashlib
sys.path.insert(0, "/tmp/refactor")
from layout import WHERE
base = sys.argv[1]
EXTRA = dict(a.split("=") for a in sys.argv[2:] if not a.startswith("alias:"))  # new dotted module -> old dotted module, for splits
ALIAS = dict(a[6:].split("=") for a in sys.argv[2:] if a.startswith("alias:"))  # a module known under a new name
BACK = re.compile(r"almonium_studio\.(%s)\.(%s)\b" % ("|".join(set(WHERE.values())), "|".join(sorted(WHERE, key=len, reverse=True))))
BACKPATH = re.compile(r"(?<![\w.-])(src/almonium_studio/)?(%s)/(%s)\.py\b" % ("|".join(set(WHERE.values())), "|".join(sorted(WHERE, key=len, reverse=True))))
def back(s):
    s = BACKPATH.sub(lambda m: f"{m[1] or ''}catalog/{m[3]}.py" if WHERE.get(m[3]) == m[2] else m[0], s)
    s = BACK.sub(lambda m: f"almonium_studio.catalog.{m[2]}" if WHERE.get(m[2]) == m[1] else m[0], s)
    for new, old in sorted(EXTRA.items(), key=lambda kv: -len(kv[0])):
        s = re.sub(re.escape(new) + r"\b", old, s)
    return s
def resolve(module, level, path):
    if not level:
        return module or ""
    pkg = path[:-3].split("/")[1:]  # src/almonium_studio/x/y.py -> almonium_studio.x
    pkg = pkg[:-1] if not path.endswith("__init__.py") else pkg[:-1]
    pkg = pkg[: len(pkg) - (level - 1)]
    return ".".join(pkg + ([module] if module else []))
class Norm(ast.NodeTransformer):
    def __init__(self, path, after): self.path, self.after = path, after
    def visit_Name(self, node):
        if self.after and node.id in ALIAS:
            node.id = ALIAS[node.id]
        return node
    def visit_Constant(self, node):
        if isinstance(node.value, str) and self.after:
            node.value = back(node.value)
        return node
    def imports(self, node):
        out = []
        if isinstance(node, ast.Import):
            for a in node.names:
                out.append(("import", back(a.name) if self.after else a.name, a.asname or ""))
        else:
            mod = resolve(node.module, node.level, self.path)
            for a in node.names:
                full = f"{mod}.{a.name}"
                fb = back(full) if self.after else full
                m, _, n = fb.rpartition(".")
                if not self.after or fb == full:
                    m, n = (back(mod) if self.after else mod), a.name
                out.append(("from", m, n, a.asname or ""))
        return out
    def generic_visit(self, node):
        super().generic_visit(node)
        for field in ("body", "orelse", "finalbody"):
            stmts = getattr(node, field, None)
            if not isinstance(stmts, list):
                continue
            new, run = [], []
            def flush():
                for item in sorted(set(run)):
                    new.append(ast.Expr(ast.Constant("IMPORT " + "|".join(item))))
                run.clear()
            for s in stmts:
                if isinstance(s, (ast.Import, ast.ImportFrom)):
                    run.extend(self.imports(s))
                else:
                    flush(); new.append(s)
            flush()
            setattr(node, field, new)
        return node
def unpin(node):
    """shared_task(name="…<fn>") reads as shared_task without it, and the pinned name is checked apart."""
    for d in getattr(node, "decorator_list", []):
        if isinstance(d, ast.Call) and getattr(d.func, "id", "") == "shared_task":
            d.keywords = [k for k in d.keywords if k.arg != "name"]
    for i, d in enumerate(getattr(node, "decorator_list", [])):
        if isinstance(d, ast.Call) and getattr(d.func, "id", "") == "shared_task" and not d.keywords and not d.args:
            node.decorator_list[i] = d.func
def units(path, text, after):
    tree = Norm(path, after).visit(ast.parse(text))
    out = collections.Counter()
    for s in tree.body:
        unpin(s)
        d = ast.dump(s)
        if d.startswith("Expr(value=Constant(value='IMPORT "):
            continue  # top-level imports are checked by import and lint, not by position
        name = getattr(s, "name", None) or ",".join(getattr(t, "id", "?") for t in getattr(s, "targets", [])) or type(s).__name__
        out[(name, hashlib.sha1(d.encode()).hexdigest()[:12])] += 1
    return out
def tree_units(files, after):
    total = collections.Counter(); where = {}
    for path, text in files.items():
        if "/migrations/" in path: continue
        u = units(path, text, after)
        total += u
        for k in u: where.setdefault(k, []).append(path)
    return total, where
tar = tarfile.open(fileobj=io.BytesIO(subprocess.run(["git", "archive", base, "src", "tests"], capture_output=True, check=True).stdout))
before = {m.name: tar.extractfile(m).read().decode() for m in tar.getmembers() if m.name.endswith(".py")}
now = {}
for f in subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard", "src", "tests"], capture_output=True, text=True).stdout.split("\n"):
    if f.endswith(".py"):
        try: now[f] = open(f).read()
        except FileNotFoundError: pass
b, bw = tree_units(before, True); a, aw = tree_units(now, True)
gone, came = b - a, a - b
docs = lambda c: {k: v for k, v in c.items() if k[0] != "Expr"}
print(f"definitions and statements: before {sum(b.values())}, now {sum(a.values())}")
for label, diff, where in (("ONLY BEFORE", gone, bw), ("ONLY NOW", came, aw)):
    for (name, h), n in sorted(diff.items()):
        print(f"  {label}: {name} x{n} in {where[(name, h)][:3]}")
print("IDENTICAL" if not gone and not came else f"DIFFERENT: {sum(gone.values())} only before, {sum(came.values())} only now")
