"""Signed requests from Studio to the dictionary's private work queues."""

import hashlib
import hmac
import json
import time

import requests
from django.conf import settings


def post(secret, path, payload):
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()
    stamp = str(int(time.time()))
    signature = hmac.new(secret.encode(), stamp.encode() + b"." + body, hashlib.sha256)
    response = requests.post(
        f"{settings.LEXICON_URL}/internal/lexicon/{path}",
        data=body,
        headers={
            "Content-Type": "application/json",
            "X-Almonium-Studio-Timestamp": stamp,
            "X-Almonium-Studio-Signature": signature.hexdigest(),
        },
        timeout=10,
    )
    response.raise_for_status()
    return response.json()
