"""Join each parenthesised import of the given files onto one line; the formatter wraps what is too long."""
import ast, sys
for p in sys.argv[1:]:
    s = open(p).read(); ls = s.split("\n"); t = ast.parse(s)
    for node in sorted((n for n in t.body if isinstance(n, ast.ImportFrom) and n.end_lineno > n.lineno), key=lambda n: -n.lineno):
        seg = "\n".join(ls[node.lineno - 1 : node.end_lineno])
        if "#" in seg:
            continue
        names = ", ".join(a.name + (f" as {a.asname}" if a.asname else "") for a in node.names)
        ls[node.lineno - 1 : node.end_lineno] = [f"from {'.' * node.level}{node.module or ''} import {names}"]
    open(p, "w").write("\n".join(ls))
