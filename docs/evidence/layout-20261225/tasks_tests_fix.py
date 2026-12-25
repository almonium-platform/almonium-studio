"""Tests that built a task's address from a list of names: each name gets the module it lives in now."""
def edit(f, pairs):
    s = open(f).read()
    for a, b in pairs:
        assert s.count(a) == 1, (f, a, s.count(a))
        s = s.replace(a, b)
    open(f, "w").write(s)
edit("tests/catalog/test_chapter_cut.py", [(
    '    for task in ("align_edition_sentences", "analyze_edition_lexicon"):\n        monkeypatch.setattr(f"almonium_studio.catalog.tasks.{task}.delay", lambda _: None)\n',
    '    for task in (\n        "alignment.tasks.align_edition_sentences",\n        "catalog.tasks.analyze_edition_lexicon",\n    ):\n        monkeypatch.setattr(f"almonium_studio.{task}.delay", lambda _: None)\n',
)])
edit("tests/catalog/test_translation_gate.py", [
    ('CATALOG = "almonium_studio.catalog"\n', 'STUDIO = "almonium_studio"\n'),
    ('    for name in ("produce_edition", "split_edition_sentences"):\n        monkeypatch.setattr(f"{CATALOG}.tasks.{name}.delay", lambda *a, _n=name: log.append(_n))\n',
     '    for module, name in (\n        ("productions.tasks", "produce_edition"),\n        ("catalog.tasks", "split_edition_sentences"),\n    ):\n        monkeypatch.setattr(\n            f"{STUDIO}.{module}.{name}.delay", lambda *a, _n=name: log.append(_n)\n        )\n'),
    ('f"{CATALOG}.management.commands.factory_tick.tick"', 'f"{STUDIO}.catalog.management.commands.factory_tick.tick"'),
    ('f"{CATALOG}.tasks.publish_edition.delay"', 'f"{STUDIO}.publishing.tasks.publish_edition.delay"'),
    # the two a translation's own job asks: patched where that job looks them up
    ('f"{CATALOG}.tasks.publication_stale"', 'f"{STUDIO}.translations.tasks.publication_stale"'),
    ('f"{CATALOG}.tasks.publication_blocker"', 'f"{STUDIO}.translations.tasks.publication_blocker"'),
    ('f"{CATALOG}.tasks.review_edition_translation.delay"', 'f"{STUDIO}.translations.tasks.review_edition_translation.delay"'),
])

# The same for every loop over task names: the names in the loop's list get their module.
import re, subprocess
spec = {}
exec(open("/tmp/refactor/specs/tasks.py").read(), spec)
home = {n: m for m, (_, names) in spec["PARTS"].items() for n in names.split()}
F = re.compile(r'f"almonium_studio\.catalog\.tasks\.\{(\w+)\}')
for f in subprocess.run(["git", "ls-files", "tests"], capture_output=True, text=True).stdout.split("\n"):
    if not f.endswith(".py") or f == "tests/test_settings_routes.py":
        continue
    ls = open(f).read().split("\n")
    changed = False
    for i, line in enumerate(ls):
        m = F.search(line)
        if not m:
            continue
        start = next(j for j in range(i, max(i - 12, -1), -1) if re.match(rf"\s*for .*\b{m[1]}\b.* in ", ls[j]))
        for j in range(start, i):
            ls[j] = re.sub(r'"(\w+)"', lambda q: '"%s.%s"' % (home.get(q[1], "almonium_studio.catalog.tasks")[16:], q[1]) if (q[1] in home or re.match(r"[a-z_]+_(edition|pilot|analysis|chapters|lexicon|quality|sentences|metadata|revision)\w*$", q[1])) else q[0], ls[j])
        ls[i] = F.sub(lambda q: 'f"almonium_studio.{%s}' % q[1], line)
        changed = True
    if changed:
        open(f, "w").write("\n".join(ls))
        print("loop of task names:", f)
# the route test speaks of the names tasks are queued under, which did not move: its final text
import shutil
shutil.copy("/tmp/refactor/test_settings_routes.final.py", "tests/test_settings_routes.py")

# a route is found by the name a task is queued under, which did not move
edit("tests/catalog/test_sentence_alignment_queue.py", [(
    'settings.CELERY_TASK_ROUTES["almonium_studio.alignment.tasks.align_edition_sentences"]',
    'settings.CELERY_TASK_ROUTES["almonium_studio.catalog.tasks.align_edition_sentences"]',
)])
edit("tests/catalog/test_production.py", [(
    'patch("catalog.tasks.produce_edition.delay"', 'patch("productions.tasks.produce_edition.delay"',
)])
edit("tests/catalog/test_source_ingests.py", [("            getattr(tasks, name),\n", "            getattr(sources_tasks, name),\n")])
