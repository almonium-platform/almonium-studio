"""Keep provider imports independent of Django setup."""

import hashlib
import json
from contextvars import ContextVar
from functools import wraps

from almonium_studio.jobs.context import current

# outside_calls holds its content claim through the ledger write.
already_claimed = ContextVar("already_claimed", default=False)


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
        if current.get() is None:
            return fn(self, *args, **kwargs)
        from almonium_studio.jobs import circuits
        from almonium_studio.jobs.delivery import Pause
        from almonium_studio.spending.claims import claim

        if already_claimed.get():
            with circuits.call(self.name):
                return fn(self, *args, **kwargs)
        key = "requests" if fn.__name__ == "submit" else "body"
        body = args[0] if args else kwargs[key]
        if key == "requests":
            body = list(body)
            if args:
                args = (body, *args[1:])
            else:
                kwargs[key] = body
        content = (self.name, getattr(self, "model", None), fn.__name__, body)
        digest = hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()
        with claim(digest) as acquired:
            if not acquired:
                raise Pause(60, reason="paid_call")
            with circuits.call(self.name):
                return fn(self, *args, **kwargs)

    return invoke
