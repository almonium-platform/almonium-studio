import ast, sys, collections
def analyse(path):
    src = open(path).read(); tree = ast.parse(src)
    defs = {}
    for s in tree.body:
        if isinstance(s, (ast.Import, ast.ImportFrom)): continue
        names = [s.name] if hasattr(s, "name") else [t.id for t in getattr(s, "targets", []) if isinstance(t, ast.Name)] or ([s.target.id] if isinstance(getattr(s, "target", None), ast.Name) else [])
        for n in names: defs[n] = s
    uses = {}
    for n, s in defs.items():
        used = {x.id for x in ast.walk(s) if isinstance(x, ast.Name)} & set(defs) - {n}
        # which uses happen at import time (decorators, defaults, bases, module-level statements)
        if isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef)):
            early = set()
            for part in s.decorator_list + s.args.defaults + [d for d in s.args.kw_defaults if d] + ([s.returns] if s.returns else []):
                early |= {x.id for x in ast.walk(part) if isinstance(x, ast.Name)}
            for a in s.args.args + s.args.kwonlyargs:
                if a.annotation is not None: pass  # from __future__ annotations: strings
            early &= set(defs)
        elif isinstance(s, ast.ClassDef):
            early = set()
            for part in s.decorator_list + s.bases + [b for b in s.body if not isinstance(b, (ast.FunctionDef, ast.AsyncFunctionDef))]:
                early |= {x.id for x in ast.walk(part) if isinstance(x, ast.Name)}
            for b in s.body:
                if isinstance(b, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    for part in b.decorator_list + b.args.defaults:
                        early |= {x.id for x in ast.walk(part) if isinstance(x, ast.Name)}
            early &= set(defs); early -= {n}
        else:
            early = used
        uses[n] = (used, early)
    return tree, defs, uses
if __name__ == "__main__":
    tree, defs, uses = analyse(sys.argv[1])
    for n, (u, e) in uses.items():
        print(f"{defs[n].lineno:5} {n}: {' '.join(sorted(u))}" + (f"   EARLY {' '.join(sorted(e))}" if e else ""))
