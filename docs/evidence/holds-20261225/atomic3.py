"""Handlers that write a failure and re-raise while lexically inside an atomic block: the write is rolled back with the block."""
import ast, pathlib, sys
root = pathlib.Path(sys.argv[1])
def is_atomic(w): return any("atomic" in ast.unparse(i.context_expr) for i in w.items)
for path in sorted(root.rglob("*.py")):
    if "migrations" in path.parts: continue
    tree = ast.parse(path.read_text())
    parents = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node): parents[child] = node
    for node in ast.walk(tree):
        if not isinstance(node, ast.ExceptHandler): continue
        body = ast.unparse(ast.Module(body=node.body, type_ignores=[]))
        if not any(isinstance(n, ast.Raise) for b in node.body for n in ast.walk(b)): continue
        if not any(o in body for o in (".save(", ".update(", ".create(")): continue
        up = node; outer = None
        while up in parents:
            up = parents[up]
            if isinstance(up, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if any("atomic" in ast.unparse(d) for d in up.decorator_list): outer = up.lineno
                break
            if isinstance(up, ast.With) and is_atomic(up): outer = up.lineno
        if outer:
            print(f"{path.relative_to(root)}:{node.lineno}\tatomic at {outer}")
