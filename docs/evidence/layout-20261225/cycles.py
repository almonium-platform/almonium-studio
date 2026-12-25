"""Import-time cycles among the project's modules: usage cycles.py <src-dir>. Top-level imports only."""
import ast, os, sys
root = sys.argv[1]
mods = {}
for d, _, fs in os.walk(os.path.join(root, "almonium_studio")):
    if "migrations" in d or "__pycache__" in d: continue
    for f in fs:
        if f.endswith(".py"):
            p = os.path.join(d, f)
            name = os.path.relpath(p, root)[:-3].replace("/", ".")
            if name.endswith(".__init__"): name = name[:-9]
            mods[name] = p
def top_imports(tree):
    def walk(stmts):
        for s in stmts:
            if isinstance(s, (ast.Import, ast.ImportFrom)): yield s
            elif isinstance(s, ast.If):
                if "TYPE_CHECKING" in ast.dump(s.test): continue
                yield from walk(s.body); yield from walk(s.orelse)
            elif isinstance(s, ast.Try):
                yield from walk(s.body)
                for h in s.handlers: yield from walk(h.body)
    return walk(tree.body)
graph = {}
for name, p in mods.items():
    deps = set()
    for s in top_imports(ast.parse(open(p).read())):
        if isinstance(s, ast.Import):
            for a in s.names:
                if a.name in mods: deps.add(a.name)
        else:
            base = s.module or ""
            if s.level:
                pkg = name.split(".") if p.endswith("__init__.py") else name.split(".")[:-1]
                pkg = pkg[: len(pkg) - (s.level - 1)]
                base = ".".join(pkg + ([s.module] if s.module else []))
            for a in s.names:
                if f"{base}.{a.name}" in mods: deps.add(f"{base}.{a.name}")
                elif base in mods: deps.add(base)
    graph[name] = deps - {name}
# Tarjan
index, low, stack, on, out, i = {}, {}, [], set(), [], [0]
sys.setrecursionlimit(10000)
def strong(v):
    index[v] = low[v] = i[0]; i[0] += 1; stack.append(v); on.add(v)
    for w in graph[v]:
        if w not in index: strong(w); low[v] = min(low[v], low[w])
        elif w in on: low[v] = min(low[v], index[w])
    if low[v] == index[v]:
        comp = []
        while True:
            w = stack.pop(); on.discard(w); comp.append(w)
            if w == v: break
        if len(comp) > 1: out.append(sorted(comp))
for v in graph:
    if v not in index: strong(v)
print(f"{len(mods)} modules, {len(out)} import-time cycle group(s)")
for comp in out: print("  ", " ".join(comp))
if "--packages" in sys.argv:
    pk = {}
    for m, deps in graph.items():
        a = m.split(".")[1] if "." in m else m
        for d in deps:
            b = d.split(".")[1] if "." in d else d
            if a != b: pk.setdefault(a, {}).setdefault(b, 0); pk[a][b] += 1
    for a in sorted(pk): print(f"  {a} -> " + ", ".join(f"{b}({n})" for b, n in sorted(pk[a].items())))
