"""Broad handlers that sit inside `with transaction.atomic()` in the same function with no atomic of their own around the try body."""
import ast, pathlib, sys
root = pathlib.Path(sys.argv[1])
def is_atomic(w):
    return any("atomic" in ast.unparse(i.context_expr) for i in w.items)
for path in sorted(root.rglob("*.py")):
    if "migrations" in path.parts: continue
    tree = ast.parse(path.read_text())
    parents = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node): parents[child] = node
    for node in ast.walk(tree):
        if not isinstance(node, ast.Try): continue
        broad = [h for h in node.handlers if h.type is None or "Exception" in ast.unparse(h.type).split(".")[-1:] or ast.unparse(h.type) in ("Exception","BaseException") or (isinstance(h.type, ast.Tuple) and any(ast.unparse(e) in ("Exception","BaseException") for e in h.type.elts))]
        if not broad: continue
        if any(isinstance(n, ast.Raise) and n.exc is None for h in broad for b in h.body for n in ast.walk(b)): continue
        # inner atomic directly in try body?
        inner = any(isinstance(s, ast.With) and is_atomic(s) for s in node.body)
        up = node; outer = False
        while up in parents:
            up = parents[up]
            if isinstance(up, (ast.FunctionDef, ast.AsyncFunctionDef)): break
            if isinstance(up, ast.With) and is_atomic(up): outer = True
        if outer and not inner:
            print(f"{path.relative_to(root)}:{node.lineno}")
