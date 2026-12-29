# Where the code lives

Until 25 December 2026 almost everything was in one package, `catalog`: 120
modules in a flat list, and four files of 1,500 to 2,900 lines (`models.py`,
`views.py`, `tasks.py`, `services.py`). That day the modules were moved into
packages named for what they do, and the four files were cut by subject. No
function, class or statement was changed; only addresses were.

All paths below are under `src/almonium_studio/`.

## The packages

| Package | What it is for |
| --- | --- |
| `catalog` | The Django app: the models, the routes, the dashboard and the edition page, the catalogue, review decisions, the steps every edition goes through. |
| `sources` | Getting a book's own text in and putting it right: fetching, checking, cutting into chapters, cleaning. |
| `levels` | Adapted editions (B1, B2 and the rest): pilots, whole books, the floor, the wording and fidelity checks. |
| `difficulty` | How hard a chapter reads: the analysis, what is projected from it, what the pages show. |
| `translations` | Machine translations: writing them, the two editors' review, their level, their titles and extras. |
| `alignment` | Parallel reading: which paragraph and sentence of one edition answers which of another. |
| `spellings` | Which spelling and regional form a text is in, and holding our own writing to one. |
| `extras` | What a reader gets beside the text: passage notes, the cast, the study guide, the cover, the pitch. |
| `dictionary` | Where books meet the dictionary: the senses of a book's words, book sentences as examples, the entry writers. |
| `productions` | Books made with nobody reading them: a production, the factory, the lists that feed them. |
| `publishing` | What readers are served, the checks before it, and carrying editions between environments. |
| `storage` | What is kept and what is removed: backups, pruning stored results, taking a book out. |
| `spending` | Money and plan allowance: caps, the ledger read for waste, prices on buttons, plan accounts, API keys. |
| `jobs` | Keeping background jobs alive, visible and closed. |

`ai`, `api`, `ingest`, `processing` and `config` are as they were. Each
package's `__init__.py` says what it is for in one line.

## What is in a package

- **Its logic**, one module a subject, under the names the modules had.
- **`tasks.py`**: its background jobs.
- **`views.py`**: its staff pages and actions. A few older view modules keep
  their names (`gloss_views.py`, `book_queue_views.py`).

Three things stay in `catalog` for every package:

- **The models.** `catalog/models/` is a package of nine files (the library,
  runs and the AI ledger, alignment, review, spending, switches, sync, the
  dictionary, the base). Import a model from `almonium_studio.catalog.models`
  as before. They are one Django app, so a table never changes its name.
- **The routes.** Every URL is in `catalog/urls.py`.
- **Templates, static files, migrations and management commands.**

## Rules that keep it working

1. **A task says the name it is queued under.** Every task has
   `name="almonium_studio.catalog.tasks.<function>"` on its decorator, whatever
   file it is in. The routes in `config/settings.py` and the jobs waiting in a
   queue know a task by that name; left to Celery, a task in `levels/tasks.py`
   would be named after its file and its route would name nothing. A new task
   gets the same kind of name. A new `tasks.py` is added to `app.conf.imports`
   in `config/celery.py`, or no worker learns of it. `tests/test_layout.py`
   checks the names, `tests/test_settings_routes.py` that every route names a
   task a worker knows.
2. **Modules do not import each other while they load.** There were no such
   circles before the move and there are none now; `tests/test_layout.py`
   fails on the first one. Where two modules need each other, the import goes
   inside the function, as it does today.
3. **A test puts its fake where the name is looked up.** One module was one
   namespace, so one `monkeypatch.setattr("…catalog.tasks.publication_blocker", …)`
   reached every user. Now the fake goes into the module whose code calls the
   name (`translations.tasks`, not `publishing.gate` where it is defined). A
   fake set on the object itself (`publish_edition.delay`) is seen everywhere.
4. **`catalog/front_matter.py` stays where it is.** `ingest/common.py` reads it
   by path for the cut version (`INGEST_VERSION`), and that file hashes itself
   too. Its three imports are part of the hash, so the cut version changed once
   with this move, as it does on any edit to those files. The version would be
   steadier if it left import lines out; not done here.
5. **New code goes in the package of what it works on.** A new package only
   when none fits.

## How the move was checked

A move can be proven, not only tested. Each step was checked five ways before
the tests ran:

- **Same code.** Every top-level function, class and statement of the tree was
  fingerprinted before and after, with addresses read back to what they were.
  The two sets were identical in `src/` at every step, apart from the new
  one-line docstrings, the `logger` each new file has for itself, and the list
  of task modules in `config/celery.py`.
- **Same outside.** The 56 task names with their queues and retry settings,
  the 290 routes with their names and views, the 54 management commands, the
  56 models with their tables, fields and methods, the admin registrations
  and the whole OpenAPI schema were written out before and after and
  compared. They differ only where a docstring names a file.
- **No model change.** `manage.py makemigrations --check` finds nothing.
- **No circles.** The import graph has no group of modules that load each
  other, before or after.
- **A worker knows every task.** A process that loads tasks the way a worker
  does registers all 56.

Then the whole test suite, on the untouched tree first and on each step.

The pages were compared too: every route asked with GET against the laptop's
database by the old code and the new answered the same, all 70 pages that
answer 200 byte for byte. The scripts that made the move and each of these
checks are in `docs/evidence/layout-20261225/`, with what they found.

## What was not done

- **The dictionary's scripts** (`lexicon/`) are untouched: the laptop's timers
  and the server's units run them by path from the checkout.
- **The largest single-subject modules** are still large:
  `productions/production.py` (2,000 lines), `levels/fidelity_audit.py` (1,800),
  `sources/text_cleanup.py` (1,400), `publishing/promotion.py` (1,300),
  `translations/ai_translation.py` (1,200), `alignment/sentence_adjudication.py`
  (1,100), `publishing/sync.py` and `difficulty/chapter_analysis.py` (1,000
  each). Each is one subject, so cutting it is a matter of design, not of
  sorting.
- **The packages are not yet walled off from each other.** `catalog` still
  imports from every package and most packages import from `catalog`, because
  the models and the shared steps are there. Nothing forbids a new import in
  any direction except a circle.
- **The tests are where they were**, in `tests/catalog/`, one file a module.
- **Task names still say `catalog.tasks`.** Changing them is a release of its
  own, with the queues empty.

## Background jobs

`config/celery.py` gives all tasks a late acknowledgement and a durable
delivery through `jobs/delivery.py`. The worker and the clock share
`WaitingJob`. `jobs/watch.py` associates a pipeline run with the delivery,
`jobs/heartbeat.py` renews leases, `jobs/retry.py` classifies outages and
`jobs/waiting.py` sends due work. Domain code owns eligibility, input
hashes, checkpoints and editorial limits. See the runbook for recovery.

Use `jobs.outbox.enqueue(task, *args, **kwargs)` inside the transaction
that makes work eligible. It stores a `JobDispatch` with the change and
sends on commit. The clock relays missed sends. Celery chains started
inside a transaction use the same outbox through `StudioTask.apply_async`.
For a deliberate wait use `jobs.waiting`. An active receipt is also a
`WaitingJob`, distinguished by its reason. In thread pools wrap each
piece with `jobs.delivery.worker_thread` on the submitting thread.

`jobs/circuits.py` shares cooldowns and recovery probes across workers.
Use a stable service name at the external adapter. `ai/protected.py`
wraps model calls, including batch submissions. `spending/claims.py`
leases a digest to one caller. For outside requests that lease covers
the second cache lookup, purchase and ledger write. The claim contains
no prompt or response.

`spending/receipts.py` commits a `PurchaseReceipt` before sending and
saves the returned answer until the caller adopts it. Do not wrap the
provider call in a database transaction. A direct call uses the request
content, provider, model and operation. An intentional additional chapter
reading also includes the window's existing reading hash. Outside calls
use their existing identity, including any caller salt. A batch carries
the attempt UUID in its metadata. `UncertainRetry` records a replacement
attempt when the first reply could not be recovered. Keep each stage's
own durable results and content checks.

## Author introductions

The factory's quarter-hour pass queues `introduce_author` on the plans
queue where automatic book pitches are enabled. It leases one Wikidata
person from Almonium for an hour. Existing introductions need no call.
The first configured search-capable pitch checker writes a short biography
and reading tip using the verified identity. A declined identity stays
basic. The publisher sends the result to the main backend and its mirrors.
The gateway caches the instructions, schema, search seat and author facts
so an interrupted call can reuse its saved answer. Once written, the
introduction travels with the delivery until the API accepts it.
