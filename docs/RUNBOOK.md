# Runbook

Operator procedures that exist nowhere else. Each names the page or command,
what it changes, and whether it pays a provider. Nothing here calls a provider
unless it says so.

## Book pitches

Nothing to operate: the quarter-hour pass writes them (`docs/BOOK_PITCHES.md`). To see what
happened to one book, read its run in the Django shell of the web container:

```python
from almonium_studio.catalog.models import PipelineRun
run = PipelineRun.objects.filter(stage="book_pitch", edition__work__slug="max-havelaar").latest("created_at")
run.status, run.error, run.summary  # the checker's findings and sources are in summary["checked"]
```

A refused pitch (`failed`, "Pitch refused: ...") is written again when the work's title,
author, language or year changes, or the prompt version does. To give refused ones two more
corrections (`book_pitches.MORE_ROUNDS = 2`; only the further rounds are paid for), in the web
container: `python manage.py repair_book_pitch <work-slug> [<work-slug> ...]`. To send every approved pitch
to Almonium again: `python manage.py announce_library --main` (it pays nothing).

## Book subjects

What a work is about, in Thema's codes (`docs/BOOK_SUBJECTS.md`). The list is loaded once a
server, in the web container: `python manage.py load_subject_list` (it fetches EDItEUR's own
file; a path may be given instead). It pays nothing.

The quarter-hour pass asks about every public work where `BOOK_SUBJECTS_AUTO` is on (it
follows `BOOK_SUMMARIES_AUTO`). To
ask about named works now, wherever the list is loaded (two model calls a work, a few cents):
`python manage.py describe_books <work-slug> [<work-slug> ...]`. To read what works were
given, with what the checker struck and found missing: `python manage.py describe_books --show`.
A refused work (`failed`, "Subjects refused: ...") is asked about again when it is named, or
when its title, author, language or year changes. A work that has its codes is asked about
again only with `--again` (after a change of the rules; about two cents a work). To send every work's codes to Almonium
again: `python manage.py announce_library --main` (it pays nothing).

## Production book summary diagnostics

Up to twelve summaries are written side by side on the Claude plan (`book_summaries.AT_ONCE`),
and a finished one fills the free places; the quarter-hour pass does the same and starts
again after the plan had no room. How many books wait is on the dashboard ("Queues", the row
"Book summaries"), counted by each pass. To have one book
written before its turn, queue its run the way `dispatch_due` does (a run keyed
`<edition>:<version>:<key>`, status `queued`, then `generate_book_summary.delay`).

The dedicated PostgreSQL login `studio_reader` can inspect public original
book summary jobs through two views. Use the PostgreSQL container socket
on the production host. No password, Django shell, local app, publisher key
or AI call is involved.

```sh
ssh almonium@130.61.85.26 'docker exec -i postgres psql -Xw -U studio_reader -d almonium_studio -v ON_ERROR_STOP=1' <<'SQL'
SELECT id, edition, created_at, status, error, summary
FROM summary_runs ORDER BY created_at DESC LIMIT 5;
SQL
```

To read a full verdict for a run, use the same connection with the run UUID
in this query. A row can have no calls if it stopped before generation or
reused paid answers from an earlier run. In that case inspect the previous
run for the same edition. Celery task completion alone says nothing about
review approval.

```sql
SELECT finished_at, answer
FROM summary_calls
WHERE run_id = '<run UUID>' AND answer::jsonb ? 'approved'
ORDER BY finished_at;
```

The views exclude drafts of books, private imports, derivatives and pending
withdrawals. Keep reviewer feedback and unpublished summary drafts private.
The infra repository documents provisioning in its README under
“Reading Studio summary runs”.

### Why a guide is not shown

A guide is shown while its run succeeded and the edition still has the chapters
it was approved with (`editionChapters` in the artifact's payload, set against
the edition's chapter sequences). Changed words alone never hide it: they queue
a new guide at the next quarter-hour pass and the old one stays up meanwhile.
A guide that is hidden had its book cut into other chapters, or its edition is
no longer a published public original. Nothing here pays.

### Translated guides

Each published machine translation of a book with an approved guide gets that
guide in its language, by the same quarter-hour pass; this **spends plan
quota** (a translation call per 32 chapters, one for the overview, one check,
and up to four repairs with their checks). Its runs are `book_summary` runs on
the translated edition with `processor_version = book-summary-translation-v1`.
The `summary_runs` and `summary_calls` views list originals only; read a
translation's run in the Django shell
(`PipelineRun.objects.filter(stage="book_summary", edition__slug=...)`).
`repair_book_summary` repairs a translation by its own edition slug.

### Repair one refused summary on a named subscription

With owner approval to use that account, run
`python manage.py repair_book_summary <edition-slug> --account <subscription>`
in the active hosted Studio planner. This command **can spend plan quota**.
It queues a single public original, or a translation of one, with an earlier
editorial refusal. It
requires a fresh meter and respects account pauses, the session limit and
the provider budget. It cannot fall back to another account or an API key.

The worker must find every reading, draft and first review by content in
the ledger. A cache miss holds the job. Only the allowed patches and
their reviews can use the selected subscription. Check `summary_runs` for
the result. A later automatic dispatch clears the account choice.

A draft refused after its four repairs (`MAX_REPAIRS = 4`, two until 26 December
2026) is not taken up again:
every answer is kept, so a second run would only read the same refusal. Add
`--more-rounds` to give that draft four more repairs, each with its check, on
top of what was paid for. The allowance is kept on the run
(`summary["rounds"]`) and can be granted again.

## The local stack

- The image copies `src/` at build time. After any change under `src/` or to
  `pyproject.toml`: `docker compose up -d --build web worker`. Environment-only
  changes: `docker compose up -d web worker`. `docker compose logs -f web
  worker` when something looks stale; hard-reload the browser for static files.
- The `clock` service sends the productions their ticks (`manage.py
  production_clock`). It has an image of its own: after a change to
  `productions/clock.py` or the command, `docker compose up -d --build clock`.
- **Do not rebuild while a paid job is running.** Replacing the worker
  container kills its task; tasks are acknowledged on receipt, so the broker
  does not redeliver, and the run stays "running" (next section). The edition
  page lists queued and running jobs at the top; wait for them, or accept a
  reconciliation. The broker's own acknowledgement timeout is six hours
  (`compose.yaml`) so the broker never kills a long job itself; Celery's task
  time limit is two hours (`CELERY_TASK_TIME_LIMIT`).
- spaCy models are wheels in the image; the embedding model is downloaded on
  first use, so the first offline alignment after a fresh image takes minutes.
  After changing a model pin: `manage.py check --tag nlp`.

## AI on this machine: plans and API keys (3 December 2026)

The dashboard entry "AI on this machine" lists what this environment can call
itself: the plan accounts signed in with a CLI here and the API keys added
here. The laptop and production each show their own.

- Each provider has one switch. **Off** pauses every account of it
  (`plan_pause.SWITCHED_OFF`); **In order** spends the list top down;
  **Balanced** sends a call to the plan account with the least of its week
  used; **Side by side** (24 December 2026) starts every call at another plan
  account, so that all of them work at once: the way to use up several
  accounts fast, since one account answers only so many calls a minute.
  Choosing a mode switches the provider back on.
- **Add an API key** (Claude only, and only where `AI_PLANS` names
  `claude-code`, since the key is used through that CLI): a name, the key, a
  monthly budget in dollars. It becomes the account `key-<name>`.
- A key is asked after the plan accounts whatever the mode, because a call on
  it costs its list price. "Spend first" can still put one first by hand.
- A key stops for the month once its calls have cost its budget
  (`ApiKeyAccount.monthly_budget_usd`, counted from what the CLI reports per
  call). Its month turns on the day set beside the budget (`reset_day`, 1 unless set, UTC;
  since 28 December 2026): set the day the organization's credit is given anew.
  Changing the day keeps what was already counted. The key is paused with a
  note when the provider refuses it for credit or for the key itself. Press Run after topping it up.
- The key is encrypted under a key derived from this environment's
  `SECRET_KEY` and never shown again. To read one back:
  `python manage.py shell -c "from almonium_studio.catalog import api_keys; print(api_keys.environment('claude-code', 'key-<name>'))"`
  on that environment. If `SECRET_KEY` changes, stored keys cannot be read:
  remove them and add them again.
- **A broken entry is mended by the machine that wrote it, by itself.** A
  timer on each (`almonium-lexicon-repair.timer`: the laptop's is in the
  laptop's in `lexicon/systemd/`, the Oracle host's in infra)
  runs `repair_v4.py --mend 20` every ten minutes: a rule first, then a call
  of under a cent for the broken places, then one rewrite, 100 calls a day at
  most. The five-minute sync shares no entry that still waits for a mend.
  "Broken entries" under Entries shows the outcome and the words still out.
  `docs/LEXICON.md`, "Broken entries", has the rest.
- **Entries reach the dictionary service from the Oracle host, by
  themselves.** Its timer `almonium-lexicon-publish.timer` (infra,
  `lexicon/host/publish-entries` here, installed by infra) ingests and publishes what is new
  every five minutes to `lexicon.almonium.com`, which production and staging
  both read, and each pass shows under Entries on the studio's dashboard as
  the target "Dictionary" ("prod" until 4 December 2026). "Send everything
  again" there does that. The laptop's page offers nothing to publish
  to (`LEXICON_PUBLISH_TARGETS` is empty there since 16 December 2026): the laptop keeps no
  dictionary, its studio looks senses up in the live one (`LEXICON_URL`, `LEXICON_SECRET`: a key
  that cannot publish), and one place decides what the dictionary holds. Production's studio
  asks the same way since 24 December 2026 and no longer reads the dictionary's database, so
  that it can run on a server of its own; a dictionary that does not answer is waited out
  (`sense_candidates.DictionaryAway`), a refused key fails the job. The sense ids are in
  the written entry files since 25 December 2026 and reach every machine with the sync; the
  clean entries (`out/lexicon-s4`) are each machine's own and are not shared.
- **Single questions have their own lane where `ASK_QUEUE` is set.**
  Production sets `ASK_QUEUE=asks` and runs the container
  `almonium_studio_asks_prod_<slot>` for it: one process when idle, up to four
  as questions queue, 4 GB at most (infra's `app-compose.yaml.j2`; the cap is
  `--autoscale=4,1`). A book job on `plans` no longer delays a dictionary
  word. The switches of "AI on this machine" govern both lanes.
- **Writers and the running workers.** A dictionary writer asks through the
  gateway. With `LEXICON_GATEWAY_URL` empty it starts `./plan-manage ask` for
  every word. Set to this processor's API (`http://localhost:8000/api/v1` on
  the laptop) it posts the request to `internal/ai-requests/` and a plan
  worker that is already running answers it. Before setting it: restart the
  plan workers (`./plan-service restart`) when no plan job is running, so they
  know the new job; the next pass of the writers' timer then rewrites each
  writer's environment file and restarts the writers that are running.
- `COVER_JUDGE=` (empty) keeps an environment from judging covers. Production
  chooses its own since 22 December 2026, when the laptop's sync was switched
  off.

## Book covers

When the cover judge is configured on a plan, the production clock schedules
a check at startup and every six hours. Ordinary workers refresh each museum
index once a week. They stream the Met Open Access CSV and the Art Institute
of Chicago archive independently. A missing or short download leaves the last
successful index in use. Chicago's image server refused automated requests,
so Chicago candidates must also occur in a pinned image snapshot on Hugging
Face (bruel/aic-artworks). Its revision and URL format must agree with
`CoverSource` in the backend. Rights and artist credits come from the museums.

For a new public work, Studio first asks the backend for Commons illustrations.
If none passes visual review, the judge proposes up to six queries about the
setting, era and motifs. Studio searches the museum indexes, then tries the
queries individually on Commons. It excludes source pages already in use.
The second look sends the original and a sheet of up to eleven square previews
to the same cover judge in one call. Studio reproduces the web shelf’s ink and
paper at 196 pixels. Positions run from 0 to 100 percent of the spare width
or height. The judge can pick only a displayed square, or zero to try another
candidate. Flat slices are excluded before review. A response with an invalid
number leaves the work undecided. The gateway reuses judgments by request
content and image digests, including the preview sheet.

Completed searches last seven days in `CoverSearch`. A partial list can yield a
winner. An interrupted search with no winner stays pending. The clock staggers
missed works and picks up completed misses again after 30 days. Approvals and
takedowns stay out of that queue. To inspect freshness, check the source, count
and updated_at columns of `MuseumIndex`. Use `manage.py choose_covers --limit 1`
on the judging host to process one pending work through the normal paid path.

## The plan worker (owner's machine only)

Level adaptation can run on one of the owner's plans instead of the API: set
`ADAPTATION_GENERATOR` in `.env` to a seat such as `codex:gpt-6.2-astra`, then
`docker compose up -d web worker` and install the host worker once with
`./plan-service install main`.

- `./plan-service install <name> [codex home] [claude config dir]` writes a
  systemd user service for `./plan-worker` (this checkout, this shell's
  `PATH`, so install it from a shell where `claude` and `codex` run). It
  starts with the machine, comes back after a crash, and is restarted with
  `./plan-service restart` after a change to `src/`; `status` and
  `logs <name>` show what it is doing. Restart it when no plan job is
  running: one cut off mid-way goes back to the queue and its run may need
  retrying from the edition page. `./plan-worker` in a terminal still works
  for a one-off; do not run both.
- Each installation also runs a separate `./plan-worker live` process on
  `asks-live`. For an existing installation run `./plan-service install-live <name>`
  once. This starts only the interactive worker and leaves batch jobs running.
  Almo, Daily Read, meaning lookups and the metadata step of a reader's live
  import share this queue. Scheduled imports and metadata retries use
  `LOCAL_PLAN_QUEUE` (`plans` locally, `plans-local` on the Studio server).
  The live inference queue must be distinct from batch queues.
- **Pausing one plan account, or all of them.** The dashboard's meter panel
  has a Pause/Run button per account, an optional "Pause at" percent that
  pauses the account when the meter timer sees its week cross it, and Pause
  all / Resume all. The accounts of each plan are a pool every worker shares:
  each call takes the first unpaused one in the panel's "Spending order",
  and moves on to the next when the CLI says an account's allowance is used
  up. Per plan, "In order" spends the account numbered 1 until it refuses or
  is paused, then 2 ("Spend first" moves an account to 1); "Balanced" sends
  each call to the account with the least of its week used at the last
  meter reading; "Side by side" draws the order of the plan accounts anew for
  every call (`PlanRouting.Mode.SPREAD`). All are read on every call: no restart. The order starts
  as `CODEX_HOMES` / `CLAUDE_CONFIG_DIRS` list them (the meter timer numbers
  an account that has no number yet) and is the dashboard's after that
  (`PlanAccount.priority`, `PlanRouting`). With every account of a plan paused, a call
  on that plan holds its book without a start, and the meter timer starts it
  again once one is open. Only with every account paused (Pause all) do the
  workers stop taking plan jobs (the queue keeps them, nothing is paid), and
  that survives a worker restart. Workers register themselves when they start
  (`PlanWorker`); the pause is a `PlanAccountPause` row.
- **An account paused at its limit.** The meter's timer pauses an account whose week or
  five-hour session crosses the limit set on its row ("Paused at 100% limit"), and since
  3 December 2026 lifts that pause by itself once the window resets under the limit; before,
  only the session's pause was lifted and a week's stayed until someone pressed Resume. A
  pause set by hand is never lifted by a reset.
- **Pausing and resuming the plans.** When the plans' allowances are used up,
  stop the workers taking steps rather than stopping the workers:
  `celery -A almonium_studio.config control cancel_consumer plans
  --destination plans-main@yoga,plans-second@yoga` (from `plan-env`), and
  `add_consumer` to resume. Steps wait in the queue, the janitor leaves the
  silent jobs alone, and nothing is paid. A refused call makes the book wait:
  its line says "The plan's allowance is used up … Going on as soon as the plan
  answers" (next entry), the
  refused attempt counts no start, and the step's 3-hour clock does not run
  meanwhile. Books held this way before 16 November 2026 are still lifted by
  `manage.py requeue_held` (`--allowance` for those alone, which the meter
  timer does once an account answers). Never restart a
  plan worker with a production under way; look at `catalog_pipelinerun`, not
  at Celery, to know.
- **Whether a plan answers now** is one record for every worker on every server
  (`PlanRefusal`, `spending/plan_health.py`). An account's first refused call closes it for
  all; the panel then says "Used up since …". One call every 5 minutes
  (`plan_health.ASK_AGAIN`) looks whether it answers; an answer, or a meter with room at the
  quarter-hour reading, opens it, whatever reset date was announced. Jobs held for a plan wait
  in `catalog_waitingjob` with its name in `plan` and all go when it opens; they spend none of
  their tries. To have an account asked at once, delete its `PlanRefusal` row. The log says
  "is closed" and "is open again" with the reason. Fable has a limit of its own and a row of
  its own (`scope` "fable").
- **The network went down.** Nothing to do. A call that cannot reach its
  provider after one retry makes the book wait, as a refused call does, and
  the step is tried again every 30 minutes with no start counted.
- **Many books under way.** A step whose job is still queued for a worker is
  given 12 hours (`production.QUEUED_TIMEOUT`) instead of 3 before the book
  is held as "Nothing finished". Since 24 December 2026 both count from the
  last answer a model gave for the step's edition, so a long reading that is
  moving is waited for, a day at most (`production.STEP_LONGEST`).
- **The dictionary's state.** Operations → Entries shows what the entry writers
  have written. The host timer `almonium-lexicon-status.timer` (a user unit in
  `~/.config/systemd/user`, every 5 minutes since 3 December 2026; a run takes about
  30 seconds once its checks are cached) runs the backend's
  `lexicon/lexicon_status.py`, which writes
  `lexicon/out/status/status.json`. Each writer's row shows how much of
  its list has an entry, and "Lists" under the writers shows every healthy and rewrite
  list: its words, what is left and how deep it goes in frequency; `compose.yaml` mounts that folder
  read-only into the web container (`LEXICON_STATUS_DIR`, `LEXICON_STATUS_FILE`). A page
  that says "stale" means the timer stopped: `systemctl --user status
  almonium-lexicon-status.timer`.
  The Oracle server sums its own entries the same way since 4 December 2026: the infra
  repository's `almonium-lexicon-status.timer` (a system unit, every quarter of an hour)
  writes `/home/almonium/lexicon/data/out/status/status.json`, and production's web
  container reads that folder. There: `systemctl status almonium-lexicon-status.timer`.
- **Starting and pausing entry writers.** Operations → Entries → Writers. Each row is one
  writer: account, language, headword list, workers, and the percent of the five-hour window
  it pauses at. Add one with the form (two writers may not share a language's list), Start or
  Pause it with its button. Nothing runs in the web container: every minute the host
  timer `almonium-lexicon-writers.timer` (installed with `./plan-service install-lexicon`) runs
  `plan-manage lexicon_writers --reconcile`, which starts each writer that is on as the user
  service `almonium-lexicon-writer@<id>` under `systemd-inhibit`, stops the others, and writes
  each one's state and last log line back to the page. A writer's log is
  `lexicon/out/logs/writer-<id>.log`; one that reaches the end of its list
  switches itself off. `systemctl --user list-units 'almonium-lexicon-writer@*'` shows them
  on the host.
- **Reading the ledger for waste.** The dashboard's "Spend guard" line is the
  day's reading: on production the planner makes it (`factory_tick` calls
  `spend_guard.record_if_due` once the newest report is a day old), on the
  laptop `almonium-spend-guard.timer` at 06:30; "Run now" reads it again,
  `./plan-manage spend_guard` prints it. Since 24 December 2026 the database
  hashes the payloads and the reading takes under a minute and about 170 MB;
  before that it took 13 GB and was not safe to start by hand. It also says what the day
  paid for answers that were refused (red from `REFUSED_ALARM_USD`, $1): the newest report's
  `refused` names the kind of work. And it counts the calls that were cut off with
  their worker, which cost the plan and left no answer (`jobs/cut_off.py`; red from
  `CUT_OFF_ALARM_CALLS`, 10 in the day): `./plan-manage spend_guard` prints them day by day
  for a week with what they had sent, and `cut_off_work` in the report names the work that
  was lost and has not been asked again. A call counts as cut off 75 minutes after it
  started without returning (`cut_off.longest_call()`). A red line means something
  was paid twice in the last day, a twin edition stands, a window is asked on
  every tick, or paid text was purged: open the newest report
  (`SpendGuardReport.report`) for the stage, model and count behind each
  number before queueing more books.
- **Restarting a plan worker.** `./plan-service restart` refuses while
  `manage.py running_plan_jobs` lists a job a worker is running (a restart
  kills the calls in flight and leaves their runs running for ever). Pause the
  queue (`cancel_consumer plans`), wait for the list to empty, restart, then
  `add_consumer`. `./plan-service restart <name> --force` overrides it.
- **Purging a failed adaptation.** The edition page refuses to purge an
  adaptation that was never written out but whose chapters were paid for:
  queue the book again and the write takes those chapters. A copyright claim
  purges regardless.
- **A production that died after writing its book.** Queue the source again
  (`requeue_held`, or the production form); the new production adopts the
  finished adaptation it finds in review at that level and judges it, so the
  book is not written twice. The dashboard shows such an adaptation as
  "Production · <step>" rather than "needs review": the production closes
  those review items itself at its verdict. An adaptation that reads "needs
  review" with no production under way is one a person has to open.
- **Looking at many books without keeping them.** `manage.py shake_down
  --languages en,fr --per-language 20` downloads Gutenberg's most read books
  per language, cuts each as ingest would, judges the shape
  (`sources/source_shape.py`) and records the verdict in `SourceShape`; the
  file is deleted and no edition or AI call is made. `--ids 46,2650` looks at
  named books, `--urls` at EPUB addresses on any library host (Standard Ebooks
  addresses end in `?source=download`); `--again` measures recorded ones once
  more.
- **One worker per pair of accounts.** A worker works on the Codex account
  its `CODEX_HOME` names and the Claude account its `CLAUDE_CONFIG_DIR`
  names, which is how the CLIs themselves choose an account. A second plan
  account is a second login directory (`CODEX_HOME=~/.codex-2 codex login`,
  `CLAUDE_CONFIG_DIR=~/.claude-2 claude login`) and a second worker on it:
  `./plan-service install second ~/.codex-2 ~/.claude-2` (leave an argument
  out to share the default account). The workers share the queue, so a book
  is spread over the accounts as its jobs come up. `CODEX_HOMES` and
  `CLAUDE_CONFIG_DIRS` in `.env` name every account whose meter
  `manage.py plan_meter` reads and a production records. `install` also
  puts a timer on the host that records every account's meter every
  fifteen minutes (`plan_meter --record`); the catalogue page shows the
  last reading of each as "Plans this week", marked stale when the timer
  has not run for an hour.

- **The factory** (`productions/factory.py`) is a second timer `install` puts on
  the host, every fifteen minutes: `manage.py factory_tick`. A tick tells
  Almonium how every book under way is getting on (the signed internal
  surface, `ALMONIUM_API_URL` + `ALMONIUM_STUDIO_PUBLISHER_SECRET`), and if
  fewer than `FACTORY_MAX_PRODUCTIONS` books are between download and
  promotion and every plan has more than `FACTORY_RESERVE_PERCENT` of its
  week left, asks Almonium for the wanted queue, reserves the first row with
  a free text the processor reads and ingests it; once the text is on the
  shelf the production is queued (`FACTORY_LEVELS` where the book is wanted
  in its own language, else a translation into the wanted language) and the
  finished editions are promoted and published to `FACTORY_PROMOTE_TO`.
  Before the wanted queue (28 November 2026) the tick asks
  each target named in `FACTORY_LIVE_FROM` in turn (comma-separated names,
  `prod` on the owner's host; `FACTORY_PROMOTE_TO` when unset) for
  its export listing and takes the first edition
  marked `awaiting_levels`: a book a reader opened as it arrived, on the
  shelf there with a stand-in level. It is pulled here, a production of
  `FACTORY_LEVELS` is queued for it, and the promotion back to that same
  target publishes the
  judged level over the stand-in. One such book a tick, counted toward
  `FACTORY_MAX_PRODUCTIONS`, never tried twice by the factory itself; the
  two environments must support the same bundle schema or the tick logs
  why and goes on to the wanted queue.
  A book opened in the factory's own environment is taken first and made
  where it is (2 December 2026): production runs a `plans` worker and a
  `planner` loop (plan meter every 5 minutes, factory tick every 15) on the
  sign-ins under `~/.local/share/almonium-factory-pilot` on the host, with
  `FACTORY_WANTED_QUEUE=false` so it makes only opened books, two at a time
  (`FACTORY_MAX_PRODUCTIONS=2`, every `*_WORKERS` setting 1). The `plans` worker
  grows when jobs queue, as far as its server's load allows ("How many jobs run at once"). A books deploy
  replaces that worker: a job cut off goes back to the queue.
  `FACTORY_ENABLED=false` (the default) says this host makes no books and
  keeps the tick from doing anything. Where it is on, the catalogue page's
  "Books under way" panel has the factory's Start and Pause (paused until
  first started; a paused factory still reports and starts nothing new) and
  lists every book under way, the factory's and the ones started by hand,
  with a Pause each. A paused book's production starts nothing new: a step
  already running finishes and is adopted on Resume, and the time paused
  does not count against a step's timeout. The plan-account pause in the
  meters popover is the other lever: it stops the workers, not the books.
- **Finish started work only** (`productions/only_started.py`, the `only_started` field of
  `FactorySwitch`, the button in the same panel; since 1 December 2026): while it is on,
  nothing new is begun. The factory starts no book, `queue_production` refuses a production
  from nothing (by hand, `produce`, the factory, a book a reader opened), and a production
  under way records a level or language nothing has begun as `not started` instead of
  starting it. That outcome does not fail the production. A B1 or B2 probe finishes and
  saves its verdict. If it passes, the full adaptation stays `not started` unless a
  whole-book job for that level already exists. This applies to the book page and
  commands too. Queued, interrupted and failed drafts can resume. After allowing new
  work, order the level again to reuse a current verdict. Held productions still
  resume with what they carry.

- Chapter pilots, floor probes and whole-book adaptations are then sent to the
  `plans` queue. The container worker never takes that queue, because the
  Claude Code and Codex CLIs are signed in on the host and not in the
  container; `./plan-worker` is a second Celery worker, on the host, that
  takes only that queue. **With the setting on and `./plan-worker` not
  running, those jobs wait in the queue**; nothing fails, nothing is paid.
- It reads the stack's `.env` and reaches the database and broker on their
  published ports (5433, 5673). It runs the code in the working tree, not the
  image: restart it (`./plan-service restart`) after changing `src/`, as you
  rebuild the containers.
- A job on a plan uses up part of the plan's weekly allowance and is recorded
  at that share of the plan's price (`ai/pricing.py`). `manage.py plan_meter`
  reads the weekly window from the signed-in Codex CLI's account usage endpoint.
  It uses no model turns and still reads the meter when the week is exhausted.
- **Who does a job is named one way**: a seat, `provider:model[:effort]`, in
  `ADAPTATION_GENERATOR`, `GLOSS_WRITER`, `DIFFICULTY_JUDGES`,
  `FIDELITY_AUDITORS` and `TRANSLATION_REVIEWERS`. The exception is
  translating itself, which the product's API orders by tier
  (`PRODUCTION_TRANSLATION_TIER` picks the tier a production uses).
- `DIFFICULTY_JUDGES` and `FIDELITY_AUDITORS` name the pilot's blind judges and
  fidelity auditors the same way, e.g.
  `claude-code:claude-opus-5-6,codex:gpt-6.2-sol` and
  `claude-code:claude-opus-5-6,codex:gpt-6.2-sol:medium`. Each judge reads
  `DIFFICULTY_READINGS` times (three) and its middle reading counts. The
  stricter judge's level is the one kept with the text; whether the text holds
  its target is decided by the easier one, since 25 December 2026
  (`pilot_difficulty.holds`: one judge at the target is enough). A `gpt-` judge reads an adaptation with a note of
  its own, `FREQUENCY_NOTE` (prompt version 7, 8 in other languages), since 23
  December 2026; every other judge reads with `WORDING_NOTE` (5 and 6). Two
  auditors each read the whole pilot, and a material finding only one raised
  holds the gate only if the other confirms it. A plan seat in any of the three
  settings sends the adaptation tasks to the `plans` queue. Left empty, the
  pilot is judged and audited by the API's models as before. A probe records
  its generator, judges and auditors, so changing any of them makes the level
  probeable again.
- A Claude model is named in full, with its version: `claude-code:claude-opus-5-6`,
  never the CLI's `opus`, which follows the newest model and would change a
  judge under its own readings. Moving to a new version is a settings change,
  and makes the readings and audits of the old one out of date, as it should.
  Pages print the name the short way, `opus-5.6`.
- `./plan-manage <command>` runs `manage.py` on the host with the same
  settings, for the commands that call a plan's CLI: `plan_meter`,
  `translate_on_plan`, `review_translation`, `check_adaptation_wording`.
- **A translation is checked by itself**, however it was ordered (the product, the
  edition's page, `translate_on_plan`, a production). It stays in `review` until both
  editors have read it and their corrections are in, and cannot be published before
  (`translation_gate.translation_blocker` says why). Production's factory timer takes what was left
  behind, three at a time (`production.CHECKS_AT_ONCE`), and tries again after a day
  (`CHECK_RETRY`) where a used-up plan stopped it. The log line "Published with a serious
  finding both editors stand behind" names books that need a look at why the
  production held them: its page says the reason.
- **One button for a book's adaptations: a production.** On the source
  edition's page, "Produce" under Level adaptation, or
  `./plan-manage produce <source slug> --levels B2,B1 --languages uk --follow`. First it
  asks Almonium whether the work may be prepared at all (signed
  `POST /internal/books/publications/rights-check`, the work's slug, title, author
  and year): a work under copyright in Ukraine or Germany, where editions are made
  and hosted, holds every target with Almonium's explanation before anything is
  spent. An unknown verdict (usually a missing death year) and a check that could
  not be made (API down or not configured) go ahead with the reason in the log;
  the panel shows the verdict, and Almonium checks the publication again. Then, level by
  level, highest first, it has the source's chapters read, runs the probe,
  writes the book, has the judges read it, mends a chapter read above the
  target (its cited paragraphs once, the whole chapter once unless it is over
  100 blocks or 40,000 characters, then its cited paragraphs up to
  `production.MORE_ROUNDS = 3` more times),
  has both
  auditors read it, writes in the corrections more than one model stands
  behind and rewrites the paragraphs of the findings that name none, sends the
  chapters those touched back to the judges and auditors
  (`production.SETTLE_ROUNDS = 5` rounds at most), and ends with the level ready or held with the reasons. A
  ready level is signed off with no person recorded (`--no-sign-off` stops at
  the verdict); it is promoted only with `--promote-to <target>`. A held
  level stops the levels below it. A failed step is started once more; a step
  nobody has worked on for three hours holds the book, and so does one that
  is not finished after a day. The page shows where it is
  and what it did. It is a run on the source edition that a short task moves
  forward every half minute, so it survives a restart of the worker.
  `--languages uk,de` adds translations, made beside the levels on a track of
  their own, whatever becomes of the levels: each is written
  (`PRODUCTION_TRANSLATION_TIER`; on the Codex plan the model named by
  `CODEX_TRANSLATION_MODEL`), read by the two editors, corrected where both
  stand behind a correction, and signed off unless a serious finding they
  agree on could not be placed in the text. Since 1 December 2026 such a
  finding first has its paragraph rewritten for its meaning
  (`adaptation_wording.repair_translation_chapter`; since 26 December up to
  `SETTLE_ROUNDS` = 5 times while a rewrite changes something, counted in the
  production's `repaired` across restarts) and read again by the
  editors; only what they still both stand behind holds it. A language that already has a
  translation in the same register is reviewed, not translated again. A
  translation started again asks only for the chapters it has no answer for:
  an answer is found by the chapter's own paragraphs and prompt, whichever
  model wrote it (`ai_translation._paid_before`, since 24 December 2026; the
  model's name is not part of it since 25 December, and a model whose
  chapters are to be written again is named in `DISCARDED_TRANSLATORS`), also after the
  source was cleaned or recut elsewhere, and one refused chapter still refuses
  the whole translation, with the chapter and the reason in the hold.
  Chapters written in another Studio's ledger are brought over by paragraph
  with `manage.py carry_translation FILE` (`--read SLUG ...` where the answers
  are, then the file here; `--start` files them and has the translation
  written, asking only for what is left). Since
  24 December 2026 a chapter that changed after its reading (a correction
  written in, a paragraph rewritten) sends the editors its changed paragraphs
  only, and what they found in the others is kept
  (`translation_review.read_by_both`, `_keep_findings`); a paragraph the
  rewrite left as it was keeps its finding and holds the translation. How
  many chapters each step takes at once is what the server has room for
  (`jobs/side_by_side.py`), not a setting.
- **A judge moved to its next model does not read again.** Changing a model in
  `DIFFICULTY_JUDGES` keeps every answer the earlier model gave
  (`pilot_difficulty.stands_for`, since 25 December 2026): the same provider, asked the same
  way, is the same judge. After the change a book's analysis shows as not current until it
  is run once more, which asks nobody where the text is what was read. To have one model's
  answers read again, put its name in `pilot_difficulty.DISCARDED_JUDGE_MODELS` (empty) in a
  commit that says why in the pipeline decisions; nothing else discards an answer.
- **Editors moved to their next models do not read a translation again.** Changing a model
  in `TRANSLATION_REVIEWERS` keeps every reading the earlier model of the same provider made
  at the same effort (`translation_review._versions`, since 25 December 2026): after a
  correction the new editors are sent the changed paragraphs alone. To have one model's
  readings made again, put its name in `translation_review.DISCARDED_REVIEW_MODELS` (empty)
  in a commit that says why in the pipeline decisions.
- **Auditors moved to their next models do not read again.** Changing a model in
  `FIDELITY_AUDITORS` keeps every finished audit and every paragraph's reading
  (`fidelity_audit.stands_for`, `standing_audit`, since 25 December 2026): a level audited by
  the earlier versions stays "Current", and after a correction the new versions are sent the
  corrected paragraphs alone. Changing the effort, the prompt version or the window size is
  another audit. To have one model's audits made again, put its name in
  `fidelity_audit.DISCARDED_AUDIT_MODELS` (empty) in a commit that says why in the pipeline
  decisions.
- **A new adapter model writes only what is not written.** Changing the model in
  `ADAPTATION_GENERATOR` keeps the windows of a level that did not finish
  (`adaptation._paid_answer`) and the chapters its passed probe wrote
  (`book_adaptation.probe_chapters`, since 25 December 2026). A level whose probe failed is
  probed again by the new model. To have one model's texts written again, put its name in
  `adaptation.DISCARDED_ADAPTERS` (empty) in a commit that says why in the pipeline
  decisions.
- **A chapter is out of date only when its own words change**
  (`chapter_projections.made_from_these_words`, since 25 December 2026). A corrected
  paragraph elsewhere in the book, a new chapter number or a new title leaves a chapter's
  level and description "complete". After a release that brings this to a database with
  older levels, run `python manage.py fill_chapter_words` once in the web container; it
  prints the books whose chapters were marked out of date with their words unchanged.
- **Where judges are configured they are the chapter analysis.** With
  `DIFFICULTY_JUDGES` set, "Analyze" on an edition's page (and the analysis
  queued after an import, a generation or an edit) has every judge read every
  chapter, on the host worker, as many chapters at a time as there is room for.
  The strictest judge decides the level a chapter is shown at and its reading
  supplies the chapter's description and recap (whether an adaptation's
  chapter holds its target is another question, and one judge at the target
  answers it: "A level one judge holds"); the single API model is not asked. An
  original is read by the whole rubric and once per judge. An adaptation is
  read for its wording alone: once per judge, and `DIFFICULTY_READINGS` times
  each only where their first readings give different levels. A chapter the judges have
  read as it stands is never read again, so asking twice costs nothing. With
  no judges configured, as on a deployed environment, the single model reads
  as before.
- **A disputed chapter does not hold an adaptation.** One substantive
  chapter in ten may read one level above the target when one judge reads it
  there and another at the target; the edition page lists such chapters. Both
  judges above the target, two levels above, or more such chapters than the
  allowance, and the gate holds as before.
- **A whole adapted edition** is held to the level its probe passed at by
  `./plan-manage check_adaptation_wording <slug>`: the pilot's judges read
  every chapter for its wording, and where they have read a chapter's current
  text their level is the one the edition's gate uses. `--revise` sends a
  substantive chapter read above the target is mended: the adapter rewrites the
  paragraphs the judges cited, and the whole chapter once if that was not
  enough (one too long for that is only rewritten by paragraph here). A
  production gives every such chapter up to three more rounds by paragraph. A corrected phrase keeps the judges' reading: a chapter that changed
  by two percent of its words or less carries it automatically, measured
  against the text they really read. Run the command again after larger edits,
  or after editing a chapter read above the target; the judges read only
  those.
- **Applying audit corrections.** A correction is offered for one click only
  when writing it over the quoted words cannot repeat the sentence beside it;
  otherwise the editor sees it and edits by hand. Before this guard, applying
  119 corrections in bulk left sixteen paragraphs with a repeated sentence.
  Since 23 December 2026 the same guard (`fidelity_audit.misfits`) also holds
  back a correction that would double a word at its edge ("But But she"), start
  a new sentence inside another, or leave "..." where words are missing, and
  `usable_suggestion` holds back a correction with a note to the editor in it
  ("(or: ...)", "Check whether ..."). `produce` gives the paragraph of such a
  finding to the adapter instead, serious or minor, when both auditors stand
  behind it (minor ones since 24 December 2026). A doubled word that is
  already in a finished text is taken out in place with `text_cleanup.clean`
  and an `Edit`, which keeps the paid readings; never by editing the block.
  A passage the book lacks goes in with the same call and
  `Cleaning(inserts=[(block it follows, [Passage({edition pk: words, ...}, kind), ...])])`: its
  words in every edition made from the original, never in one alone. The rest keeps its paid
  results, and the new passages of a translation that had passed go to both editors by themselves.
  A light copy cannot be sent to them: have its words checked before they go in
  (24 December 2026).
  A preface the book lacks is a chapter of its own: `Cleaning(opening=[Passage(words, "heading"), ...])`
  opens it before the first chapter of every edition, as front matter (24 December 2026).
  Small findings do not run out: each audit pass raises new ones, and the two
  auditors sometimes want opposite things. `produce` settles the ones both
  stand behind; what one auditor alone raised is optional reading, not a queue
  to empty.
- With `FIDELITY_AUDITORS` naming two auditors, the edition's fidelity audit
  (the page's button) is read by both, as many chapters at a
  time as there is room for, and runs on the host worker.
- Set `CODEX_BINARY` in `.env` when an old `codex` is first on the path.
- A deployed environment leaves `ADAPTATION_GENERATOR` empty and is unchanged.

## A run stuck in "running"

Symptoms: a pipeline run shows running with no worker activity; a book
adaptation stops with "A chapter is still running; reconcile it before
retrying"; a fidelity audit says "already running; inspect its ledger before
retrying".

Cause: the worker was lost mid-request (rebuild, restart, out of memory, the
two-hour limit). The request that was under way has no stored answer and is
made again when the job is started again; every answer that was saved is reused.

What is automatic is the closing: a worker that starts marks failed every job
of a kind one process works from start to end (metadata translation, chapter
analysis, adaptation, glosses, sentences, lexical, source QA) that nothing has
touched for two hours, saying it was left behind (`jobs/janitor.py`;
`manage.py close_abandoned_runs` does it on demand, `--dry-run` lists them).
A closed job is started again the usual way, and every paid result it had
saved is reused. Jobs that wait on a Batch at the provider or on a promotion
target are not closed: silence is what waiting looks like there.

Since 26 December 2026 the small jobs that follow a change of text (sentences,
lexical, source QA) are closed by the clock once silent for five minutes
(`janitor.TEXT_JOB_SILENT`): a release left them "running" on a text that had
moved on, and the book waited half an hour for each.

### How a worker recovers a delivery

Every Studio task uses `StudioTask` in `config/celery.py`. When a worker
takes a message, `jobs/delivery.py` records its ID, arguments, queue,
time limits and remaining chain in `WaitingJob`. The worker acknowledges
the message after handling it. Plain function calls use their caller's delivery.

- **Initial dispatch.** Work queued with a database change gets a
  `JobDispatch` in that transaction. A rollback cancels both. The commit
  callback sends it immediately. The clock takes any unsent rows at least
  30 seconds old, with the quarter-hour factory pass as backup. Both use
  the same message ID and routing options. A failed broker send outside
  a transaction also goes to this outbox. Expiring production ticks have
  their own schedule. A send followed by a crash can still reach the
  broker twice.

- **Worker loss.** One heartbeat renews the receipt and the run or stage
  leases every minute. The clock sends the message after five minutes of
  silence. Another copy of the same message leaves the first one's receipt
  alone. Two different messages watching the same run serialize their
  claim on the run. Workers check ownership around external calls, before
  checkpointing and before chain completion. An expired worker cannot
  renew its receipt. Its local write guard stops further ORM writes after
  the deadline, including in parallel chapter work.
  A delivery that repeatedly kills its worker stops after three
  recoveries. Inspect memory and the worker log before starting it again.
- **Deployment.** A draining worker hands off before starting another job
  or at the next safe boundary in a long job. The clock can send it in
  the next round. A handoff consumes no retry or crash allowance.
- **Outage.** `jobs/retry.py` checks typed causes, including wrapped HTTP
  and database errors. The wait doubles from 30 seconds for transport
  failures and 5 seconds for database contention to at most 15 minutes.
  Random variation spreads the retries by up to a quarter. An explicit
  service wait including HTTP `Retry-After` sets the earliest attempt.
  There is no attempt
  limit for outages. The clock runs every 30 seconds. If PostgreSQL cannot
  store a receipt the worker returns the message to the broker. A broker
  failure while sending due waits leaves the rows for the next round.
- **Shared outages.** After three consecutive transport failures with
  no gap longer than two minutes, workers pause calls to that service
  for a minute. One worker gets a five-minute lease to try it again.
  A successful probe clears the pause. Another transport failure doubles
  the cooldown up to 15 minutes, subject to the service's minimum wait.
  Other services continue. The checks cover model providers, book sources,
  sense lookup, cover requests, import events, promotion and publication.
- **Concurrent purchases.** A worker about to call a provider claims a
  digest for five minutes and renews it on the heartbeat. Another worker
  seeking that digest waits. An outside request rechecks its cache after
  acquiring the claim and holds it until the ledger records the answer.
  Direct provider calls release the claim on return.
- **Lost answers.** A worker records the attempt before sending, then
  saves the reply in `PurchaseReceipt` before handing it to the caller.
  Outside calls remove the receipt in the transaction that writes the
  ledger. Other workers remove saved replies on successful job completion.
  After worker loss the replacement reuses an available reply. For a
  missing OpenAI batch confirmation it looks for the attempt UUID among
  the first 100 batches returned by the provider. A failed lookup is
  retried without resubmitting. A matching batch continues under its
  original ID.
- **Unconfirmed cost.** If the claim is free and there is no recoverable
  answer or matching batch, the job can buy the request again without
  operator intervention. A crash just before the reply was saved can
  therefore cost a second charge. Spend guard reports the number of
  replacement attempts with unknown earlier charges separately from
  confirmed duplicates. This count measures exposure. A provider may
  have charged neither attempt. The command `./plan-manage spend_guard`
  and the dashboard show the count when it is nonzero.
- **Holds and decisions.** A closed plan waits for a trial or reopening.
  Spending holds use no job retries. Bad input, an editorial refusal, a
  publication conflict or an unknown exception keeps its own failure
  handling. Polling and editorial repair limits still apply.
- **Inspection.** Check `WaitingJob.objects.order_by("due_at")` in a shell.
  A future row can be a live worker's receipt. The counters in
  `options["headers"]` describe the next delivery if the clock sends it.
  The chain only advances when the current task completes. Delivery can
  happen more than once, so use content keys for paid steps and idempotent
  publication. A worker killed between a remote call and saving its answer
  may have incurred a charge. Check `spend_guard` before manual retries.

Since 24 December 2026 a book goes on by itself after its worker stopped, and
a release no longer stops one (pipeline decisions, "A release, a bad answer or
a lost lock no longer stops a book"):

- A release starts a new plans worker and lets every earlier one finish its
  jobs. `docker ps` on the server shows them as
  `almonium_studio_plans_prod_r<time>`: the newest takes jobs, the others are
  finishing and remove themselves. Do not remove one by hand.
  A finishing worker keeps the delayed messages it holds until it exits.
  Since 25 December 2026 nothing on the plans queue waits that way: the clock
  sends the productions' ticks and the jobs that asked to be run again later.
- Since 26 December 2026 a chapter analysis, a fidelity audit, a level's writing, a floor
  probe, a translation on a plan and its review do not stay with a finishing worker: each
  finishes the chapter or window in hand and is sent on
  (`jobs/handover.py`; the old worker logs "is handed to another worker"). To see that a
  worker was told: `docker exec <worker> ls /tmp | grep almonium-studio-finishing`.
  A translation handed on shows as an `AIRun` that is "queued" with chapters under
  `response_payload.direct_lines`; the next worker asks only for the others.
- A judge's reading of a chapter left by a dead worker is free again after
  five minutes (`pilot_difficulty.ABANDONED`); a whole reading of a book after
  ten (`chapter_analysis.LEASE_DURATION`). The job's message comes back by
  itself and takes them up.
- A step whose job was cut off starts it again without using one of its two
  starts, up to ten times (`production.INTERRUPTIONS`). The production's log
  says "is started again: its worker stopped". A hold that reads "was started
  again 10 times after its worker stopped" means the job itself kills its
  worker: look at the worker's memory before starting it again.
- A sentence-linking job whose aligner was replaced goes on in the next one: its
  message comes back, and the paragraphs already linked are kept.
- A production the janitor closed ("Left behind") is started again by the
  meter's timer within the hour, up to ten times, if it was closed within
  twelve hours (`production.RESUMED_WITHIN`). An older one is started with the
  dashboard's button or `manage.py requeue_held`.
- A probe or a level's writing that nothing has touched for 30 minutes
  (`production.STALL`) is closed by its production's own step as "Left
  behind" and started again as an interruption; it no longer waits two hours
  for the janitor.
- "Start held" and `manage.py requeue_held` try every held book by itself. One
  that cannot be started is logged as an error ("The held production of
  <slug> could not be started again: ...") and the others go on.
- A source that is a reading copy (the edition's page says so; most of
  production's originals are) is read like any other: its levels and
  translations are made from it and it stays as it was published. Do not
  import an older working copy over it: `import_working_copy` refuses when
  the words differ, and `--replace-text` puts the archive's text in front of
  readers. "Import the working copy before running AI jobs for this edition"
  now only answers work on the reading copy's own text or readings (chapter
  analysis, cast, a rewrite of a level that is itself a reading copy).
  A level asks a reading copy only for the book's own level
  (`reader_copy.published_level`); a chapter that reads "pending" or "stale"
  there does not hold it.
- A level that production keeps as a reading copy is served and not worked
  on: a production that asks for it answers "not needed: <slug> is published
  and is served as it is" and makes the level below (`production._levels`).
- A hold that reads "This edition is not lined up paragraph by paragraph with
  the work's original" (`book_adaptation.STANDS_ALONE`) is a level ordered
  from an edition that stands by itself (a translation taken in on its own).
  No level can be written from it and starting it again changes nothing.
- A hold that reads "'<step>' kept breaking: <error>" (`production.BROKEN_HOLD`,
  cause `broken`) is a step that raised an error four times running
  (`production.BROKEN = 3` retries). Read the error: when it was the database
  or another job's row, "start held" takes the book up again; when it is a
  fault in the code, fix that first. No timer starts such a hold again.
- What starts a held book again reads the hold's causes, never its sentence
  (`jobs/causes.py`, since 25 December 2026). They are in the production's
  state: `summary["held_for"]`, and per target `summary["outcomes"][target]["causes"]`.
  `allowance`, `budget` and `network` are lifted by the meter's timer once a
  provider answers (not while `claude_closed` or `codex_closed` is among them
  and that plan has no open account); `left_behind` by the same timer, up to
  `INTERRUPTIONS = 10` times and within `RESUMED_WITHIN` (12 hours);
  `restarted`, `timed_out` and `broken` by "start held" or
  `manage.py requeue_held`. An empty list is a verdict on the book and nothing
  starts it again. A production the janitor closed has no `held_for`; its
  error begins "Left behind", which names `left_behind`.
- A probe that shows five chapters read two more because one of its three
  read one level above the target (`adaptation_floor.EXTRA_SAMPLE`); it passes
  with one chapter in five a level above, as a finished book may.
- A failed probe closes its level whatever has changed since: the writer, the
  judge, the auditor or a prompt (`adaptation_floor.ladder`; 25 December 2026).
  A production drops the level as "not reached", and no timer buys the probe
  again. Where the failed probe was asked another way than one is today
  (`adaptation_floor.probe_spec`), the source's page shows "Probe B1 again" on
  the level; that button, or `queue_probe(source_id, "B1", again=True)` in a
  shell, is the only thing that tries it again. The chapters the first probe
  wrote and their verdicts are found again unless the writer's prompt changed,
  so after a change of models alone a second probe pays only for what is new
  (two more chapters when one of three read a level above, `EXTRA_SAMPLE`).
  To try a new writer on a closed level, use "Write B1 afresh with <writer> and
  probe" on the same rung, or `queue_probe(source_id, "B1", afresh=True)`: the
  chapters another model wrote are passed over, today's writer writes them,
  and the judges and the auditor read what it wrote. It costs a whole probe,
  and it is offered until today's writer has written what the failed probe
  read. A
  level closed by a probe asked as one is today has no button: delete that
  probe's run in a shell (`PipelineRun`, `processor_version =
  "floor-probe-v1"`, the source edition, its `summary.target_level`) and order
  the level.
- A translation whose plan refused part way shows a failed writing run whose
  error starts with "Allowance used up", "Budget reached" or "Network
  unreachable". Nothing is wrong with the book: the language waits until the
  plan answers (or 30 minutes, `production.REFUSAL_RETRY`, for a cap or the network), no start is counted, and the next start asks
  only for the chapters that are missing.
- A production that does not move although its jobs are done: look at
  `catalog_productiontick`. A row there is a tick's claim; it ends five
  minutes after its `expires_at` was last set (`production.TICK_CLAIM`), and a
  row older than that is taken over by the next tick. Nothing needs deleting.
- No production moves, and the log has "production(s) were not looked at for
  over 10 minutes": the clock is down. Since 25 December 2026 the ticks are
  sent by the `clock` container (`manage.py production_clock`, every
  `production.TICK_SECONDS`), which reads the productions under way from the
  database; no tick asks for the next one. `docker ps | grep clock` and its
  log say what is wrong; `python manage.py production_clock --once` in the web
  container sends one round by hand. While the clock is down the quarter-hour
  pass (`factory_tick`) sends the ticks, so the books move every 15 minutes
  and not every 30 seconds. If the clock runs and nothing moves, no plans
  worker is taking the ticks: look at the newest
  `almonium_studio_plans_prod_r<time>` container. On the laptop the clock is
  the Compose service `clock`.
- A job that waits (the source text check while a plan is used up, a sentence
  adjudication a plan refused, a chapter reading another worker holds) is a
  row in `catalog_waitingjob`: its task, its arguments and `due_at`. The clock
  sends it when it is due and removes the row; one with a `plan` waits until that plan
  answers. Other rows whose `due_at` is long
  past mean the clock is down; the log then has "waiting job(s) are overdue",
  and `python manage.py production_clock --once` sends them. To stop a job
  from being run again, delete its row.

For anything else:

1. Open the run's AI calls on the edition page. If an `AIRun` has a completed
   response recorded, the provider answered and nothing was lost; if it is
   still `submitted` with no usage, the money may or may not have been spent
   and the provider's dashboard is the only witness.
2. In `/admin/` (Pipeline runs), set the run's status to `failed`. Leave the
   `AIRun` rows alone; they are the ledger.
3. Queue the same job again from the edition page. A chapter pilot whose
   previous answer was completed and still validates is reused without a new
   call; anything else makes a fresh, paid request.

## A withdrawal that never completed

A published edition is withdrawn before it is purged: the processor asks the
product API to stop serving the book and only then destroys the content. If
the API was down, the edition keeps `withdrawal_requested_at` and appears on
**Removed books** above the tombstones — the only place a stalled withdrawal is
visible. Check the backend is reachable, then repeat the removal from the
edition page; it asks the API again and purges once confirmed. Learner
progress and orders survive on the API side, and republishing the same slug
revives the book. No provider call.

## A promotion that failed

The promote run's summary line says what happened and its error why not
([PROMOTION.md](PROMOTION.md)).

- *Refused by Almonium*: the product API answered 409, which it does for a
  work under copyright in UA or DE. The release table shows its reason as
  written. Fix the work's facts or link it to the right catalogue work in the
  backend's /ops → Rights, or leave the book unpublished; republishing as is
  meets the same refusal.
- *Capabilities refused*: the bundle schema differs. Deploy builds that use
  the same bundle schema, then promote again.
- *Timeout*: the target did not answer within the client's own timeout; check
  the target's web container and retry. Landing is idempotent, so a bundle
  that half-arrived is safe to send again.
- *Slug held by a different edition on the target*: resolve on the target
  (purge or rename) before retrying.
- *Landed but nothing is public there*: "Publish there after the copy lands"
  was not ticked, or the source edition was not published first. Publish on
  the target; sources first.
- *Companion reads paragraph-only on the target*: retired artifacts do not
  travel. On the source, check the edition's "Parallel companions" table is
  current, refresh where it is stale (free), then promote again.
- Manual path when HTTP is not an option: `manage.py export_edition_bundle
  <slug> bundle.zip` on the source, `manage.py import_edition_bundle
  bundle.zip [--origin laptop] [--publish]` on the target.

## Sync and backups

Production holds the one library. The laptop's sync is switched off since 22 December 2026
(`docs/SYNC.md`); correct a published book in production's Studio.

Backups (checked 28 November 2026): production's books database is dumped daily at about
03:20 UTC to Backblaze B2 (7 daily, 4 weekly, 3 monthly; `ssh almonium@130.61.85.26 'sudo journalctl -u
db-backup.service -n 50'`). The same snapshot holds production's media directory, the original
book files, since 23 December 2026. The laptop's unfinished book work and required sources are backed up daily (`laptop-backup`, docs/SYNC.md, Backups).

## After a text correction

An approved block revision retires the edition's artifacts. What comes back
by itself (free): lexical analysis, source-text QA, and the offline sentence
alignment of every companion pair that had one. What does not:

- **Difficulty verdict**: carried forward for free when the edit changes a
  window by a phrase (under 2% of its words). A bigger edit re-queues the
  analysis by itself, but only on an edition that has been judged before:
  unchanged windows are reused and only the changed chapter's windows are
  billed. A book never judged is not judged because of a fix.
- **Fidelity audit**: carried forward when the edit is one of the audit's
  own suggestions applied verbatim. A hand edit leaves the audit stale; the
  audit panel prices the re-read.
- **Publication and promotion**: both are stale after any correction.
  Republish, then promote; check the companions table first.

## Text that is not the author's

A new public book is checked once, by itself (stage "Whose text it is"; about a minute on a plan).
What it is unsure of is the review item `source_not_the_authors`, and the book's production is held
with that text as its reason. Read the blocks it names, then either resolve the item to keep them or
take them out, and start the production again:

```bash
python manage.py clean_source <original> --remove c18.h1..c18.p40 c0.p3          # a preview
python manage.py clean_source <original> --remove c18.h1..c18.p40 c0.p3 --apply
python manage.py clean_source <original> --marks --apply    # _so_, #so#, broken hyphens
python manage.py clean_source <original> --check            # ask the model (again)
```

Misprints: other copies of the book, where the catalogue knows any, are compared with ours when
it comes in. For a book that is already finished it is asked by hand, and changes nothing:

```bash
python manage.py cross_check <original> --queue    # compare it, on both plans
python manage.py cross_check <original>            # + is agreed, ? is one model's word only,
                                                   # ~ is a stretch others have that was not put
                                                   #   in, with what each model called it
python manage.py cross_check <original> --apply    # correct the agreed ones
```

A book the catalogue knows no other copy of can be given one that somebody found, from a
library the Studio already reads (Wikisource, Gutenberg, Standard Ebooks, ELTeC, ilibrary.ru,
UkrLib):

```bash
python manage.py other_copy <original> <page of the copy> --note "the 1901 edition"
python manage.py other_copy <original> <part 1> <part 2> …    # one copy on several pages
python manage.py other_copy <original> <page> --text copy.txt # a copy of any other site, as
                                                              #   plain text (- reads stdin)
python manage.py other_copy <original>                        # the copies kept for it
python manage.py cross_check <original> --queue --again       # compare it once more
python manage.py doubts <original> --queue --again            # and look again at the doubts
                                                              #   no copy had borne out
```

`--apply` corrects the original and, where the same words stand in them, its levels; it changes
nothing when an edition would not stand afterwards as it stood. It names the translations: a
misprint that carried over has to be corrected there by hand, in a `clean`
(`Cleaning(edits=...)`), so that nothing is paid for again. So has a lost stretch that is
speech (`~ … lost/lost`), and every lost stretch in the levels: `--apply` puts it into the
original only and names the levels.

A word of the original that the check of a level or a translation doubts is looked at by
itself within a quarter of an hour, corrected when another copy bears it out and otherwise
kept as a note on the original (decisions, "A word a check doubts"):

```bash
python manage.py doubts <original>                    # what the last look found: + corrected, ? noted
python manage.py doubts <original> --queue            # look at all of the book's remarks
python manage.py doubts --all --queue --report        # every book, changing nothing
```

`--remove` takes blocks or stretches by the original's block ids; levels and translations lose the
same ones. No model is asked and nothing is paid for again. It refuses a book with a job in
progress, and one where an edition would lose its status, a level or a chapter description: the
message names the edition and the chapter, and nothing has been changed. It counts the words and
publishes again by itself. What was removed is in the summary of the edition's newest `ingest` run.

Every public original is checked when it comes in, a book brought in for the shelf alone
included (since 26 December 2026; until then those waited for their first production). A guide
is not written while a book's check is queued or running.

After the check, a book whose story chapters hold under half its text (`MIN_STORY_SHARE = 0.50`
in `sources/source_check.py`) gets the review item `story_not_found` and an ERROR in the log
that names it. No production starts for it while the item is open. Mark its chapters with
`chapter_roles`, or recut it with `recut_source`, then resolve the item. At import the same
measure is a note only: "the story is N% of the text" under `STORY_SHARE = 0.60`
(`sources/source_shape.py`), because the import guesses from titles and the check is what
decides.

The check also says whether the file holds the work more than once (`repeated`) or lacks
most of it (`incomplete`). Either is the review item `source_not_whole` and an ERROR in the
log, and another text of the book is fetched in its place by itself (`replace_source_text` in
`sources/tasks.py`): the texts the request named first, then the ones the catalogue knows, six
at most. The edition, its address and its place on the shelf stay, and readers have the old
text until the new one is published. Nothing is trimmed in a file that is not the book. The
new text is checked like any other, and a text that
was replaced is kept in `SourceDownload.refused` and not fetched for that book again. Two
cases are only logged and left: a book with levels or translations made from it, and a book
with no other text. By hand: `python manage.py fetch_another_text <original>`.

`SOURCE_CHECK_SEAT` defaults to `balanced:low`. The source check and the separate
`only_chapter` question for older books use Sol or Sonnet at low effort. The plans worker
checks both lines for an existing answer first. It prefers the provider with more allowance
left, subject to the job switch, pauses, refusals and account limits. A definite refusal
before spending lets the other provider answer. An uncertain purchase stays with its
original provider. When both are exhausted, the source check stays queued and the clock
tries again in 15 minutes. It never drops to a cheaper tier.

An explicit seat such as `claude-code:sonnet:low` pins the call. An empty setting disables
the check. As before, an environment without a configured plan for the check queues none.
A shelf import can publish after a successful check. The independent cross-check, original
difficulty assessment and adaptation reviews retain their own model requirements.

## A book whose paragraphs came in wrong (24 December 2026)

A novel read as verse, paragraphs cut in two at a page number, a song read as paragraphs of one
line: the review item `source_unreadable` says it of a file that was handed in, and a level
that fails with "Protected block changed" on a block that is no verse says it of a book already
in the library. A download never gets this far: it refuses such a file and takes the next
library's text.

A file with hardly any text is refused the same way (`MIN_BOOK_CHARS = 2000` in
`sources/source_shape.py`, since 26 December 2026): a title page, a page listing a work's
editions, an edition whose pages are pictures. A handed-in or already stored file gets the
`source_unreadable` item, and an edition with that item open is not published, a text that goes
to the shelf as it arrived included. For a book stored before the rule:

```bash
python manage.py fetch_another_text <original>
```

It drops the stored file and what was built from it and runs the download again, which refuses
that file and takes the next text the request named. With no other text the edition fails and
the download record says why. It spends nothing and refuses a published edition.

An ERROR "Kept text no import rule had a place for" names markup the import does not know. The
words are in the book, as paragraphs where they stood; give the markup a rule in
`ingest/common.py` or `ingest/tei.py` so that the next book gets the right kind of block.
"block(s) are not in the file as they stand" means the comparison could not be made for that
document: look at it by hand. For a book already in Studio, `paragraph_mend.plan(source).new` lists
what its file has and the book lacks.

For a fresh import, take the book from another source. Where the file itself holds the
paragraphs and the reader of the file does not see them, teach `ingest/common.py` the markup
first, with a test shaped like the file.

For a book that already has translations, recut it where it stands, once the reader of the
file reads it right:

```bash
python manage.py mend_paragraphs <original>            # a preview: does all of it, takes it back
python manage.py mend_paragraphs <original> --apply
```

It reads the stored file again and recuts the stored text to match, in the original and in
every edition made from it. No word changes and the mend itself asks no model; it counts the
words and publishes again by itself. The sentence links of the paragraphs it joined are made
again by the local sentence job, which it queues. One thing is paid for again: the adjudicator
that follows that job knows a stretch by its words with their line ends, so it asks again about
the unsure stretches of every paragraph whose lines were joined. On Os Maias with three
translations that was 259 calls on the plan (979,000 tokens in, 191,000 out). Before mending a
second book that has adjudicated links, carry those answers. It refuses a book with a job queued
or running, a book with a level (withdraw the level, mend, write it again), a file that is no
longer the same text, and any change after which an edition would stand otherwise than before:
the message says which, and nothing has been changed. What it changed is in the summary of
each edition's newest `ingest` run (`blocks_retyped`, `blocks_joined`, `blocks_edited`).

## Chapters marked wrongly as front matter or story

```bash
python manage.py chapter_roles                      # a preview: every original
python manage.py chapter_roles --only <originals>   # a preview of these
python manage.py chapter_roles --apply
```

In production's `plans` container, as user `app`. A checked book is marked by where the source
check found its story (`summary["story"]` of its `source_check` run), any other by its chapter
titles. It changes the original and everything made from it, and adds the book's estimate up again
from the stored readings: no model is asked, nothing paid for is touched and nothing is published
again. A book is left as it was, with the reason printed, when it has a job in progress or when an
edition would change its status, its level, its gate or what a reader is told of a chapter. To
overrule the check, change `start` and `end` in that summary (block ids of the original) and run
the command; a mark set by hand on the edition page lasts until the next run.

## Chapters without a name

```bash
python manage.py reread_source --all            # a preview: every original with an EPUB
python manage.py reread_source <originals>      # a preview of these
python manage.py reread_source <originals> --apply
```

In production's web container (it has the source files). Each book's stored file is read with
today's import rules and compared with what is stored; a book that reads the same is not listed.
`--apply` does two things and no more. A book nothing was made from (`afresh`) has its import and
the free steps queued again, and goes back to the shelf as it arrives; its chapter ids change.
A book with levels, readings or translations whose chapters are the same (`names`) gets the
names the file has into `Chapter.found_title`; no title, block or fingerprint moves and no model
is asked. `recut` and `text` are only reported: `recut_source` moves the paragraphs of the first
and has the chapters read again, which costs. Run the preview after any change of the import
rules (`ingest/`), and look in the log for `chapters have no name`, which a new import writes
when a file's chapters came in bare.

A book whose import found no chapter at all, though its text says "Erstes Kapitel" in a paragraph,
is cut at those paragraphs for good, in every edition, without a paragraph changing:

```bash
python manage.py recut_at_chapter_lines effi-briest-de-original          # rehearsal, taken back
python manage.py recut_at_chapter_lines effi-briest-de-original --apply
```

The rehearsal prints what stands (sentence links, reviews, the level's verdict) and what would
be asked again with its list price: the chapters' levels and descriptions, the translations'
levels, and later the guide by its timer. Run it in the aligner container, since Effi Briest
takes over a minute and more memory than the web container has, and not during a release,
which ends the command (it is one transaction, so nothing is half done). It refuses a work with
a job under way. Pipeline decisions, "A book stored in pieces is cut at its chapters for good".

A chapter the import left inside the one before it is begun at its heading, and a chapter whose
heading was lost gets it back, in every edition at once:

```bash
python manage.py restore_chapters der-prozess-de-original --split c3.h14 c17.h21 --headings heads.json
```

`--split` names heading blocks that stand inside a chapter. `--headings` takes a file (`-` for
standard input) that says, by the block a chapter opens with and by edition slug, the headings to
put above it: `{"c6.p1": {"der-prozess-de-original": ["SIEBENTES KAPITEL", "..."], ...}}`. It is a
rehearsal without `--apply`, and takes a minute for a book of 160 paragraphs in four editions.

**A chapter shown as many nameless ones** is a chapter the import cut by size without saying so:
`python manage.py mark_pieces` reads every original with nameless chapters again and lists the
ones that only go on with the chapter before; `--apply` marks them and tells Almonium. It calls no
model. For a site that prints one story on several pages, name them: `mark_pieces
shinel-ru-original --chapters 1-6 --apply`.

## Word counts

The lexical step (free, no model) also stores each edition's `word_counts` artifact: every
headword with how often it occurs and its frequency rank in the language, and a `profile` of what
that asks of a reader. It runs for every new or corrected text, translations and levels included.

- Count what has no count: `docker compose exec worker python manage.py count_words`. It carries on
  where it stopped. `--shard 1/4` to `4/4` in four processes shares the library; `--dry-run` says
  how much is left; `--only <slugs>` limits it.
- A published edition is announced to Almonium again with its counts by itself, unless an editor's
  change is waiting for "Update in Almonium"; the counts then go with that update.
- Raise `WORD_COUNTS_VERSION` (`processing/word_counts.py`) when the counting changes, then run
  the command again. The useful words have their own version and are not retired by it.
- The library is counted where it lives. On production, in the containers that have a worker's
  memory, at low priority (22 December 2026: 289 editions in three processes):
  `ssh almonium@130.61.85.26 'docker exec -d -e OMP_NUM_THREADS=1 almonium_studio_worker_prod_<slot> sh -c
  "nice -n 15 python manage.py count_words --shard 1/3 > /tmp/count_words.log 2>&1"'`, with `2/3`
  in `plans` and `3/3` in `aligner`. A deploy replaces the containers; run it again and it carries on.
- Editions whose last publication predates the counts are not announced by themselves. To send every
  published edition Almonium has an older description of, in production's `worker` container (it
  leaves alone what is current):

  ```bash
  python manage.py shell -c "from almonium_studio.catalog.models import Edition as E; from almonium_studio.publishing.promotion import queue_publications as q; print(len(q(list(E.objects.filter(status='published').values_list('slug', flat=True)))))"
  ```

## Spelling (22 December 2026)

The lexical step (free, no model) also stores each English edition's `spelling` artifact: how many
words it spells the British way and how many the American way, from the table
`processing/spelling_en.tsv` ("colour" and "color"; never a choice of word, "petrol" and "gas").
The edition says `en-GB`, `en-US` or `mixed`, and Almonium is told with the publication
(`spelling`). German editions are counted the same way since 23 December 2026 and say `de-1996`
or `de-1901` (the last bullets of this section). Other languages say nothing.

- A text taken in (an original, a human translation) is labelled and never respelled. Its label is
  on the edition page among the import notes ("Spelling: British (18 British spellings, 0
  American).").
- **A British printing of an American book is a review item** (`spelling_source`, a warning), and
  so is the reverse. At import one small question is asked of each public English original, once
  a work: which regional form of the language did the author write in
  (`spellings/original_variety.py`, prompt `original-variety` v1, the metadata tier, a fraction of
  a cent). The answer is a tag on the work (`Work.original_variety`: `en-US`, `en-GB`, ... or
  blank when the model was not sure). `spellings/spelling.py::WRITES` says which spelling each tag
  expects: American for `en-US`, British for `en-GB`, `en-IE`, `en-AU`, `en-NZ`, `en-ZA` and
  `en-IN`, nothing for `en-CA`. The item is raised only when the text is clearly spelled the other
  way; a mixed text or one too short to say raises nothing.
  - A new import with this item waits in review like any import with an open warning. Resolve
    the item to keep the text, or import the book again from another source. A book that is
    already ready or published keeps its status, and the item does not hold a level's sign-off.
  - A resolved item is not raised again while the text stays spelled that way.
  - Ask the books imported before it, and print what each says:
    `python manage.py ask_original_variety`, in production's `plans` container as its own
    user (not `-u app`, which cannot start a plan's command line). `--dry-run`
    asks nothing and shows what is recorded; `--only <slugs>` and `--limit <n>` narrow it.
  - The tag does not travel in a bundle. A copy moved by hand has none until the command runs
    there.
- A text Studio writes is held to one spelling as the model's answer is taken in
  (`spellings/spelling.py::respell_written`, called for a level's chapter in `run_pilot` and for a
  translated chapter in `_materialize_chapter`). Which spelling is `written_in`: a level follows
  an original that is one spelling; where the original spells both ways or is too short to say,
  it takes the English the book's author wrote (`Work.original_variety` read through
  `spellings/spelling.py::WRITES`: `en-US` American; `en-GB`, `en-IE`, `en-AU`, `en-NZ`, `en-ZA`,
  `en-IN` British), and American where that is not known (a Canadian book, a work nobody was
  asked about); a translation into English is American. Until 23 December 2026 every level of
  a mixed original was American. A paragraph the
  model handed back unchanged is the author's and is left alone, and names keep their spelling
  (Dorian Gray, Lupin). No prompt was changed, so nothing already paid for is asked again.
- With the spelling go that side's everyday words (`processing/everyday_en.tsv`, 15 rows:
  `towards` to `toward`, `whilst` to `while`, `learnt` to `learned`, and `afterward` to
  `afterwards` the other way). They are held only in what we write. They are not spelling: no
  label counts them, and a text we took in keeps its own. The file's head says what a word needs
  to be in it; adding one does not change `spelling.version()`, so no label is counted again.
- A text of ours that is mixed tells Almonium nothing: that is a fault to mend, not a label.
- **Hold a finished level or translation to one English**, where it stands:

  ```bash
  python manage.py mend_spelling                      # a preview: every English text of ours
  python manage.py mend_spelling --only <slugs>       # a preview of these editions
  python manage.py mend_spelling --apply
  ```

  In production's `plans` container. Which English (`spelling_mend.held_to`): a level follows an
  original that is one spelling; a level of an original that spells both ways goes to the
  English its author wrote, whatever the level is spelled like now (a level of Bleak House to
  British, one of Ethan Frome to American); any other text of ours keeps the spelling it is in;
  one that spells both ways goes where a new one would (`written_in`). So a translation that is
  British all through stays British and only has a stray `afterward` put right. It changes the words
  the two tables know, in the paragraphs we wrote; the author's paragraphs, names and originals
  are left alone. It goes through `text_cleanup.clean`, so every reading, audit, review and
  sentence link is filed under the new text and no model is asked. A book is left as it was,
  with the reason printed, when it has a job in progress or when any of its editions would
  stand otherwise afterwards (status, level, sign-off, audit, whether it can be published). The
  old words are in the edition's newest `ingest` run (`blocks_edited`, reason `spelling`). The
  words are counted again and a published edition is published again, by themselves; its label
  then says American or British.
- **Put a printing from the other side back into its author's spelling**, where levels and
  translations were already made from it and importing another source would throw them away:

  ```bash
  python manage.py mend_spelling --original <slugs>           # a preview
  python manage.py mend_spelling --original <slugs> --apply
  ```

  Only for an original that carries the `spelling_source` item (clearly one spelling, its
  author wrote the other); a book that spells both ways is refused. It is the owner's decision
  book by book, because a text we take in is otherwise never respelled. The original's spelling
  changes by the spelling table and none of its everyday words; its English levels follow it,
  everyday words included, and a paragraph a level kept as the author wrote it changes exactly
  as the original's does. Translations into other languages are not touched; their sentence
  links and the source quotes of open findings are carried. The result is today's American
  (or British) spelling, not the first edition letter for letter: the 1878 Boston Scarlet
  Letter itself prints `centre` and `marvellous`. The item goes when the label is counted
  again, which the command does.
  - The reader is told. The mend sets `Edition.spelling_updated` on the original (migration
    0087), the publication carries `spellingUpdated: true` for it and for no other book
    (`spellings/spelling.py::spelling_updated`: an original, flagged, still one spelling), and
    the web and mobile book pages say under the spelling label "Spelling updated to modern
    American. No words were changed." The flag is part of the publication key only when
    it is true, so no other book is published again. It does not travel in a bundle.
- **Take a mend back**, where a text should read as it did before its spelling was touched:

  ```bash
  python manage.py mend_spelling --undo <slugs>           # a preview
  python manage.py mend_spelling --undo <slugs> --apply
  ```

  Each edition named gets back, letter for letter, the words it had before its first mend
  (`spelling_mend.archived`: the `blocks_edited` of its `ingest` runs with reason `spelling`).
  Only a word that is the respelling of the word that stood there is put back
  (`processing/spelling.py::put_back`), so a sentence a spot fix rewrote since stays as it is.
  It runs through the same clean-up with the same refusals, asks no model, and keeps what it
  took back under the reason `spelling undone`; mends made before an undo are spent, so a
  second undo goes back only as far as the mends made after it. `--undo` runs alone: mend the
  editions again in a second run. To take back a printing that was respelled, name the
  original: its English levels followed it paragraph for paragraph and go back with it, a level
  of such a book cannot go back alone, and the original stops saying its spelling was updated.
- Label what has no label, and announce it: `python manage.py measure_spelling`, in production's
  `plans` container. `--dry-run` prints the labels and keeps nothing; `--only <slugs>` limits it.
  It asks no model, and a text already counted is not counted again.
- The bars are `MIN_EVIDENCE = 15` (fewer such words and the text says nothing) and
  `CLEAR_SHARE = 0.90` (less one-sided than that and it is mixed), in `processing/spelling.py`.
  Changing either, or a language's table, changes `spelling.version(language)` and every edition
  in that language is counted again the next time it is measured. A count is kept as `counts`
  and `words`, each by label (`{"en-GB": 18, "en-US": 0}`), with `names` and, for German,
  `unseen`.
- The table is made from VarCon (`python -m almonium_studio.processing.spelling_table varcon.txt`,
  the file from github.com/en-wl/wordlist, `varcon/varcon.txt`); its copyright notice is the
  table's first lines and has to stay there. `KEPT_LEVEL = 60` and the list `DROPPED` in
  `processing/spelling_table.py` say which of VarCon's words are taken.
- **German: every text is in today's spelling** (the owner, 23 December 2026: "update to modern
  de"). The public-domain German texts are printed in the spelling that was official from 1901
  until the reform of 1996 (`daß`, `mußte`, `rauh`, `jedesmal`); a level made from one mixed the
  two, because the model wrote `dass` and kept the author's `daß` where it kept his sentence.
  The labels are `de-1996` (`spelling.TODAYS`) and `de-1901` (`spelling.BEFORE_1996`), the names
  BCP 47 gives the two, decided by the same two bars as English.
  - The table is `processing/spelling_de.tsv`, kept by hand: 792 rows `new` (the old word or
    short phrase, and today's), 57 rows `ss`, 7 rows `noun` and 29 rows `same`. It goes one way only. It holds
    what the reform changed in every sentence: ß to ss after a short vowel (`daß`, `Schloß`,
    `mißtrauisch`; 661 rows), the reform's other words as far as the library uses them (`rauh`,
    `Stengel`, `Roheit`, `Stilleben`), a word that is two today (`jedesmal` is `jedes Mal`,
    `zuviel` is `zu viel`), two that are one (`irgend etwas`, `statt dessen`), and a capital the
    reform gave a noun in a fixed phrase (`heute abend`, `im voraus`). `um so` is `umso` only
    before a comparative (`processing/spelling.py::_FOLLOWED`, `_before_a_comparative`): the
    next word is none of the words that only end like one (`schwer`, `sicher`, `unsere`;
    `_NO_COMPARATIVE`, `_ENDS_IN_ER`), a bare one stands before no noun (`um so voller
    Sehnsucht`), and the clause ends in no infinitive with `zu` (`um so länger zu leben`: there
    `um` opens the clause). What is doubtful stays as printed. A word that is not in the table
    is left as it is printed.
  - The `ss` rows are words typed without ß (`heisst`, `schliesslich`, `Füsse`): one source,
    In der Strafkolonie, came that way, as the Swiss write. They are read like the `new` rows
    (`spelling._TYPED`) and counted as words that are not today's spelling, but the ß they get
    is no sign of today's spelling: the one from before 1996 writes `heißt` too. They apply only
    to a text typed without ß: at least `_TYPED_MIN = 5` of its words are such rows and they
    outnumber its words with ß. In any other text such a word is a name or a quotation (`Weiss
    & Co.`, `Burgen-strasse 16`) and is kept, with or without a capital (`spelling.names`). A
    word that is another word with ss has no row (`Masse`, `Busse`, `floss`). A text typed that
    way with other words needs their rows added first; nothing names them in the note.
  - Left out on purpose: what today's spelling still allows (`Photographie`, `selbständig`,
    `kennenlernen`, the `Geschoß` of an Austrian author), and what depends on the sentence
    (`im allgemeinen` takes a capital unless a noun follows, `soviel` is one word as a
    conjunction, `zur Zeit` Goethes is not `zurzeit`). Those stay as printed.
  - A name keeps its spelling. German writes every noun with a capital, so a name there is a
    table word that follows `Herr`, `Frau` or another title at least twice in the text
    (`_NAMED`, `_NAMED_TIMES = 2`): the teacher Stengel in Buddenbrooks is not a `Stängel`. A
    `noun` row is a word that is another word with a capital (`Floß` the raft keeps its ß,
    `floß` the verb is `floss`). A `same` row is a word with ß that was looked at and stays (a
    name such as `Törleß`, a dialect form).
  - **A German original that is not in today's spelling is a review item** (`spelling_source`),
    from the moment it is imported, and its note names the words with ß that the table has not
    seen (`unseen`: neither in the table nor one of the stems that keep their ß, `_LONG`). Add a
    row for each of them first (`new`, or `same` for a name), then put the book into today's
    spelling where it stands, before levels are made from it:

    ```bash
    python manage.py mend_spelling --original <slugs>           # a preview
    python manage.py mend_spelling --original <slugs> --apply
    ```

    The same command as for a printing from the other side of the ocean, by the same path: no
    model is asked, the old paragraphs are kept with the run (`blocks_edited`), the German
    levels follow with the author's paragraphs in them, a translation into another language is
    not touched, the original says that its spelling was updated (`Edition.spelling_updated`,
    `spellingUpdated`), and `--undo <slug>` takes it back. A German original that is in today's
    spelling but for a few words may be named too.
  - What we write in German is held to today's spelling as the model's answer is taken in
    (`written_in` answers `de-1996` for German; `respell_written`), the paragraphs the model
    handed back unchanged as well. `python manage.py mend_spelling --language de` is the pass
    over the German levels and translations that are already there; `--language en` leaves the
    German ones alone.
- **Every writer is told which form of the language to write** (23 December 2026). One line is
  added to the request of a level's chapter (`adaptation.queue_pilot`) and of a translation
  (`ai_translation._prepare_translation_run`) as it is sent: `spellings/spelling.py::writer_note`,
  from `WRITER_NOTES`, by what `written_in` answers for the book. "Write British English, in
  spelling and in words: colour, centre, towards.", and the like for American English, today's
  German, Brazilian and European Portuguese; nothing for a language nothing is decided for. The
  line is not part of the saved prompt (`PromptTemplate.system_prompt`), so no prompt version
  moved (`PROMPT_VERSION = 7`, `B1_PROMPT_VERSION = 5`, `LOCALIZED_PROMPT_VERSION = 8`,
  `LOCALIZED_B1_PROMPT_VERSION = 6`, the translation's `PROMPT_VERSION = 1`) and nothing that
  waits is made again: a passed probe keeps its chapters (`generation_spec`, `probe_spec`), a
  chapter that was paid for is found by its text, level and prompt version (`text_identity`),
  and a translation's run keeps its key. Put a new rule for a writer there, not into the
  prompt, unless the prompt itself must change. What comes back is still held to its spelling
  as it is taken in (`respell_written`): the line is for the words a table cannot hold.
- **Portuguese: Brazilian, and a level follows its author** (the owner, 23 December 2026:
  "brazilian"). The labels are `pt-BR` (`spelling.BRAZILIAN`) and `pt-PT` (`spelling.EUROPEAN`).
  - `written_in` for Portuguese: a translation is Brazilian; a level of a Portuguese original
    is in the Portuguese its author wrote (`Work.original_variety`, `pt-BR` or `pt-PT`, read
    through `WRITES`), and nothing is said to its writer where the work has no tag; a text made
    from a text of ours follows what that one says, and is Brazilian where it says nothing.
  - Nothing respells one Portuguese into the other, so Portuguese is in
    `processing/spelling.py::TOLD_APART` and not in `LANGUAGES`: no table, no `mend_spelling`.
    A text is told apart by how it says that something is going on, with the verb estar only:
    "está fazendo" counts as Brazilian, "está a fazer" as European ("continuou a andar" is said
    in both). The same two bars decide (`MIN_EVIDENCE = 15`, `CLEAR_SHARE = 0.90`).
  - **Only what we wrote is counted** (`spellings/spelling.py::counted_at_all`). A novel of the
    nineteenth century says "está a fazer" in Brazil too, so an original is not counted and
    tells Almonium what its author wrote, where the work has a tag. A translation somebody else
    made says nothing. A level or a translation of ours says `pt-BR` or `pt-PT` where it is
    clearly one, and nothing where it goes both ways.
  - **A level counts only what it wrote itself.** In a Portuguese level of a Portuguese book
    the turns its author has in the same paragraph are left out (`processing/spelling.py::_own`);
    `measure_spelling` prints how many (`the author's own, not counted: 0 and 8`). A level
    with fewer than `MIN_EVIDENCE` = 15 turns of its own says its author's Portuguese, as its
    original does (`spellings/spelling.py::follows`; the line reads `too little of its own to
    say, so its author's pt-BR`), unless more than a tenth of what it wrote goes the other
    way: then it says nothing. Before `rewrite_variety` is asked for a level, read its
    turns of the other side beside the author's paragraphs of the same number: in O Cortiço
    B2 all eight were Azevedo's.
  - Ask the Portuguese originals that have no tag, and tell Almonium:
    `python manage.py ask_original_variety` (it asks English and Portuguese originals,
    `spellings/spelling.py::ASKED`; one small question a work, as the `plans` container's own
    user), then `python manage.py measure_spelling --language pt`, which counts the texts we
    wrote and publishes every Portuguese edition whose label is new.
  - **A text of ours in the other Portuguese is a review item** (`spelling_written`,
    `spellings/spelling.py::WRITTEN_CODE`, a warning): it reads clearly as the Portuguese it was
    not to be written in. Like any item of another kind it holds an unattended sign-off. It
    goes by itself when the text is counted again and is what it should be. Put the text
    right where it stands:

    ```bash
    python manage.py rewrite_variety --only <slug> --limit 3     # a look at the first stretches
    python manage.py rewrite_variety --only <slug>               # a preview of the whole book
    python manage.py rewrite_variety --only <slug> --apply --workers 3
    ```

    In production's `plans` container as its own user (it asks a model). The translation
    writer (`PRODUCTION_TRANSLATION_TIER`, effort `variety_rewrite.EFFORT = "low"`, prompt
    `variety-rewrite` v1) is asked as an editor, in stretches of `BATCH_CHARS = 10_000`
    characters of whole paragraphs: it changes grammar, words and spelling that differ between
    the two and nothing else. The book is not translated again. A preview asks the writer too
    and takes the change back; every answer is kept by the paragraphs it was asked of (an
    `AIRun` with no edition, purpose `variety_rewrite`), so `--apply` after a preview, or a run
    after one that a release stopped, asks only about what has no answer. A paragraph is taken
    only where it comes back with the same sentence ends, dashes and quotation marks in the
    same order and within a quarter of its length (`variety_rewrite.refused`, `LENGTH_SHARE =
    0.25`, `LENGTH_FLOOR = 20`); one that does not is asked once more and then left as it is
    and printed. What is taken is made into edits inside the paragraph and goes through
    `text_cleanup.clean` like a spelling mend (`spelling_mend.carried_out`): readings, audits,
    reviews and links are filed under the new text, an open finding keeps its place and
    quotes the new words, the old paragraphs are in the edition's newest `ingest` run
    (`blocks_edited`, reason `variety`), a published edition is published again, and a book
    whose editions would stand otherwise afterwards is refused. Left as they are on purpose:
    how people address each other (tu, você, o senhor), quotation marks, and in a level the
    paragraphs it kept as the author wrote them. A text that reads as it should, or was
    rewritten before, is refused unless `--again`.
  - Each stretch is edited by itself, so a word can be changed in one chapter and left in
    another (`menina Winge` beside `senhorita Winge`). For a second look at such a word:

    ```bash
    python manage.py rewrite_variety --only <slug> --matching '\bmenina [A-ZÀ-Ý]'           # a preview
    python manage.py rewrite_variety --only <slug> --matching '\bmenina [A-ZÀ-Ý]' --apply
    ```

    Only the paragraphs the pattern is found in are sent, a few stretches. If the word is one
    the editor's brief does not name, add it to `variety_rewrite.EDITORS` first: the brief is
    part of what an answer is kept by, so a changed brief asks again about whatever is sent.

## Book examples (24 December 2026)

Sentences from the books under a word's meanings in Discover. It runs by itself in
production's 15-minute pass; `docs/BOOK_EXAMPLES.md` has the rules and the measurements.

- Where it stands: `manage.py book_examples` (editions chosen from, words open, sentences
  placed, calls under way).
- A language is not asked: three of its calls failed within the hour
  (`AUTO_FAILURES_AN_HOUR = 3`), and it is asked again when the hour is over. Read the failed
  `ExampleAsk` rows first. A call given up after `ASK_GIVEN_UP = 6 hours` in the queue is
  marked failed too but is not counted.
- Stop it: set `BOOK_EXAMPLES_AUTO` to false in the infra Compose template and release.
  Stored sentences stay and are still shown.
- Hurry a language: `manage.py book_examples --tag --language de --words 2000
  [--seat claude-code:claude-sonnet-5-6:low]`. It waits for its answers, so run it where a
  release will not cut it off, or start it again.
- Spend: no limit by the day (the 4,000 word rounds a language a day of the first release
  were removed the same day, 24 December 2026, at the owner's word: the first fill is done
  once and should not be slowed). Every pass tops each language up to
  `AUTO_WORDS_UNDER_WAY` words in unanswered calls (Codex 2,000 and Claude 4,000, both plans asked at once), ten words a
  call on Codex and 30 on Claude (`BATCH_OF`); a call is about 0.2 to 0.5 cents as the plan ledger counts (6 cents at list
  prices). A plan that refuses is tried again `HELD_REST = 30 minutes` later, the other
  asked meanwhile.
- Speed: the `asks` workers (as many as the servers' load allows, "How many jobs run at once";
  a Codex call takes 23 s, a Claude Sonnet call 43 s) and the Codex accounts working at once (Codex set to "Side by side"
  on the dashboard: one account answers about 18 calls a minute, two about 35). To slow it down lower `AUTO_WORDS_UNDER_WAY`; the workers are shared
  with every other question, which waits behind what is queued (up to a quarter of an hour).
- To hold the question workers down by hand, at once and without a release: `celery -A
  almonium_studio.config control autoscale N 1 -d asks-oci@<container's hostname>` (run in
  the `asks` container). N is then the most places that worker opens, until the next release;
  jobs in hand finish. Never pause a worker's processes (SIGSTOP) while a release may run:
  its stop then times out.
- A language with fewer than `AUTO_MIN_EDITIONS = 20` editions is not asked about.
- The missing-meanings list: `manage.py book_examples --missing --language en`. A list to
  read; never a queue for the writers without the owner's yes.

## How many jobs run at once (25 December 2026)

Nobody sets it. A worker with `PLACES_BY_LOAD=true` (`plans`, `asks`, `worker`, `aligner`, on
andromeda and on every server that lends workers) reads its server every fifteen seconds
(`jobs/places.py`):

| Its server | The worker |
|---|---|
| processor under 75% busy over the last half minute, over 4 GB free, container under 70% of its memory limit | opens one place when all are taken (two under 50%) |
| processor over 85% busy, or under 3 GB free, or container over 85% | closes the empty places, then a quarter of the rest at a time, down to two |
| between | changes nothing |

- A worker starts with four places. A closed place never stops a job: nothing new is taken
  until enough have ended, which for book jobs can be an hour.
- Low-priority processes (`nice`, the dictionary's passes) count as free; time the machine's
  owner takes back (steal) counts as used.
- `asks_live` and `live` keep fixed places: a reader is waiting on them.
- See it for every server at once on the dashboard, "Servers" (below). One worker's own
  account of each change: `docker logs <worker container> 2>&1 | grep Places`, for example
  `Places 6 -> 7: processor 62% busy, 11.2 GB free, 6 jobs in hand.`
- The caps are `*_places` in `almonium-infra` (`ansible/vars/apps/studio/vars.yaml`). Raise
  one only when a worker stands at its cap while its server has room.
- Queues long and the servers not busy means the plans' accounts are the limit (one Codex
  account answers about 18 calls a minute): add an account, not a server.
- The laptop does not set it: `./plan-worker` grows to its number whenever jobs queue.

### The servers on the dashboard (25 December 2026)

The dashboard's "Servers" panel has a row for each server that runs workers: how busy its
processor is, how much memory is free, and for each kind of job how many are in hand in how
many open places ("Book jobs 5 of 7"). It asks for its own part again every ten seconds,
without reloading the page.

- Where the numbers come from (`jobs/servers.py`): every worker answers a question over the
  queue (`places`), the clock container asks all of them every `LOOK_EVERY_SECONDS` (10)
  between its rounds, giving them `ANSWER_WITHIN_SECONDS` (2) to answer, and writes the
  answers in one row (`WorkersSeen`). The page reads the row and never waits for a worker.
- A server's name is `STUDIO_SERVER`, which the deployment gives every container
  (`almonium-infra`, the studio's Compose template: the inventory group). Without it a
  worker stands under the host part of its own name.
- A worker that is finishing its jobs after a release answers no questions, so it has no
  line; the processor it uses is in its server's figure all the same.
- "These numbers are old" (answers older than `OLD_AFTER`, 90 seconds): the clock container
  is down or cannot reach the queue. `docker logs <clock container>` says which; the
  productions' ticks come from the same container, so they stand still too.
- No worker of a kind in a server's row: that container is not running there.
- By hand: `./plan-manage shell -c "from almonium_studio.jobs.servers import look, servers; look(); print(servers())"`.

### The queues on the dashboard (25 December 2026)

The "Queues" panel under "Servers" shows everything that waits, in three kinds of row
(`jobs/queues.py`, rows in `QueueSeen`, migration `0104`); it asks for its own part again
every ten seconds.

- **Work that takes its own turn** ("Book summaries: 128 waiting · 12 under way · up to 12 at
  once"): started a few at a time by a pass of its own, so what waits is in no queue. The
  pass writes the numbers down each time it runs (`record_backlog`); "counted … ago" says
  when. A new kind of such work must call `record_backlog`, or it waits unseen as the
  summaries did.
- **A queue the workers take from** ("Book jobs: 0 sent and not yet taken"): the clock reads
  each queue's length from the queue itself every ten seconds (`look_at_queues`). Long with
  idle servers means the plans' accounts are the limit; long with busy servers means the
  workers are (they open places by themselves, "How many jobs run at once").
- **A step of a book** ("Level adaptation: 19 running · 2 queued"): the runs queued and
  running now, read as the page is made. "Marked running and untouched for over an hour"
  (`SILENT_AFTER`) is a run whose worker is gone or that is stuck; find it with
  `PipelineRun.objects.filter(status="running", updated_at__lt=...)`.
- The head separately counts active deliveries, deferred jobs and unsent
  dispatches. Expand **Queues** for the breakdown. Scheduled, retrying and
  blocked jobs make up the deferred count. Expired receipts await recovery.
  Unsent dispatches are in `JobDispatch`. The next eight groups show task,
  reason, dependency and earliest attempt. Closed plans and paused services
  can hold a due job longer. An amber service line gives its next probe time
  or says a check is under way. No task arguments or prompts appear here.
- By hand: `./plan-manage shell -c "from almonium_studio.jobs.queues import look_at_queues, queues; look_at_queues(); print(queues())"`.

## Question workers on another machine (24 December 2026)

The server's four cores, not the plans, limit how fast single questions are answered: with
them full a Claude call took 96 seconds for 43. The owner allowed a worker on the laptop
(16 cores) that takes from production's `asks` queue: "yeah ofc u can use laptop it's more
powerful than server". With 8 places there production went from 7 Claude calls a minute to
about 20.

- `./asks-tunnel` forwards production's RabbitMQ and PgBouncer to the laptop's loopback
  (56720, 56432) over SSH; `./asks-for-production` starts the worker. Run both from a clean
  checkout at production's commit, with `ASKS_STUDIO` naming the checkout that has `.env`
  and `.venv`; `ASKS_PLACES` is the number of calls at once (8).
- As user services, so they outlive a terminal and are easy to stop:
  `systemd-run --user --unit almonium-asks-tunnel -p Restart=always ./asks-tunnel` and
  `systemd-run --user --unit almonium-asks-laptop -p KillMode=mixed -p TimeoutStopSec=300
  -p StandardOutput=append:<log> ./asks-for-production`. Stop the worker first, then the
  tunnel: `systemctl --user stop almonium-asks-laptop`, then `... stop almonium-asks-tunnel`.
  With `KillMode=mixed` the stop waits, up to five minutes, for the calls in hand; without
  it the calls are cut off and asked, and paid for, again. They do not come back after a
  reboot.
- Before trusting it, look at its first answers on production (`OutsideRequest` rows that
  failed in the last minutes): in its first twelve minutes every Codex call it took failed
  for want of `node` on a service's PATH, 110 of the book examples' and 23 of other
  callers', and three failures in an hour make the examples' pass skip a language. The
  script now puts Codex's directory on the PATH and refuses to start without `node`.
- It answers every question on that queue, not only book examples, with the laptop's own
  sign-ins. On 24 December 2026 those were the same two Claude accounts and two Codex
  accounts as the server's: the laptop adds cores, not allowance.
- It is the one exception to "the laptop never touches production": only this worker, only
  that queue. It never migrates, never runs the planner (`FACTORY_ENABLED` and
  `BOOK_EXAMPLES_AUTO` are forced off), and keeps no copy of the two addresses.
- When the Studio moves to another server, the tunnel's host (`ASKS_HOST`) and the
  container name in `asks-for-production` move with it.
- **The first server does the same, kept by the pipeline (24 December 2026):** 16 question
  workers in the container `almonium_studio_asks_reserve_prod` on `almonium` (`ssh oci`),
  through `almonium-studio-reserve-tunnel.service` there. The most it opens is
  `studio.shared.reserve.ask_places` in `almonium-infra`; its README, "The reserve", says how
  the key, the tunnel and the sign-ins are set up. To change the number or start it without a
  release: "Prod Pipeline" by hand with `reserve_only` and the digest production runs. To
  stop it at once: `docker stop almonium_studio_asks_reserve_prod` there (it finishes the
  questions in hand); the questions stay with andromeda's own workers. Look at its first
  answers the same way as the laptop's (`OutsideRequest` rows that failed in the last
  minutes).
- **Since 25 December 2026 the first server is given work first and takes book jobs and
  sentence alignment (`almonium_studio_aligner_reserve_prod`) too:** its workers are
  started with `QUEUE_CONSUMER_PRIORITY=10` (`reserve.consumer_priority`), so the queue gives
  a job to the first server while it has a free place and to andromeda when it is full. To
  see it: `docker exec rabbitmq rabbitmqctl -q list_consumers -p /almonium_studio_prod` on
  andromeda shows `x-priority` on the reserve's consumers. Its book-job worker is
  `almonium_studio_plans_reserve_prod_r<time>` on `almonium`, one per release, the newest at
  work and the earlier ones finishing; never remove an earlier one. To take book jobs off
  the first server at once: `docker stop --time 21600 <the newest>` there (it finishes the
  jobs in hand), and `reserve.plan_places: 0` to keep it off. If the tunnel dropped
  (`systemctl status almonium-studio-reserve-tunnel` there), the jobs that were in hand have
  failed: their calls show as cut off, and `manage.py requeue_held` on andromeda starts the
  productions that were held for it. A plan job that reads a file under `MEDIA_ROOT` must be
  named in `NEEDS_THE_STUDIO_DISK` (settings), or it runs where there is no such file.
- **Since 26 December 2026 the lending servers take what follows a change of text too:**
  an edition's sentences, word counts and text checks (`TEXT_TASKS` in settings) go to the
  queue `text` (`TEXT_QUEUE`), which `almonium_studio_text_reserve_prod` on `almonium` and
  `altair` takes first and andromeda's `worker` beside its ordinary queue. Publishing and
  everything that opens a file stay on the ordinary queue, on andromeda alone. To see who
  takes it: `rabbitmqctl -q list_consumers` as above, the rows of `text`. To keep these jobs
  on andromeda: `reserve.text_places: 0` and a "Prod Pipeline" run with `reserve_only`. A
  job added to `TEXT_TASKS` must read and write the database alone.

## Paid jobs, where they start, what they cost

| Job | Where | Tier | Recorded cost so far |
|---|---|---|---|
| Metadata detection | edition page, on upload and on demand | Luna | a fraction of a cent per book |
| Chapter analysis | edition page | the configured judges on the owner's machine; Luna where none are configured | Luna: about $0.10 per 48 Ukrainian windows; resumable either way |
| Metadata translation | after a translation, and on demand | Luna | small, one call per chapter |
| Translation | product API order, or the edition page | Terra (Luna draft tier) | $2.06 for Frankenstein, direct mode |
| Chapter adaptation pilot | edition page | Terra | about $0.06 per chapter |
| Book adaptation | edition page | Terra | resumable in chunks of three chapters |
| Fidelity audit | edition or pilot page | Terra ("quality") or Luna ("draft", about a tenth) | $1.32 for the whole B2 |
| Floor probe | edition page | pilots + judge + audit | three chapters' worth of each |
| AI alignment review | alignment review page | Luna, Terra on escalation | $0.67 for Frankenstein EN–FR |

Every call is an `AIRun` on the run that made it; the edition page shows each
run's calls and spend, and `GET /api/v1/internal/ai-spend/` sums the ledger
for the product API. A purge keeps the ledger rows on the tombstone. Batch
mode has been off since the provider's file-access regression of 2026-08-30;
every job runs direct at full price.

## Where a plan's week went (26 December 2026)

A plan's meter says how much of a week is used, not on what. Spending → "Where each
account's week went" puts three things under each account's meter weeks, all at API prices:
the Studio's jobs from this ledger (every call keeps the account that answered), the jobs of
the laptop's own Studio from its ledger, and the owner's own chats as the laptop counts
them. A week reads "100% of the week, $3,249, server jobs 20%, yoga jobs 58%, chats 22%",
and opened it lists each job with where it ran, its model and its share
(`spending/week_use.py`).

- **Where** names the machine. `server` is this ledger (either server; the ledger keeps the
  account and not the machine). `laptop worker` is this ledger's calls on an account named
  by a laptop folder (`.codex-2`): the laptop's question worker for production. A machine's
  name (`yoga`) is that machine's own ledger and its chats. The laptop's question worker on
  a Claude account counts as `server`, because the laptop's Claude folders bear the
  server's names.
- **The laptop's own ledger.** The laptop runs a Studio of its own on the same accounts (the
  entry writers, the repair); until this was sent, a week it had filled showed as empty. Its
  calls stay in its ledger: `chat-use-for-production` sums them by hour, account, job and
  model (it asks the database in the container `almonium-studio-postgres-1`,
  `STUDIO_LEDGER_CONTAINER`), leaving out calls carried in from elsewhere, calls no plan
  account answered and calls on an API key, and production keeps the sums as `JobUse`
  (migration `0109`, `spending/job_use.py`). The sums arrive at the plan's share of the list
  price, as a ledger stores a plan call, and the list price is worked out once, on receipt.
  If the laptop's database cannot be read, the chats are sent alone and the jobs kept stay.
  `--days 150` once reaches the ledger's past.

- **The charts above count them too.** The plan bars, the totals at the top, the table of
  days and "What it went on" add the laptop's jobs and the chats to this ledger's calls, and
  a second chart, "Plans, by where the calls ran", cuts the same dollars into server jobs,
  laptop jobs and chats (`spending/spending_report.py`, `ORIGINS`). These are the ledger's
  own dollars: a plan call counts at the plan's share of its list price
  (`PLAN_SHARE_OF_LIST`), so a day there is seventeen to thirty-three times smaller than the same day in
  the week table, which is at list price; the page says so beside every such figure ("at
  their share of API prices", "counted at 3% of API prices"), in words built from
  `PLAN_SHARE_OF_LIST`. The monthly caps count this ledger alone
  (`budgets.spent`): a cap holds this server's calls, and what ran elsewhere is not held
  against it.
- **A week is the meter's own**, not a calendar week: it starts where the readings show the
  meter starting again (its reset time moved by more than a day, or the percent fell by more
  than `week_use.FALL`, 15 points). Plans are reset at irregular times and sometimes early,
  so one account can show two short "weeks" in one calendar week. Calls and chats are
  counted by the hour, so a week's edge is exact to the hour. The last `WEEKS_SHOWN` (4)
  weeks of the last `SPAN_DAYS` (35) days are shown; a week already under way at the oldest
  reading is left out.
- **Another week** is picked above the accounts: a day in "Weeks up to" shows, for every
  account, the week that day lies in and the ones before it; "Earlier weeks" steps back to
  where the account that reaches back least stops, so nobody's week is passed over;
  "Latest" returns. The address keeps the choice (`?until=2026-12-16#weeks`). Readings,
  ledger and chats are kept without limit, so any week the readings hold can be shown.
- **The chats** are Claude Code and Codex sessions on the owner's machine. Their logs hold
  the tokens of every reply; `./chat-use-for-production` there adds them up by hour, account
  and model and pipes the sums over SSH to `manage.py record_machine_use` in production's web
  container (`ChatUse`, migration `0108`; tokens are kept and the page prices them,
  `spending/chat_use.py`). Each run sends every hour of the last 40 days and replaces what
  that machine sent before, so a run missed or made twice changes nothing.
  `./chat-use-for-production --print` counts and sends nothing.
- **Which account a chat ran on** is written in the Claude log itself: a `session-owner`
  line with the account's id stands before each reply, so two sign-ins that share one log
  folder (the laptop's two chat profiles do) are told apart, and a chat that changes account
  is split. A Codex session ran on the account its folder is signed in to. The laptop names
  an account by its folder (`.claude-2`, `.codex`); `week_use.ON_THE_SERVER` says which of
  the server's accounts that is. A new sign-in on the laptop gets a line there.
- **The timer** is a user unit on the laptop, `almonium-chat-use.timer`, every hour
  (`systemctl --user status almonium-chat-use.timer`; `journalctl --user -u
  almonium-chat-use.service -n 5`). `STUDIO_HOST` names the server if it moves.
- **What it cannot see:** chats in the claude.ai and ChatGPT apps, on a phone or on another
  machine, and a plan's CLI called by hand outside `./plan-manage ask`. Such use shows as a
  week that bought far fewer dollars a point than the account's other weeks. No figure is
  guessed for it: plans changed price during December 2026 and only today's price is kept.
- **Prices** are `ai/pricing.LIST_PRICES`, plus `chat_use.CHAT_PRICES` for models the owner
  chats with and the Studio gives no work to (a price in `LIST_PRICES` lets a model be given
  a seat). A model in neither shows "no price for this model" and counts for nothing in the
  shares; add its price to `CHAT_PRICES`.

## Scene breaks (25 December 2026)

A scene break is a block without text (`separator`) in the original and in a level. A
translation has none by design: its page, alone or beside another edition, is served the
original's, each after the paragraph it follows (`publishing/scene_breaks.py`). So a
translation with fewer blocks than its original is not short of text when
`blocks.exclude(text="")` agree. Readers get a changed page the next time it is opened; no
edition is published again. Pictures are in no page. The backend draws a break only between
two passages of text, so one at a chapter's end or under a heading is in Studio's answer and
not on the reader's page.

A paragraph that is a row of asterisks or dashes is a scene break too, and a row of dots is
the author's dotted line (`ingest/mark_rows.py`). A book imported since 25 December 2026
holds them as breaks. An older book holds them as paragraphs and is not rewritten: the page
is given the mark when it is served, and the translator is not shown the row. So in an
older book `blocks.filter(text="* * * * *")` still finds them, and that is right.

## A level one judge holds (25 December 2026)

A text holds its target when one of the level judges reads it at the target or below
(`pilot_difficulty.holds`); it is above only when every judge reads it above. Pipeline
decisions, "One judge at the target is enough", has the reasons and the counts.

- **What you see.** On a level's page, and in the reader's list of chapters, a chapter is
  shown at the level the book was written for wherever the judges' readings reach it, and
  otherwise at the reading nearest it (`chapter_projections.shown_level`), with both
  judges' levels beside it on the page; "Above target" is only on chapters every judge
  reads above. A chapter of a B1 book read B1 and B2 is shown as B1, a chapter of a B2
  book read B1 and B2 as B2. The stored analysis keeps the stricter judge's reading; an
  original's chapters are shown at the stricter judge's level as before. A production's log says "The level
  holds; one judge reads chapter(s) … at B1 and another above it, and one is enough." A
  level trial's results keep `judge_max_level` (the stricter) and `judge_lowest_level` (the
  one that decides).
- **What still holds a level.** More than a fifth of the body chapters read one level above
  by every judge (`adaptation_quality.ABOVE_CHAPTER_SHARE = 0.20`), or one chapter every
  judge reads two levels above; and the meaning check, as before.
- **Nothing closed before the rule reopens by itself.** To take up a level recorded as not
  reached whose text was kept, in a shell in the planner container:

  ```python
  from almonium_studio.catalog.models import Edition, PipelineRun
  from almonium_studio.levels.adaptation_floor import OUTCOME_VERSION, refresh_adaptation_floor
  from almonium_studio.productions.production import queue_production

  source = Edition.objects.get(slug="<the original's slug>")
  record = source.pipeline_runs.filter(
      processor_version=OUTCOME_VERSION, summary__target_level="B1", status="succeeded"
  ).latest("created_at")
  earlier = PipelineRun.objects.get(pk=record.summary["production_id"])
  record.status = "cancelled"  # never deleted: it says what was tried
  record.save(update_fields=["status", "updated_at"])
  refresh_adaptation_floor(source.work)
  queue_production(source.id, ["B1"], carried=earlier.summary)
  ```

  The production finds the written edition, has the judges read nothing they have read,
  and goes on to the meaning check; `carried` keeps the rewrites already made from being
  bought again. Do it only after a release's old plan workers have said "Warm shutdown" on
  both servers, or an old worker closes the level again by the old rule.
- **A closed level trial** is tried again by name as before: "Probe B1 again" on the
  source's page, or `queue_probe(source_id, "B1", again=True)`. It takes the chapters and
  the readings already bought, so it costs what is new (GPT reads with its note of 23
  December where it has not; the meaning check of a first draft that was passed over for a
  revision). A trial that passes opens the level; writing the level is then a production
  like any other and is paid in full.

## A long book (25 December 2026)

A source of more than `LONG_BOOK_WORDS` words (120,000; a setting, an environment variable of
the same name) is made only on the owner's yes. Asked for a production, Studio answers
"… has N words, over the limit of 120,000 … made only on the owner's yes".

- **To say yes**: on the source's page, the production form of a long book has a second
  tick, "make this long book: N words (the limit is 120,000)"; or
  `./plan-manage produce <slug> --levels B2 --long-book`. Either is for that one production.
- **Where a waiting book shows**: the factory's line on the dashboard ends with "Too long to
  start without your yes: …". A text fetched for a want also logs one error when it reaches
  the shelf.
- **What is not stopped**: a production already under way, a held one started again, and a
  written translation going through its editors.
- **To finish a production without one of its levels or languages** (26 December 2026):
  `./plan-manage produce <slug> --leave-out B1` (several with commas; any book, long or not).
  The production under way passes over what is named when it comes to it, its log says "NOT
  NEEDED: Left out by the owner.", and a held production started again leaves it out too
  (`production.leave_out`, the state's `left_out`). A level or language that has begun is
  refused; pause the book to stop that. Nothing is forbidden for later: a new production
  may name it.

## A deadlock in the database (26 December 2026)

Grafana's "PostgreSQL deadlocks" alert fires on one deadlock in 15 minutes. PostgreSQL's log
(Loki, `{app="postgres", host="andromeda-oci"} |= "deadlock detected"`, and the lines after
it) names both statements, cut at 1,024 characters, and the table one of them waited on. A
statement shown as `COMMIT` is the foreign-key check Django leaves for the commit.

Three kinds were seen, each closed:

- Sentence splitting against chapter analysis, on a book's blocks: 88 on 25 December. Both
  take the blocks in id order since `c6a78c6`.
- A commit against a locked book or run, 26 December: a text revision held the book and
  waited for a result's row; the job that wrote the result waited, at its commit, for the
  book. Every lock is now `select_for_update(no_key=True)`, which a commit's key check does
  not wait for (`tests/test_row_locks.py`).
- A sentence pair being saved against a level trial being applied, 26 December: the pair's
  lock on its two blocks joined their editions and so took an edition before the second
  block. It names the blocks alone now (`alignment/sentence_adjudication.py`,
  `of=("self",)`).

Both of 26 December were replayed on a scratch PostgreSQL 16.16 with two connections: with the
old call one transaction was aborted after a second, with the new call both committed.

### One lock for a book, and a job run again (26 December 2026, later)

The three fixes above each closed one pair of writers. What let the pairs happen was still
there: the writers of a book were kept apart only by an agreed order of row locks (a book's
paragraphs by id, then editions by id, then chapters), and nothing held the order. Reading
all 118 places that lock found more writers out of it: paragraphs locked in page order
(`alignment/review.py`, `extras/character_cast.py`), in no order (`catalog/findings.py`), and
two editions locked source first (`levels/adaptation.py`, `levels/book_adaptation.py`) where
the alignment locks them by id.

Two changes replace the order:

- **The book's lock.** A transaction that changes a book's paragraphs or chapters, or locks
  them, or locks more than one edition, first takes one lock for the whole book
  (`catalog/book_lock.py`, `book_lock.take(edition)`): PostgreSQL's advisory lock of the
  transaction, on the book's work, so one for all its editions. Whoever waits for it holds
  nothing yet, so the order of the row locks after it cannot make a deadlock. 43 places take
  it. The row locks stay as they were. A second writer of the same book waits for the first
  to commit; a writer of another book does not wait.
- **A job aborted to end a deadlock is run again** (`jobs/retry.py`).
  The initial delay is about five seconds. Contention consumes no editorial retries. Before, it
  failed: 31 runs in three
  days (28 sentence splits, one alignment, one source check, and one level held with "'settle'
  kept breaking: OperationalError: deadlock detected"). All 31 were redone later by other
  means.

Replayed on a scratch PostgreSQL 16.16 with two connections: two writers taking the same two
paragraphs in opposite order, and the same two editions in opposite order, had one aborted
after a second without the book's lock and both committed with it; the second writer of a
book waited the second the first held it; a writer of another book waited 0.0 s.

What to look for in Studio's log:

- `A book's lock was asked for after the transaction had locked or written a row, and another
  transaction holds it; this one goes on without it.` A place takes the lock too late. The
  stack under the line names it: move `book_lock.take` up to be the first statement of that
  transaction. Nothing is wrong with the job that logged it; it ran as it did before there
  was a lock.
- `A book's lock was asked for outside a transaction; nothing is locked.` The caller needs
  `transaction.atomic()` around what it does.
- `… was aborted to end a deadlock and is run again.` A deadlock still happened, and the job
  was not lost. PostgreSQL's log has the two statements; the writer that holds no book's lock
  is the one to change.

A book whose jobs all stand still: a transaction that holds its lock and does not end.
`SELECT pid, state, xact_start, left(query, 80) FROM pg_stat_activity WHERE pid IN (SELECT
pid FROM pg_locks WHERE locktype = 'advisory' AND granted)` shows who holds one; no timeout
ends it.

## Retrying a failed edition

**Retry** on a failed edition does the right thing for its kind: reprocesses
the source file, reprocesses normalized content, resumes a book adaptation
with completed chunks reused, or re-queues a parallel translation. It refuses
an edition that is not failed.

## Commands

- `manage.py check --tag nlp` — every pinned spaCy model loads and lemmatizes.
- `manage.py check_calibration <fixtures> [--predictions file]` — validate
  difficulty fixtures and compare saved predictions, offline.
- `manage.py backfill_floor_probe <edition-slug>` — record a floor probe from
  pilots that were already judged and audited.
- `manage.py export_edition_bundle` / `import_edition_bundle` — manual
  promotion (above).
- `manage.py clear_inferred_alignment [--edition] [--delete]` — drop inferred
  alignment rows from editions aligned by construction; reports without
  `--delete`.
- `manage.py preview_sentence_alignment` — queue a paid sentence alignment
  for one public-library chapter; does not publish.

### Why each book is here, and the no to spending

Open **Public catalogue → Why each book is here**. Every public book has a row: its score
from 1 to 5 (what it can bring in readers and search traffic), a second score given by another
model without seeing the first, the reasons it is on the shelf, one line saying why, its
words, the levels and translations made from it, and the dollars recorded as spent (calls
that carry a price only; plan work is not counted). Sort by score, spend or words; filter by
reason, language, or the books not scored yet. **Change** on a row edits it.

The scores stop nothing. **No more spending** does (`Work.no_spending`,
`catalog/book_worth.py`): `queue_production` refuses the book whoever asks, by hand, by
`produce` or from the factory, and the factory passes it over for the next book. A
production already running is finished, and a held one started again is too. Take the mark
off on the same page to make levels or translations for the book.

From a shell, `manage.py book_worth list` prints every book with its figures as JSON, and
`manage.py book_worth load marks.json` writes a list of
`{slug, score, second, tags, note, hold}`; a key left out is left as it is, and a slug that
names no public book stops the load before anything is written. The reasons are the keys of
`book_worth.TAGS`.

### A book served as "book-7"

An address is written from the title in Latin letters (`titles.address_of`): Cyrillic and Greek
are romanised, Ukrainian by its own readings. A book imported before 26 December 2026 whose
title had no Latin letter was named `book` or `book-N`. `manage.py readdress` lists those and
what each would be called; `--apply` renames the work and its editions, takes each published
edition off Almonium under the old address and publishes it again under the new one.

### Prepared book queues

Open **Public catalogue → Book queues** to save a named list for review. Choose
a goal, then match the current catalogue or pick source editions by title,
author or slug. Each member records the Studio edition UUID. Membership is fixed
when prepared. A removed or inaccessible source appears as unavailable.
Preparing a queue does not change the factory switches or dispatch any job.

One thing can be started from a queue, and only by asking (25 December 2026):
a queue with the goal **Bring books into Studio** has a button, **Bring in the
next 25, text only**, and the command `manage.py book_queue bring-in <name>
[--limit N]`. For each catalogue work of the list, in order:

- Almonium is asked for the original's best free text (`POST
  /internal/books/factory/shelf`). It refuses a work that is under copyright
  where books are made, has no free text of the original in a library Studio
  fetches, has no known year, is on the shelf already or is being prepared. The
  refusal is kept beside the book on the queue's page and the book is not asked
  about again.
- The disk worker fetches the file and imports its paragraphs. The metadata
  worker reads the title page and asks which variety of the language was used
  where applicable. For a shelf import (`SourceDownload.shelf_only`) it then
  sends the database text to `TEXT_QUEUE` for sentence splitting when that
  queue is configured. Otherwise the job returns to the original queue.
  Imports for waiting readers keep their own queue. Publication and file
  access stay on the Studio host.
- The source check holds publication until it clears the text. An optional
  comparison can ask two readers about differences with other copies. The
  original goes on the shelf with a provisional level ("not rated yet").
  Published works can receive automatic summaries, pitches and subjects.
  This queue orders no level assessment, adaptation or translation.
- Each call starts at most `--limit` downloads (`book_queues.BRING_IN_AT_ONCE`,
  25), so a library is not asked for a thousand files at once; the next call
  goes on where this one stopped. A reference by Wikidata or Gutenberg number
  cannot be brought in this way, only a catalogue work.

A book that turns out to be worth more gets an ordinary production (the
production form, or `manage.py produce`): the production asks the source check
before anything is paid, then judges the level, and the judged level replaces
the stand-in on the shelf.

- **Finish started work** selects sources with unfinished levels or translation
  languages that production has begun, or unfinished derived editions.
- **Finish requested translations** and **Finish requested adaptations** also
  include targets already requested in production but still waiting to start.
- **Reach the final adaptation level** takes current public canonical originals
  with an open or unknown floor, using the same finality test as the catalogue.

The host command uses the same rules. For example,
`./plan-manage book_queue prepare "Current originals" --goal final`.
Add `--pick SLUG_OR_UUID ...` to choose sources in a particular order.
`book_queue list` lists saved queues and `book_queue show NAME` displays their members.

For a book that has not been imported, choose **Bring books into Studio** and
search the product catalogue by title or author. A pick stores the catalogue
work UUID and its identifying bibliographic details. For an external list,
enter a Wikidata work QID or `gutenberg:NUMBER` (the specific Gutenberg text);
the command accepts these with `--reference`. External IDs are stored as
supplied references. Resolving them, choosing a downloadable text and checking
its rights belong to import, after queue preparation.

## A book the catalogue lists with no year, and a catalogue import from a shell (26 December 2026)

Almonium's catalogue has no year of first publication for almost two works in three
(Wikidata gives none), and it shelves no work without one. `book_queue bring-in` now asks
for the year itself, only for the books of the list in hand
(`productions/publication_year.py`):

1. A reference whose `year` is null sends one question to each of two models
   (`PUBLICATION_YEAR_SEATS`, by default Claude Code's model and GPT, constant
   `publication_year.VERSION = "publication-year-v1"`). The questions go to the plan
   workers; the call does not wait, and the book shows as waiting.
2. The next `bring-in` call finds the two answers. When both are sure of the same year, it is
   told to Almonium (`POST /internal/books/catalog/years`), which checks it against the
   author's life and keeps it, and the book is brought in as any other.
3. When a model is not sure, the two disagree, or Almonium refuses the year, the book is
   "Not brought in" with that reason, and stays on its list for a person.

So a list with such books needs `bring-in` run twice, a minute or two apart. An answer is
kept and found again by its content, so the second run pays nothing.

`python manage.py catalogue_import` starts Almonium's catalogue import, the same one the
/ops button starts, and `catalogue_import --last` says how the latest went. Run it in the
web container; it needs no operator session.

## Codex or Claude drains slowly though books are under way (26 December 2026)

Look at the `plans` queue first (`rabbitmqctl list_queues -p /almonium_studio_prod name
messages_ready`). With nothing ready, more worker places add nothing: every job that can
run is running. Since 28 December 2026 no setting limits how many calls a job makes: its
chapters start while the server has room (`jobs/side_by_side.py`). If few calls are out
while books wait, look at that room on each server: `docker stats` (chapters start while a
plans worker's container is under 65 % of its limit), `free -g` (4.5 GB stay free) and the
processor (85 %). The limits are in `almonium-infra`, `ansible/vars/apps/studio/vars.yaml`:
`memory_limits.plans` for the live host, `reserve` for the servers that lend, `reserve_own`
for one of them alone. A chapter on its own is a job's first: the rest wait to see it work.
The queue's unacknowledged count is not waiting work
(`docs/ALMONIUM_PIPELINE_DECISIONS.md`, "Three calls at a time inside a book job").

## A book brought in for the shelf is not there yet (26 December 2026)

A text brought in with `book_queue bring-in` is published by its source check, not at the
import (`gate.shelf_check_blocker`). Where it is not on the shelf:

- its source check is queued or waits for a plan (`PipelineRun`, stage `source_check`): it
  goes to the shelf by itself when the check answers;
- the check said the file is not the book (`source_not_whole`) or found no story
  (`story_not_found`): another text is fetched by itself where the catalogue has one;
  otherwise the reason is on the edition and in the log, and the book needs another source;
- the download was refused as `unreadable`: hardly any text, lines of print as paragraphs,
  prose set as verse, or a paragraph over `GIANT_PARAGRAPH_CHARS` (60,000 characters).

A level reading that answers "The level reading is not started on this text" or "waits for
the source check" is the same rule (`source_check.unsound`, `being_read`): look at the
edition's open `source_not_whole`, `story_not_found` or `source_unreadable`, or wait for its
source check. No summary or pitch is started for such a book either.

## A book from ELTeC (26 December 2026)

An ELTeC novel is one TEI file from its collection's GitHub repository, not an EPUB; the
edition's page says "ELTeC" and the stored file is `source.xml`.

- **"An ELTeC link is /COST-ELTeC/ELTeC-<collection>/master/level1/<file>.xml"**: the link was
  to another repository, another branch, or level 2. Nothing else on GitHub is fetched.
- **"sent ..., not a TEI file"**: the address answered something else, most likely a page that
  says the file is gone. Look at the collection's `level1` folder; a file that was renamed has
  a new address, which Almonium learns at its next catalogue import.
- **Which books there are**: each collection's `ELTeC-<collection>_metadata.tsv`. Almonium
  attaches a file to a work it knows by the title and the author's years of birth and death;
  a novel the catalogue does not know is not offered.

## A book from UkrLib (26 December 2026)

An UkrLib text is the EPUB the site makes of it; the edition's page says "UkrLib" and links to
the text's page on the site.

- **"An UkrLib link is /books/getfile.php?tid=<number>&type=2"**: the link named another kind
  of file (1 is a PDF, 3 a DOCX), carried another parameter, or was the text's page.
- **"sent text/html, not an EPUB"**: the site does not know the number. Look the work up on
  ukrlib.com.ua; its number is in the address of its page (`printit.php?tid=`). The numbers
  Almonium knows are the backend's `catalog/ukrlib-school.tsv`.
- **Chapters**: the site marks a chapter by a paragraph that is only its number, and the
  reader cuts there. A text whose chapters the site does not mark comes cut by size; a number
  it left out joins two chapters. Neither is mended by hand: the source check names it.
- **A text the table does not have**: add its line to the backend's table (number, title,
  author as the site writes the name, the author's years) and start a catalogue import.

## A book that becomes free on a known day (26 December 2026)

Put it on an import list of its own ("Book queues", goal "Bring books into Studio") and give
the list the day: the field "Bring in by itself on" on the list's page, or
`manage.py book_queue bring-in-from "<list>" 2027-01-01`.

- **Before the day** the page says "Brought in by itself on ..." and offers no button. Nothing
  is fetched.
- **On the day** the timer's pass (`factory_tick`, every 15 minutes, UTC) reserves the work,
  fetches the text and publishes it once the source check answers. The list's page then shows
  the book as arriving, then on the shelf.
- **"The list ... was due on ... and ... was not brought in"** in the error log: Almonium
  refused the book on its day. The reason is in the line and on the list's page. The usual
  ones: the catalogue still counts it protected (its author's rehabilitation year is missing
  from Almonium's `catalog/rehabilitations.tsv`, or the year has not turned by Almonium's
  clock), or it has no free text Studio fetches. Mend that, remove the book's line from the
  list's outcomes (`shelf_outcomes`) and the next pass asks again.

## Imports to look at (26 December 2026)

`/imports-to-look-at/` (the button "Imports to look at" on the public catalogue) lists the
public originals of the last 30 days (`import_faults.LOOK_BACK_DAYS`) whose import left
something to look at, by reason and by library. Nothing on it stops a book by being there:
it reads the notes the import, the refused downloads and the source check have written.

- **Several books of one library under one reason**: the fault is in how that library's files
  are read. Open two of the books, find what they share, mend the reader, and read the stored
  files again (`recut_source` for a book with levels, `reingest_source` for one without). A
  book whose new measurement is sound leaves the page by itself, and so does one that was
  cut again: a re-cut settles what was noted of the old chapters. Look at the chapter counts
  the command prints; they are the check that the cut is right now.
- **One book under a reason**: open it. If its chapters are right as they are (a collection of
  short tales), "Looked at, it is right" takes it off. The button is there only for the
  measured shape and for chapters without a name.
- **"Text that is perhaps not the author's", "The file is not the book", "The story was not
  found"**: these hold the book's paid work; settle them on the book's page.
- **"The file holds hardly any text" under Wikisource**: the page that was asked for is a
  title page or a list of editions. The text is on another page; give the book that address.
- **The alert "An import fault shared by several books"**: three books (`PATTERN_BOOKS`) of
  one library had the same reason within a day. The line names them; the page shows them
  under "Said as a pattern" and under the reason. It is said once a day for a library and a
  reason, so look at the page for how many there are by now. Nothing was stopped by it: a
  file that is no book was refused as before, a suspect shape is on the shelf if it was
  brought in for the shelf. Mend the reader and read the books again; do not start paid work
  on books of that library until then.
- **"The source check doubts the chapter division"** (`chapters_doubted`): the model that
  reads each new book's outline said the chapters are not the book's own. The book is on the
  shelf if it was brought in for it; no level, translation, level reading, summary or pitch
  is started ("The N chapter(s) are perhaps not the book's own division" is the reason a
  production gives). Open the book. If the chapters are wrong, mend the reader and run
  `recut_source <slug> --apply`, which takes the note with the old chapters. If they are
  right, resolve the note under the book's review items. Books checked before 26 December
  2026 were not asked this and are not asked again.

## A book from ilibrary.ru (26 December 2026)

A Russian classic from ilibrary.ru is fetched page by page, a page for each chapter, and
packed into one file; the edition's page says "ilibrary.ru" and links to the work's contents
page there.

- **"An ilibrary.ru link is /text/<number>/index.html, or /text/<number>/p.<page>/index.html
  for one part of a collection"**: the link was an author's page or carried a parameter. The
  work's number is in the address of any of its pages. A link to a page of text takes the
  part of the collection that starts on that page (Тарас Бульба is
  `/text/1070/p.3/index.html`, pages 3 to 14 of Миргород), not the whole work.
- **"the contents page has no part that starts on page N"**: the collection's contents page
  lists no line for that page. Open the contents page and take the page the part's name
  links to.
- **"The ilibrary.ru contents page lists no page of text"** or **"lists N pages; one book has
  at most 600"** (`ilibrary.MAX_PAGES`): the number is not a work's, or the site's contents
  page changed its links. Open the address in a browser.
- **"The ilibrary.ru pages are not a book: page N holds text the import does not know how to
  take"**: the page has a kind of text the packer leaves out (`ilibrary.PACKED_SHARE = 0.995`).
  Open page N on the site, find what it is (a table, a new mark), teach `sources/ilibrary.py`
  to take it, and try the book again. Nothing was kept of the book.
- **"ilibrary.ru could not be reached: The read operation timed out"** or **"stopped sending
  the file"**: a page stalled on ten connections in a row (`ilibrary.PAGE_TRIES`). From the
  servers about half the connections to the site stall on a larger page, so the download asks
  again on a new one; ten in a row means the site or the way to it is worse than usual. Try
  the book again later. To look: `curl --compressed -m 8` one page from the server a few
  times; a good connection carries it in a third of a second.
- **"ilibrary.ru took over 15 minutes"**: the site was slow. The pages are fetched with half a
  second between them (`PAGE_PAUSE_SECONDS`); try again later, and do not shorten the pause.
- **Chapters** are the site's pages, named by the headings on them. A work the site prints on
  one page comes as one chapter, or cut by size when it is long.
- **A work the table does not have**: add its line to the backend's `catalog/ilibrary.tsv`
  (number, title and author as the site writes them, the author's years) and start a catalogue
  import.

## Calls go to one account though the plan is "balanced" (27 December 2026)

"Balanced" sends each call to the account with the least of its week used **by the last
reading** (`plan_pause.call_order`, `week_used`), not by what the account says this second.
The `planner` container takes the readings: `plan_meter --record` every 5 minutes (15 until
27 December 2026; the loop is in almonium-infra, Studio `app-compose.yaml.j2`). Between two
readings every call goes to the account that read lower, so the accounts even out in swings
of that length. Right after a reset one may read 1% and the other 6%, and the first takes
everything until the next reading.

- The readings: `PlanMeterReading` rows, or the dashboard's meters ("read N minutes ago").
- A reading by hand, in the newest `almonium_studio_plans_prod_r<time>` container:
  `python manage.py plan_meter --record`.
- The provider's meter may itself answer with the week before a reset for some minutes
  after it: on 26 December 2026 one account answered 4% with a new reset date, then 84% with
  the old one, then 6% again. Two readings a few minutes apart with the same new reset date
  are the reset.
- To make every account answer at once whatever the meters say, set the plan to "side by
  side" on the dashboard.

## A book whose text another library has better (26 December 2026)

A book's file is the book, but another library has it cleaner: the Russian classics brought in
from Wikisource (several printings on a page, pre-reform spelling, chapters cut at every
heading) and the same works at ilibrary.ru. In the web container:

```bash
python manage.py fetch_another_text <original> [<original> ...] --from ilibrary
```

It takes the books one after another (`take_text_from` in `sources/tasks.py`), so the library
is asked for one book at a time, and prints for each the address it took or why it did not:

- **"the catalogue knows no text of it there"**: the backend's catalogue lists no text of the
  work from that library (for ilibrary.ru, its `catalog/ilibrary.tsv`). The book stays as it is.
- **"levels or translations were made from it"**: never replaced. Paid text hangs on its
  paragraphs.
- **"its level was set by hand: clear it first"**: a text with a level a person chose is not
  published by itself, so the command leaves it.
- **"not fetched: ..."**: the library did not answer; run the command again later. A book
  whose text is from the library already answers "its text is from there already", so a list
  can be run twice. `--again` fetches it anew all the same, for a book brought in before the
  download learned to read that library better.

What follows by itself: the address and the place on the shelf stay, readers have the old text
until the new one has passed its source check (`gate.shelf_check_blocker`), and the summary is
written again from the new words while the old one stays up. The pitch is kept. A level the
old chapters' reading gave the book is cleared, and the chapters have no readings: start the
level reading again from the edition's page once the new text is on the shelf.

## A corrected level still shows its old text to readers (26 December 2026)

A published level whose paragraphs were rewritten is held back until its meaning check has
read them and found nothing serious (`publishing/gate.py`, `text_held`; Decisions, "A
published level's readers keep their page until new wording is checked"). The reason stands on
the edition's page in Studio, under the publish line.

- **"Paragraphs were rewritten after the meaning check last read this level."** The sweep
  queues the check within a quarter of an hour (`ask_for_missing_meaning_checks`); it reads
  the changed paragraphs only. To ask at once, in a shell in the planner container:
  `queue_edition_audit(edition.id)` from `almonium_studio.levels.fidelity_audit`.
- **"N serious finding(s) of the meaning check are open."** Nothing puts these right by
  itself outside a production. Start one for the level (`queue_production(source.id, ["B2"],
  editions={...})`), or put the paragraph right by hand (`text_revisions.revise_block_text`);
  the sweep then has the check read it, and the finding closes when it has.
- **Which levels are held.** In a shell: `[e.slug for e in Edition.objects.filter(
  status="published", edition_type="adaptation") if text_held(e)]`.
- **The page readers keep** is the backend's copy (`book_text_copy`). Deleting a held
  level's row there lets its newest wording through, because Studio gives the text as it
  stands to whoever holds no page. Do not cut a held level's chapters anew before its check
  is clean: the chapter list follows the text as it stands and the kept page does not.
- **After a chapter was renamed or cut anew** the check is out of date and nothing is held,
  since no word of the level changed. Queueing the check then reads nothing and costs
  nothing, and makes it current again.


## Before queueing paid writing for a book (27 December 2026)

The order is in the decisions document, "What is made first: a first chapter at a level, and
English beside the original". In short:

- A level before a translation; one chapter of a level before a whole book:
  `produce <slug> --levels B1 --first-chapter`, or "the first chapter only" on the edition
  page. Whole levels only for books the owner names, or readers asked for.
- `produce <slug> --languages en` for a non-English original that has no English beside it,
  after looking for a human translation that is free to use. No other language unless a
  reader asked for it.
- A source over 120,000 words needs the owner's yes either way.

## A maker brings out a line's next model (27 December 2026)

The Studio's log says "Codex lists gpt-6.4-astra, later than the Studio's astra
(gpt-6.3-astra)" at every reading of the meters (`plan_meter --record`), or the owner says
a new Opus is out (nothing lists Claude's or Gemini's models on disk).

1. `src/almonium_studio/ai/models.py`: change the line's row in `CURRENT`. Leave `KEPT_AS`
   alone, always.
2. `src/almonium_studio/ai/pricing.py`: give the model its price in `LIST_PRICES`.
3. `pytest tests/test_current_models.py`: it names every place that still spells the older model.
4. Push. Nothing else names a version: settings, the dictionary's scripts and production's
   variables name the line (`codex:astra`), so they follow.

Answers already paid for are found under the line; books and probes under way go on with
the new model (docs/ALMONIUM_PIPELINE_DECISIONS.md, "A step names a model's line"). The log
line "The setting X names ..., and ... has taken its place" means an environment's own
settings (the laptop's `.env`, `almonium-infra`'s `ansible/vars/apps/studio/vars.yaml`)
still spell a version: write the line there.

To ask an earlier model on purpose (a comparison), write it out in full
(`codex:gpt-6.2-astra:medium`) and give the request a `salt`, or the line's stored answer
comes back.

## Sending work to the API instead of a plan (27 December 2026)

A plan has run out, or a job must not wait for a week to turn over. The same CLI makes the
call on an API key, at the model's full price (15 to 30 times a plan's).

1. Dashboard, "AI on this machine", "Add an API key": one for OpenAI (Codex) or Anthropic
   (Claude), with a month's budget in dollars. The budget is the most the API may cost; the
   key stops for the month when it is spent.
2. Same block, "Plan or API": "API" for everything, or open "By kind of job" and set one
   group or one job. The narrowest setting wins; "As above" leaves a level to the one above.
   From a shell: `python manage.py plan_or_api` shows every level,
   `python manage.py plan_or_api lexicon_entry api` sets one, `… unset` clears it.
3. The next call of that job asks the key. Nothing is restarted and nothing already paid is
   asked again: stored answers are filed under the seat, which does not change.

A red line "The switch sends work to the API and no … key is open" (on the dashboard, and an
error in the log at every reading of the meters) means those calls are going on the plan:
add a key, resume it, or raise its budget. Google's models have no key; they stay on the
plan. What a job cost on a key is in the ledger under the key's account (`key-…`) at list
price. docs/ALMONIUM_PIPELINE_DECISIONS.md, "Plan or API is one switch".

## A first chapter, and the readers who ask for the rest (29 December 2026)

- **Start one**: `python manage.py produce <slug of the original> --levels B1 --first-chapter`,
  or tick "the first chapter only" beside the levels on the original's page. It is refused while
  "Finish only what is started" is on, like every new work.
- **Which chapter it is**: the first of the story, or in a collection the one the source check
  chose; the edition page names it ("one story only: Kalif Storch"). Books checked before 29
  December 2026 are asked with `python manage.py only_chapter` (lists them), then
  `only_chapter --all --apply`; run it again if it was cut off, no book is asked twice. To
  overrule the choice, change `block` in `summary["only_chapter"]` of the `source_check` run to
  a paragraph of the chapter wanted, and `last` to one of the chapter the story ends with
  (empty for a story in one chapter). To have it asked anew: `only_chapter <slug> --again --apply`.
- **See what readers want**: Book queues, "Readers asked for the rest". The factory starts the
  most asked for by itself when it is running; while it is paused, press "Write the whole B1".
- **A request that is not started**: its row shows how the earlier production of that level
  ended. A level is tried once; start it again from the original's page.
- **After the whole book is published** the sample is still in Studio, held as "replaced", at the
  slug the whole book was written under. Leave it: its chapter is part of the whole book.

## Learner requests

The product posts a text question to `internal/ai-requests/` and polls its ID.
It supplies a purpose, tier, effort, instructions, input, JSON schema and a salt
for the particular story attempt, message or word comparison. The queue coalesces
identical questions. The live worker checks the ledger and saved receipts across
eligible lines before selecting a seat. A paid answer keeps the actual seat and
usage. Changing provider availability does not buy it again.

Under **AI on this machine → Plan or API → By kind of job → Learner requests**
choose how these calls are paid together or separately. The live worker honours
the same account pauses, refusals and caps as the other workers. Within a tier it
favours the plan with more room to its weekly, session or Fable limit. Readings
older than 45 minutes are treated as unknown. The provider still checks each
account at call time.

`ai/live.py` tries Luna and Terra for fast, Sol and Sonnet for balanced, and Astra,
Opus and Fable for frontier. It can cross tiers when needed. Only adapters that
can disable tools receive learner text. A refusal goes to another provider without
the batch retry delay. The worker starts no further calls after 25 seconds.

### Library work during a plan outage

Open **Library overview → Queue**. Combine a provider wait with **Runnable** to
find books with other queued work that can start. Expand the quota estimate to
price a chosen number of similar purchases using the last 30 days of public books.
Each line covers one task on one provider. One book can take many calls and some
ledger entries cover a whole translation. The estimate excludes cached responses
and API keys. A weekly point is one percent of a single account's allowance.

A provider wait belongs to the clock. A plan field such as
`claude-code|codex` lets either plan wake the same delivery. A successful partial
pass can leave a wait for just one plan. Do not send a second copy or restart the
production. The dashboard's production pause prevents new starts while already
dispatched jobs keep their receipts. The factory switch controls new books.

## Staging editorial work after a shelf import

An import can put many more originals on the shelf than the plans can read in a week.
In a Studio management shell, use the import list's numeric ID and the Studio edition
IDs already in its outcomes to hold automatic summaries, pitches and subjects.

```python
from almonium_studio.productions.book_queues import defer_extras, deferred_extras

defer_extras(queue_id, edition_ids)
# After the chosen editions have their chapter readings, release just those.
defer_extras(queue_id, selected_ids, deferred=False)
```

The hold lives on each arrival in the import list. Apply it between import passes.
It lasts until released or the list is deleted. New arrivals have no hold by default.
`deferred_extras()` returns the held edition UUIDs across all import lists. This also
delays automatic translations of their guides. Jobs already dispatched can finish,
published material stays visible and explicit repairs still work. Releasing a book
makes it eligible on the next automatic pass, subject to the usual checks and budget.
