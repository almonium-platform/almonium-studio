"""One decision for transport failures. Never infer a retry from a provider's prose."""

from __future__ import annotations

from http.client import IncompleteRead, RemoteDisconnected
from socket import gaierror
from ssl import SSLCertVerificationError
from urllib.error import HTTPError, URLError

import requests
from django.db import InterfaceError, OperationalError
from kombu.exceptions import OperationalError as BrokerAway

from almonium_studio.ai.cli_calls import AllowanceUsedUp, NetworkDown
from almonium_studio.jobs.causes import Cause


class Unavailable(RuntimeError):
    """An adapter classified this failure before returning it to the job."""


def cause(error: BaseException) -> Cause | None:
    """A wrapped HTTP response takes precedence over a generic connection error."""
    seen = set()
    while error is not None and id(error) not in seen:
        seen.add(id(error))
        if isinstance(error, AllowanceUsedUp):
            return None  # the plan and spending gates decide when to resume
        status = error.code if isinstance(error, HTTPError) else getattr(error, "status_code", None)
        if status is None:
            status = getattr(getattr(error, "response", None), "status_code", None)
        if isinstance(status, int):
            if status in (408, 425, 429) or 500 <= status < 600:
                return Cause.NETWORK
            return None
        if isinstance(error, (OperationalError, InterfaceError)):
            state = getattr(error.__cause__, "sqlstate", None)
            if state in ("40P01", "40001", "55P03"):
                return Cause.BUSY
            if not state or state.startswith("08") or state in ("57P01", "57P02", "57P03", "53300"):
                return Cause.NETWORK
            return None
        if isinstance(error, requests.exceptions.SSLError):
            return None
        if isinstance(error, URLError) and isinstance(error.reason, SSLCertVerificationError):
            return None
        if isinstance(
            error,
            (
                Unavailable,
                NetworkDown,
                BrokerAway,
                TimeoutError,
                ConnectionError,
                requests.ConnectionError,
                requests.Timeout,
                gaierror,
                URLError,
                RemoteDisconnected,
                IncompleteRead,
            ),
        ):
            return Cause.NETWORK
        error = error.__cause__
    return None


def delay(attempt: int, *, busy: bool = False) -> int:
    """Seconds before trying again. Cap the delay, never the length of an outage."""
    return min(900, (5 if busy else 30) * 2 ** min(attempt, 8))
