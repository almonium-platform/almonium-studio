"""Read one Studio-approved list on explicit selection, without claiming any work."""
import os

import requests

from studio_env import publisher_secret


def read_demand(lang):
    from wordfreq import available_languages, zipf_frequency

    base = (os.getenv("ALMONIUM_GATEWAY_URL") or "http://127.0.0.1:8000/api/v1").rstrip("/")
    response = requests.get(
        f"{base}/internal/demand/{lang}/",
        headers={"X-Almonium-Studio-Secret": publisher_secret()},
        timeout=30, allow_redirects=False,
    )
    response.raise_for_status()
    rows = response.json()
    if not isinstance(rows, list):
        raise ValueError("Expected a Studio demand list")
    measured = lang in available_languages()
    for row in rows:
        word = row["headword"]
        if not word or "/" in word or "\\" in word or word.startswith(".") or word.lower().endswith(".meta"):
            raise ValueError("Unsafe headword in demand list")
        if measured:
            row["zipf"] = round(zipf_frequency(word, lang), 2)
    return rows
