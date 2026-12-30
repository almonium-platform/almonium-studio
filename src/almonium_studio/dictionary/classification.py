"""Turn newly published senses into deck filters via the existing server question queue."""

import hashlib
import json
import logging
import os

import requests
from django.conf import settings

from almonium_studio.ai import gateway
from almonium_studio.ai.models import seat
from almonium_studio.dictionary import classifier
from almonium_studio.dictionary.publisher import post
from almonium_studio.spending import outside_calls

logger = logging.getLogger(__name__)


def compact(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def revision():
    contract = compact([classifier.INSTRUCTIONS, classifier.SCHEMA])
    return {
        "fingerprint": hashlib.sha256(contract.encode()).hexdigest(),
        **{
            axis["axis"]: {"version": axis["version"], "sha": axis["taxonomySha256"]}
            for axis in (classifier.TOPICS, classifier.FUNCTIONS)
        },
    }


def question(batch):
    """Use the full-pass prompt, with existing siblings as unnumbered context."""
    lines = ["Language " + batch["language"]]
    targets = []
    for row in batch["senses"]:
        if row["needed"]:
            targets.append((row["key"], row["sha"]))
        lines.append(compact([len(targets) if row["needed"] else "-", *row["fields"]]))
    if not targets:
        raise ValueError("No pending senses")
    return targets, {
        "seat": seat("codex:sol:medium"),
        "caller": "dictionary_taxonomy",
        "purpose": "lexicon_classification",
        "prompt_cache": True,
        "instructions": classifier.INSTRUCTIONS,
        "schema": classifier.SCHEMA,
        "input": "\n".join(lines),
    }


def _labels(values, axis):
    if (
        not isinstance(values, list)
        or len(values) > axis["maxPerSense"]
        or any(not isinstance(v, str) or v not in axis["definitionSha256"] for v in values)
        or len(values) != len(set(values))
    ):
        raise ValueError(f"Invalid {axis['axis']} labels")
    return values


def decisions(targets, text):
    answer = json.loads(text)
    if not isinstance(answer, dict) or set(answer) != {"rows"}:
        raise ValueError("Invalid classification response")
    rows = answer["rows"]
    if not isinstance(rows, list) or len(rows) != len(targets):
        raise ValueError("Missing or extra classification rows")
    results = []
    for index, ((key, sha), row) in enumerate(zip(targets, rows, strict=True), 1):
        if (
            not isinstance(row, dict)
            or set(row) != {"i", "t", "f"}
            or type(row["i"]) is not int
            or row["i"] != index
        ):
            raise ValueError("Expected each numbered meaning exactly once in order")
        results.append(
            {
                "key": key,
                "sha": sha,
                "topics": _labels(row["t"], classifier.TOPICS),
                "functions": _labels(row["f"], classifier.FUNCTIONS),
            }
        )
    return {**revision(), "rows": results}


def enabled():
    """Only the automatic dictionary publisher may claim work from the shared queue."""
    return settings.FACTORY_ENABLED and settings.LEXICON_PUBLISH_TARGETS == ["dictionary"]


def advance():
    secret = os.getenv("ALMONIUM_STUDIO_PUBLISHER_SECRET")
    if not (enabled() and settings.LEXICON_URL and secret):
        return
    if gateway.unavailable(gateway.route(seat("codex:sol:medium"))):
        return
    for batch in post(secret, "classifications/take", {"action": "take"}):
        try:
            targets, request = question(batch)
            answer = outside_calls.ask(request, cached_only=True)
            if answer["status"] != "completed":
                outside_calls.queue(request)
                continue
            payload = decisions(targets, answer["text"])
            result = post(secret, f"classifications/finish/{batch['id']}", payload)
            if result["accepted"]:
                logger.info(
                    "Completed sense classification %s (%s, %d answers)",
                    batch["id"],
                    batch["language"],
                    len(targets),
                )
            else:
                logger.warning("Classification batch %s no longer matches", batch["id"])
        except (ValueError, TypeError, KeyError, requests.RequestException):
            logger.exception("Held sense classification batch %s", batch.get("id"))
