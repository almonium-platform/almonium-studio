"""Keep provider imports independent of Django setup."""

import hashlib
import json
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps

from almonium_studio.jobs.context import current

# outside_calls holds its content claim through the ledger write.
already_claimed = ContextVar("already_claimed", default=False)


_reading = ContextVar("reading", default="")


@contextmanager
def reading(identity):
    """Two intentional readings of the same prompt have different content keys."""
    token = _reading.set(identity)
    try:
        yield
    finally:
        _reading.reset(token)


def poll(fn):
    @wraps(fn)
    def invoke(self, *args, **kwargs):
        if current.get() is None:
            return fn(self, *args, **kwargs)
        from almonium_studio.jobs import circuits

        with circuits.call(self.name):
            return fn(self, *args, **kwargs)

    return invoke


def purchase(fn):
    """Cover direct provider calls and batch submissions made by Studio workers."""

    @wraps(fn)
    def invoke(self, *args, **kwargs):
        if current.get() is None or already_claimed.get():
            return fn(self, *args, **kwargs)
        from almonium_studio.jobs.delivery import Pause
        from almonium_studio.spending import receipts
        from almonium_studio.spending.claims import claim

        key = "requests" if fn.__name__ == "submit" else "body"
        body = args[0] if args else kwargs[key]
        if key == "requests":
            body = list(body)
            if args:
                args = (body, *args[1:])
            else:
                kwargs[key] = body
        content = (self.name, getattr(self, "model", None), fn.__name__, body)
        if identity := _reading.get():
            content = (*content, identity)
        digest = hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()
        attempt = uuid.uuid4()
        recover = None
        if key == "requests":
            kwargs["metadata"] = {**kwargs["metadata"], "studio_attempt": str(attempt)}
            recover = self.find_submission
        with claim(digest, owner=attempt) as acquired:
            if not acquired:
                raise Pause(60, reason="paid_call")
            return receipts.buy(
                digest,
                attempt,
                self.name,
                fn.__name__,
                lambda: fn(self, *args, **kwargs),
                recover=recover,
            )

    return invoke
