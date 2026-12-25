"""List every `except Exception` / bare except in src with what its body does."""
import ast, pathlib, sys
root = pathlib.Path(sys.argv[1])
rows = []
for path in sorted(root.rglob("*.py")):
    if "migrations" in path.parts: continue
    src = path.read_text(); tree = ast.parse(src)
    parents = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node): parents[child] = node
    for node in ast.walk(tree):
        if not isinstance(node, ast.ExceptHandler): continue
        t = node.type
        names = []
        if t is None: names = ["<bare>"]
        elif isinstance(t, ast.Tuple): names = [ast.unparse(e) for e in t.elts]
        else: names = [ast.unparse(t)]
        if not any(n in ("Exception", "BaseException", "<bare>") for n in names): continue
        body = ast.unparse(ast.Module(body=node.body, type_ignores=[]))
        kinds = []
        if any(isinstance(n, ast.Raise) for b in node.body for n in ast.walk(b)): kinds.append("raises")
        if "logger.exception" in body or "logger.error" in body or "logger.critical" in body: kinds.append("log-error")
        if "logger.warning" in body: kinds.append("log-warning")
        if "logger.info" in body or "logger.debug" in body: kinds.append("log-info")
        if ".error =" in body or "error=" in body or "recorded_error" in body or "FAILED" in body or "fail(" in body or "finish(" in body: kinds.append("records")
        if "stdout.write" in body or "stderr.write" in body or "print(" in body or "messages." in body: kinds.append("tells")
        if not kinds: kinds.append("SILENT")
        fn = node
        while fn in parents and not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)): fn = parents[fn]
        fname = fn.name if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) else "<module>"
        rows.append((str(path.relative_to(root)), node.lineno, fname, ",".join(kinds), len(node.body)))
from collections import Counter
print(len(rows), Counter(r[3] for r in rows).most_common())
for r in rows: print(f"{r[0]}:{r[1]}\t{r[2]}\t{r[3]}\t{r[4]}")
