"""Broad, non-reraising handlers around ORM calls, in functions that are called by name from inside an atomic block somewhere."""
import ast, pathlib, sys
root = pathlib.Path(sys.argv[1])
def is_atomic(w): return any("atomic" in ast.unparse(i.context_expr) for i in w.items)
trees = {}
for path in sorted(root.rglob("*.py")):
    if "migrations" in path.parts: continue
    trees[path] = ast.parse(path.read_text())
called = set()
for path, tree in trees.items():
    for node in ast.walk(tree):
        bodies = []
        if isinstance(node, ast.With) and is_atomic(node): bodies = node.body
        if isinstance(node, (ast.FunctionDef,)) and any("atomic" in ast.unparse(d) for d in node.decorator_list): bodies = node.body
        for b in bodies:
            for n in ast.walk(b):
                if isinstance(n, ast.Call):
                    f = n.func
                    called.add(f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", ""))
ORM = (".save(", ".objects.", ".update(", ".create(", ".delete(", "bulk_", "get_or_create", "update_or_create")
for path, tree in trees.items():
    for fn in ast.walk(tree):
        if not isinstance(fn, ast.FunctionDef) or fn.name not in called: continue
        for node in ast.walk(fn):
            if not isinstance(node, ast.Try): continue
            broad = [h for h in node.handlers if h.type is None or ast.unparse(h.type) in ("Exception", "BaseException")]
            if not broad: continue
            if any(isinstance(n, ast.Raise) for h in broad for b in h.body for n in ast.walk(b)): continue
            body = ast.unparse(ast.Module(body=node.body, type_ignores=[]))
            if not any(o in body for o in ORM): continue
            if any(isinstance(s, ast.With) and is_atomic(s) for s in node.body): continue
            print(f"{path.relative_to(root)}:{node.lineno}\t{fn.name}")
