"""The current Celery delivery, also readable by standalone provider code."""

from contextvars import ContextVar

current = ContextVar("delivery", default=None)
