# Hold causes and the read of the broad error handlers, 25 December 2026

The scripts as they ran. What they showed is in `docs/ALMONIUM_PIPELINE_DECISIONS.md`, "Why
work stopped is a code, not words in a sentence" and "The broad error handlers were read".

- `compare.py`: for every finished production, what the old rule (words in the error) said and
  what the new one (causes, after migration 0096's fill) says, for each question asked of a
  hold. It reads only. Run with the new tree first on `PYTHONPATH`, against the laptop's
  database and, copied into production's web container, against production's.
- `handlers.py <dir>`: every `except Exception` and bare `except` with what its body does
  (raises, records a failure, logs, tells, nothing).
- `atomic.py <dir>`: broad handlers that go on, inside `with transaction.atomic()` in the same
  function, without a savepoint of their own. It found `sources/tasks.py`.
- `atomic2.py <dir>`: the same across a call: such handlers around database writes in
  functions called by name from inside an atomic block. Two candidates, both run on commit.
- `atomic3.py <dir>`: handlers that write a failure and raise again inside an atomic block,
  where the write would be rolled back. None.
