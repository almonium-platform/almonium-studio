"""Both sides added entries under the same day: keep both, this change's first."""
f = "docs/CHANGELOG.md"; ls = open(f).read().split("\n")
a = ls.index("<<<<<<< HEAD"); b = ls.index("=======", a); c = next(i for i in range(b, len(ls)) if ls[i].startswith(">>>>>>> "))
ls[a : c + 1] = ls[b + 1 : c] + ls[a + 1 : b]
assert not any(l.startswith(("<<<<<<<", ">>>>>>>")) for l in ls)
open(f, "w").write("\n".join(ls))
