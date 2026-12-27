# Almonium Studio Agent Guide

This repository (`almonium-studio`; `almonium-book-processor` until 4 December 2026) owns the Python service that ingests, normalizes, reviews, and
publishes Almonium book editions. It is a web application with background
workers, not a collection of one-off conversion scripts. EPUB and TEI P5 XML
(including ELTeC) are supported source formats. Keep presentation concerns out
of normalized book data.

Read `docs/LAYOUT.md` before adding a module, a task, a view or a model: it
says which package holds what, why every task states the name it is queued
under, and where a test puts its fake.

## Answer first, then build

When the owner's message asks a question, answer it before doing anything
else. The answers come first in the reply, in plain words, one for each
question asked, and only then does the work start. A message that both asks
and tells ("why three? put it in one place") gets its answers first and the
change second. Do not answer by pointing at a change you are about to make,
and do not leave a question for the summary at the end of the work. (The
owner, 5 December 2026: five questions went unanswered while an
implementation ran.)

## Repository ecosystem

This checkout is one part of a coordinated product workspace. Related
repositories are available beside it:

- `../almonium-be` is the Java/Kotlin Spring Boot modular monolith and the
  public product API. Read its `AGENTS.md`, `docs/PROJECT_AUDIT.md`,
  `docs/LOCAL_DEVELOPMENT.md`, and `docs/CI_CD_OVERVIEW.md` before changing API
  contracts, authentication, Firebase integration, or shared local services.
- `../almonium-fe` is the Angular web client. Treat reader, upload, job-status,
  and public API changes as cross-client work; read its `AGENTS.md` before
  editing it.
- `../almonium-mobile` is the Expo/React Native client. User-upload and reader
  APIs may affect it even when the first UI is web-only; preserve its Firebase
  bearer-token boundary.
- `../almonium-lexicon` is the dictionary service (Java, its own database). It
  keeps and serves what `lexicon/` here writes and publishes: entries,
  pronunciation clips, the index of spellings. Read its `AGENTS.md` before
  changing it and commit there separately.
- `../almonium-infra` owns deployed topology, Ansible, Docker Compose,
  Traefik/Porkbun TLS, PostgreSQL/PgBouncer tenants, RabbitMQ vhosts, backups,
  encrypted runtime secrets, and deployment playbooks. Read its `AGENTS.md`
  before editing it and make coordinated infra changes in a separate commit.

The rule that says what belongs where: **the studio makes content, the
dictionary service keeps and serves the dictionary, the backend is the
product.** Books and their levels are made here, and so are the dictionary's
entries.

### The dictionary's entries (`lexicon/`)

`lexicon/` holds the scripts that write, check, mend, ingest and publish
dictionary entries, their prompts, example entries, word lists and tests. They
came from the backend repository on 4 December 2026. Read `docs/LEXICON.md`
before changing the shapes, the prompts or the writers.

- They are plain scripts run from the repository root on a host
  (`.venv/bin/python lexicon/<script>.py`), not part of the Django package and
  not in the image. The server runs them from its own checkout, set up by
  infra's `playbook-setup-lexicon-workspace.yaml`. `pytest` runs their tests
  (`lexicon/tests`); ruff does not cover them.
- `lexicon/host/` holds the four programs the server's units run (start the
  writers the Entries page asks for, publish, repair, and write the entries
  readers are waiting for, whose calls are marked `live` and have a worker of
  their own, `LIVE_ASK_QUEUE`). Infra installs them from the server's checkout
  and owns only the timers and units.
- The laptop's timers (data sync every five minutes, repair every ten) run
  these scripts from this working tree as it stands, saved or committed or
  not. Never leave `lexicon/` in a state that does not import: add a file a
  module reads before the line that reads it, and make a change of several
  files in one step. On 22 December 2026 a table was named in `initial.py`
  four minutes before it existed; the repair scan ran in between, recorded
  13,847 sound English entries as broken, the server kept 13,167 of them
  out, and the paid step began mending them. (`repair_v4.faults` now stops
  on an error that is the program's and not the entry's.)
- Their data is not in this repository: written entries are `lexicon/out/`,
  the work tree of the private `almonium-lexicon-data` repository; the
  Wiktionary tables under `lexicon/wiktionary/` are built on each host.
- One word list a language, `lexicon/headwords/all-<lang>.json`, most frequent
  first. A writer skips what is written, so a deeper list is the only list
  change there is.
- Treat a change to `lexicon/entry.schema.v4.json` as a cross-client UI
  contract change: re-derive the dictionary service's copy
  (`lexicon/published_schema.py` writes it into `../almonium-lexicon`; commit it
  there), update the detectors and `EXPECTED` in `lexicon/tour.py`, and
  regenerate `docs/LEXICON_TOUR.md`, the contract of what real entries can
  show in the web and mobile clients (`lexicon/tests/test_tour.py` guards it).
- A new dictionary language, or a rule one language has and another lacks:
  run `lexicon/language_ready.py <lang>` first. It is the checklist of every
  part a language can have (`docs/LEXICON.md`, "Adding a language: what has to
  exist"; the skill `.claude/skills/add-lexicon-language`). A table that names
  languages gets a line in `language_ready.PARTS` in the same commit
  (`lexicon/tests/test_language_ready.py` fails without it).

Do not make another repository depend on this repository's Python internals.
Cross-service integration uses an explicit HTTP or messaging contract.

## Intended service boundaries

- The web process owns the admin UI, REST resources, health endpoints, and
  orchestration commands.
- The worker process owns slow ingestion, NLP, alignment, AI translation,
  adaptation, and publication jobs. User-facing HTTP requests must not wait for
  book processing.
- PostgreSQL stores normalized metadata, blocks, workflow state, warnings,
  prompts, model runs, and review decisions. Uploaded EPUBs, illustrations,
  covers, and audio are object-storage blobs, not database rows.
- The application owns its migrations. Infrastructure provisions database and
  broker identities but does not own application tables.
- AI providers belong behind adapters. Store provider/model/prompt versions,
  validated structured outputs, token usage, cost metadata, and failures.
  Never commit provider keys or put secret values in templates.
- Offline sentence splitting and multilingual embedding alignment are book
  worker responsibilities. The separately discussed low-latency NLP HTTP
  service is not required for the initial admin application.
- Book sentences shown as dictionary examples are chosen and kept here and
  read by the backend through `public/examples/`. Read
  `docs/BOOK_EXAMPLES.md` before changing the rules, a constant or the route.
  The meanings it finds missing from entries are a list to read: never queue
  them for the writers without the owner's yes.
- Editions move between environments as promotion bundles, never by
  reprocessing (see `docs/PROMOTION.md`). Production holds the one library;
  the laptop's copy is for trying migrations and its sync is off since
  22 December 2026 (`docs/SYNC.md`). Correct a published book, or recompute
  the library, in production's Studio. The AI run ledger and publication
  state stay in the environment that produced them. A column added to a
  promoted model does not travel until it is named in
  `publishing/promotion.py`, and a manifest change bumps the bundle schema
  version.

## Local development and deployed data

- Local Django, tests, workers and migration commands use the local database.
  Browse deployed content via public read endpoints or credentials restricted
  to reads. Keep production database write credentials out of local runtime
  configuration. Keep the existing authorized publish and sync operations
  scoped to their service contracts.
- Test schema migrations on disposable local data, commit them with the change
  and push. The deployment runs its own migrations from the deployed revision.
  For production investigations, use a separate read-only login or a restored
  database.

## Spending discipline

Before estimating quota or scheduling writers, read the live meters with
`./plan-manage plan_meter` and check `docs/LEXICON_PLAN_USAGE.md`. Verified
Claude Ultra (familsubs, `claude-family`) and Codex Pro 100 (`prolite`) and
above have weekly allowances without five-hour limits. Check the actual
account and reset on each run. For a single-account job restrict the gateway
to that open plan account. Priority alone permits fallback.

Every AI call here costs money or weekly plan allowance, and the pipeline
runs where network calls fail, plan sessions hit their limits mid-batch and
workers get restarted. The owner cannot follow dozens of books through it and
will not notice that a book was written twice or a chapter re-judged on every
tick. Between 14 and 24 October 2026 eight books were written twice, five more
duplicate writes were under way, and thousands of identical judge requests
were paid again, because each component was idempotent on its own and the
seams between them were not.

- Every paid unit (a pilot window, a judge's reading, an audit window, a
  probe) is bought once and found again by its content, never by a run id,
  an edition id, a chapter title or a price. Before adding a call, name the
  identity it is cached under and what makes that identity move.
- A retry resumes; it does not restart. A production killed at any step must
  adopt what exists when it is started again (`production._written`,
  `book_adaptation._stranded`, `adaptation._paid_answer`). Never count an
  attempt that broke on the way as the model's answer.
- A refused allowance is a hold without a start, never a failure of the
  book; recognise the CLI's wording (`ai/cli_calls._ALLOWANCE_USED_UP`) and
  add any new one with a test.
- Never purge text that was paid for unless the owner asks or a copyright
  claim requires it; a dropped level is a verdict, a broken call is not.
- What happens after work stops (wait, start again, leave for a person) is
  decided by a cause, never by words found in a sentence. A new circumstance
  is a `Cause` in `jobs/causes.py`; a production's hold names it
  (`Held(..., causes=...)`), and a job's error is read only through
  `causes_of` and `failed_for` there.
- A job that can be sent to the plans queue never waits by a delayed retry
  (`self.retry(countdown=...)`, `apply_async(countdown=...)`): a plans worker
  finishing its jobs at a release holds that message for hours. It calls
  `jobs.waiting.run_again(self, args, seconds=...)` and returns; the clock
  sends it when due. `tests/test_waiting_jobs.py` fails otherwise.
- A step names a model's line, never its version: `codex:astra:medium`,
  `claude-code:opus`, `sol`. `ai/models.py` is the one place a version is
  written (`CURRENT`), for the Studio and for `lexicon/` alike
  (`lexicon/current_models.py`); `tests/test_current_models.py` fails on a version
  spelled anywhere else. Never edit `KEPT_AS` there: stored answers are filed
  under those names. `docs/RUNBOOK.md`, "A maker brings out a line's next
  model", has the steps.
- Every model call gets its caller from `ai/gateway.py` (`route` a setting to
  a seat, then `provider(seat, job=…)`); nothing outside `ai/` builds a provider, and
  `tests/test_gateway.py` fails if something does. A setting naming a bare
  model runs it on a plan where `AI_PLANS` has one that serves it, else on the
  API; a plan has no Batch service, so a batching step calls it directly.
  A retry stays on the provider its run began on.
- Whether a call is paid by a plan or by an API key is `ai/switch.py`'s to
  say, by kind of job, and never part of a seat, a setting or a stored key.
  A new step names its job in `gateway.provider(seat, job="…")` and adds it to
  `switch.JOBS` (`tests/test_plan_or_api.py` fails otherwise). Do not add an
  `openai:` seat to move a step to the API: finished work would be bought
  again. `docs/RUNBOOK.md`, "Sending work to the API instead of a plan".
- The scripts in `lexicon/` (the dictionary's writers and review loop) ask a
  model through the same gateway by `./plan-manage ask`: one
  JSON request on standard input, one JSON answer on standard output
  (`spending/outside_calls.py`; the contract is the command's help). It is
  cached by content, capped, paused and recorded like any step here. Do not
  add a second way to call a plan's CLI from another repository.
- Every paid call passes `catalog/budgets.check(provider)` first (the
  adapters in `ai/` do it), so the owner's monthly cap per provider on the
  dashboard holds the book (`BudgetReached`, an `AllowanceUsedUp`) instead of
  spending past it. A new provider gets a line in `budgets.PROVIDERS`.
- Before and after any change to how calls are keyed, judged, retried or
  re-queued, run `./plan-manage spend_guard` and read its numbers. Keep the
  dashboard's guard line green. A design that cannot be checked by that
  query is not finished.
- Do not run heavy work of your own (several subagents, headless writers)
  on the Claude or Codex plan while productions are running: the judges and
  your agents share the account's allowance, and a wall hit by you holds every book.
- When a worker must be restarted, use `./plan-service restart`; it refuses
  while jobs are running. Do not kill workers by hand.
- A source of more than `LONG_BOOK_WORDS` words (120,000) gets a production
  only on the owner's yes for that book (`productions/long_books.py`). Never
  pass `--long-book` to `produce`, or `long_book=True` to `queue_production`,
  without it: say the book's word count and ask. Os Maias (211,819 words)
  has its answer: its B2 is finished off and no B1 is made (the owner,
  25 December 2026).
- What is queued, and in what order, is decided (the owner, 27 December 2026;
  `docs/ALMONIUM_PIPELINE_DECISIONS.md`, "What is made first"): the first
  chapter of a level before a whole book, a level before a translation,
  English beside a non-English original and no other pair unless a reader
  asked, a free human translation before a machine one. Whole books and
  other pairs are the owner's choice, by name.

## Working agreement

- Preserve pre-existing and user-provided worktree changes. Resolve exact
  targets before deleting raw books, normalized artifacts, or generated media.
- Use schema migrations for persistent model changes; do not edit an applied
  migration in place.
- Keep controllers/views thin, transactions in application services, provider
  details behind adapters, and long work in idempotent background tasks.
- Every job artifact must be keyed by source hash, stage, processor version,
  model, and prompt version so retries are safe.
- Lock rows with `select_for_update(no_key=True)`, never the bare call
  (`tests/test_row_locks.py` fails on one). The bare call takes the lock meant
  for deleting a row, and a job that only wrote a result for a book then waits
  for it at its commit, where Django checks foreign keys; two such waits made a
  deadlock (26 December 2026). A lock on a read that joins another table
  (`select_related`) takes the joined rows too: name `of=("self",)` unless
  the joined rows are meant.
- A transaction that changes a book's paragraphs or chapters, or locks them,
  or locks more than one edition, takes the book's lock first:
  `book_lock.take(edition)` (`catalog/book_lock.py`) as the first statement
  of the transaction, before any read that locks and before any write. One
  lock covers every edition of the book. Until 26 December 2026 the writers
  were kept apart by an agreed order of row locks that nothing held, and a
  writer that took rows in another order was aborted by PostgreSQL. A call
  that comes late never waits and may go without the lock; it says so in the
  log. The tests fail on text written without the lock, on a lock asked for
  after a write, and on a function that locks text before it
  (`tests/conftest.py`, `tests/test_book_lock.py`). Keep work that takes long
  (a model call, a download) out of that transaction: the book's other
  writers wait for it.
- Treat admin authentication and user-owned uploads as authorization
  boundaries. Authentication alone does not grant access to an upload or job.
- Add tests for behavior changes. Use fixtures or fake providers in tests; CI
  must never call paid AI APIs. CI installs only the `dev` extra, so nothing
  there exercises spaCy, `wordfreq`, or `simplemma`; a test that fakes the NLP
  stack proves the surrounding logic, never the stack itself.
- Every button that spends money on a model shows its price as a
  "· ~$x" suffix from `spending/estimates.py` (tooltip for the basis, a
  confirmation above $1, "· AI" when no estimate exists). Price only the work
  still to do, reuse the stage's own window plan and price table, and never put
  a price on a free or offline action.
- Offline NLP models are pinned dependencies of the `worker` extra, one per
  `NLP_SPACY_MODELS` entry, and `manage.py check --tag nlp` verifies that each
  loads and can lemmatize. Do not let analysis degrade quietly to a blank
  spaCy pipeline: it tokenizes but invents lemmas, and the vocabulary features
  then describe words no reader will find in the book.
- Configuration changes are cross-repository changes when they affect
  deployment. Keep application variables, local templates, infra mappings,
  vault schemas, and encrypted values synchronized without exposing secrets.
- Stage files explicitly and commit verified changes as focused commits. Keep
  coordinated commits separate per repository and report each hash.
- Push when done. After a verified commit, push it to `develop` without asking
  first: the owner wants finished work deployed, and a commit left local slows
  everyone down. A push also carries any other unpushed commits on `develop`;
  that is expected. If the remote moved, rebase onto it and push. Stop to ask
  only when you know the push would ship something broken or half-done. Never
  force-push a shared branch, and never merge into a `main` the pipeline owns.
- Never ship a UI change unseen. After changing a template, static file or
  anything else the admin renders, rebuild the stack, open the affected page
  in a browser as a staff user and look at it: layout, spacing, what a page
  with real data volume looks like (dozens of findings, not one), every
  button and form in place. A passing test that greps the HTML is not a
  review of the page. Fix what looks wrong before reporting the change.
- No button loads the page again (the owner, 28 December 2026: "such a no go"). Every form
  goes through `static/catalog/page.js`: it is sent in the background and the page is
  refreshed in place. Write a view as before, with a message and a redirect; one back to the
  page the button is on refreshes it, so send a button in a list back to the list. Never call
  `form.submit()`, which goes round the script. A script that binds to elements does so again
  on `live:refreshed`. A panel on a slow page gets `data-refresh`, an address that draws it
  alone (`catalog:plans` is the example).
- The Docker image copies `src/` at build time and nothing is bind-mounted, so
  edits are not live in a running stack. After changing anything under `src/`
  (code, templates, static files) or `pyproject.toml`, rebuild and restart
  before telling the user to look at the running app:
  `docker compose up -d --build web worker`. Environment-only changes need just
  `docker compose up -d web worker`. Report that you did it.

## A check that does not block is not a check

For four months translations went out with mistakes the checks had already found
([the postmortem](docs/POSTMORTEM_TRANSLATIONS.md)). Whoever adds or changes a check:

- Names in the change where it stops a book: `publishing.gate.publication_blocker` is the one
  place publishing asks. A check that only lists findings on a page is not finished.
- Makes it hold for every way in: a production, the product's order, the edition's
  page, a command, an import. Test the point they all pass through.
- Runs it over what is already published in the same change, and says how much fails.
- Leaves nothing for a person. The owner cannot read 600 books: a step ends in done,
  refused, or tried again by a timer, never in "review this" or a button.
- Sets a status only where it was proven. "Written" is not "ready".

Before building a second way to do something, find the first one and change it. When
the owner asks for a fix, it goes to every kind of book it applies to (levels,
translations, originals, light copies), and the report names the ones it does not reach.

## Deliver quickly

The owner waits on every change, so the time from request to running result
is a priority (4 December 2026, after a one-hour move that was mostly waiting).

- A push to `develop` that changes what the image is built from (`src/`,
  `manage.py`, `pyproject.toml`, `README.md`, the `Dockerfile`, the workflows)
  deploys production: live about 4 minutes after the push, and the run ends
  a minute and a half later (measured 25 December 2026; the whole run was
  about 9 minutes before). One push per
  change; fold follow-up fixes into the work before pushing. A push of docs,
  tests, `lexicon/` or `calibration/` alone releases nothing since 24 December
  2026 (`prod-pipeline.yaml`, `paths`), so it can go out on its own.
- Report a release when it is live, not when its workflow run ends:
  `./wait-for-release` (the commit `HEAD` is at, or name one) returns the
  moment production's route is on an image that holds the commit, read from
  the site's `X-Almonium-Revision` header. The run goes on for about a minute
  after that, stopping the previous slot's containers and bringing the
  reserve's question workers to the release; `--settled` waits for that too,
  and is the one to use when the change is in what a question worker does.
  It exits 1 when the release failed and 2 when no release holds the commit.
  Since 25 December 2026 the tests and the image are made side by side and
  the tests run on all four processors of the runner (`reusable-build.yaml`):
  about 90 seconds where one processor took 200. The tests are the longer of
  the two jobs, so they are what to shorten next.
- A release replaces every container but the plans workers: each release
  starts its own and the earlier ones finish their jobs (`almonium-infra`).
  Other jobs in hand are cut off and taken up again, so a release still costs
  the calls in flight on `worker`, `asks` and `aligner`.
- A change to the `Dockerfile`, or to `dependencies` or the `worker` group in
  `pyproject.toml`, rebuilds the dependencies image (built on an ARM runner since
  4 December 2026; it took 30 minutes under emulation before). Say so before
  pushing one. Other edits to
  `pyproject.toml` do not (the image's tag is a hash of those lists and the
  Dockerfile, `reusable-build.yaml`).
- The full test suite takes over ten minutes on one processor; `pytest -n 4`
  runs it on four (`pytest-xdist`, in the `dev` group). Run the affected tests
  while working and the full suite once before the push, in the background.
- Do not sit waiting on a pipeline or a long job: check what can be checked
  meanwhile, and say what is being waited on and for how long.
- Before moving a folder or data, look for state remembered by path (the
  dictionary's status cache is one) and carry it over, or the first run
  recomputes everything.

## Current verification

The canonical local checks are:

```bash
.venv/bin/pytest
.venv/bin/ruff check src tests
.venv/bin/ruff format --check src tests
.venv/bin/python manage.py makemigrations --check --dry-run
.venv/bin/python manage.py check
```

After they pass, refresh the local stack so the change is visible live:

```bash
docker compose up -d --build web worker
```
