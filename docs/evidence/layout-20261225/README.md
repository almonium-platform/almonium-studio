# The move of 25 December 2026, as it was made

What `docs/LAYOUT.md` describes was made and checked with these scripts. They
are kept as they ran, so the paths in them are the ones of that night
(`/tmp/refactor`, the worktree `almonium-studio-refactor`, the main checkout's
`.venv`). To use one again, change those paths first.

## Making the move

- `layout.py`: which module went to which package.
- `move.py`, `step_move.sh`: move the modules and rewrite every address
  (imports, addresses in strings, paths in comments and docs).
- `split.py` with `specs/`: cut one module into several without changing a
  definition. It copies the imports, adds the ones the parts need of each
  other, refuses a split whose parts would import each other, pins Celery task
  names, and rewrites imports and test fakes across the tree. A fake of a name
  several parts look up is repeated for each.
- `step_tasks.sh`, `step_views.sh`, `step_services.sh`, `tasks_tests_fix.py`,
  `tidy_imports.py`: the steps and the few edits no rule covered.
- `rebuild.sh`: the whole series again on `origin/develop` as it stands, each
  step proven before the next. Peers pushed six commits that night, two into
  files being moved; the series was rebuilt on the moved base twice and never
  merged by hand.

## Checking it

- `fp.py <base commit> [new.module=old.module …] [alias:new=old …]`: every
  top-level definition and statement of `src/` and `tests/` before and after,
  with addresses read back to what they were. It printed nothing for `src/`
  but new docstrings, a `logger` a new file, `__all__`, and the list in
  `config/celery.py`. A changed constant was put in on purpose once to see it
  caught.
- `surface.py <out.json>`: task names with queues and retry settings, routes
  with names and views, management commands, models with tables, fields and
  methods, admin registrations, the OpenAPI schema, and an import of every
  module. Before and after differed in two file names inside schema
  descriptions.
- `cycles.py <src>`: groups of modules that import each other while they
  load. None before, none after. The same check is `tests/test_layout.py` now.
- `pages.py <outdir>`: every route asked with GET as a staff user against the
  laptop's database (119 works, 642 editions), with the old code and the new.
  824 URLs; 793 answers byte for byte the same, among them all 70 pages that
  answer 200 (436 MB of HTML). The other 31 differ in the view's module name
  on Django's debug 404 page, a CSRF token in the API docs page, and the two
  file names in the schema.
- `runtests.sh <label>`: the whole suite in four parts. Run on the untouched
  tree, after the module move, after the models, and three times on the
  finished series.

## What the checks found that tests alone would not have

- `ingest/common.py` hashes the ingest package and `catalog/front_matter.py`
  into the cut version, imports included. `front_matter.py` was first moved
  and the ingest broke at import; then left in place, and the version still
  changed once because three modules it imports moved.
- Tests that build a task's address from a prefix or a list of names
  (`f"{CATALOG}.tasks.{name}.delay"`) are invisible to a search for the
  address.
- A route is found by the name a task is queued under: a test that reads
  `CELERY_TASK_ROUTES["…"]` must keep the old name, a test that fakes the
  function must take the new module.
